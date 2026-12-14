-- SYNAX Social Studio — Multi-Platform OAuth & Studio Expansion (Phase 2)
-- Adds Facebook, X (Twitter), LinkedIn alongside Instagram, YouTube, TikTok,
-- plus encrypted platform OAuth app configs and PKCE OAuth state tracking.

PRAGMA foreign_keys = OFF;

CREATE TABLE social_accounts_new (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    platform TEXT NOT NULL CHECK(platform IN ('instagram', 'facebook', 'tiktok', 'youtube', 'x', 'linkedin')),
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
INSERT INTO social_accounts_new SELECT * FROM social_accounts;
DROP TABLE social_accounts;
ALTER TABLE social_accounts_new RENAME TO social_accounts;
CREATE INDEX IF NOT EXISTS idx_social_accounts_ws ON social_accounts(workspace_id, platform);

CREATE TABLE oauth_connections_new (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    social_account_id TEXT NOT NULL REFERENCES social_accounts(id) ON DELETE CASCADE,
    login_flow TEXT NOT NULL CHECK(login_flow IN (
        'instagram_login', 'facebook_login', 'unified_login',
        'google_oauth', 'tiktok_oauth', 'x_oauth2', 'linkedin_oauth2'
    )),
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
INSERT INTO oauth_connections_new SELECT * FROM oauth_connections;
DROP TABLE oauth_connections;
ALTER TABLE oauth_connections_new RENAME TO oauth_connections;

CREATE TABLE post_variants_new (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    content_item_id TEXT NOT NULL REFERENCES content_items(id) ON DELETE CASCADE,
    platform TEXT NOT NULL CHECK(platform IN ('instagram', 'facebook', 'tiktok', 'youtube', 'x', 'linkedin')),
    kind TEXT NOT NULL CHECK(kind IN ('photo', 'carousel', 'reel', 'story', 'short', 'video', 'text', 'thread', 'article')),
    caption TEXT NOT NULL DEFAULT '',
    platform_metadata_json TEXT NOT NULL DEFAULT '{}',
    media_order_json TEXT NOT NULL DEFAULT '[]',
    version INTEGER NOT NULL DEFAULT 1,
    content_sha256 TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
INSERT INTO post_variants_new SELECT * FROM post_variants;
DROP TABLE post_variants;
ALTER TABLE post_variants_new RENAME TO post_variants;

CREATE TABLE IF NOT EXISTS platform_app_configs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    platform TEXT NOT NULL CHECK(platform IN ('instagram', 'facebook', 'tiktok', 'youtube', 'x', 'linkedin')),
    client_id TEXT NOT NULL DEFAULT '',
    client_secret_enc TEXT NOT NULL DEFAULT '',
    key_version TEXT NOT NULL DEFAULT 'v1',
    redirect_uri TEXT NOT NULL DEFAULT '',
    extra_json TEXT NOT NULL DEFAULT '{}',
    updated_at REAL NOT NULL,
    UNIQUE(workspace_id, platform)
);

CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    login_flow TEXT NOT NULL,
    handle_hint TEXT NOT NULL DEFAULT '',
    pkce_verifier TEXT NOT NULL DEFAULT '',
    expires_at REAL NOT NULL,
    created_at REAL NOT NULL
);

PRAGMA foreign_keys = ON;
