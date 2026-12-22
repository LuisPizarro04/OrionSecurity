
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.utils import timezone

from acceso_obra.models import (
    Recinto,
    PersonaAcceso,
    AutorizacionAcceso,
    RegistroAcceso,
    EventoAccesoQR,
)

from guardias.models import Guardia

from acceso_obra.services.autorizaciones import (
    emitir_qr,
    validar_qr,
    confirmar_ingreso,
    revocar_autorizacion,
)

from acceso_obra.services.qr import (
    generar_token,
    calcular_hash,
    construir_payload,
)


class AutorizacionesTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.admin = User.objects.create_superuser(
            username="admin_test",
            email="admin@example.com",
            password="test-password",
        )

        cls.usuario_guardia = User.objects.create_user(
            username="guardia_test",
            password="test-password",
        )

        cls.recinto = Recinto.objects.create(
            nombre="Recinto Test",
            codigo="REC-TEST-01",
        )

        cls.otro_recinto = Recinto.objects.create(
            nombre="Otro Recinto",
            codigo="REC-TEST-02",
        )

        cls.guardia = Guardia.objects.create(
            user=cls.usuario_guardia,
            dni="TEST-G001",
            tipo_contrato="indefinido",
            recinto_asignado=cls.recinto,
        )

        cls.persona = PersonaAcceso.objects.create(
            nombre="Persona de prueba",
            identificacion="TEST12345678",
            tipo_persona="empleado",
            empresa="Empresa Test",
        )

    def setUp(self):
        ahora = timezone.now()

        self.autorizacion = (
            AutorizacionAcceso.objects.create(
                persona=self.persona,
                recinto=self.recinto,
                vigencia_desde=ahora - timedelta(hours=1),
                vigencia_hasta=ahora + timedelta(hours=2),
                motivo="Trabajo extraordinario",
                creada_por=self.admin,
            )
        )

    def emitir_payload(self, reemitir=False):
        token = generar_token()

        with patch(
            "acceso_obra.services.autorizaciones.generar_token",
            return_value=token,
        ):
            emitir_qr(
                self.autorizacion.pk,
                self.admin,
                reemitir=reemitir,
            )

        self.autorizacion.refresh_from_db()

        return construir_payload(token)

    # EMISIÓN

    def test_emitir_qr(self):
        payload = self.emitir_payload()
        token = payload.split(":", 1)[1]

        self.assertEqual(
            self.autorizacion.token_hash,
            calcular_hash(token),
        )

        self.assertNotEqual(
            self.autorizacion.token_hash,
            token,
        )

        self.assertTrue(
            EventoAccesoQR.objects.filter(
                autorizacion=self.autorizacion,
                accion="emision",
                resultado="exitoso",
            ).exists()
        )

    def test_emision_duplicada(self):
        self.emitir_payload()

        with self.assertRaises(ValidationError):
            emitir_qr(
                self.autorizacion.pk,
                self.admin,
            )

    def test_regeneracion_invalida_qr_anterior(self):
        anterior = self.emitir_payload()
        nuevo = self.emitir_payload(reemitir=True)

        self.assertNotEqual(anterior, nuevo)

        respuesta = validar_qr(
            anterior,
            self.usuario_guardia,
        )

        self.assertEqual(
            respuesta["codigo"],
            "no_encontrado",
        )

        self.assertTrue(
            validar_qr(
                nuevo,
                self.usuario_guardia,
            )["valido"]
        )

    def test_emision_sin_permiso(self):
        with self.assertRaises(PermissionDenied):
            emitir_qr(
                self.autorizacion.pk,
                self.usuario_guardia,
            )

    # VALIDACIÓN

    def test_validar_qr(self):
        payload = self.emitir_payload()

        respuesta = validar_qr(
            payload,
            self.usuario_guardia,
        )

        self.assertTrue(respuesta["valido"])
        self.assertEqual(respuesta["codigo"], "valido")

        self.assertEqual(
            respuesta["persona"]["identificacion"],
            "********5678",
        )

        self.autorizacion.refresh_from_db()

        self.assertIsNone(
            self.autorizacion.consumida_at
        )

    def test_qr_invalido(self):
        respuesta = validar_qr(
            "CODIGO-INVALIDO",
            self.usuario_guardia,
        )

        self.assertFalse(respuesta["valido"])
        self.assertEqual(respuesta["codigo"], "invalido")

    def test_qr_desconocido(self):
        payload = construir_payload(generar_token())

        respuesta = validar_qr(
            payload,
            self.usuario_guardia,
        )

        self.assertEqual(
            respuesta["codigo"],
            "no_encontrado",
        )

    def test_usuario_sin_guardia(self):
        payload = self.emitir_payload()

        respuesta = validar_qr(payload, self.admin)

        self.assertEqual(
            respuesta["codigo"],
            "no_autorizado",
        )

    def test_usuario_anonimo(self):
        with self.assertRaises(PermissionDenied):
            validar_qr(
                "CODIGO-INVALIDO",
                AnonymousUser(),
            )

    def test_usuario_inactivo(self):
        payload = self.emitir_payload()

        self.usuario_guardia.is_active = False
        self.usuario_guardia.save(
            update_fields=["is_active"]
        )

        with self.assertRaises(PermissionDenied):
            validar_qr(
                payload,
                self.usuario_guardia,
            )

    def test_recinto_incorrecto(self):
        payload = self.emitir_payload()

        self.guardia.recinto_asignado = self.otro_recinto
        self.guardia.save(
            update_fields=["recinto_asignado"]
        )

        respuesta = validar_qr(
            payload,
            self.usuario_guardia,
        )

        self.assertEqual(
            respuesta["codigo"],
            "recinto_incorrecto",
        )

        self.assertNotIn("persona", respuesta)

    def test_qr_expirado(self):
        payload = self.emitir_payload()
        ahora = timezone.now()

        AutorizacionAcceso.objects.filter(
            pk=self.autorizacion.pk
        ).update(
            vigencia_desde=ahora - timedelta(hours=2),
            vigencia_hasta=ahora - timedelta(hours=1),
        )

        respuesta = validar_qr(
            payload,
            self.usuario_guardia,
        )

        self.assertEqual(
            respuesta["codigo"],
            "expirado",
        )

    def test_qr_aun_no_vigente(self):
        payload = self.emitir_payload()
        ahora = timezone.now()

        AutorizacionAcceso.objects.filter(
            pk=self.autorizacion.pk
        ).update(
            vigencia_desde=ahora + timedelta(hours=1),
            vigencia_hasta=ahora + timedelta(hours=2),
        )

        respuesta = validar_qr(
            payload,
            self.usuario_guardia,
        )

        self.assertEqual(
            respuesta["codigo"],
            "no_vigente",
        )

    def test_persona_inactiva(self):
        payload = self.emitir_payload()

        self.persona.activo = False
        self.persona.save(update_fields=["activo"])

        respuesta = validar_qr(
            payload,
            self.usuario_guardia,
        )

        self.assertEqual(
            respuesta["codigo"],
            "inactivo",
        )

    def test_recinto_inactivo(self):
        payload = self.emitir_payload()

        self.recinto.activo = False
        self.recinto.save(update_fields=["activo"])

        respuesta = validar_qr(
            payload,
            self.usuario_guardia,
        )

        self.assertEqual(
            respuesta["codigo"],
            "no_autorizado",
        )

    # CONFIRMACIÓN Y CONSUMO

    def test_identidad_no_confirmada(self):
        payload = self.emitir_payload()

        for valor in (False, None, "true", 1):
            with self.subTest(valor=valor):
                respuesta = confirmar_ingreso(
                    payload,
                    self.usuario_guardia,
                    identidad_confirmada=valor,
                )

                self.assertEqual(
                    respuesta["codigo"],
                    "identidad_no_confirmada",
                )

        self.autorizacion.refresh_from_db()

        self.assertIsNone(
            self.autorizacion.consumida_at
        )

        self.assertFalse(
            RegistroAcceso.objects.filter(
                autorizacion=self.autorizacion
            ).exists()
        )

    def test_confirmar_ingreso(self):
        payload = self.emitir_payload()

        respuesta = confirmar_ingreso(
            payload,
            self.usuario_guardia,
            identidad_confirmada=True,
        )

        self.assertTrue(respuesta["exitoso"])

        self.assertEqual(
            respuesta["codigo"],
            "ingreso_registrado",
        )

        self.autorizacion.refresh_from_db()

        self.assertEqual(
            self.autorizacion.estado,
            "utilizada",
        )

        registro = RegistroAcceso.objects.get(
            autorizacion=self.autorizacion
        )

        self.assertEqual(registro.guardia, self.guardia)
        self.assertEqual(registro.persona, self.persona)
        self.assertEqual(registro.recinto, self.recinto)
        self.assertEqual(registro.metodo_verificacion, "qr")

        self.assertTrue(
            EventoAccesoQR.objects.filter(
                autorizacion=self.autorizacion,
                accion="confirmacion",
                resultado="ingreso_registrado",
            ).exists()
        )

    def test_qr_no_puede_reutilizarse(self):
        payload = self.emitir_payload()

        primera = confirmar_ingreso(
            payload,
            self.usuario_guardia,
            identidad_confirmada=True,
        )

        segunda = confirmar_ingreso(
            payload,
            self.usuario_guardia,
            identidad_confirmada=True,
        )

        self.assertTrue(primera["exitoso"])
        self.assertFalse(segunda["exitoso"])
        self.assertEqual(segunda["codigo"], "utilizado")

        self.assertEqual(
            RegistroAcceso.objects.filter(
                autorizacion=self.autorizacion
            ).count(),
            1,
        )

    def test_confirmacion_revalida_estado(self):
        payload = self.emitir_payload()

        self.assertTrue(
            validar_qr(
                payload,
                self.usuario_guardia,
            )["valido"]
        )

        revocar_autorizacion(
            self.autorizacion.pk,
            self.admin,
        )

        respuesta = confirmar_ingreso(
            payload,
            self.usuario_guardia,
            identidad_confirmada=True,
        )

        self.assertFalse(respuesta["exitoso"])
        self.assertEqual(respuesta["codigo"], "revocado")

    # REVOCACIÓN

    def test_revocar_autorizacion(self):
        payload = self.emitir_payload()

        revocar_autorizacion(
            self.autorizacion.pk,
            self.admin,
        )

        self.autorizacion.refresh_from_db()

        self.assertEqual(
            self.autorizacion.estado,
            "revocada",
        )

        self.assertEqual(
            self.autorizacion.revocada_por,
            self.admin,
        )

        respuesta = validar_qr(
            payload,
            self.usuario_guardia,
        )

        self.assertEqual(respuesta["codigo"], "revocado")

    def test_revocacion_duplicada(self):
        revocar_autorizacion(
            self.autorizacion.pk,
            self.admin,
        )

        with self.assertRaises(ValidationError):
            revocar_autorizacion(
                self.autorizacion.pk,
                self.admin,
            )

    def test_revocar_autorizacion_utilizada(self):
        payload = self.emitir_payload()

        confirmar_ingreso(
            payload,
            self.usuario_guardia,
            identidad_confirmada=True,
        )

        with self.assertRaises(ValidationError):
            revocar_autorizacion(
                self.autorizacion.pk,
                self.admin,
            )

    def test_revocacion_sin_permiso(self):
        with self.assertRaises(PermissionDenied):
            revocar_autorizacion(
                self.autorizacion.pk,
                self.usuario_guardia,
            )

    def test_regenerar_qr_revocado(self):
        self.emitir_payload()

        revocar_autorizacion(
            self.autorizacion.pk,
            self.admin,
        )

        with self.assertRaises(ValidationError):
            emitir_qr(
                self.autorizacion.pk,
                self.admin,
                reemitir=True,
            )

    # INTEGRIDAD TRANSACCIONAL

    def test_rollback_si_falla_registro(self):
        payload = self.emitir_payload()

        with patch(
            "acceso_obra.services.autorizaciones.RegistroAcceso.objects.create",
            side_effect=RuntimeError("Error simulado"),
        ):
            with self.assertRaises(RuntimeError):
                confirmar_ingreso(
                    payload,
                    self.usuario_guardia,
                    identidad_confirmada=True,
                )

        self.autorizacion.refresh_from_db()

        self.assertIsNone(
            self.autorizacion.consumida_at
        )

        self.assertFalse(
            RegistroAcceso.objects.filter(
                autorizacion=self.autorizacion
            ).exists()
        )

        self.assertTrue(
            validar_qr(
                payload,
                self.usuario_guardia,
            )["valido"]
        )

    def test_rollback_si_falla_auditoria(self):
        payload = self.emitir_payload()

        with patch(
            "acceso_obra.services.autorizaciones.registrar_evento",
            side_effect=RuntimeError("Error de auditoría"),
        ):
            with self.assertRaises(RuntimeError):
                confirmar_ingreso(
                    payload,
                    self.usuario_guardia,
                    identidad_confirmada=True,
                )

        self.autorizacion.refresh_from_db()

        self.assertIsNone(
            self.autorizacion.consumida_at
        )

        self.assertFalse(
            RegistroAcceso.objects.filter(
                autorizacion=self.autorizacion
            ).exists()
        )
