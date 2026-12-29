"""Pruebas adicionales de integridad de ingresos y concurrencia."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from time import monotonic, sleep
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import (
    IntegrityError, OperationalError, close_old_connections,
    connections, transaction,
)
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from acceso_obra.models import (
    AutorizacionAcceso, EventoAccesoQR, PersonaAcceso,
    Recinto, RegistroAcceso, RegistroVehiculo,
)
from acceso_obra.services.autorizaciones import confirmar_ingreso, emitir_qr
from acceso_obra.services.movimientos import (
    registrar_ingreso_persona, registrar_salida_persona,
)
from acceso_obra.services.qr import construir_payload, generar_token
from guardias.models import Guardia


class DatosIntegridadMixin:
    def setUp(self):
        super().setUp()
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username="admin_integridad", email="admin@example.com",
            password="test-password",
        )
        self.recinto = Recinto.objects.create(
            nombre="Recinto Integridad", codigo="INT-01",
        )
        self.otro_recinto = Recinto.objects.create(
            nombre="Otro recinto", codigo="INT-02",
        )
        self.persona = PersonaAcceso.objects.create(
            nombre="Persona de prueba", identificacion="TEST-INT-001",
            tipo_persona="visitante", es_interno=False,
        )
        self.usuarios = []
        for numero in (1, 2):
            usuario = User.objects.create_user(
                username=f"guardia_integridad_{numero}",
                password="test-password",
            )
            Guardia.objects.create(
                user=usuario, dni=f"TEST-INT-G{numero}",
                tipo_contrato="indefinido", recinto_asignado=self.recinto,
            )
            self.usuarios.append(usuario)
        self.usuario = self.usuarios[0]

    def crear_ingreso_persona(self, recinto=None):
        return RegistroAcceso.objects.create(
            persona=self.persona, recinto=recinto or self.recinto,
            motivo_visita="visita_general", metodo_verificacion="manual",
            comentario="Prueba", autorizado_por="Supervisor",
        )

    def crear_ingreso_vehiculo(self, patente="ABCD12", recinto=None):
        return RegistroVehiculo.objects.create(
            persona="Conductor de prueba", patente=patente,
            recinto=recinto or self.recinto, tipo_vehiculo="automovil",
            motivo_visita="visita_general", comentario="Prueba",
            autorizado_por="Supervisor",
        )

    def ingreso_manual(self, usuario=None):
        return registrar_ingreso_persona(
            usuario or self.usuario,
            identificacion=self.persona.identificacion,
            motivo_visita="visita_general",
            autorizado_por="Supervisor",
        )

    def crear_qr(self):
        ahora = timezone.now()
        autorizacion = AutorizacionAcceso.objects.create(
            persona=self.persona, recinto=self.recinto,
            vigencia_desde=ahora - timedelta(hours=1),
            vigencia_hasta=ahora + timedelta(hours=2),
            motivo="Trabajo autorizado", creada_por=self.admin,
        )
        token = generar_token()
        with patch(
            "acceso_obra.services.autorizaciones.generar_token",
            return_value=token,
        ):
            emitir_qr(autorizacion.pk, self.admin)
        return autorizacion, construir_payload(token)

    def confirmar(self, payload, usuario=None):
        return confirmar_ingreso(
            payload, usuario or self.usuario, identidad_confirmada=True,
        )

    def ingresos_activos(self):
        return RegistroAcceso.objects.filter(
            persona=self.persona, recinto=self.recinto,
            fecha_hora_salida__isnull=True,
        )


class IntegridadTests(DatosIntegridadMixin, TestCase):
    def test_persona_duplicada_rechazada_por_bd(self):
        self.crear_ingreso_persona()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_ingreso_persona()
        self.assertEqual(self.ingresos_activos().count(), 1)

    def test_persona_permitida_en_otro_recinto(self):
        self.crear_ingreso_persona()
        segundo = self.crear_ingreso_persona(self.otro_recinto)
        self.assertEqual(segundo.recinto_id, self.otro_recinto.pk)
        self.assertEqual(RegistroAcceso.objects.count(), 2)

    def test_persona_puede_reingresar_tras_salida(self):
        primero = self.crear_ingreso_persona()
        primero.fecha_hora_salida = timezone.now()
        primero.save(update_fields=["fecha_hora_salida"])
        segundo = self.crear_ingreso_persona()
        self.assertNotEqual(primero.pk, segundo.pk)
        self.assertEqual(self.ingresos_activos().count(), 1)

    def test_vehiculo_duplicado_rechazado_por_bd(self):
        self.crear_ingreso_vehiculo()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_ingreso_vehiculo()
        self.assertEqual(RegistroVehiculo.objects.count(), 1)

    def test_patente_equivalente_rechazada_por_bd(self):
        self.crear_ingreso_vehiculo("ABCD12")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_ingreso_vehiculo("ab.cd-12")
        self.assertEqual(RegistroVehiculo.objects.count(), 1)

    def test_vehiculo_permitido_en_otro_recinto(self):
        self.crear_ingreso_vehiculo()
        segundo = self.crear_ingreso_vehiculo(recinto=self.otro_recinto)
        self.assertEqual(segundo.recinto_id, self.otro_recinto.pk)
        self.assertEqual(RegistroVehiculo.objects.count(), 2)

    def test_fecha_salida_persona_invalida_rechazada_por_bd(self):
        registro = self.crear_ingreso_persona()
        with self.assertRaises(IntegrityError), transaction.atomic():
            RegistroAcceso.objects.filter(pk=registro.pk).update(
                fecha_hora_salida=registro.fecha_hora_entrada - timedelta(seconds=1),
            )
        registro.refresh_from_db()
        self.assertIsNone(registro.fecha_hora_salida)

    def test_fecha_salida_vehiculo_invalida_rechazada_por_bd(self):
        registro = self.crear_ingreso_vehiculo()
        with self.assertRaises(IntegrityError), transaction.atomic():
            RegistroVehiculo.objects.filter(pk=registro.pk).update(
                fecha_hora_salida=registro.fecha_hora_entrada - timedelta(seconds=1),
            )
        registro.refresh_from_db()
        self.assertIsNone(registro.fecha_hora_salida)

    def test_qr_rechazado_con_ingreso_manual_activo(self):
        self.assertTrue(self.ingreso_manual()["exitoso"])
        _, payload = self.crear_qr()
        respuesta = self.confirmar(payload)
        self.assertFalse(respuesta["exitoso"])
        self.assertEqual(respuesta["codigo"], "ingreso_duplicado")
        self.assertEqual(self.ingresos_activos().count(), 1)

    def test_qr_duplicado_no_consume_autorizacion(self):
        self.assertTrue(self.ingreso_manual()["exitoso"])
        autorizacion, payload = self.crear_qr()
        self.assertEqual(self.confirmar(payload)["codigo"], "ingreso_duplicado")
        autorizacion.refresh_from_db()
        self.assertIsNone(autorizacion.consumida_at)
        self.assertFalse(RegistroAcceso.objects.filter(
            autorizacion=autorizacion,
        ).exists())

    def test_qr_duplicado_genera_auditoria(self):
        self.assertTrue(self.ingreso_manual()["exitoso"])
        autorizacion, payload = self.crear_qr()
        self.assertEqual(self.confirmar(payload)["codigo"], "ingreso_duplicado")
        self.assertEqual(EventoAccesoQR.objects.filter(
            autorizacion=autorizacion, usuario=self.usuario,
            accion="confirmacion", resultado="ingreso_duplicado",
        ).count(), 1)

    def test_qr_no_consumido_permite_ingreso_tras_salida_manual(self):
        manual = self.ingreso_manual()
        self.assertTrue(manual["exitoso"])
        autorizacion, payload = self.crear_qr()
        self.assertEqual(self.confirmar(payload)["codigo"], "ingreso_duplicado")
        salida = registrar_salida_persona(manual["registro_id"], self.usuario)
        self.assertTrue(salida["exitoso"], salida)
        respuesta = self.confirmar(payload)
        self.assertTrue(respuesta["exitoso"], respuesta)
        autorizacion.refresh_from_db()
        self.assertIsNotNone(autorizacion.consumida_at)
        self.assertEqual(self.ingresos_activos().count(), 1)
        self.assertEqual(self.confirmar(payload)["codigo"], "utilizado")

    def test_conflicto_autorizacion_unica_rechaza_sin_consumir_de_nuevo(self):
        # Simular un registro legado inconsistente: existe un acceso
        # histórico asociado al QR, pero falta la marca de consumo.
        # La restricción OneToOne no debe generar una excepción al guardia.
        autorizacion, payload = self.crear_qr()
        registro = self.crear_ingreso_persona()
        registro.autorizacion = autorizacion
        registro.fecha_hora_salida = timezone.now()
        registro.save(update_fields=["autorizacion", "fecha_hora_salida"])
        respuesta = self.confirmar(payload)
        self.assertFalse(respuesta["exitoso"], respuesta)
        self.assertEqual(respuesta["codigo"], "utilizado")
        autorizacion.refresh_from_db()
        self.assertIsNone(autorizacion.consumida_at)
        self.assertEqual(
            RegistroAcceso.objects.filter(autorizacion=autorizacion).count(), 1,
        )
        self.assertEqual(
            EventoAccesoQR.objects.filter(
                autorizacion=autorizacion, accion="confirmacion",
                resultado="utilizado",
            ).count(), 1,
        )

    def test_error_integridad_inesperado_no_se_oculta(self):
        autorizacion, payload = self.crear_qr()
        with patch(
            "acceso_obra.services.autorizaciones.RegistroAcceso.objects.create",
            side_effect=IntegrityError("Error de integridad no relacionado"),
        ):
            with self.assertRaises(IntegrityError):
                self.confirmar(payload)
        autorizacion.refresh_from_db()
        self.assertIsNone(autorizacion.consumida_at)
        self.assertEqual(self.ingresos_activos().count(), 0)

    def test_api_qr_duplicado_devuelve_http_409(self):
        self.assertTrue(self.ingreso_manual()["exitoso"])
        autorizacion, payload = self.crear_qr()
        cliente = APIClient()
        cliente.force_login(self.usuario)
        respuesta = cliente.post(
            reverse("qr-confirmar"),
            {"payload": payload, "identidad_confirmada": True},
            format="json",
        )
        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertEqual(respuesta.data["codigo"], "ingreso_duplicado")
        autorizacion.refresh_from_db()
        self.assertIsNone(autorizacion.consumida_at)


class ConcurrenciaIntegridadTests(DatosIntegridadMixin, TransactionTestCase):
    def ejecutar_en_hilo(self, usuario_id, operacion, payload, barrera, pausa):
        close_old_connections()
        try:
            usuario = get_user_model().objects.get(pk=usuario_id)
            barrera.wait(timeout=10)
            limite = monotonic() + 8
            # SQLite puede exigir reintentos aun en operaciones correctas.
            # Nunca se reintenta una respuesta definitiva ni un error ajeno.
            while monotonic() < limite:
                try:
                    if operacion == "qr":
                        respuesta = self.confirmar(payload, usuario)
                    else:
                        respuesta = self.ingreso_manual(usuario)
                except OperationalError as exc:
                    if (connections["default"].vendor != "sqlite"
                            or "locked" not in str(exc).lower()):
                        raise
                else:
                    if respuesta["codigo"] != "reintentar":
                        return respuesta
                sleep(pausa)
            raise AssertionError("No se resolvió la contención de la BD.")
        finally:
            connections.close_all()

    def competir(self, operaciones):
        barrera = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as executor:
            futuros = [
                executor.submit(
                    self.ejecutar_en_hilo, usuario.pk, operacion,
                    payload, barrera, 0.04 + indice * 0.03,
                )
                for indice, (usuario, (operacion, payload)) in enumerate(
                    zip(self.usuarios, operaciones)
                )
            ]
            respuestas = [futuro.result(timeout=25) for futuro in futuros]

        self.assertCountEqual(
            [r["codigo"] for r in respuestas],
            ["ingreso_registrado", "ingreso_duplicado"],
            respuestas,
        )
        self.assertEqual(sum(r["exitoso"] for r in respuestas), 1)
        self.assertEqual(self.ingresos_activos().count(), 1)
        return respuestas

    def test_dos_qr_distintos_para_misma_persona(self):
        primera, payload1 = self.crear_qr()
        segunda, payload2 = self.crear_qr()
        self.competir([("qr", payload1), ("qr", payload2)])
        self.assertEqual(AutorizacionAcceso.objects.filter(
            pk__in=[primera.pk, segunda.pk], consumida_at__isnull=False,
        ).count(), 1)
        registro = self.ingresos_activos().get()
        self.assertIsNotNone(registro.autorizacion_id)
        self.assertTrue(AutorizacionAcceso.objects.filter(
            pk=registro.autorizacion_id, consumida_at__isnull=False,
        ).exists())

    def test_ingreso_manual_y_qr_simultaneos(self):
        autorizacion, payload = self.crear_qr()
        self.competir([("manual", None), ("qr", payload)])
        registro = self.ingresos_activos().get()
        autorizacion.refresh_from_db()
        if registro.metodo_verificacion == "qr":
            self.assertEqual(registro.autorizacion_id, autorizacion.pk)
            self.assertIsNotNone(autorizacion.consumida_at)
        else:
            self.assertEqual(registro.metodo_verificacion, "manual")
            self.assertIsNone(registro.autorizacion_id)
            self.assertIsNone(autorizacion.consumida_at)
