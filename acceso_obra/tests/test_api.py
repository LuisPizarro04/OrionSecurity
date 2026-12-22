
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from rest_framework.test import APITestCase, APIClient
from rest_framework import status

from acceso_obra.models import (
    Recinto,
    PersonaAcceso,
    AutorizacionAcceso,
    RegistroAcceso,
)

from guardias.models import Guardia

from acceso_obra.services.autorizaciones import emitir_qr

from acceso_obra.services.qr import (
    generar_token,
    construir_payload,
)


class QRAPITests(APITestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.admin = User.objects.create_superuser(
            username="admin_api",
            email="admin@example.com",
            password="test-password",
        )

        cls.usuario_guardia = User.objects.create_user(
            username="guardia_api",
            password="test-password",
        )

        cls.usuario_normal = User.objects.create_user(
            username="usuario_normal",
            password="test-password",
        )

        cls.recinto = Recinto.objects.create(
            nombre="Recinto API",
            codigo="REC-API-01",
        )

        cls.guardia = Guardia.objects.create(
            user=cls.usuario_guardia,
            dni="TEST-G-API",
            tipo_contrato="indefinido",
            recinto_asignado=cls.recinto,
        )

        cls.persona = PersonaAcceso.objects.create(
            nombre="Trabajador API",
            identificacion="TEST12345678",
            tipo_persona="empleado",
            empresa="Empresa Test",
        )

    def setUp(self):

        ahora = timezone.now()

        self.autorizacion = AutorizacionAcceso.objects.create(
            persona=self.persona,
            recinto=self.recinto,
            vigencia_desde=ahora - timedelta(hours=1),
            vigencia_hasta=ahora + timedelta(hours=2),
            motivo="Trabajo extraordinario",
            creada_por=self.admin,
        )

        token = generar_token()

        with patch(
            "acceso_obra.services.autorizaciones.generar_token",
            return_value=token,
        ):
            emitir_qr(
                self.autorizacion.pk,
                self.admin,
            )

        self.payload = construir_payload(token)

        self.url_validar = reverse("qr-validar")
        self.url_confirmar = reverse("qr-confirmar")

    def autenticar_guardia(self):

        self.client.force_login(
            self.usuario_guardia
        )

    # AUTENTICACIÓN Y PERMISOS

    def test_validar_sin_autenticacion(self):

        respuesta = self.client.post(
            self.url_validar,
            {"payload": self.payload},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_confirmar_sin_autenticacion(self):

        respuesta = self.client.post(
            self.url_confirmar,
            {
                "payload": self.payload,
                "identidad_confirmada": True,
            },
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_usuario_sin_perfil_guardia(self):

        self.client.force_login(
            self.usuario_normal
        )

        respuesta = self.client.post(
            self.url_validar,
            {"payload": self.payload},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_guardia_sin_recinto(self):

        self.guardia.recinto_asignado = None
        self.guardia.save(
            update_fields=["recinto_asignado"]
        )

        self.autenticar_guardia()

        respuesta = self.client.post(
            self.url_validar,
            {"payload": self.payload},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # VALIDACIÓN QR

    def test_validar_qr_correcto(self):

        self.autenticar_guardia()

        respuesta = self.client.post(
            self.url_validar,
            {"payload": self.payload},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_200_OK,
        )

        self.assertTrue(
            respuesta.data["valido"]
        )

        self.assertEqual(
            respuesta.data["codigo"],
            "valido",
        )

        self.assertEqual(
            respuesta.data["persona"]["nombre"],
            self.persona.nombre,
        )

        self.assertNotIn(
            "token_hash",
            respuesta.data,
        )

        self.autorizacion.refresh_from_db()

        self.assertIsNone(
            self.autorizacion.consumida_at
        )

    def test_validar_qr_invalido(self):

        self.autenticar_guardia()

        respuesta = self.client.post(
            self.url_validar,
            {"payload": "QR-INVALIDO"},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_200_OK,
        )

        self.assertFalse(
            respuesta.data["valido"]
        )

        self.assertEqual(
            respuesta.data["codigo"],
            "invalido",
        )

    def test_validar_sin_payload(self):

        self.autenticar_guardia()

        respuesta = self.client.post(
            self.url_validar,
            {},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_payload_demasiado_largo(self):

        self.autenticar_guardia()

        respuesta = self.client.post(
            self.url_validar,
            {"payload": "a" * 257},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    # CONFIRMACIÓN DE INGRESO

    def test_confirmar_ingreso_correcto(self):

        self.autenticar_guardia()

        respuesta = self.client.post(
            self.url_confirmar,
            {
                "payload": self.payload,
                "identidad_confirmada": True,
            },
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_201_CREATED,
        )

        self.assertTrue(
            respuesta.data["exitoso"]
        )

        self.assertEqual(
            respuesta.data["codigo"],
            "ingreso_registrado",
        )

        self.assertEqual(
            RegistroAcceso.objects.filter(
                autorizacion=self.autorizacion
            ).count(),
            1,
        )

    def test_confirmar_identidad_false(self):

        self.autenticar_guardia()

        respuesta = self.client.post(
            self.url_confirmar,
            {
                "payload": self.payload,
                "identidad_confirmada": False,
            },
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(
            respuesta.data["codigo"],
            "identidad_no_confirmada",
        )

        self.autorizacion.refresh_from_db()

        self.assertIsNone(
            self.autorizacion.consumida_at
        )

    def test_identidad_debe_ser_booleano(self):

        self.autenticar_guardia()

        for valor in ("true", 1, None, "false"):

            with self.subTest(valor=valor):

                respuesta = self.client.post(
                    self.url_confirmar,
                    {
                        "payload": self.payload,
                        "identidad_confirmada": valor,
                    },
                    format="json",
                )

                self.assertEqual(
                    respuesta.status_code,
                    status.HTTP_400_BAD_REQUEST,
                )

    def test_confirmar_dos_veces(self):

        self.autenticar_guardia()

        body = {
            "payload": self.payload,
            "identidad_confirmada": True,
        }

        primera = self.client.post(
            self.url_confirmar,
            body,
            format="json",
        )

        segunda = self.client.post(
            self.url_confirmar,
            body,
            format="json",
        )

        self.assertEqual(
            primera.status_code,
            status.HTTP_201_CREATED,
        )

        self.assertEqual(
            segunda.status_code,
            status.HTTP_409_CONFLICT,
        )

        self.assertEqual(
            segunda.data["codigo"],
            "utilizado",
        )

        self.assertEqual(
            RegistroAcceso.objects.filter(
                autorizacion=self.autorizacion
            ).count(),
            1,
        )

    # SEGURIDAD HTTP

    def test_endpoint_no_permite_get(self):

        self.autenticar_guardia()

        respuesta = self.client.get(
            self.url_validar
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def test_respuesta_no_cacheable(self):

        self.autenticar_guardia()

        respuesta = self.client.post(
            self.url_validar,
            {"payload": self.payload},
            format="json",
        )

        self.assertIn(
            "no-store",
            respuesta["Cache-Control"],
        )

    def test_proteccion_csrf(self):

        cliente = APIClient(
            enforce_csrf_checks=True
        )

        cliente.force_login(
            self.usuario_guardia
        )

        respuesta = cliente.post(
            self.url_confirmar,
            {
                "payload": self.payload,
                "identidad_confirmada": True,
            },
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertIn(
            "CSRF",
            str(respuesta.data),
        )

        self.autorizacion.refresh_from_db()

        self.assertIsNone(
            self.autorizacion.consumida_at
        )

    # PROTECCIÓN DE CRUD EXISTENTES

    def test_guardia_no_puede_consultar_crud(self):

        self.autenticar_guardia()

        respuesta = self.client.get(
            reverse("registroacceso-list")
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_admin_no_puede_crear_ingreso_qr_directo(self):

        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse("registroacceso-list"),
            {
                "persona_id": self.persona.pk,
                "motivo_visita": "trabajo_autorizado",
                "comentario": "Intento directo",
                "metodo_verificacion": "qr",
            },
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn(
            "metodo_verificacion",
            respuesta.data,
        )

        self.assertEqual(
            RegistroAcceso.objects.count(),
            0,
        )

    def test_admin_no_puede_modificar_registro_qr(self):

        self.autenticar_guardia()

        confirmacion = self.client.post(
            self.url_confirmar,
            {
                "payload": self.payload,
                "identidad_confirmada": True,
            },
            format="json",
        )

        self.assertEqual(
            confirmacion.status_code,
            status.HTTP_201_CREATED,
        )

        registro = RegistroAcceso.objects.get(
            autorizacion=self.autorizacion
        )

        self.client.force_login(self.admin)

        respuesta = self.client.patch(
            reverse(
                "registroacceso-detail",
                args=[registro.pk],
            ),
            {"comentario": "Modificación no permitida"},
            format="json",
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_admin_no_puede_eliminar_registro_qr(self):

        self.autenticar_guardia()

        confirmacion = self.client.post(
            self.url_confirmar,
            {
                "payload": self.payload,
                "identidad_confirmada": True,
            },
            format="json",
        )

        self.assertEqual(
            confirmacion.status_code,
            status.HTTP_201_CREATED,
        )

        registro = RegistroAcceso.objects.get(
            autorizacion=self.autorizacion
        )

        self.client.force_login(self.admin)

        respuesta = self.client.delete(
            reverse(
                "registroacceso-detail",
                args=[registro.pk],
            )
        )

        self.assertEqual(
            respuesta.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertTrue(
            RegistroAcceso.objects.filter(
                pk=registro.pk
            ).exists()
        )
