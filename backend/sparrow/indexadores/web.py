"""Motor de indexadores web (HTML) guiado por una Plantilla.

Lo usan PuntoTorrent (plantilla predefinida, perfil automatismo) y los
indexadores definidos a mano (tipo 'manual', perfil usuario).
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urljoin

from selectolax.lexbor import LexborHTMLParser, LexborNode

from .base import Adaptador, Descarga, ErrorIndexador, ErrorLogin
from .hdolimpo import cadena_episodio
from .modelos import Consulta, Origen, PerfilHuella, ReleaseIndexador, TipoLlamada
from .plantilla import Campo, Casos, Plantilla
from .util import parametro, parse_entero, parse_hace, parse_tamano, texto_limpio

# Caché de resultados por proceso: (indexador_id, url) -> (caduca, resultados)
_CACHE: dict[tuple[int, str], tuple[float, list[ReleaseIndexador]]] = {}


def css(selector: str) -> str:
    """Traduce :contains() (jQuery/Cardigann) al equivalente de lexbor."""
    return selector.replace(":contains(", ":lexbor-contains(")


def _rellenar(valor: str, marcas: dict[str, str]) -> str:
    for k, v in marcas.items():
        valor = valor.replace("{" + k + "}", v)
    return valor


class MotorWeb(Adaptador):
    tipo = "manual"

    def __init__(self, cfg, cliente, plantilla: Plantilla | None = None) -> None:
        super().__init__(cfg, cliente)
        self.p = plantilla or Plantilla.model_validate(cfg.ajustes["plantilla"])
        self.admite_rss = self.p.ritmo.rss
        self._relogin_hecho = False

    # ---------- URLs ----------
    @property
    def base(self) -> str:
        b = self.cfg.url_base
        return b if b.endswith("/") else b + "/"

    def _abs(self, ruta: str) -> str:
        return urljoin(self.base, ruta)

    def texto_busqueda(self, consulta: Consulta) -> str:
        partes = [consulta.texto] if consulta.texto else []
        if self.p.busqueda.texto_episodio:
            ep = cadena_episodio(consulta.temporada, consulta.episodio)
            if ep:
                partes.append(ep)
        texto = " ".join(partes)
        for patron, repl in self.p.busqueda.filtros_texto:
            texto = re.sub(patron, repl, texto)
        return texto

    def _pares_categorias(self, ids: list[str]) -> list[tuple[str, str]]:
        c = self.p.categorias
        if c.modo == "repetir":
            return [(c.clave.replace("{id}", i), c.valor) for i in ids]
        valor = c.separador.join(ids) + (c.separador if ids and c.terminar_con_separador else "")
        return [(c.clave, valor)]  # Cardigann manda 'category=' aunque esté vacío

    def url_busqueda(self, consulta: Consulta) -> tuple[str, list[tuple[str, str]]]:
        marcas = {"texto": self.texto_busqueda(consulta), "url_base": self.base}
        pares = [(k, _rellenar(v, marcas)) for k, v in self.p.busqueda.parametros]
        pares = [(k, v) for k, v in pares if v != ""]
        if self.cfg.ajustes.get("freeleech") and self.p.nombre == "PuntoTorrent":
            pares = [(k, "3" if k == "active" else v) for k, v in pares]
        pos = min(self.p.busqueda.posicion_categorias, len(pares))
        pares[pos:pos] = self._pares_categorias(consulta.categorias)
        url = self._abs(self.p.busqueda.ruta)
        if self.p.busqueda.metodo == "get":
            return url + "?" + urlencode(pares), []
        return url, pares

    # ---------- sesión ----------
    def _marcas_login(self) -> dict[str, str]:
        s = self.cfg.secretos
        return {"usuario": s.get("usuario", ""), "password": s.get("password", ""), "url_base": self.base}

    def _cookie_secreta(self) -> dict[str, str]:
        crudo = self.cfg.secretos.get("cookie", "")
        pares = {}
        for trozo in crudo.split(";"):
            if "=" in trozo:
                k, v = trozo.strip().split("=", 1)
                pares[k] = v
        return pares

    async def login(self, origen: Origen) -> None:
        lg = self.p.login
        if lg.modo == "ninguno":
            return
        if lg.modo == "cookie":
            cookies = self._cookie_secreta()
            if not cookies:
                raise ErrorLogin("Falta la cookie de sesión en el fichero de secretos")
            self.cliente.guardar_cookies(cookies, reemplazar=True)
            return
        if not lg.ruta:
            raise ErrorLogin("La plantilla no tiene ruta de login")
        url = self._abs(lg.ruta)
        marcas = self._marcas_login()
        campos = {k: _rellenar(v, marcas) for k, v in lg.campos.items()}
        self.cliente.guardar_cookies({}, reemplazar=True)
        referer = self.base
        if lg.modo == "formulario":
            r = await self.cliente.peticion(
                "GET", url, tipo=TipoLlamada.LOGIN, origen=origen, referer=self.base,
                seguir_redirecciones=True,
            )
            doc = LexborHTMLParser(r.text)
            form = doc.css_first(css(lg.selector_formulario))
            if form is None:
                raise ErrorLogin("No se encontró el formulario de login")
            base_form = dict(
                (i.attributes.get("name"), i.attributes.get("value") or "")
                for i in form.css("input")
                if i.attributes.get("name")
            )
            base_form.update(campos)
            campos = base_form
            accion = form.attributes.get("action") or url
            referer, url = url, urljoin(str(r.url), accion)
        r = await self.cliente.peticion(
            "POST", url, tipo=TipoLlamada.LOGIN, origen=origen, datos=campos,
            referer=referer, seguir_redirecciones=True,
        )
        if lg.selector_error:
            nodo = LexborHTMLParser(r.text).css_first(css(lg.selector_error))
            if nodo is not None and texto_limpio(nodo.text()):
                raise ErrorLogin(f"Login rechazado: {texto_limpio(nodo.text())[:200]}")
        if r.status_code >= 400:
            raise ErrorLogin(f"Login HTTP {r.status_code}")

    def _necesita_login(self, r) -> bool:
        if self.p.login.modo == "ninguno":
            return False
        if r.is_redirect or r.status_code >= 400:
            return True
        prueba = self.p.login.prueba
        if prueba and "html" in r.headers.get("content-type", "text/html"):
            return LexborHTMLParser(r.text).css_first(css(prueba.selector)) is None
        return False

    # ---------- búsqueda ----------
    async def buscar(self, consulta: Consulta) -> list[ReleaseIndexador]:
        url, datos = self.url_busqueda(consulta)
        clave = (self.cfg.id, url + repr(datos))
        ttl = self.p.ritmo.cache_minutos * 60
        if ttl and not consulta.prueba:
            hit = _CACHE.get(clave)
            if hit and hit[0] > time.monotonic():
                return list(hit[1])
        if not self.cliente.cookies and self.p.login.modo != "ninguno":
            await self.login(consulta.origen)
        metodo = self.p.busqueda.metodo.upper()
        r = await self.cliente.peticion(metodo, url, tipo=consulta.tipo_llamada,
                                        origen=consulta.origen, datos=datos or None)
        if self._necesita_login(r):
            if self.p.login.modo == "cookie":
                raise ErrorLogin("La cookie de sesión ha caducado: renuévala en secretos")
            await self.login(consulta.origen)
            r = await self.cliente.peticion(metodo, url, tipo=consulta.tipo_llamada,
                                            origen=consulta.origen, datos=datos or None)
            if self._necesita_login(r):
                raise ErrorLogin("Sigue pidiendo login tras iniciar sesión")
        if r.status_code >= 400:
            raise ErrorIndexador(f"{self.cfg.nombre} HTTP {r.status_code}")
        resultados = self.parsear(r.text)
        if ttl:
            _CACHE[clave] = (time.monotonic() + ttl, resultados)
        return resultados

    # ---------- parseo ----------
    def _valor(self, fila: LexborNode, campo: Campo | None) -> str | None:
        if campo is None:
            return None
        nodo = fila if campo.selector is None else fila.css_first(css(campo.selector))
        if nodo is None:
            if campo.opcional:
                return None
            raise ErrorIndexador(f"Selector sin resultado: {campo.selector}")
        v = nodo.attributes.get(campo.atributo) if campo.atributo else texto_limpio(nodo.text())
        if v is None:
            return None
        for a, b in campo.reemplazos:
            v = v.replace(a, b)
        for patron, repl in campo.regex:
            v = re.sub(patron, repl, v)
        if campo.parametro_url:
            v = parametro(v, campo.parametro_url)
        return v

    @staticmethod
    def _caso(fila: LexborNode, casos: Casos | None) -> float:
        if casos is None:
            return 1.0
        for selector, valor in casos.casos:
            if fila.css_first(css(selector)) is not None:
                return float(valor)
        return casos.defecto

    def _fecha(self, texto: str | None) -> datetime | None:
        if not texto or not self.p.formato_fecha:
            return None
        if self.p.formato_fecha == "hace":
            return parse_hace(texto)
        try:
            f = datetime.strptime(texto.strip(), self.p.formato_fecha)
        except ValueError:
            return None
        signo = -1 if self.p.zona_fecha.startswith("-") else 1
        hh, mm = self.p.zona_fecha.lstrip("+-").split(":")
        zona = timezone(signo * timedelta(hours=int(hh), minutes=int(mm)))
        return f.replace(tzinfo=zona)

    def parsear(self, html: str) -> list[ReleaseIndexador]:
        doc = LexborHTMLParser(html)
        res: list[ReleaseIndexador] = []
        for fila in doc.css(css(self.p.filas)):
            try:
                titulo = self._valor(fila, self.p.titulo) or ""
                extra = self._valor(fila, self.p.titulo_extra)
                if extra:
                    titulo = f"{titulo} [{extra}]"
                descarga = self._valor(fila, self.p.descarga)
            except ErrorIndexador:
                continue  # fila sin torrent (cabeceras, separadores)
            if not titulo or not descarga:
                continue
            detalles = self._valor(fila, self.p.detalles)
            res.append(ReleaseIndexador(
                indexador_id=self.cfg.id,
                titulo=titulo,
                enlace_descarga=self._abs(descarga),
                enlace_detalles=self._abs(detalles) if detalles else None,
                tamano=parse_tamano(self._valor(fila, self.p.tamano)),
                seeders=parse_entero(self._valor(fila, self.p.seeders)),
                leechers=parse_entero(self._valor(fila, self.p.leechers)),
                grabs=parse_entero(self._valor(fila, self.p.grabs)),
                fecha=self._fecha(self._valor(fila, self.p.fecha)),
                categoria=self._valor(fila, self.p.categoria),
                factor_descarga=self._caso(fila, self.p.factor_descarga),
                factor_subida=self._caso(fila, self.p.factor_subida),
                seed_minimo_segundos=self.p.seed_minimo_segundos,
            ))
        return res

    # ---------- descarga y prueba ----------
    async def descargar(self, release: ReleaseIndexador, origen: Origen) -> Descarga:
        if release.magnet:
            return Descarga(magnet=release.magnet)
        if not self.cliente.cookies and self.p.login.modo != "ninguno":
            await self.login(origen)
        # Automatismo: como Cardigann, sin Referer. Usuario: la ficha del torrent.
        referer = ""
        if self.cfg.perfil in (PerfilHuella.USUARIO, PerfilHuella.IDENTIFICADO):
            referer = release.enlace_detalles or self.base
        r = await self.cliente.peticion(
            "GET", release.enlace_descarga, tipo=TipoLlamada.GRAB, origen=origen,
            referer=referer, seguir_redirecciones=True,
        )
        if r.status_code >= 400:
            raise ErrorIndexador(f"Descarga {self.cfg.nombre} HTTP {r.status_code}")
        if r.headers.get("location", "").startswith("magnet:"):
            return Descarga(magnet=r.headers["location"])
        if not r.content.startswith(b"d"):
            raise ErrorIndexador("La descarga no es un .torrent (¿sesión caducada?)")
        return Descarga(torrent=r.content)

    async def probar(self) -> str:
        """Login (si hace falta) + 1 búsqueda vacía (lo último publicado).

        La comprobación de sesión se hace sobre esa misma respuesta (selector de
        prueba), así que son 1 petición sin login, 2 con login `post` y 3 con
        `formulario`. Devuelve un resumen con lo que se ha podido leer."""
        await self.login(Origen.MANUAL)
        url, datos = self.url_busqueda(Consulta(origen=Origen.MANUAL, prueba=True))
        r = await self.cliente.peticion(self.p.busqueda.metodo.upper(), url, tipo=TipoLlamada.PRUEBA,
                                        origen=Origen.MANUAL, datos=datos or None)
        if self._necesita_login(r):
            raise ErrorLogin(f"La sesión no es válida tras el login (HTTP {r.status_code})")
        if r.status_code >= 400:
            raise ErrorIndexador(f"{self.cfg.nombre} HTTP {r.status_code}")
        res = self.parsear(r.text)
        if not res:
            raise ErrorIndexador("Sesión válida, pero los selectores no leen ninguna fila")
        completos = sum(1 for x in res if x.tamano and x.seeders is not None)
        return (f"OK: {len(res)} filas, {completos} con tamaño y seeders. "
                f"Ejemplo: {res[0].titulo[:80]} | {res[0].enlace_descarga}")


class PuntoTorrent(MotorWeb):
    tipo = "puntotorrent"

    def __init__(self, cfg, cliente, plantilla: Plantilla | None = None) -> None:
        from .plantillas import PUNTOTORRENT

        super().__init__(cfg, cliente, plantilla or PUNTOTORRENT)


class UnionFansub(MotorWeb):
    """Plantilla UNIONFANSUB (login por formulario). Va con perfil de huella «identificado»:
    bajo demanda, sin RSS, presupuesto bajo (aceptado por la administración del sitio)."""
    tipo = "unionfansub"

    def __init__(self, cfg, cliente, plantilla: Plantilla | None = None) -> None:
        from .plantillas import UNIONFANSUB

        super().__init__(cfg, cliente, plantilla or UNIONFANSUB)
