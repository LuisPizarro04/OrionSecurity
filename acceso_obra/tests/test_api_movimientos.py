from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase, APIClient

from acceso_obra.models import Recinto, PersonaAcceso, RegistroAcceso, RegistroVehiculo
from guardias.models import Guardia


class MovimientosAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.usuario = User.objects.create_user(username='guardia_mov')
        cls.otro_usuario = User.objects.create_user(username='guardia_otro')
        cls.normal = User.objects.create_user(username='normal_mov')
        cls.recinto = Recinto.objects.create(nombre='Obra A', codigo='MOV-A')
        cls.otro_recinto = Recinto.objects.create(nombre='Obra B', codigo='MOV-B')
        cls.guardia = Guardia.objects.create(user=cls.usuario, dni='MOV-G1', tipo_contrato='indefinido', recinto_asignado=cls.recinto)
        Guardia.objects.create(user=cls.otro_usuario, dni='MOV-G2', tipo_contrato='indefinido', recinto_asignado=cls.otro_recinto)
        cls.persona = PersonaAcceso.objects.create(nombre='Visitante', identificacion='123456785', tipo_persona='visitante')

    def setUp(self):
        self.client.force_login(self.usuario)
        self.body = dict(identificacion='12.345.678-5', motivo_visita='entrevista', autorizado_por='RRHH')
        self.vehiculo = dict(patente='AB-CD-12', persona='Conductor', tipo_vehiculo='camioneta', motivo_visita='entrega_material', autorizado_por='Bodega')

    def post(self, nombre, datos, http, codigo=None):
        r = self.client.post(reverse(nombre), datos, format='json')
        self.assertEqual(r.status_code, http, r.data)
        if codigo is not None:
            self.assertEqual(r.data['codigo'], codigo)
        return r.data

    def get(self, nombre):
        r = self.client.get(reverse(nombre))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn('no-store', r['Cache-Control'])
        return r.data

    def ingreso(self):
        return self.post('persona-ingreso', self.body, 201, 'ingreso_registrado')['registro_id']

    def ingreso_vehiculo(self):
        return self.post('vehiculo-ingreso', self.vehiculo, 201, 'ingreso_registrado')['registro_id']

    def comprobar_denegacion(self):
        for nombre in ('persona-buscar', 'persona-ingreso', 'persona-salida', 'vehiculo-ingreso', 'vehiculo-salida'):
            with self.subTest(endpoint=nombre):
                self.post(nombre, {}, 403)
        for nombre in ('movimientos-activos', 'movimientos-hoy'):
            with self.subTest(endpoint=nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 403)

    def test_anonimo(self):
        self.client.logout()
        self.comprobar_denegacion()

    def test_sin_perfil_guardia(self):
        self.client.force_login(self.normal)
        self.comprobar_denegacion()

    def test_guardia_sin_recinto(self):
        self.guardia.recinto_asignado = None
        self.guardia.save(update_fields=['recinto_asignado'])
        self.comprobar_denegacion()

    def test_busqueda_normalizada(self):
        datos = self.post('persona-buscar', {'identificacion': self.body['identificacion']}, 200, 'persona_encontrada')
        self.assertEqual(datos['persona']['id'], self.persona.pk)
        self.assertFalse(datos['ingreso_activo'])
        self.ingreso()
        datos = self.post('persona-buscar', {'identificacion': self.body['identificacion']}, 200)
        self.assertTrue(datos['ingreso_activo'])

    def test_busqueda_inexistente(self):
        self.post('persona-buscar', {'identificacion': 'NO-EXISTE'}, 404, 'persona_no_encontrada')

    def test_ingreso_existente(self):
        pk = self.ingreso()
        registro = RegistroAcceso.objects.get(pk=pk)
        self.assertEqual(registro.persona, self.persona)
        self.assertEqual(registro.recinto, self.recinto)
        self.assertEqual(registro.guardia, self.guardia)
        self.assertEqual(registro.metodo_verificacion, 'manual')

    def test_ingreso_nueva_persona(self):
        datos = dict(self.body, identificacion='NUEVA-001', nombre='Nueva visita', tipo_persona='visitante', es_interno=True, recinto=self.otro_recinto.pk)
        r = self.post('persona-ingreso', datos, 201)
        registro = RegistroAcceso.objects.get(pk=r['registro_id'])
        self.assertFalse(registro.persona.es_interno)
        self.assertEqual(registro.recinto, self.recinto)

    def test_persona_nueva_sin_nombre(self):
        self.post('persona-ingreso', dict(self.body, identificacion='NUEVA-002'), 400)
        self.assertFalse(PersonaAcceso.objects.filter(identificacion='NUEVA-002').exists())

    def test_persona_inactiva(self):
        self.persona.activo = False
        self.persona.save(update_fields=['activo'])
        self.post('persona-ingreso', self.body, 409, 'persona_inactiva')
        self.assertFalse(RegistroAcceso.objects.exists())

    def test_persona_duplicada(self):
        self.ingreso()
        self.post('persona-ingreso', self.body, 409, 'ingreso_duplicado')
        self.assertEqual(RegistroAcceso.objects.count(), 1)

    def comprobar_interno(self, habitual, http, codigo):
        self.persona.es_interno = True
        self.persona.save(update_fields=['es_interno'])
        jornada = dict(es_habitual=habitual, codigo='jornada_habitual' if habitual else 'fuera_de_horario', detalle='Prueba')
        with patch('acceso_obra.services.movimientos.evaluar_jornada', return_value=jornada):
            self.post('persona-ingreso', self.body, http, codigo)
        self.assertFalse(RegistroAcceso.objects.exists())

    def test_interno_habitual(self):
        self.comprobar_interno(True, 200, 'no_requiere_registro')

    def test_interno_extraordinario(self):
        self.comprobar_interno(False, 409, 'requiere_qr')

    def test_vehiculo_normalizado(self):
        registro = RegistroVehiculo.objects.get(pk=self.ingreso_vehiculo())
        self.assertEqual(registro.patente, 'ABCD12')
        self.assertEqual(registro.recinto, self.recinto)
        self.assertEqual(registro.guardia, self.guardia)

    def test_vehiculo_duplicado(self):
        self.ingreso_vehiculo()
        self.post('vehiculo-ingreso', dict(self.vehiculo, patente='ab cd 12'), 409, 'ingreso_duplicado')
        self.assertEqual(RegistroVehiculo.objects.count(), 1)

    def test_salida_persona(self):
        pk = self.ingreso()
        self.post('persona-salida', {'registro_id': pk}, 200, 'salida_registrada')
        registro = RegistroAcceso.objects.get(pk=pk)
        self.assertIsNotNone(registro.fecha_hora_salida)
        self.assertEqual(registro.guardia_salida, self.guardia)
        self.post('persona-salida', {'registro_id': pk}, 409, 'salida_ya_registrada')

    def test_salida_vehiculo(self):
        pk = self.ingreso_vehiculo()
        self.post('vehiculo-salida', {'registro_id': pk}, 200, 'salida_registrada')
        registro = RegistroVehiculo.objects.get(pk=pk)
        self.assertIsNotNone(registro.fecha_hora_salida)
        self.assertEqual(registro.guardia_salida, self.guardia)
        self.post('vehiculo-salida', {'registro_id': pk}, 409, 'salida_ya_registrada')

    def test_salida_inexistente(self):
        for nombre in ('persona-salida', 'vehiculo-salida'):
            self.post(nombre, {'registro_id': 999999}, 404, 'registro_no_encontrado')

    def test_movimientos_activos(self):
        pk = self.ingreso()
        self.ingreso_vehiculo()
        self.assertEqual(self.get('movimientos-activos')['resumen'], {'personas_dentro': 1, 'vehiculos_dentro': 1})
        self.post('persona-salida', {'registro_id': pk}, 200)
        self.assertEqual(self.get('movimientos-activos')['resumen'], {'personas_dentro': 0, 'vehiculos_dentro': 1})

    def test_movimientos_hoy(self):
        pk = self.ingreso()
        vk = self.ingreso_vehiculo()
        self.post('persona-salida', {'registro_id': pk}, 200)
        self.post('vehiculo-salida', {'registro_id': vk}, 200)
        self.assertEqual(self.get('movimientos-hoy')['resumen'], dict(ingresos_personas=1, salidas_personas=1, ingresos_vehiculos=1, salidas_vehiculos=1))

    def test_aislamiento_recintos(self):
        pk = self.ingreso()
        vk = self.ingreso_vehiculo()
        self.client.force_login(self.otro_usuario)
        for nombre in ('movimientos-activos', 'movimientos-hoy'):
            datos = self.get(nombre)
            self.assertEqual(datos['personas'], [])
            self.assertEqual(datos['vehiculos'], [])
        self.post('persona-salida', {'registro_id': pk}, 404, 'registro_no_encontrado')
        self.post('vehiculo-salida', {'registro_id': vk}, 404, 'registro_no_encontrado')
        self.assertIsNone(RegistroAcceso.objects.get(pk=pk).fecha_hora_salida)
        self.assertIsNone(RegistroVehiculo.objects.get(pk=vk).fecha_hora_salida)

    def test_csrf(self):
        cliente = APIClient(enforce_csrf_checks=True)
        cliente.force_login(self.usuario)
        for nombre in ('persona-buscar', 'persona-ingreso', 'persona-salida', 'vehiculo-ingreso', 'vehiculo-salida'):
            r = cliente.post(reverse(nombre), {}, format='json')
            self.assertEqual(r.status_code, 403, r.data)
            self.assertIn('CSRF', str(r.data))

    def test_datos_invalidos(self):
        for nombre in ('persona-buscar', 'persona-ingreso', 'persona-salida', 'vehiculo-ingreso', 'vehiculo-salida'):
            self.post(nombre, {}, 400)

    def test_busqueda_no_cacheable(self):
        r = self.client.post(reverse('persona-buscar'), {'identificacion': self.body['identificacion']}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertIn('no-store', r['Cache-Control'])
        self.assertIn('private', r['Cache-Control'])
