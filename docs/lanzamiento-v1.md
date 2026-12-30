# OrionSecurity V1.0 — preparación del lanzamiento

## Estado y alcance

Esta es una candidata a lanzamiento, no una aplicación desplegada ni una
certificación de seguridad. El alcance funcional se congela: autorizaciones,
Excel, QR de uso único, portal de guardia, movimientos, Marina/WhatsApp,
dashboard, reportes, alertas y permisos por recinto. BUK queda para V2.

La actualización agrega django-axes 9.0.0 y sus migraciones de terceros;
actualiza sqlparse a 0.6.1; hospeda Bootstrap 5.3.3 y html5-qrcode 2.3.8
localmente con sus licencias. El código de ambas bibliotecas corresponde a
los paquetes npm oficiales de las versiones utilizadas anteriormente.

### Controles en código y riesgos restantes

| Control | Estado / acción |
| --- | --- |
| API de producción | Solo endpoints de sesión utilizados por el portal. Las rutas heredadas CRUD y login por token responden 404 en producción. No hay nuevas integraciones por API en V1. |
| Login | Cinco fallos por cuenta, 15 minutos; ambos portales comparten contador en BD. Se permite que el operador desbloquee una cuenta. No se confía en una IP de cliente reenviada. |
| Protección de abuso | El límite por cuenta no impide intentos distribuidos entre muchas cuentas y puede ser utilizado para bloquear una cuenta. Agregar restricción corporativa o WAF/rate limit en el perímetro y monitoreo antes de exposición amplia. |
| Cookies / caché | Producción: cookies seguras, sesión de hasta 12 h, respuestas no estáticas sin caché; HTTPS exigido. Validar proxy y TLS reales. |
| QR / frontend | Escáner y CSS Bootstrap del portal servidos desde static; no dependen de jsDelivr. Cámara únicamente del origen propio. Esto no significa uso sin conexión. |
| Permisos | Revalidar administrador, supervisor y guardia; supervisor nunca debe ver datos de recintos ajenos. El buscador de guardia por identificación exacta consulta el padrón transversal sin teléfono; confirmar con RRHH que corresponde al flujo. No permite listar el padrón. |
| Adjuntos de módulos heredados | /media/ no tiene ruta pública. No habilitar adjuntos hasta diseñar autorización de lectura, almacenamiento privado y retención. |
| WhatsApp | Mantener real deshabilitado en Django y n8n hasta prueba controlada y aprobación. No registrar el payload, QR ni teléfono completo en logs. |
| Git/secretos | SQLite sigue rastreado históricamente; excluirlo de futuros commits, evaluar historial, rotar claves previamente compartidas, revisar acceso al repo. |
| Dependencias | pip-audit informó avisos para sqlparse 0.5.3. Tras el cambio a 0.6.1, no reportó vulnerabilidades conocidas en la resolución de requirements.txt al momento de revisar. Repetir al desplegar; no implica garantía absoluta ni cubre dependencias JS. |
| Health check | GET /healthz/ devuelve 200 si puede consultar PostgreSQL y 503 ante fallo; no expone detalles de BD. No comprueba migraciones, n8n o WhatsApp. |

El check de Django deja visible axes.W006 porque se utiliza el nombre de cuenta
como clave de bloqueo (no IP de proxy compartida). Las advertencias HSTS sobre
subdominios y preload no se silencian: requieren decisión corporativa sobre el
dominio y confirmación de HTTPS. Revisar las advertencias de Unfold por colisión
de estáticos: el orden actual prioriza los de Unfold sobre Django.

## 1. Instalación local y aprobación

Ejecutar en PyCharm, en entorno virtual y base de desarrollo, nunca en producción:

```powershell
python -m pip install -r requirements.txt
python -m pip check
python manage.py check
python manage.py migrate --plan
python manage.py migrate
python manage.py makemigrations --check --dry-run
python manage.py test acceso_obra.tests.test_seguridad_lanzamiento --keepdb
python manage.py test --keepdb
python manage.py collectstatic --noinput
```

Con una cuenta ficticia, comprobar inicio/cierre de sesión en los dos portales,
cinco fallos y HTTP 429, recuperación luego de 15 minutos, cámara QR desde móvil,
roles y alertas. No probar el bloqueo con el único administrador real.
Si se bloquea una cuenta de prueba, operador autorizado:

```powershell
python manage.py axes_reset_username nombre_usuario_de_prueba
```

Programar limpieza periódica de sesiones vencidas (`clearsessions`) y revisar
retención de intentos Axes según política de TI. Nunca borrar auditoría de
movimientos o WhatsApp como parte de esa limpieza.

## 2. Higiene Git

Antes de publicar, cerrar el túnel ngrok si está abierto y detener procesos
que escriban SQLite. Si existe una base local que quieres conservar, respaldarla
fuera del repositorio. Verificar que .env esté ignorado y no crear un archivo
de secretos de producción en Git.

```powershell
git status -sb
git ls-files -- .env db.sqlite3
git check-ignore .env
# Solo si db.sqlite3 está rastreado y ya existe respaldo comprobado:
git rm --cached -- db.sqlite3
Test-Path .\db.sqlite3
```

El retiro del índice conserva la copia local pero no borra el historial de
GitHub. Coordinar con TI si corresponde pasar el repo a privado y revisar el
historial público; no reescribir historial ni hacer force-push sin autorización.
Rotar API keys, passwords, tokens, SECRET_KEY y cualquier sesión reutilizable
que haya quedado expuesta. No migrar datos de pruebas a producción.

