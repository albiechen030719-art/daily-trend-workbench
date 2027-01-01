import { useRef, useState } from 'react';
import {
  Check,
  Copy,
  FileUp,
  Loader2,
  PlusCircle,
  Sparkles,
  Upload,
  X,
  Youtube,
} from 'lucide-react';
import { api } from '../api';
import type {
  BenchmarkFormat,
  BenchmarkNiche,
  BenchmarkPlatform,
} from '../types';

interface Props {
  open: boolean;
  initialMode?: 'batch' | 'manual' | 'youtube';
  onClose: () => void;
  onImported: () => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

function parseLooseCount(raw: string): number {
  const s = raw.trim().replace(/[,，+\s]/g, '');
  if (!s) return 0;
  const m = s.match(/^([0-9]+(?:\.[0-9]+)?)(万|w|W|k|K|m|M|千)?$/);
  if (!m) return Number(s) || 0;
  const val = parseFloat(m[1]);
  const unit = (m[2] || '').toLowerCase();
  if (unit === '万' || unit === 'w') return Math.round(val * 10_000);
  if (unit === 'k' || unit === '千') return Math.round(val * 1_000);
  if (unit === 'm') return Math.round(val * 1_000_000);
  return Math.round(val);
}

export function BenchmarkImportModal({
  open,
  initialMode = 'batch',
  onClose,
  onImported,
  onToast,
}: Props) {
  const [mode, setMode] = useState<'batch' | 'manual' | 'youtube'>(initialMode);
  const [text, setText] = useState('');
  const [defaultPlatform, setDefaultPlatform] = useState<BenchmarkPlatform | ''>('');
  const [submitting, setSubmitting] = useState(false);
  const [copiedPrompt, setCopiedPrompt] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);

  // Manual form state
  const [mPlatform, setMPlatform] = useState<BenchmarkPlatform>('xiaohongshu');
  const [mName, setMName] = useState('');
  const [mHandle, setMHandle] = useState('');
  const [mUrl, setMUrl] = useState('');
  const [mFollowers, setMFollowers] = useState('');
  const [mLikes, setMLikes] = useState('');
  const [mNiche, setMNiche] = useState<BenchmarkNiche>('ai_tools');
  const [mFormat, setMFormat] = useState<BenchmarkFormat>('talking_head');
  const [mBio, setMBio] = useState('');
  const [mNote, setMNote] = useState('');
  const [mPostTitle, setMPostTitle] = useState('');
  const [mPostLikes, setMPostLikes] = useState('');

  // YouTube single add state
  const [ytInput, setYtInput] = useState('');
  const [ytNiche, setYtNiche] = useState<BenchmarkNiche>('ai_tools');

  if (!open) return null;

