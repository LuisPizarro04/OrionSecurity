from datetime import datetime, timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, RequestFactory
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from acceso_obra.models import (
    AutorizacionAcceso, EventoAccesoQR, IntentoEnvioWhatsApp, PersonaAcceso,
    Recinto, RegistroAcceso, RegistroVehiculo,
)
from OrionSecurity.navegacion import menu_admin


class ReportesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.admin = users.objects.create_superuser("rep_admin", password="test-password")
        cls.staff = users.objects.create_user("rep_staff", is_staff=True)
        cls.guard = users.objects.create_user("rep_guard")
        cls.a = Recinto.objects.create(nombre="Obra Alfa", codigo="REP-A")
        cls.b = Recinto.objects.create(nombre="Obra Beta", codigo="REP-B")
        cls.p = PersonaAcceso.objects.create(nombre="=2+2", identificacion="REP-001", tipo_persona="empleado", empresa="Empresa Alfa")
        cls.p2 = PersonaAcceso.objects.create(nombre="Visitante ficticio", identificacion="REP-002", tipo_persona="visitante", empresa="Empresa Beta")

    def setUp(self):
        self.now = timezone.make_aware(datetime(2026, 12, 29, 17), timezone.get_default_timezone())
        self.midnight = self.now.replace(hour=0)
        self.url = reverse("orion_reportes")
        self.client.force_login(self.admin)
        # Solo se fija el reloj del módulo de reportes; los registros se retrofechan
        # de forma explícita después de guardar sus campos auto_now_add.
        self.clock = patch("acceso_obra.reportes.timezone.now", return_value=self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def entrada(self, persona=None, recinto=None, entrada=None, salida=None):
        obj = RegistroAcceso.objects.create(persona=persona or self.p, recinto=recinto or self.a,
                                           motivo_visita="visita_general", metodo_verificacion="manual", comentario="Prueba")
        RegistroAcceso.objects.filter(pk=obj.pk).update(fecha_hora_entrada=entrada or self.midnight + timedelta(hours=8),
                                                         fecha_hora_salida=salida)
        return obj

    def vehiculo(self):
        return RegistroVehiculo.objects.create(persona="Conductor ficticio", patente="TEST001",
            tipo_vehiculo="automovil", motivo_visita="visita_general", comentario="Prueba", recinto=self.a)

    def autorizacion(self, **kw):
        datos = dict(persona=self.p, recinto=self.a, creada_por=self.admin, motivo="Prueba",
                     vigencia_desde=self.now-timedelta(hours=1), vigencia_hasta=self.now+timedelta(hours=1))
        datos.update(kw)
        return AutorizacionAcceso.objects.create(**datos)

    def test_seis_reportes_renderizan_y_excel_vacio(self):
        for reporte in ("personas", "vehiculos", "ocupacion", "autorizaciones", "qr", "whatsapp"):
            with self.subTest(reporte=reporte):
                res = self.client.get(self.url, {"reporte": reporte})
                self.assertContains(res, "Exportar Excel")
                self.assertContains(res, "No hay registros")
                self.assertIn("sidebar_navigation", res.context)
                excel = self.client.get(self.url, {"reporte": reporte, "formato": "xlsx"})
                self.assertEqual(excel.status_code, 200)
                wb = load_workbook(BytesIO(excel.content))
                self.assertEqual(wb["Registros"].max_row, 1)
                self.assertIn("Consulta", wb.sheetnames)
                wb.close()

    def test_ingresos_y_salidas_incluyen_entradas_del_dia_anterior(self):
        self.entrada(entrada=self.midnight-timedelta(hours=2), salida=self.midnight+timedelta(hours=1))
        self.entrada(persona=self.p2, entrada=self.midnight+timedelta(hours=7))
        self.entrada(recinto=self.b, entrada=self.now+timedelta(hours=1))
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["page_obj"].paginator.count, 2)
        self.assertEqual(dict(r.context["resultado"].indicadores),
                         {"Ingresos": 1, "Salidas": 1, "Personas únicas": 2, "Permanencia promedio": "3 h 00 min"})

    def test_filtro_recinto_tipo_empresa(self):
        self.entrada()
        self.entrada(persona=self.p2, recinto=self.b)
        r = self.client.get(self.url, {"recinto": self.a.pk, "tipo":"empleado", "empresa":"alfa"})
        self.assertEqual(r.context["page_obj"].paginator.count, 1)
        self.assertContains(r, "=2+2")
        self.assertNotContains(r, self.p2.nombre)
        r = self.client.get(self.url, {"tipo":"visitante", "empresa":"Alfa"})
        self.assertEqual(r.context["page_obj"].paginator.count, 0)

    def test_ocupacion_personas_y_vehiculos(self):
        self.entrada(entrada=self.midnight-timedelta(days=2))
        self.vehiculo()
        r = self.client.get(self.url, {"reporte":"ocupacion"})
        self.assertEqual(dict(r.context["resultado"].indicadores), {"Personas dentro":1,"Vehículos dentro":1})
        self.assertEqual(r.context["page_obj"].paginator.count, 1)
        r = self.client.get(self.url, {"reporte":"ocupacion","elemento":"vehiculos"})
        self.assertContains(r,"TEST001")
        self.assertNotContains(r, "=2+2")

    def test_autorizaciones_overlap_y_estados(self):
        self.autorizacion()
        self.autorizacion(revocada_at=self.now)
        self.autorizacion(vigencia_desde=self.now+timedelta(hours=1),vigencia_hasta=self.now+timedelta(hours=2))
        self.autorizacion(vigencia_desde=self.now-timedelta(hours=3),vigencia_hasta=self.now-timedelta(hours=1))
        r = self.client.get(self.url, {"reporte":"autorizaciones"})
        estados = dict(r.context["resultado"].indicadores)
        self.assertEqual((estados["Vigente"], estados["Revocada"], estados["Programada"], estados["Vencida"]), (1,1,1,1))
        r = self.client.get(self.url, {"reporte":"autorizaciones","estado":"revocada"})
        self.assertEqual(r.context["page_obj"].paginator.count,1)

    def test_qr_y_whatsapp_no_filtran_secretos(self):
        a = self.autorizacion(token_hash="a"*64)
        EventoAccesoQR.objects.create(autorizacion=a, usuario=self.admin, recinto=self.a,
                                     accion="validacion", resultado="valido", detalle="DETALLE_PRIVADO")
        IntentoEnvioWhatsApp.objects.create(autorizacion=a, usuario=self.admin, estado="aceptado",
                                           simulacion=False, telefono_final="1234", whatsapp_message_id="MSG_PRIVADO")
        for reporte, secretos in (("qr", ["DETALLE_PRIVADO","a"*64]), ("whatsapp", ["1234", "MSG_PRIVADO"])):
            r = self.client.get(self.url, {"reporte":reporte,"desde":"2026-12-28", "hasta":"2026-12-29"})
            # La hora exacta del reloj se excluye del límite superior; retrofechar.
            if reporte == "qr":
                EventoAccesoQR.objects.update(fecha_hora=self.now-timedelta(minutes=1))
            else:
                IntentoEnvioWhatsApp.objects.update(creado_at=self.now-timedelta(minutes=1))
            r = self.client.get(self.url, {"reporte":reporte})
            self.assertEqual(r.context["page_obj"].paginator.count,1)
            for secreto in secretos:
                self.assertNotContains(r,secreto)
            excel = self.client.get(self.url, {"reporte":reporte,"formato":"xlsx"})
            wb = load_workbook(BytesIO(excel.content))
            self.assertEqual(wb["Registros"].max_row,2)
            valores = str(list(wb["Registros"].values))
            for secreto in secretos:
                self.assertNotIn(secreto,valores)
            wb.close()

    def test_excel_todas_las_paginas_filtros_y_texto_seguro(self):
        # Cerrados para permitir reiterados accesos de la misma persona.
        for i in range(27):
            self.entrada(entrada=self.midnight+timedelta(minutes=i), salida=self.midnight+timedelta(hours=1,minutes=i))
        self.entrada(persona=self.p2, recinto=self.b)
        params = {"recinto": self.a.pk, "page":2}
        r = self.client.get(self.url, params)
        self.assertEqual(r.context["page_obj"].paginator.count,27)
        self.assertEqual(len(r.context["filas"]),2)
        r = self.client.get(self.url, {**params,"formato":"xlsx"})
        wb = load_workbook(BytesIO(r.content))
        ws = wb["Registros"]
        self.assertEqual(ws.max_row,28)
        self.assertEqual(ws["A2"].value,"=2+2")
        self.assertEqual(ws["A2"].data_type,"s")
        self.assertIsInstance(ws["F2"].value,datetime)
        self.assertIsInstance(ws["H2"].value,timedelta)
        self.assertEqual(ws["H2"].value,timedelta(hours=1))
        self.assertEqual(ws.freeze_panes,"A2")
        wb.close()

    def test_filtros_invalidos_no_consultan(self):
        with patch("acceso_obra.reportes.construir_reporte") as construir:
            for params in ({"recinto":"999999"}, {"desde":"2026-12-30"}, {"hasta":"0001-01-01"}, {"tipo":"inválido"}, {"desde":"9999-12-30"}):
                response = self.client.get(self.url, params)
                self.assertContains(response,"Revisa los filtros")
                self.assertEqual(self.client.get(self.url, {**params,"formato":"xlsx"}).status_code,400)
            construir.assert_not_called()
        self.assertEqual(self.client.get(self.url,{"reporte":"inexistente"}).status_code,400)

    def test_no_superuser_no_tiene_acceso_y_menu_respeta_permisos(self):
        request = RequestFactory().get("/admin/")
        request.user = self.staff
        menu = menu_admin(request)
        self.assertFalse(any(item["title"]=="Reportes" for grupo in menu for item in grupo["items"]))
        self.staff.user_permissions.add(Permission.objects.get(codename="view_recinto"))
        request.user = get_user_model().objects.get(pk=self.staff.pk)
        menu = menu_admin(request)
        self.assertNotIn(reverse("admin:acceso_obra_recinto_changelist"),
                      {item["link"] for grupo in menu for item in grupo["items"]})
        self.assertNotIn(reverse("admin:acceso_obra_personaacceso_changelist"),
                         {item["link"] for grupo in menu for item in grupo["items"]})
        self.client.force_login(self.staff)
        for formato in ("","xlsx"):
            self.assertEqual(self.client.get(self.url,{"formato":formato}).status_code,403)
        self.client.force_login(self.guard)
        self.assertEqual(self.client.get(self.url).status_code,302)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code,302)

    def test_menu_todos_modelos_y_grupos_desplegables(self):
        request = RequestFactory().get("/admin/")
        request.user = self.admin
        menu = menu_admin(request)
        esperados = {m["admin_url"] or m.get("add_url") for a in admin.site.get_app_list(request) for m in a["models"]
                     if m.get("admin_url") or m.get("add_url")}
        presentados = {item["link"] for grupo in menu for item in grupo["items"]}
        self.assertTrue(esperados <= presentados)
        self.assertIn(self.url,presentados)
        self.assertTrue(all(g["collapsible"] for g in menu if g.get("title")))
        r = self.client.get(self.url)
        self.assertContains(r, "Control de acceso")
        self.assertContains(r, "Guardias y turnos")
        self.assertContains(r, "navigationOpen")

    def test_export_limite_y_solo_get(self):
        self.entrada()
        with patch("acceso_obra.reportes.MAX_EXPORT",0):
            r = self.client.get(self.url,{"formato":"xlsx"})
            self.assertContains(r,"Reduce los filtros",status_code=400)
        self.assertEqual(self.client.post(self.url).status_code,405)
