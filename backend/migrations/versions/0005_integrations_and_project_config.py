"""Persist onboarding configuration and project-scoped source records."""

import sqlalchemy as sa
from alembic import op


revision = "0005_integrations"
down_revision = "0004_card_seeds"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("configuration", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )

    op.create_table(
        "integration_connections",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("external_account_id", sa.String(length=255), nullable=False),
        sa.Column("external_account_name", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("auth_type", sa.String(length=32), nullable=False),
        sa.Column("credential_ciphertext", sa.Text(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="connected"),
        sa.Column("last_verified_at", sa.DateTime(timezone=True)),
        sa.Column("last_sync_at", sa.DateTime(timezone=True)),
        sa.Column("last_error_code", sa.String(length=80)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "provider", "external_account_id", name="uq_integration_project_provider_account"),
    )
    op.create_index("ix_integration_connections_workspace_id", "integration_connections", ["workspace_id"])
    op.create_index("ix_integration_connections_project_id", "integration_connections", ["project_id"])
    op.create_index("ix_integration_connections_created_by", "integration_connections", ["created_by"])
    op.create_index("ix_integration_connections_provider", "integration_connections", ["provider"])
    op.create_index("ix_integration_project_status", "integration_connections", ["project_id", "status"])

    op.create_table(
        "integration_resources",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("connection_id", sa.String(length=36), sa.ForeignKey("integration_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("url", sa.Text()),
        sa.Column("selected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("connection_id", "resource_type", "external_id", name="uq_integration_resource_external"),
    )
    op.create_index("ix_integration_resources_connection_id", "integration_resources", ["connection_id"])
    op.create_index("ix_integration_resource_selected", "integration_resources", ["connection_id", "selected"])

    op.create_table(
        "integration_sync_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("connection_id", sa.String(length=36), sa.ForeignKey("integration_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("records_seen", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_saved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(length=80)),
        sa.Column("cursor", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_integration_sync_runs_connection_id", "integration_sync_runs", ["connection_id"])
    op.create_index("ix_integration_sync_connection_started", "integration_sync_runs", ["connection_id", "started_at"])

    op.create_table(
        "source_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connection_id", sa.String(length=36), sa.ForeignKey("integration_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("resource_id", sa.String(length=36), sa.ForeignKey("integration_resources.id", ondelete="SET NULL")),
        sa.Column("object_type", sa.String(length=80), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("external_url", sa.Text()),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("source_created_at", sa.DateTime(timezone=True)),
        sa.Column("source_updated_at", sa.DateTime(timezone=True)),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("connection_id", "object_type", "external_id", name="uq_source_record_external"),
    )
    op.create_index("ix_source_records_workspace_id", "source_records", ["workspace_id"])
    op.create_index("ix_source_records_project_id", "source_records", ["project_id"])
    op.create_index("ix_source_records_connection_id", "source_records", ["connection_id"])
    op.create_index("ix_source_records_resource_id", "source_records", ["resource_id"])
    op.create_index("ix_source_records_object_type", "source_records", ["object_type"])
    op.create_index("ix_source_record_project_type", "source_records", ["project_id", "object_type"])
    op.create_index("ix_source_record_project_updated", "source_records", ["project_id", "source_updated_at"])


def downgrade() -> None:
    op.drop_table("source_records")
    op.drop_table("integration_sync_runs")
    op.drop_table("integration_resources")
    op.drop_table("integration_connections")
    op.drop_column("projects", "configuration")
