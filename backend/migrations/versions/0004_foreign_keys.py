import sqlalchemy as sa
from alembic import op

revision = "0004_foreign_keys"
down_revision = "0003_api_tokens"
branch_labels = None
depends_on = None

# SQLite cannot ADD CONSTRAINT, so these rebuild each table with FK clauses.
FOREIGN_KEYS = {
    "sessions": [("user_id", "users", "id", "CASCADE")],
    "api_tokens": [("user_id", "users", "id", "CASCADE")],
    "operations": [("user_id", "users", "id", "CASCADE")],
    "configuration_backups": [
        ("service_instance_id", "service_instances", "id", "CASCADE"),
        ("operation_id", "operations", "id", "CASCADE"),
    ],
    "audit_logs": [("user_id", "users", "id", "SET NULL")],
}

# Schema as it was before this revision, used to rebuild tables on downgrade
# (SQLite does not persist constraint names, so FKs cannot be dropped by name).
PRE_FK_SCHEMA = {
    "sessions": [
        sa.Column("id", sa.CHAR(32), primary_key=True),
        sa.Column("user_id", sa.CHAR(32), nullable=False, index=True),
        sa.Column("token_hash", sa.String(), unique=True, nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime()),
    ],
    "api_tokens": [
        sa.Column("id", sa.CHAR(32), primary_key=True),
        sa.Column("user_id", sa.CHAR(32), nullable=False, index=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("token_hash", sa.String(), unique=True, nullable=False),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("revoked", sa.Boolean(), nullable=False),
    ],
    "operations": [
        sa.Column("id", sa.CHAR(32), primary_key=True),
        sa.Column("user_id", sa.CHAR(32), nullable=False),
        sa.Column("operation_type", sa.String(), nullable=False),
        sa.Column("service_type", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("completed_at", sa.DateTime()),
        sa.Column("error_summary", sa.String()),
    ],
    "configuration_backups": [
        sa.Column("id", sa.CHAR(32), primary_key=True),
        sa.Column("service_instance_id", sa.CHAR(32), nullable=False),
        sa.Column("operation_id", sa.CHAR(32), nullable=False),
        sa.Column("backup_location", sa.String()),
        sa.Column("checksum", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime()),
    ],
    "audit_logs": [
        sa.Column("id", sa.CHAR(32), primary_key=True),
        sa.Column("user_id", sa.CHAR(32), index=True),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("resource", sa.String(), nullable=False),
        sa.Column("result", sa.String(), nullable=False),
        sa.Column("ip_address", sa.String(64)),
        sa.Column("user_agent", sa.String(512)),
        sa.Column("created_at", sa.DateTime()),
    ],
}


def _orphans(bind, table: str, column: str, parent: str) -> int:
    return bind.execute(
        sa.text(
            f"SELECT COUNT(*) FROM {table} "
            f"WHERE {column} IS NOT NULL AND {column} NOT IN (SELECT id FROM {parent})"
        )
    ).scalar_one()


def upgrade():
    bind = op.get_bind()
    for table, keys in FOREIGN_KEYS.items():
        inspector = sa.inspect(bind)
        existing = {fk["constrained_columns"][0] for fk in inspector.get_foreign_keys(table)}
        pending = [key for key in keys if key[0] not in existing]
        if not pending:
            continue
        for column, parent, _parent_column, ondelete in pending:
            if not _orphans(bind, table, column, parent):
                continue
            if ondelete == "CASCADE":
                bind.execute(sa.text(f"DELETE FROM {table} WHERE {column} NOT IN (SELECT id FROM {parent})"))
            elif ondelete == "SET NULL":
                bind.execute(
                    sa.text(f"UPDATE {table} SET {column} = NULL WHERE {column} IS NOT NULL AND {column} NOT IN (SELECT id FROM {parent})")
                )
        with op.batch_alter_table(table, recreate="always") as batch:
            for column, parent, parent_column, ondelete in pending:
                batch.create_foreign_key(
                    f"fk_{table}_{column}_{parent}",
                    parent,
                    {column},
                    {parent_column},
                    ondelete=ondelete,
                )


def downgrade():
    bind = op.get_bind()
    for table, columns in PRE_FK_SCHEMA.items():
        if not sa.inspect(bind).get_foreign_keys(table):
            continue
        target = sa.Table(table, sa.MetaData(), *columns)
        with op.batch_alter_table(table, recreate="always", copy_from=target) as batch:
            for column in columns:
                if column.index and not column.primary_key:
                    batch.create_index(f"ix_{table}_{column.name}", [column.name])
