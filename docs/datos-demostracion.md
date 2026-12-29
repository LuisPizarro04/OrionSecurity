# Generador de datos de demostración

Sólo habilitado si DJANGO_ENV=development, DJANGO_DEBUG=True y la conexión
PostgreSQL corresponde a orionsecurity_dev (o test_orionsecurity_dev).
No se puede ejecutar en SQLite ni en producción. Utilizar con el servidor
apagado si se realizará una limpieza.

## Crear

```powershell
python manage.py datos_demo --crear --admin admin
```

El administrador debe existir y ser un superusuario activo, no se modifica.
Se crean tres recintos DEMO, seis guardias (orion_demo_g01 a orion_demo_g06),
40 empleados ficticios (10 internos y 30 externos), 10 visitantes ficticios,
15 patentes, 105 movimientos de personas, 45 de vehículos y 30 autorizaciones.
Histórico de tres días anteriores más el día actual.
Se dejan 9 personas y 4 vehículos dentro y 12 autorizaciones vigentes.
Los RUT/identificadores, patentes y nombres están marcados como DEMO y
no se proporcionan teléfonos, correos ni contraseñas. No se emiten QR ni
se generan intentos de WhatsApp. El comando no llama a n8n ni a Meta.

Para probar el portal con un guardia de demostración, habilita su contraseña:
```powershell
python manage.py changepassword orion_demo_g01
```

No reutilices contraseñas reales. Los usuarios DEMO nunca son staff o superusuarios.
La contraseña se asigna localmente y no se imprime ni se registra.
El login de guardias es /login/; el panel de administración es /admin/.

## Limpiar

Cerrar las sesiones DEMO y detener el servidor antes de ejecutar:
```powershell
python manage.py datos_demo --limpiar --confirmar
```

La limpieza sólo borra el lote original etiquetado como ORION-DEMO-V1, tras
verificar sus identificadores, cantidades y dependencias. Si existen registros
posteriores, QR emitidos con eventos, cambios de turno, permisos asignados u
otras referencias que no forman parte del lote, se cancela y revierte toda
la operación. No se eliminan automáticamente los registros creados durante
pruebas manuales; revisarlos antes de intentar limpiar. No se sobrescribe
ni se regenera un lote existente. No se toca la base SQLite.

No ejecutar en bases compartidas sin autorización. Tomar respaldo de la base
de desarrollo antes de la limpieza. No publicar una base con datos DEMO.

## Pruebas

```powershell
python manage.py check
python manage.py test acceso_obra.tests.test_datos_demo --keepdb -v 2
python manage.py test --keepdb
```

10 nuevas pruebas (237 en total respecto de 227). No hay migraciones ni
dependencias nuevas.
