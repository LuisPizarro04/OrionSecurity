from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from acceso_obra.models import Recinto
from guardias.models import Guardia


class MovimientosPortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(username="ingreso_guardia")
        cls.normal = get_user_model().objects.create_user(username="ingreso_normal")
        cls.recinto = Recinto.objects.create(nombre="Ingresos", codigo="ING-01")
        Guardia.objects.create(user=cls.usuario, dni="ING-G1", tipo_contrato="indefinido", recinto_asignado=cls.recinto)

    def test_anonimo(self):
        for ruta in ("portal-salidas", "portal-movimientos"):
            self.assertRedirects(self.client.get(reverse(ruta)), reverse("portal-login"))

    def test_sin_guardia(self):
        self.client.force_login(self.normal)
        for ruta in ("portal-salidas", "portal-movimientos"):
            self.assertEqual(self.client.get(reverse(ruta)).status_code, 403)

    def test_recinto_inactivo(self):
        self.recinto.activo = False
        self.recinto.save(update_fields=["activo"])
        self.client.force_login(self.usuario)
        for ruta in ("portal-salidas", "portal-movimientos"):
            self.assertEqual(self.client.get(reverse(ruta)).status_code, 403)

    def test_salidas(self):
        self.client.force_login(self.usuario)
        r = self.client.get(reverse("portal-salidas"))
        for nombre in ("movimientos-activos", "persona-salida", "vehiculo-salida"):
            self.assertContains(r, reverse(nombre))
        self.assertContains(r, "csrfmiddlewaretoken")
        self.assertIn("no-store", r["Cache-Control"])

    def test_movimientos(self):
        self.client.force_login(self.usuario)
        r = self.client.get(reverse("portal-movimientos"))
        self.assertContains(r, reverse("movimientos-hoy"))
        self.assertContains(r, "estado-filtro")
        self.assertIn("no-store", r["Cache-Control"])

    def test_dashboard(self):
        self.client.force_login(self.usuario)
        r = self.client.get(reverse("portal-dashboard"))
        for ruta in ("portal-salidas", "portal-movimientos"):
            self.assertContains(r, reverse(ruta))

    def test_post_no_permitido(self):
        self.client.force_login(self.usuario)
        for ruta in ("portal-salidas", "portal-movimientos"):
            self.assertEqual(self.client.post(reverse(ruta)).status_code, 405)

    def test_filtros_compactos_en_ambas_vistas(self):
        self.client.force_login(self.usuario)
        for ruta in ("portal-salidas", "portal-movimientos"):
            with self.subTest(ruta=ruta):
                response = self.client.get(reverse(ruta))
                self.assertContains(response, 'id="tipo-movimiento"')
                self.assertContains(response, 'type="radio"', count=3)
                for option in ('id="tipo-todos"', 'id="tipo-personas"', 'id="tipo-vehiculos"'):
                    self.assertContains(response, option)
                self.assertContains(response, 'id="lista-movimientos"')
                self.assertContains(response, 'aria-live="polite"')

    def test_filtro_estado_solo_en_movimientos_del_dia(self):
        self.client.force_login(self.usuario)
        self.assertNotContains(self.client.get(reverse("portal-salidas")), 'id="estado-filtro"')
        self.assertContains(self.client.get(reverse("portal-movimientos")), 'id="estado-filtro"')
