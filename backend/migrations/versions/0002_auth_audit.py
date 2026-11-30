import sqlalchemy as sa
from alembic import op

revision = "0002_auth_audit"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("audit_logs")}
    with op.batch_alter_table("audit_logs") as batch:
        if "ip_address" not in columns:
            batch.add_column(sa.Column("ip_address", sa.String(64), nullable=True))
        if "user_agent" not in columns:
            batch.add_column(sa.Column("user_agent", sa.String(512), nullable=True))
        user_id = next(column for column in sa.inspect(bind).get_columns("audit_logs") if column["name"] == "user_id")
        if not user_id["nullable"]:
            batch.alter_column("user_id", existing_type=sa.CHAR(32), nullable=True)


def downgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("audit_logs")}
    with op.batch_alter_table("audit_logs") as batch:
        if "ip_address" in columns:
            batch.drop_column("ip_address")
        if "user_agent" in columns:
            batch.drop_column("user_agent")
