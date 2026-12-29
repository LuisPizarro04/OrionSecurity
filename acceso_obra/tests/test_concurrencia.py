
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.test.utils import CaptureQueriesContext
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
    construir_payload,
)


class ConcurrenciaQRTests(TransactionTestCase):

    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_superuser(
            username="admin_concurrencia",
            email="admin@example.com",
            password="test-password",
        )

        self.recinto = Recinto.objects.create(
            nombre="Recinto Concurrencia",
            codigo="REC-CONC-01",
        )

        self.persona = PersonaAcceso.objects.create(
            nombre="Trabajador de prueba",
            identificacion="TEST-CONC-001",
            tipo_persona="empleado",
        )

        self.guardias = []

        for numero in (1, 2):
            usuario = User.objects.create_user(
                username=f"guardia_conc_{numero}",
                password="test-password",
            )

            Guardia.objects.create(
                user=usuario,
                dni=f"TEST-G-{numero}",
                tipo_contrato="indefinido",
                recinto_asignado=self.recinto,
            )

            self.guardias.append(usuario)

        ahora = timezone.now()

        self.autorizacion = (
            AutorizacionAcceso.objects.create(
                persona=self.persona,
                recinto=self.recinto,
                vigencia_desde=ahora - timedelta(hours=1),
                vigencia_hasta=ahora + timedelta(hours=2),
                motivo="Prueba de concurrencia",
                creada_por=self.admin,
            )
        )

        self.payload = self.emitir_payload()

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

        return construir_payload(token)

    def confirmar_desde_hilo(
        self,
        usuario_id,
        barrera,
    ):
        close_old_connections()

        try:
            User = get_user_model()

            usuario = User.objects.get(
                pk=usuario_id
            )

            barrera.wait(timeout=10)

            return confirmar_ingreso(
                self.payload,
                usuario,
                identidad_confirmada=True,
            )

        finally:
            connections.close_all()

    def test_dos_guardias_mismo_qr(self):
        barrera = Barrier(2)

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            futuros = [
                executor.submit(
                    self.confirmar_desde_hilo,
                    usuario.pk,
                    barrera,
                )
                for usuario in self.guardias
            ]

            respuestas = [
                futuro.result(timeout=30)
                for futuro in futuros
            ]

        exitosos = [
            respuesta
            for respuesta in respuestas
            if respuesta["exitoso"]
        ]

        rechazados = [
            respuesta
            for respuesta in respuestas
            if not respuesta["exitoso"]
        ]

        self.assertEqual(
            len(exitosos),
            1,
            msg=str(respuestas),
        )

        self.assertEqual(len(rechazados), 1)

        if connection.vendor == "postgresql":
            self.assertEqual(rechazados[0]["codigo"], "utilizado")
            self.assertEqual(
                EventoAccesoQR.objects.filter(
                    autorizacion=self.autorizacion,
                    accion="confirmacion",
                    resultado="utilizado",
                ).count(),
                1,
            )
        else:
            self.assertIn(
                rechazados[0]["codigo"],
                ("utilizado", "reintentar"),
            )

        self.autorizacion.refresh_from_db()

        self.assertIsNotNone(
            self.autorizacion.consumida_at
        )

        self.assertEqual(
            RegistroAcceso.objects.filter(
                autorizacion=self.autorizacion
            ).count(),
            1,
        )

        self.assertEqual(
            EventoAccesoQR.objects.filter(
                autorizacion=self.autorizacion,
                accion="confirmacion",
                resultado="ingreso_registrado",
            ).count(),
            1,
        )

        # Comprobar el estado definitivo después
        # de finalizar ambos hilos.
        respuesta = confirmar_ingreso(
            self.payload,
            self.guardias[0],
            identidad_confirmada=True,
        )

        self.assertFalse(respuesta["exitoso"])
        self.assertEqual(
            respuesta["codigo"],
            "utilizado",
        )

    def test_emision_y_confirmacion_sin_subconsulta_sobre_autorizacion(self):
        # Regresión del UPDATE que Django generaba con filtros JOIN.
        # El SQL no debe volver a seleccionar la tabla que modifica.
        with CaptureQueriesContext(connection) as consultas:
            payload = self.emitir_payload(reemitir=True)
            respuesta = confirmar_ingreso(
                payload, self.guardias[0], identidad_confirmada=True,
            )
        self.assertTrue(respuesta["exitoso"], respuesta)
        updates = [
            q["sql"].lower() for q in consultas.captured_queries
            if q["sql"].lower().startswith('update "acceso_obra_autorizacionacceso"')
        ]
        self.assertEqual(len(updates), 2, updates)
        for sql in updates:
            self.assertNotIn('from "acceso_obra_autorizacionacceso"', sql)
            self.assertIn('"consumida_at" is null', sql)
            self.assertIn('"revocada_at" is null', sql)

    @skipUnlessDBFeature("has_select_for_update")
    def test_dos_emisiones_iniciales_simultaneas(self):
        # Sólo en motores con bloqueo real de filas. SQLite puede responder
        # temporalmente con "database is locked" en escrituras concurrentes.
        AutorizacionAcceso.objects.filter(pk=self.autorizacion.pk).update(
            token_hash=None,
        )
        emisiones_anteriores = EventoAccesoQR.objects.filter(
            autorizacion=self.autorizacion, accion=EventoAccesoQR.Accion.EMISION,
        ).count()
        barrera = Barrier(2)

        def emitir_desde_hilo():
            close_old_connections()
            try:
                admin = get_user_model().objects.get(pk=self.admin.pk)
                barrera.wait(timeout=10)
                try:
                    emitir_qr(self.autorizacion.pk, admin)
                except ValidationError:
                    return False
                return True
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuros = [executor.submit(emitir_desde_hilo) for _ in range(2)]
            respuestas = [f.result(timeout=30) for f in futuros]

        self.assertCountEqual(respuestas, [True, False])
        self.autorizacion.refresh_from_db()
        self.assertIsNotNone(self.autorizacion.token_hash)
        self.assertEqual(
            EventoAccesoQR.objects.filter(
                autorizacion=self.autorizacion, accion=EventoAccesoQR.Accion.EMISION,
            ).count(),
            emisiones_anteriores + 1,
        )

    def test_revocacion_entre_validacion_y_confirmacion(
        self,
    ):
        usuario = self.guardias[0]

        validacion = validar_qr(
            self.payload,
            usuario,
        )

        self.assertTrue(validacion["valido"])

        revocar_autorizacion(
            self.autorizacion.pk,
            self.admin,
        )

        confirmacion = confirmar_ingreso(
            self.payload,
            usuario,
            identidad_confirmada=True,
        )

        self.assertFalse(
            confirmacion["exitoso"]
        )

        self.assertEqual(
            confirmacion["codigo"],
            "revocado",
        )

        self.assertFalse(
            RegistroAcceso.objects.filter(
                autorizacion=self.autorizacion
            ).exists()
        )

    def test_regeneracion_entre_validacion_y_confirmacion(
        self,
    ):
        usuario = self.guardias[0]

        self.assertTrue(
            validar_qr(
                self.payload,
                usuario,
            )["valido"]
        )

        nuevo_payload = self.emitir_payload(
            reemitir=True
        )

        confirmacion_anterior = confirmar_ingreso(
            self.payload,
            usuario,
            identidad_confirmada=True,
        )

        self.assertFalse(
            confirmacion_anterior["exitoso"]
        )

        self.assertEqual(
            confirmacion_anterior["codigo"],
            "no_encontrado",
        )

        confirmacion_nueva = confirmar_ingreso(
            nuevo_payload,
            usuario,
            identidad_confirmada=True,
        )

        self.assertTrue(
            confirmacion_nueva["exitoso"]
        )

        self.assertEqual(
            RegistroAcceso.objects.filter(
                autorizacion=self.autorizacion
            ).count(),
            1,
        )
