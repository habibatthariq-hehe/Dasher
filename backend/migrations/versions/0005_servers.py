import uuid

import sqlalchemy as sa
from alembic import op

revision = "0005_servers"
down_revision = "0004_foreign_keys"
branch_labels = None
depends_on = None

LOCAL_SERVER_NAME = "This server"


def upgrade():
    bind = op.get_bind()
    if "servers" not in set(sa.inspect(bind).get_table_names()):
        op.create_table(
            "servers",
            sa.Column("id", sa.CHAR(32), primary_key=True),
            sa.Column("name", sa.String(), nullable=False, unique=True),
            sa.Column("host", sa.String(), nullable=False, server_default="localhost"),
            sa.Column("ssh_user", sa.String(), nullable=False, server_default="dasher"),
            sa.Column("ssh_port", sa.Integer(), nullable=False, server_default="22"),
            sa.Column("agent_socket", sa.String(), nullable=False, server_default="/run/Dasher-manager/agent.sock"),
            sa.Column("known_hosts", sa.String(), nullable=True),
            sa.Column("host_key_fingerprint", sa.String(), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_local", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("last_seen_at", sa.DateTime(), nullable=True),
            sa.Column("last_error", sa.String(), nullable=True),
        )
    existing = bind.execute(sa.text("SELECT COUNT(*) FROM servers WHERE is_local = 1")).scalar_one()
    if not existing:
        bind.execute(
            sa.text(
                "INSERT INTO servers (id, name, host, ssh_user, ssh_port, agent_socket, enabled, is_local, created_at) "
                "VALUES (:id, :name, 'localhost', 'dasher', 22, '/run/Dasher-manager/agent.sock', 1, 1, CURRENT_TIMESTAMP)"
            ),
            {"id": uuid.uuid4().hex, "name": LOCAL_SERVER_NAME},
        )


def downgrade():
    bind = op.get_bind()
    if "servers" in set(sa.inspect(bind).get_table_names()):
        op.drop_table("servers")