  const copyPrompt = async () => {
    try {
      const res = await api.benchmarksPrompt();
      await navigator.clipboard.writeText(res.prompt || res.doc);
      setCopiedPrompt(true);
      onToast('已复制「5k–10w 对标黑马采集提示词」，可直接发给 Muse / Kimi / 豆包');
      setTimeout(() => setCopiedPrompt(false), 2200);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '复制提示词失败', 'err');
    }
  };

  const handleBatchImport = async () => {
    if (!text.trim()) return;
    setSubmitting(true);
    try {
      const res = await api.importBenchmarksText(
        text,
        'auto',
        defaultPlatform || undefined,
      );
      onToast(`导入成功：识别 ${res.total} 个对标账号（新增 ${res.added}，更新 ${res.updated}）`);
      setText('');
      onImported();
      onClose();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '导入失败', 'err');
    } finally {
      setSubmitting(false);
    }
  };

  const handleFileChange = async (file: File | undefined) => {
    if (!file) return;
    setSubmitting(true);
    try {
      const res = await api.importBenchmarksFile(file, defaultPlatform || undefined);
      onToast(`文件「${file.name}」导入成功：新增 ${res.added} 个，更新 ${res.updated} 个`);
      onImported();
      onClose();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '文件导入失败', 'err');
    } finally {
      setSubmitting(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const handleManualSubmit = async () => {
    if (!mName.trim()) {
      onToast('请填写账号昵称', 'err');
      return;
    }
    setSubmitting(true);
    try {
      const posts = mPostTitle.trim()
        ? [
            {
              title: mPostTitle.trim(),
              likes: parseLooseCount(mPostLikes),
            },
          ]
        : [];
      const res = await api.createBenchmarkAccount({
        platform: mPlatform,
        name: mName.trim(),
        handle: mHandle.trim(),
        profile_url: mUrl.trim(),
        bio: mBio.trim(),
        niche: mNiche,
        content_format: mFormat,
        followers: parseLooseCount(mFollowers),
        total_likes: parseLooseCount(mLikes),
        note: mNote.trim(),
        posts,
      });
      onToast(
        `${res.created ? '已收录' : '已更新'}「${res.account.name}」· 黑马分 ${res.account.dark_horse_score}`,
      );
      setMName('');
      setMHandle('');
      setMUrl('');
      setMFollowers('');
      setMLikes('');
      setMBio('');
      setMNote('');
      setMPostTitle('');
      setMPostLikes('');
      onImported();
      onClose();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '保存失败', 'err');
    } finally {
      setSubmitting(false);
    }
  };

  const handleYouTubeSubmit = async () => {
    if (!ytInput.trim()) return;
    setSubmitting(true);
    try {
      const res = await api.addYouTubeBenchmark({
        url_or_handle: ytInput.trim(),
        niche: ytNiche,
      });
      onToast(
        `${res.created ? '已收录' : '已更新'} YouTube 频道「${res.account.name}」（黑马分 ${res.account.dark_horse_score}，近作 ${res.account.posts.length} 条）`,
      );
      setYtInput('');
      onImported();
      onClose();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '解析 YouTube 频道失败', 'err');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-xs">
      <div className="surface-card relative flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl bg-white dark:bg-zinc-950">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200/80 px-5 py-4 dark:border-zinc-800">
          <div>
            <h2 className="text-base font-bold text-slate-950 dark:text-zinc-50">
              导入 / 收录对标黑马账号
            </h2>
            <p className="mt-0.5 text-xs text-slate-500 dark:text-zinc-400">
              支持抖音、小红书、YouTube · 自动计算 5k–10w 黑马分与爆款率
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-zinc-800 dark:hover:text-zinc-200"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Mode tabs */}
        <div className="flex items-center gap-1.5 border-b border-slate-200/80 bg-slate-50/80 px-5 py-2.5 dark:border-zinc-800 dark:bg-zinc-900/60">
          {[
            { id: 'batch' as const, label: '批量导入 (JSON / CSV / 链接)', icon: Upload },
            { id: 'manual' as const, label: '快速手动录入 (小红书/抖音)', icon: PlusCircle },
            { id: 'youtube' as const, label: 'YouTube 单频道抓取', icon: Youtube },
          ].map((t) => {
            const Icon = t.icon;
            const active = mode === t.id;
            return (
              <button
                key={t.id}
                onClick={() => setMode(t.id)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  active
                    ? 'bg-white text-slate-950 shadow-xs dark:bg-zinc-800 dark:text-zinc-50'
                    : 'text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {t.label}
              </button>
            );
          })}
        </div>

        {/* Body */}
        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          {mode === 'batch' && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-200/80 bg-sky-50/70 p-3 dark:border-sky-500/30 dark:bg-sky-500/10">
                <div className="text-xs text-sky-900 dark:text-sky-200">
                  <div className="font-semibold">最快用法：AI / Muse 采集 + 粘贴导入</div>
                  <div className="mt-0.5 text-[11px] text-sky-700/90 dark:text-sky-300/80">
                    复制提示词发给 Muse / Kimi / 豆包，把返回的 JSON、表格或从飞瓜/新红/蝉妈妈导出的 CSV 粘进来即可。
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={copyPrompt}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-700"
                  >
                    {copiedPrompt ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                    {copiedPrompt ? '已复制' : '复制黑马采集提示词'}
                  </button>
                  <button
                    onClick={() => fileRef.current?.click()}
                    disabled={submitting}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
                  >
                    <FileUp className="h-3.5 w-3.5" />
                    上传文件
                  </button>
                  <input
                    ref={fileRef}
                    type="file"
                    accept=".json,.csv,.tsv,.md,.txt"
                    className="hidden"
                    onChange={(e) => handleFileChange(e.target.files?.[0])}
                  />
                </div>
              </div>

              <div className="flex items-center justify-between gap-3">
                <label className="text-xs font-semibold text-slate-700 dark:text-zinc-300">
                  粘贴 JSON / CSV / Markdown 表格 / 每行一个主页链接
                </label>
                <select
                  value={defaultPlatform}
                  onChange={(e) => setDefaultPlatform(e.target.value as BenchmarkPlatform | '')}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
                >
                  <option value="">自动识别平台</option>
                  <option value="xiaohongshu">默认：小红书</option>
                  <option value="douyin">默认：抖音</option>
                  <option value="youtube">默认：YouTube</option>
                </select>
              </div>

              <textarea
                value={text}
                onChange={(e) => setText(e.target.value)}
                rows={10}
                placeholder={`支持任意以下格式：
1. Muse / AI 返回的 JSON 代码块（含 accounts 数组）
2. 飞瓜/蝉妈妈/新红/Excel 导出的 CSV（支持中文列头：昵称,平台,粉丝数,获赞数,主页链接,简介,爆款标题）
3. 每行一个主页链接，例如：
效率AI实验室 https://www.xiaohongshu.com/user/profile/...
阿明讲AI https://www.douyin.com/user/...`}
                className="w-full rounded-xl border border-slate-200 bg-slate-50/70 p-3 font-mono text-xs text-slate-900 placeholder:text-slate-400 focus:border-sky-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-900/70 dark:text-zinc-100"
              />
            </>
          )}

          {mode === 'manual' && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-zinc-400">
                  平台 *
                </label>
                <select
                  value={mPlatform}
                  onChange={(e) => setMPlatform(e.target.value as BenchmarkPlatform)}
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                >
                  <option value="xiaohongshu">小红书</option>
                  <option value="douyin">抖音</option>
                  <option value="youtube">YouTube</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-zinc-400">
                  账号昵称 *
                </label>
                <input
                  value={mName}
                  onChange={(e) => setMName(e.target.value)}
                  placeholder="例如：阿明讲AI口播"
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-zinc-400">
                  账号 ID / 抖音号 / 小红书号
                </label>
                <input
                  value={mHandle}
                  onChange={(e) => setMHandle(e.target.value)}
                  placeholder="可选，用于去重与检索"
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-zinc-400">
                  主页链接
                </label>
                <input
                  value={mUrl}
                  onChange={(e) => setMUrl(e.target.value)}
                  placeholder="https://www.xiaohongshu.com/user/profile/..."
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-zinc-400">
                  粉丝数（支持填 2.8万 / 35k / 28000）
                </label>
                <input
                  value={mFollowers}
                  onChange={(e) => setMFollowers(e.target.value)}
                  placeholder="例如：2.6万"
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-zinc-400">
                  获赞与收藏总数（算赞粉比很关键）
                </label>
                <input
                  value={mLikes}
                  onChange={(e) => setMLikes(e.target.value)}
                  placeholder="例如：18.5万"
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-zinc-400">
                  细分赛道
                </label>
                <select
                  value={mNiche}
                  onChange={(e) => setMNiche(e.target.value as BenchmarkNiche)}
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                >
                  <option value="ai_tools">AI 效率工具</option>
                  <option value="ai_talk">AI 口播拆解</option>
                  <option value="productivity">科研 / 办公效率</option>
                  <option value="ai_share">分享 AI 实战</option>
                  <option value="other">其他</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-zinc-400">
                  内容形态
                </label>
                <select
                  value={mFormat}
                  onChange={(e) => setMFormat(e.target.value as BenchmarkFormat)}
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                >
                  <option value="talking_head">真人出镜口播</option>
                  <option value="screen_demo">录屏实操演示</option>
                  <option value="image_text">图文 / 清单卡片</option>
                  <option value="mixed">混合形态</option>
                </select>
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-zinc-400">
                  主页简介 / 人设定位
                </label>
                <input
                  value={mBio}
                  onChange={(e) => setMBio(e.target.value)}
                  placeholder="粘贴该博主主页签名，便于自动拆解定位"
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                />
              </div>
              <div className="sm:col-span-2 grid grid-cols-1 gap-2 rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 sm:grid-cols-3 dark:border-zinc-800 dark:bg-zinc-900/50">
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-[11px] font-medium text-slate-600 dark:text-zinc-400">
                    顺手记一条他的代表爆款标题（可选）
                  </label>
                  <input
                    value={mPostTitle}
                    onChange={(e) => setMPostTitle(e.target.value)}
                    placeholder="例如：别再乱装插件了！这 3 个免费 AI 神器每天省 2 小时"
                    className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-950"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-600 dark:text-zinc-400">
                    该条点赞数
                  </label>
                  <input
                    value={mPostLikes}
                    onChange={(e) => setMPostLikes(e.target.value)}
                    placeholder="例如：8500"
                    className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-950"
                  />
                </div>
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-zinc-400">
                  初筛笔记（为什么值得对标）
                </label>
                <textarea
                  value={mNote}
                  onChange={(e) => setMNote(e.target.value)}
                  rows={2}
                  placeholder="例如：前 3 秒节奏极快、左下角人像 + 大屏演示很像我的风格"
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                />
              </div>
            </div>
          )}

          {mode === 'youtube' && (
            <div className="space-y-3">
              <div className="rounded-xl border border-rose-200/80 bg-rose-50/60 p-3 text-xs text-rose-900 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
                粘贴任意 YouTube 频道链接、`@handle` 或 `UC...` 频道 ID，工作台将自动抓取订阅数、简介与最近 15 条视频的播放/点赞数据，自动算出爆款率和 5k–10w 黑马分（无需 API Key 也可运行）。
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700 dark:text-zinc-300">
                  YouTube 频道 URL / @handle / Channel ID *
                </label>
                <input
                  value={ytInput}
                  onChange={(e) => setYtInput(e.target.value)}
                  placeholder="例如：@ai_workflow_lab 或 https://www.youtube.com/@handle"
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700 dark:text-zinc-300">
                  赛道归类
                </label>
                <select
                  value={ytNiche}
                  onChange={(e) => setYtNiche(e.target.value as BenchmarkNiche)}
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                >
                  <option value="ai_tools">AI 效率工具</option>
                  <option value="ai_talk">AI 口播拆解</option>
                  <option value="productivity">科研 / 办公效率</option>
                  <option value="ai_share">分享 AI 实战</option>
                </select>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-end gap-2 border-t border-slate-200/80 px-5 py-3.5 dark:border-zinc-800">
          <button
            onClick={onClose}
            className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
          >
            取消
          </button>
          {mode === 'batch' && (
            <button
              onClick={handleBatchImport}
              disabled={submitting || !text.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-950"
            >
              {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
              解析并计算黑马分
            </button>
          )}
          {mode === 'manual' && (
            <button
              onClick={handleManualSubmit}
              disabled={submitting || !mName.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-950"
            >
              {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <PlusCircle className="h-3.5 w-3.5" />}
              收录进对标库
            </button>
          )}
          {mode === 'youtube' && (
            <button
              onClick={handleYouTubeSubmit}
              disabled={submitting || !ytInput.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
            >
              {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Youtube className="h-3.5 w-3.5" />}
              抓取频道并计算黑马分
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
