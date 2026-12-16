"""Clientes de descargas dados de alta: elección, conexión y ajustes por cliente."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sparrow.models import Cliente
from sparrow import secretos

from .cliente import ClienteTorrent, ErrorCliente, construir, credenciales
from .importacion import MapeoRutas, dentro_de


@dataclass
class AjustesCliente:
    carpeta: str | None = None  # carpeta de descarga por defecto (ruta que ve el cliente)
    categorias: dict[str, dict] = field(default_factory=dict)  # {pelicula|serie: {carpeta, etiqueta}}
    mapeo: MapeoRutas | None = None  # ruta del cliente -> ruta en Sparrow

    def categoria(self, tipo: str) -> tuple[str | None, str | None]:
        """(carpeta, etiqueta extra) para una obra de `tipo`."""
        cat = self.categorias.get(tipo) or {}
        return cat.get("carpeta") or self.carpeta, cat.get("etiqueta") or None

    def a_local(self, ruta: str) -> Path:
        return self.mapeo.a_local(ruta) if self.mapeo else Path(ruta)

    def carpetas_descarga(self) -> list[str]:
        """Carpetas de descarga de este cliente (rutas que ve el cliente)."""
        return sorted({r for r in [self.carpeta] + [c.get("carpeta") for c in self.categorias.values()] if r})

    def en_descargas(self, ruta: str, propia: bool) -> bool:
        """True si `ruta` (del cliente) está en una carpeta de descarga. Sin carpetas configuradas,
        solo cuenta lo que añadió Sparrow (lo ajeno puede estar sembrando desde la biblioteca)."""
        carpetas = self.carpetas_descarga()
        if not carpetas:
            return propia
        return any(dentro_de(ruta, c) for c in carpetas)


def ajustes_de(c: Cliente) -> AjustesCliente:
    a = c.ajustes or {}
    m = a.get("mapeo_rutas") or None
    mapeo = MapeoRutas(m.get("remota", ""), m.get("local", "")) if m and m.get("remota") else None
    cats = {k: v for k, v in (a.get("categorias") or {}).items() if isinstance(v, dict)}
    return AjustesCliente(carpeta=a.get("carpeta") or None, categorias=cats, mapeo=mapeo)


async def activos(s: AsyncSession) -> list[Cliente]:
    q = select(Cliente).where(Cliente.activo.is_(True)).order_by(Cliente.prioridad, Cliente.id)
    return list((await s.execute(q)).scalars())


async def por_defecto(s: AsyncSession) -> Cliente:
    lista = await activos(s)
    if not lista:
        raise ErrorCliente("no hay ningún cliente de descargas activo: añádelo en Cuenta › Clientes de descarga")
    return lista[0]


def abrir(c: Cliente) -> ClienteTorrent:
    from sparrow.indexadores import servicio  # TRANSPORTE simulado en tests

    seccion = (secretos.cargar().get(c.secreto_ref) or {}) if c.secreto_ref else {}
    usuario, password = credenciales(seccion if isinstance(seccion, dict) else {}, c.ajustes or {})
    return construir(c.tipo, c.url, usuario, password, transporte=servicio.TRANSPORTE)
