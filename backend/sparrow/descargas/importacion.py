"""Importación: hardlink de la descarga a la biblioteca, sin copiar ni mover.

El torrent sigue sembrando desde `downloads` y la biblioteca apunta al mismo
inodo. Requiere que descargas y biblioteca estén en el mismo sistema de ficheros.
Formatos de nombre configurables: los de Sonarr/Radarr actuales se leen en la
migración (ajuste `importacion.formatos`); los de abajo son solo el respaldo.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

EXT_VIDEO = {".mkv", ".mp4", ".avi", ".m4v", ".ts", ".m2ts", ".wmv", ".mov"}
EXT_SUBS = {".srt", ".ass", ".ssa", ".sub", ".idx"}
MIN_BYTES_VIDEO = 50 * 1024**2
RE_MUESTRA = re.compile(r"(?i)(\bsample\b|\bmuestra\b|\btrailer\b)")

FORMATOS_DEFECTO = {
    "pelicula": "{titulo} ({anio}) {{tmdb-{tmdb_id}}}/{titulo} ({anio}){calidad}{ext}",
    "serie": "{titulo} ({anio}) {{tmdb-{tmdb_id}}}/Season {temporada:02d}/"
             "{titulo} - S{temporada:02d}E{episodio:02d}{calidad}{ext}",
}


class ErrorImportacion(Exception):
    pass


@dataclass
class MapeoRutas:
    """Ruta que ve el cliente de descargas -> ruta que ve el contenedor de Sparrow."""

    remota: str = ""
    local: str = ""

    def a_local(self, ruta: str) -> Path:
        if self.remota and dentro_de(ruta, self.remota):
            return Path(self.local + ruta[len(self.remota):])
        return Path(ruta)


@dataclass
class DestinoObra:
    tipo: str  # 'pelicula' | 'serie'
    raiz: str  # p. ej. /media/peliculas
    titulo: str
    anio: int | None
    tmdb_id: int
    temporada: int | None = None
    episodios: list[int] = field(default_factory=list)
    # Carpeta que ya tiene la obra en la biblioteca (p. ej. la que creó Sonarr/Radarr).
    # Si existe, sustituye a la carpeta de la plantilla para no partir la obra en dos.
    carpeta: str | None = None


def raiz_por_defecto(raices: dict, tipo: str, anime: bool = False) -> str:
    """Carpeta de la biblioteca para una obra nueva: la de anime si existe y toca, si no la del tipo."""
    if anime and raices.get(f"anime_{tipo}"):
        return raices[f"anime_{tipo}"]
    if not raices.get(tipo):
        raise ErrorImportacion(f"no hay carpeta de biblioteca para «{tipo}» (Ajustes › Carpetas)")
    return raices[tipo]


def dentro_de(ruta: str, base: str) -> bool:
    """True si `ruta` es `base` o está debajo (sin trucos con «..»)."""
    r, b = PurePosixPath(os.path.normpath(ruta)), PurePosixPath(os.path.normpath(base))
    return r == b or b in r.parents


def carpeta_existente(raiz: str, rutas: list[str]) -> str | None:
    """Primera carpeta bajo `raiz` de los ficheros que ya tiene la obra (la más repetida)."""
    cuenta: dict[str, int] = {}
    base = PurePosixPath(raiz)
    for r in rutas:
        try:
            rel = PurePosixPath(r).relative_to(base)
        except ValueError:
            continue
        if len(rel.parts) >= 2:
            cuenta[rel.parts[0]] = cuenta.get(rel.parts[0], 0) + 1
    return max(cuenta, key=lambda k: cuenta[k]) if cuenta else None


@dataclass
class Importado:
    origen: Path
    destino: Path
    tamano: int
    dispositivo: int
    inodo: int
    temporada: int | None = None
    episodio: int | None = None
    ya_existia: bool = False


def limpiar_nombre(t: str) -> str:
    t = re.sub(r'[<>:"/\\|?*]', "", t)
    return re.sub(r"\s+", " ", t).strip().rstrip(".")


def ficheros_video(carpeta: Path) -> list[Path]:
    if carpeta.is_file():
        candidatos = [carpeta]
    else:
        candidatos = [p for p in carpeta.rglob("*") if p.is_file()]
    return sorted(
        p for p in candidatos
        if p.suffix.lower() in EXT_VIDEO
        and not RE_MUESTRA.search(p.name)
        and p.stat().st_size >= MIN_BYTES_VIDEO
    )


RE_CARPETA_TEMPORADA = re.compile(r"(?i)^(season|temporada|series|serie|s)[ ._-]*(\d{1,4})$")
RE_CARPETA_ESPECIALES = re.compile(r"(?i)^(specials?|especiales|extras?|season[ ._-]*0+|temporada[ ._-]*0+)$")


def carpeta_temporada(carpeta_obra: Path, temporada: int, por_defecto: str) -> str | None:
    """Nombre de la carpeta de temporada a usar dentro de la carpeta de la serie, según lo
    que ya hay en disco (Sonarr dejó «Season 3», no «Season 03»):
    1. la carpeta existente de esa temporada, se llame como se llame («Season 3», «Temporada 03», «S3»…);
    2. si hay otras temporadas, la misma convención (palabra y ceros) con este número;
    3. si la serie no usa carpetas de temporada y tiene vídeos sueltos, None (al lado de ellos);
    4. si no, `por_defecto` (la de la plantilla)."""
    try:
        hijos = list(carpeta_obra.iterdir())
    except OSError:
        return por_defecto
    dirs = [h.name for h in hijos if h.is_dir()]
    for d in dirs:
        if temporada == 0 and RE_CARPETA_ESPECIALES.match(d):
            return d
        m = RE_CARPETA_TEMPORADA.match(d)
        if m and int(m.group(2)) == temporada:
            return d
    modelos = [m for d in dirs if (m := RE_CARPETA_TEMPORADA.match(d)) and int(m.group(2)) > 0]
    if modelos:
        m = modelos[0]
        nombre, num = m.group(0), m.group(2)
        ancho = len(num) if num.startswith("0") else 1
        return nombre[: m.start(2)] + f"{temporada:0{ancho}d}"
    if any(h.is_file() and h.suffix.lower() in EXT_VIDEO for h in hijos):
        return None
    return por_defecto


def ruta_destino(obra: DestinoObra, ext: str, calidad: str, temporada: int | None = None,
                 episodio: int | None = None, formatos: dict[str, str] | None = None) -> Path:
    plantilla = (formatos or FORMATOS_DEFECTO)[obra.tipo]
    rel = plantilla.format(
        titulo=limpiar_nombre(obra.titulo), anio=obra.anio or "", tmdb_id=obra.tmdb_id,
        temporada=temporada or 0, episodio=episodio or 0,
        calidad=f" [{calidad}]" if calidad else "", ext=ext.lower(),
    )
    rel = rel.replace(" ()", "")
    partes = [limpiar_nombre(p) if i < len(PurePosixPath(rel).parts) - 1 else p
              for i, p in enumerate(PurePosixPath(rel).parts)]
    if obra.carpeta and len(partes) > 1:
        partes[0] = obra.carpeta
    if obra.tipo == "serie" and len(partes) == 3 and temporada is not None:
        carpeta = carpeta_temporada(Path(obra.raiz, partes[0]), temporada, partes[1])
        partes = [partes[0], partes[2]] if carpeta is None else [partes[0], carpeta, partes[2]]
    return Path(obra.raiz, *partes)


def enlazar(origen: Path, destino: Path) -> tuple[bool, os.stat_result]:
    """Crea el hardlink. Devuelve (ya_existia, stat). Nunca copia."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    st = origen.stat()
    if destino.exists():
        dst = destino.stat()
        if (dst.st_dev, dst.st_ino) == (st.st_dev, st.st_ino):
            return True, st
        raise ErrorImportacion(f"Ya existe otro fichero en {destino}")
    try:
        os.link(origen, destino)
    except OSError as e:
        if e.errno == 18:  # EXDEV: distinto volumen
            raise ErrorImportacion("Origen y biblioteca están en volúmenes distintos: no se puede hardlink") from e
        raise
    return False, st


