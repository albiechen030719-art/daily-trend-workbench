import { useEffect, useState } from 'react';
import {
  BookmarkPlus,
  Check,
  Copy,
  ExternalLink,
  Flame,
  Loader2,
  Plus,
  RefreshCw,
  Rss,
  Save,
  Sparkles,
  Star,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../api';
import { formatNumber, formatRelativeTime } from '../lib/format';
import type {
  BenchmarkAccount,
  BenchmarkPostIdeaStatus,
  BenchmarkStatus,
} from '../types';

export const BENCHMARK_PLATFORM_META = {
  douyin: {
    label: '抖音',
    badge:
      'bg-zinc-900 text-zinc-100 border-zinc-700 dark:bg-zinc-100 dark:text-zinc-950 dark:border-zinc-300',
  },
  xiaohongshu: {
    label: '小红书',
    badge:
      'bg-rose-500/14 text-rose-700 border-rose-500/30 dark:text-rose-300 dark:border-rose-400/35',
  },
  youtube: {
    label: 'YouTube',
    badge:
      'bg-red-500/12 text-red-700 border-red-500/25 dark:text-red-300 dark:border-red-400/30',
  },
} as const;

export const BENCHMARK_NICHE_LABELS = {
  ai_tools: 'AI 效率工具',
  ai_talk: 'AI 口播拆解',
  productivity: '科研 / 办公效率',
  ai_share: '分享 AI 实战',
  other: '其他科技',
} as const;

export const BENCHMARK_FORMAT_LABELS = {
  talking_head: '口播',
  screen_demo: '录屏演示',
  image_text: '图文卡片',
  mixed: '混合形态',
} as const;

export const BENCHMARK_STATUS_META: Record<
  BenchmarkStatus,
  { label: string; pill: string }
> = {
  candidate: {
    label: '候选发现',
    pill: 'bg-slate-500/10 text-slate-600 border-slate-500/20 dark:text-zinc-300',
  },
  watching: {
    label: '重点观察',
    pill: 'bg-sky-500/12 text-sky-700 border-sky-500/25 dark:text-sky-300',
  },
  core: {
    label: '核心对标',
    pill: 'bg-amber-500/15 text-amber-800 border-amber-500/30 dark:text-amber-300',
  },
  studied: {
    label: '已拆解',
    pill: 'bg-emerald-500/12 text-emerald-700 border-emerald-500/25 dark:text-emerald-300',
  },
  rejected: {
    label: '已淘汰',
    pill: 'bg-zinc-500/10 text-zinc-500 border-zinc-500/20 dark:text-zinc-400',
  },
};

const IDEA_STATUS_LABELS: Record<BenchmarkPostIdeaStatus, string> = {
  none: '标记翻拍',
  saved: '已存选题',
  drafting: '筹备拍摄',
  done: '已翻拍',
};

interface Props {
  accountId: number | null;
  aiConfigured: boolean;
  onClose: () => void;
  onUpdated: (acc: BenchmarkAccount) => void;
  onDeleted: (id: number) => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

export function BenchmarkDetailDrawer({
  accountId,
  aiConfigured,
  onClose,
  onUpdated,
  onDeleted,
  onToast,
}: Props) {
  const [account, setAccount] = useState<BenchmarkAccount | null>(null);
  const [loading, setLoading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [refreshingYt, setRefreshingYt] = useState(false);
  const [subscribingYt, setSubscribingYt] = useState(false);
  const [note, setNote] = useState('');
  const [tagsInput, setTagsInput] = useState('');
  const [savingMeta, setSavingMeta] = useState(false);

  // Add post inline form
  const [showAddPost, setShowAddPost] = useState(false);
  const [postTitle, setPostTitle] = useState('');
  const [postUrl, setPostUrl] = useState('');
  const [postViews, setPostViews] = useState('');
  const [postLikes, setPostLikes] = useState('');
  const [postCollects, setPostCollects] = useState('');
  const [addingPost, setAddingPost] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  useEffect(() => {
    if (accountId === null) {
      setAccount(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setShowAddPost(false);
    api
      .getBenchmarkAccount(accountId)
      .then((res) => {
        if (cancelled) return;
        setAccount(res);
        setNote(res.note || '');
        setTagsInput((res.tags || []).join(', '));
      })
      .catch((err) => {
        if (!cancelled) onToast(err instanceof Error ? err.message : '加载账号详情失败', 'err');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [accountId, onToast]);

  if (accountId === null) return null;

  const patchAccount = async (patch: Parameters<typeof api.patchBenchmarkAccount>[1]) => {
    if (!account) return;
    try {
      const updated = await api.patchBenchmarkAccount(account.id, patch);
      setAccount(updated);
      onUpdated(updated);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '更新失败', 'err');
    }
  };

  const handleSaveNotes = async () => {
    if (!account) return;
    setSavingMeta(true);
    try {
      const tags = tagsInput
        .split(/[,，\s]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      const updated = await api.patchBenchmarkAccount(account.id, { note, tags });
      setAccount(updated);
      setTagsInput(updated.tags.join(', '));
      onUpdated(updated);
      onToast('已保存标签与复盘笔记');
    } catch (err) {
      onToast(err instanceof Error ? err.message : '保存失败', 'err');
    } finally {
      setSavingMeta(false);
    }
  };

  const handleAnalyze = async (force = false) => {
    if (!account) return;
    setAnalyzing(true);
    try {
      const res = await api.analyzeBenchmarkAccount(account.id, force);
      setAccount(res.account);
      onUpdated(res.account);
      onToast(
        res.analysis.mode === 'ai'
          ? '已生成 AI 深度对标拆解卡'
          : '已生成离线结构化对标拆解卡',
      );
    } catch (err) {
      onToast(err instanceof Error ? err.message : '拆解失败', 'err');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleRefreshYouTube = async () => {
    if (!account) return;
    setRefreshingYt(true);
    try {
      const res = await api.refreshYouTubeBenchmark(account.id);
      setAccount(res.account);
      onUpdated(res.account);
      onToast(`已刷新 YouTube 最新视频（当前收录 ${res.account.posts.length} 条，黑马分 ${res.account.dark_horse_score}）`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '刷新失败', 'err');
    } finally {
      setRefreshingYt(false);
    }
  };

  const handleSubscribeYouTubeToSources = async () => {
    if (!account || account.platform !== 'youtube') return;
    const match = (account.account_key + ' ' + account.profile_url + ' ' + account.handle).match(
      /UC[A-Za-z0-9_-]{22}/,
    );
    if (!match) {
      onToast('未检测到有效 YouTube Channel ID，请先点「刷新最新视频」', 'err');
      return;
    }
    const channelId = match[0];
    const slug = `yt-bench-${channelId.slice(2, 14).toLowerCase()}`;
    setSubscribingYt(true);
    try {
      await api.createSource({
        id: slug,
        name: `[对标] ${account.name}`,
        platform: 'youtube',
        category: account.niche === 'productivity' ? 'productivity' : 'ai',
        enabled: true,
        config: { channel_id: channelId, limit: 15 },
      });
      onToast(`已将「${account.name}」加入每日热点工作台 YouTube 订阅源！`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '加入订阅源失败（可能已存在）', 'err');
    } finally {
      setSubscribingYt(false);
    }
  };

  const handleAddPost = async () => {
    if (!account || !postTitle.trim()) return;
    setAddingPost(true);
    try {
      const res = await api.addBenchmarkPost(account.id, {
        title: postTitle.trim(),
        url: postUrl.trim(),
        views: parseInt(postViews, 10) || 0,
        likes: parseInt(postLikes, 10) || 0,
        collects: parseInt(postCollects, 10) || 0,
      });
      setAccount(res.account);
      onUpdated(res.account);
      setPostTitle('');
      setPostUrl('');
      setPostViews('');
      setPostLikes('');
      setPostCollects('');
      setShowAddPost(false);
      onToast(`已录入作品并重算黑马分（当前 ${res.account.dark_horse_score}）`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '录入作品失败', 'err');
    } finally {
      setAddingPost(false);
    }
  };

  const cyclePostIdea = async (postId: number, current: BenchmarkPostIdeaStatus) => {
    const order: BenchmarkPostIdeaStatus[] = ['none', 'saved', 'drafting', 'done'];
    const next = order[(order.indexOf(current) + 1) % order.length];
    try {
      const updatedPost = await api.patchBenchmarkPost(postId, { idea_status: next });
      setAccount((prev) =>
        prev
          ? {
              ...prev,
              posts: prev.posts.map((p) => (p.id === postId ? updatedPost : p)),
            }
          : prev,
      );
      onToast(`已更新作品状态为「${IDEA_STATUS_LABELS[next]}」`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '更新状态失败', 'err');
    }
  };

  const handleDelete = async () => {
    if (!account) return;
    if (!window.confirm(`确定从对标库中删除「${account.name}」？`)) return;
    try {
      await api.deleteBenchmarkAccount(account.id);
      onDeleted(account.id);
      onClose();
      onToast(`已删除对标账号「${account.name}」`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '删除失败', 'err');
    }
  };

  const copyRemakeBrief = async (idx: number, idea: { title: string; hook: string; angle: string }) => {
    const text = `【对标翻拍选题】${idea.title}\n【前 3 秒钩子】${idea.hook}\n【差异化切入】${idea.angle}\n【参考对标账号】${account?.name} (${account?.platform})`;
    await navigator.clipboard.writeText(text);
    setCopiedIdx(idx);
    onToast('已复制翻拍选题卡片');
    setTimeout(() => setCopiedIdx(null), 2000);
  };

  const analysis = account?.analysis;
  const hasAnalysis = Boolean(analysis && analysis.positioning);

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-950/35 backdrop-blur-[2px]">
      <div className="flex h-full w-full max-w-2xl flex-col border-l border-slate-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-950">
        {/* Top bar */}
        <div className="flex items-start justify-between gap-3 border-b border-slate-200/80 px-5 py-4 dark:border-zinc-800">
          {account ? (
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold ${
                    BENCHMARK_PLATFORM_META[account.platform].badge
                  }`}
                >
                  {BENCHMARK_PLATFORM_META[account.platform].label}
                </span>
                {account.in_sweet_spot && (
                  <span className="rounded-md border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300">
                    5k–10w 黑马甜点区
                  </span>
                )}
                <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600 dark:bg-zinc-800 dark:text-zinc-300">
                  {BENCHMARK_NICHE_LABELS[account.niche]}
                </span>
                <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600 dark:bg-zinc-800 dark:text-zinc-300">
                  {BENCHMARK_FORMAT_LABELS[account.content_format]}
                </span>
              </div>
              <h2 className="mt-2 truncate text-lg font-bold text-slate-950 dark:text-zinc-50">
                {account.name}
              </h2>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-zinc-400">
                {account.handle && <span className="font-mono">{account.handle}</span>}
                {account.profile_url && (
                  <a
                    href={account.profile_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-sky-600 hover:underline dark:text-sky-400"
                  >
                    打开主页 <ExternalLink className="h-3 w-3" />
                  </a>
                )}
                {account.last_synced_at && (
                  <span>· 同步于 {formatRelativeTime(account.last_synced_at)}</span>
                )}
              </div>
            </div>
          ) : (
            <div className="text-sm font-semibold">加载对标详情…</div>
          )}

          <div className="flex items-center gap-1.5">
            {account && (
              <>
                <button
                  onClick={() => patchAccount({ starred: !account.starred })}
                  title="星标收藏"
                  className={`rounded-lg border p-1.5 transition ${
                    account.starred
                      ? 'border-amber-300 bg-amber-50 text-amber-500 dark:border-amber-500/40 dark:bg-amber-500/15'
                      : 'border-slate-200 text-slate-400 hover:text-amber-500 dark:border-zinc-800'
                  }`}
                >
                  <Star className={`h-4 w-4 ${account.starred ? 'fill-current' : ''}`} />
                </button>
                <button
                  onClick={handleDelete}
                  title="删除对标账号"
                  className="rounded-lg border border-slate-200 p-1.5 text-slate-400 hover:border-rose-300 hover:text-rose-600 dark:border-zinc-800"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </>
            )}
            <button
              onClick={onClose}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-zinc-800"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {loading || !account ? (
            <div className="flex items-center justify-center py-16 text-xs text-slate-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              正在加载对标数据…
            </div>
          ) : (
            <>
              {/* Metrics Row */}
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                <div className="rounded-xl border border-amber-200/80 bg-amber-50/70 p-3 dark:border-amber-500/30 dark:bg-amber-500/10">
                  <div className="text-[11px] font-medium text-amber-800 dark:text-amber-300">
                    黑马指数
                  </div>
                  <div className="font-mono-num mt-1 text-2xl font-bold text-amber-700 dark:text-amber-200">
                    {account.dark_horse_score.toFixed(1)}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-zinc-800 dark:bg-zinc-900/60">
                  <div className="text-[11px] text-slate-500 dark:text-zinc-400">粉丝数</div>
                  <div className="font-mono-num mt-1 text-lg font-bold text-slate-900 dark:text-zinc-100">
                    {account.followers ? formatNumber(account.followers) : '待补'}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-zinc-800 dark:bg-zinc-900/60">
                  <div className="text-[11px] text-slate-500 dark:text-zinc-400">
                    {account.platform === 'youtube' ? '均播 / 粉丝' : '赞粉比'}
                  </div>
                  <div className="font-mono-num mt-1 text-lg font-bold text-slate-900 dark:text-zinc-100">
                    {account.platform === 'youtube'
                      ? `${account.views_to_followers.toFixed(1)}x`
                      : `${account.likes_to_followers.toFixed(1)}x`}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-zinc-800 dark:bg-zinc-900/60">
                  <div className="text-[11px] text-slate-500 dark:text-zinc-400">样本爆款率</div>
                  <div className="font-mono-num mt-1 text-lg font-bold text-emerald-700 dark:text-emerald-400">
                    {account.breakout_rate.toFixed(0)}%
                  </div>
                </div>
              </div>

              {/* Bio + Reasons */}
              {(account.bio || account.score_reasons.length > 0) && (
                <div className="space-y-2 rounded-xl border border-slate-200/80 bg-slate-50/60 p-3.5 dark:border-zinc-800 dark:bg-zinc-900/50">
                  {account.bio && (
                    <p className="text-xs leading-relaxed text-slate-700 dark:text-zinc-300">
                      {account.bio}
                    </p>
                  )}
                  {account.score_reasons.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {account.score_reasons.map((r) => (
                        <span
                          key={r}
                          className="rounded-full border border-sky-200/80 bg-sky-50 px-2.5 py-0.5 text-[11px] font-medium text-sky-800 dark:border-sky-500/30 dark:bg-sky-500/12 dark:text-sky-300"
                        >
                          ✓ {r}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Status Pipeline + Platform Actions */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  {(
                    ['candidate', 'watching', 'core', 'studied', 'rejected'] as BenchmarkStatus[]
                  ).map((st) => (
                    <button
                      key={st}
                      onClick={() => patchAccount({ status: st })}
                      className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                        account.status === st
                          ? 'border-slate-900 bg-slate-900 text-white dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-950'
                          : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400'
                      }`}
                    >
                      {BENCHMARK_STATUS_META[st].label}
                    </button>
                  ))}
                </div>

                {account.platform === 'youtube' && (
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={handleRefreshYouTube}
                      disabled={refreshingYt}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
                    >
                      {refreshingYt ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <RefreshCw className="h-3.5 w-3.5" />
                      )}
                      刷新近作
                    </button>
                    <button
                      onClick={handleSubscribeYouTubeToSources}
                      disabled={subscribingYt}
                      className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 hover:bg-emerald-100 disabled:opacity-50 dark:border-emerald-500/30 dark:bg-emerald-500/12 dark:text-emerald-300"
                    >
                      {subscribingYt ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Rss className="h-3.5 w-3.5" />
                      )}
                      加入热点订阅源
                    </button>
                  </div>
                )}
              </div>

              {/* Teardown Analysis Section */}
              <section className="space-y-3 rounded-2xl border border-slate-200/90 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900/40">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-slate-950 dark:text-zinc-50">
                      对标账号深度拆解卡
                    </h3>
                    <p className="text-[11px] text-slate-500 dark:text-zinc-400">
                      {aiConfigured
                        ? '已配置 LLM，优先生成 AI 深度拆解'
                        : '当前离线结构化引擎（在设置中配置 LLM 可升级为大模型深度拆解）'}
                    </p>
                  </div>
                  <button
                    onClick={() => handleAnalyze(hasAnalysis)}
                    disabled={analyzing}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-700 disabled:opacity-50"
                  >
                    {analyzing ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Sparkles className="h-3.5 w-3.5" />
                    )}
                    {hasAnalysis ? '重新拆解' : '一键生成对标拆解'}
                  </button>
                </div>

                {hasAnalysis && analysis ? (
                  <div className="space-y-3 text-xs">
                    <div className="rounded-xl bg-slate-50 p-3 leading-relaxed text-slate-800 dark:bg-zinc-900 dark:text-zinc-200">
                      <span className="font-semibold text-slate-950 dark:text-white">人设定位：</span>
                      {analysis.positioning}
                    </div>

                    {analysis.hook_formulas && analysis.hook_formulas.length > 0 && (
                      <div>
                        <div className="mb-1.5 font-semibold text-slate-800 dark:text-zinc-200">
                          高频爆款标题公式
                        </div>
                        <ul className="space-y-1 text-slate-700 dark:text-zinc-300">
                          {analysis.hook_formulas.map((f, i) => (
                            <li key={i} className="rounded-lg bg-amber-50/70 px-2.5 py-1.5 dark:bg-amber-500/10">
                              • {f}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      {analysis.visual_style && (
                        <div className="rounded-xl border border-slate-200/70 p-2.5 dark:border-zinc-800">
                          <div className="mb-1 font-semibold text-slate-800 dark:text-zinc-200">
                            画面与口播节奏
                          </div>
                          <p className="leading-relaxed text-slate-600 dark:text-zinc-400">
                            {analysis.visual_style}
                          </p>
                        </div>
                      )}
                      {analysis.monetization && (
                        <div className="rounded-xl border border-slate-200/70 p-2.5 dark:border-zinc-800">
                          <div className="mb-1 font-semibold text-slate-800 dark:text-zinc-200">
                            变现路径判断
                          </div>
                          <p className="leading-relaxed text-slate-600 dark:text-zinc-400">
                            {analysis.monetization}
                          </p>
                        </div>
                      )}
                    </div>

                    {analysis.remake_ideas && analysis.remake_ideas.length > 0 && (
                      <div className="space-y-2">
                        <div className="font-semibold text-slate-900 dark:text-zinc-100">
                          可直接翻拍的差异化选题
                        </div>
                        {analysis.remake_ideas.map((idea, idx) => (
                          <div
                            key={idx}
                            className="rounded-xl border border-sky-200/70 bg-sky-50/50 p-3 dark:border-sky-500/25 dark:bg-sky-500/8"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div className="font-semibold text-slate-900 dark:text-zinc-50">
                                {idea.title}
                              </div>
                              <button
                                onClick={() => copyRemakeBrief(idx, idea)}
                                className="inline-flex shrink-0 items-center gap-1 rounded-md border border-sky-200 bg-white px-2 py-0.5 text-[11px] font-medium text-sky-700 hover:bg-sky-50 dark:border-sky-500/30 dark:bg-zinc-900 dark:text-sky-300"
                              >
                                {copiedIdx === idx ? (
                                  <Check className="h-3 w-3" />
                                ) : (
                                  <Copy className="h-3 w-3" />
                                )}
                                复制选题
                              </button>
                            </div>
                            <div className="mt-1 text-slate-700 dark:text-zinc-300">
                              <span className="font-medium text-sky-700 dark:text-sky-300">钩子：</span>
                              {idea.hook}
                            </div>
                            <div className="mt-0.5 text-slate-600 dark:text-zinc-400">
                              <span className="font-medium">切入：</span>
                              {idea.angle}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-slate-200 py-5 text-center text-xs text-slate-400 dark:border-zinc-800">
                    点击右上角「一键生成对标拆解」，提取标题公式、口播节奏与 3 个翻拍选题
                  </div>
                )}
              </section>

              {/* Representative / Breakout Posts */}
              <section className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-bold text-slate-950 dark:text-zinc-50">
                    代表作品与爆款库（{account.posts.length}）
                  </h3>
                  <button
                    onClick={() => setShowAddPost((v) => !v)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    补录爆款作品
                  </button>
                </div>

                {showAddPost && (
                  <div className="space-y-2 rounded-xl border border-sky-200 bg-sky-50/50 p-3 dark:border-sky-500/30 dark:bg-sky-500/10">
                    <input
                      value={postTitle}
                      onChange={(e) => setPostTitle(e.target.value)}
                      placeholder="作品标题 *"
                      className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-950"
                    />
                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                      <input
                        value={postViews}
                        onChange={(e) => setPostViews(e.target.value)}
                        placeholder="播放量"
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-950"
                      />
                      <input
                        value={postLikes}
                        onChange={(e) => setPostLikes(e.target.value)}
                        placeholder="点赞数"
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-950"
                      />
                      <input
                        value={postCollects}
                        onChange={(e) => setPostCollects(e.target.value)}
                        placeholder="收藏数"
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-950"
                      />
                      <input
                        value={postUrl}
                        onChange={(e) => setPostUrl(e.target.value)}
                        placeholder="作品链接(选填)"
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-950"
                      />
                    </div>
                    <div className="flex justify-end gap-2">
                      <button
                        onClick={() => setShowAddPost(false)}
                        className="rounded-lg px-2.5 py-1 text-xs text-slate-500"
                      >
                        取消
                      </button>
                      <button
                        onClick={handleAddPost}
                        disabled={addingPost || !postTitle.trim()}
                        className="rounded-lg bg-slate-900 px-3 py-1 text-xs font-semibold text-white disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-950"
                      >
                        {addingPost ? '保存中…' : '保存并重算'}
                      </button>
                    </div>
                  </div>
                )}

                {account.posts.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-200 py-5 text-center text-xs text-slate-400 dark:border-zinc-800">
                    暂未收录代表作品，点击「补录爆款作品」即可自动计算真实爆款率
                  </div>
                ) : (
                  <div className="space-y-2">
                    {account.posts.map((p) => (
                      <div
                        key={p.id}
                        className="rounded-xl border border-slate-200/80 bg-white p-3 dark:border-zinc-800 dark:bg-zinc-900/50"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-1.5">
                              {p.is_breakout && (
                                <span className="inline-flex items-center gap-0.5 rounded bg-rose-500/15 px-1.5 py-0.5 text-[10px] font-bold text-rose-700 dark:text-rose-300">
                                  <Flame className="h-3 w-3" /> 爆款
                                </span>
                              )}
                              {p.url ? (
                                <a
                                  href={p.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-xs font-semibold text-slate-900 hover:text-sky-600 dark:text-zinc-100 dark:hover:text-sky-400"
                                >
                                  {p.title}
                                </a>
                              ) : (
                                <span className="text-xs font-semibold text-slate-900 dark:text-zinc-100">
                                  {p.title}
                                </span>
                              )}
                            </div>
                            <div className="font-mono-num mt-1 flex flex-wrap items-center gap-3 text-[11px] text-slate-500 dark:text-zinc-400">
                              {p.views > 0 && <span>播放 {formatNumber(p.views)}</span>}
                              {p.likes > 0 && <span>赞 {formatNumber(p.likes)}</span>}
                              {p.collects > 0 && <span>藏 {formatNumber(p.collects)}</span>}
                              {p.comments > 0 && <span>评 {formatNumber(p.comments)}</span>}
                              {p.published_at && <span>{p.published_at.slice(0, 10)}</span>}
                            </div>
                          </div>
                          <button
                            onClick={() => cyclePostIdea(p.id, p.idea_status)}
                            className={`inline-flex shrink-0 items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition ${
                              p.idea_status === 'none'
                                ? 'border-slate-200 text-slate-500 hover:border-sky-300 hover:text-sky-700 dark:border-zinc-700 dark:text-zinc-400'
                                : p.idea_status === 'done'
                                  ? 'border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300'
                                  : 'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-300'
                            }`}
                          >
                            <BookmarkPlus className="h-3 w-3" />
                            {IDEA_STATUS_LABELS[p.idea_status]}
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              {/* Tags & Personal Notes */}
              <section className="space-y-2.5 rounded-2xl border border-slate-200/80 bg-slate-50/60 p-4 dark:border-zinc-800 dark:bg-zinc-900/40">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-bold text-slate-800 dark:text-zinc-200">
                    个人标签 & 拆解复盘笔记
                  </h3>
                  <button
                    onClick={handleSaveNotes}
                    disabled={savingMeta}
                    className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-950"
                  >
                    {savingMeta ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <Save className="h-3 w-3" />
                    )}
                    保存笔记
                  </button>
                </div>
                <input
                  value={tagsInput}
                  onChange={(e) => setTagsInput(e.target.value)}
                  placeholder="标签（逗号分隔），例如：AI口播, 低粉高赞, 封面参考"
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-950"
                />
                <textarea
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  rows={4}
                  placeholder="记录你拆解到的关键套路：开头怎么留人、画面怎么切换、评论区都在问什么、准备借鉴哪几点…"
                  className="w-full rounded-xl border border-slate-200 bg-white p-3 text-xs leading-relaxed dark:border-zinc-700 dark:bg-zinc-950"
                />
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
