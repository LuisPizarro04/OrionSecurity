# OrionSecurity

**Sistema de control de acceso y gestión de seguridad para obras de construcción.**

OrionSecurity centraliza el registro de personas y vehículos, las autorizaciones de ingreso extraordinario y la operación diaria de portería. Se integra con **Marina**, asistente de Desarrollo Humano, para distribuir pases QR individuales por WhatsApp mediante n8n.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Desarrollo-003B57?logo=sqlite&logoColor=white)
![Estado](https://img.shields.io/badge/Estado-MVP%20validado-success)

> **Estado del proyecto (28 de diciembre de 2026):** MVP validado en desarrollo con SQLite, integración real con Marina Desarrollo y portal móvil PWA con navegación inferior y listas compactas. Configuración PostgreSQL/producción preparada para validación; despliegue y piloto pendientes.

## Contenido

- [Funcionalidades](#funcionalidades)
- [Flujo de autorización extraordinaria](#flujo-de-autorización-extraordinaria)
- [Capturas de referencia](#capturas-de-referencia)
- [Arquitectura y tecnologías](#arquitectura-y-tecnologías)
- [Instalación local](#instalación-local)
- [Configuración de WhatsApp](#configuración-de-whatsapp)
- [Operación y rutas](#operación-y-rutas)
- [Pruebas y seguridad](#pruebas-y-seguridad)
- [Siguientes pasos](#siguientes-pasos)

## Funcionalidades

| Módulo | Capacidades del MVP |
| --- | --- |
| Portal del guardia | PWA instalable, panel por recinto, navegación inferior, escaneo QR, registro manual de ingresos y salidas, movimientos del día y listas compactas desplegables. |
| Personas y vehículos | Identificación normalizada, registro de visitas, proveedores y vehículos externos; control de duplicados de ingresos activos. |
| Jornada laboral | Evaluación según horario del recinto, fines de semana y festivos de Chile. Jornada habitual de referencia: lunes a viernes, 07:00–19:00. |
| Autorizaciones | Creación individual, vigencia, recinto, persona autorizada, emisión, regeneración y revocación del pase. |
| Importación Excel | Plantilla descargable, revisión previa y confirmación de creación de autorizaciones; normalización de identificación y teléfonos. |
| WhatsApp / Marina | Simulación, envío de QR por plantilla con imagen, historial de intentos y manejo de respuestas aceptadas, rechazadas o inciertas. |
| Auditoría | Eventos de validación QR y registros de ingreso/salida asociados al guardia y al recinto. |
| Administración | Django Admin con Unfold para administrar los registros y autorizaciones. |

Durante la jornada habitual, el personal y los vehículos internos normalmente no requieren registro; los externos sí. Fuera de la jornada habitual (incluidos sábados, domingos y festivos), los ingresos internos requieren autorización extraordinaria. El panel refleja **ingresos registrados**, no la ocupación total de la obra.

## Flujo de autorización extraordinaria

1. Desarrollo Humano crea una autorización individual o importa un Excel con las columnas **RUT, Nombre y Teléfono**.
2. Confirma el recinto, fecha, horario y motivo. La importación no emite QR ni envía mensajes por sí sola.
3. Desde Unfold selecciona las autorizaciones y simula el envío o lo ejecuta si está expresamente habilitado.
4. OrionSecurity genera el pase individual y llama al webhook autenticado de n8n; este sube la imagen y envía la plantilla de Marina por WhatsApp.
5. El colaborador presenta el pase y su identificación en portería.
6. El guardia escanea el QR, verifica la identidad y confirma el ingreso.
7. El ingreso queda registrado y el pase se consume. Una nueva lectura se rechaza, incluso después de registrar la salida.

```mermaid
flowchart TD
    A["Desarrollo Humano"] --> B["Autorización individual o Excel"]
    B --> C["OrionSecurity · Django / Unfold"]
    C --> D["n8n · Envío QR"]
    D --> E["WhatsApp Cloud API · Marina"]
    E --> F["Colaborador recibe su pase"]
    F --> G["Guardia escanea QR"]
    G --> H{"¿Autorización válida?"}
    H -->|No| I["Rechazar y auditar"]
    H -->|Sí| J["Verificar identidad y confirmar"]
    J --> K["Registrar ingreso y consumir QR"]
```

## Capturas de referencia

Capturas realizadas en el entorno de pruebas durante el desarrollo. No contienen teléfonos reales ni imágenes de pases activos.

### Diseño móvil aprobado

Propuesta visual de la interfaz móvil, con datos ficticios. No es una captura de producción.

![Diseño de referencia de OrionSecurity Mobile](docs/images/portal-mobile-referencia.png)

### Portal operativo del guardia (etapa inicial)

Panel del recinto con indicadores y accesos a las operaciones de portería. Captura de una etapa inicial del portal; las funcionalidades que entonces aparecían pendientes se implementaron posteriormente.

![Panel operativo de OrionSecurity en una etapa inicial](docs/images/portal-guardia.webp)

### Validación y confirmación de identidad

La lectura de un QR válido muestra los datos necesarios para la verificación presencial. La identificación se presenta parcialmente ocultada.

![Validación QR de un visitante ficticio](docs/images/verificacion-qr.webp)

### Prevención de reutilización

Una vez confirmado el ingreso, el mismo pase no permite registrar otro acceso.

![Rechazo de un código QR ya utilizado](docs/images/qr-utilizado.webp)

### Importación masiva de autorizaciones

El formulario de Unfold permite descargar la plantilla Excel, cargarla y seleccionar las condiciones comunes de la jornada. Se muestra una vista previa antes de confirmar.

![Formulario de importación de autorizaciones por Excel](docs/images/importar-excel.webp)

## Arquitectura y tecnologías

| Capa | Tecnología |
| --- | --- |
| Backend | Python 3.12, Django 5.2 |
| API | Django REST Framework |
| Administración | Django Unfold |
| Portal de guardias | Templates de Django, HTML, CSS y JavaScript |
| Desarrollo local | SQLite; PostgreSQL configurable |
| Códigos QR | qrcode y Pillow |
| Excel | openpyxl |
| Festivos | holidays, zona horaria America/Santiago |
| Integración | requests, n8n y WhatsApp Cloud API |
| Infraestructura objetivo | Azure App Service y Azure Database for PostgreSQL (configuración preparada; despliegue pendiente) |

### Estructura principal

```text
OrionSecurity/
├── OrionSecurity/        # Configuración y rutas del proyecto
├── acceso_obra/          # Control de acceso, QR, portal y API
│   ├── services/        # Reglas de acceso, identificación, Excel y WhatsApp
│   ├── templates/       # Portal y acciones administrativas
│   ├── migrations/      # Historial de cambios del modelo
│   └── tests/           # Pruebas unitarias y de integración
├── guardias/             # Guardias y recintos asignados
├── users/                # Gestión de usuarios
├── turnos/               # Módulo base de turnos
├── libro_novedades/      # Módulo base de novedades e incidentes
├── notificaciones/       # Módulo base de notificaciones
├── api/                  # Aplicación base de API
├── docs/                 # Documentación e imágenes
├── .env.example
├── requirements.txt
└── manage.py
```

Los módulos base de turnos, novedades y notificaciones forman parte del proyecto original; no todos sus requisitos históricos se consideran completados en este MVP. Consulta la [especificación inicial](docs/requerimientos-iniciales.md).

## Instalación local

Requisitos: Python 3.12, Git y PowerShell. La rama del MVP es `feature/qr-access`.

```powershell
git clone -b feature/qr-access https://github.com/LuisPizarro04/OrionSecurity.git
cd OrionSecurity
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edita el archivo `.env` y asigna una clave secreta local, diferente de cualquier secreto productivo. Puedes generar una con:

```powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Configuración mínima:

```dotenv
DJANGO_ENV=development
DB_ENGINE=sqlite
DJANGO_SECRET_KEY=REEMPLAZAR_POR_CLAVE_LOCAL
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=
ORION_WHATSAPP_WEBHOOK_URL=
ORION_WHATSAPP_API_KEY=
ORION_WHATSAPP_REAL_ENABLED=False
```

No uses `DEBUG=True` en producción. Para alternar a PostgreSQL y el piloto, sigue la [guía de despliegue](docs/despliegue-azure.md).

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Si la base de desarrollo ya contiene un administrador, puedes crear otro con un nombre único. Desde el administrador, crea o revisa un recinto activo y asigna un usuario guardia a ese recinto.

- Administrador: [http://127.0.0.1:8000/admin/](http://127.0.0.1:8000/admin/)
- Portal: [http://127.0.0.1:8000/](http://127.0.0.1:8000/)

> El escaneo por cámara requiere un contexto seguro (HTTPS para dispositivos remotos; localhost en el mismo dispositivo) y permiso de cámara del navegador. La recepción de WhatsApp y la lectura QR fueron validadas en pruebas de desarrollo; el piloto móvil de producción está pendiente.

## Configuración de WhatsApp

OrionSecurity utiliza un webhook independiente de n8n; los tokens de Meta y el identificador del número remitente se gestionan en n8n, no en el código de este flujo Django.

| Variable | Descripción |
| --- | --- |
| `ORION_WHATSAPP_WEBHOOK_URL` | URL HTTPS del webhook publicado en el entorno correspondiente. |
| `ORION_WHATSAPP_API_KEY` | Clave compartida del webhook, enviada en el encabezado `X-Orion-Key`. |
| `ORION_WHATSAPP_REAL_ENABLED` | `False` por defecto; habilitar explícitamente solo si se requiere un envío real. |

El workflow de n8n debe validar la clave y el payload; en simulación responde sin cargar imágenes ni contactar a Meta. En modo real utiliza la credencial de WhatsApp del ambiente, carga el PNG y envía la plantilla. La respuesta distingue aceptación, rechazo y resultado incierto.

Configuración de la plantilla validada en **Marina Desarrollo**:

- Nombre: `orion_autorizacion_acceso_dv`.
- Categoría: Utilidad.
- Idioma: español de Chile (`es_CL`).
- Encabezado: imagen del QR.
- Variables del cuerpo (en orden): nombre, recinto, inicio y término de vigencia.

La plantilla debe estar aprobada en la misma cuenta WABA a la que pertenece el número remitente. **Una aceptación por Meta no equivale a entrega confirmada**; si el resultado es incierto, se requiere revisar el historial antes de reintentar. Mantén separados los webhooks, claves y credenciales de Desarrollo y Producción.

Para habilitar una prueba real, usa un destinatario de prueba autorizado, activa el envío tanto en Django como en n8n y vuelve a desactivarlo al finalizar. No publiques tokens, QR activos ni claves en el repositorio.

## Operación y rutas

| Ruta | Uso |
| --- | --- |
| `/login/` | Inicio de sesión del portal |
| `/admin/login/` | Inicio de sesión administrativo |
| `/admin/` | Resumen operativo |
| `/admin/reportes/` | Reportes y exportaciones |
| `/admin/alertas/` | Centro de alertas operativas |
| `/healthz/` | Comprobación básica de disponibilidad |
| `/guardia/` | Panel operativo |
| `/guardia/ingresos/` | Selector de ingreso de persona o vehículo |
| `/manifest.webmanifest` | Metadatos de instalación de la PWA |
| `/guardia/escaner/` | Escaneo y confirmación de autorización |
| `/guardia/personas/ingreso/` | Ingreso manual de personas |
| `/guardia/vehiculos/ingreso/` | Ingreso manual de vehículos |
| `/guardia/salidas/` | Registro de salidas |
| `/guardia/movimientos/` | Consulta de movimientos |
| `/admin/acceso_obra/autorizacionacceso/` | Gestión, importación y acciones de autorizaciones |
| `/admin/acceso_obra/intentoenviowhatsapp/` | Historial de intentos WhatsApp |

### API REST

Prefijo: `/api/v1/acceso_obra/`. Las siguientes operaciones requieren autenticación y deben respetar los permisos y el recinto del guardia.

| Ruta relativa | Operación |
| --- | --- |
| `qr/validar/` | Verificar el QR sin consumirlo |
| `qr/confirmar/` | Confirmar identidad y registrar ingreso |
| `personas/buscar/` | Buscar persona por identificación |
| `personas/ingreso/`, `personas/salida/` | Movimientos de personas |
| `vehiculos/ingreso/`, `vehiculos/salida/` | Movimientos de vehículos |
| `movimientos/activos/`, `movimientos/hoy/` | Consultas de movimientos |

## Pruebas y seguridad

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --check
python manage.py test
python -m pip check
```

La suite cubre QR, autorizaciones, revocación, integridad, concurrencia, jornada, API, portal, Excel y WhatsApp. Las ocho pruebas manuales de extremo a extremo (recepción del pase hasta registro, salida y rechazo de reutilización) fueron aprobadas el 23/12/2026 en Desarrollo.

Medidas incorporadas en el MVP:

- Autenticación de sesión para la API operativa de producción; acceso asociado al recinto. Los endpoints antiguos de token y CRUD están bloqueados en producción (se mantienen para desarrollo).
- Límite compartido de cinco intentos fallidos de autenticación por cuenta durante 15 minutos; recursos del escáner alojados localmente.
- Tokens QR aleatorios almacenados como hash; comprobación de vigencia, revocación y consumo.
- Confirmación explícita de identidad; prevención de ingresos duplicados e integridad de fechas.
- Auditoría de intentos de envío y validaciones; bloqueo de reenvíos ambiguos.
- Modo de envío real deshabilitado por defecto.

**Datos de desarrollo:** la copia SQLite que se ha compartido durante las pruebas debe contener únicamente datos sintéticos y no credenciales, sesiones vigentes ni secretos reutilizables. Al tratarse de un repositorio público, se recomienda retirarla del control de versiones y utilizar una base local reconstruible. Nunca usar la base de pruebas como base productiva. Revisar y rotar credenciales de prueba previamente compartidas antes del despliegue.

## Siguientes pasos

Consulta el [plan de lanzamiento V1.0](docs/lanzamiento-v1.md), la [guía de preparación de PostgreSQL y Azure](docs/despliegue-azure.md) y las [reglas del centro de alertas](docs/alertas-operativas.md).

- [x] MVP local: control de acceso, portal, autorizaciones, Excel y auditoría.
- [x] Integración real con Marina Desarrollo y validación de QR de extremo a extremo.
- [x] Portal móvil instalable, navegación inferior y listados desplegables.
- [x] Centro de alertas, reportes y permisos por recinto.
- [x] Controles de lanzamiento incorporados al código; pendiente validar en infraestructura real.
- [ ] Validar configuración de producción y revisar permisos, exposición de datos y secretos en Azure.
- [ ] Validar PostgreSQL con una base independiente y repetir las pruebas de concurrencia e integridad.
- [ ] Desplegar en Azure App Service con HTTPS, estáticos, almacenamiento de medios y respaldo.
- [ ] Aprobar y verificar la plantilla en Marina Producción; realizar prueba controlada.
- [ ] Ejecutar piloto con guardias en dispositivos reales y documentar operación.

---

Proyecto desarrollado por Luis Pizarro · OrionSecurity.
