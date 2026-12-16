from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Ajustes(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ECOARR_", env_file=".env", extra="ignore")

    bd_url: str = "postgresql+asyncpg://ecoarr:ecoarr@localhost:5432/ecoarr"
    secretos: str = "/run/secrets/ecoarr.toml"
    cookie_secure: bool = False
    autoaprobar: bool = False
    admin_usuario: str | None = None
    admin_password: str | None = None
    web_dir: str = "/app/web"
    datos: str = "/data"

    # Cliente de descargas de respaldo si no hay ninguno dado de alta en la base (descargas.cliente).
    # La contraseña va solo en secretos ([transmission] password); [transmission] url/usuario
    # en secretos, si existen, mandan sobre estos valores.
    transmission_url: str | None = None
    transmission_usuario: str | None = None

    sesion_dias: int = 30
    login_max_fallos: int = 5
    login_ventana_min: int = 15


@lru_cache
def ajustes() -> Ajustes:
    return Ajustes()
