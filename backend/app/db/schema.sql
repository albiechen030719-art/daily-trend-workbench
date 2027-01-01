CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY, name TEXT NOT NULL,
  platform TEXT NOT NULL CHECK (platform IN ('x','reddit','youtube','hackernews','github','rss')),
  category TEXT NOT NULL CHECK (category IN ('ai','tech','productivity','opensource')),
  enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
  config_json TEXT NOT NULL DEFAULT '{}',
  last_fetched_at TEXT,
  last_status TEXT NOT NULL DEFAULT 'idle' CHECK (last_status IN ('ok','degraded','error','waiting_ingest','idle')),
  last_mode TEXT, last_error TEXT,
  consecutive_failures INTEGER NOT NULL DEFAULT 0,
  item_count_24h INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS topic_clusters (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  day_bucket TEXT NOT NULL, title TEXT NOT NULL, summary_zh TEXT NOT NULL DEFAULT '',
  platforms_json TEXT NOT NULL, platform_count INTEGER NOT NULL, item_count INTEGER NOT NULL,
  cluster_score REAL NOT NULL DEFAULT 0,
  representative_item_id INTEGER REFERENCES trend_items(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trend_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dedup_key TEXT NOT NULL UNIQUE,
  canonical_url TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',
  external_url TEXT NOT NULL DEFAULT '', external_id TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL, title_zh TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '',
  why_trending TEXT NOT NULL DEFAULT '', author TEXT NOT NULL DEFAULT '',
  source_id TEXT NOT NULL REFERENCES sources(id),
  platform TEXT NOT NULL CHECK (platform IN ('x','reddit','youtube','hackernews','github','rss')),
  category TEXT NOT NULL CHECK (category IN ('ai','tech','productivity','opensource')),
  tags_json TEXT NOT NULL DEFAULT '[]',
  topics_json TEXT NOT NULL DEFAULT '[]',
  auto_tags_json TEXT NOT NULL DEFAULT '[]',
  published_at TEXT NOT NULL, first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
  seen_count INTEGER NOT NULL DEFAULT 1, metrics_json TEXT NOT NULL DEFAULT '{}',
  score_raw REAL NOT NULL DEFAULT 0,
  score_normalized REAL NOT NULL DEFAULT 0 CHECK (score_normalized BETWEEN 0 AND 100),
  score_final REAL NOT NULL DEFAULT 0 CHECK (score_final BETWEEN 0 AND 100),
  trend_state TEXT NOT NULL DEFAULT 'new' CHECK (trend_state IN ('new','rising','steady')),
  cluster_id INTEGER REFERENCES topic_clusters(id) ON DELETE SET NULL,
  content_snippet TEXT NOT NULL DEFAULT '', transcript TEXT,
  raw_payload_json TEXT NOT NULL DEFAULT '{}',
  workbench_status TEXT NOT NULL DEFAULT 'inbox' CHECK (workbench_status IN ('inbox','interested','drafting','archived')),
  note TEXT NOT NULL DEFAULT '', user_tags_json TEXT NOT NULL DEFAULT '[]',
  starred INTEGER NOT NULL DEFAULT 0 CHECK (starred IN (0,1)),
  is_manual INTEGER NOT NULL DEFAULT 0 CHECK (is_manual IN (0,1)),
  due_at TEXT,
  completed_at TEXT,
  ai_summarized_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_published ON trend_items(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_platform ON trend_items(platform,published_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_x_external ON trend_items(external_id) WHERE platform='x';
CREATE INDEX IF NOT EXISTS idx_items_source ON trend_items(source_id,last_seen_at);
CREATE INDEX IF NOT EXISTS idx_items_cluster ON trend_items(cluster_id);
CREATE INDEX IF NOT EXISTS idx_items_status ON trend_items(workbench_status,starred);
CREATE INDEX IF NOT EXISTS idx_clusters_day ON topic_clusters(day_bucket,cluster_score DESC);
CREATE TABLE IF NOT EXISTS fetch_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  trigger TEXT NOT NULL CHECK (trigger IN ('scheduled','manual','ingest_api','inbox_watcher','cli')),
  status TEXT NOT NULL CHECK (status IN ('running','completed','partial','failed')),
  started_at TEXT NOT NULL, finished_at TEXT,
  total_fetched INTEGER NOT NULL DEFAULT 0, total_new INTEGER NOT NULL DEFAULT 0,
  total_updated INTEGER NOT NULL DEFAULT 0, details_json TEXT NOT NULL DEFAULT '{}'
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_fetch ON fetch_runs(status)
  WHERE status='running' AND trigger IN ('scheduled','manual','cli');
CREATE TABLE IF NOT EXISTS app_settings (
  key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL
);

-- Separate content storage makes MATCH and index maintenance independent of
-- application code, including edits made with sqlite3.
CREATE VIRTUAL TABLE IF NOT EXISTS trend_items_fts USING fts5(
  title, title_zh, summary, why_trending, author, tags_json, content_snippet, note, user_tags_json,
  tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS fts_items_insert AFTER INSERT ON trend_items BEGIN
  INSERT INTO trend_items_fts(rowid,title,title_zh,summary,why_trending,author,tags_json,content_snippet,note,user_tags_json)
  VALUES (new.id,new.title,new.title_zh,new.summary,new.why_trending,new.author,new.tags_json,new.content_snippet,new.note,new.user_tags_json);
END;
CREATE TRIGGER IF NOT EXISTS fts_items_delete AFTER DELETE ON trend_items BEGIN
  DELETE FROM trend_items_fts WHERE rowid=old.id;
END;
CREATE TRIGGER IF NOT EXISTS fts_items_update AFTER UPDATE OF title,title_zh,summary,why_trending,author,tags_json,content_snippet,note,user_tags_json ON trend_items BEGIN
  UPDATE trend_items_fts SET title=new.title,title_zh=new.title_zh,summary=new.summary,
    why_trending=new.why_trending,author=new.author,tags_json=new.tags_json,
    content_snippet=new.content_snippet,note=new.note,user_tags_json=new.user_tags_json
  WHERE rowid=new.id;
END;

CREATE TABLE IF NOT EXISTS benchmark_accounts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  platform TEXT NOT NULL CHECK (platform IN ('douyin','youtube','xiaohongshu')),
  account_key TEXT NOT NULL UNIQUE,
  handle TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL,
  profile_url TEXT NOT NULL DEFAULT '',
  avatar_url TEXT NOT NULL DEFAULT '',
  bio TEXT NOT NULL DEFAULT '',
  niche TEXT NOT NULL DEFAULT 'ai_tools' CHECK (niche IN ('ai_tools','ai_talk','productivity','ai_share','other')),
  content_format TEXT NOT NULL DEFAULT 'talking_head' CHECK (content_format IN ('talking_head','screen_demo','image_text','mixed')),
  followers INTEGER NOT NULL DEFAULT 0,
  total_likes INTEGER NOT NULL DEFAULT 0,
  video_count INTEGER NOT NULL DEFAULT 0,
  avg_views REAL NOT NULL DEFAULT 0,
  avg_likes REAL NOT NULL DEFAULT 0,
  median_engagement REAL NOT NULL DEFAULT 0,
  breakout_rate REAL NOT NULL DEFAULT 0,
  likes_to_followers REAL NOT NULL DEFAULT 0,
  views_to_followers REAL NOT NULL DEFAULT 0,
  dark_horse_score REAL NOT NULL DEFAULT 0 CHECK (dark_horse_score BETWEEN 0 AND 100),
  score_reasons_json TEXT NOT NULL DEFAULT '[]',
  in_sweet_spot INTEGER NOT NULL DEFAULT 0 CHECK (in_sweet_spot IN (0,1)),
  status TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ('candidate','watching','core','studied','rejected')),
  starred INTEGER NOT NULL DEFAULT 0 CHECK (starred IN (0,1)),
  tags_json TEXT NOT NULL DEFAULT '[]',
  analysis_json TEXT NOT NULL DEFAULT '{}',
  note TEXT NOT NULL DEFAULT '',
  source_channel TEXT NOT NULL DEFAULT 'manual',
  last_post_at TEXT,
  last_synced_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bench_platform ON benchmark_accounts(platform, dark_horse_score DESC);
CREATE INDEX IF NOT EXISTS idx_bench_status ON benchmark_accounts(status, starred, dark_horse_score DESC);
CREATE INDEX IF NOT EXISTS idx_bench_followers ON benchmark_accounts(followers, dark_horse_score DESC);

CREATE TABLE IF NOT EXISTS benchmark_posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id INTEGER NOT NULL REFERENCES benchmark_accounts(id) ON DELETE CASCADE,
  platform TEXT NOT NULL CHECK (platform IN ('douyin','youtube','xiaohongshu')),
  post_key TEXT NOT NULL UNIQUE,
  external_id TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL,
  url TEXT NOT NULL DEFAULT '',
  published_at TEXT NOT NULL DEFAULT '',
  views INTEGER NOT NULL DEFAULT 0,
  likes INTEGER NOT NULL DEFAULT 0,
  comments INTEGER NOT NULL DEFAULT 0,
  collects INTEGER NOT NULL DEFAULT 0,
  shares INTEGER NOT NULL DEFAULT 0,
  duration_sec INTEGER NOT NULL DEFAULT 0,
  is_breakout INTEGER NOT NULL DEFAULT 0 CHECK (is_breakout IN (0,1)),
  engagement_ratio REAL NOT NULL DEFAULT 0,
  idea_status TEXT NOT NULL DEFAULT 'none' CHECK (idea_status IN ('none','saved','drafting','done')),
  summary TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bench_posts_account ON benchmark_posts(account_id, is_breakout DESC, likes DESC, views DESC);
