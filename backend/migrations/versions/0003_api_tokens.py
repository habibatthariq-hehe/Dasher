import sqlalchemy as sa
from alembic import op

revision = "0003_api_tokens"
down_revision = "0002_auth_audit"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "api_tokens" not in tables:
        op.create_table(
            "api_tokens",
            sa.Column("id", sa.CHAR(32), primary_key=True),
            sa.Column("user_id", sa.CHAR(32), nullable=False),
            sa.Column("name", sa.String(), nullable=False),
            sa.Column("token_hash", sa.String(), unique=True, nullable=False),
            sa.Column("scopes", sa.JSON(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("api_tokens")}
    if "ix_api_tokens_user_id" not in indexes:
        op.create_index("ix_api_tokens_user_id", "api_tokens", ["user_id"])


def downgrade():
    bind = op.get_bind()
    if "api_tokens" in set(sa.inspect(bind).get_table_names()):
        op.drop_index("ix_api_tokens_user_id", table_name="api_tokens")
        op.drop_table("api_tokens")
