import base64
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

import requests
from PIL import Image
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from acceso_obra.models import AutorizacionAcceso, IntentoEnvioWhatsApp, PersonaAcceso, Recinto
from acceso_obra.services.autorizaciones import emitir_qr
from acceso_obra.services.whatsapp import enviar_autorizacion, imagen_whatsapp
from acceso_obra.services.qr import generar_token

URL = "https://example.invalid/webhook/orionsecurity/enviar-qr"


def respuesta(status, datos, estado, codigo, message_id=None):
    r = requests.Response()
    r.status_code = status
    import json
    r._content = json.dumps(dict(contrato=1, solicitud_id=datos["solicitud_id"],
        autorizacion_id=datos["autorizacion_id"], estado=estado, codigo=codigo,
        whatsapp_message_id=message_id)).encode()
    return r


@override_settings(ORION_WHATSAPP_WEBHOOK_URL=URL, ORION_WHATSAPP_API_KEY="test-only",
                   ORION_WHATSAPP_REAL_ENABLED=True)
class WhatsAppTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser("whatsapp_admin", password="test-only")
        cls.guard = get_user_model().objects.create_user("whatsapp_guard", password="test-only")
        cls.recinto = Recinto.objects.create(nombre="Obra prueba", codigo="WSP")
        cls.persona = PersonaAcceso.objects.create(nombre="Colaborador prueba",
            identificacion="123456785", telefono="+56912345678", tipo_persona="empleado", es_interno=True)

    def setUp(self):
        self.auth = AutorizacionAcceso.objects.create(persona=self.persona, recinto=self.recinto,
            vigencia_desde=timezone.now()+timedelta(days=1),
            vigencia_hasta=timezone.now()+timedelta(days=1,hours=8),
            creada_por=self.admin, motivo="Trabajo autorizado")

    def mock_envio(self, status, estado, codigo, wamid=None):
        def responder(url, **kwargs):
            return respuesta(status, kwargs["json"], estado, codigo, wamid)
        return patch("acceso_obra.services.whatsapp.requests.post", side_effect=responder)

    def test_imagen_horizontal(self):
        with Image.open(BytesIO(base64.b64decode(imagen_whatsapp(generar_token())))) as img:
            self.assertEqual(img.size, (1200, 630))
            self.assertEqual(img.getpixel((0,0)), (255,255,255))
            self.assertGreater(sum(img.histogram()[:1]), 0)

    def test_simulacion_no_emite_ni_consume(self):
        with self.mock_envio(200,"simulado","simulacion_correcta") as post:
            intento = enviar_autorizacion(self.auth.pk,self.admin)
        self.auth.refresh_from_db()
        self.assertEqual(intento.estado, "simulado")
        self.assertTrue(intento.simulacion)
        self.assertIsNone(self.auth.token_hash)
        self.assertEqual(self.auth.estado_envio,"pendiente")
        self.assertEqual(post.call_args.args[0], URL)
        self.assertEqual(post.call_args.kwargs["headers"], {"X-Orion-Key":"test-only"})
        self.assertTrue(post.call_args.kwargs["json"]["simular"])
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertEqual(intento.telefono_final,"5678")

    def test_real_aceptado(self):
        with self.mock_envio(200,"aceptado","meta_aceptado","wamid.test") as post:
            intento = enviar_autorizacion(self.auth.pk,self.admin,simular=False)
        self.auth.refresh_from_db()
        self.assertEqual(intento.estado,"aceptado")
        self.assertEqual(self.auth.estado_envio,"enviado")
        self.assertEqual(self.auth.whatsapp_message_id,"wamid.test")
        self.assertIsNotNone(self.auth.enviada_at)
        self.assertEqual(len(self.auth.token_hash),64)
        self.assertFalse(post.call_args.kwargs["json"]["simular"])

    def test_duplicado_real_bloqueado(self):
        with self.mock_envio(200,"aceptado","meta_aceptado","wamid.test") as post:
            enviar_autorizacion(self.auth.pk,self.admin,simular=False)
            with self.assertRaises(ValidationError):
                enviar_autorizacion(self.auth.pk,self.admin,simular=False)
        self.assertEqual(post.call_count,1)

    def test_rechazo_explicito_permite_reintento(self):
        with self.mock_envio(502,"rechazado","meta_rechazo"):
            intento = enviar_autorizacion(self.auth.pk,self.admin,simular=False)
        self.auth.refresh_from_db()
        self.assertEqual(intento.estado,"rechazado")
        self.assertEqual(self.auth.estado_envio,"error")
        self.assertIsNone(self.auth.token_hash)
        with self.mock_envio(200,"aceptado","meta_aceptado","wamid.retry"):
            enviar_autorizacion(self.auth.pk,self.admin,simular=False)
        self.assertEqual(self.auth.intentos_whatsapp.count(),2)

    def test_timeout_incierto_sin_reintento(self):
        with patch("acceso_obra.services.whatsapp.requests.post", side_effect=requests.Timeout) as post:
            intento=enviar_autorizacion(self.auth.pk,self.admin,simular=False)
            self.auth.refresh_from_db()
            self.assertEqual(intento.estado,"incierto")
            self.assertEqual(self.auth.estado_envio,"incierto")
            self.assertIsNotNone(self.auth.token_hash)
            with self.assertRaises(ValidationError):
                enviar_autorizacion(self.auth.pk,self.admin,simular=False)
            with self.assertRaises(ValidationError):
                emitir_qr(self.auth.pk,self.admin,reemitir=True)
        self.assertEqual(post.call_count,1)

    def test_respuesta_correlacion_incorrecta(self):
        def responder(url, **kwargs):
            d=dict(kwargs["json"], solicitud_id="otro")
            return respuesta(200,d,"aceptado","meta_aceptado","wamid.test")
        with patch("acceso_obra.services.whatsapp.requests.post",side_effect=responder):
            intento=enviar_autorizacion(self.auth.pk,self.admin,simular=False)
        self.assertEqual(intento.estado,"incierto")

    def test_real_deshabilitado(self):
        with self.settings(ORION_WHATSAPP_REAL_ENABLED=False), patch("acceso_obra.services.whatsapp.requests.post") as post:
            with self.assertRaises(ValidationError):
                enviar_autorizacion(self.auth.pk,self.admin,simular=False)
        post.assert_not_called()
        self.assertFalse(IntentoEnvioWhatsApp.objects.exists())

    def test_sin_configuracion(self):
        with self.settings(ORION_WHATSAPP_API_KEY=""), patch("acceso_obra.services.whatsapp.requests.post") as post:
            with self.assertRaises(ValidationError):
                enviar_autorizacion(self.auth.pk,self.admin)
        post.assert_not_called()

    def test_sin_permiso(self):
        with patch("acceso_obra.services.whatsapp.requests.post") as post:
            with self.assertRaises(PermissionDenied):
                enviar_autorizacion(self.auth.pk,self.guard)
        post.assert_not_called()

    def test_telefono_invalido(self):
        self.persona.telefono="123"
        self.persona.save(update_fields=["telefono"])
        with patch("acceso_obra.services.whatsapp.requests.post") as post:
            with self.assertRaises(ValidationError):
                enviar_autorizacion(self.auth.pk,self.admin)
        post.assert_not_called()

    def test_autorizacion_revocada(self):
        self.auth.revocada_at=timezone.now()
        self.auth.save(update_fields=["revocada_at"])
        with self.assertRaises(ValidationError):
            enviar_autorizacion(self.auth.pk,self.admin)

    def test_qr_manual_no_se_reemplaza(self):
        emitir_qr(self.auth.pk,self.admin)
        self.auth.refresh_from_db()
        anterior=self.auth.token_hash
        with patch("acceso_obra.services.whatsapp.requests.post") as post:
            with self.assertRaises(ValidationError):
                enviar_autorizacion(self.auth.pk,self.admin,simular=False)
        post.assert_not_called()
        self.auth.refresh_from_db()
        self.assertEqual(self.auth.token_hash,anterior)

    def test_reemision_bloqueada_mientras_procesando(self):
        def responder(url, **kwargs):
            self.auth.refresh_from_db()
            self.assertEqual(self.auth.estado_envio,"procesando")
            with self.assertRaises(ValidationError):
                emitir_qr(self.auth.pk,self.admin,reemitir=True)
            return respuesta(200,kwargs["json"],"aceptado","meta_aceptado","wamid.test")
        with patch("acceso_obra.services.whatsapp.requests.post",side_effect=responder):
            enviar_autorizacion(self.auth.pk,self.admin,simular=False)

    def test_admin_confirmacion_previa(self):
        self.client.force_login(self.admin)
        with patch("acceso_obra.services.whatsapp.requests.post") as post:
            r=self.client.post(reverse("admin:acceso_obra_autorizacionacceso_changelist"),
                {"action":"enviar_whatsapp","_selected_action":str(self.auth.pk),"index":"0"})
            self.assertEqual(r.status_code,200)
            self.assertContains(r,"Confirmar envío real")
            post.assert_not_called()
        self.assertFalse(IntentoEnvioWhatsApp.objects.exists())

    def test_admin_simulacion(self):
        self.client.force_login(self.admin)
        with self.mock_envio(200,"simulado","simulacion_correcta"):
            r=self.client.post(reverse("admin:acceso_obra_autorizacionacceso_changelist"),
                {"action":"simular_whatsapp","_selected_action":str(self.auth.pk),"index":"0"})
        self.assertEqual(r.status_code,302)
        self.assertEqual(IntentoEnvioWhatsApp.objects.get().estado,"simulado")

    def test_respuesta_sin_contrato_incierta(self):
        r=requests.Response()
        r.status_code=403
        r._content=b"Forbidden"
        with patch("acceso_obra.services.whatsapp.requests.post",return_value=r):
            intento=enviar_autorizacion(self.auth.pk,self.admin,simular=False)
        self.assertEqual(intento.estado,"incierto")
