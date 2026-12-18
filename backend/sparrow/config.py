import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


PREFIJO = "SPARROW_"
PREFIJO_ANTIGUO = "ECOARR_"  # nombre anterior de la app: sus variables siguen valiendo


def compatibilidad_entorno() -> None:
    """Copia ECOARR_X a SPARROW_X si esta no está definida (instalaciones anteriores)."""
    for k, v in list(os.environ.items()):
        if k.startswith(PREFIJO_ANTIGUO):
            os.environ.setdefault(PREFIJO + k[len(PREFIJO_ANTIGUO):], v)


compatibilidad_entorno()


def _bd_defecto() -> str:
    # Dentro del contenedor: Postgres interno por socket unix. Fuera: localhost.
    if os.path.isdir("/run/postgresql") and os.path.isdir("/app/backend"):
        return "postgresql+asyncpg://sparrow@/sparrow?host=/run/postgresql"
    return "postgresql+asyncpg://sparrow:sparrow@localhost:5432/sparrow"


class Ajustes(BaseSettings):
    model_config = SettingsConfigDict(env_prefix=PREFIJO, env_file=".env", extra="ignore")

    bd_url: str = _bd_defecto()
    secretos: str = "/run/secrets/sparrow.toml"
    # Token de larga duración de Home Assistant (avisos al móvil), montado
    # como fichero de solo lectura; su contenido nunca pasa por la BBDD.
    ha_token: str = "/run/secrets/ha_token"
    cookie_secure: bool = False
    autoaprobar: bool = False
    admin_usuario: str | None = None
    admin_password: str | None = None
    web_dir: str = "/app/web"
    datos: str = "/data"

    sesion_dias: int = 30
    login_max_fallos: int = 5
    login_ventana_min: int = 15


@lru_cache
def ajustes() -> Ajustes:
    return Ajustes()