Revisar los cambios antes de commit; no usar git add . sin verificar.

## 3. Azure — prerequisitos y orden

No crear recursos hasta contar con permisos y aprobación de la organización.
La base asignada de desarrollo no será la base del piloto.

1. Acordar suscripción, resource group, región, nombre, presupuesto y acceso
   al App Service Linux (Python 3.12). Separar de Marina/Andie. Seleccionar plan
   compatible con red privada y con slots si TI los requiere; no asumir que
   el plan actual los admite.
2. Crear base PostgreSQL dedicada (vacía), roles y conexión privada preferente.
   Usar un rol de migración autorizado y un rol de runtime de mínimo privilegio,
   sin CREATEDB, CREATEROLE ni SUPERUSER. Comprobar permisos de tablas/secuencias
   de Django, Axes y sesiones. Habilitar y probar restauración de respaldo.
3. Configurar App Settings según docs/despliegue-azure.md. Secreto Django exclusivo
   del ambiente, DB_SSLMODE=verify-full, CA confiable legible en runtime,
   host del certificado, acceso a Key Vault según disponibilidad. No reutilizar
   credenciales dev. Para Linux usar un bundle de CA verificado; no desactivar TLS.
4. Activar HTTPS Only, mínimo TLS 1.2 o política superior, y revisar que el proxy
   quite/sobrescriba X-Forwarded-Proto; solo entonces DJANGO_TRUST_PROXY=True.
   Validar host explícito y CSRF origin HTTPS. No abrir PostgreSQL a Internet.
5. Dejar ORION_WHATSAPP_REAL_ENABLED=False. Configurar webhook de ambiente
   aprobado y secreto distinto; no usar datos personales durante smoke tests.
6. Elegir publicación por una rama/commit aprobado (Deployment Center o artefacto
   de CI). Build Oryx con SCM_DO_BUILD_DURING_DEPLOYMENT=true cuando se use ese flujo.
   No publicar .env, SQLite, archivos de pruebas, ni credenciales. Confirmar que
   requirements se instala y collectstatic finaliza. No usar runserver.
7. Preparar la base mediante una ejecución autorizada de migraciones desde un
   operador con conectividad al servidor; no migrar automáticamente en cada worker.
   En entorno del App Service, con variables de producción y sin exponer secretos:

```bash
python manage.py check --deploy
python manage.py migrate --plan
python manage.py migrate
python manage.py migrate --check
python manage.py collectstatic --noinput
```

   Si el build no tiene configuración productiva o no conserva los estáticos,
   resolverlo en el pipeline antes de arrancar. El directorio code puede ser
   de sólo lectura con algunas estrategias; no depender de escrituras al iniciar.
8. Configurar Startup Command (punto inicial por medir, no dimensionamiento final):

```bash
gunicorn --bind 0.0.0.0:8000 --workers 2 --timeout 120 OrionSecurity.wsgi:application
```

   Evitar logs de cuerpos de request, query strings con identificadores, tokens
   y variables; activar diagnósticos de aplicación con acceso limitado.
9. Habilitar Health check en /healthz/. Esperar HTTP 200 sin redirección;
   ante 503 revisar conexión a BD. Azure requiere una respuesta exitosa sin
   redirección. Comprobar con el host real, HTTPS y proxy. No hacer público un
   endpoint de diagnósticos detallados.
10. Crear cuenta de administrador piloto mediante createsuperuser interactivo.
    Crear usuarios únicos para supervisores y guardias; no compartir cuentas.
    Cargar maestros de recintos y personas solamente tras aprobación de RRHH.
    No correr datos_demo en producción.

## 4. Aceptación y rollback

- [ ] Base productiva dedicada, TLS, backup restaurado en ambiente aislado.
- [ ] Versiones y dependencias auditadas; check --deploy revisado.
- [ ] Acceso HTTPS por móvil, sin redirect loop, cookies seguras.
- [ ] /healthz/ = 200, logs sin PII ni secretos, alertas por indisponibilidad.
- [ ] Login/logout, bloqueo y recuperación; acceso limitado por recinto.
- [ ] QR válido, utilizado, expirado, recinto incorrecto, doble lectura concurrente.
- [ ] Ingreso/salida de personas y vehículos; Excel validado; reportes y alertas.
- [ ] Portal funciona como aplicación instalada y cámara en teléfono real.
- [ ] Prueba WhatsApp de simulación; producción real solo tras aprobación del flujo y
      plantilla en WABA productiva, destinatario de prueba autorizado.
- [ ] Operador designado, canal de soporte y alternativa manual de portería.
- [ ] Candidato y commit verificados; respaldo inmediatamente antes de migración;
      plan de volver a la versión anterior y evaluar compatibilidad de datos.
- [ ] RRHH y Seguridad aprueban piloto restringido en Distrito Verde y fecha.

Si falla una prueba crítica, mantener acceso restringido y envíos reales apagados.
No hacer revert de migración ni restaurar BD sobre datos nuevos sin un plan
aprobado. Si se necesita rollback, preservar y reconciliar registros de acceso
del intervalo de operación. El tag v1.0.0 se crea después de aceptación, no ahora.

## Referencias oficiales

- Django: https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/
- Microsoft: https://learn.microsoft.com/en-us/azure/app-service/tutorial-python-postgresql-app-django
- Microsoft: https://learn.microsoft.com/en-us/azure/developer/python/configure-python-web-app-on-app-service
- Microsoft: https://learn.microsoft.com/en-us/azure/app-service/monitor-instances-health-check
- Axes: https://django-axes.readthedocs.io/en/stable/4_configuration.html
