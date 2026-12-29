# Pantallas de acceso

- Administración: /admin/login/ → administrador; POST /admin/logout/ → /admin/login/.
- Guardia: /login/ → /guardia/ si tiene perfil habilitado; POST /logout/ → /login/.
- Los dos formularios siguen utilizando la autenticación y permisos de Django.
- El cierre de sesión administrativo usa una ruta explícita antes del AdminSite.
  Se conserva el nombre admin:logout y no se cambia LOGOUT_REDIRECT_URL.
- Los dos portales comparten la sesión de Django en un mismo navegador/origen.
  Cerrar una sesión también cierra el acceso al otro portal; esto no es una separación de cookies.
- El botón Mostrar/Ocultar contraseña es local y opcional, no transmite datos.
- Se conserva el manifiesto y los iconos PWA del portal de guardias.
- Se reutiliza el logo existente. Los colores distinguen los accesos: azul (guardia), violeta (admin).
- No se modifica settings.py ni el dashboard. No hay migraciones o dependencias nuevas.
- No se incorpora recuperación de contraseña, MFA ni limitación de intentos en esta etapa.

## Validar

```powershell
python manage.py check
python manage.py test acceso_obra.tests.test_auth_portales --keepdb -v 2
python manage.py test --keepdb
python manage.py collectstatic --noinput
```

Se esperan 12 tests nuevos y un total de 227 sobre la rama con 215 tests.
Las rutas templates/ y static/ globales van junto a manage.py.

## Portada inmersiva del administrador

Se utiliza la fotografía WebP original aportada por Luis, de 2048 × 1152 px,
sin alterar sus bytes. El fondo se adapta al tamaño de pantalla mediante CSS.
Solo se carga admin-cover.css en el acceso al administrador. El portal de
guardias conserva su propio diseño, rutas y metadatos PWA.
La imagen se sirve desde static: será visible sin autenticación y no debe
publicarse en GitHub ni desplegarse públicamente sin permiso de la empresa.

El ZIP incluye la actualización previa completa de login/logout más la portada,
por lo que también sirve si todavía no se había instalado esa versión.
Ahora se esperan 12 tests nuevos y 227 en total respecto a los 215 originales.
