"""peticiones.peticion_episodio (pedir episodios sueltos)

Revision ID: 0004_peticion_episodio
Revises: 0003_descarga_propia
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_peticion_episodio"
down_revision: str | None = "0003_descarga_propia"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "peticion_episodio",
        sa.Column("peticion_id", sa.BigInteger(), nullable=False),
        sa.Column("temporada", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["peticion_id"], ["peticiones.peticion.id"],
                                name=op.f("fk_peticion_episodio_peticion_id_peticion"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("peticion_id", "temporada", "numero", name=op.f("pk_peticion_episodio")),
        schema="peticiones",
    )


def downgrade() -> None:
    op.drop_table("peticion_episodio", schema="peticiones")
