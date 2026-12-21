from datetime import datetime, timezone

from sparrow.subtitulos.buscador import Candidato, buscar_y_guardar, proxima_espera
from sparrow.subtitulos.sondeo import necesita_subtitulos, parsear_ffprobe, subs_externos

FF = {"format": {"duration": "5400.5"}, "streams": [
    {"codec_type": "video"},
    {"codec_type": "audio", "tags": {"language": "jpn"}},
    {"codec_type": "audio", "tags": {"language": "spa", "title": "Latino"}},
    {"codec_type": "subtitle", "tags": {"language": "spa"}, "disposition": {"forced": 1}},
]}


def test_ffprobe_y_regla():
    s = parsear_ffprobe(FF)
    assert s.duracion_seg == 5400.5
    assert [p.idioma for p in s.audio] == ["ja", "es-419"]
    assert s.subs_internos[0].forzado
    assert necesita_subtitulos(s)  # latino y forzados no cuentan
    s.audio[1].idioma = "es"
    assert not necesita_subtitulos(s)


def test_externos(tmp_path):
    v = tmp_path / "Peli (2020).mkv"
    v.write_bytes(b"")
    (tmp_path / "Peli (2020).es.srt").write_text("x")
    (tmp_path / "Peli (2020).spa.forced.srt").write_text("x")
    (tmp_path / "Otra.es.srt").write_text("x")
    ext = sorted((p.idioma, p.forzado) for p in subs_externos(v))
    assert ext == [("es", False), ("es", True)]


class Prov:
    def __init__(self, nombre, cands, datos=b"1\n00:00:01,000 --> 00:00:02,000\nHola\n"):
        self.nombre, self.cands, self.datos, self.bajadas = nombre, cands, datos, 0

    async def buscar(self, *a):
        return self.cands

    async def descargar(self, c):
        self.bajadas += 1
        return self.datos


async def test_busqueda_respeta_limite_y_prefiere_hash(tmp_path):
    v = tmp_path / "X.mkv"
    v.write_bytes(b"")
    os_ = Prov("opensubtitlescom", [Candidato("opensubtitlescom", "es", 90, "a", True)])
    gd = Prov("gestdown", [Candidato("gestdown", "es", 95, "b")])
    ahora = datetime.now(timezone.utc)

    async def contar_lleno(p, desde):
        return 20

    destino, c = await buscar_y_guardar(v, "X", 2020, None, None, [os_, gd], contar_lleno, ahora)
    assert c.proveedor == "gestdown" and os_.bajadas == 0  # OpenSubtitles agotado hoy

    async def contar_vacio(p, desde):
        return 0

    destino, c = await buscar_y_guardar(v, "X", 2020, None, None, [os_, gd], contar_vacio, ahora)
    assert c.proveedor == "opensubtitlescom"  # coincide el hash
    assert destino.name == "X.es.srt" and destino.read_text().startswith("1")


def test_esperas_crecientes():
    assert proxima_espera(0).total_seconds() == 6 * 3600
    assert proxima_espera(99).days == 7


class ProvRoto:
    nombre = "roto"

    async def buscar(self, *a):
        raise RuntimeError("sin red")

    async def descargar(self, c):  # pragma: no cover
        raise AssertionError


class ProvVacio(Prov):
    def __init__(self):
        # Puntuación alta: se intenta primero y su descarga vacía debe quedar registrada.
        super().__init__("vacio", [Candidato("vacio", "es", 90, "v")], datos=b"")


async def test_fallos_quedan_registrados(tmp_path):
    v = tmp_path / "Y.mkv"
    v.write_bytes(b"")
    bueno = Prov("gestdown", [Candidato("gestdown", "es", 50, "g")])
    fallos: list[str] = []
    destino, c = await buscar_y_guardar(v, "Y", 2021, None, None,
                                        [ProvRoto(), ProvVacio(), bueno],
                                        _contar_cero, datetime.now(timezone.utc), fallos=fallos)
    assert c.proveedor == "gestdown"  # los fallos de otros no paran la búsqueda
    assert any(f.startswith("roto (búsqueda): RuntimeError") for f in fallos)
    assert any(f == "vacio (descarga vacía)" for f in fallos)


async def _contar_cero(p, desde):
    return 0
