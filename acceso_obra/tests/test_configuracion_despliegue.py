import unittest
from pathlib import Path

from OrionSecurity.configuracion_entorno import cargar_configuracion


class ConfiguracionDespliegueTests(unittest.TestCase):
    def setUp(self):
        self.base = Path.cwd()
        self.local = {"DJANGO_SECRET_KEY": "clave-local-de-prueba", "DJANGO_DEBUG": "True"}
        self.pg = {
            "DB_ENGINE": "postgresql", "DB_HOST": "127.0.0.1",
            "DB_NAME": "orion_dev", "DB_USER": "orion_dev",
            "DB_PASSWORD": "solo-para-test", "DB_PORT": "5432",
        }
        self.prod = {
            **self.pg, "DJANGO_ENV": "production", "DJANGO_DEBUG": "False",
            "DJANGO_SECRET_KEY": "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
            "DJANGO_ALLOWED_HOSTS": "orion.example.com",
            "DJANGO_CSRF_TRUSTED_ORIGINS": "https://orion.example.com",
            "DB_HOST": "postgres.example.com", "DB_SSLMODE": "verify-full",
            "DB_SSLROOTCERT": "ca-test.pem",
            "DJANGO_MEDIA_ROOT": str(self.base / "test-media"),
            "DJANGO_TRUST_PROXY": "True",
        }

    def cargar(self, env):
        return cargar_configuracion(env, self.base)

    def test_sqlite_por_defecto(self):
        c = self.cargar(self.local)
        self.assertEqual(c["DATABASES"]["default"]["NAME"], self.base / "db.sqlite3")
        self.assertFalse(c["SECURE_SSL_REDIRECT"])
        self.assertFalse(c["SESSION_COOKIE_SECURE"])
        self.assertIsNone(c["SECURE_PROXY_SSL_HEADER"])

    def test_postgres_desarrollo(self):
        c = self.cargar({**self.local, **self.pg})
        db = c["DATABASES"]["default"]
        self.assertEqual(db["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(db["NAME"], "orion_dev")
        self.assertEqual(db["CONN_MAX_AGE"], 0)

    def test_produccion_segura(self):
        c = self.cargar(self.prod)
        self.assertFalse(c["DEBUG"])
        self.assertTrue(c["SECURE_SSL_REDIRECT"])
        self.assertTrue(c["SESSION_COOKIE_SECURE"])
        self.assertTrue(c["CSRF_COOKIE_SECURE"])
        self.assertEqual(c["SECURE_PROXY_SSL_HEADER"], ("HTTP_X_FORWARDED_PROTO", "https"))
        self.assertEqual(c["DATABASES"]["default"]["OPTIONS"]["sslmode"], "verify-full")

    def test_produccion_rechaza_debug_sqlite_y_tls_debil(self):
        for change in ({"DJANGO_DEBUG": "True"}, {"DB_ENGINE": "sqlite"},
                       {"DB_SSLMODE": "require"}, {"DB_SSLROOTCERT": ""}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.cargar({**self.prod, **change})

    def test_produccion_rechaza_hosts_y_origenes_inseguros(self):
        for change in ({"DJANGO_ALLOWED_HOSTS": "*"}, {"DJANGO_ALLOWED_HOSTS": ""},
                       {"DJANGO_CSRF_TRUSTED_ORIGINS": "http://orion.example.com"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.cargar({**self.prod, **change})

    def test_no_confia_en_proxy_sin_habilitacion(self):
        c = self.cargar({**self.prod, "DJANGO_TRUST_PROXY": "False"})
        self.assertIsNone(c["SECURE_PROXY_SSL_HEADER"])

    def test_rechaza_config_incompleta(self):
        for change in ({"DB_PASSWORD": ""}, {"DB_PORT": "abc"},
                       {"DJANGO_MEDIA_ROOT": ""}, {"DJANGO_SECRET_KEY": "debil"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.cargar({**self.prod, **change})

    def test_error_no_revela_claves(self):
        with self.assertRaises(ValueError) as err:
            self.cargar({**self.prod, "DB_PORT": "abc"})
        self.assertNotIn(self.prod["DB_PASSWORD"], str(err.exception))
