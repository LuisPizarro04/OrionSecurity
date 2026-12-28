"""Metadatos públicos de instalación del portal; no contienen datos de sesión."""
from django.http import JsonResponse
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_safe


@require_safe
def manifest(request):
    payload = {
        "id": reverse("portal-dashboard"),
        "name": "OrionSecurity",
        "short_name": "OrionSecurity",
        "description": "Portal de control de acceso para guardias",
        "lang": "es-CL",
        "start_url": reverse("portal-inicio"),
        # El login y el logout también pertenecen al portal.
        "scope": reverse("portal-inicio"),
        "display": "standalone",
        "background_color": "#f3f6fa",
        "theme_color": "#142238",
        "icons": [
            {"src": static("acceso_obra/pwa/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": static("acceso_obra/pwa/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": static("acceso_obra/pwa/icon-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    response = JsonResponse(payload, content_type="application/manifest+json")
    response["Cache-Control"] = "no-cache"
    return response
