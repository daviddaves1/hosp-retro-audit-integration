"""segurança e integridade: trilha imutável, checks, índices de fila e privilégios mínimos

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "hospaudit_app"


def upgrade() -> None:
    # --- Trilha de auditoria imutável (RNF06) --------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_log_block_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_log é somente inserção (operação % bloqueada)', TG_OP
                USING ERRCODE = 'insufficient_privilege';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_log_no_update_delete
        BEFORE UPDATE OR DELETE ON audit_log
        FOR EACH ROW EXECUTE FUNCTION audit_log_block_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_log_no_truncate
        BEFORE TRUNCATE ON audit_log
        FOR EACH STATEMENT EXECUTE FUNCTION audit_log_block_mutation();
        """
    )

    # --- Restrições de integridade de valores --------------------------------------------------
    op.create_check_constraint("ck_items_quantity_positive", "account_items", "quantity > 0")
    op.create_check_constraint(
        "ck_items_prices_non_negative", "account_items", "unit_price >= 0 AND total >= 0"
    )
    op.create_check_constraint("ck_glosa_amount_positive", "glosas", "amount > 0")
    op.create_check_constraint("ck_finding_amount_non_negative", "findings", "suggested_amount >= 0")
    op.create_check_constraint("ck_account_dates", "accounts", "discharge_at >= admission_at")
    op.create_check_constraint("ck_contract_deadline", "contracts", "payment_deadline_days BETWEEN 1 AND 365")

    # --- Índices da fila e da tela do auditor -------------------------------------------------
    op.create_index(
        "ix_jobs_ready",
        "jobs",
        ["run_after"],
        postgresql_where="status IN ('PENDING', 'RUNNING')",
    )
    op.create_index("ix_accounts_queue", "accounts", ["status", "payment_deadline", "total_billed"])
    op.create_index("ix_findings_open", "findings", ["account_id"], postgresql_where="status = 'OPEN'")

    # --- Privilégio mínimo: o usuário da aplicação só faz DML e não altera a trilha -----------
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                GRANT USAGE ON SCHEMA public TO {APP_ROLE};
                GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE};
                REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM {APP_ROLE};
                REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON alembic_version FROM {APP_ROLE};
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_index("ix_findings_open", table_name="findings")
    op.drop_index("ix_accounts_queue", table_name="accounts")
    op.drop_index("ix_jobs_ready", table_name="jobs")
    for name, table in [
        ("ck_contract_deadline", "contracts"),
        ("ck_account_dates", "accounts"),
        ("ck_finding_amount_non_negative", "findings"),
        ("ck_glosa_amount_positive", "glosas"),
        ("ck_items_prices_non_negative", "account_items"),
        ("ck_items_quantity_positive", "account_items"),
    ]:
        op.drop_constraint(name, table, type_="check")
    op.execute("DROP TRIGGER IF EXISTS audit_log_no_truncate ON audit_log")
    op.execute("DROP TRIGGER IF EXISTS audit_log_no_update_delete ON audit_log")
    op.execute("DROP FUNCTION IF EXISTS audit_log_block_mutation()")
