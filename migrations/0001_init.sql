-- SYNAX Social Studio — Phase 1 Schema (SQLite WAL & PostgreSQL compatible types)
-- All business tables enforce workspace_id isolation.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    plan_tier TEXT NOT NULL DEFAULT 'personal',
    default_timezone TEXT NOT NULL DEFAULT 'Europe/Istanbul',
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS memberships (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('owner', 'editor', 'approver', 'viewer')),
    scopes_json TEXT NOT NULL DEFAULT '[]',
    created_at REAL NOT NULL,
    UNIQUE(workspace_id, user_id)
);

CREATE TABLE IF NOT EXISTS social_accounts (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    platform TEXT NOT NULL CHECK(platform IN ('instagram', 'youtube', 'tiktok')),
    external_account_id TEXT NOT NULL DEFAULT '',
    handle TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    account_type TEXT NOT NULL DEFAULT 'professional',
    active_provider TEXT NOT NULL DEFAULT 'meta_instagram',
    capabilities_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'disconnected',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_social_accounts_ws ON social_accounts(workspace_id, platform);

CREATE TABLE IF NOT EXISTS oauth_connections (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    social_account_id TEXT NOT NULL REFERENCES social_accounts(id) ON DELETE CASCADE,
    login_flow TEXT NOT NULL CHECK(login_flow IN ('instagram_login', 'facebook_login', 'unified_login', 'google_oauth', 'tiktok_oauth')),
    graph_host TEXT NOT NULL DEFAULT 'graph.instagram.com',
    scopes_granted TEXT NOT NULL DEFAULT '',
    access_token_enc TEXT NOT NULL,
    refresh_token_enc TEXT NOT NULL DEFAULT '',
    key_version TEXT NOT NULL DEFAULT 'v1',
    expires_at REAL,
    health_status TEXT NOT NULL DEFAULT 'healthy' CHECK(health_status IN ('healthy', 'expiring', 'revoked', 'error')),
    last_checked_at REAL,
    revoked_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS media_assets (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    storage_key TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    detected_magic_type TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    width INTEGER DEFAULT 0,
    height INTEGER DEFAULT 0,
    duration_ms INTEGER DEFAULT 0,
    sha256 TEXT NOT NULL,
    derived_variants_json TEXT NOT NULL DEFAULT '{}',
    attribution_license TEXT NOT NULL DEFAULT '',
    source_url_hash TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    UNIQUE(workspace_id, sha256)
);

CREATE TABLE IF NOT EXISTS content_items (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT '',
    topic_tags TEXT NOT NULL DEFAULT '[]',
    clinical_review_note TEXT NOT NULL DEFAULT '',
    source_system TEXT NOT NULL DEFAULT 'manual',
    source_external_key TEXT,
    source_ownership_status TEXT NOT NULL DEFAULT 'native'
        CHECK(source_ownership_status IN ('native', 'external_active', 'external_cleared', 'external_published')),
    created_by_user_id TEXT REFERENCES users(id),
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE(workspace_id, source_external_key)
);

CREATE TABLE IF NOT EXISTS post_variants (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    content_item_id TEXT NOT NULL REFERENCES content_items(id) ON DELETE CASCADE,
    platform TEXT NOT NULL CHECK(platform IN ('instagram', 'youtube', 'tiktok')),
    kind TEXT NOT NULL CHECK(kind IN ('photo', 'carousel', 'reel', 'story', 'short', 'video')),
    caption TEXT NOT NULL DEFAULT '',
    platform_metadata_json TEXT NOT NULL DEFAULT '{}',
    media_order_json TEXT NOT NULL DEFAULT '[]',
    version INTEGER NOT NULL DEFAULT 1,
    content_sha256 TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    post_variant_id TEXT NOT NULL REFERENCES post_variants(id) ON DELETE CASCADE,
    approved_version INTEGER NOT NULL,
    approved_content_sha256 TEXT NOT NULL,
    approved_social_account_id TEXT NOT NULL REFERENCES social_accounts(id),
    approved_scheduled_at_utc REAL NOT NULL,
    approved_by_user_id TEXT NOT NULL REFERENCES users(id),
    decision TEXT NOT NULL CHECK(decision IN ('approved', 'revoked')),
    note TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS scheduled_publications (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    post_variant_id TEXT NOT NULL REFERENCES post_variants(id) ON DELETE CASCADE,
    social_account_id TEXT NOT NULL REFERENCES social_accounts(id),
    approval_id TEXT REFERENCES approvals(id),
    approved_content_sha256 TEXT NOT NULL DEFAULT '',
    scheduled_at_utc REAL NOT NULL,
    scheduled_timezone TEXT NOT NULL DEFAULT 'Europe/Istanbul',
    state TEXT NOT NULL DEFAULT 'draft' CHECK(state IN (
        'external_active', 'draft', 'awaiting_approval', 'scheduled',
        'preparing', 'publishing', 'published', 'failed',
        'uncertain', 'needs_user_action', 'cancelled'
    )),
    idempotency_key TEXT NOT NULL,
    lease_owner TEXT,
    lease_expires_at REAL,
    fencing_token INTEGER NOT NULL DEFAULT 0,
    cancel_requested_at REAL,
    remote_post_id TEXT,
    remote_permalink TEXT,
    last_error_code TEXT,
    last_error_message TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE(workspace_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS idx_sched_due ON scheduled_publications(state, scheduled_at_utc);
CREATE INDEX IF NOT EXISTS idx_sched_ws ON scheduled_publications(workspace_id, state);

CREATE TABLE IF NOT EXISTS delivery_attempts (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    scheduled_publication_id TEXT NOT NULL REFERENCES scheduled_publications(id) ON DELETE CASCADE,
    attempt_no INTEGER NOT NULL,
    worker_id TEXT NOT NULL,
    fencing_token INTEGER NOT NULL,
    started_at REAL NOT NULL,
    finished_at REAL,
    outcome TEXT NOT NULL DEFAULT 'running' CHECK(outcome IN ('running', 'succeeded', 'rejected', 'uncertain', 'aborted', 'needs_user_action')),
    http_status INTEGER,
    error_class TEXT,
    error_summary TEXT
);

CREATE TABLE IF NOT EXISTS provider_checkpoints (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    delivery_attempt_id TEXT NOT NULL REFERENCES delivery_attempts(id) ON DELETE CASCADE,
    scheduled_publication_id TEXT NOT NULL REFERENCES scheduled_publications(id) ON DELETE CASCADE,
    checkpoint_type TEXT NOT NULL,
    external_ref TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics_snapshots (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    social_account_id TEXT NOT NULL REFERENCES social_accounts(id) ON DELETE CASCADE,
    scheduled_publication_id TEXT REFERENCES scheduled_publications(id),
    metric_scope TEXT NOT NULL CHECK(metric_scope IN ('account', 'post')),
    window_start REAL NOT NULL,
    window_end REAL NOT NULL,
    metrics_json TEXT NOT NULL,
    metric_definition_version TEXT NOT NULL DEFAULT 'v1',
    captured_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    actor_type TEXT NOT NULL CHECK(actor_type IN ('user', 'worker', 'mcp_client', 'system')),
    actor_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    action TEXT NOT NULL,
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_ws ON audit_events(workspace_id, id DESC);

CREATE TABLE IF NOT EXISTS outbox_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    available_at REAL NOT NULL,
    processed_at REAL,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_outbox_pending ON outbox_events(processed_at, available_at);
