import type {
  AiStatus,
  AppSettings,
  BenchmarkAccount,
  BenchmarkAnalysis,
  BenchmarkFormat,
  BenchmarkImportResult,
  BenchmarkListResponse,
  BenchmarkNiche,
  BenchmarkOverviewResponse,
  BenchmarkPlatform,
  BenchmarkPost,
  BenchmarkPostIdeaStatus,
  BenchmarkSort,
  BenchmarkStatus,
  BoardResponse,
  Category,
  DoctorResponse,
  FetchRun,
  InboxScanResult,
  IngestResult,
  ItemOutlineResponse,
  ItemsResponse,
  KeywordTrendResponse,
  ManualTopicPayload,
  OverviewResponse,
  Platform,
  SettingsPatch,
  SortMode,
  SourceRecord,
  SourceReport,
  TopicCluster,
  TrendItem,
  TrendState,
  WorkbenchStatus,
  YouTubeDiscoverResult,
} from './types';

const MUTATING = new Set(['POST', 'PATCH', 'PUT', 'DELETE']);

function parseErrorMessage(raw: string, status: number): string {
  if (!raw.trim()) return `HTTP ${status}`;
  try {
    const body = JSON.parse(raw);
    if (typeof body?.detail === 'string' && body.detail.trim()) return body.detail;
    if (Array.isArray(body?.detail) && body.detail.length > 0) {
      const first = body.detail[0];
      if (typeof first?.msg === 'string') return first.msg;
    }
    if (Array.isArray(body?.errors) && body.errors.length > 0 && typeof body.errors[0]?.msg === 'string') {
      return body.errors[0].msg;
    }
  } catch {
    return raw.slice(0, 200);
  }
  return `HTTP ${status}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method || 'GET').toUpperCase();
  const headers = new Headers(init?.headers || {});
  if (MUTATING.has(method)) {
    headers.set('X-Workbench-Client', 'web');
  }
  const res = await fetch(path, { ...init, headers });
  const raw = await res.text();
  if (!res.ok) {
    throw new Error(parseErrorMessage(raw, res.status));
  }
  const contentType = res.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    return (raw ? JSON.parse(raw) : null) as T;
  }
  return raw as unknown as T;
}

function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') {
      sp.set(k, String(v));
    }
  }
  const str = sp.toString();
  return str ? `?${str}` : '';
}

export const api = {
  health: () =>
    request<AiStatus & {
      status: string;
      ok: boolean;
      timezone: string;
      scheduler_running: boolean;
      time: string;
    }>('/api/health'),

  overview: (params: { date?: string; days?: number } = {}) =>
    request<OverviewResponse>(`/api/overview${qs(params)}`),

  items: (params: {
    date?: string;
    days?: number;
    platform?: Platform | '';
    category?: Category | '';
    trend_state?: TrendState | '';
    workbench_status?: WorkbenchStatus | '';
    starred?: boolean;
    completed?: boolean;
    include_manual?: boolean;
    cluster_id?: number | null;
    source_id?: string;
    q?: string;
    sort?: SortMode;
    include_muted?: boolean;
    page?: number;
    page_size?: number;
  }) => request<ItemsResponse>(`/api/items${qs(params)}`),

  createManualTopic: (payload: ManualTopicPayload) =>
    request<TrendItem>('/api/items/manual', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteManualTopic: (id: number) =>
    request<{ deleted: boolean; id: number }>(`/api/items/${id}`, {
      method: 'DELETE',
    }),

  getItem: (id: number) => request<TrendItem>(`/api/items/${id}`),

  itemCardMarkdown: (id: number) => request<string>(`/api/items/${id}/card`),

  itemOutline: (
    id: number,
    style: 'video' | 'article' = 'video',
    { angle_hint, variety, previous }: {
      angle_hint?: string;
      variety?: boolean;
      previous?: { angle: string; structure_type?: string; headings: string[] };
    } = {},
  ) =>
    request<ItemOutlineResponse>(`/api/items/${id}/outline${qs({ style, angle_hint, variety })}`, {
      method: 'POST',
      ...(previous && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(previous) }),
    }),

  openGeminiApp: () => request<{ opened: boolean }>('/api/system/open-gemini-app', { method: 'POST' }),

  itemGeminiPrompt: (
    id: number,
    payload: { note?: string; angle_hint?: string; outline?: ItemOutlineResponse | null } = {},
  ) =>
    request<{
      prompt: string;
      source_url: string;
      fetched_article: boolean;
      fetched_chars: number;
    }>(`/api/items/${id}/gemini-prompt`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  batchSummarize: (limit = 10) =>
    request<{ attempted: number; succeeded: number; failed: number }>(
      `/api/items/batch-summarize${qs({ limit })}`,
      { method: 'POST' },
    ),

  keywordTrend: (params: { q: string; days?: number; date?: string }) =>
    request<KeywordTrendResponse>(`/api/analytics/keyword-trend${qs(params)}`),

  patchItem: (
    id: number,
    patch: Partial<{
      workbench_status: WorkbenchStatus;
      note: string;
      user_tags: string[];
      starred: boolean;
      completed: boolean;
      deadline_days: number;
      due_at: string;
    }>,
  ) =>
    request<TrendItem>(`/api/items/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  fetchTranscript: (id: number, force = false) =>
    request<{ transcript: string; cached: boolean }>(`/api/items/${id}/transcript${qs({ force })}`, {
      method: 'POST',
    }),

  summarizeItem: (id: number, force = false) =>
    request<{ title_zh: string; summary: string; why_trending: string; tags: string[]; cached: boolean }>(
      `/api/items/${id}/summarize${qs({ force })}`,
      { method: 'POST' },
    ),

  clusters: (params: { date?: string; days?: number; min_platforms?: number; limit?: number } = {}) =>
    request<{ clusters: TopicCluster[]; total: number }>(`/api/clusters${qs(params)}`),

  board: (params: { date?: string; days?: number; limit_per_column?: number; include_muted?: boolean } = {}) =>
    request<BoardResponse>(`/api/board${qs(params)}`),

  briefingMarkdown: (params: { date?: string; days?: number } = {}) =>
    request<string>(`/api/briefing/markdown${qs(params)}`),

  sources: () => request<{ sources: SourceRecord[]; total: number }>('/api/sources'),

  createSource: (payload: {
    id: string;
    name: string;
    platform: Platform;
    category: Category;
    enabled?: boolean;
    config: Record<string, string | number>;
  }) =>
    request<SourceRecord>('/api/sources', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  patchSource: (
    id: string,
    patch: Partial<{ name: string; category: Category; enabled: boolean; config: Record<string, string | number> }>,
  ) =>
    request<SourceRecord>(`/api/sources/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  deleteSource: (id: string) =>
    request<{ deleted: boolean; id: string }>(`/api/sources/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),

  testSource: (id: string) =>
    request<SourceReport>(`/api/sources/${encodeURIComponent(id)}/test`, { method: 'POST' }),

  resolveYouTube: (urlOrHandle: string) =>
    request<{ channel_id: string; name: string }>('/api/sources/resolve-youtube', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url_or_handle: urlOrHandle }),
    }),

  syncYaml: () => request<{ synced: number; path: string }>('/api/sources/sync-yaml', { method: 'POST' }),

  doctor: (platform?: Platform) => request<DoctorResponse>(`/api/doctor${qs({ platform })}`),

  fetchRun: (options?: { platform?: Platform; source_ids?: string[] }) =>
    request<{ run_id: number; status: string; source_count: number }>('/api/fetch/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(options || {}),
    }),

  fetchOneSource: (id: string) =>
    request<FetchRun>('/api/fetch/run?wait=true', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source_ids: [id] }),
    }),

  fetchCurrent: () => request<{ running: boolean; run: FetchRun | null }>('/api/fetch/current'),

  fetchRunById: (runId: number) => request<FetchRun>(`/api/fetch/runs/${runId}`),

  fetchRuns: (limit = 20) => request<{ runs: FetchRun[] }>(`/api/fetch/runs${qs({ limit })}`),

  ingestText: (text: string, format: 'auto' | 'json' | 'csv' | 'markdown' = 'auto') =>
    request<IngestResult>('/api/ingest/text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, format, source_id: 'x-muse-feed' }),
    }),

  ingestFile: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<IngestResult>('/api/ingest/file?source_id=x-muse-feed', {
      method: 'POST',
      body: fd,
    });
  },

  scanInbox: () => request<InboxScanResult>('/api/ingest/scan-inbox', { method: 'POST' }),

  musePrompt: () => request<{ prompt: string; doc: string }>('/api/ingest/muse-prompt'),

  settings: () => request<AppSettings>('/api/settings'),

  patchSettings: (patch: SettingsPatch) =>
    request<AppSettings>('/api/settings', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  benchmarksOverview: () => request<BenchmarkOverviewResponse>('/api/benchmarks/overview'),

  benchmarksPrompt: () => request<{ prompt: string; doc: string }>('/api/benchmarks/prompt'),

  benchmarkAccounts: (params: {
    platform?: BenchmarkPlatform | '';
    niche?: BenchmarkNiche | '';
    content_format?: BenchmarkFormat | '';
    status?: BenchmarkStatus | '';
    starred?: boolean;
    sweet_spot_only?: boolean;
    min_followers?: number;
    max_followers?: number;
    q?: string;
    sort?: BenchmarkSort;
    page?: number;
    page_size?: number;
  } = {}) => request<BenchmarkListResponse>(`/api/benchmarks/accounts${qs(params)}`),

  getBenchmarkAccount: (id: number) =>
    request<BenchmarkAccount>(`/api/benchmarks/accounts/${id}`),

  createBenchmarkAccount: (payload: {
    platform: BenchmarkPlatform;
    name: string;
    handle?: string;
    profile_url?: string;
    bio?: string;
    niche?: BenchmarkNiche;
    content_format?: BenchmarkFormat;
    followers?: number;
    total_likes?: number;
    video_count?: number;
    avg_views?: number;
    avg_likes?: number;
    status?: BenchmarkStatus;
    tags?: string[];
    note?: string;
    posts?: Array<{
      title: string;
      url?: string;
      views?: number;
      likes?: number;
      collects?: number;
      comments?: number;
      published_at?: string;
      summary?: string;
    }>;
  }) =>
    request<{ account: BenchmarkAccount; created: boolean }>('/api/benchmarks/accounts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  patchBenchmarkAccount: (
    id: number,
    patch: Partial<{
      name: string;
      handle: string;
      profile_url: string;
      bio: string;
      niche: BenchmarkNiche;
      content_format: BenchmarkFormat;
      followers: number;
      total_likes: number;
      video_count: number;
      status: BenchmarkStatus;
      starred: boolean;
      tags: string[];
      note: string;
    }>,
  ) =>
    request<BenchmarkAccount>(`/api/benchmarks/accounts/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  deleteBenchmarkAccount: (id: number) =>
    request<{ deleted: boolean; id: number }>(`/api/benchmarks/accounts/${id}`, {
      method: 'DELETE',
    }),

  addBenchmarkPost: (
    accountId: number,
    post: {
      title: string;
      url?: string;
      published_at?: string;
      views?: number;
      likes?: number;
      collects?: number;
      comments?: number;
      summary?: string;
    },
  ) =>
    request<{ post: BenchmarkPost; account: BenchmarkAccount }>(
      `/api/benchmarks/accounts/${accountId}/posts`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(post),
      },
    ),

  patchBenchmarkPost: (
    postId: number,
    patch: Partial<{ idea_status: BenchmarkPostIdeaStatus; summary: string }>,
  ) =>
    request<BenchmarkPost>(`/api/benchmarks/posts/${postId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  deleteBenchmarkPost: (postId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/benchmarks/posts/${postId}`, {
      method: 'DELETE',
    }),

  analyzeBenchmarkAccount: (id: number, force = false) =>
    request<{ analysis: BenchmarkAnalysis; account: BenchmarkAccount }>(
      `/api/benchmarks/accounts/${id}/analyze${qs({ force })}`,
      { method: 'POST' },
    ),

  refreshYouTubeBenchmark: (id: number) =>
    request<{ account: BenchmarkAccount }>(`/api/benchmarks/accounts/${id}/refresh-youtube`, {
      method: 'POST',
    }),

  addYouTubeBenchmark: (payload: {
    url_or_handle: string;
    niche?: BenchmarkNiche;
    content_format?: BenchmarkFormat;
    status?: BenchmarkStatus;
  }) =>
    request<{ account: BenchmarkAccount; created: boolean }>('/api/benchmarks/youtube/add', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  discoverOpenCLI: (platform: 'douyin' | 'xiaohongshu', query: string) =>
    request<{ scanned: number; added: number; updated: number; posts: number; warning: string }>(
      '/api/benchmarks/opencli/discover', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ platform, query }),
      },
    ),

  discoverYouTubeBenchmarks: (payload: {
    query: string;
    min_followers?: number;
    max_followers?: number;
    max_channels?: number;
    include_outside_range?: boolean;
  }) =>
    request<YouTubeDiscoverResult>('/api/benchmarks/youtube/discover', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  importBenchmarksText: (
    text: string,
    format: 'auto' | 'json' | 'csv' | 'markdown' | 'urls' = 'auto',
    defaultPlatform?: BenchmarkPlatform,
  ) =>
    request<BenchmarkImportResult>('/api/benchmarks/import/text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text,
        format,
        ...(defaultPlatform ? { default_platform: defaultPlatform } : {}),
      }),
    }),

  importBenchmarksFile: (file: File, defaultPlatform?: BenchmarkPlatform) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<BenchmarkImportResult>(
      `/api/benchmarks/import/file${qs({ default_platform: defaultPlatform })}`,
      { method: 'POST', body: fd },
    );
  },
};
