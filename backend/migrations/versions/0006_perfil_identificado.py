"""Perfil de huella «ecoarr» pasa a llamarse «identificado» (la app se llama ahora Sparrow)

Revision ID: 0006_perfil_identificado
Revises: 0005_clientes_descarga
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0006_perfil_identificado"
down_revision: str | None = "0005_clientes_descarga"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _cambiar(viejo: str, nuevo: str) -> None:
    op.drop_constraint(op.f("ck_indexador_perfil_huella"), "indexador", schema="indexadores", type_="check")
    op.execute(f"UPDATE indexadores.indexador SET perfil_huella = '{nuevo}' WHERE perfil_huella = '{viejo}'")
    op.create_check_constraint(op.f("ck_indexador_perfil_huella"), "indexador",
                               f"perfil_huella IN ('automatismo', 'usuario', '{nuevo}')", schema="indexadores")


def upgrade() -> None:
    _cambiar("ecoarr", "identificado")


def downgrade() -> None:
    _cambiar("identificado", "ecoarr")
