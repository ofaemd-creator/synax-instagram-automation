-- SYNAX Social Studio — Phase 3: Metricool Auto-Pilot + ManyChat Comment-to-DM + SmartLinks

CREATE TABLE IF NOT EXISTS automation_rules (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    social_account_id TEXT NOT NULL REFERENCES social_accounts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    trigger_type TEXT NOT NULL DEFAULT 'comment_keyword' CHECK(trigger_type IN ('comment_keyword', 'dm_keyword', 'story_reply', 'new_follower')),
    keywords_json TEXT NOT NULL DEFAULT '[]',
    match_mode TEXT NOT NULL DEFAULT 'contains' CHECK(match_mode IN ('contains', 'exact', 'any')),
    public_reply_text TEXT NOT NULL DEFAULT '',
    dm_message_text TEXT NOT NULL,
    dm_cta_label TEXT NOT NULL DEFAULT '',
    dm_cta_url TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    trigger_count INTEGER NOT NULL DEFAULT 0,
    last_triggered_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_automation_rules_ws ON automation_rules(workspace_id, social_account_id, is_active);

CREATE TABLE IF NOT EXISTS automation_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    rule_id TEXT REFERENCES automation_rules(id) ON DELETE SET NULL,
    social_account_id TEXT REFERENCES social_accounts(id) ON DELETE SET NULL,
    trigger_type TEXT NOT NULL,
    sender_handle TEXT NOT NULL DEFAULT '',
    incoming_text TEXT NOT NULL DEFAULT '',
    matched_keyword TEXT NOT NULL DEFAULT '',
    action_status TEXT NOT NULL DEFAULT 'simulated',
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_automation_logs_ws ON automation_logs(workspace_id, id DESC);

CREATE TABLE IF NOT EXISTS bio_links (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    handle TEXT NOT NULL,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    theme_color TEXT NOT NULL DEFAULT '#0ea5a4',
    links_json TEXT NOT NULL DEFAULT '[]',
    updated_at REAL NOT NULL,
    UNIQUE(workspace_id, handle)
);
