from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from acceso_obra.models import AutorizacionAcceso, PersonaAcceso, Recinto
from acceso_obra.services.importacion import leer_excel, previsualizar, confirmar_importacion


def excel(*filas, cabecera=("RUT", "Nombre", "Teléfono")):
    libro = Workbook()
    hoja = libro.active
    hoja.append(cabecera)
    for fila in filas:
        hoja.append(fila)
    buffer = BytesIO()
    libro.save(buffer)
    libro.close()
    return SimpleUploadedFile("colaboradores.xlsx", buffer.getvalue())


class ImportacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser("import_admin", password="test-only")
        cls.guard = get_user_model().objects.create_user("import_guard", password="test-only")
        cls.recinto = Recinto.objects.create(nombre="Obra prueba", codigo="IMPORT")
        cls.persona = PersonaAcceso.objects.create(nombre="Vicente", identificacion="15.555.555-5",
                                                   tipo_persona="empleado", es_interno=True,
                                                   telefono="+56912345678")

    def setUp(self):
        self.desde = timezone.now() + timedelta(days=2)
        self.hasta = self.desde + timedelta(hours=12)
        self.opciones = dict(recinto=self.recinto, desde=self.desde, hasta=self.hasta,
                              motivo="Trabajo autorizado", usuario=self.admin)
        self.url = reverse("admin:acceso_obra_autorizacionacceso_importar")

    def preview(self, *filas):
        datos = leer_excel(excel(*filas))
        return datos, previsualizar(datos, **self.opciones)

    def guardar(self, datos, esperado):
        return confirmar_importacion(datos, esperado, recinto_id=self.recinto.pk,
                                     desde=self.desde, hasta=self.hasta,
                                     motivo=self.opciones["motivo"], usuario=self.admin)

    def post_preview(self, archivo):
        fecha = timezone.localdate() + timedelta(days=2)
        return self.client.post(self.url, {
            "accion": "preview", "archivo": archivo, "recinto": self.recinto.pk,
            "fecha": fecha.isoformat(), "hora_inicio": "07:00", "hora_fin": "19:00", "motivo": "Prueba",
        })

    def test_preview_sin_escrituras(self):
        _, previa = self.preview(("155555555", "Vicente", "912345678"),
                                  ("12.345.678-5", "Nuevo", "56987654321"))
        self.assertEqual([r["accion"] for r in previa], ["existente", "nueva"])
        self.assertFalse(any(r["error"] for r in previa))
        self.assertEqual(PersonaAcceso.objects.count(), 1)
        self.assertEqual(AutorizacionAcceso.objects.count(), 0)

    def test_confirmar_crea_sin_qr_ni_envio(self):
        datos, previa = self.preview(("155555555", "", ""),
                                     ("12.345.678-5", "Nuevo", "912345679"))
        self.assertEqual(self.guardar(datos, previa), (2, 1))
        self.assertEqual(PersonaAcceso.objects.count(), 2)
        nueva = PersonaAcceso.objects.get(identificacion_normalizada="123456785")
        self.assertTrue(nueva.es_interno)
        self.assertEqual(nueva.telefono, "+56912345679")
        self.assertEqual(AutorizacionAcceso.objects.filter(token_hash__isnull=True,
                         estado_envio="pendiente", creada_por=self.admin).count(), 2)

    def test_rut_repetido(self):
        datos, previa = self.preview(("15555555-5", "", ""), ("15.555.555-5", "", ""))
        self.assertIn("repetida", previa[1]["error"])
        with self.assertRaises(ValidationError):
            self.guardar(datos, previa)
        self.assertEqual(AutorizacionAcceso.objects.count(), 0)

    def test_persona_inactiva(self):
        self.persona.activo = False
        self.persona.save(update_fields=["activo"])
        _, previa = self.preview(("155555555", "", ""))
        self.assertIn("inactiva", previa[0]["error"])

    def test_telefono_no_sobrescrito(self):
        _, previa = self.preview(("155555555", "", "998765432"))
        self.assertIn("no coincide", previa[0]["error"])
        self.persona.refresh_from_db()
        self.assertEqual(self.persona.telefono, "+56912345678")

    def test_completa_telefono_y_conserva_nombre(self):
        self.persona.telefono = ""
        self.persona.save(update_fields=["telefono"])
        datos, previa = self.preview(("155555555", "Nombre distinto", "912345679"))
        self.assertEqual(previa[0]["accion"], "completar_telefono")
        self.guardar(datos, previa)
        self.persona.refresh_from_db()
        self.assertEqual(self.persona.nombre, "Vicente")
        self.assertEqual(self.persona.telefono, "+56912345679")

    def test_sin_telefono_aviso(self):
        _, previa = self.preview(("123456785", "Nuevo", ""))
        self.assertFalse(previa[0]["error"])
        self.assertIn("Sin teléfono", previa[0]["aviso"])

    def test_autorizacion_superpuesta_y_repeticion(self):
        datos, previa = self.preview(("155555555", "", ""))
        self.guardar(datos, previa)
        with self.assertRaises(ValidationError):
            self.guardar(datos, previa)
        self.assertEqual(AutorizacionAcceso.objects.count(), 1)

    def test_cambio_despues_preview(self):
        datos, previa = self.preview(("155555555", "", ""))
        self.persona.nombre = "Actualizado"
        self.persona.save(update_fields=["nombre"])
        with self.assertRaises(ValidationError):
            self.guardar(datos, previa)
        self.assertFalse(AutorizacionAcceso.objects.exists())

    def test_rollback_total(self):
        datos, previa = self.preview(("123456785", "Nuevo", ""), ("155555555", "", ""))
        original = AutorizacionAcceso.save
        def guardar_con_fallo(obj, *args, **kwargs):
            if obj.persona_id == self.persona.pk:
                raise IntegrityError("simulado")
            return original(obj, *args, **kwargs)
        with patch.object(AutorizacionAcceso, "save", guardar_con_fallo):
            with self.assertRaises(IntegrityError):
                self.guardar(datos, previa)
        self.assertEqual(PersonaAcceso.objects.count(), 1)
        self.assertFalse(AutorizacionAcceso.objects.exists())

    def test_cabeceras_y_formula(self):
        with self.assertRaises(ValidationError):
            leer_excel(excel(("1", "A", ""), cabecera=("Otro", "Nombre", "Teléfono")))
        _, previa = self.preview(("=1+1", "Prueba", ""))
        self.assertIn("fórmulas", previa[0]["error"])

    def test_admin_preview_confirmar(self):
        self.client.force_login(self.admin)
        respuesta = self.post_preview(excel(("155555555", "", "")))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context["preview"])
        self.assertFalse(AutorizacionAcceso.objects.exists())
        confirmar = self.client.post(self.url, {"accion": "confirmar", "preview": respuesta.context["preview"]})
        self.assertEqual(confirmar.status_code, 302)
        self.assertEqual(AutorizacionAcceso.objects.count(), 1)

    def test_acceso_guardia_denegado(self):
        self.client.force_login(self.guard)
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_token_modificado(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(self.url, {"accion": "confirmar", "preview": "falso"})
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(AutorizacionAcceso.objects.exists())

    def test_descarga_plantilla(self):
        self.client.force_login(self.admin)
        url = reverse("admin:acceso_obra_autorizacionacceso_plantilla")
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        libro = load_workbook(BytesIO(b"".join(respuesta.streaming_content)), read_only=True)
        self.assertEqual(tuple(c.value for c in next(libro.active.iter_rows())), ("RUT", "Nombre", "Teléfono"))
        libro.close()
