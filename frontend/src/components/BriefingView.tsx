import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Check, ClipboardCopy, Download, FileText, Loader2, RefreshCw } from 'lucide-react';
import { api } from '../api';

interface Props {
  date: string;
  days: number;
  refreshKey: number;
  onDateChange: (d: string) => void;
  onDaysChange: (d: number) => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

export function BriefingView({ date, days, refreshKey, onDateChange, onDaysChange, onToast }: Props) {
  const [report, setReport] = useState<{ date: string; days: number; text: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const effectiveDays = days > 0 ? days : 1;

  const loadBriefing = useCallback(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .briefingMarkdown({ date, days: effectiveDays })
      .then((text) => {
        if (!cancelled) setReport({ date, days: effectiveDays, text });
      })
      .catch((err) => {
        if (!cancelled) {
          const msg = err instanceof Error ? err.message : '生成早报失败';
          setError(msg);
          setReport(null);
          onToast(msg, 'err');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [date, effectiveDays, onToast]);

  useEffect(() => loadBriefing(), [loadBriefing, refreshKey]);

  const isFresh = Boolean(
    !loading && !error && report && report.date === date && report.days === effectiveDays,
  );

  const copyMd = async () => {
    if (!isFresh || !report) return;
    await navigator.clipboard.writeText(report.text);
    setCopied(true);
    onToast('已复制每日热点早报 Markdown');
    setTimeout(() => setCopied(false), 1800);
  };

  const downloadMd = () => {
    if (!isFresh || !report) return;
    const blob = new Blob([report.text], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `trend-briefing-${report.date}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-1.5 text-sm font-semibold text-zinc-900 dark:text-zinc-100">
            <FileText className="h-4 w-4 text-sky-500" />
            每日热点早报 Markdown（零 Key 离线实时生成）
          </h2>
          <p className="text-xs text-zinc-500">
            自动汇总跨平台共振主题、各平台高热精选与你的选题工作台笔记，一键复制到 Obsidian / Notion
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="date"
            value={date}
            onChange={(e) => onDateChange(e.target.value)}
            className="rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-800 dark:bg-zinc-900"
          />
          <select
            value={effectiveDays}
            onChange={(e) => onDaysChange(Number(e.target.value))}
            className="rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-800 dark:bg-zinc-900"
          >
            <option value={1}>当日 1 天</option>
            <option value={3}>近 3 天</option>
            <option value={7}>近 7 天</option>
          </select>
          <button
            onClick={copyMd}
            disabled={!isFresh}
            className="inline-flex items-center gap-1.5 rounded-lg bg-zinc-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-zinc-700 disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-950 dark:hover:bg-zinc-300"
          >
            {copied ? <Check className="h-3.5 w-3.5" /> : <ClipboardCopy className="h-3.5 w-3.5" />}
            {copied ? '已复制' : '复制 Markdown'}
          </button>
          <button
            onClick={downloadMd}
            disabled={!isFresh}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200"
          >
            <Download className="h-3.5 w-3.5" />
            导出 .md
          </button>
        </div>
      </div>

      <div className="surface-card rounded-2xl p-5">
        {loading ? (
          <div className="flex h-48 items-center justify-center text-sm text-zinc-500">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            正在生成 {date} 早报…
          </div>
        ) : error || !report ? (
          <div className="flex h-48 flex-col items-center justify-center gap-3 text-sm text-zinc-500">
            <AlertCircle className="h-6 w-6 text-rose-500" />
            <p>{error || '早报生成失败'}</p>
            <button
              onClick={loadBriefing}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 px-3 py-1.5 text-xs font-medium text-zinc-700 dark:border-zinc-800 dark:text-zinc-200"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              重新生成
            </button>
          </div>
        ) : (
          <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-zinc-800 dark:text-zinc-200">
            {report.text}
          </pre>
        )}
      </div>
    </div>
  );
}
