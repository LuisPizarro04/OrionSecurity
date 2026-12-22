
from django.test import SimpleTestCase
from PIL import Image

from acceso_obra.services.qr import (
    generar_token,
    calcular_hash,
    construir_payload,
    extraer_token,
    generar_imagen_qr,
)


class QRTests(SimpleTestCase):

    def test_longitud_token(self):
        self.assertEqual(len(generar_token()), 43)

    def test_tokens_distintos(self):
        self.assertNotEqual(
            generar_token(),
            generar_token(),
        )

    def test_longitud_hash(self):
        self.assertEqual(
            len(calcular_hash(generar_token())),
            64,
        )

    def test_hash_determinista(self):
        token = generar_token()

        self.assertEqual(
            calcular_hash(token),
            calcular_hash(token),
        )

    def test_construir_y_extraer_payload(self):
        token = generar_token()
        payload = construir_payload(token)

        self.assertTrue(payload.startswith("ORION1:"))
        self.assertEqual(extraer_token(payload), token)

    def test_payloads_invalidos(self):
        casos = [
            None,
            "",
            "CODIGO-INVALIDO",
            "ORION1:abc",
            "ORION1:" + "!" * 43,
            "ORION1:" + "a" * 44,
        ]

        for payload in casos:
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    extraer_token(payload)

    def test_generar_imagen_png(self):
        buffer = generar_imagen_qr(generar_token())

        with Image.open(buffer) as imagen:
            self.assertEqual(imagen.format, "PNG")
            self.assertEqual(imagen.width, imagen.height)
            self.assertGreater(imagen.width, 0)
            imagen.verify()
