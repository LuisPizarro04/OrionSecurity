from django.contrib.auth import authenticate
from rest_framework.authtoken.models import Token
from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny

@api_view(['POST'])
@permission_classes([AllowAny])  # Permite que cualquier usuario acceda sin autenticación
def login(request):
    username = request.data.get('username')
    password = request.data.get('password')
    if not isinstance(username, str) or not isinstance(password, str) or len(username) > 150:
        return Response({"error": "Credenciales inválidas"}, status=400)

    user = authenticate(request=request._request, username=username, password=password)

    if user is not None:
        token, _ = Token.objects.get_or_create(user=user)
        return Response({'token': token.key})
    else:
        return Response({'error': 'Credenciales inválidas'}, status=400)
