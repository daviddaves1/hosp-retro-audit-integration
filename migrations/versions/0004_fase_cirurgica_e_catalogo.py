"""fase da cirurgia nos itens e catálogo farmacológico da IA (S2-IA)

Só expande (padrão expandir/contrair): colunas novas opcionais e tabelas novas. Uma imagem anterior
continua funcionando com este schema, então o rollback automático do deploy (que troca a imagem e
não desfaz o schema) é seguro.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("account_items", sa.Column("performed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "account_items",
        sa.Column(
            "clinical_phase",
            sa.Enum("PRE_OP", "INTRA_OP", "POST_OP", name="clinical_phase", native_enum=False, length=32),
            nullable=True,
        ),
    )
    op.create_table(
        "drug_catalog",
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("active_ingredient", sa.String(length=120), nullable=False),
        sa.Column("therapeutic_class", sa.String(length=80), nullable=False),
        sa.Column("equivalence_group", sa.String(length=80), nullable=True),
        sa.Column("reference_price", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("route", sa.String(length=20), nullable=True),
        sa.Column("expected_phases", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("combination_allowed", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_index("ix_drug_catalog_therapeutic_class", "drug_catalog", ["therapeutic_class"])
    op.create_index("ix_drug_catalog_equivalence_group", "drug_catalog", ["equivalence_group"])
    op.create_table(
        "sector_phases",
        sa.Column("pattern", sa.String(length=80), nullable=False),
        sa.Column(
            "kind",
            sa.Enum("SURGICAL", "WARD", name="sector_kind", native_enum=False, length=32),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("pattern"),
    )


def downgrade() -> None:
    op.drop_table("sector_phases")
    op.drop_index("ix_drug_catalog_equivalence_group", table_name="drug_catalog")
    op.drop_index("ix_drug_catalog_therapeutic_class", table_name="drug_catalog")
    op.drop_table("drug_catalog")
    op.drop_column("account_items", "clinical_phase")
    op.drop_column("account_items", "performed_at")
