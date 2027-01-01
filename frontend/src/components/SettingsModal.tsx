import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  CircleDashed,
  Loader2,
  RefreshCw,
  Save,
  Settings,
  ShieldCheck,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { AiBackend, AppSettings, SettingsPatch } from '../types';

const ENGINES = {
  auto: '自动',
  gemini_cli: '本机 Gemini CLI',
  llm_api: '外部 LLM API',
  offline: '仅离线模板',
};
const GEMINI_MODELS = [
  'gemini-4-carbon-low', 'gemini-4-carbon-medium', 'gemini-4-neon-low', 'gemini-4-neon-medium',
];

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved: (settings: AppSettings) => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

const WRITABLE_KEYS: Array<keyof SettingsPatch> = [
  'schedule_enabled',
  'schedule_interval_hours',
  'schedule_hour',
  'schedule_minute',
  'inbox_poll_seconds',
  'retention_days',
  'ai_backend',
  'gemini_cli_model',
  'voice_samples',
  'llm_api_base',
  'llm_model',
  'muted_keywords',
  'auto_summarize_top_n',
];

export function SettingsModal({ open, onClose, onSaved, onToast }: Props) {
  const [cfg, setCfg] = useState<AppSettings | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [muteInput, setMuteInput] = useState('');
  const initialRef = useRef<AppSettings | null>(null);

  const loadSettings = useCallback(() => {
    setCfg(null);
    setLoadError(null);
    setLoading(true);
    api
      .settings()
      .then((data) => {
        initialRef.current = data;
        setCfg(data);
      })
      .catch((err) => {
        const msg = err instanceof Error ? err.message : '加载配置失败';
        setLoadError(msg);
        onToast(msg, 'err');
      })
      .finally(() => setLoading(false));
  }, [onToast]);

  useEffect(() => {
    if (open) {
      loadSettings();
    } else {
      setCfg(null);
      setLoadError(null);
      initialRef.current = null;
    }
  }, [open, loadSettings]);

  if (!open) return null;

  const save = async () => {
    if (!cfg || !initialRef.current) return;
    const patch: SettingsPatch = {};
    for (const key of WRITABLE_KEYS) {
      const curr = cfg[key];
      const prev = initialRef.current[key];
      const changed = Array.isArray(curr)
        ? JSON.stringify(curr) !== JSON.stringify(prev)
        : curr !== prev;
      if (changed) {
        (patch as Record<string, unknown>)[key] = curr;
      }
    }
    if (Object.keys(patch).length === 0) {
      onClose();
      return;
    }
    setSaving(true);
    try {
      const updated = await api.patchSettings(patch);
      initialRef.current = updated;
      setCfg(updated);
      onSaved(updated);
      onToast('设置已保存并立即生效');
      onClose();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '保存失败', 'err');
    } finally {
      setSaving(false);
    }
  };

  const addMuteKeyword = () => {
    if (!cfg) return;
    const word = muteInput.trim();
    if (!word) return;
    const exists = (cfg.muted_keywords || []).some((k) => k.toLowerCase() === word.toLowerCase());
    if (!exists) {
      setCfg({ ...cfg, muted_keywords: [...(cfg.muted_keywords || []), word] });
    }
    setMuteInput('');
  };

  const removeMuteKeyword = (word: string) => {
    if (!cfg) return;
    setCfg({ ...cfg, muted_keywords: (cfg.muted_keywords || []).filter((k) => k !== word) });
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="fixed inset-0 bg-black/55 backdrop-blur-[2px]" onClick={onClose} />
      <div className="relative z-10 max-h-[calc(100dvh-2rem)] w-full max-w-xl overflow-y-auto rounded-2xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-950">
        <div className="flex items-center justify-between border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
          <h2 className="flex items-center gap-2 text-base font-semibold text-zinc-950 dark:text-zinc-50">
            <Settings className="h-4 w-4 text-sky-500" />
            工作台调度与可选增强配置
          </h2>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {loading ? (
          <div className="flex h-44 items-center justify-center text-sm text-zinc-500">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            加载配置…
          </div>
        ) : loadError || !cfg ? (
          <div className="flex h-44 flex-col items-center justify-center gap-3 text-sm text-zinc-500">
            <AlertCircle className="h-6 w-6 text-rose-500" />
            <p>{loadError || '无法加载设置'}</p>
            <button
              onClick={loadSettings}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 px-3 py-1.5 text-xs font-medium text-zinc-700 dark:border-zinc-800 dark:text-zinc-200"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              重试
            </button>
          </div>
        ) : (
          <div className="space-y-5 p-5">
            {/* Schedule */}
            <div className="space-y-3 rounded-xl border border-zinc-200 p-4 dark:border-zinc-800">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-sm font-medium text-zinc-900 dark:text-zinc-100">自动全量抓取</div>
                  <div className="text-xs text-zinc-500">时区：{cfg.timezone}</div>
                </div>
                <input
                  type="checkbox"
                  checked={cfg.schedule_enabled}
                  onChange={(e) => setCfg({ ...cfg, schedule_enabled: e.target.checked })}
                  className="h-4 w-4 accent-sky-600"
                />
              </div>
              <div className="grid grid-cols-3 gap-3">
                <label className="text-xs text-zinc-500">
                  抓取频率
                  <select
                    value={cfg.schedule_interval_hours}
                    onChange={(e) => setCfg({ ...cfg, schedule_interval_hours: e.target.value === '2' ? 2 : 24 })}
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 dark:border-zinc-800 dark:bg-zinc-900"
                  >
                    <option value={2}>每 2 小时（双数点）</option>
                    <option value={24}>每天一次</option>
                  </select>
                </label>
                {cfg.schedule_interval_hours === 24 && <label className="text-xs text-zinc-500">
                  小时 (0-23)
                  <input
                    type="number"
                    min={0}
                    max={23}
                    value={cfg.schedule_hour}
                    onChange={(e) => setCfg({ ...cfg, schedule_hour: Number(e.target.value) })}
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-sm text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  />
                </label>}
                <label className="text-xs text-zinc-500">
                  分钟 (0-59)
                  <input
                    type="number"
                    min={0}
                    max={59}
                    value={cfg.schedule_minute}
                    onChange={(e) => setCfg({ ...cfg, schedule_minute: Number(e.target.value) })}
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-sm text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  />
                </label>
                <label className="text-xs text-zinc-500">
                  inbox/ 轮询(秒)
                  <input
                    type="number"
                    min={5}
                    max={86400}
                    value={cfg.inbox_poll_seconds}
                    onChange={(e) => setCfg({ ...cfg, inbox_poll_seconds: Number(e.target.value) })}
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-sm text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  />
                </label>
              </div>
              <label className="block text-xs text-zinc-500">
                自动清理旧条目天数（0 = 永久保留；已收藏/已标注/已进入选题流的条目永不清理）
                <input
                  type="number"
                  min={0}
                  max={3650}
                  value={cfg.retention_days}
                  onChange={(e) => setCfg({ ...cfg, retention_days: Number(e.target.value) })}
                  className="mt-1 w-36 rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-sm text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                />
              </label>
            </div>

            {/* AI engine */}
            <div className="space-y-3 rounded-xl border border-zinc-200 p-4 dark:border-zinc-800">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-medium text-zinc-900 dark:text-zinc-100">AI 脚本与摘要引擎</h3>
                <span className={`text-xs ${cfg.gemini_cli_available ? 'text-emerald-600 dark:text-emerald-400' : 'text-zinc-500'}`}>
                  Gemini CLI (agy) · {cfg.gemini_cli_available ? '已就绪' : '未检测到'}
                </span>
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="text-xs text-zinc-500">
                  生成引擎
                  <select
                    value={cfg.ai_backend}
                    onChange={(e) => setCfg({ ...cfg, ai_backend: e.target.value as AiBackend })}
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2 py-1.5 text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  >
                    {Object.entries(ENGINES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                  </select>
                </label>
                <label className="text-xs text-zinc-500">
                  Gemini CLI 模型
                  <select
                    value={cfg.gemini_cli_model || GEMINI_MODELS[0]}
                    onChange={(e) => setCfg({ ...cfg, gemini_cli_model: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2 py-1.5 text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  >
                    {cfg.gemini_cli_model && !GEMINI_MODELS.includes(cfg.gemini_cli_model) && (
                      <option>{cfg.gemini_cli_model}</option>
                    )}
                    {GEMINI_MODELS.map((model) => <option key={model}>{model}</option>)}
                  </select>
                </label>
              </div>
              <p className="text-[11px] leading-relaxed text-zinc-500">
                当前生效：{ENGINES[cfg.effective_ai_backend]} · Gemini 桌面端{cfg.gemini_app_available ? '已安装' : '未检测到'}。
                自动模式优先沿用已配置的外部 API，其次使用已登录的 agy，均不可用时使用离线模板。
                本机 CLI 仍会调用 Gemini 云端服务。
              </p>
              <div>
                <label htmlFor="voice-samples" className="text-xs font-medium text-zinc-700 dark:text-zinc-200">
                  我的口播语气样本（去 AI 味声音校准）
                </label>
                <textarea
                  id="voice-samples"
                  rows={4}
                  maxLength={4000}
                  value={cfg.voice_samples ?? ''}
                  onChange={(e) => setCfg({ ...cfg, voice_samples: e.target.value })}
                  aria-describedby="voice-help"
                  placeholder="粘贴 1～2 段自己平时录过的真实口播，保留自然停顿和口头禅。"
                  className="mt-1 w-full resize-y rounded-lg border border-zinc-200 bg-white px-3 py-2 text-sm leading-relaxed text-zinc-900 focus:border-sky-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                />
                <div className="mt-1 flex gap-3 text-[11px] leading-relaxed text-zinc-500 dark:text-zinc-400">
                  <p id="voice-help" className="flex-1">
                    AI 会模仿你的口头禅和断句节奏，减少 AI 味。生成口播时样本会发给所选引擎，也会随桌面端提示词复制。请删去隐私信息。
                  </p>
                  <span className="tabular-nums">{cfg.voice_samples?.length ?? 0}/4000</span>
                </div>
              </div>
              <div>
                <div className="text-[11px] text-zinc-500">
                  外部 API 留空时继承 .env，远程地址仅允许 HTTPS，本机可用 HTTP。
                </div>
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="text-xs text-zinc-500">
                  API Base URL 覆盖
                  <input
                    type="url"
                    value={cfg.llm_api_base}
                    onChange={(e) => setCfg({ ...cfg, llm_api_base: e.target.value })}
                    placeholder={cfg.env_llm_api_base || '继承 .env（如 https://api.openai.com/v1）'}
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-xs text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  />
                </label>
                <label className="text-xs text-zinc-500">
                  Model 覆盖
                  <input
                    type="text"
                    value={cfg.llm_model}
                    onChange={(e) => setCfg({ ...cfg, llm_model: e.target.value })}
                    placeholder={cfg.env_llm_model || '继承 .env（如 gpt-4o-mini）'}
                    className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-xs text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                  />
                </label>
              </div>
              <label className="block text-xs text-zinc-500">
                每次抓取后自动批量 AI 中文提炼 Top N 条（0 = 仅手动点击）
                <input
                  type="number"
                  min={0}
                  max={20}
                  value={cfg.auto_summarize_top_n ?? 0}
                  onChange={(e) => setCfg({ ...cfg, auto_summarize_top_n: Number(e.target.value) })}
                  className="mt-1 w-28 rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-sm text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                />
              </label>
            </div>

            {/* Muted Keywords (Noise Filtering) */}
            <div className="space-y-2.5 rounded-xl border border-zinc-200 p-4 dark:border-zinc-800">
              <div>
                <div className="text-sm font-medium text-zinc-900 dark:text-zinc-100">静音降噪词过滤</div>
                <div className="text-[11px] text-zinc-500">
                  包含这些关键词的新热点会在信息流与看板中自动折叠隐藏（已收藏或已入选题池的条目不受影响）
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {(cfg.muted_keywords || []).map((kw) => (
                  <span
                    key={kw}
                    className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-xs font-medium text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/12 dark:text-rose-300"
                  >
                    {kw}
                    <button
                      type="button"
                      onClick={() => removeMuteKeyword(kw)}
                      className="hover:text-rose-900 dark:hover:text-rose-100"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </span>
                ))}
                <input
                  value={muteInput}
                  onChange={(e) => setMuteInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      addMuteKeyword();
                    }
                  }}
                  placeholder="输入屏蔽词回车（如 crypto、抽奖）…"
                  className="min-w-[200px] flex-1 rounded-lg border border-zinc-200 bg-white px-2.5 py-1 text-xs outline-none focus:border-sky-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                />
              </div>
            </div>

            {/* Read-only .env Capabilities */}
            <div className="rounded-xl border border-zinc-200 bg-zinc-50 p-4 dark:border-zinc-800 dark:bg-zinc-900/50">
              <div className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold text-zinc-700 dark:text-zinc-300">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
                本地 .env 凭证状态（密钥永不入库、永不回传前端）
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                {[
                  { label: 'LLM API Key', ok: cfg.llm_key_configured, hint: '可选 · 外部 LLM API' },
                  { label: 'Reddit OAuth2', ok: cfg.reddit_configured, hint: '免费 · 解决匿名 403/429' },
                  { label: 'YouTube Data API', ok: cfg.youtube_configured, hint: '可选 · 补充播放/点赞数' },
                  { label: 'GitHub Token', ok: cfg.github_configured, hint: '可选 · 提升降级搜索配额' },
                  { label: 'MCP HTTP Token', ok: cfg.mcp_configured, hint: '可选 · 远程连接器鉴权，本机 stdio 无需令牌' },
                ].map((c) => (
                  <div
                    key={c.label}
                    className="flex items-start gap-2 rounded-lg border border-zinc-200/80 bg-white px-2.5 py-2 last:odd:col-span-2 dark:border-zinc-800 dark:bg-zinc-950"
                  >
                    <span className="sr-only">{c.ok ? '已配置' : '未配置'}</span>
                    {c.ok ? (
                      <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500" />
                    ) : (
                      <CircleDashed className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" />
                    )}
                    <div>
                      <div className="font-medium text-zinc-800 dark:text-zinc-200">{c.label}</div>
                      <div className="text-[11px] text-zinc-500">{c.hint}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex justify-end gap-2">
              <button
                onClick={onClose}
                className="rounded-lg border border-zinc-200 px-3.5 py-2 text-xs font-medium text-zinc-600 hover:bg-zinc-100 dark:border-zinc-800 dark:text-zinc-300 dark:hover:bg-zinc-900"
              >
                取消
              </button>
              <button
                onClick={save}
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
              >
                {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                保存设置
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
