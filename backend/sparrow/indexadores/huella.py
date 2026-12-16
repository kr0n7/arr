"""Huella HTTP por indexador.

automatismo: lo mismo que envía Prowlarr (HttpClient + ManagedHttpDispatcher):
  - User-Agent `Prowlarr/<versión> (<so> <versión so>)` (UserAgentBuilder.cs).
  - Accept-Encoding gzip y br (AutomaticDecompression = GZip | Brotli).
  - HTTP/2 si el servidor lo ofrece, si no 1.1 (RequestVersionOrLower).
  - Sin Accept ni Accept-Language salvo que la definición los pida.
  La versión exacta NO se inventa: sale de la captura de la fase 0 y se guarda
  en el ajuste `indexadores.prowlarr_user_agent`.

identificado: herramienta que se identifica a sí misma, para sitios que aceptan
  automatismos poco ruidosos. User-Agent `Sparrow/<versión> (+bajo demanda)`
  (las cabeceras del indexador pueden sustituirlo), cabeceras mínimas, jitter pequeño.
  El ritmo bajo (sin RSS, caché, límites) lo ponen la plantilla y el presupuesto.

usuario: cabeceras de navegador que se configuran en la GUI (User-Agent y
  Accept-Language obligatorios), Referer de la propia web y ritmo conservador
  (jitter antes de cada petición y presupuestos bajos). No ejecuta JS, no baja
  recursos, no iguala TLS de navegador ni resuelve captchas.
"""
from __future__ import annotations

from dataclasses import dataclass

from .modelos import ConfigIndexador, PerfilHuella


class HuellaIncompleta(Exception):
    """Falta un dato de la huella; no se hace la petición."""


# Presupuestos por defecto por perfil: gobernador.PRESUPUESTO_DEFECTO (núcleo).
JITTER_USUARIO_SEGUNDOS = 25.0
JITTER_IDENTIFICADO_SEGUNDOS = 5.0


def version_app() -> str:
    try:
        from sparrow import __version__  # type: ignore[attr-defined]

        return str(__version__)
    except ImportError:
        return "dev"


def user_agent_identificado() -> str:
    return f"Sparrow/{version_app()} (+bajo demanda)"

CABECERAS_NAVEGADOR_BASE = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Upgrade-Insecure-Requests": "1",
}
OBLIGATORIAS_USUARIO = ("User-Agent", "Accept-Language")


@dataclass(frozen=True)
class Huella:
    cabeceras: dict[str, str]
    http2: bool
    jitter_segundos: float
    referer: str | None  # Referer por defecto en navegación (perfil usuario)


def construir_huella(cfg: ConfigIndexador, prowlarr_user_agent: str | None) -> Huella:
    if cfg.perfil == PerfilHuella.AUTOMATISMO:
        if not prowlarr_user_agent:
            raise HuellaIncompleta(
                "Falta el ajuste indexadores.prowlarr_user_agent (captura de la fase 0)."
            )
        return Huella(
            cabeceras={"User-Agent": prowlarr_user_agent, "Accept-Encoding": "gzip, br"},
            http2=True,
            jitter_segundos=0.0,
            referer=None,
        )

    if cfg.perfil == PerfilHuella.IDENTIFICADO:
        cab = {"User-Agent": user_agent_identificado(), "Accept-Encoding": "gzip, br"}
        cab.update(cfg.cabeceras)
        return Huella(
            cabeceras=cab,
            http2=True,
            jitter_segundos=float(cfg.ajustes.get("jitter_segundos", JITTER_IDENTIFICADO_SEGUNDOS)),
            referer=None,
        )

    faltan = [c for c in OBLIGATORIAS_USUARIO if not cfg.cabeceras.get(c)]
    if faltan:
        raise HuellaIncompleta(f"Perfil usuario sin cabeceras obligatorias: {', '.join(faltan)}")
    cabeceras = dict(CABECERAS_NAVEGADOR_BASE)
    cabeceras.update(cfg.cabeceras)
    return Huella(
        cabeceras=cabeceras,
        http2=True,
        jitter_segundos=float(cfg.ajustes.get("jitter_segundos", JITTER_USUARIO_SEGUNDOS)),
        referer=cfg.url_base,
    )
