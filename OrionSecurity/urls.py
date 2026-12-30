"""OrionSecurity URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from .auth_views import cerrar_sesion_admin
from acceso_obra.reportes import reportes
from acceso_obra.alertas import alertas
from .seguridad import salud

urlpatterns = [
    path("healthz/", salud, name="healthz"),
    path("", include("acceso_obra.portal_urls")),
    # Antes del AdminSite: conserva admin:logout y fija su destino.
    path('admin/logout/', cerrar_sesion_admin),
    path('admin/alertas/', admin.site.admin_view(alertas), name='orion_alertas'),
    path('admin/reportes/', admin.site.admin_view(reportes), name='orion_reportes'),
    path('admin/', admin.site.urls),
    path('api/v1/acceso_obra/', include('acceso_obra.urls')),
    path('api/v1/guardias/', include('guardias.urls')),
    path('api/v1/libro_novedades/', include('libro_novedades.urls')),
    path('api/v1/notificaciones/', include('notificaciones.urls')),
    path('api/v1/turnos/', include('turnos.urls')),
    path('api/users/', include('users.urls')),

]
