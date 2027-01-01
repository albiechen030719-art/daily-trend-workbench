export type Platform = 'x' | 'reddit' | 'youtube' | 'hackernews' | 'github' | 'rss';
export type Category = 'ai' | 'tech' | 'productivity' | 'opensource';
export type WorkbenchStatus = 'inbox' | 'interested' | 'drafting' | 'archived';
export type TrendState = 'new' | 'rising' | 'steady';
export type SortMode = 'score' | 'time' | 'engagement' | 'cross_platform' | 'deadline';
export type ViewTab = 'feed' | 'board' | 'kanban' | 'benchmarks' | 'sources' | 'briefing';

export type BenchmarkPlatform = 'douyin' | 'youtube' | 'xiaohongshu';
export type BenchmarkNiche = 'ai_tools' | 'ai_talk' | 'productivity' | 'ai_share' | 'other';
export type BenchmarkFormat = 'talking_head' | 'screen_demo' | 'image_text' | 'mixed';
export type BenchmarkStatus = 'candidate' | 'watching' | 'core' | 'studied' | 'rejected';
export type BenchmarkSort = 'dark_horse' | 'breakout' | 'followers' | 'likes_ratio' | 'recent';
export type BenchmarkPostIdeaStatus = 'none' | 'saved' | 'drafting' | 'done';

export interface BenchmarkPost {
  id: number;
  account_id: number;
  platform: BenchmarkPlatform;
  post_key: string;
  external_id: string;
  title: string;
  url: string;
  published_at: string;
  views: number;
  likes: number;
  comments: number;
  collects: number;
  shares: number;
  duration_sec: number;
  is_breakout: boolean;
  engagement_ratio: number;
  idea_status: BenchmarkPostIdeaStatus;
  summary: string;
  created_at: string;
  updated_at: string;
}

export interface BenchmarkRemakeIdea {
  title: string;
  hook: string;
  angle: string;
}

export interface BenchmarkAnalysis {
  mode?: 'ai' | 'offline';
  generated_at?: string;
  positioning?: string;
  hook_formulas?: string[];
  visual_style?: string;
  monetization?: string;
  strengths?: string[];
  watchouts?: string[];
  remake_ideas?: BenchmarkRemakeIdea[];
}

export interface BenchmarkAccount {
  id: number;
  platform: BenchmarkPlatform;
  account_key: string;
  handle: string;
  name: string;
  profile_url: string;
  avatar_url: string;
  bio: string;
  niche: BenchmarkNiche;
  content_format: BenchmarkFormat;
  followers: number;
  total_likes: number;
  video_count: number;
  avg_views: number;
  avg_likes: number;
  median_engagement: number;
  breakout_rate: number;
  likes_to_followers: number;
  views_to_followers: number;
  dark_horse_score: number;
  score_reasons: string[];
  in_sweet_spot: boolean;
  status: BenchmarkStatus;
  starred: boolean;
  tags: string[];
  analysis: BenchmarkAnalysis;
  note: string;
  source_channel: string;
  last_post_at: string | null;
  last_synced_at: string | null;
  created_at: string;
  updated_at: string;
  posts: BenchmarkPost[];
  post_count?: number;
}

export interface BenchmarkSearchPreset {
  label: string;
  douyin: string;
  xiaohongshu: string;
  youtube: string;
}

export interface BenchmarkOverviewResponse {
  total: number;
  sweet_spot: number;
  core: number;
  watching: number;
  starred: number;
  total_posts: number;
  breakout_posts: number;
  saved_ideas: number;
  by_platform: Record<string, number>;
  by_status: Record<string, number>;
  by_niche: Record<string, number>;
  target_followers: { min: number; max: number };
  search_presets: BenchmarkSearchPreset[];
}

