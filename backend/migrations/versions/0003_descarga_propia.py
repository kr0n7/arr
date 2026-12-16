"""descargas.descarga.propia (torrents ajenos: nunca se quitan ni se borran)

Revision ID: 0003_descarga_propia
Revises: 0002_catalogo_mapa
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_descarga_propia"
down_revision: str | None = "0002_catalogo_mapa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("descarga", sa.Column("propia", sa.Boolean(), server_default="true", nullable=False),
                  schema="descargas")


def downgrade() -> None:
    op.drop_column("descarga", "propia", schema="descargas")
