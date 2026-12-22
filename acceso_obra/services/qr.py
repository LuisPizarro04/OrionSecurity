
import hashlib
import secrets
from io import BytesIO

import qrcode


QR_PREFIX = "ORION1:"


def generar_token() -> str:
    """
    Genera un token aleatorio criptográficamente seguro.
    """
    return secrets.token_urlsafe(32)


def calcular_hash(token: str) -> str:
    """
    Genera el hash SHA-256 del token.
    """
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def construir_payload(token: str) -> str:
    """
    Construye el contenido que almacenará el QR.
    """
    return f"{QR_PREFIX}{token}"


def extraer_token(payload: str) -> str:
    """
    Extrae el token desde un QR de OrionSecurity.
    """
    if not isinstance(payload, str):
        raise ValueError("Contenido QR inválido.")

    if not payload.startswith(QR_PREFIX):
        raise ValueError("El QR no pertenece a OrionSecurity.")

    token = payload[len(QR_PREFIX):]

    if len(token) != 43 or any(
        c not in
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "abcdefghijklmnopqrstuvwxyz"
        "0123456789-_"
        for c in token
    ):
        raise ValueError("Token QR inválido.")

    return token


def generar_imagen_qr(token: str) -> BytesIO:
    """
    Genera una imagen PNG del QR en memoria.
    """
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )

    qr.add_data(construir_payload(token))
    qr.make(fit=True)

    imagen = qr.make_image(
        fill_color="black",
        back_color="white",
    )

    buffer = BytesIO()
    imagen.save(buffer, format="PNG")
    buffer.seek(0)

    return buffer