export interface BenchmarkListResponse {
  accounts: BenchmarkAccount[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface BenchmarkImportResult {
  filename?: string | null;
  total: number;
  added: number;
  updated: number;
  accounts: BenchmarkAccount[];
}

export interface YouTubeDiscoverResult {
  mode: string;
  query: string;
  scanned: number;
  imported: number;
  added: number;
  updated: number;
  skipped_outside_range: number;
  errors: string[];
  accounts: BenchmarkAccount[];
}

export interface TrendItem {
  id: number;
  url: string;
  canonical_url: string;
  external_url: string;
  external_id: string;
  title: string;
  title_zh: string;
  summary: string;
  why_trending: string;
  author: string;
  source_id: string;
  source_name: string;
  platform: Platform;
  category: Category;
  topics?: Category[];
  tags: string[];
  published_at: string;
  first_seen_at: string;
  last_seen_at: string;
  seen_count: number;
  metrics: Record<string, number>;
  score_raw: number;
  score_normalized: number;
  score_final: number;
  trend_state: TrendState;
  cluster_id: number | null;
  cluster_platform_count: number;
  cluster_platforms: Platform[];
  cluster_title: string | null;
  workbench_status: WorkbenchStatus;
  note: string;
  user_tags: string[];
  starred: boolean;
  is_manual?: boolean;
  due_at?: string | null;
  completed_at?: string | null;
  created_at: string;
  updated_at: string;
  ai_summarized_at: string | null;
  content_snippet: string;
  has_transcript: boolean;
  transcript?: string | null;
  cluster_items?: TrendItem[];
}

export interface ManualTopicPayload {
  title: string;
  url?: string;
  category?: Category;
  workbench_status?: 'interested' | 'drafting';
  deadline_days?: number | null;
  note?: string;
  user_tags?: string[];
  starred?: boolean;
}

export interface TopicCluster {
  id: number;
  day_bucket: string;
  title: string;
  summary_zh: string;
  platforms: Platform[];
  platform_count: number;
  item_count: number;
  cluster_score: number;
  representative_item_id: number | null;
  representative_url: string | null;
  representative_platform: Platform | null;
  created_at: string;
  updated_at: string;
  items?: TrendItem[];
}

export interface FetchRun {
  id: number;
  trigger: string;
  status: 'running' | 'completed' | 'partial' | 'failed';
  started_at: string;
  finished_at: string | null;
  total_fetched: number;
  total_new: number;
  total_updated: number;
  details: {
    source_count?: number;
    sources?: SourceReport[];
    source_id?: string;
    mode_used?: string;
    error?: string | null;
    filename?: string | null;
  };
}

export interface SourceRecord {
  id: string;
  name: string;
  platform: Platform;
  category: Category;
  enabled: boolean;
  config: Record<string, string | number>;
  last_fetched_at: string | null;
  last_status: 'ok' | 'degraded' | 'error' | 'waiting_ingest' | 'idle';
  last_mode: string | null;
  last_error: string | null;
  consecutive_failures: number;
  item_count_24h: number;
  created_at: string;
  updated_at: string;
}

export interface SourceReport {
  source_id: string;
  name?: string;
  platform: Platform;
  status: 'ok' | 'degraded' | 'error' | 'waiting_ingest' | 'idle';
  mode_used: string;
  item_count: number;
  duration_ms: number;
  error?: string | null;
  enabled?: boolean;
  http_status?: number;
  channel_id?: string;
  feed_title?: string;
  format?: string;
  valid_xml?: boolean;
  total_fetched?: number;
  total_new?: number;
  total_updated?: number;
}

export interface OverviewResponse {
  date: string;
  days: number;
  total: number;
  new: number;
  rising: number;
  starred: number;
  selected: number;
  by_platform: Record<string, number>;
  by_category: Record<string, number>;
  by_workbench_status: Record<string, number>;
  by_trend_state: Record<string, number>;
  workbench_totals: Record<string, number>;
  muse_last_ingest_at: string | null;
  muse_item_count_24h: number;
  muse_status: string;
  cross_platform_count: number;
  top_clusters: TopicCluster[];
  top_items: TrendItem[];
  source_status: Record<string, number>;
  last_run: FetchRun | null;
}

export interface ItemsResponse {
  items: TrendItem[];
  total: number;
  muted_hidden?: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface KeywordTrendPoint {
  label?: string;
  date: string;
  count: number;
  avg_score: number;
  max_score: number;
  platforms: Platform[];
}

export interface KeywordTrendResponse {
  bucket_hours?: number;
  peak_label?: string | null;
  query: string;
  days: number;
  total: number;
  peak_day: string | null;
  peak_count: number;
  points: KeywordTrendPoint[];
}

export interface OutlineSection {
  heading: string;
  bullets: string[];
}

export interface ItemOutlineResponse {
  mode: 'gemini_cli' | 'ai' | 'offline_template';
  structure_type?: string;
  fetched_article?: boolean;
  style: 'video' | 'article';
  title: string;
  hook: string;
  angle: string;
  pain_point?: string;
  attraction?: string;
  spoken_script?: string;
  estimated_seconds?: number;
  sections: OutlineSection[];
  cta: string;
}

export interface BoardColumn {
  platform: Platform;
  name: string;
  total: number;
  status: 'ok' | 'degraded' | 'error' | 'waiting_ingest' | 'idle';
  source_count: number;
  ok_sources: number;
  last_fetched_at: string | null;
  items: TrendItem[];
}

export interface BoardResponse {
  date: string;
  days: number;
  columns: BoardColumn[];
}

export interface DoctorResponse {
  ok: boolean;
  checked_at: string;
  timezone: string;
  ai_configured: boolean;
  reddit_configured: boolean;
  youtube_configured: boolean;
  github_configured: boolean;
  mcp_configured: boolean;
  database: {
    journal_mode: string;
    foreign_keys: boolean;
    busy_timeout: number;
    fts5: boolean;
    quick_check: string;
  };
  counts: Record<string, number>;
  sources: SourceReport[];
}

export type AiBackend = 'auto' | 'gemini_cli' | 'llm_api' | 'offline';

export interface AiStatus {
  ai_configured: boolean;
  effective_ai_backend: Exclude<AiBackend, 'auto'>;
  gemini_cli_available: boolean;
  gemini_app_available: boolean;
}

export interface AppSettings extends AiStatus {
  ai_backend: AiBackend;
  gemini_cli_model: string;
  voice_samples: string;
  llm_key_configured: boolean;
  schedule_enabled: boolean;
  schedule_interval_hours: 2 | 24;
  schedule_hour: number;
  schedule_minute: number;
  inbox_poll_seconds: number;
  retention_days: number;
  llm_api_base: string;
  llm_model: string;
  muted_keywords: string[];
  auto_summarize_top_n: number;
  effective_llm_api_base: string;
  effective_llm_model: string;
  env_llm_api_base: string;
  env_llm_model: string;
  reddit_configured: boolean;
  youtube_configured: boolean;
  github_configured: boolean;
  mcp_configured: boolean;
  timezone: string;
}

export type SettingsPatch = Partial<
  Pick<
    AppSettings,
    | 'schedule_enabled'
    | 'schedule_interval_hours'
    | 'schedule_hour'
    | 'schedule_minute'
    | 'inbox_poll_seconds'
    | 'retention_days'
    | 'ai_backend'
    | 'gemini_cli_model'
    | 'voice_samples'
    | 'llm_api_base'
    | 'llm_model'
    | 'muted_keywords'
    | 'auto_summarize_top_n'
  >
>;

export interface IngestResult {
  run_id: number;
  status: string;
  source_id: string;
  mode_used: string;
  filename: string | null;
  total_fetched: number;
  total_new: number;
  total_updated: number;
}

export interface InboxScanResult {
  processed: number;
  failed: number;
  skipped: number;
  total_fetched: number;
  total_new: number;
  total_updated: number;
  waiting?: string;
  files: Array<{
    filename: string;
    status: string;
    archive?: string;
    error?: string;
    total_fetched?: number;
    total_new?: number;
    total_updated?: number;
  }>;
}