ParsearEpisodios = Callable[[str], tuple[list[int], list[int]]]  # nombre -> (temporadas, episodios)


def importar(
    carpeta_descarga: Path,
    obra: DestinoObra,
    calidad: str,
    parsear: ParsearEpisodios,
    formatos: dict[str, str] | None = None,
    oficial: Callable[[int, int], tuple[int, int]] | None = None,
) -> list[Importado]:
    """`parsear` devuelve temporada/episodios en numeración TMDB (la de la BD); `oficial`
    traduce a la numeración con la que se nombra el fichero en la biblioteca (la del tracker
    y Sonarr: boticaria «Season 03/S03E06» y no «Season 01/S01E54»)."""
    videos = ficheros_video(carpeta_descarga)
    if not videos:
        raise ErrorImportacion(f"Sin vídeos importables en {carpeta_descarga}")
    hechos: list[Importado] = []

    if obra.tipo == "pelicula":
        if len(videos) > 1:
            # Varias partes o recopilación (p. ej. Pixar Short Films): a mano desde la web.
            raise ErrorImportacion(f"{len(videos)} vídeos en una película: importación manual")
        v = videos[0]
        dest = ruta_destino(obra, v.suffix, calidad, formatos=formatos)
        existia, st = enlazar(v, dest)
        hechos.append(Importado(v, dest, st.st_size, st.st_dev, st.st_ino, ya_existia=existia))
        _enlazar_subs(v, dest)
        return hechos

    buscados = set(obra.episodios)
    for v in videos:
        temporadas, episodios = parsear(v.name)
        temporada = temporadas[0] if temporadas else obra.temporada
        if obra.temporada is not None and temporada != obra.temporada:
            continue
        if len(episodios) != 1:
            continue  # multi-episodio o sin número: se deja para revisión manual
        ep = episodios[0]
        if buscados and ep not in buscados:
            continue
        nt, ne = oficial(temporada, ep) if oficial else (temporada, ep)
        dest = ruta_destino(obra, v.suffix, calidad, nt, ne, formatos)
        existia, st = enlazar(v, dest)
        hechos.append(Importado(v, dest, st.st_size, st.st_dev, st.st_ino, temporada, ep, existia))
        _enlazar_subs(v, dest)
    if not hechos:
        raise ErrorImportacion("Ningún vídeo casa con la temporada/episodios buscados")
    return hechos


def _enlazar_subs(video: Path, destino: Path) -> None:
    """Subtítulos externos que vengan en el torrent con el mismo nombre base."""
    # Sin glob: los nombres de release suelen llevar [] que glob toma como patrón.
    for s in video.parent.iterdir():
        if s.name.startswith(video.stem) and s.is_file() and s.suffix.lower() in EXT_SUBS:
            sufijo = s.name[len(video.stem):]
            d = destino.with_name(destino.stem + sufijo)
            if not d.exists():
                os.link(s, d)
