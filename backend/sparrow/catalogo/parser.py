"""Parser de nombres de release pensado para trackers españoles.

Reconoce los dos estilos que conviven en HD-Olimpo y PuntoTorrent:

- scene con puntos: ``The.Last.of.Us.S01E03.1080p.WEB-DL.DUAL.Castellano.DD5.1.x264-PuntoTorrent``
- estilo español con corchetes: ``La Casa De Papel - Temporada 1 [HDTV 720p][Cap.101][AC3 5.1 Castellano]``
  y ``Oppenheimer (2023) [BluRay 1080p][Castellano AC3 5.1 - Ingles DTS][Subs]``

Valores fijos de ``fuente`` (minúscula): cam, ts, tc, workprint, screener,
brdisk, bdremux, microhd, bluray, webdl, webrip, hdrip, hdtv, tvrip,
dvd, dvdrip, vhsrip. ``resolucion``: int (480, 576, 720, 1080, 2160) o None.
Idiomas en ISO 639-1, latino como ``es-419``.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from .normalizar import limpiar_espacios, normalizar

FUENTES = (
    "cam", "ts", "tc", "workprint", "screener", "brdisk", "bdremux", "microhd", "bluray",
    "webdl", "webrip", "hdrip", "hdtv", "tvrip", "dvd", "dvdrip", "vhsrip",
)


class ReleaseInfo(BaseModel):
    nombre: str
    titulo: str = ""
    titulo_alternativo: str | None = None   # «Origen (Inception)» → Inception
    titulo_normalizado: str = ""
    anio: int | None = None
    temporadas: list[int] = Field(default_factory=list)
    episodios: list[int] = Field(default_factory=list)
    episodio_absoluto: int | None = None
    es_pack: bool = False          # temporada(s) sin episodios concretos
    completa: bool = False         # «Completa», «Complete»
    fuente: str | None = None
    resolucion: int | None = None
    codec: str | None = None
    hdr: list[str] = Field(default_factory=list)   # hdr, hdr10+, dv
    bits10: bool = False
    audio: list[str] = Field(default_factory=list)  # ac3, eac3, dts, dts-hd, truehd, atmos, aac...
    canales: str | None = None
    idiomas: list[str] = Field(default_factory=list)  # idiomas de audio
    dual: bool = False
    multi: bool = False
    vo: bool = False
    vose: bool = False
    subtitulos: list[str] = Field(default_factory=list)
    subs_forzados: bool = False
    edicion: str | None = None
    tres_d: bool = False
    proper: bool = False
    repack: bool = False
    grupo: str | None = None

    @property
    def es_serie(self) -> bool:
        return bool(self.temporadas or self.episodios or self.episodio_absoluto)

    @property
    def tiene_castellano(self) -> bool:
        return "es" in self.idiomas


def _rx(patron: str) -> re.Pattern[str]:
    # Límites: inicio/fin o separador habitual de release.
    return re.compile(rf"(?<![a-z0-9])(?:{patron})(?![a-z0-9])", re.IGNORECASE)


# --- Fuentes (orden = prioridad) ---------------------------------------------
_FUENTES: list[tuple[str, re.Pattern[str]]] = [
    ("brdisk", _rx(r"br[ .-]?disk|bd25|bd50|bd66|bd100|bdmv|complete[ .]blu[ .-]?ray|full[ .]blu[ .-]?ray|blu[ .-]?ray[ .]full|iso")),
    ("bdremux", _rx(r"bd[ .-]?remux|blu[ .-]?ray[ .-]?remux|remux|m2ts")),
    ("microhd", _rx(r"micro[ .-]?hd")),
    ("workprint", _rx(r"workprint|wp")),
    ("cam", _rx(r"cam|cam[ .-]?rip|hd[ .-]?cam|hq[ .-]?cam|ts[ .-]?cam")),
    ("ts", _rx(r"ts|hd[ .-]?ts|telesync|ts[ .-]?screener|pdvd")),
    ("tc", _rx(r"tc|hd[ .-]?tc|telecine")),
    ("screener", _rx(r"screener|scr|dvd[ .-]?scr|bd[ .-]?scr|web[ .-]?scr")),
    ("bluray", _rx(r"blu[ .-]?ray|bd[ .-]?rip|br[ .-]?rip|bdr|uhd[ .-]?bd|bd")),
    ("webdl", _rx(r"web[ .-]?dl|webdl|web|amzn|nf|dsnp|hmax|atvp|movistar\+?|mvst")),
    ("webrip", _rx(r"web[ .-]?rip|webrip")),
    ("hdrip", _rx(r"hd[ .-]?rip")),
    ("hdtv", _rx(r"hdtv(?:rip)?|pdtv|dsr|dsrip|hdtv720|hdtv1080")),
    ("tvrip", _rx(r"tv[ .-]?rip|sat[ .-]?rip|dvb[ .-]?rip|dtt[ .-]?rip")),
    ("dvdrip", _rx(r"dvd[ .-]?rip")),
    ("dvd", _rx(r"dvd[ .-]?full|dvd[ .-]?r|dvd5|dvd9|dvd")),
    ("vhsrip", _rx(r"vhs[ .-]?rip|vhs")),
]
# Etiquetas ambiguas como palabra suelta en un título: solo cuentan tras el título.
_AMBIGUAS = {"cam", "ts", "tc", "workprint", "screener"}

_RESOLUCIONES: list[tuple[int, re.Pattern[str]]] = [
    (2160, _rx(r"2160[pi]|4k|uhd|ultra[ .-]?hd")),
    (1080, _rx(r"1080[pi]|full[ .-]?hd|fhd|hdtv1080")),
    (720, _rx(r"720[pi]|hdtv720")),
    (576, _rx(r"576[pi]")),
    (480, _rx(r"480[pi]|sd")),
]

_CODECS: list[tuple[str, re.Pattern[str]]] = [
    ("h265", _rx(r"[xh][ .]?265|hevc")),
    ("h264", _rx(r"[xh][ .]?264|avc")),
    ("av1", _rx(r"av1")),
    ("xvid", _rx(r"xvid")),
    ("divx", _rx(r"divx")),
    ("vc1", _rx(r"vc[ .-]?1")),
    ("mpeg2", _rx(r"mpeg[ .-]?2")),
]

_AUDIO: list[tuple[str, re.Pattern[str]]] = [
    ("truehd", _rx(r"true[ .-]?hd")),
    ("atmos", _rx(r"atmos")),
    ("dts-hd", _rx(r"dts[ .-]?hd(?:[ .-]?ma)?|dts[ .-]?ma|dts[ .-]?x")),
    ("dts", _rx(r"dts")),
    ("eac3", _rx(r"e[ .-]?ac[ .-]?3|ddp(?:[ .]?[257][ .]?[01])?|dd\+(?:[ .]?[257][ .]?[01])?")),
    ("ac3", _rx(r"ac[ .-]?3|dd(?:[ .]?[257][ .]?[01])?|dolby[ .]digital")),
    ("aac", _rx(r"aac(?:[ .]?[257][ .]?[01])?")),
    ("flac", _rx(r"flac")),
    ("pcm", _rx(r"l?pcm")),
    ("mp3", _rx(r"mp3")),
    ("opus", _rx(r"opus")),
]
_CANALES = re.compile(r"(?<![0-9])([257])[ .]([01])(?![0-9])")

_HDR: list[tuple[str, re.Pattern[str]]] = [
    ("hdr10+", _rx(r"hdr10\+|hdr10plus")),
    ("hdr", _rx(r"hdr10|hdr")),
    ("dv", _rx(r"dv|dovi|dolby[ .]vision")),
]

# --- Idiomas -------------------------------------------------------------------
_LATINO = _rx(r"(?:espa[nñ]ol[ .-]?)?latino|lat|latam|spanish[ .-]?latin(?:o)?|castellano[ .-]?latino|mexicano")
_IDIOMAS: list[tuple[str, re.Pattern[str]]] = [
    ("es", _rx(r"castellano|espa[nñ]ol|spanish|esp|spa|cast|cas")),
    ("en", _rx(r"ingl[eé]s|english|eng|ing")),
    ("ca", _rx(r"catal[aà]n?|catala|cat")),
    ("eu", _rx(r"euskera|vasco")),
    ("gl", _rx(r"gallego|galego")),
    ("ja", _rx(r"japon[eé]s|japanese|jap|jpn")),
    ("fr", _rx(r"franc[eé]s|french|fre|fra")),
    ("de", _rx(r"alem[aá]n|german|ger|deu")),
    ("it", _rx(r"italiano|italian|ita")),
    ("ko", _rx(r"coreano|korean|kor")),
]
_IDIOMAS_SUBS = [
    ("es", _rx(r"castellano|espa[nñ]ol|spanish|esp|spa|cast|es")),
    ("en", _rx(r"ingl[eé]s|english|eng|ing|en")),
    ("ca", _rx(r"catal[aà]n?|cat")),
]
_DUAL = _rx(r"dual(?:[ .-]?audio)?")
_MULTI = _rx(r"multi(?:[ .-]?audio)?")
_VOSE = _rx(r"v[ .]?o[ .]?s[ .]?e|vos|vo[ .-]?sub(?:s|titulada)?")
_VO = _rx(r"v[ .]?o|version[ .]original|versi[oó]n[ .]original")
_FORZADOS = _rx(r"forzados?|forced")
_LANG_SUB = r"castellano|espa[nñ]ol|spanish|esp|spa|cast|es|ingl[eé]s|english|eng|ing|en|latino|lat|catal[aà]n?|cat"
_SUBS = re.compile(
    rf"(?<![a-z0-9])(?:sub(?:s|t|titulos?|titulad[ao]s?|titles)?|vose)\.?(?:[ .:_-]*(?:{_LANG_SUB}))?"
    rf"(?:[ .]*(?:[-/,+&]|y|and)[ .]*(?:{_LANG_SUB}))*(?![a-z0-9])",
    re.IGNORECASE,
)

# --- Temporadas y episodios -------------------------------------------------------
_SXE = re.compile(
    r"(?<![a-z0-9])s(\d{1,2})[ .]?e(\d{1,3})((?:[ .]?-?[ .]?e\d{1,3}|-\d{1,3}(?![0-9p]))*)(?![0-9])", re.IGNORECASE)
_NXN = re.compile(r"(?<![a-z0-9])(\d{1,2})x(\d{2,3})((?:[ .-]+(?:\d{1,2}x)?\d{2,3})*)(?![0-9p])", re.IGNORECASE)
_CAP = re.compile(
    r"(?<![a-z0-9])cap(?:itulo|ítulo|\.|s)?[ .]*(\d{1,4})(?:[ ._-]+(?:cap(?:itulo|ítulo|\.)?[ .]*)?(\d{1,4}))?(?![0-9])",
    re.IGNORECASE)
_EPISODIO = re.compile(r"(?<![a-z0-9])(?:episodio|episode|ep|e)[ .]?(\d{1,3})(?![0-9])", re.IGNORECASE)
_TEMPORADA = re.compile(
    r"(?<![a-z0-9])(?:temporadas?|temp\.?|season|seasons|t|s)[ .]*(\d{1,2})"
    r"(?:[ .]*(?:-|a|al|to|y|&)[ .]*(?:temporada|temp\.?|season|t|s)?[ .]*(\d{1,2}))?(?![0-9a-z])",
    re.IGNORECASE)
_COMPLETA = _rx(r"completa|complete|completas|serie[ .]completa|integral")
_ABSOLUTO = re.compile(r"(?:^|\s)-\s(\d{2,4})(?:v\d)?(?=\s*(?:\[|\(|$))")

_ANIO = re.compile(r"(?<![0-9a-z])(19[2-9][0-9]|20[0-4][0-9])(?![0-9a-z])", re.IGNORECASE)
_EXT = re.compile(r"\.(?:mkv|mp4|avi|m2ts|ts|iso|torrent|wmv|mov)$", re.IGNORECASE)
_WEB = re.compile(
    r"\[\s*(?:www\.)?[a-z0-9-]+\.(?:com|net|org|es|tv|cc|io|me|to|li)\s*\]"
    r"|(?<![a-z0-9])www\.[a-z0-9-]+\.(?:com|net|org|es|tv|cc|io|me|to|li)(?![a-z0-9])",
    re.IGNORECASE)
_GRUPO_FINAL = re.compile(r"-([A-Za-z0-9][A-Za-z0-9_.]{1,30})$")
_GRUPO_INICIO = re.compile(r"^\[([^\]]{2,40})\]\s*")

_EDICIONES: list[tuple[str, re.Pattern[str]]] = [
    ("extendida", _rx(r"extended(?:[ .]cut|[ .]edition)?|versi[oó]n[ .]extendida|extendida")),
    ("montaje del director", _rx(r"director'?s[ .]cut|montaje[ .]del[ .]director")),
    ("sin censura", _rx(r"unrated|uncut|sin[ .]censura")),
    ("remasterizada", _rx(r"remaster(?:ed|izada)?")),
    ("imax", _rx(r"imax")),
]
_PROPER = _rx(r"proper|real")
_REPACK = _rx(r"repack|rerip")
_3D = _rx(r"3d|sbs|half[ .-]?sbs|h[ .-]?sbs")

# Marcas que cierran el título con seguridad (no ambiguas).
_MARCAS_TITULO = [
    _SXE, _NXN, _CAP, _COMPLETA, _ABSOLUTO,
    re.compile(r"(?<![a-z0-9])(?:temporadas?|temp\.|season)[ .]*\d", re.IGNORECASE),
    re.compile(r"(?<![a-z0-9])(?:t|s)\d{1,2}(?![0-9a-z])", re.IGNORECASE),
    re.compile(r"\[|\{"),
    _rx(r"2160[pi]|1080[pi]|720[pi]|576[pi]|480[pi]|4k|uhd"),
    _rx(r"blu[ .-]?ray|bd[ .-]?rip|br[ .-]?rip|bd[ .-]?remux|remux|micro[ .-]?hd|web[ .-]?dl|webdl|web[ .-]?rip|"
        r"hd[ .-]?rip|hdtv|dvd[ .-]?rip|dvd[ .-]?scr|dvd5|dvd9|vhs[ .-]?rip|br[ .-]?disk|hd[ .-]?cam|hd[ .-]?ts|"
        r"telesync|telecine|screener|cam[ .-]?rip"),
    _rx(r"castellano|spanish|dual|multi|vose|latino|subs?|subtitulado|x264|x265|h264|h265|hevc|xvid|ac3|dts|"
        r"proper|repack|extended|version[ .]extendida|unrated|imax"),
]


def _quitar(texto: str, m: re.Match[str]) -> str:
    return texto[: m.start()] + " " * (m.end() - m.start()) + texto[m.end():]


def _rango(a: int, b: int | None) -> list[int]:
    if b is None or b < a or b - a > 200:
        return [a]
    return list(range(a, b + 1))


def _cap(numero: str) -> tuple[int | None, int]:
    """Cap.102 → (1, 2); Cap.1010 → (10, 10); Cap.5 → (None, 5)."""
    n = int(numero)
    if len(numero) == 3:
        return n // 100, n % 100
    if len(numero) == 4:
        return n // 100, n % 100
    return None, n


def parsear_release(nombre: str) -> ReleaseInfo:
    info = ReleaseInfo(nombre=nombre)
    t = _EXT.sub("", nombre.strip())

    if m := _GRUPO_INICIO.match(t):
        if not _WEB.fullmatch(m.group(0).strip()):
            info.grupo = m.group(1).strip()
        t = t[m.end():]
    t = _WEB.sub(" ", t)

    # Grupo final: «...x264-GRUPO» o «...Spanish-PuntoTorrent».
    if (m := _GRUPO_FINAL.search(t)) and not re.fullmatch(r"\d+|[a-z]{1,2}\d?", m.group(1), re.IGNORECASE):
        if " " not in t[m.start():] and not re.fullmatch(r"(?i)dl|rip|hd|ray|disk|e?\d+", m.group(1)):
            info.grupo = info.grupo or m.group(1)
            t = t[: m.start()]

    # Separadores scene → espacios, protegiendo «5.1», «H.264», «DD+5.1».
    t = re.sub(r"(?<![0-9])(\d)\.(\d)(?![0-9])", r"\1·\2", t)
    t = re.sub(r"(?i)(?<=[hx])\.(?=26[45])", "", t)
    t = t.replace("_", " ")
    if t.count(".") >= 2 and t.count(" ") < t.count("."):
        t = t.replace(".", " ")
    t = t.replace("·", ".")

    # --- Fin del título -----------------------------------------------------
    corte = len(t)
    for rx in _MARCAS_TITULO:
        m = rx.search(t, 1)
        if m and m.start() < corte:
            corte = m.start()
    anios = [m for m in _ANIO.finditer(t) if m.start() > 0]
    anio_m = None
    antes = [m for m in anios if m.start() <= corte]
    if antes:
        anio_m = antes[-1]
        corte = min(corte, anio_m.start())
    else:
        # Año entre corchetes tras el título: «Titulo [HDTV][2005]».
        anio_m = next((m for m in anios if m.start() > corte), None)
    if anio_m:
        info.anio = int(anio_m.group(1))

    cabeza, cola = t[:corte], t[corte:]
    if anio_m and anio_m.start() >= corte:
        cola = _quitar(cola, re.compile(re.escape(anio_m.group(0))).search(cola))  # type: ignore[arg-type]
    elif anio_m:
        cola = t[anio_m.end():]

    # Título alternativo entre paréntesis: «Origen (Inception)».
    cabeza = re.sub(r"[\(\[]\s*$", "", cabeza)
    if m := re.search(r"\(([^()]{2,})\)\s*$", cabeza):
        info.titulo_alternativo = limpiar_espacios(m.group(1))
        cabeza = cabeza[: m.start()]
    info.titulo = limpiar_espacios(re.sub(r"[\s\-–:,(\[]+$", "", cabeza)).strip(" -")
    if not info.titulo:
        info.titulo = limpiar_espacios(re.sub(r"[\[\]()]", " ", t))
    info.titulo_normalizado = normalizar(info.titulo)

    # --- Etiquetas (sobre la cola: lo que va tras el título) ----------------
    resto = cola
    _temporadas_y_episodios(info, resto, t)

    # Subtítulos antes que idiomas de audio, para no confundir «Subs Esp».
    subs: list[str] = []
    for m in _SUBS.finditer(resto):
        trozo = m.group(0).lower()
        if re.match(r"v\.?o\.?s\.?e|vose", trozo):
            info.vose = True
        cuerpo = re.sub(r"^(?:sub(?:s|t|titulos?|titulad[ao]s?|titles)?|vose)\.?", "", trozo)
        langs = []
        if _LATINO.search(cuerpo):
            langs.append("es-419")
            cuerpo = _LATINO.sub(" ", cuerpo)
        langs += [code for code, rx in _IDIOMAS_SUBS if rx.search(cuerpo)]
        if not langs:
            langs = ["es"]  # «[Subs]» en un tracker español = subtítulos en castellano
        subs += [x for x in langs if x not in subs]
        resto = _quitar(resto, m)
    if m := _FORZADOS.search(resto):
        info.subs_forzados = True
        resto = _quitar(resto, m)
    if m := _VOSE.search(resto):
        info.vose = True
        subs = subs or ["es"]
        resto = _quitar(resto, m)
    info.subtitulos = subs

    if m := _DUAL.search(resto):
        info.dual = True
        resto = _quitar(resto, m)
    if m := _MULTI.search(resto):
        info.multi = True
        resto = _quitar(resto, m)
    idiomas: list[str] = []
    for m in list(_LATINO.finditer(resto)):
        idiomas.append("es-419")
        resto = _quitar(resto, m)
    for code, rx in _IDIOMAS:
        if rx.search(resto):
            idiomas.append(code)
    if info.dual and "es" not in idiomas and "es-419" not in idiomas:
        idiomas.insert(0, "es")  # «Dual» en España = castellano + original
    if _VO.search(resto):
        info.vo = True
    info.idiomas = list(dict.fromkeys(idiomas))

    for fuente, rx in _FUENTES:
        if rx.search(resto):
            info.fuente = fuente
            break
    for res, rx in _RESOLUCIONES:
        if rx.search(resto):
            info.resolucion = res
            break
    for codec, rx in _CODECS:
        if rx.search(resto):
            info.codec = codec
            break
    info.audio = [a for a, rx in _AUDIO if rx.search(resto)]
    if "dts-hd" in info.audio and "dts" in info.audio:
        info.audio.remove("dts")
    if "eac3" in info.audio and "ac3" in info.audio and not re.search(r"(?i)(?<![e.+-])ac[ .-]?3", resto):
        info.audio.remove("ac3")
    if m := _CANALES.search(resto):
        info.canales = f"{m.group(1)}.{m.group(2)}"
    info.hdr = [h for h, rx in _HDR if rx.search(resto)]
    if "hdr10+" in info.hdr and "hdr" in info.hdr:
        info.hdr.remove("hdr")
    info.bits10 = bool(re.search(r"(?i)10[ .-]?bits?", resto))
    for ed, rx in _EDICIONES:
        if rx.search(resto):
            info.edicion = ed
            break
    info.proper = bool(_PROPER.search(resto))
    info.repack = bool(_REPACK.search(resto))
    info.tres_d = bool(_3D.search(resto))
    return info


def _temporadas_y_episodios(info: ReleaseInfo, cola: str, completo: str) -> None:
    temporadas: list[int] = []
    episodios: list[int] = []

    for m in _SXE.finditer(cola):
        temporadas.append(int(m.group(1)))
        eps = [int(m.group(2))] + [int(x) for x in re.findall(r"\d{1,3}", m.group(3) or "")]
        if len(eps) == 2 and re.search(r"-", m.group(3) or ""):
            eps = _rango(eps[0], eps[1])
        episodios += eps
    if not episodios:
        for m in _NXN.finditer(cola):
            temporadas.append(int(m.group(1)))
            nums = [int(x) for x in re.findall(r"(?:\d{1,2}x)?(\d{2,3})", m.group(3) or "")]
            eps = [int(m.group(2))] + nums
            episodios += _rango(eps[0], eps[-1]) if len(eps) == 2 else eps
    if not episodios:
        for m in _CAP.finditer(cola):
            s1, e1 = _cap(m.group(1))
            if m.group(2):
                s2, e2 = _cap(m.group(2)) if len(m.group(2)) >= 3 else (s1, int(m.group(2)))
                if s1 is not None and s2 not in (None, s1):
                    # Cap.110_201: cruza temporada, se queda en lista abierta
                    episodios += [e1, e2]
                else:
                    episodios += _rango(e1, e2)
            else:
                episodios.append(e1)
            if s1 is not None:
                temporadas.append(s1)
    if not temporadas:
        for m in _TEMPORADA.finditer(cola):
            temporadas += _rango(int(m.group(1)), int(m.group(2)) if m.group(2) else None)
    if not episodios and temporadas:
        for m in _EPISODIO.finditer(cola):
            episodios.append(int(m.group(1)))
    if not temporadas and not episodios:
        if m := _ABSOLUTO.search(completo):
            info.episodio_absoluto = int(m.group(1))

    info.temporadas = sorted(set(temporadas))
    info.episodios = sorted(set(episodios))
    info.completa = bool(_COMPLETA.search(cola))
    info.es_pack = (bool(info.temporadas) and not info.episodios) or (info.completa and not info.episodios)
