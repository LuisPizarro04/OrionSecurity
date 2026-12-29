# Reportes administrativos y navegación

## Instalación
Copiar los archivos del ZIP a las rutas correspondientes de la raíz de OrionSecurity.
Se reemplazan únicamente `OrionSecurity/settings.py` y `OrionSecurity/urls.py`;
los demás archivos son nuevos. El paquete se preparó sobre `feature/qr-access`
(99fa14e). Si hay cambios locales en esos dos archivos, combinarlos en lugar de sobrescribirlos.
No requiere migraciones ni dependencias nuevas (usa el openpyxl y Unfold instalados).

```powershell
python manage.py check
python manage.py test acceso_obra.tests.test_reportes --keepdb
python manage.py test --keepdb
python manage.py runserver
```

Si DEBUG=False, ejecutar `python manage.py collectstatic --noinput` antes de levantar el servidor
para actualizar los estáticos de WhiteNoise. No es necesario cambiar las variables de entorno.

Ingresar a `/admin/reportes/` con un superusuario activo. También está disponible desde el menú;
los permisos para cada modelo se obtienen de Django Admin, y los grupos sin modelos accesibles
no se muestran. El grupo de la página actual se expande automáticamente (Unfold 0.81.0).
Los enlaces de nuevos modelos administrativos quedan accesibles en "Otras funciones".

## Criterios de cada reporte

- **Movimientos de personas:** una fila por registro de acceso con entrada o salida dentro del
  período. Ingresos y salidas se cuentan por su propio instante, incluso si la entrada fue el día
  anterior. Personas únicas incluye las personas de esos registros. Los indicadores y las filas
  usan los filtros de recinto, tipo y empresa (coincidencia parcial sin distinción de mayúsculas).
- **Vehículos:** mismo criterio por patente y conductor; tipo de vehículo y empresa son filtros.
  Patentes únicas se cuentan por el valor guardado.
- **Ocupación actual:** registros con entrada hasta el instante de consulta y sin salida; incluye
  entradas antiguas y recintos inactivos. Totales de ambos tipos según recinto y selector para
  consultar/exportar personas o vehículos por separado.
- **Autorizaciones:** se muestran autorizaciones cuya ventana de vigencia intersecta el rango.
  El rango puede incluir fechas futuras (hasta 365 días desde hoy). Estado actual con prioridad
  utilizada, revocada, vencida, programada, inactiva si la persona o el recinto lo están, vigente.
  Una autorización vigente no implica que exista un QR emitido.
- **Auditoría QR:** eventos registrados durante el rango, con filtro por resultado. Exitosos son
  QR válido, ingreso registrado u operación exitosa; los demás se cuentan como no exitosos
  (no necesariamente un ataque o error técnico).
- **WhatsApp:** intentos creados en el período, con filtro de estado. Distingue real y simulación;
  "Aceptado por Meta" no significa entregado ni leído. Se omiten teléfonos y message IDs, y
  no se exportan tokens ni detalles técnicos de eventos QR.

El rango de fechas es inclusivo por día civil en America/Santiago; los reportes de sucesos
excluyen registros futuros. Se admiten hasta 366 días por consulta. La permanencia promedio se
calcula sobre registros con salida en el rango; la permanencia de una fila abierta es hasta
el momento de consulta. El estado mostrado siempre es actual, no un estado reconstruido
a la fecha final del filtro. Al cambiar de pestaña se conserva el recinto; los demás filtros
se reinician al valor por defecto.

## Excel

Exporta todos los registros filtrados de la pestaña seleccionada, con un máximo de 50.000 filas
por descarga (si se excede, pide acotar los filtros sin entregar un archivo parcial).
Incluye una hoja Registros, con encabezados, autofiltro, fechas/horas locales y permanencias
numéricas; otra hoja Consulta contiene criterios y métricas resumidas. Los textos se escriben
como texto literal para evitar fórmulas originadas en datos de usuario. Las exportaciones contienen
datos de acceso personales: mantenerlas en canales internos autorizados.
La vista no escribe en las tablas ni emite QR ni invoca WhatsApp.

## Validación funcional
1. Iniciar sesión como administrador, revisar los grupos del menú y abrir/cerrar sus encabezados.
2. Entrar a Reportes, comprobar las seis pestañas y sus estados vacíos.
3. Filtrar por recinto y un rango de fechas con datos demo.
4. En movimientos comprobar las entradas, salidas, permanencia y paginación.
5. Descargar Excel y comprobar que coincide todo el conjunto filtrado, no solo la primera página.
6. En ocupación seleccionar Personas y después Vehículos; revisar el total de ambos.
7. Revisar autorizaciones por estado y los filtros de QR y WhatsApp.
8. Con staff sin superusuario o guardia, comprobar que no puede acceder ni exportar.

Pruebas de entrega: 11 nuevas pruebas de reportes/menú; suite local completa sobre
SQLite: 248 contabilizadas, OK (una prueba PostgreSQL omitida). La suite de PostgreSQL de
desarrollo debe ejecutarse en el entorno del proyecto.
