# Preparación del piloto de OrionSecurity en Azure

**Actualización V1.0:** seguir primero [el plan de lanzamiento](lanzamiento-v1.md), que complementa esta guía con protección de login, rutas de producción y pruebas de aceptación.

Esta fase prepara el proyecto; no crea recursos, no cambia la base existente y no
habilita envíos de WhatsApp. Validar primero en desarrollo. La puesta en marcha
empresarial queda condicionada a las pruebas, permisos, red y respaldo.

## 1. Actualizar el entorno local sin cambiar de base

Detén runserver y cualquier proceso que escriba en SQLite antes de respaldar.
Desde PowerShell en la raíz del proyecto:

```powershell
$stamp = Get-Date -Format yyyyMMdd-HHmmss
Copy-Item .\db.sqlite3 "..\OrionSecurity-local-$stamp.sqlite3"
python -m pip install -r requirements.txt
python -m pip check
```

No reemplaces tu `.env` con `.env.example`; el primero contiene tus variables y
se mantiene fuera de Git. Agrega si no existen:

```dotenv
DJANGO_ENV=development
DB_ENGINE=sqlite
DJANGO_TRUST_PROXY=False
ORION_WHATSAPP_REAL_ENABLED=False
```

Mantén tu DEBUG, ALLOWED_HOSTS y CSRF_TRUSTED_ORIGINS actuales para la prueba
local/ngrok. Verifica que la base sigue siendo SQLite y que las migraciones
no cambiaron:

```powershell
python manage.py shell -c "from django.db import connection; print(connection.vendor)"
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --check
python manage.py test
```

Resultado esperado del primer comando: `sqlite`. Los tres nuevos paquetes se
instalan desde rangos compatibles: psycopg, WhiteNoise y Gunicorn (este último
sólo fuera de Windows). No ejecutar pip freeze sobre requirements.txt sin
conservar el marcador de plataforma de Gunicorn.

### Base de prueba y control de versiones

La regla de .gitignore ahora excluye SQLite, pero Git continúa rastreando un
archivo previamente versionado hasta retirarlo del índice. Tras comprobar el
respaldo, **si apruebas retirar la base del repositorio**, ejecuta:

```powershell
git rm --cached -- db.sqlite3
Test-Path .\db.sqlite3
git status --short
```

El archivo local permanece; el siguiente commit lo retira de la rama. Esto no
elimina los commits históricos. Si se publicaron datos, credenciales, tokens o
sesiones reutilizables, analizar y coordinar su revocación/rotación y una posible
limpieza histórica por separado. No usar esa base para el piloto.

## 2. Validar PostgreSQL en un entorno aislado

Usar PostgreSQL 16 o 17, local o en un servidor de desarrollo autorizado, con una
base vacía y usuario propios. No ejecutar las pruebas automatizadas contra el
servidor de producción. Django crea y destruye una base de pruebas separada:
el usuario de desarrollo necesita permiso CREATEDB sólo en su servidor de
pruebas. El usuario de aplicación del piloto no debe tener ese permiso.

Si ya tienes PostgreSQL local, desde pgAdmin o psql (con una cuenta administradora
de desarrollo) crea el usuario `orion_dev` con contraseña única y la base
`orionsecurity_dev` de su propiedad. En psql se puede introducir la contraseña de
forma interactiva:

```sql
CREATE ROLE orion_dev LOGIN CREATEDB;
\password orion_dev
CREATE DATABASE orionsecurity_dev OWNER orion_dev;
```

El comando \password es exclusivo de psql, no de la consola SQL de pgAdmin.
En pgAdmin utiliza la interfaz de Login/Group Roles para definir la contraseña.
No reutilices cuentas de otros proyectos ni incluyas contraseñas en Git.

En el .env local, guarda temporalmente los valores de desarrollo. Configuración
para un servidor en tu propia máquina:

```dotenv
DJANGO_ENV=development
DB_ENGINE=postgresql
DB_HOST=127.0.0.1
DB_PORT=5432
DB_NAME=orionsecurity_dev
DB_USER=orion_dev
DB_PASSWORD=REEMPLAZAR_EN_EL_ENV_LOCAL
DB_SSLMODE=prefer
DB_SSLROOTCERT=
ORION_WHATSAPP_REAL_ENABLED=False
```

Para un servidor remoto, usar TLS con `verify-full` y la ruta a las CA
apropiadas (no relajar verificación para resolver errores de conexión).

```powershell
python manage.py shell -c "from django.db import connection; connection.ensure_connection(); print(connection.vendor)"
python manage.py migrate
python manage.py test acceso_obra.tests.test_integridad -v 2
python manage.py test
python manage.py createsuperuser
```

Resultado esperado: `postgresql`. Crear desde el administrador un recinto y un
guardia ficticios; probar QR, salida, Excel e historial. No importar por defecto
registros, contraseñas, sesiones, QR o autorizaciones de SQLite.

Para volver a la base local, restaura `DB_ENGINE=sqlite` en .env. Los dos motores
tienen sus datos independientes. No es necesario borrar ninguna base.

## 3. Infraestructura objetivo (pendiente de aprobación)

