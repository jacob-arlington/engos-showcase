from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def new_id() -> str:
    return str(uuid4())


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    subject: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(320))
    display_name: Mapped[str] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(64), default="Stakeholder")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160), unique=True)
    slug: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class WorkspaceMembership(Base):
    __tablename__ = "workspace_memberships"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", name="uq_workspace_membership"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(64), default="Stakeholder")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class WorkspaceInvitation(Base):
    __tablename__ = "workspace_invitations"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_workspace_invitation_token_hash"),
        Index("ix_workspace_invitation_workspace_status_expiry", "workspace_id", "status", "expires_at"),
        CheckConstraint("status IN ('pending', 'accepted', 'revoked')", name="ck_workspace_invitation_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[str] = mapped_column(String(64))
    token_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    accepted_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("workspace_id", "slug", name="uq_project_workspace_slug"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(180))
    slug: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    configuration: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class GitHubAppInstallAttempt(Base):
    __tablename__ = "github_app_install_attempts"
    __table_args__ = (
        UniqueConstraint("state_hash", name="uq_github_app_install_attempt_state_hash"),
        Index("ix_github_app_install_attempt_project", "project_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    state_hash: Mapped[str] = mapped_column(String(64))
    return_hash: Mapped[str] = mapped_column(String(1000), default="#/dashboard")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IntegrationOAuthAttempt(Base):
    __tablename__ = "integration_oauth_attempts"
    __table_args__ = (
        UniqueConstraint("state_hash", name="uq_integration_oauth_attempt_state_hash"),
        Index("ix_integration_oauth_attempt_project", "project_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(64), index=True)
    state_hash: Mapped[str] = mapped_column(String(64))
    return_hash: Mapped[str] = mapped_column(String(1000), default="#/dashboard")
    context_json: Mapped[dict] = mapped_column(JSON, default=dict)
    code_verifier_ciphertext: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IntegrationConnection(Base):
    __tablename__ = "integration_connections"
    __table_args__ = (
        UniqueConstraint("project_id", "provider", "external_account_id", name="uq_integration_project_provider_account"),
        Index("ix_integration_project_status", "project_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    provider: Mapped[str] = mapped_column(String(64), index=True)
    external_account_id: Mapped[str] = mapped_column(String(255))
    external_account_name: Mapped[str] = mapped_column(String(255), default="")
    auth_type: Mapped[str] = mapped_column(String(32))
    credential_ciphertext: Mapped[str] = mapped_column(Text)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="connected")
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class IntegrationResource(Base):
    __tablename__ = "integration_resources"
    __table_args__ = (
        UniqueConstraint("connection_id", "resource_type", "external_id", name="uq_integration_resource_external"),
        Index("ix_integration_resource_selected", "connection_id", "selected"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    connection_id: Mapped[str] = mapped_column(ForeignKey("integration_connections.id", ondelete="CASCADE"), index=True)
    resource_type: Mapped[str] = mapped_column(String(64))
    external_id: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    url: Mapped[str | None] = mapped_column(Text)
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, default=dict)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class IntegrationSyncRun(Base):
    __tablename__ = "integration_sync_runs"
    __table_args__ = (Index("ix_integration_sync_connection_started", "connection_id", "started_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    connection_id: Mapped[str] = mapped_column(ForeignKey("integration_connections.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(24), default="queued")
    records_seen: Mapped[int] = mapped_column(Integer, default=0)
    records_saved: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(80))
    cursor: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GitHubUserIdentity(Base):
    """A user-authorized GitHub identity for one connected app installation."""
    __tablename__ = "github_user_identities"
    __table_args__ = (
        UniqueConstraint("connection_id", "user_id", name="uq_github_identity_connection_user"),
        UniqueConstraint("connection_id", "provider_identity_hash", name="uq_github_identity_connection_hash"),
        CheckConstraint("length(provider_identity_hash) = 64", name="ck_github_identity_hash_length"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    connection_id: Mapped[str] = mapped_column(ForeignKey("integration_connections.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider_identity_hash: Mapped[str] = mapped_column(String(64))
    authorized_repository_ids: Mapped[list] = mapped_column(JSON)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ProviderIdentityMapping(Base):
    """Explicit, connection-scoped mapping from a private provider identity hash to an EngOS member."""
    __tablename__ = "provider_identity_mappings"
    __table_args__ = (
        UniqueConstraint("connection_id", "provider_identity_hash", name="uq_provider_identity_connection_hash"),
        Index("ix_provider_identity_project_user", "project_id", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[str] = mapped_column(ForeignKey("integration_connections.id", ondelete="CASCADE"), index=True)
    provider_identity_hash: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    mapped_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class SourceRecord(Base):
    __tablename__ = "source_records"
    __table_args__ = (
        UniqueConstraint("connection_id", "object_type", "external_id", name="uq_source_record_external"),
        Index("ix_source_record_project_type", "project_id", "object_type"),
        Index("ix_source_record_project_updated", "project_id", "source_updated_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[str] = mapped_column(ForeignKey("integration_connections.id", ondelete="CASCADE"), index=True)
    resource_id: Mapped[str | None] = mapped_column(ForeignKey("integration_resources.id", ondelete="SET NULL"), index=True)
    object_type: Mapped[str] = mapped_column(String(80), index=True)
    external_id: Mapped[str] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(String(500), default="")
    external_url: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    source_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class SprintReleaseLink(Base):
    __tablename__ = "sprint_release_links"
    __table_args__ = (
        UniqueConstraint("project_id", "sprint_record_id", "release_record_id", name="uq_sprint_release_pair"),
        UniqueConstraint("project_id", "request_id", name="uq_sprint_release_request"),
        Index("ix_sprint_release_scope", "workspace_id", "project_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    sprint_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id", ondelete="CASCADE"))
    release_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id", ondelete="CASCADE"))
    request_id: Mapped[str] = mapped_column(String(36))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class SprintQAPolicy(Base):
    __tablename__ = "sprint_qa_policies"
    __table_args__ = (
        UniqueConstraint("project_id", "sprint_record_id", name="uq_sprint_qa_policy_scope"),
        CheckConstraint("version >= 1", name="ck_sprint_qa_policy_version"),
        Index("ix_sprint_qa_policy_project", "workspace_id", "project_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    sprint_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id", ondelete="CASCADE"))
    criteria: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class EvidenceArtifact(Base):
    __tablename__ = "evidence_artifacts"
    __table_args__ = (
        UniqueConstraint("project_id", "sha256", name="uq_evidence_project_digest"),
        Index("ix_evidence_project_kind_created", "project_id", "kind", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    artifact_format: Mapped[str] = mapped_column(String(24))
    kind: Mapped[str] = mapped_column(String(40), index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    byte_size: Mapped[int] = mapped_column(Integer)
    summary_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class EvidenceRequirementLink(Base):
    __tablename__ = "evidence_requirement_links"
    __table_args__ = (
        Index(
            "uq_evidence_requirement_link_without_criterion",
            "evidence_artifact_id", "requirement_id", "relation_type",
            unique=True,
            sqlite_where=text("acceptance_criterion_id IS NULL"),
            postgresql_where=text("acceptance_criterion_id IS NULL"),
        ),
        Index(
            "uq_evidence_criterion_link",
            "evidence_artifact_id", "acceptance_criterion_id", "relation_type",
            unique=True,
            sqlite_where=text("acceptance_criterion_id IS NOT NULL"),
            postgresql_where=text("acceptance_criterion_id IS NOT NULL"),
        ),
        Index("ix_evidence_requirement_links_project", "project_id", "requirement_id"),
        Index("ix_evidence_requirement_links_artifact", "evidence_artifact_id"),
        Index("ix_evidence_requirement_links_reviewed_at", "project_id", "reviewed_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    evidence_artifact_id: Mapped[str] = mapped_column(ForeignKey("evidence_artifacts.id", ondelete="CASCADE"))
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"))
    acceptance_criterion_id: Mapped[str | None] = mapped_column(ForeignKey("acceptance_criteria.id", ondelete="CASCADE"))
    relation_type: Mapped[str] = mapped_column(String(24), default="supports")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    review_decision: Mapped[str | None] = mapped_column(String(24))
    review_fingerprint: Mapped[str | None] = mapped_column(String(64))
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProviderEvidenceLink(Base):
    __tablename__ = "provider_evidence_links"
    __table_args__ = (
        Index(
            "uq_provider_evidence_link_without_criterion",
            "source_record_id", "requirement_id", "relation_type",
            unique=True,
            sqlite_where=text("acceptance_criterion_id IS NULL"),
            postgresql_where=text("acceptance_criterion_id IS NULL"),
        ),
        Index(
            "uq_provider_evidence_criterion_link",
            "source_record_id", "acceptance_criterion_id", "relation_type",
            unique=True,
            sqlite_where=text("acceptance_criterion_id IS NOT NULL"),
            postgresql_where=text("acceptance_criterion_id IS NOT NULL"),
        ),
        Index("ix_provider_evidence_links_project", "project_id", "requirement_id"),
        Index("ix_provider_evidence_links_source", "source_record_id"),
        Index("ix_provider_evidence_links_reviewed_at", "project_id", "reviewed_at"),
        Index("ix_provider_evidence_links_source_record_id", "source_record_id"),
        Index("ix_provider_evidence_links_requirement_id", "requirement_id"),
        Index("ix_provider_evidence_links_created_by", "created_by"),
        Index("ix_provider_evidence_links_reviewed_by", "reviewed_by"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    source_record_id: Mapped[str] = mapped_column(ForeignKey("source_records.id", ondelete="CASCADE"))
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"))
    acceptance_criterion_id: Mapped[str | None] = mapped_column(ForeignKey("acceptance_criteria.id", ondelete="CASCADE"))
    relation_type: Mapped[str] = mapped_column(String(24), default="supports")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    review_decision: Mapped[str | None] = mapped_column(String(24))
    review_fingerprint: Mapped[str | None] = mapped_column(String(64))
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TestReviewRecord(Base):
    __tablename__ = "test_review_records"
    __table_args__ = (
        Index("ix_test_review_project_recorded", "project_id", "recorded_at"),
        Index("ix_test_review_evidence_fingerprint", "project_id", "evidence_kind", "evidence_id", "evidence_fingerprint"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    reviewer_name: Mapped[str] = mapped_column(String(160))
    evidence_kind: Mapped[str] = mapped_column(String(32))
    evidence_id: Mapped[str] = mapped_column(String(320))
    evidence_fingerprint: Mapped[str] = mapped_column(String(64))
    evidence_title: Mapped[str] = mapped_column(String(500))
    source_name: Mapped[str] = mapped_column(String(255))
    test_count: Mapped[int] = mapped_column(Integer)
    passed_count: Mapped[int] = mapped_column(Integer)
    failed_count: Mapped[int] = mapped_column(Integer)
    error_count: Mapped[int | None] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(24))
    comment: Mapped[str] = mapped_column(Text, default="")
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class Requirement(Base):
    __tablename__ = "requirements"
    __table_args__ = (Index("ix_requirements_project_status", "project_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    external_key: Mapped[str | None] = mapped_column(String(80), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="draft")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1536))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class RISession(Base):
    __tablename__ = "ri_sessions"
    __table_args__ = (Index("ix_ri_sessions_project_updated", "project_id", "updated_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"), unique=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(32), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class ChatMessage(Base):
    __tablename__ = "ri_chat_messages"
    __table_args__ = (Index("ix_ri_chat_session_created", "session_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("ri_sessions.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ChatConversation(Base):
    __tablename__ = "chat_conversations"
    __table_args__ = (Index("ix_chat_conversations_user_updated", "user_id", "updated_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    chat_role: Mapped[str] = mapped_column(String(64), default="Stakeholder")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class GeneralChatMessage(Base):
    __tablename__ = "general_chat_messages"
    __table_args__ = (Index("ix_general_chat_conversation_created", "conversation_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("chat_conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class LLMUsageEvent(Base):
    """Privacy-minimal telemetry for completed server-side model responses."""

    __tablename__ = "llm_usage_events"
    __table_args__ = (
        Index("ix_llm_usage_workspace_created", "workspace_id", "created_at"),
        Index("ix_llm_usage_project_created", "project_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    purpose: Mapped[str] = mapped_column(String(32), index=True)
    model: Mapped[str] = mapped_column(String(255))
    usage_status: Mapped[str] = mapped_column(String(24), default="unavailable")
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    provider_reported_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    provider_reported_currency: Mapped[str | None] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)


class AgentTaskRun(Base):
    __tablename__ = "agent_task_runs"
    __table_args__ = (
        CheckConstraint("task_type IN ('ri_analysis', 'automation_generation', 'meeting_extraction')", name="ck_agent_task_run_type"),
        CheckConstraint("status IN ('queued', 'running', 'completed', 'failed')", name="ck_agent_task_run_status"),
        Index("ix_agent_task_scope_status", "workspace_id", "project_id", "status"),
        Index("ix_agent_task_scope_queued", "workspace_id", "project_id", "queued_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    requested_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    task_type: Mapped[str] = mapped_column(String(40), index=True)
    source_id: Mapped[str] = mapped_column(String(36), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class MeetingTranscript(Base):
    __tablename__ = "meeting_transcripts"
    __table_args__ = (
        UniqueConstraint("project_id", "sha256", name="uq_meeting_transcript_content"),
        CheckConstraint("status IN ('uploaded', 'queued', 'running', 'completed', 'failed')", name="ck_meeting_transcript_status"),
        Index("ix_meeting_transcript_scope_created", "project_id", "created_at", "id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    uploaded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    filename: Mapped[str] = mapped_column(String(180))
    sha256: Mapped[str] = mapped_column(String(64))
    transcript: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="uploaded")
    attempt_id: Mapped[str | None] = mapped_column(String(36))
    route_fingerprint: Mapped[str | None] = mapped_column(String(64))
    requested_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    signals: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class MeetingSignalLink(Base):
    __tablename__ = "meeting_signal_links"
    __table_args__ = (UniqueConstraint("transcript_id", "signal_id", "requirement_id", name="uq_meeting_signal_requirement"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    transcript_id: Mapped[str] = mapped_column(ForeignKey("meeting_transcripts.id", ondelete="CASCADE"), index=True)
    signal_id: Mapped[str] = mapped_column(String(64))
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class CardSeed(Base):
    __tablename__ = "card_seeds"
    __table_args__ = (UniqueConstraint("view", "project_name", "role", "title", name="uq_card_seed_context_title"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    view: Mapped[str] = mapped_column(String(32), index=True)
    project_name: Mapped[str] = mapped_column(String(180))
    role: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(160))
    content: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    __table_args__ = (Index("ix_analysis_session_created", "session_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("ri_sessions.id", ondelete="CASCADE"), index=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(24), default="queued")
    result: Mapped[dict | None] = mapped_column(JSON)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AcceptanceCriterion(Base):
    __tablename__ = "acceptance_criteria"
    __table_args__ = (Index("ix_acceptance_requirement_status", "requirement_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"), index=True)
    analysis_run_id: Mapped[str | None] = mapped_column(ForeignKey("analysis_runs.id", ondelete="SET NULL"))
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="draft")
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GeneratedTestCase(Base):
    __tablename__ = "generated_test_cases"
    __table_args__ = (
        Index("ix_generated_test_project_created", "project_id", "created_at"),
        Index("ix_generated_test_requirement", "requirement_id"),
        Index("ix_generated_test_criterion", "acceptance_criterion_id"),
        Index("ix_generated_test_analysis_run", "analysis_run_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"))
    acceptance_criterion_id: Mapped[str] = mapped_column(ForeignKey("acceptance_criteria.id", ondelete="CASCADE"))
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"))
    generation_version: Mapped[str] = mapped_column(String(40))
    generation_model: Mapped[str] = mapped_column(String(255), default="")
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(240))
    test_type: Mapped[str] = mapped_column(String(32), default="functional")
    steps_json: Mapped[list] = mapped_column(JSON, default=list)
    expected_result: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class GeneratedTestCaseAssignment(Base):
    __tablename__ = "generated_test_case_assignments"
    __table_args__ = (
        CheckConstraint("action IN ('assigned', 'unassigned')", name="ck_generated_case_assignment_action"),
        Index("ix_generated_case_assignment_history", "test_case_id", "created_at"),
        Index("ix_generated_case_assignment_fingerprint", "test_case_id", "assignment_fingerprint", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    test_case_id: Mapped[str] = mapped_column(ForeignKey("generated_test_cases.id", ondelete="CASCADE"), index=True)
    assigned_to_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    assigned_to_name: Mapped[str] = mapped_column(String(160), default="")
    assigned_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    assigned_by_name: Mapped[str] = mapped_column(String(160))
    assignment_fingerprint: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class GeneratedTestCaseReview(Base):
    __tablename__ = "generated_test_case_reviews"
    __table_args__ = (
        CheckConstraint("decision IN ('approved', 'rejected', 'needs_changes')", name="ck_generated_case_review_decision"),
        Index("ix_generated_case_review_history", "test_case_id", "created_at"),
        Index("ix_generated_case_review_fingerprint", "test_case_id", "review_fingerprint", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    test_case_id: Mapped[str] = mapped_column(ForeignKey("generated_test_cases.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    reviewer_name: Mapped[str] = mapped_column(String(160))
    review_fingerprint: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(24))
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class GeneratedAutomationArtifact(Base):
    __tablename__ = "generated_automation_artifacts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'draft', 'needs_context', 'failed', 'archived')",
            name="ck_generated_automation_artifact_status",
        ),
        Index("ix_generated_automation_project_created", "project_id", "created_at"),
        Index("ix_generated_automation_case_created", "test_case_id", "created_at"),
        Index("ix_generated_automation_status", "project_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    test_case_id: Mapped[str] = mapped_column(ForeignKey("generated_test_cases.id", ondelete="CASCADE"), index=True)
    requested_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    source_fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    generation_version: Mapped[str] = mapped_column(String(40))
    generation_model: Mapped[str] = mapped_column(String(255), default="")
    framework: Mapped[str] = mapped_column(String(80))
    language: Mapped[str] = mapped_column(String(80))
    file_name: Mapped[str] = mapped_column(String(180), default="test-automation")
    source_code: Mapped[str] = mapped_column(Text, default="")
    missing_context_json: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(24), default="queued")
    error_message: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class GeneratedAutomationArtifactAssignment(Base):
    __tablename__ = "generated_automation_artifact_assignments"
    __table_args__ = (
        CheckConstraint(
            "action IN ('assigned', 'unassigned')",
            name="ck_generated_automation_assignment_action",
        ),
        Index("ix_generated_automation_assignment_history", "automation_artifact_id", "created_at"),
        Index(
            "ix_generated_automation_assignment_fingerprint",
            "automation_artifact_id",
            "assignment_fingerprint",
            "created_at",
        ),
        Index("ix_auto_assign_workspace", "workspace_id"),
        Index("ix_auto_assign_project", "project_id"),
        Index("ix_auto_assign_assignee", "assigned_to_user_id"),
        Index("ix_auto_assign_assigner", "assigned_by_user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    automation_artifact_id: Mapped[str] = mapped_column(
        ForeignKey("generated_automation_artifacts.id", ondelete="CASCADE"),
    )
    assigned_to_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    assigned_to_name: Mapped[str] = mapped_column(String(160), default="")
    assigned_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    assigned_by_name: Mapped[str] = mapped_column(String(160))
    assignment_fingerprint: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class GeneratedAutomationArtifactReview(Base):
    __tablename__ = "generated_automation_artifact_reviews"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('approved', 'rejected', 'needs_changes')",
            name="ck_generated_automation_review_decision",
        ),
        Index("ix_generated_automation_review_history", "automation_artifact_id", "created_at"),
        Index(
            "ix_generated_automation_review_fingerprint",
            "automation_artifact_id",
            "review_fingerprint",
            "created_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    automation_artifact_id: Mapped[str] = mapped_column(
        ForeignKey("generated_automation_artifacts.id", ondelete="CASCADE"), index=True,
    )
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    reviewer_name: Mapped[str] = mapped_column(String(160))
    review_fingerprint: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(24))
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class AutomationExecutionLink(Base):
    __tablename__ = "automation_execution_links"
    __table_args__ = (
        UniqueConstraint(
            "automation_artifact_id",
            "evidence_artifact_id",
            "case_key",
            name="uq_automation_execution_evidence_case",
        ),
        UniqueConstraint(
            "automation_artifact_id",
            "source_record_id",
            "case_key",
            name="uq_automation_execution_source_case",
        ),
        CheckConstraint(
            "(evidence_artifact_id IS NOT NULL AND source_record_id IS NULL) OR "
            "(evidence_artifact_id IS NULL AND source_record_id IS NOT NULL)",
            name="ck_automation_execution_link_evidence_source",
        ),
        CheckConstraint("outcome IN ('passed', 'failed', 'error', 'skipped')", name="ck_automation_execution_outcome"),
        Index("ix_automation_execution_project_created", "project_id", "created_at"),
        Index("ix_automation_execution_case", "automation_artifact_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    automation_artifact_id: Mapped[str] = mapped_column(
        ForeignKey("generated_automation_artifacts.id", ondelete="CASCADE"), index=True,
    )
    evidence_artifact_id: Mapped[str | None] = mapped_column(
        ForeignKey("evidence_artifacts.id", ondelete="CASCADE"), index=True, nullable=True,
    )
    source_record_id: Mapped[str | None] = mapped_column(
        ForeignKey("source_records.id", ondelete="CASCADE"), index=True, nullable=True,
    )
    evidence_sha256: Mapped[str] = mapped_column(String(64))
    case_key: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16))
    link_reason: Mapped[str] = mapped_column(Text)
    linked_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    linked_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class GeneratedBDDScenario(Base):
    __tablename__ = "generated_bdd_scenarios"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'approved', 'needs_refinement', 'archived')", name="ck_generated_bdd_scenario_status"),
        Index("ix_generated_bdd_scenario_project_created", "project_id", "created_at"),
        Index("ix_generated_bdd_scenario_requirement", "requirement_id"),
        Index("ix_generated_bdd_scenario_criterion", "acceptance_criterion_id"),
        Index("ix_generated_bdd_scenario_analysis_run", "analysis_run_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"))
    acceptance_criterion_id: Mapped[str] = mapped_column(ForeignKey("acceptance_criteria.id", ondelete="CASCADE"))
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"))
    generation_version: Mapped[str] = mapped_column(String(40))
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(240))
    given_clause: Mapped[str] = mapped_column(Text)
    when_clause: Mapped[str] = mapped_column(Text)
    then_clause: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class DomainPattern(Base):
    __tablename__ = "generated_domain_patterns"
    __table_args__ = (
        CheckConstraint("status IN ('proposed', 'validated', 'rejected', 'archived')", name="ck_generated_domain_pattern_status"),
        CheckConstraint("pattern_category IN ('workflow', 'policy', 'calculation', 'data', 'security', 'other')", name="ck_generated_domain_pattern_category"),
        Index("ix_generated_domain_pattern_project_created", "project_id", "created_at"),
        Index("ix_generated_domain_pattern_requirement", "requirement_id"),
        Index("ix_generated_domain_pattern_criterion", "acceptance_criterion_id"),
        Index("ix_generated_domain_pattern_analysis_run", "analysis_run_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"))
    acceptance_criterion_id: Mapped[str] = mapped_column(ForeignKey("acceptance_criteria.id", ondelete="CASCADE"))
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"))
    generation_version: Mapped[str] = mapped_column(String(40))
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(240))
    rule_text: Mapped[str] = mapped_column(Text)
    pattern_category: Mapped[str] = mapped_column(String(32), default="other")
    status: Mapped[str] = mapped_column(String(24), default="proposed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class UATSession(Base):
    __tablename__ = "uat_sessions"
    __table_args__ = (Index("ix_uat_session_project_status_due", "project_id", "status", "due_on"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    requirement_id: Mapped[str | None] = mapped_column(ForeignKey("requirements.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(240))
    status: Mapped[str] = mapped_column(String(24), default="active")
    due_on: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class UATAssignment(Base):
    __tablename__ = "uat_assignments"
    __table_args__ = (
        UniqueConstraint("session_id", "user_id", name="uq_uat_assignment_session_user"),
        Index("ix_uat_assignment_session_status", "session_id", "execution_status", "signoff_decision"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("uat_sessions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    assigned_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    execution_status: Mapped[str] = mapped_column(String(24), default="not_started")
    execution_notes: Mapped[str] = mapped_column(Text, default="")
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signoff_decision: Mapped[str | None] = mapped_column(String(24))
    signoff_comment: Mapped[str] = mapped_column(Text, default="")
    signed_off_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class SprintQAItemRequirementLink(Base):
    __tablename__ = "sprint_qa_item_requirement_links"
    __table_args__ = (
        UniqueConstraint("policy_id", "item_id", "requirement_id", name="uq_sprint_qa_item_requirement"),
        Index("ix_sprint_qa_item_requirement_project", "workspace_id", "project_id", "policy_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("sprint_qa_policies.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(255))
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class SprintQAComplianceDeclaration(Base):
    __tablename__ = "sprint_qa_compliance_declarations"
    __table_args__ = (
        UniqueConstraint("policy_id", name="uq_sprint_qa_compliance_policy"),
        Index("ix_sprint_qa_compliance_project", "workspace_id", "project_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("sprint_qa_policies.id", ondelete="CASCADE"), index=True)
    control_keys: Mapped[list] = mapped_column(JSON)
    fingerprint: Mapped[str] = mapped_column(String(64))
    declared_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    declared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class SprintQASecurityDeclaration(Base):
    __tablename__ = "sprint_qa_security_declarations"
    __table_args__ = (
        UniqueConstraint("policy_id", name="uq_sprint_qa_security_policy"),
        Index("ix_sprint_qa_security_project", "workspace_id", "project_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("sprint_qa_policies.id", ondelete="CASCADE"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    complete_scope: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text('false'))
    declared_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    declared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class SprintQACriterionDecision(Base):
    __tablename__ = "sprint_qa_criterion_decisions"
    __table_args__ = (
        UniqueConstraint("policy_id", "criterion_id", name="uq_sprint_qa_criterion_decision"),
        Index("ix_sprint_qa_criterion_decision_project", "workspace_id", "project_id", "policy_id"),
        CheckConstraint("decision IN ('accepted', 'not_accepted')", name="ck_sprint_qa_criterion_decision"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("sprint_qa_policies.id", ondelete="CASCADE"), index=True)
    criterion_id: Mapped[str] = mapped_column(ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(24))
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class SprintQATestSetDeclaration(Base):
    __tablename__ = "sprint_qa_test_set_declarations"
    __table_args__ = (
        UniqueConstraint("policy_id", name="uq_sprint_qa_test_set_policy"),
        Index("ix_sprint_qa_test_set_project", "workspace_id", "project_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("sprint_qa_policies.id", ondelete="CASCADE"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    declared_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    declared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class SprintQAEvidenceLink(Base):
    __tablename__ = "sprint_qa_evidence_links"
    __table_args__ = (
        UniqueConstraint("policy_id", "evidence_key", name="uq_sprint_qa_evidence_key"),
        CheckConstraint(
            "(evidence_kind IN ('test_upload', 'security_upload', 'compliance_upload') AND artifact_id IS NOT NULL AND provider_record_id IS NULL AND requirement_id IS NULL AND uat_session_id IS NULL) OR "
            "(evidence_kind IN ('test_provider', 'security_provider') AND artifact_id IS NULL AND provider_record_id IS NOT NULL AND requirement_id IS NULL AND uat_session_id IS NULL) OR "
            "(evidence_kind = 'requirement' AND artifact_id IS NULL AND provider_record_id IS NULL AND requirement_id IS NOT NULL AND uat_session_id IS NULL) OR "
            "(evidence_kind = 'uat' AND artifact_id IS NULL AND provider_record_id IS NULL AND requirement_id IS NULL AND uat_session_id IS NOT NULL)",
            name="ck_sprint_qa_evidence_target",
        ),
        Index("ix_sprint_qa_evidence_project", "workspace_id", "project_id", "policy_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("sprint_qa_policies.id", ondelete="CASCADE"), index=True)
    evidence_kind: Mapped[str] = mapped_column(String(32))
    evidence_key: Mapped[str] = mapped_column(String(80))
    artifact_id: Mapped[str | None] = mapped_column(ForeignKey("evidence_artifacts.id", ondelete="CASCADE"))
    provider_record_id: Mapped[str | None] = mapped_column(ForeignKey("source_records.id", ondelete="CASCADE"))
    requirement_id: Mapped[str | None] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"))
    uat_session_id: Mapped[str | None] = mapped_column(ForeignKey("uat_sessions.id", ondelete="CASCADE"))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ReleaseApproval(Base):
    __tablename__ = "release_approvals"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'approved', 'rejected', 'canceled')", name="ck_release_approval_status"),
        Index("ix_release_approvals_project_status_due", "project_id", "status", "due_at"),
        Index("ix_release_approvals_project_release", "project_id", "release_reference"),
        Index(
            "uq_release_approval_pending_assignment",
            "project_id", text("lower(release_reference)"), text("lower(gate_name)"), "approver_user_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    release_reference: Mapped[str] = mapped_column(String(180))
    gate_name: Mapped[str] = mapped_column(String(160))
    approver_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    requested_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    request_note: Mapped[str] = mapped_column(Text, default="")
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    decision_comment: Mapped[str] = mapped_column(Text, default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The sole active workspace member approved their own request; there was no independent reviewer.
    self_approval_single_owner: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text('false'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class ReleaseDecision(Base):
    __tablename__ = "release_decisions"
    __table_args__ = (
        CheckConstraint("decision IN ('go', 'no_go', 'hold')", name="ck_release_decision_value"),
        Index("ix_release_decisions_project_recorded", "project_id", "decided_at"),
        Index("ix_release_decisions_workspace_recorded", "workspace_id", "decided_at"),
        Index("ix_release_decisions_project_release", "project_id", "release_reference"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    release_reference: Mapped[str] = mapped_column(String(180))
    decision: Mapped[str] = mapped_column(String(12))
    rationale: Mapped[str] = mapped_column(Text)
    recorded_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    # A GO that rests on at least one single-owner self-approval.
    single_owner_self_approval: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text('false'))


class ReleaseRollbackPlan(Base):
    __tablename__ = "release_rollback_plans"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'retired')", name="ck_release_rollback_plan_status"),
        CheckConstraint(
            "(rollback_reference IS NULL AND automation_provider IS NULL AND automation_operation IS NULL) OR "
            "(rollback_reference IS NOT NULL AND length(trim(rollback_reference)) > 0 "
            "AND automation_provider IN ('github', 'gitlab') "
            "AND automation_operation IS NOT NULL AND length(trim(automation_operation)) > 0)",
            name="ck_release_rollback_plan_telemetry_config",
        ),
        Index("ix_release_rollback_plans_project_status", "project_id", "status", "updated_at"),
        Index(
            "uq_release_rollback_plan_project_release_target",
            "project_id", text("lower(release_reference)"), text("lower(target_environment)"),
            unique=True,
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    release_reference: Mapped[str] = mapped_column(String(180))
    target_environment: Mapped[str] = mapped_column(String(120))
    rollback_reference: Mapped[str | None] = mapped_column(String(180))
    automation_provider: Mapped[str | None] = mapped_column(String(16))
    automation_operation: Mapped[str | None] = mapped_column(String(255))
    trigger_criteria: Mapped[str] = mapped_column(Text)
    procedure_steps: Mapped[list] = mapped_column(JSON, default=list)
    success_criteria: Mapped[str] = mapped_column(Text)
    plan_fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    updated_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, index=True)


class ReleaseRollbackExercise(Base):
    __tablename__ = "release_rollback_exercises"
    __table_args__ = (
        CheckConstraint("outcome IN ('passed', 'failed', 'blocked')", name="ck_release_rollback_exercise_outcome"),
        CheckConstraint("verification_status IN ('pending', 'verified', 'rejected')", name="ck_release_rollback_exercise_verification"),
        Index("ix_release_rollback_exercises_plan_tested", "plan_id", "tested_at"),
        Index("ix_release_rollback_exercises_project_tested", "project_id", "tested_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("release_rollback_plans.id", ondelete="CASCADE"), index=True)
    plan_fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    outcome: Mapped[str] = mapped_column(String(16))
    summary: Mapped[str] = mapped_column(Text)
    tested_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    tested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    verification_status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    verified_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verification_note: Mapped[str] = mapped_column(Text, default="")


class Conflict(Base):
    __tablename__ = "conflicts"
    __table_args__ = (Index("ix_conflicts_requirement_status", "requirement_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"), index=True)
    analysis_run_id: Mapped[str | None] = mapped_column(ForeignKey("analysis_runs.id", ondelete="SET NULL"))
    related_requirement_id: Mapped[str | None] = mapped_column(ForeignKey("requirements.id", ondelete="SET NULL"))
    summary: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16), default="medium")
    recommendation: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="open")
    resolution: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIRecommendation(Base):
    """A model-generated suggestion bound to its original RI analysis and source."""
    __tablename__ = 'ai_recommendations'
    __table_args__ = (
        UniqueConstraint('conflict_id', name='uq_ai_recommendation_conflict'),
        CheckConstraint("status IN ('proposed', 'accepted', 'rejected', 'implemented')", name='ck_ai_recommendation_status'),
        CheckConstraint('version > 0', name='ck_ai_recommendation_version'),
        Index('ix_ai_recommendation_scope', 'workspace_id', 'project_id', 'created_at', 'id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    conflict_id: Mapped[str | None] = mapped_column(ForeignKey('conflicts.id', ondelete='SET NULL'), nullable=True)
    analysis_run_id: Mapped[str | None] = mapped_column(ForeignKey('analysis_runs.id', ondelete='SET NULL'), nullable=True)
    requirement_id: Mapped[str | None] = mapped_column(ForeignKey('requirements.id', ondelete='SET NULL'), nullable=True)
    sprint_source: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    suggestion: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default='proposed')
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class AIRecommendationReview(Base):
    """An explicit human decision; implementation is a recorded claim, not a provider write."""
    __tablename__ = 'ai_recommendation_reviews'
    __table_args__ = (
        UniqueConstraint('recommendation_id', 'version', name='uq_ai_recommendation_review_version'),
        UniqueConstraint('project_id', 'request_id', name='uq_ai_recommendation_review_request'),
        CheckConstraint("decision IN ('accepted', 'rejected', 'implemented')", name='ck_ai_recommendation_review_decision'),
        CheckConstraint('version > 1', name='ck_ai_recommendation_review_version'),
        Index('ix_ai_recommendation_review_history', 'recommendation_id', 'version'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    recommendation_id: Mapped[str] = mapped_column(ForeignKey('ai_recommendations.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(16))
    rationale: Mapped[str] = mapped_column(Text)
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    reviewer_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ExecutiveActionWorkflowEvent(Base):
    """Append-only owner/status snapshots bound to current RI evidence."""

    __tablename__ = "executive_action_workflow_events"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('conflict', 'acceptance_criterion')",
            name="ck_exec_action_source_type",
        ),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'blocked', 'done')",
            name="ck_exec_action_status",
        ),
        Index(
            "ix_exec_action_workflow_source",
            "project_id",
            "source_type",
            "source_id",
            "created_at",
        ),
        Index("ix_exec_action_workflow_workspace", "workspace_id"),
        Index("ix_exec_action_workflow_assignee", "assigned_to_user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    source_type: Mapped[str] = mapped_column(String(24))
    source_id: Mapped[str] = mapped_column(String(36))
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    assigned_to_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    assigned_to_name: Mapped[str] = mapped_column(String(160), default="")
    status: Mapped[str] = mapped_column(String(24), default="open")
    changed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    changed_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class TraceabilityLink(Base):
    __tablename__ = "traceability_links"
    __table_args__ = (UniqueConstraint("requirement_id", "acceptance_criterion_id", name="uq_traceability_requirement_ac"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"), index=True)
    acceptance_criterion_id: Mapped[str] = mapped_column(ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), index=True)
    relation_type: Mapped[str] = mapped_column(String(32), default="acceptance_criterion")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_entity_created", "entity_type", "entity_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor_name: Mapped[str] = mapped_column(String(160))
    action: Mapped[str] = mapped_column(String(100))
    entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class RoadmapInitiative(Base):
    __tablename__ = 'roadmap_initiatives'
    __table_args__ = (
        UniqueConstraint('project_id', 'request_id', name='uq_roadmap_initiative_request'),
        CheckConstraint("status IN ('planned', 'active', 'completed', 'cancelled')", name='ck_roadmap_initiative_status'),
        CheckConstraint("priority IN ('critical', 'high', 'medium', 'low')", name='ck_roadmap_initiative_priority'),
        CheckConstraint('target_end >= target_start', name='ck_roadmap_initiative_dates'),
        CheckConstraint('version > 0 AND position >= 0', name='ck_roadmap_initiative_version_position'),
        CheckConstraint("kind IN ('product', 'digital_transformation')", name='ck_roadmap_initiative_kind'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    created_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    owner_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    title: Mapped[str] = mapped_column(String(180))
    strategic_outcome: Mapped[str] = mapped_column(Text)
    outcome_reference: Mapped[str] = mapped_column(String(2000))
    priority: Mapped[str] = mapped_column(String(16))
    position: Mapped[int] = mapped_column(Integer)
    target_start: Mapped[date] = mapped_column(Date)
    target_end: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default='planned')
    kind: Mapped[str] = mapped_column(String(24), default='product', server_default='product')
    outcome_metric: Mapped[str | None] = mapped_column(String(120))
    outcome_unit: Mapped[str | None] = mapped_column(String(24))
    baseline_value: Mapped[float | None] = mapped_column(Float)
    target_value: Mapped[float | None] = mapped_column(Float)
    actual_value: Mapped[float | None] = mapped_column(Float)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class StakeholderSignoff(Base):
    __tablename__ = 'stakeholder_signoffs'
    __table_args__ = (
        UniqueConstraint('requirement_id', 'stakeholder_user_id', name='uq_stakeholder_signoff_requirement_person'),
        CheckConstraint("status IN ('pending', 'approved', 'rejected', 'withdrawn')", name='ck_stakeholder_signoff_status'),
        CheckConstraint('version > 0', name='ck_stakeholder_signoff_version'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey('requirements.id', ondelete='CASCADE'), index=True)
    stakeholder_user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    requested_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    due_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default='pending')
    decision_note: Mapped[str] = mapped_column(Text, default='', server_default='')
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class RoadmapRevision(Base):
    __tablename__ = 'roadmap_revisions'
    __table_args__ = (UniqueConstraint('initiative_id', 'version', name='uq_roadmap_revision_version'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    initiative_id: Mapped[str] = mapped_column(ForeignKey('roadmap_initiatives.id', ondelete='CASCADE'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    changed_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class PlatformCredentialConfig(Base):
    """Encrypted EngOS-wide provider configuration; never workspace scoped."""

    __tablename__ = "platform_credential_configs"

    group_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    encrypted_values: Mapped[str] = mapped_column(Text)
    updated_by: Mapped[str] = mapped_column(String(255))
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class ReleaseReview(Base):
    """Append-only user observations; retained when connector-owned imports are cleared."""
    __tablename__ = "release_reviews"
    __table_args__ = (
        UniqueConstraint("project_id", "request_id", name="uq_release_review_request"),
        CheckConstraint("outcome IN ('no_follow_up', 'follow_up')", name="ck_release_review_outcome"),
        CheckConstraint("window_end > window_start", name="ck_release_review_window"),
        Index("ix_release_reviews_scope_created", "project_id", "created_at", "id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    request_id: Mapped[str] = mapped_column(String(36))
    source_record_id: Mapped[str] = mapped_column(String(36))
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    release_snapshot: Mapped[dict] = mapped_column(JSON)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(String(16))
    summary: Mapped[str] = mapped_column(Text)
    follow_up: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class EvidenceReportSchedule(Base):
    __tablename__ = "evidence_report_schedules"
    __table_args__ = (
        UniqueConstraint('workspace_id', 'request_id', name='uq_report_schedule_request'),
        CheckConstraint("status IN ('active', 'paused')", name='ck_report_schedule_status'),
        CheckConstraint("cadence IN ('daily', 'weekly')", name='ck_report_schedule_cadence'),
        CheckConstraint('version > 0', name='ck_report_schedule_version'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    created_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    title: Mapped[str] = mapped_column(String(180))
    note: Mapped[str] = mapped_column(Text, default='')
    cadence: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default='active')
    version: Mapped[int] = mapped_column(Integer, default=1)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    retry_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class EvidenceReport(Base):
    """Immutable, scoped observations; never an approval or generated prediction."""
    __tablename__ = "evidence_reports"
    __table_args__ = (
        UniqueConstraint('workspace_id', 'request_id', name='uq_evidence_report_request'),
        UniqueConstraint('schedule_id', 'scheduled_for', name='uq_evidence_report_schedule_slot'),
        Index('ix_evidence_report_scope_created', 'workspace_id', 'project_id', 'created_at', 'id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str | None] = mapped_column(String(36))
    created_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    schedule_id: Mapped[str | None] = mapped_column(ForeignKey('evidence_report_schedules.id', ondelete='SET NULL'))
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    title: Mapped[str] = mapped_column(String(180))
    snapshot: Mapped[dict] = mapped_column(JSON)
    fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ConfidenceRubric(Base):
    __tablename__ = 'confidence_rubrics'
    __table_args__ = (UniqueConstraint('project_id', 'version', name='uq_confidence_rubric_version'), CheckConstraint('version > 0', name='ck_confidence_rubric_version'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(100))
    definition: Mapped[dict] = mapped_column(JSON)
    rationale: Mapped[str] = mapped_column(Text)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    approved_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class ConfidenceEvaluation(Base):
    __tablename__ = 'confidence_evaluations'
    __table_args__ = (UniqueConstraint('project_id', 'request_id', name='uq_confidence_evaluation_request'), Index('ix_confidence_evaluation_history', 'project_id', 'created_at', 'id'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    rubric_id: Mapped[str] = mapped_column(ForeignKey('confidence_rubrics.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    recorded_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class HandoffReview(Base):
    """An assigned review of a provider-item snapshot; never a gate bypass or provider write."""
    __tablename__ = 'handoff_reviews'
    __table_args__ = (
        UniqueConstraint('project_id', 'request_id', name='uq_handoff_review_request'),
        UniqueConstraint('project_id', 'open_key', name='uq_handoff_review_open'),
        CheckConstraint("status IN ('pending','paused','accepted','returned','cancelled')", name='ck_handoff_review_status'),
        CheckConstraint('version > 0', name='ck_handoff_review_version'),
        CheckConstraint('requested_by <> reviewer_id', name='ck_handoff_review_independence'),
        Index('ix_handoff_review_scope_created', 'workspace_id', 'project_id', 'created_at', 'id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    requested_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    source_record_id: Mapped[str | None] = mapped_column(ForeignKey('source_records.id', ondelete='SET NULL'))
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default='pending')
    open_key: Mapped[str | None] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class HandoffReviewEvent(Base):
    __tablename__ = 'handoff_review_events'
    __table_args__ = (UniqueConstraint('review_id', 'version', name='uq_handoff_review_event_version'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    review_id: Mapped[str] = mapped_column(ForeignKey('handoff_reviews.id', ondelete='CASCADE'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    actor_name: Mapped[str] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class PolicyException(Base):
    """Recorded exception decisions never override release-gate evaluation."""
    __tablename__ = "policy_exceptions"
    __table_args__ = (
        UniqueConstraint("project_id", "request_id", name="uq_policy_exception_request"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected', 'revoked')", name="ck_policy_exception_status"),
        CheckConstraint("expires_at > created_at", name="ck_policy_exception_expiry"),
        CheckConstraint("requested_by <> approver_id", name="ck_policy_exception_requester_independence"),
        CheckConstraint("owner_id <> approver_id", name="ck_policy_exception_owner_independence"),
        Index("ix_policy_exceptions_scope_created", "project_id", "created_at", "id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    requested_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approver_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    policy_fingerprint: Mapped[str] = mapped_column(String(64))
    policy_snapshot: Mapped[dict] = mapped_column(JSON)
    release_reference: Mapped[str | None] = mapped_column(String(180))
    rationale: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    decision_note: Mapped[str] = mapped_column(Text, default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revocation_note: Mapped[str] = mapped_column(Text, default="")
    revoked_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class GateOverridePolicy(Base):
    __tablename__ = 'gate_override_policies'
    __table_args__ = (UniqueConstraint('project_id', 'version', name='uq_gate_override_policy_version'),
        CheckConstraint('version > 0', name='ck_gate_override_policy_version'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(100))
    definition: Mapped[dict] = mapped_column(JSON)
    gates_snapshot: Mapped[list] = mapped_column(JSON)
    gate_policy_fingerprint: Mapped[str] = mapped_column(String(64))
    rationale: Mapped[str] = mapped_column(Text)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    approved_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class GateOverride(Base):
    __tablename__ = 'gate_overrides'
    __table_args__ = (
        UniqueConstraint('project_id', 'request_id', name='uq_gate_override_request'),
        UniqueConstraint('project_id', 'open_key', name='uq_gate_override_open'),
        CheckConstraint("status IN ('pending','approved','rejected','revoked','cancelled')", name='ck_gate_override_status'),
        CheckConstraint('version > 0', name='ck_gate_override_version'),
        CheckConstraint('expires_at > created_at', name='ck_gate_override_expiry'),
        CheckConstraint('requested_by <> reviewer_id', name='ck_gate_override_independence'),
        Index('ix_gate_override_history', 'workspace_id', 'project_id', 'created_at', 'id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey('gate_override_policies.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    requested_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    gate_fingerprint: Mapped[str] = mapped_column(String(64))
    rule_fingerprint: Mapped[str] = mapped_column(String(64))
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    release_reference: Mapped[str] = mapped_column(String(180))
    target_environment: Mapped[str] = mapped_column(String(120))
    rationale: Mapped[str] = mapped_column(Text)
    compensating_controls: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default='pending')
    version: Mapped[int] = mapped_column(Integer, default=1)
    open_key: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class GateOverrideEvent(Base):
    __tablename__ = 'gate_override_events'
    __table_args__ = (UniqueConstraint('override_id', 'version', name='uq_gate_override_event_version'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    override_id: Mapped[str] = mapped_column(ForeignKey('gate_overrides.id', ondelete='CASCADE'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    actor_name: Mapped[str] = mapped_column(String(160))
    action: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class RiskAssessmentPolicyRecord(Base):
    """An explicitly approved project policy; old versions remain available to reviews."""
    __tablename__ = 'risk_assessment_policies'
    __table_args__ = (
        UniqueConstraint('project_id', 'domain', 'version', name='uq_risk_assessment_policy_domain_version'),
        CheckConstraint("domain IN ('general', 'strategic')", name='ck_risk_assessment_policy_domain'),
        CheckConstraint('version > 0', name='ck_risk_assessment_policy_version'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    domain: Mapped[str] = mapped_column(String(16), default='general', server_default='general')
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(100))
    definition: Mapped[dict] = mapped_column(JSON)
    rationale: Mapped[str] = mapped_column(Text)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    approved_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class RiskAssessmentItem(Base):
    """A saved, owned project risk; a source link does not copy connector data."""
    __tablename__ = 'risk_assessment_items'
    __table_args__ = (
        UniqueConstraint('project_id', 'request_id', name='uq_risk_assessment_item_request'),
        CheckConstraint("domain IN ('general', 'strategic')", name='ck_risk_assessment_item_domain'),
        CheckConstraint("status IN ('open', 'closed')", name='ck_risk_assessment_item_status'),
        CheckConstraint('version > 0', name='ck_risk_assessment_item_version'),
        Index('ix_risk_assessment_item_scope', 'workspace_id', 'project_id', 'created_at', 'id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    domain: Mapped[str] = mapped_column(String(16), default='general', server_default='general')
    request_id: Mapped[str] = mapped_column(String(36))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text)
    owner_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    source_record_id: Mapped[str | None] = mapped_column(ForeignKey('source_records.id', ondelete='SET NULL'))
    created_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    status: Mapped[str] = mapped_column(String(16), default='open')
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class RiskAssessmentReview(Base):
    """An immutable review made under a specific policy and owner assignment."""
    __tablename__ = 'risk_assessment_reviews'
    __table_args__ = (
        UniqueConstraint('project_id', 'request_id', name='uq_risk_assessment_review_request'),
        UniqueConstraint('risk_id', 'version', name='uq_risk_assessment_review_version'),
        CheckConstraint('version > 0', name='ck_risk_assessment_review_version'),
        CheckConstraint('impact >= 1 AND impact <= 5 AND likelihood >= 1 AND likelihood <= 5', name='ck_risk_assessment_review_levels'),
        CheckConstraint('score = impact * likelihood', name='ck_risk_assessment_review_score'),
        CheckConstraint("band IN ('low', 'medium', 'high')", name='ck_risk_assessment_review_band'),
        CheckConstraint('due_at >= created_at', name='ck_risk_assessment_review_due'),
        Index('ix_risk_assessment_review_history', 'risk_id', 'created_at', 'id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    risk_id: Mapped[str] = mapped_column(ForeignKey('risk_assessment_items.id', ondelete='CASCADE'), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey('risk_assessment_policies.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer)
    owner_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    owner_name: Mapped[str] = mapped_column(String(160))
    source_record_id: Mapped[str | None] = mapped_column(ForeignKey('source_records.id', ondelete='SET NULL'))
    source_was_linked: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    reviewed_by_name: Mapped[str] = mapped_column(String(160))
    impact: Mapped[int] = mapped_column(Integer)
    likelihood: Mapped[int] = mapped_column(Integer)
    score: Mapped[int] = mapped_column(Integer)
    band: Mapped[str] = mapped_column(String(16))
    rationale: Mapped[str] = mapped_column(Text)
    mitigation_plan: Mapped[str] = mapped_column(Text)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class QualityScorePolicyRecord(Base):
    __tablename__ = 'quality_score_policies'
    __table_args__ = (UniqueConstraint('project_id', 'version', name='uq_quality_score_policy_version'),
                      CheckConstraint('version > 0', name='ck_quality_score_policy_version'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(100))
    rationale: Mapped[str] = mapped_column(Text)
    definition: Mapped[dict] = mapped_column(JSON)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    approved_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class CIPolicyRecord(Base):
    __tablename__ = 'ci_policies'
    __table_args__ = (UniqueConstraint('project_id', 'version', name='uq_ci_policy_version'),
                      CheckConstraint('version > 0', name='ck_ci_policy_version'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(100))
    rationale: Mapped[str] = mapped_column(Text)
    definition: Mapped[dict] = mapped_column(JSON)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    approved_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class AutomationBaseline(Base):
    __tablename__ = 'automation_baselines'
    __table_args__ = (UniqueConstraint('project_id', 'version', name='uq_automation_baseline_version'),
                      CheckConstraint('version > 0', name='ck_automation_baseline_version'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    rationale: Mapped[str] = mapped_column(Text)
    definition: Mapped[dict] = mapped_column(JSON)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    approved_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class QualityScoreEvaluation(Base):
    __tablename__ = 'quality_score_evaluations'
    __table_args__ = (UniqueConstraint('project_id', 'request_id', name='uq_quality_score_evaluation_request'),
                      Index('ix_quality_score_evaluation_history', 'project_id', 'created_at', 'id'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey('quality_score_policies.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    recorded_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class RiskMitigationOutcome(Base):
    """A person's dated mitigation and observed outcome linked to two saved reviews."""
    __tablename__ = 'risk_mitigation_outcomes'
    __table_args__ = (
        UniqueConstraint('project_id', 'request_id', name='uq_risk_mitigation_request'),
        UniqueConstraint('risk_id', 'after_review_id', name='uq_risk_mitigation_after_review'),
        Index('ix_risk_mitigation_history', 'project_id', 'created_at', 'id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True)
    risk_id: Mapped[str] = mapped_column(ForeignKey('risk_assessment_items.id', ondelete='CASCADE'), index=True)
    before_review_id: Mapped[str] = mapped_column(ForeignKey('risk_assessment_reviews.id', ondelete='CASCADE'))
    after_review_id: Mapped[str] = mapped_column(ForeignKey('risk_assessment_reviews.id', ondelete='CASCADE'))
    source_record_id: Mapped[str | None] = mapped_column(ForeignKey('source_records.id', ondelete='SET NULL'))
    request_id: Mapped[str] = mapped_column(String(36))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(Text)
    action_completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(Text)
    outcome_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_by: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    recorded_by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
