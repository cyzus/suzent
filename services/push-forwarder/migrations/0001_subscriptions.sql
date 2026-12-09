CREATE TABLE subscriptions (
  id TEXT PRIMARY KEY,
  send_hash TEXT NOT NULL UNIQUE,
  phone_hash TEXT NOT NULL UNIQUE,
  platform TEXT NOT NULL CHECK (platform IN ('ios', 'android')),
  env TEXT NOT NULL CHECK (env IN ('sandbox', 'production')),
  app TEXT NOT NULL,
  push_token TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  seen_at INTEGER NOT NULL,
  window_start INTEGER NOT NULL DEFAULT 0,
  window_count INTEGER NOT NULL DEFAULT 0,
  day INTEGER NOT NULL DEFAULT 0,
  day_count INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX subscriptions_seen_at ON subscriptions (seen_at);
