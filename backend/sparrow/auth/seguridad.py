"""Contraseñas (argon2id), tokens de sesión y tokens API (SHA-256, son de alta entropía)."""
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_ph = PasswordHasher()  # argon2id con los parámetros por defecto de argon2-cffi
PREFIJO_TOKEN = "spw"
PREFIJOS_ACEPTADOS = (PREFIJO_TOKEN, "eco")  # "eco": tokens emitidos con el nombre anterior
JERARQUIA = {"lectura": 0, "peticiones": 1, "admin": 2}
AMBITO_POR_ROL = {"admin": "admin", "usuario": "peticiones"}
PASSWORD_MIN = 8


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verificar_password(hash_: str, password: str) -> bool:
    try:
        return _ph.verify(hash_, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def necesita_rehash(hash_: str) -> bool:
    return _ph.check_needs_rehash(hash_)


# Hash ficticio para igualar tiempos cuando el usuario no existe.
HASH_FICTICIO = _ph.hash("sparrow-ficticio")


def sha256(valor: str) -> str:
    return hashlib.sha256(valor.encode()).hexdigest()


def nuevo_token_sesion() -> tuple[str, str]:
    """Devuelve (token en claro para la cookie, hash para la BBDD)."""
    t = secrets.token_urlsafe(32)
    return t, sha256(t)


def nuevo_token_api() -> tuple[str, str, str]:
    """Devuelve (token completo, prefijo, hash del secreto). Formato spw_<prefijo>_<secreto>."""
    prefijo = secrets.token_hex(4)
    secreto = secrets.token_urlsafe(32)
    return f"{PREFIJO_TOKEN}_{prefijo}_{secreto}", prefijo, sha256(secreto)


def partir_token_api(token: str) -> tuple[str, str] | None:
    partes = token.split("_", 2)
    if len(partes) != 3 or partes[0] not in PREFIJOS_ACEPTADOS or not partes[1] or not partes[2]:
        return None
    return partes[1], partes[2]


def comparar_hash(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


def ambito_cubre(tiene: str, necesita: str) -> bool:
    return JERARQUIA[tiene] >= JERARQUIA[necesita]


def recortar(ambito: str, rol: str) -> str:
    """Ámbito efectivo: nunca más que el que permite el rol actual del dueño."""
    tope = AMBITO_POR_ROL[rol]
    return ambito if JERARQUIA[ambito] <= JERARQUIA[tope] else tope
