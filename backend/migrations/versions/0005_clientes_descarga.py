"""descargas.cliente (clientes de descargas configurables), descarga.cliente_id y obra.anime

Convierte la configuración anterior (Transmission fijo por variables de entorno y
ajustes descargas.*) en un cliente dado de alta, para que una instalación existente
siga funcionando igual. En una instalación nueva no crea nada.

Revision ID: 0005_clientes_descarga
Revises: 0004_peticion_episodio
"""
import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_clientes_descarga"
down_revision: str | None = "0004_peticion_episodio"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Valores que la versión anterior traía por defecto en el código. Solo se usan para
# convertir una instalación existente que no los había sobrescrito.
_ANTES = {
    "url": "http://192.168.1.100:9091/transmission/rpc",
    "usuario": "javucio",
    "descargas.carpeta": "/volume1/plex/downloads",
    "descargas.categorias": {
        "pelicula": {"etiqueta": "radarr", "carpeta": "/volume1/plex/downloads/radarr"},
        "serie": {"etiqueta": "sonarr", "carpeta": "/volume1/plex/downloads/sonarr"},
    },
    "descargas.mapeo_rutas": {"remota": "/volume1/plex", "local": "/volume1/plex"},
    "importacion.raices": {"pelicula": "/volume1/plex/Peliculas", "serie": "/volume1/plex/Series"},
}
_OBSOLETOS = ("descargas.carpeta", "descargas.categorias", "descargas.mapeo_rutas")


def _secretos() -> dict:
    try:
        from sparrow.secretos import cargar

        return cargar(recargar=True)
    except Exception:  # noqa: BLE001 - sin fichero de secretos legible
        return {}


def upgrade() -> None:
    op.create_table(
        "cliente",
        sa.Column("nombre", sa.String(length=100), nullable=False),
        sa.Column("tipo", sa.String(length=32), nullable=False),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column("secreto_ref", sa.String(length=100), nullable=True),
        sa.Column("ajustes", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("prioridad", sa.Integer(), server_default="25", nullable=False),
        sa.Column("activo", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("creado", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("actualizado", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("tipo IN ('transmission', 'qbittorrent')", name=op.f("ck_cliente_tipo")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cliente")),
        sa.UniqueConstraint("nombre", name=op.f("uq_cliente_nombre")),
        schema="descargas",
    )
    op.add_column("descarga", sa.Column("cliente_id", sa.BigInteger(), nullable=True), schema="descargas")
    op.create_foreign_key(op.f("fk_descarga_cliente_id_cliente"), "descarga", "cliente", ["cliente_id"], ["id"],
                          source_schema="descargas", referent_schema="descargas", ondelete="SET NULL")
    op.add_column("obra", sa.Column("anime", sa.Boolean(), server_default="false", nullable=False), schema="catalogo")

    _convertir()


def _convertir() -> None:
    c = op.get_bind()
    existente = bool(c.execute(sa.text(
        "SELECT EXISTS(SELECT 1 FROM catalogo.obra) OR EXISTS(SELECT 1 FROM indexadores.indexador) "
        "OR EXISTS(SELECT 1 FROM descargas.descarga)")).scalar())
    ajustes = dict(c.execute(sa.text("SELECT clave, valor FROM sistema.ajuste")).all())
    sec = _secretos().get("transmission") or {}

    url = sec.get("url") or os.environ.get("ECOARR_TRANSMISSION_URL") or (_ANTES["url"] if existente else None)
    if url:
        usuario = sec.get("usuario") or os.environ.get("ECOARR_TRANSMISSION_USUARIO") or (
            _ANTES["usuario"] if existente else None)

        def valor(clave: str):
            return ajustes[clave] if clave in ajustes else (_ANTES[clave] if existente else None)

        conf: dict = {}
        if usuario and not sec.get("usuario"):
            conf["usuario"] = usuario
        if valor("descargas.carpeta"):
            conf["carpeta"] = valor("descargas.carpeta")
        if valor("descargas.categorias"):
            conf["categorias"] = valor("descargas.categorias")
        if valor("descargas.mapeo_rutas"):
            conf["mapeo_rutas"] = valor("descargas.mapeo_rutas")
        cid = c.execute(
            sa.text("INSERT INTO descargas.cliente (nombre, tipo, url, secreto_ref, ajustes) "
                    "VALUES ('Transmission', 'transmission', :url, 'transmission', CAST(:aj AS jsonb)) RETURNING id"),
            {"url": url, "aj": _json(conf)},
        ).scalar()
        c.execute(sa.text("UPDATE descargas.descarga SET cliente_id = :c"), {"c": cid})

    if existente and "importacion.raices" not in ajustes:
        c.execute(sa.text("INSERT INTO sistema.ajuste (clave, valor) VALUES ('importacion.raices', CAST(:v AS jsonb))"),
                  {"v": _json(_ANTES["importacion.raices"])})
    c.execute(sa.text("DELETE FROM sistema.ajuste WHERE clave = ANY(:k)"), {"k": list(_OBSOLETOS)})


def _json(v) -> str:
    import json

    return json.dumps(v, ensure_ascii=False)


def downgrade() -> None:
    op.drop_column("obra", "anime", schema="catalogo")
    op.drop_constraint(op.f("fk_descarga_cliente_id_cliente"), "descarga", schema="descargas", type_="foreignkey")
    op.drop_column("descarga", "cliente_id", schema="descargas")
    op.drop_table("cliente", schema="descargas")
