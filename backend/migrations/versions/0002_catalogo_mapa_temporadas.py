"""catalogo.obra.mapa_temporadas (numeración oficial de temporadas)

Revision ID: 0002_catalogo_mapa
Revises: 0001
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_catalogo_mapa"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("obra", sa.Column("mapa_temporadas", postgresql.JSONB(), nullable=True), schema="catalogo")


def downgrade() -> None:
    op.drop_column("obra", "mapa_temporadas", schema="catalogo")
