"""HD-Olimpo: API UNIT3D con token.

Réplica de la definición de Prowlarr `hdolimpo-api.yml` (Prowlarr/Indexers,
definitions/v11). Lo que se replica tal cual: ruta, parámetros y su orden,
cabecera Authorization, perPage=100, orden por defecto y filtro de keywords.
Lo que NO se replica: el retoque de títulos (añadir SPANiSH, MULTi...), que
existe solo para el parser de Sonarr/Radarr; aquí el parser es español.
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlencode

from .base import Adaptador, Descarga, ErrorIndexador, ErrorLogin
from .modelos import Consulta, Origen, ReleaseIndexador, TipoLlamada

CATEGORIAS = {"peliculas": "1", "series": "2", "musica": "3", "documentales": "4"}
SEED_MINIMO = 345600  # 4 días, de la definición


def cadena_episodio(temporada: int | None, episodio: int | None) -> str:
    """EpisodeSearchString de Prowlarr: S01, S01E02 o vacío."""
    if temporada is None:
        return ""
    return f"S{temporada:02d}" + (f"E{episodio:02d}" if episodio is not None else "")


def keywords(consulta: Consulta) -> str:
    partes = [p for p in (consulta.texto, cadena_episodio(consulta.temporada, consulta.episodio)) if p]
    return " ".join(partes).replace(".", " ")  # keywordsfilters: re_replace "\." -> " "


class HDOlimpo(Adaptador):
    tipo = "hdolimpo"
    admite_ids = True

    def _cabeceras(self) -> dict[str, str]:
        token = self.cfg.secretos.get("token")
        if not token:
            raise ErrorLogin("Falta hdolimpo.token en el fichero de secretos")
        return {"Authorization": f"Bearer {token}"}

    def url_busqueda(self, consulta: Consulta) -> str:
        a = self.cfg.ajustes
        pares: list[tuple[str, str]] = [("categories[]", c) for c in consulta.categorias]
        candidatos = [
            ("name", keywords(consulta)),
            ("seasonNumber", "" if consulta.temporada is None else str(consulta.temporada)),
            ("episodeNumber", "" if consulta.episodio is None else str(consulta.episodio)),
            ("imdbId", (consulta.imdb_id or "").removeprefix("tt")),
            ("tmdbId", "" if consulta.tmdb_id is None else str(consulta.tmdb_id)),
            ("tvdbId", "" if consulta.tvdb_id is None else str(consulta.tvdb_id)),
            ("free[]", "100" if a.get("freeleech") else ""),
            ("sortField", a.get("sort", "created_at")),
            ("sortDirection", a.get("type", "desc")),
            ("perPage", "100"),
        ]
        pares += [(k, v) for k, v in candidatos if v]  # Cardigann omite inputs vacíos
        base = self.cfg.url_base.rstrip("/") + "/api/torrents/filter"
        return base + "?" + urlencode(pares)

    async def buscar(self, consulta: Consulta) -> list[ReleaseIndexador]:
        tipo = consulta.tipo_llamada
        r = await self.cliente.peticion(
            "GET", self.url_busqueda(consulta), tipo=tipo, origen=consulta.origen,
            cabeceras=self._cabeceras(), con_cookies=False,
        )
        if r.status_code in (401, 403):
            raise ErrorLogin(f"HD-Olimpo rechazó el token (HTTP {r.status_code})")
        if r.status_code >= 400:
            raise ErrorIndexador(f"HD-Olimpo HTTP {r.status_code}")
        try:
            datos = r.json()
        except ValueError:
            if "/login" in r.text or "Account is Banned" in r.text:
                raise ErrorLogin("HD-Olimpo no aceptó el token o la cuenta está baneada")
            raise ErrorIndexador("HD-Olimpo devolvió algo que no es JSON")
        return [self._release(f.get("attributes", {})) for f in datos.get("data", [])]

    def _release(self, a: dict) -> ReleaseIndexador:
        titulo = a.get("name") or ""
        ficheros = a.get("files") or []
        num = a.get("num_file")
        if self.cfg.ajustes.get("single_file_release_use_filename", True) and str(num) == "1" and ficheros:
            titulo = ficheros[0].get("name") or titulo
        fecha = None
        if a.get("created_at"):
            try:
                fecha = datetime.fromisoformat(a["created_at"].replace("Z", "+00:00"))
                if fecha.tzinfo is None:
                    fecha = fecha.replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        free = str(a.get("freeleech", "0%")).strip()
        factor_bajada = {"0%": 1.0, "25%": 0.75, "50%": 0.5, "75%": 0.25, "100%": 0.0}.get(free, 0.0)
        factor_subida = 2.0 if a.get("double_upload") else 1.0
        if a.get("featured"):
            factor_bajada, factor_subida = 0.0, 2.0
        return ReleaseIndexador(
            indexador_id=self.cfg.id,
            titulo=titulo,
            enlace_descarga=a.get("download_link") or "",
            enlace_detalles=a.get("details_link"),
            tamano=a.get("size"),
            seeders=a.get("seeders"),
            leechers=a.get("leechers"),
            grabs=a.get("times_completed"),
            fecha=fecha,
            categoria=str(a.get("category_id")) if a.get("category_id") is not None else None,
            tmdb_id=_entero(a.get("tmdb_id")),
            imdb_id=_imdb(a.get("imdb_id")),
            tvdb_id=_entero(a.get("tvdb_id")),
            factor_descarga=factor_bajada,
            factor_subida=factor_subida,
            seed_minimo_segundos=SEED_MINIMO,
            num_ficheros=_entero(num),
        )

    async def descargar(self, release: ReleaseIndexador, origen: Origen) -> Descarga:
        # Cardigann: cabeceras de search (Bearer), sin Referer, sin cookies.
        r = await self.cliente.peticion(
            "GET", release.enlace_descarga, tipo=TipoLlamada.GRAB, origen=origen,
            cabeceras=self._cabeceras(), con_cookies=False, seguir_redirecciones=True,
        )
        if r.status_code >= 400:
            raise ErrorIndexador(f"Descarga HD-Olimpo HTTP {r.status_code}")
        if not r.content.startswith(b"d"):
            raise ErrorIndexador("HD-Olimpo no devolvió un .torrent")
        return Descarga(torrent=r.content)

    async def probar(self) -> str:
        # Búsqueda vacía de 1 página, igual que el «Test» de Prowlarr.
        res = await self.buscar(Consulta(origen=Origen.MANUAL, prueba=True))
        return f"OK: {len(res)} resultados en la última página"


def _entero(v) -> int | None:
    try:
        return int(v) if v not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        return None


def _imdb(v) -> str | None:
    n = _entero(v)
    return f"tt{n:07d}" if n else None
