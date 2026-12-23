
from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase
from django.core.exceptions import ValidationError

from acceso_obra.models import Recinto
from acceso_obra.services.jornada import evaluar_jornada


class JornadaLaboralTests(SimpleTestCase):

    def setUp(self):

        self.recinto = Recinto(
            nombre="Recinto Test",
            codigo="REC-JORNADA",
            hora_apertura=time(7, 0),
            hora_cierre=time(19, 0),
        )

        self.zona = ZoneInfo("America/Santiago")

    def evaluar(self, anio, mes, dia, hora, minuto=0):

        momento = datetime(
            anio,
            mes,
            dia,
            hora,
            minuto,
            tzinfo=self.zona,
        )

        return evaluar_jornada(
            self.recinto,
            momento,
        )

    def test_lunes_en_jornada_habitual(self):

        resultado = self.evaluar(2026, 12, 21, 10)

        self.assertTrue(resultado["es_habitual"])
        self.assertEqual(
            resultado["codigo"],
            "jornada_habitual",
        )

    def test_antes_de_apertura(self):

        resultado = self.evaluar(2026, 12, 21, 6, 59)

        self.assertFalse(resultado["es_habitual"])
        self.assertEqual(
            resultado["codigo"],
            "fuera_de_horario",
        )

    def test_hora_exacta_apertura(self):

        resultado = self.evaluar(2026, 12, 21, 7)

        self.assertTrue(resultado["es_habitual"])

    def test_antes_del_cierre(self):

        resultado = self.evaluar(2026, 12, 21, 18, 59)

        self.assertTrue(resultado["es_habitual"])

    def test_hora_exacta_cierre(self):

        resultado = self.evaluar(2026, 12, 21, 19)

        self.assertFalse(resultado["es_habitual"])
        self.assertEqual(
            resultado["codigo"],
            "fuera_de_horario",
        )

    def test_despues_del_cierre(self):

        resultado = self.evaluar(2026, 12, 21, 22)

        self.assertFalse(resultado["es_habitual"])

    def test_sabado(self):

        resultado = self.evaluar(2026, 12, 19, 10)

        self.assertFalse(resultado["es_habitual"])
        self.assertEqual(
            resultado["codigo"],
            "fin_de_semana",
        )

    def test_domingo(self):

        resultado = self.evaluar(2026, 12, 20, 10)

        self.assertFalse(resultado["es_habitual"])
        self.assertEqual(
            resultado["codigo"],
            "fin_de_semana",
        )

    def test_festivo_navidad(self):

        resultado = self.evaluar(2026, 12, 25, 10)

        self.assertFalse(resultado["es_habitual"])
        self.assertEqual(
            resultado["codigo"],
            "festivo",
        )

    def test_festivo_anio_nuevo(self):

        resultado = self.evaluar(2027, 1, 1, 10)

        self.assertFalse(resultado["es_habitual"])
        self.assertEqual(
            resultado["codigo"],
            "festivo",
        )

    def test_horario_personalizado_recinto(self):

        self.recinto.hora_apertura = time(8, 0)
        self.recinto.hora_cierre = time(17, 0)

        antes = self.evaluar(2026, 12, 21, 7, 30)
        durante = self.evaluar(2026, 12, 21, 12)
        despues = self.evaluar(2026, 12, 21, 17)

        self.assertFalse(antes["es_habitual"])
        self.assertTrue(durante["es_habitual"])
        self.assertFalse(despues["es_habitual"])

    def test_horario_recinto_invalido(self):

        self.recinto.hora_apertura = time(19, 0)
        self.recinto.hora_cierre = time(7, 0)

        with self.assertRaises(ValidationError):
            self.recinto.clean()

    def test_conversion_desde_utc(self):

        momento = datetime(
            2026, 12, 21, 10, 0,
            tzinfo=ZoneInfo("UTC"),
        )

        resultado = evaluar_jornada(
            self.recinto,
            momento,
        )

        # 10:00 UTC corresponde a las 07:00
        # en Chile continental durante diciembre.

        self.assertTrue(resultado["es_habitual"])
