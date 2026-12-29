-- Screen Time Friends & Cloud Sync Schema (Cloudflare D1)

CREATE TABLE IF NOT EXISTS users (
  friend_id TEXT PRIMARY KEY,
  token_hash TEXT NOT NULL,
  display_name TEXT NOT NULL DEFAULT 'User',
  avatar TEXT NOT NULL DEFAULT '🚀',
  status_text TEXT NOT NULL DEFAULT '',
  show_live_app INTEGER NOT NULL DEFAULT 1,
  invisible_mode INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  last_seen_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS friendships (
  user_a TEXT NOT NULL,
  user_b TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  requested_by TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  PRIMARY KEY (user_a, user_b)
);

CREATE INDEX IF NOT EXISTS idx_friendships_user_b ON friendships(user_b, status);

CREATE TABLE IF NOT EXISTS snapshots (
  friend_id TEXT PRIMARY KEY,
  today_date TEXT NOT NULL DEFAULT '',
  today_total_seconds INTEGER NOT NULL DEFAULT 0,
  week_total_seconds INTEGER NOT NULL DEFAULT 0,
  focus_score INTEGER NOT NULL DEFAULT 0,
  streak_days INTEGER NOT NULL DEFAULT 0,
  live_status TEXT NOT NULL DEFAULT 'offline',
  live_app_name TEXT NOT NULL DEFAULT '',
  top_apps_json TEXT NOT NULL DEFAULT '[]',
  top_sites_json TEXT NOT NULL DEFAULT '[]',
  categories_json TEXT NOT NULL DEFAULT '[]',
  week_days_json TEXT NOT NULL DEFAULT '[]',
  updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS nudges (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  from_id TEXT NOT NULL,
  to_id TEXT NOT NULL,
  emoji TEXT NOT NULL DEFAULT '👋',
  message TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL,
  is_read INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_nudges_to_unread ON nudges(to_id, is_read, created_at);

CREATE TABLE IF NOT EXISTS app_releases (
  version TEXT PRIMARY KEY,
  notes TEXT NOT NULL DEFAULT '',
  filename TEXT NOT NULL,
  size_bytes INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  chunk_count INTEGER NOT NULL,
  is_mandatory INTEGER NOT NULL DEFAULT 0,
  published_at INTEGER NOT NULL
);