- App Service Linux, Python 3.12, instancia piloto separada de Marina y Andie.
- Azure Database for PostgreSQL Flexible Server, base y usuario dedicados.
- Preferir conectividad privada entre el App Service y PostgreSQL (integración
  de VNet y DNS privado según la red corporativa); no habilitar acceso general
  desde Internet. Limitar permisos de la aplicación y accesos administrativos.
- Entornos y secretos separados; usar App Settings y referencias de Key Vault
  cuando estén disponibles.
- HTTPS Only, TLS vigente, registro de diagnósticos, alertas, respaldo y
  restauración comprobada. Revisar región, cuota, presupuesto y políticas
  empresariales antes de crear recursos.
- Adjuntos: mantener almacenamiento privado y persistente. Para un piloto de
  control de acceso sin adjuntos, no habilitar publicación de /media/. Si se usan
  los módulos de archivos, resolver acceso autenticado, respaldo y almacenamiento
  compartido/privado antes de habilitarlos. No almacenarlos en el directorio
  temporal del código.

## 4. Variables del piloto

Configurar estas variables en App Service antes del despliegue. Son ejemplos,
no valores reales. Usar los nombres de host asignados a la aplicación y al
servidor. Generar una clave de Django única, sin el prefijo django-insecure-.
No compartir las claves por chat ni en capturas.

| Variable | Ejemplo / propósito |
| --- | --- |
| DJANGO_ENV | production |
| DJANGO_DEBUG | False |
| DJANGO_SECRET_KEY | secreto aleatorio exclusivo del piloto |
| DJANGO_ALLOWED_HOSTS | dominio asignado, sin esquema |
| DJANGO_CSRF_TRUSTED_ORIGINS | https://dominio-asignado |
| DJANGO_TRUST_PROXY | True sólo después de verificar que el proxy sobrescribe el encabezado X-Forwarded-Proto y no hay acceso directo al backend |
| DJANGO_MEDIA_ROOT | ruta persistente absoluta, por ejemplo /home/orion/media |
| DB_ENGINE | postgresql |
| DB_HOST | servidor PostgreSQL (FQDN que coincide con certificado) |
| DB_PORT | 5432 |
| DB_NAME | base dedicada |
| DB_USER | usuario de aplicación |
| DB_PASSWORD | secreto del usuario |
| DB_SSLMODE | verify-full |
| DB_SSLROOTCERT | ruta de un bundle PEM con raíces de confianza de Azure; comprobar existencia en runtime |
| ORION_WHATSAPP_WEBHOOK_URL | webhook HTTPS de ambiente autorizado |
| ORION_WHATSAPP_API_KEY | secreto compartido |
| ORION_WHATSAPP_REAL_ENABLED | False |
| SCM_DO_BUILD_DURING_DEPLOYMENT | true (si se usa build automatizado Oryx) |

Verificar HTTPS con el proxy antes de exponer el sitio. HSTS se inicia en 300
segundos, sin preload ni includeSubDomains deliberadamente hasta completar las
pruebas. El check --deploy puede advertir sobre esas opciones. No silenciar
advertencias de seguridad: evaluarlas según el dominio y política de TI.

## 5. Publicación y controles (siguiente fase)

1. Desplegar la rama revisada con build Python. Configurar el comando de inicio:
   `gunicorn --bind 0.0.0.0:8000 --workers 2 --timeout 120 OrionSecurity.wsgi:application`.
2. Confirmar que el build registra la instalación correcta de dependencias y el
   collectstatic. WhiteNoise sirve los estáticos versionados de Django y Unfold.
   Si el mecanismo de despliegue no realiza collectstatic, ejecutarlo como parte
   de la publicación antes de iniciar Gunicorn.
3. Ejecutar `python manage.py check --deploy`, `python manage.py migrate --plan`
   y posteriormente `python manage.py migrate` una sola vez, con un operador y
   permisos de migración aprobados. No lanzar migraciones desde cada worker ni
   ejecutar las pruebas de Django contra producción.
4. Crear un administrador piloto y cuentas de mínimo privilegio. Revisar
   exposición de API, administración, accesos por recinto, protección contra
   intentos de login, registros de auditoría y adjuntos. No dar por aprobada la
   seguridad completa sólo porque el check --deploy pase.
5. Comprobar HTTPS y cookies seguras, login/logout, estáticos de Unfold, PWA,
   QR por cámara, movimientos concurrentes, Excel y simulación de WhatsApp.
6. Validar recuperación de respaldo, atención de errores y rollback antes de
   habilitar notificaciones reales o recibir datos operativos.

## Referencias

- [Django: lista de comprobaciones de despliegue](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)
- [Microsoft Learn: Django y PostgreSQL en App Service](https://learn.microsoft.com/en-us/azure/app-service/tutorial-python-postgresql-app-django)
- [Microsoft Learn: configuración Python en App Service](https://learn.microsoft.com/en-us/azure/app-service/configure-language-python)
- [Microsoft Learn: TLS en PostgreSQL Flexible Server](https://learn.microsoft.com/en-us/azure/postgresql/security/security-tls-how-to-connect)
