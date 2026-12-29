from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from acceso_obra.models import (
    SupervisorRecinto, Recinto, PersonaAcceso, RegistroAcceso, RegistroVehiculo,
    AutorizacionAcceso, EventoAccesoQR, IntentoEnvioWhatsApp,
)
from acceso_obra.services.autorizaciones import emitir_qr, revocar_autorizacion, obtener_guardia
from acceso_obra.services.importacion import previsualizar, confirmar_importacion
from acceso_obra.services.whatsapp import enviar_autorizacion
from guardias.models import Guardia


class RolesRecintosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser("role_admin", password="test-only")
        cls.supervisor = User.objects.create_user("role_supervisor", is_staff=True, password="test-only")
        cls.staff = User.objects.create_user("role_staff", is_staff=True)
        cls.guard = User.objects.create_user("role_guard")
        cls.a = Recinto.objects.create(nombre="Recinto ALFA", codigo="ROLE-A")
        cls.b = Recinto.objects.create(nombre="Recinto BETA", codigo="ROLE-B")
        cls.c = Recinto.objects.create(nombre="Recinto AJENO", codigo="ROLE-C")
        cls.perfil = SupervisorRecinto.objects.create(usuario=cls.supervisor)
        cls.perfil.recintos.set([cls.a, cls.b])
        cls.guardia = Guardia.objects.create(user=cls.guard, dni="ROLE-G", tipo_contrato="indefinido", recinto_asignado=cls.c)
        cls.p = PersonaAcceso.objects.create(nombre="Persona visible", identificacion="ROLE-001", tipo_persona="empleado")
        cls.ajena = PersonaAcceso.objects.create(nombre="Persona AJENA", identificacion="ROLE-002", tipo_persona="empleado", telefono="+56911111111")
        cls.a1 = cls.crear_auth(cls.p, cls.a)
        cls.b1 = cls.crear_auth(cls.p, cls.b)
        cls.c1 = cls.crear_auth(cls.ajena, cls.c)
        cls.r1 = RegistroAcceso.objects.create(persona=cls.p, recinto=cls.a, motivo_visita="visita_general",
            metodo_verificacion="manual", comentario="visible")
        cls.r2 = RegistroAcceso.objects.create(persona=cls.ajena, recinto=cls.c, motivo_visita="visita_general",
            metodo_verificacion="manual", comentario="AJENO")
        cls.sin_recinto = RegistroAcceso.objects.create(persona=cls.ajena, motivo_visita="visita_general",
            metodo_verificacion="manual", comentario="sin recinto")
        cls.v1 = RegistroVehiculo.objects.create(persona="Visible", patente="ROLE001", recinto=cls.a,
            motivo_visita="visita_general", tipo_vehiculo="automovil", comentario="")
        cls.v2 = RegistroVehiculo.objects.create(persona="AJENO", patente="ROLE002", recinto=cls.c,
            motivo_visita="visita_general", tipo_vehiculo="automovil", comentario="")
        cls.evento = EventoAccesoQR.objects.create(usuario=cls.admin, recinto=cls.a, autorizacion=cls.a1,
            accion="validacion", resultado="valido")
        cls.evento_cruzado = EventoAccesoQR.objects.create(usuario=cls.admin, recinto=cls.a, autorizacion=cls.c1,
            accion="validacion", resultado="recinto_incorrecto")
        cls.evento_ajeno = EventoAccesoQR.objects.create(usuario=cls.admin, recinto=cls.c, autorizacion=cls.c1,
            accion="validacion", resultado="valido")
        cls.intento = IntentoEnvioWhatsApp.objects.create(autorizacion=cls.a1, usuario=cls.admin, estado="simulado")
        cls.intento_ajeno = IntentoEnvioWhatsApp.objects.create(autorizacion=cls.c1, usuario=cls.admin, estado="simulado")

    @classmethod
    def crear_auth(cls, persona, recinto):
        ahora = timezone.now()
        return AutorizacionAcceso.objects.create(persona=persona, recinto=recinto, creada_por=cls.admin,
            vigencia_desde=ahora-timedelta(hours=1), vigencia_hasta=ahora+timedelta(hours=4), motivo="Prueba")

    def setUp(self):
        self.client.force_login(self.supervisor)

    def test_dashboard_multi_recinto_y_filtro_manipulado(self):
        r = self.client.get(reverse("admin:index"))
        d = r.context["orion_dashboard"]
        self.assertEqual(d["personas_dentro"], 1)
        self.assertEqual(d["vehiculos_dentro"], 1)
        self.assertEqual(d["autorizaciones_vigentes"], 2)
        self.assertEqual({x["nombre"] for x in d["recintos"]}, {self.a.nombre, self.b.nombre})
        self.assertNotContains(r, "Recinto AJENO")
        r = self.client.get(reverse("admin:index"), {"recinto":self.c.pk})
        self.assertIsNone(r.context.get("orion_dashboard"))

    def test_reportes_y_excel_cada_reporte(self):
        url = reverse("orion_reportes")
        for reporte, expected in (("personas",1), ("vehiculos",1), ("ocupacion",1),
                                  ("autorizaciones",2), ("qr",1), ("whatsapp",1)):
            with self.subTest(reporte=reporte):
                r = self.client.get(url, {"reporte":reporte})
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.context["page_obj"].paginator.count,expected)
                self.assertNotContains(r,"Recinto AJENO")
                self.assertNotContains(r,"Persona AJENA")
                x = self.client.get(url, {"reporte":reporte,"formato":"xlsx"})
                self.assertEqual(x.status_code,200)
                wb = load_workbook(BytesIO(x.content))
                self.assertEqual(wb["Registros"].max_row,expected+1)
                self.assertNotIn("AJENO",str(list(wb["Registros"].values)))
                wb.close()
                self.assertEqual(self.client.get(url, {"reporte":reporte,"recinto":self.c.pk,"formato":"xlsx"}).status_code,400)

    def test_lista_admin_y_objetos_ajenos(self):
        for nombre, propio, ajeno in [
            ("recinto",self.a,self.c), ("personaacceso",self.p,self.ajena),
            ("autorizacionacceso",self.a1,self.c1),("registroacceso",self.r1,self.r2),
            ("registrovehiculo",self.v1,self.v2),("eventoaccesoqr",self.evento,self.evento_cruzado),
            ("intentoenviowhatsapp",self.intento,self.intento_ajeno)]:
            with self.subTest(modelo=nombre):
                r = self.client.get(reverse(f"admin:acceso_obra_{nombre}_changelist"))
                self.assertEqual(r.status_code,200)
                ids = {obj.pk for obj in r.context["cl"].result_list}
                self.assertIn(propio.pk,ids)
                self.assertNotIn(ajeno.pk,ids)
                r = self.client.get(reverse(f"admin:acceso_obra_{nombre}_change",args=[ajeno.pk]))
                self.assertIn(r.status_code,(302,403,404))
                self.assertEqual(self.client.get(reverse(f"admin:acceso_obra_{nombre}_change",args=[propio.pk])).status_code,200)

    def test_filtros_admin_no_permiten_sondear_relaciones_ajenas(self):
        url = reverse("admin:acceso_obra_personaacceso_changelist")
        self.assertEqual(self.client.get(url, {"tipo_persona__exact":"empleado"}).status_code,200)
        self.assertEqual(self.client.get(url, {"autorizaciones__recinto__id__exact":self.c.pk}).status_code,400)
        url = reverse("admin:acceso_obra_autorizacionacceso_changelist")
        r = self.client.get(url, {"recinto__id__exact":self.a.pk})
        self.assertEqual(r.status_code,200)
        self.assertEqual({obj.pk for obj in r.context["cl"].result_list},{self.a1.pk})

    def test_autocomplete_solo_autorizacion_y_asignados(self):
        url = reverse("admin:autocomplete")
        for campo, visible, prohibido in (("recinto",self.a.nombre,self.c.nombre),("persona",self.p.nombre,self.ajena.nombre)):
            r = self.client.get(url, {"app_label":"acceso_obra","model_name":"autorizacionacceso","field_name":campo})
            self.assertEqual(r.status_code,200)
            self.assertIn(visible,str(r.json()))
            self.assertNotIn(prohibido,str(r.json()))
        self.assertEqual(self.client.get(url,{"app_label":"guardias","model_name":"guardia","field_name":"user"}).status_code,403)

    def test_formulario_manual_no_admite_recinto_o_persona_ajena(self):
        add = reverse("admin:acceso_obra_autorizacionacceso_add")
        dia = timezone.localdate()+timedelta(days=1)
        form = {"persona":self.p.pk,"recinto":self.a.pk,"motivo":"Manual",
                "vigencia_desde_0":dia.isoformat(),"vigencia_desde_1":"07:00",
                "vigencia_hasta_0":dia.isoformat(),"vigencia_hasta_1":"19:00","_save":"Guardar"}
        n = AutorizacionAcceso.objects.count()
        for campos in ({"recinto":self.c.pk},{"persona":self.ajena.pk}):
            r = self.client.post(add,{**form,**campos})
            self.assertEqual(r.status_code,200)
            self.assertEqual(AutorizacionAcceso.objects.count(),n)
        r = self.client.post(add,form)
        self.assertEqual(r.status_code,302)
        self.assertTrue(AutorizacionAcceso.objects.filter(creada_por=self.supervisor,recinto=self.a,motivo="Manual").exists())

    def test_qr_y_whatsapp_servicios_scope(self):
        with self.assertRaises(ValidationError):
            emitir_qr(self.c1.pk,self.supervisor)
        with self.assertRaises(ValidationError):
            revocar_autorizacion(self.c1.pk,self.supervisor)
        with override_settings(ORION_WHATSAPP_WEBHOOK_URL="https://example.invalid/qr",ORION_WHATSAPP_API_KEY="test"):
            with patch("acceso_obra.services.whatsapp.requests.post") as post:
                with self.assertRaises(ValidationError):
                    enviar_autorizacion(self.c1.pk,self.supervisor)
                post.assert_not_called()
        self.c1.refresh_from_db()
        self.assertIsNone(self.c1.token_hash)
        self.assertIsNone(self.c1.revocada_at)
        emitir_qr(self.a1.pk,self.supervisor)
        self.a1.refresh_from_db()
        self.assertIsNotNone(self.a1.token_hash)
        revocar_autorizacion(self.b1.pk,self.supervisor)

    def test_importacion_scope_y_revocacion_entre_pasos(self):
        desde = timezone.now()+timedelta(days=2)
        hasta = desde+timedelta(hours=8)
        filas = [{"fila":2,"rut":"ROLE-NEW","nombre":"Persona nueva","telefono":""}]
        opts = dict(desde=desde,hasta=hasta,motivo="Prueba",usuario=self.supervisor)
        with self.assertRaises(PermissionDenied):
            previsualizar(filas,recinto=self.c,**opts)
        previa = previsualizar(filas,recinto=self.a,**opts)
        self.assertFalse(previa[0]["error"])
        ajena = previsualizar([{"fila":2,"rut":"ROLE-002","nombre":"","telefono":""}],recinto=self.a,**opts)
        self.assertIn("revisión del administrador",ajena[0]["error"])
        self.assertNotIn("AJENA",ajena[0]["nombre"])
        self.perfil.recintos.remove(self.a)
        with self.assertRaises(PermissionDenied):
            confirmar_importacion(filas,previa,recinto_id=self.a.pk,**opts)
        self.assertFalse(PersonaAcceso.objects.filter(identificacion="ROLE-NEW").exists())
        previa = previsualizar(filas,recinto=self.b,**opts)
        self.assertEqual(confirmar_importacion(filas,previa,recinto_id=self.b.pk,**opts),(1,1))

    def test_api_scope_y_denegacion_escrituras(self):
        c = APIClient()
        c.force_authenticate(self.supervisor)
        for nombre, propio, ajeno in (("personaacceso",self.p,self.ajena),("registroacceso",self.r1,self.r2),
                                     ("registrovehiculo",self.v1,self.v2)):
            self.assertEqual(c.get(reverse(nombre+"-detail",args=[propio.pk])).status_code,200)
            self.assertEqual(c.get(reverse(nombre+"-detail",args=[ajeno.pk])).status_code,404)
            self.assertEqual(c.patch(reverse(nombre+"-detail",args=[propio.pk]),{},format="json").status_code,403)
        c.force_authenticate(self.guard)
        self.assertEqual(c.get(reverse("registroacceso-list")).status_code,403)
        self.assertEqual(c.get(reverse("guardia-list")).status_code,403)

    def test_permisos_globales_no_permiten_escalamiento(self):
        self.supervisor.user_permissions.set(Permission.objects.all())
        for nombre in ("auth_user_changelist","auth_group_changelist","acceso_obra_supervisorrecinto_changelist",
                       "guardias_guardia_changelist","turnos_turno_changelist","acceso_obra_registroacceso_add"):
            self.assertEqual(self.client.get(reverse("admin:"+nombre)).status_code,403)
        self.assertEqual(self.client.get(reverse("admin:acceso_obra_registroacceso_delete",args=[self.r1.pk])).status_code,403)
        r = self.client.get(reverse("admin:index"))
        self.assertNotContains(r,reverse("admin:auth_user_changelist"))
        self.assertNotContains(r,reverse("admin:acceso_obra_supervisorrecinto_changelist"))

    def test_sin_asignaciones_o_inactivo_sin_acceso_global(self):
        self.perfil.recintos.clear()
        r = self.client.get(reverse("admin:index"))
        self.assertEqual(r.context["orion_dashboard"]["personas_dentro"],0)
        r = self.client.get(reverse("orion_reportes"))
        self.assertEqual(r.context["page_obj"].paginator.count,0)
        self.perfil.activo=False
        self.perfil.save()
        self.assertEqual(self.client.get(reverse("orion_reportes")).status_code,403)
        self.assertEqual(self.client.get(reverse("admin:acceso_obra_recinto_changelist")).status_code,403)

    def test_operacion_guardia_asignacion_independiente_dentro_scope(self):
        g = Guardia.objects.create(user=self.supervisor,dni="ROLE-S",tipo_contrato="indefinido",recinto_asignado=self.c)
        self.assertIsNone(obtener_guardia(self.supervisor))
        g.recinto_asignado=self.b
        g.save()
        self.assertEqual(obtener_guardia(self.supervisor).recinto_asignado,self.b)
        self.perfil.recintos.remove(self.b)
        self.assertIsNone(obtener_guardia(self.supervisor))
        self.assertEqual(obtener_guardia(self.guard).recinto_asignado,self.c)

    def test_administrador_conserva_acceso_global(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("admin:index"))
        self.assertEqual(r.context["orion_dashboard"]["autorizaciones_vigentes"],3)
        self.assertEqual(self.client.get(reverse("admin:acceso_obra_supervisorrecinto_changelist")).status_code,200)
        self.assertEqual(self.client.get(reverse("admin:auth_user_changelist")).status_code,200)
