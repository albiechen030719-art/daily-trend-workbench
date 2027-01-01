import { useEffect, useRef, useState } from 'react';
import { Check, ClipboardCopy, FolderSync, Loader2, Sparkles, Upload, X } from 'lucide-react';
import { api } from '../api';
import type { InboxScanResult, IngestResult } from '../types';

interface Props {
  open: boolean;
  onClose: () => void;
  onImported: (result: IngestResult | InboxScanResult) => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

export function MuseImportModal({ open, onClose, onImported, onToast }: Props) {
  const [tab, setTab] = useState<'paste' | 'file' | 'prompt'>('paste');
  const [text, setText] = useState('');
  const [format, setFormat] = useState<'auto' | 'json' | 'csv' | 'markdown'>('auto');
  const [submitting, setSubmitting] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [prompt, setPrompt] = useState('');
  const [promptLoaded, setPromptLoaded] = useState(false);
  const [promptError, setPromptError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open && tab === 'prompt' && !promptLoaded) {
      setPromptError(null);
      api
        .musePrompt()
        .then((res) => {
          setPrompt(res.prompt);
          setPromptLoaded(true);
        })
        .catch((err) => {
          setPromptError(err instanceof Error ? err.message : '未能加载 docs/muse-x-prompt.md');
        });
    }
  }, [open, tab, promptLoaded]);

  if (!open) return null;

  const submitText = async () => {
    if (!text.trim()) return;
    setSubmitting(true);
    try {
      const res = await api.ingestText(text, format);
      onImported(res);
      setText('');
      onToast(`Muse X 导入成功：新增 ${res.total_new} 条，更新 ${res.total_updated} 条`);
      onClose();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '导入失败', 'err');
    } finally {
      setSubmitting(false);
    }
  };

  const uploadFile = async (file: File) => {
    setSubmitting(true);
    try {
      const res = await api.ingestFile(file);
      onImported(res);
      onToast(`文件 ${file.name} 导入成功：新增 ${res.total_new} 条，更新 ${res.total_updated} 条`);
      onClose();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '文件导入失败', 'err');
    } finally {
      setSubmitting(false);
    }
  };

  const scanInbox = async () => {
    setScanning(true);
    try {
      const res = await api.scanInbox();
      if (res.waiting) {
        onToast(`无法扫描 inbox/：${res.waiting}（请先在「数据源」中启用 X · Muse）`, 'err');
      } else if (res.processed || res.failed) {
        onImported(res);
        onToast(
          `扫描 inbox/ 完成：处理 ${res.processed || 0} 个文件（新增 ${res.total_new} 条），失败 ${res.failed || 0} 个`,
          res.failed ? 'err' : 'ok',
        );
      } else {
        onToast('inbox/ 文件夹暂无待导入的新文件');
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : '扫描失败', 'err');
    } finally {
      setScanning(false);
    }
  };

  const copyPrompt = async () => {
    if (!promptLoaded || !prompt) return;
    await navigator.clipboard.writeText(prompt);
    setCopied(true);
    onToast('已复制纯提示词（可直接粘贴给 Muse）');
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="fixed inset-0 bg-black/55 backdrop-blur-[2px]" onClick={onClose} />
      <div className="relative z-10 flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-950">
        <div className="flex items-center justify-between border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-zinc-950 dark:text-zinc-50">
              <Sparkles className="h-4 w-4 text-sky-500" />
              导入 X & Reddit · Muse 联合投喂通道
            </h2>
            <p className="mt-0.5 text-xs text-zinc-500 dark:text-zinc-400">
              同一份 JSON / CSV / Markdown 可同时包含 X 推文和 Reddit 帖子，自动分流并参与全平台共振聚类
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Tabs */}
        <div className="flex items-center justify-between border-b border-zinc-200 px-5 pt-2 dark:border-zinc-800">
          <div className="flex gap-1">
            {[
              { id: 'paste' as const, label: '粘贴 Muse 回复' },
              { id: 'file' as const, label: '拖拽 / 上传文件' },
              { id: 'prompt' as const, label: 'Muse 采集提示词 & inbox/' },
            ].map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`border-b-2 px-3 py-2 text-xs font-medium transition ${
                  tab === t.id
                    ? 'border-sky-500 text-sky-600 dark:text-sky-400'
                    : 'border-transparent text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
          <button
            onClick={scanInbox}
            disabled={scanning}
            className="mb-1.5 inline-flex items-center gap-1 rounded-lg border border-zinc-200 px-2.5 py-1 text-xs font-medium text-zinc-700 hover:bg-zinc-100 dark:border-zinc-800 dark:text-zinc-300 dark:hover:bg-zinc-900"
          >
            {scanning ? <Loader2 className="h-3 w-3 animate-spin" /> : <FolderSync className="h-3 w-3" />}
            扫描 inbox/
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5">
          {tab === 'paste' && (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs text-zinc-500 dark:text-zinc-400">
                  支持直接粘贴带 Markdown 代码块的 JSON、CSV 表格，或含 X 链接的 Markdown 列表
                </span>
                <select
                  value={format}
                  onChange={(e) => setFormat(e.target.value as typeof format)}
                  className="rounded-lg border border-zinc-200 bg-white px-2 py-1 text-xs dark:border-zinc-800 dark:bg-zinc-900"
                >
                  <option value="auto">格式：自动识别</option>
                  <option value="json">JSON</option>
                  <option value="csv">CSV</option>
                  <option value="markdown">Markdown</option>
                </select>
              </div>
              <textarea
                value={text}
                onChange={(e) => setText(e.target.value)}
                rows={11}
                placeholder={`在此粘贴 Muse 输出内容，例如：\n{\n  "items": [\n    {\n      "title": "New open-source AI agent",\n      "title_zh": "开源本地 AI Agent 发布",\n      "url": "https://x.com/handle/status/1234567890",\n      "external_url": "https://github.com/org/repo",\n      "category": "ai",\n      "likes": 2800,\n      "reposts": 540\n    }\n  ]\n}`}
                className="w-full rounded-xl border border-zinc-200 bg-zinc-50 p-3 font-mono text-xs text-zinc-900 outline-none focus:border-sky-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
              />
              <div className="flex justify-end gap-2">
                <button
                  onClick={onClose}
                  className="rounded-lg border border-zinc-200 px-3.5 py-2 text-xs font-medium text-zinc-600 hover:bg-zinc-100 dark:border-zinc-800 dark:text-zinc-300 dark:hover:bg-zinc-900"
                >
                  取消
                </button>
                <button
                  onClick={submitText}
                  disabled={submitting || !text.trim()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
                >
                  {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  解析并入库
                </button>
              </div>
            </div>
          )}

          {tab === 'file' && (
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragOver(true);
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragOver(false);
                const f = e.dataTransfer.files[0];
                if (f) uploadFile(f);
              }}
              onClick={() => fileRef.current?.click()}
              className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-12 text-center transition ${
                dragOver
                  ? 'border-sky-500 bg-sky-500/10'
                  : 'border-zinc-300 hover:border-sky-500/60 dark:border-zinc-700'
              }`}
            >
              <input
                ref={fileRef}
                type="file"
                accept=".json,.csv,.md,.txt"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) uploadFile(f);
                }}
              />
              {submitting ? (
                <Loader2 className="h-8 w-8 animate-spin text-sky-500" />
              ) : (
                <Upload className="h-8 w-8 text-zinc-400" />
              )}
              <p className="mt-3 text-sm font-medium text-zinc-800 dark:text-zinc-200">
                点击选择或拖拽 Muse 导出的文件到这里
              </p>
              <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
                支持 `.json` / `.csv` / `.md` / `.txt`（最大 8MB）
              </p>
              <p className="mt-4 rounded-lg bg-zinc-100 px-3 py-1.5 font-mono text-[11px] text-zinc-600 dark:bg-zinc-900 dark:text-zinc-400">
                提示：也可以直接把文件放进项目根目录的 inbox/ 文件夹，后台每分钟自动入库
              </p>
            </div>
          )}

          {tab === 'prompt' && (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs text-zinc-500 dark:text-zinc-400">
                  来自 <code className="rounded bg-zinc-100 px-1.5 py-0.5 dark:bg-zinc-900">docs/muse-x-prompt.md</code>
                </span>
                <button
                  onClick={copyPrompt}
                  disabled={!promptLoaded}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-zinc-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-zinc-700 disabled:opacity-40 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-300"
                >
                  {copied ? <Check className="h-3.5 w-3.5" /> : <ClipboardCopy className="h-3.5 w-3.5" />}
                  {copied ? '已复制' : '一键复制 Muse 提示词'}
                </button>
              </div>
              <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-xl border border-zinc-200 bg-zinc-50 p-4 font-mono text-xs leading-relaxed text-zinc-800 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200">
                {promptError ? `加载失败：${promptError}` : prompt || '加载中…'}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
