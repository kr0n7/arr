from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.models import Evento


def registrar(s: AsyncSession, tipo: str, mensaje: str, *, nivel: str = "info", obra_id: int | None = None, **datos) -> None:
    """Añade un evento a la sesión (el commit lo hace quien llama)."""
    s.add(Evento(tipo=tipo, nivel=nivel, mensaje=mensaje, obra_id=obra_id, datos=datos))
