# Roles y permisos por recinto

## Instalación

Aplicar el ZIP sobre la rama `feature/qr-access` (base verificada: 7217927, después de Reportes).
Copiar conservando las rutas y combinar modificaciones locales si existen. La migración 0011
crea SupervisorRecinto y su relación muchos-a-muchos de recintos; no cambia usuarios existentes
ni el modelo de autenticación. No se agregan dependencias.

```powershell
python manage.py check
python manage.py migrate
python manage.py makemigrations --check --dry-run
python manage.py test acceso_obra.tests.test_roles_recintos --keepdb
python manage.py test --keepdb
python manage.py runserver
```

Realizar las pruebas en desarrollo y conservar la copia de seguridad habitual de la base.

## Perfiles

- Administrador: usuario activo marcado staff y superusuario. Conserva administración global.
- Supervisor: usuario de autenticación real (auth.User), activo, staff, NO superusuario, con
  SupervisorRecinto activo. Puede tener varios recintos; sin asignaciones ve un conjunto vacío.
  No necesita pertenecer a un grupo o tener permisos Django adicionales. Un staff sin perfil
  activo no puede consultar datos administrativos, aunque tenga permisos genéricos de Django.
- Guardia: usuario activo con perfil Guardia y recinto activo asignado. Usualmente no staff.
  Mantiene las rutas operativas existentes, con la consulta puntual del padrón global por
  identificación necesaria para el registro de personas. No tiene CRUD global.
- Operación del supervisor/administrador: si debe escanear QR o registrar ingresos/salidas,
  asignar también un perfil Guardia. Este sigue siendo de un recinto operativo a la vez;
  en el caso del supervisor debe estar dentro de sus recintos autorizados. Cambiar el recinto
  operativo requiere gestión del administrador. La supervisión multi-recinto no cambia los
  registros históricos ni la asignación operativa. El login del guardia sigue siendo /login/.

## Crear supervisor de prueba

1. Abrir `/admin/auth/user/add/` como superusuario (modelo auth.User; NO Usuarios (legado)).
2. Crear `supervisor_demo` con contraseña de prueba. Guardar.
3. En su ficha marcar Activo y Staff; dejar Superusuario desmarcado. No añadir grupos/permisos.
4. Ir a Administración > Supervisores de recintos > Añadir.
5. Seleccionar el usuario y enviar al cuadro de seleccionados, por ejemplo, DEMO · Obra Norte
   y DEMO · Obra Centro; dejar activo y guardar.
6. Iniciar sesión en una ventana privada en `/admin/login/`. Confirmar que el dashboard, reportes,
   listas y filtros muestran exclusivamente esas obras. Desactivar el perfil o quitar recintos
   y refrescar: el permiso se recalcula en cada solicitud.
7. Si necesita operaciones de portería, crear un Guardia para ese usuario con uno de sus
   recintos asignados y probar desde /login/. Al eliminar un perfil de supervisor, un perfil
   Guardia existente conserva su rol operativo independiente; si se quiere revocar toda
   actividad de esa cuenta, desactivar el usuario o retirar también su Guardia.

## Decisiones de seguridad y alcance

- La matriz se aplica en servidor, no solo en navegación. El supervisor puede consultar
  recintos, personas asociadas, movimientos, autorizaciones, auditoría QR y envíos WhatsApp;
  puede crear/editar autorizaciones no emitidas, emitir/reemitir/revocar QR, importar autorizaciones,
  simular/enviar WhatsApp según la configuración global. No puede editar los maestros globales,
  eliminar registros ni gestionar usuarios, grupos, guardias, turnos, tokens u otros módulos sin
  aislamiento. No se habilita CRUD de movimientos para el supervisor, que registra movimientos
  mediante el portal operativo. El listado, detalle, búsqueda autocomplete, acciones, filtros,
  exportación y servicios de QR/Excel/WhatsApp verifican alcance.
- PersonaAcceso es un padrón global, no una tabla por obra. Para supervisores se muestran solo
  las personas vinculadas por autorización o ingreso a algún recinto asignado. En importaciones
  pueden crear colaboradores nuevos o reusar personas dentro de su alcance. Si la identificación
  existe únicamente fuera de su alcance (o sin vínculos), se solicita revisión por administrador
  sin presentar los datos del tercero. La actualización de teléfonos de personas existentes
  es exclusiva de administradores. Para el guardia, la búsqueda puntual global por identificación
  es parte del flujo de registro existente; no devuelve movimientos de otras obras.
- La autorización existente no cambia de persona/recinto desde el perfil supervisor. Los
  movimientos sin recinto solo son visibles al administrador. Los eventos QR con una referencia
  a autorización de otra obra solo se muestran al administrador, aunque el evento se haya
  registrado en un recinto asignado al supervisor; evita revelar datos de la otra obra.
- Las API CRUD de personas/movimientos permiten solo lectura de su alcance a supervisores;
  el administrador conserva CRUD anterior. Las API CRUD de guardias, turnos, novedades y
  notificaciones quedan restringidas a superusuario hasta diseñar permisos específicos.
  Antes eran accesibles a cualquier usuario autenticado. Evaluar integraciones externas
  que consumieran esas API con cuentas no administrativas; no otorgar superusuario por comodidad.
- Se deshabilita búsqueda global de Unfold e historial administrativo genérico para usuarios
  no superusuarios, evitando resultados en caché o nombres de objetos de asignaciones anteriores.
  Las búsquedas dentro de listados y autocomplete de autorización permanecen disponibles.
- Los grupos de Django por sí solos ya no conceden acceso global a staff sin asignación.
  En el test previo de reportes se ajustó esa expectativa de forma intencional.
- Para proteger la asignación de supervisores a obras demo, retirar esas asignaciones antes
  de ejecutar `datos_demo --limpiar --confirmar`.

## Pruebas funcionales

- Supervisor con dos obras: consultar, exportar y filtrar.
- Intentar seleccionar una tercera obra por URL o editando el ID; no debe devolver datos.
- Abrir autorización de obra propia y enviar simulación; no activar envíos reales por esta prueba.
- Probar importación con nuevo colaborador ficticio, otra obra no permitida y persona ajena.
- Probar ingreso con Guardia asignado en obra propia, QR de otra obra y restricción del CRUD.
- Iniciar sesión como administrador y comprobar que conserva acceso a todas las obras.
- Retirar una asignación, confirmar que deja de tener acceso a ella sin reiniciar el servidor.
- Iniciar sesión como Guardia de prueba y comprobar que el portal operativo sigue funcionando.

Esta revisión cubre la suite automatizada local con SQLite y requiere la nueva ejecución contra
PostgreSQL de desarrollo antes de desplegar. No es una auditoría de seguridad exhaustiva.
