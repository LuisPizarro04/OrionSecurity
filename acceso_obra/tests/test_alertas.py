from datetime import datetime, time, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from acceso_obra.models import (
    AutorizacionAcceso, EventoAccesoQR, IntentoEnvioWhatsApp, PersonaAcceso,
    Recinto, RegistroAcceso, RegistroVehiculo, SupervisorRecinto,
)


class AlertasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser("alert_admin", password="test-only")
        cls.supervisor = User.objects.create_user("alert_supervisor", is_staff=True)
        cls.staff = User.objects.create_user("alert_staff", is_staff=True)
        cls.guardia = User.objects.create_user("alert_guardia")
        cls.a = Recinto.objects.create(nombre="ALFA", codigo="AL-A", hora_cierre=time(19))
        cls.b = Recinto.objects.create(nombre="AJENO", codigo="AL-B", hora_cierre=time(22))
        perfil = SupervisorRecinto.objects.create(usuario=cls.supervisor)
        perfil.recintos.add(cls.a)
        cls.ahora = datetime(2026, 12, 30, 20, 0, tzinfo=ZoneInfo("America/Santiago"))

    def setUp(self):
        self.client.force_login(self.supervisor)
        self.url = reverse("orion_alertas")
        # Solo congelar la hora de lectura del módulo, no las fechas automáticas de creación.
        self.reloj = patch("acceso_obra.alertas.timezone.now", return_value=self.ahora)
        self.reloj.start()
        self.addCleanup(self.reloj.stop)

    def persona(self, codigo):
        return PersonaAcceso.objects.create(nombre=codigo, identificacion=codigo, tipo_persona="empleado")

    def ingreso(self, codigo, recinto, entrada, salida=None, autorizacion=None):
        obj = RegistroAcceso.objects.create(persona=autorizacion.persona if autorizacion else self.persona(codigo),
            recinto=recinto, motivo_visita="visita_general", metodo_verificacion="manual",
            comentario="", autorizacion=autorizacion)
        RegistroAcceso.objects.filter(pk=obj.pk).update(fecha_hora_entrada=entrada, fecha_hora_salida=salida)
        return obj

    def vehiculo(self, patente, recinto, horas, cerrado=False):
        obj = RegistroVehiculo.objects.create(persona="Conductor", patente=patente, recinto=recinto,
            tipo_vehiculo="automovil", motivo_visita="visita_general", comentario="")
        RegistroVehiculo.objects.filter(pk=obj.pk).update(fecha_hora_entrada=self.ahora-timedelta(hours=horas),
            fecha_hora_salida=self.ahora if cerrado else None)
        return obj

    def auth(self, codigo, recinto, inicio=-1, fin=5, estado="pendiente", **kwargs):
        return AutorizacionAcceso.objects.create(persona=self.persona(codigo), recinto=recinto,
            creada_por=self.admin, vigencia_desde=self.ahora+timedelta(hours=inicio),
            vigencia_hasta=self.ahora+timedelta(hours=fin), motivo="Prueba", estado_envio=estado, **kwargs)

    def evento(self, recinto, resultado="utilizado", horas=1, auth=None, accion="validacion"):
        obj = EventoAccesoQR.objects.create(recinto=recinto, usuario=self.admin, resultado=resultado,
            autorizacion=auth, accion=accion, detalle="NO_PUBLICAR_DETALLE")
        EventoAccesoQR.objects.filter(pk=obj.pk).update(fecha_hora=self.ahora-timedelta(hours=horas))
        return obj

    def counts(self, respuesta):
        self.assertEqual(respuesta.status_code, 200)
        return {t["id"]: t["cantidad"] for t in respuesta.context["tarjetas"]}

    def test_personas_cierre_margen_y_jornada_anterior(self):
        self.ingreso("DENTRO", self.a, self.ahora-timedelta(hours=2))
        self.ingreso("RECIENTE", self.a, self.ahora-timedelta(minutes=10))
        self.ingreso("CERRADO", self.a, self.ahora-timedelta(hours=4), self.ahora)
        self.ingreso("AYER", self.a, self.ahora-timedelta(days=1))
        self.ingreso("OTROHORARIO", self.b, self.ahora-timedelta(hours=4))
        self.client.force_login(self.admin)
        r = self.client.get(self.url)
        self.assertEqual(self.counts(r)["personas"], 2)
        self.assertContains(r, "DENTRO")
        self.assertContains(r, "AYER")
        self.assertNotContains(r, "OTROHORARIO")

    def test_persona_autorizacion_extraordinaria_vigente(self):
        auth = self.auth("EXTENDIDA", self.a, consumida_at=self.ahora-timedelta(hours=2))
        self.ingreso("EXTENDIDA", self.a, self.ahora-timedelta(hours=2), autorizacion=auth)
        self.assertEqual(self.counts(self.client.get(self.url))["personas"], 0)
        AutorizacionAcceso.objects.filter(pk=auth.pk).update(vigencia_hasta=self.ahora-timedelta(minutes=30))
        self.assertEqual(self.counts(self.client.get(self.url))["personas"], 1)

    def test_vehiculos_limite_y_salidas(self):
        self.vehiculo("ALRT01", self.a, 8)
        self.vehiculo("ALRT02", self.a, 7.99)
        self.vehiculo("ALRT03", self.a, 12, cerrado=True)
        self.vehiculo("ALRT04", self.b, 10)
        r = self.client.get(self.url)
        self.assertEqual(self.counts(r)["vehiculos"], 1)
        self.assertContains(r, "ALRT01")
        self.assertNotContains(r, "ALRT04")

    def test_qr_ventana_y_eventos_cruzados(self):
        otra = self.auth("PERSONA_AJENA", self.b)
        self.evento(self.a)
        self.evento(self.a, "expirado", horas=24)
        self.evento(self.a, horas=25)
        self.evento(self.a, "valido")
        self.evento(self.a, "error", accion="emision")
        self.evento(self.a, "recinto_incorrecto", auth=otra)
        self.evento(self.b)
        r = self.client.get(self.url)
        self.assertEqual(self.counts(r)["qr"], 2)
        self.assertNotContains(r, "PERSONA_AJENA")
        self.assertNotContains(r, "NO_PUBLICAR_DETALLE")
        self.assertContains(r, "QR utilizado")

    def test_whatsapp_estados_vigentes_sin_duplicar_simulaciones(self):
        self.auth("ERRORREAL", self.a, estado="error")
        self.auth("INCIERTOREAL", self.a, estado="incierto")
        self.auth("PENDIENTE", self.a, inicio=2)
        self.auth("FUTURO", self.a, inicio=3)
        self.auth("ENVIADO", self.a, estado="enviado")
        self.auth("EMITIDO", self.a, token_hash="a"*64)
        self.auth("REVOCADO", self.a, estado="error", revocada_at=self.ahora)
        self.auth("VENCIDO", self.a, inicio=-3, fin=-1, estado="error")
        self.auth("CONSUMIDO", self.a, estado="error", consumida_at=self.ahora)
        sim = self.auth("SIMULACION", self.a, inicio=3)
        IntentoEnvioWhatsApp.objects.create(autorizacion=sim, usuario=self.admin, simulacion=True, estado="incierto")
        self.auth("AJENA", self.b, estado="error")
        r = self.client.get(self.url, {"categoria":"whatsapp"})
        self.assertEqual(self.counts(r)["whatsapp"], 3)
        self.assertNotContains(r, "SIMULACION")
        self.assertNotContains(r, "AJENA")

    def test_whatsapp_procesando_atrasado(self):
        a = self.auth("BLOQUEADO", self.a, estado="procesando")
        intento = IntentoEnvioWhatsApp.objects.create(autorizacion=a, usuario=self.admin, simulacion=False)
        self.assertEqual(self.counts(self.client.get(self.url))["whatsapp"], 0)
        IntentoEnvioWhatsApp.objects.filter(pk=intento.pk).update(creado_at=self.ahora-timedelta(minutes=10))
        self.assertEqual(self.counts(self.client.get(self.url))["whatsapp"], 1)

    def test_filtro_scope_y_perfil_revocado(self):
        self.assertEqual(self.client.get(self.url, {"recinto":self.b.pk}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {"categoria":"otra"}).status_code, 400)
        SupervisorRecinto.objects.filter(usuario=self.supervisor).update(activo=False)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_guardia_staff_y_anonimo(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.guardia)
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_paginacion_y_enlace(self):
        for _ in range(27):
            self.evento(self.a)
        r = self.client.get(self.url)
        self.assertEqual(len(r.context["secciones"][2]["filas"]), 5)
        r = self.client.get(self.url, {"categoria":"qr", "page":2})
        filas = r.context["secciones"][0]["filas"]
        self.assertEqual(len(filas), 2)
        self.assertEqual(self.client.get(filas[0]["url"]).status_code, 200)

    def test_solo_lectura_y_sin_envio(self):
        a = self.auth("SIN_ENVIO", self.a)
        with patch("requests.post") as post:
            self.assertEqual(self.client.get(self.url).status_code, 200)
            self.assertEqual(self.client.post(self.url, {}).status_code, 405)
            post.assert_not_called()
        a.refresh_from_db()
        self.assertEqual(a.estado_envio, "pendiente")
        self.assertIsNone(a.token_hash)
        self.assertFalse(IntentoEnvioWhatsApp.objects.exists())

    def test_salida_elimina_alerta(self):
        registro = self.ingreso("SALIDA", self.a, self.ahora-timedelta(hours=3))
        self.assertEqual(self.counts(self.client.get(self.url))["personas"], 1)
        RegistroAcceso.objects.filter(pk=registro.pk).update(fecha_hora_salida=self.ahora)
        self.assertEqual(self.counts(self.client.get(self.url))["personas"], 0)
