"""Create the EngOS requirements intelligence schema."""

from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # Freeze this revision: importing current ORM metadata creates later tables too.
    for statement in INITIAL_DDL:
        op.execute(statement)


def downgrade() -> None:
    for table in ("traceability_links", "conflicts", "acceptance_criteria", "analysis_runs",
                  "ri_chat_messages", "ri_sessions", "requirements", "audit_events", "projects",
                  "workspace_memberships", "workspaces", "users"):
        op.drop_table(table)


INITIAL_DDL = (
    'CREATE TABLE users (id VARCHAR(36) PRIMARY KEY, subject VARCHAR(255) NOT NULL, email VARCHAR(320), display_name VARCHAR(160) NOT NULL, role VARCHAR(64) NOT NULL, is_active BOOLEAN NOT NULL, created_at TIMESTAMP WITH TIME ZONE NOT NULL)',
    'CREATE UNIQUE INDEX ix_users_subject ON users (subject)',
    'CREATE TABLE workspaces (id VARCHAR(36) PRIMARY KEY, name VARCHAR(160) NOT NULL UNIQUE, slug VARCHAR(180) NOT NULL, created_at TIMESTAMP WITH TIME ZONE NOT NULL)',
    'CREATE UNIQUE INDEX ix_workspaces_slug ON workspaces (slug)',
    'CREATE TABLE workspace_memberships (id VARCHAR(36) PRIMARY KEY, workspace_id VARCHAR(36) NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE, user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE, role VARCHAR(64) NOT NULL, created_at TIMESTAMP WITH TIME ZONE NOT NULL, CONSTRAINT uq_workspace_membership UNIQUE (workspace_id, user_id))',
    'CREATE INDEX ix_workspace_memberships_workspace_id ON workspace_memberships (workspace_id)',
    'CREATE INDEX ix_workspace_memberships_user_id ON workspace_memberships (user_id)',
    'CREATE TABLE projects (id VARCHAR(36) PRIMARY KEY, workspace_id VARCHAR(36) NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE, name VARCHAR(180) NOT NULL, slug VARCHAR(200) NOT NULL, description TEXT, created_at TIMESTAMP WITH TIME ZONE NOT NULL, CONSTRAINT uq_project_workspace_slug UNIQUE (workspace_id, slug))',
    'CREATE INDEX ix_projects_workspace_id ON projects (workspace_id)',
    'CREATE TABLE audit_events (id VARCHAR(36) PRIMARY KEY, actor_user_id VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL, actor_name VARCHAR(160) NOT NULL, action VARCHAR(100) NOT NULL, entity_type VARCHAR(80) NOT NULL, entity_id VARCHAR(36) NOT NULL, details JSON NOT NULL, created_at TIMESTAMP WITH TIME ZONE NOT NULL)',
    'CREATE INDEX ix_audit_entity_created ON audit_events (entity_type, entity_id, created_at)',
    'CREATE INDEX ix_audit_events_entity_id ON audit_events (entity_id)',
    'CREATE TABLE requirements (id VARCHAR(36) PRIMARY KEY, workspace_id VARCHAR(36) NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE, project_id VARCHAR(36) NOT NULL REFERENCES projects(id) ON DELETE CASCADE, external_key VARCHAR(80), title VARCHAR(300) NOT NULL, description TEXT NOT NULL, status VARCHAR(32) NOT NULL, created_by VARCHAR(36) NOT NULL REFERENCES users(id), embedding VECTOR(1536), created_at TIMESTAMP WITH TIME ZONE NOT NULL, updated_at TIMESTAMP WITH TIME ZONE NOT NULL)',
    'CREATE INDEX ix_requirements_project_status ON requirements (project_id, status)',
    'CREATE INDEX ix_requirements_project_id ON requirements (project_id)',
    'CREATE INDEX ix_requirements_external_key ON requirements (external_key)',
    'CREATE INDEX ix_requirements_workspace_id ON requirements (workspace_id)',
    'CREATE TABLE ri_sessions (id VARCHAR(36) PRIMARY KEY, workspace_id VARCHAR(36) NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE, project_id VARCHAR(36) NOT NULL REFERENCES projects(id) ON DELETE CASCADE, requirement_id VARCHAR(36) NOT NULL UNIQUE REFERENCES requirements(id) ON DELETE CASCADE, created_by VARCHAR(36) NOT NULL REFERENCES users(id), title VARCHAR(300) NOT NULL, status VARCHAR(32) NOT NULL, created_at TIMESTAMP WITH TIME ZONE NOT NULL, updated_at TIMESTAMP WITH TIME ZONE NOT NULL)',
    'CREATE INDEX ix_ri_sessions_workspace_id ON ri_sessions (workspace_id)',
    'CREATE INDEX ix_ri_sessions_project_updated ON ri_sessions (project_id, updated_at)',
    'CREATE INDEX ix_ri_sessions_project_id ON ri_sessions (project_id)',
    'CREATE TABLE ri_chat_messages (id VARCHAR(36) PRIMARY KEY, session_id VARCHAR(36) NOT NULL REFERENCES ri_sessions(id) ON DELETE CASCADE, role VARCHAR(16) NOT NULL, content TEXT NOT NULL, created_at TIMESTAMP WITH TIME ZONE NOT NULL)',
    'CREATE INDEX ix_ri_chat_session_created ON ri_chat_messages (session_id, created_at)',
    'CREATE INDEX ix_ri_chat_messages_session_id ON ri_chat_messages (session_id)',
    'CREATE TABLE analysis_runs (id VARCHAR(36) PRIMARY KEY, session_id VARCHAR(36) NOT NULL REFERENCES ri_sessions(id) ON DELETE CASCADE, requirement_id VARCHAR(36) NOT NULL REFERENCES requirements(id) ON DELETE CASCADE, status VARCHAR(24) NOT NULL, result JSON, error_message TEXT, created_at TIMESTAMP WITH TIME ZONE NOT NULL, completed_at TIMESTAMP WITH TIME ZONE)',
    'CREATE INDEX ix_analysis_session_created ON analysis_runs (session_id, created_at)',
    'CREATE INDEX ix_analysis_runs_requirement_id ON analysis_runs (requirement_id)',
    'CREATE INDEX ix_analysis_runs_session_id ON analysis_runs (session_id)',
    'CREATE TABLE acceptance_criteria (id VARCHAR(36) PRIMARY KEY, requirement_id VARCHAR(36) NOT NULL REFERENCES requirements(id) ON DELETE CASCADE, analysis_run_id VARCHAR(36) REFERENCES analysis_runs(id) ON DELETE SET NULL, text TEXT NOT NULL, status VARCHAR(24) NOT NULL, priority VARCHAR(16) NOT NULL, created_at TIMESTAMP WITH TIME ZONE NOT NULL, approved_at TIMESTAMP WITH TIME ZONE)',
    'CREATE INDEX ix_acceptance_requirement_status ON acceptance_criteria (requirement_id, status)',
    'CREATE INDEX ix_acceptance_criteria_requirement_id ON acceptance_criteria (requirement_id)',
    'CREATE TABLE conflicts (id VARCHAR(36) PRIMARY KEY, requirement_id VARCHAR(36) NOT NULL REFERENCES requirements(id) ON DELETE CASCADE, analysis_run_id VARCHAR(36) REFERENCES analysis_runs(id) ON DELETE SET NULL, related_requirement_id VARCHAR(36) REFERENCES requirements(id) ON DELETE SET NULL, summary TEXT NOT NULL, severity VARCHAR(16) NOT NULL, recommendation TEXT NOT NULL, status VARCHAR(24) NOT NULL, resolution TEXT, created_at TIMESTAMP WITH TIME ZONE NOT NULL, resolved_at TIMESTAMP WITH TIME ZONE)',
    'CREATE INDEX ix_conflicts_requirement_status ON conflicts (requirement_id, status)',
    'CREATE INDEX ix_conflicts_requirement_id ON conflicts (requirement_id)',
    'CREATE TABLE traceability_links (id VARCHAR(36) PRIMARY KEY, requirement_id VARCHAR(36) NOT NULL REFERENCES requirements(id) ON DELETE CASCADE, acceptance_criterion_id VARCHAR(36) NOT NULL REFERENCES acceptance_criteria(id) ON DELETE CASCADE, relation_type VARCHAR(32) NOT NULL, created_at TIMESTAMP WITH TIME ZONE NOT NULL, CONSTRAINT uq_traceability_requirement_ac UNIQUE (requirement_id, acceptance_criterion_id))',
    'CREATE INDEX ix_traceability_links_requirement_id ON traceability_links (requirement_id)',
    'CREATE INDEX ix_traceability_links_acceptance_criterion_id ON traceability_links (acceptance_criterion_id)',
)
