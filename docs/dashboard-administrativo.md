# Dashboard administrativo

El panel se muestra en /admin/ exclusivamente a superusuarios activos con acceso al administrador.
Los demás usuarios conservan el índice habitual de Unfold. No otorga nuevos permisos.
La asignación de supervisores a recintos deberá implementarse antes de habilitar acceso a esos perfiles.

- Estado actual: ingresos abiertos (sin salida), incluyendo los de días anteriores.
  Los recintos inactivos y los registros sin recinto no se ocultan en el total global.
- Autorizaciones vigentes: no consumidas, no revocadas, dentro del intervalo de vigencia,
  con persona y recinto activos. No requiere haber emitido o enviado un QR.
- Fecha de movimientos: aplica a ingresos, salidas, gráfico y últimos movimientos.
  La fecha anterior no cambia la ocupación actual. Las salidas se cuentan por su fecha,
  incluso si la entrada ocurrió otro día. El total de movimientos suma personas y vehículos,
  no personas únicas.
- Recinto: aplica a todas las métricas. Se incluye la opción de recintos inactivos.
- Las franjas son de dos horas civiles en America/Santiago, según la configuración del proyecto.
- Los datos se consultan al abrir/actualizar el panel; no hay streaming ni actualización automática.
- Los enlaces de las tarjetas abren los listados de administración generales.
  Los enlaces de movimientos apuntan al registro concreto.
- No se cambian modelos, datos, permisos, QR ni portal operativo de guardias.

## Instalación

Descomprimir en la raíz del proyecto, conservando rutas.
El único archivo existente que se reemplaza es OrionSecurity/settings.py
(basado en el commit 54acd68; si lo modificaste después, agrega manualmente
la clave DASHBOARD_CALLBACK en UNFOLD sin sustituir tus cambios).

```powershell
python manage.py check
python manage.py test acceso_obra.tests.test_dashboard --keepdb -v 2
python manage.py test --keepdb
python manage.py collectstatic --noinput
python manage.py runserver
```

Esperado: 10 pruebas nuevas; 215 en total sobre la rama que tenía 205.
No requiere nuevas dependencias ni migraciones.
