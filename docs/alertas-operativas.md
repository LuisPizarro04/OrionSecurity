# Centro de alertas operativas — OrionSecurity

## Acceso

En el administrador: **Alertas operativas** o `/admin/alertas/`.
Disponible para superusuarios y supervisores de recintos activos. El supervisor
solo consulta recintos asignados; los guardias y el staff sin perfil no acceden.
Los registros antiguos sin recinto no se incluyen. Los filtros inválidos no
devuelven datos. Los enlaces llevan a los registros existentes con sus permisos.

## Reglas iniciales

| Categoría | Regla |
| --- | --- |
| Personas sin salida | Ingreso sin salida de un día anterior, o tras el cierre habitual del recinto más 30 minutos, con al menos 30 minutos desde el ingreso. Si existe una autorización extraordinaria vinculada del mismo recinto, no revocada, se respeta su término más 30 minutos. |
| Vehículos prolongados | Registro sin salida con al menos 8 horas de permanencia. Incluye vehículos internos; revisar según contexto. |
| QR rechazados | Eventos de validación o confirmación en las últimas 24 horas, excluyendo éxitos. Los resultados utilizado, revocado y no autorizado tienen prioridad visual. No se muestran datos del QR ni detalles sensibles. Los eventos cruzados con autorizaciones de recintos ajenos no se incluyen para supervisores. |
| WhatsApp | Autorizaciones no consumidas ni revocadas, no vencidas, de personas y recintos activos, con error o resultado incierto; procesamiento real de al menos 10 minutos; o envío pendiente sin QR emitido, con inicio dentro de 2 horas o jornada en curso. |

Las fechas se evalúan en la zona Chile configurada en Django. El cierre habitual
se usa como referencia todos los días; no se infiere una infracción ni se bloquea
un acceso por fin de semana, festivo o permanencia prolongada. Las autorizaciones
extraordinarias se consideran cuando están vinculadas al movimiento. Una
autorización pendiente puede no requerir WhatsApp, especialmente en desarrollo.
Las simulaciones no generan una alerta de error ni de procesamiento real.

El centro es de **solo lectura** y calcula las señales al cargar/actualizar.
No crea una tabla de alertas, no registra confirmaciones de lectura, no reintenta
envíos, no invalida QR y no cambia el estado de los registros. Cada categoría
muestra hasta 5 filas en el resumen, y permite acceder a todas con paginación de
25. Los totales son por categoría, no por personas únicas. Los QR dejan de
aparecer una vez transcurridas las 24 horas, pero conservan su auditoría.

## Instalación y pruebas

Copiar el contenido del ZIP en la raíz del repositorio (donde está manage.py),
respetando rutas. Requiere la versión previa con roles y recintos.
No hay modelos, migraciones ni dependencias nuevas.

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test acceso_obra.tests.test_alertas --keepdb
python manage.py test --keepdb
python manage.py runserver
```

Si se usa DEBUG=False y WhiteNoise, ejecutar también `python manage.py collectstatic --noinput`
antes de levantar el servidor para actualizar estilos.

### Verificación funcional

- Entrar como administrador y comprobar las cuatro tarjetas; filtrar por recinto.
- Entrar como supervisor y comprobar solo sus recintos, incluso al manipular la URL.
- Abrir un registro desde una alerta; registrar una salida mediante el flujo
  normal de guardia y actualizar alertas.
- Revisar eventos QR rechazados y los envíos pendientes de demostración sin
  usar teléfonos reales. Conservar los envíos reales deshabilitados.
- Seleccionar una categoría con más de 5 filas para consultar su paginación.
- Verificar que el guardia no puede ingresar a /admin/alertas/.

## Siguiente fase

Revisión de seguridad, configuración y documentación para Azure App Service.
Evaluar auditoría de atención de alertas y notificaciones Teams/n8n más adelante.
La integración BUK se mantiene fuera de esta versión.
