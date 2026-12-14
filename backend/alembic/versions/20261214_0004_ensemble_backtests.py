"""Allow ensemble backtests without changing replay's four single-model choices."""

from alembic import op
import sqlalchemy as sa

revision = "20261214_0004"
down_revision = "20261209_0003"
branch_labels = None
depends_on = None

NAME = "ck_backtest_jobs_model_name"
BASE = "model_name IN ('uniform', 'bayesian_position', 'decay_position', 'pairwise_bayesian')"


def _replace_check(condition: str) -> None:
    # Alembic uses its own SQLite connection (foreign keys off) for the table
    # copy. Never allow an ON DELETE CASCADE to remove historical results.
    conn = op.get_bind()
    if conn.dialect.name == "sqlite" and conn.exec_driver_sql("PRAGMA foreign_keys").scalar():
        raise RuntimeError("Run SQLite migration through the dedicated Alembic connection.")
    with op.batch_alter_table("backtest_jobs") as batch:
        batch.drop_constraint(NAME, type_="check")
        batch.create_check_constraint(NAME, condition)


def upgrade() -> None:
    _replace_check(f"({BASE}) OR model_name = 'ensemble'")


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT 1 FROM backtest_jobs WHERE model_name = 'ensemble' LIMIT 1")
    ):
        raise RuntimeError("Cannot downgrade with ensemble jobs. Restore the pre-upgrade backup.")
    _replace_check(BASE)
