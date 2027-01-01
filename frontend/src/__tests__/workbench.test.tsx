import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../api';
import { BenchmarksView } from '../components/BenchmarksView';
import { BriefingView } from '../components/BriefingView';
import { FeedView } from '../components/FeedView';
import { ItemDetailDrawer } from '../components/ItemDetailDrawer';
import { KanbanView } from '../components/KanbanView';
import { SettingsModal } from '../components/SettingsModal';
import { SourcesView } from '../components/SourcesView';
import type { AppSettings, TrendItem } from '../types';

function makeItem(overrides: Partial<TrendItem> = {}): TrendItem {
  return {
    id: 1,
    url: 'https://youtube.com/watch?v=abc123def45',
    canonical_url: 'https://youtube.com/watch?v=abc123def45',
    external_url: '',
    external_id: 'abc123def45',
    title: 'Sample AI Trend',
    title_zh: '示例 AI 热点',
    summary: '核心摘要内容',
    why_trending: '高赞讨论',
    author: 'tester',
    source_id: 'yt-fireship',
    source_name: 'Fireship',
    platform: 'youtube',
    category: 'ai',
    topics: ['ai', 'tech'],
    tags: ['LLM', 'Agent'],
    published_at: '2026-12-27T08:00:00Z',
    first_seen_at: '2026-12-27T08:00:00Z',
    last_seen_at: '2026-12-27T08:00:00Z',
    seen_count: 1,
    metrics: { views: 120000 },
    score_raw: 1200,
    score_normalized: 80,
    score_final: 82.5,
    trend_state: 'new',
    cluster_id: null,
    cluster_platform_count: 1,
    cluster_platforms: ['youtube'],
    cluster_title: null,
    workbench_status: 'inbox',
    note: '',
    user_tags: [],
    starred: false,
    created_at: '2026-12-27T08:00:00Z',
    updated_at: '2026-12-27T08:00:00Z',
    ai_summarized_at: null,
    content_snippet: 'snippet',
    has_transcript: false,
    transcript: null,
    cluster_items: [],
    ...overrides,
  };
}

describe('ItemDetailDrawer', () => {
  it('discards delayed transcript response after switching items (P0 race regression)', async () => {
    const itemA = makeItem({ id: 101, title_zh: '条目 A', note: '笔记 A', platform: 'youtube' });
    const itemB = makeItem({ id: 202, title_zh: '条目 B', note: '笔记 B', platform: 'x' });

    let resolveTranscript!: (val: { transcript: string; cached: boolean }) => void;
    const transcriptPromise = new Promise<{ transcript: string; cached: boolean }>((resolve) => {
      resolveTranscript = resolve;
    });

    vi.spyOn(api, 'getItem').mockImplementation(async (id) => (id === 101 ? itemA : itemB));
    vi.spyOn(api, 'fetchTranscript').mockReturnValue(transcriptPromise);
    const onItemUpdated = vi.fn();
    const onToast = vi.fn();

    const { rerender } = render(
      <ItemDetailDrawer
        itemId={101}
        aiConfigured={false}
        onClose={vi.fn()}
        onItemUpdated={onItemUpdated}
        onSelectItem={vi.fn()}
        onToast={onToast}
      />,
    );

    await screen.findByText('条目 A');
    fireEvent.click(screen.getByRole('button', { name: /提取字幕/ }));

    // Switch to item B before item A's transcript completes
    rerender(
      <ItemDetailDrawer
        itemId={202}
        aiConfigured={false}
        onClose={vi.fn()}
        onItemUpdated={onItemUpdated}
        onSelectItem={vi.fn()}
        onToast={onToast}
      />,
    );

    await screen.findByText('条目 B');
    const noteBox = screen.getByPlaceholderText(/记录切入角度/) as HTMLTextAreaElement;
    expect(noteBox.value).toBe('笔记 B');

    // Now resolve item A's stale transcript
    resolveTranscript({ transcript: 'stale transcript from A', cached: false });
    await waitFor(() => {
      expect(screen.getByText('条目 B')).toBeInTheDocument();
      expect((screen.getByPlaceholderText(/记录切入角度/) as HTMLTextAreaElement).value).toBe('笔记 B');
      expect(onItemUpdated).not.toHaveBeenCalled();
    });
  });

  it('labels CLI outlines and sends the previous angle for a fresh take', async () => {
    vi.spyOn(api, 'getItem').mockResolvedValue(makeItem());
    const outline = vi.spyOn(api, 'itemOutline').mockResolvedValue({
      mode: 'gemini_cli',
      style: 'article',
      structure_type: '工具实测型',
      title: '测试新工具',
      angle: '先看学习成本',
      hook: '需要几步才能跑通？',
      sections: [{ heading: '从零开始', bullets: ['先计时'] }],
      cta: '试试自己的文件。',
    });
    render(
      <ItemDetailDrawer itemId={1} aiConfigured onClose={vi.fn()} onItemUpdated={vi.fn()}
        onSelectItem={vi.fn()} onToast={vi.fn()} />,
    );
    expect(await screen.findByRole('button', { name: 'AI 中文提炼' })).toBeEnabled();
    fireEvent.change(screen.getByLabelText('自定义切入角度'), { target: { value: ' 小白上手 ' } });
    fireEvent.click(screen.getByRole('button', { name: '图文大纲' }));
    expect(await screen.findByText('Gemini CLI 定制')).toBeInTheDocument();
    expect(screen.getByText('工具实测型')).toBeInTheDocument();
    expect(screen.getByText('先计时')).toBeVisible();
    expect(screen.queryByText('查看节奏拆解')).not.toBeInTheDocument();
    expect(outline).toHaveBeenCalledWith(1, 'article', { angle_hint: '小白上手' });
    fireEvent.click(screen.getByRole('button', { name: '换个思路' }));
    await waitFor(() => expect(outline).toHaveBeenLastCalledWith(1, 'article', {
      angle_hint: '小白上手', variety: true,
      previous: { angle: '先看学习成本', structure_type: '工具实测型', headings: ['从零开始'] },
    }));
  });

  it('does not send an old note if the latest edit failed to save', async () => {
    vi.spyOn(api, 'getItem').mockResolvedValue(makeItem({ note: '旧笔记' }));
    vi.spyOn(api, 'patchItem').mockRejectedValue(new Error('保存失败'));
    const outline = vi.spyOn(api, 'itemOutline');
    const onToast = vi.fn();
    render(
      <ItemDetailDrawer itemId={1} aiConfigured onClose={vi.fn()} onItemUpdated={vi.fn()}
        onSelectItem={vi.fn()} onToast={onToast} />,
    );
    const input = await screen.findByDisplayValue('旧笔记');
    fireEvent.change(input, { target: { value: '新笔记' } });
    fireEvent.blur(input);
    fireEvent.click(screen.getByRole('button', { name: '精简口播稿' }));
    await waitFor(() => expect(onToast).toHaveBeenCalledWith(expect.stringContaining('最新笔记尚未保存'), 'err'));
    expect(outline).not.toHaveBeenCalled();
  });

  it('copies current material before opening Gemini and handles launch failure', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    try {
      vi.spyOn(api, 'getItem').mockResolvedValue(makeItem({
        note: '标注要点', transcript: '字幕第一句',
        cluster_items: [makeItem({ id: 2, platform: 'github', summary: '社区质疑', note: '其他笔记' })],
      }));
      vi.spyOn(api, 'itemGeminiPrompt').mockRejectedValue(new Error('offline'));
      vi.spyOn(api, 'settings').mockResolvedValue({ voice_samples: '我就爱这么说。' } as AppSettings);
      const open = vi.spyOn(api, 'openGeminiApp').mockResolvedValueOnce({ opened: true })
        .mockRejectedValueOnce(new Error('404'));
      const onToast = vi.fn();
      render(
        <ItemDetailDrawer itemId={1} aiConfigured={false} onClose={vi.fn()} onItemUpdated={vi.fn()}
          onSelectItem={vi.fn()} onToast={onToast} />,
      );
      const button = await screen.findByRole('button', { name: '发给 Gemini 桌面端' });
      fireEvent.change(screen.getByLabelText('自定义切入角度'), { target: { value: '对比竞品' } });
      fireEvent.click(button);
      await waitFor(() => expect(onToast).toHaveBeenCalledWith('已复制完整选题提示词并打开 Gemini 桌面端，直接 ⌘V 粘贴续聊'));
      expect(writeText.mock.invocationCallOrder[0]).toBeLessThan(open.mock.invocationCallOrder[0]);
      const prompt = writeText.mock.calls[0][0];
      for (const text of ['口播稿', '220～350', 'Humanizer-zh', '我就爱这么说。', '示例 AI 热点', '标注要点', '字幕第一句', '对比竞品']) {
        expect(prompt).toContain(text);
      }
      expect(prompt).not.toContain('120000');
      expect(prompt).not.toContain('其他笔记');
      fireEvent.click(button);
      await waitFor(() => expect(onToast).toHaveBeenCalledWith(expect.stringContaining('手动打开'), 'err'));
      writeText.mockRejectedValueOnce(new Error('denied'));
      fireEvent.click(button);
      await waitFor(() => expect(onToast).toHaveBeenCalledWith(expect.stringContaining('复制失败'), 'err'));
      expect(open).toHaveBeenCalledTimes(2);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('shows the teleprompter, keeps the breakdown folded and copies only spoken words', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    try {
      const script = '你听，谁在说话？AI 识别。'.repeat(28);
      vi.spyOn(api, 'getItem').mockResolvedValue(makeItem());
      vi.spyOn(api, 'itemOutline').mockResolvedValue({
        mode: 'gemini_cli', style: 'video', fetched_article: true,
        title: '仅供参考的标题', hook: '隐藏的开场', angle: '多人会议', cta: '隐藏的结尾',
        pain_point: '名字对不上。', attraction: '听回那段重叠的对话。',
        spoken_script: script, estimated_seconds: 62,
        sections: [{ heading: '重听', bullets: ['两人同时开口'] }],
      });
      render(
        <ItemDetailDrawer itemId={1} aiConfigured onClose={vi.fn()} onItemUpdated={vi.fn()}
          onSelectItem={vi.fn()} onToast={vi.fn()} />,
      );
      fireEvent.click(await screen.findByRole('button', { name: '精简口播稿' }));
      expect(await screen.findByText(script)).toBeVisible();
      for (const label of ['痛点', '吸引点', '名字对不上。', '听回那段重叠的对话。',
        'Gemini CLI 定制', '已读原帖正文', '约 62 秒 · 280 字']) {
        expect(screen.getByText(label)).toBeVisible();
      }
      expect(screen.queryByText('隐藏的开场')).not.toBeInTheDocument();
      const summary = screen.getByText('查看节奏拆解');
      expect(summary.closest('details')).not.toHaveAttribute('open');
      fireEvent.click(summary);
      expect(screen.getByText('两人同时开口')).toBeVisible();
      fireEvent.click(screen.getByRole('button', { name: '复制纯口播稿' }));
      expect(writeText).toHaveBeenCalledExactlyOnceWith(script);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('generates structured offline outline inside drawer', async () => {
    const item = makeItem({ id: 303, title_zh: '开源 Agent 框架' });
    vi.spyOn(api, 'getItem').mockResolvedValue(item);
    vi.spyOn(api, 'itemOutline').mockResolvedValue({
      mode: 'offline_template',
      style: 'video',
      title: '口播提纲：开源 Agent 框架',
      hook: '前 5 秒抛冲突',
      angle: '反常识实测',
      sections: [{ heading: '00:00 开场', bullets: ['看点一'] }],
      cta: '点赞关注',
    });

    render(
      <ItemDetailDrawer
        itemId={303}
        aiConfigured={false}
        onClose={vi.fn()}
        onItemUpdated={vi.fn()}
        onSelectItem={vi.fn()}
        onToast={vi.fn()}
      />,
    );

    await screen.findByText('开源 Agent 框架');
    fireEvent.click(screen.getByRole('button', { name: '精简口播稿' }));
    await screen.findByText('口播提纲：开源 Agent 框架');
    expect(screen.getByText('离线模板')).toBeInTheDocument();
  });
});

describe('SettingsModal', () => {
  it('saves only changed engine settings', async () => {
    const settings: AppSettings = {
      voice_samples: '以前的口播', ai_backend: 'auto', effective_ai_backend: 'gemini_cli', ai_configured: true,
      gemini_cli_available: true, gemini_app_available: true, gemini_cli_model: 'gemini-4-carbon-low',
      llm_key_configured: false, schedule_enabled: true, schedule_interval_hours: 24, schedule_hour: 8, schedule_minute: 0,
      inbox_poll_seconds: 60, retention_days: 0, llm_api_base: '', llm_model: '', muted_keywords: [],
      auto_summarize_top_n: 0, effective_llm_api_base: '', effective_llm_model: '',
      env_llm_api_base: '', env_llm_model: '', reddit_configured: false, youtube_configured: false,
      github_configured: false, mcp_configured: false, timezone: 'Asia/Shanghai',
    };
    vi.spyOn(api, 'settings').mockResolvedValue(settings);
    const save = vi.spyOn(api, 'patchSettings').mockResolvedValue(settings);
    render(<SettingsModal open onClose={vi.fn()} onSaved={vi.fn()} onToast={vi.fn()} />);
    expect(await screen.findByText('Gemini CLI (agy) · 已就绪')).toBeInTheDocument();
    fireEvent.change(screen.getByRole('combobox', { name: '生成引擎' }), { target: { value: 'gemini_cli' } });
    fireEvent.change(screen.getByRole('combobox', { name: 'Gemini CLI 模型' }), { target: { value: 'gemini-4-neon-medium' } });
    const voice = screen.getByLabelText('我的口播语气样本（去 AI 味声音校准）');
    expect(voice).toHaveValue('以前的口播');
    expect(voice).toHaveAttribute('maxlength', '4000');
    fireEvent.change(voice, { target: { value: '你听这儿。\n是不是快了点？' } });
    fireEvent.click(screen.getByRole('button', { name: '保存设置' }));
    await waitFor(() => expect(save).toHaveBeenCalledWith({
      ai_backend: 'gemini_cli', gemini_cli_model: 'gemini-4-neon-medium',
      voice_samples: '你听这儿。\n是不是快了点？',
    }));
  });
});

describe('BriefingView', () => {
  it('disables copy and export when next date fails to load (P1 stale export guard)', async () => {
    const mockBriefing = vi
      .spyOn(api, 'briefingMarkdown')
      .mockResolvedValueOnce('# 每日趋势简报 · 2026-12-27\n内容')
      .mockRejectedValueOnce(new Error('Network error'));

    const { rerender } = render(
      <BriefingView
        date="2026-12-27"
        days={1}
        refreshKey={0}
        onDateChange={vi.fn()}
        onDaysChange={vi.fn()}
        onToast={vi.fn()}
      />,
    );

    await screen.findByText(/2026-12-27/);
    expect(screen.getByRole('button', { name: /复制 Markdown/ })).toBeEnabled();

    rerender(
      <BriefingView
        date="2026-12-26"
        days={1}
        refreshKey={0}
        onDateChange={vi.fn()}
        onDaysChange={vi.fn()}
        onToast={vi.fn()}
      />,
    );

    await screen.findByText('Network error');
    expect(mockBriefing).toHaveBeenCalledTimes(2);
    expect(screen.getByRole('button', { name: /复制 Markdown/ })).toBeDisabled();
    expect(screen.getByRole('button', { name: /导出 \.md/ })).toBeDisabled();
  });
});

describe('KanbanView', () => {
  it('shows starred inbox column and real server totals', async () => {
    const starredInboxItem = makeItem({ id: 501, title_zh: '星标待整理条目', starred: true, workbench_status: 'inbox' });
    vi.spyOn(api, 'items').mockImplementation(async (params) => {
      if (params.workbench_status === 'inbox' && params.starred) {
        return { items: [starredInboxItem], total: 1, page: 1, page_size: 50, pages: 1 };
      }
      if (params.workbench_status === 'interested') {
        return { items: [makeItem({ id: 502, workbench_status: 'interested' })], total: 101, page: 1, page_size: 50, pages: 3 };
      }
      return { items: [], total: 0, page: 1, page_size: 50, pages: 0 };
    });

    render(
      <KanbanView
        refreshKey={0}
        onSelectItem={vi.fn()}
        onItemPatched={vi.fn()}
        onToast={vi.fn()}
      />,
    );

    await screen.findByText('星标待整理条目');
    expect(screen.getByText('星标待归类 · 收件箱')).toBeInTheDocument();
    expect(screen.getByText('101')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /加载更多/ })).toBeInTheDocument();
  });

  it('creates a 2-day manual topic and toggles strike-through completion', async () => {
    const dueSoon = new Date(Date.now() + 47 * 3600_000).toISOString();
    const createdManual = makeItem({
      id: 601,
      title: '自建限时两天选题',
      title_zh: '自建限时两天选题',
      source_id: 'manual-workbench',
      source_name: '自建选题',
      platform: 'rss',
      workbench_status: 'drafting',
      is_manual: true,
      due_at: dueSoon,
      completed_at: null,
    });

    vi.spyOn(api, 'items').mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 50,
      pages: 0,
    });
    const createSpy = vi.spyOn(api, 'createManualTopic').mockResolvedValue(createdManual);
    const patchSpy = vi.spyOn(api, 'patchItem').mockResolvedValue({
      ...createdManual,
      completed_at: new Date().toISOString(),
    });

    render(
      <KanbanView
        refreshKey={0}
        onSelectItem={vi.fn()}
        onItemPatched={vi.fn()}
        onToast={vi.fn()}
      />,
    );

    await waitFor(() => expect(screen.getByText(/自主添加选题/)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /自主添加选题/ }));

    const titleInput = screen.getByPlaceholderText(/输入你的选题标题/);
    fireEvent.change(titleInput, { target: { value: '自建限时两天选题' } });
    fireEvent.click(screen.getByRole('button', { name: /添加选题（限时 2 天）/ }));

    await waitFor(() =>
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          title: '自建限时两天选题',
          deadline_days: 2,
          workbench_status: 'drafting',
        }),
      ),
    );

    const heading = await screen.findByText('自建限时两天选题');
    expect(heading.className).not.toContain('line-through');
    expect(screen.getByText('自建选题')).toBeInTheDocument();
    expect(screen.getByText(/限时剩/)).toBeInTheDocument();

    // Click the 1-click completion button to strike through the title
    fireEvent.click(screen.getByRole('button', { name: '标记完成并划掉' }));
    await waitFor(() => expect(patchSpy).toHaveBeenCalledWith(601, { completed: true }));
    await waitFor(() => expect(screen.getByText('自建限时两天选题').className).toContain('line-through'));
  });
});

describe('FeedView', () => {
  it('renders clearable active cluster banner, muted notice, and multi-topic pills', () => {
    const ghAiItem = makeItem({
      id: 701,
      platform: 'github',
      category: 'opensource',
      topics: ['opensource', 'ai'],
      title: 'pingdotgg/t3code',
      title_zh: '',
      tags: ['Agent', 'TypeScript'],
    });
    const onClusterChange = vi.fn();

    render(
      <FeedView
        overview={null}
        itemsData={{ items: [ghAiItem], total: 1, muted_hidden: 3, page: 1, page_size: 30, pages: 1 }}
        clusters={[]}
        loading={false}
        date="2026-12-27"
        days={3}
        platform=""
        category=""
        trendState=""
        clusterId={99}
        sort="score"
        query=""
        includeMuted={false}
        page={1}
        focusedIndex={0}
        aiConfigured={false}
        batchSummarizing={false}
        onDateChange={vi.fn()}
        onDaysChange={vi.fn()}
        onPlatformChange={vi.fn()}
        onCategoryChange={vi.fn()}
        onTrendStateChange={vi.fn()}
        onClusterChange={onClusterChange}
        onSortChange={vi.fn()}
        onQueryChange={vi.fn()}
        onIncludeMutedChange={vi.fn()}
        onPageChange={vi.fn()}
        onFocusIndexChange={vi.fn()}
        onSelectItem={vi.fn()}
        onQuickPatch={vi.fn()}
        onOpenMuseImport={vi.fn()}
        onBatchSummarize={vi.fn()}
      />,
    );

    // Clearable cluster banner appears even when clusters=[]
    expect(screen.getByText(/正在聚焦共振主题：#99/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '清除主题聚焦' }));
    expect(onClusterChange).toHaveBeenCalledWith(null);

    // Muted hidden banner appears
    expect(screen.getByText(/已按静音词自动降噪隐藏 3 条热点/)).toBeInTheDocument();

    // Multi-topic badge renders both 开源项目 and AI 大模型 on GitHub item
    expect(screen.getAllByText('AI 大模型').length).toBeGreaterThanOrEqual(2);
  });
});

describe('BenchmarksView', () => {
  it('renders 5k-10w dark horse cards and opens detail teardown drawer', async () => {
    const sampleAccount = {
      id: 11,
      platform: 'xiaohongshu' as const,
      account_key: 'xiaohongshu:abc123',
      handle: 'ai_lab_01',
      name: '效率AI黑马实验室',
      profile_url: 'https://www.xiaohongshu.com/user/profile/abc123',
      avatar_url: '',
      bio: '每天分享一个免费 AI 效率工具和口播提效流程',
      niche: 'ai_tools' as const,
      content_format: 'talking_head' as const,
      followers: 28500,
      total_likes: 210000,
      video_count: 55,
      avg_views: 0,
      avg_likes: 4200,
      median_engagement: 4200,
      breakout_rate: 50,
      likes_to_followers: 7.4,
      views_to_followers: 0,
      dark_horse_score: 88.5,
      score_reasons: ['精准命中 5k–10w 起号黑马甜点区', '赞粉比高达 7.4x（强爆款体质）'],
      in_sweet_spot: true,
      status: 'candidate' as const,
      starred: false,
      tags: ['AI工具'],
      analysis: {},
      note: '',
      source_channel: 'text_import',
      last_post_at: '2026-12-28T08:00:00Z',
      last_synced_at: null,
      created_at: '2026-12-28T08:00:00Z',
      updated_at: '2026-12-28T08:00:00Z',
      posts: [
        {
          id: 91,
          account_id: 11,
          platform: 'xiaohongshu' as const,
          post_key: 'xiaohongshu:p91',
          external_id: 'p91',
          title: '别再乱装插件了！这 3 个免费 AI 工作流省下 3 小时',
          url: '',
          published_at: '2026-12-28',
          views: 0,
          likes: 8600,
          comments: 210,
          collects: 6200,
          shares: 0,
          duration_sec: 0,
          is_breakout: true,
          engagement_ratio: 0.56,
          idea_status: 'none' as const,
          summary: '',
          created_at: '2026-12-28T08:00:00Z',
          updated_at: '2026-12-28T08:00:00Z',
        },
      ],
    };

    vi.spyOn(api, 'benchmarksOverview').mockResolvedValue({
      total: 1,
      sweet_spot: 1,
      core: 0,
      watching: 0,
      starred: 0,
      total_posts: 1,
      breakout_posts: 1,
      saved_ideas: 0,
      by_platform: { xiaohongshu: 1 },
      by_status: { candidate: 1 },
      by_niche: { ai_tools: 1 },
      target_followers: { min: 5000, max: 100000 },
      search_presets: [
        {
          label: 'AI 效率工具',
          douyin: 'AI效率工具 博主',
          xiaohongshu: 'AI效率工具 宝藏工作流',
          youtube: 'AI productivity tools workflow',
        },
      ],
    });
    vi.spyOn(api, 'benchmarkAccounts').mockResolvedValue({
      accounts: [sampleAccount],
      total: 1,
      page: 1,
      page_size: 24,
      pages: 1,
    });
    vi.spyOn(api, 'getBenchmarkAccount').mockResolvedValue(sampleAccount);
    vi.spyOn(api, 'analyzeBenchmarkAccount').mockResolvedValue({
      analysis: {
        mode: 'offline',
        positioning: '正处于 28,500 粉 5k–10w 黑马甜点区',
        hook_formulas: ['数字清单 + 时间压缩型'],
        visual_style: '首图大字报痛点标题',
        monetization: 'AI 效率工具商单',
        strengths: ['赞粉比高达 7.4x'],
        watchouts: ['避免纯新闻搬运'],
        remake_ideas: [{ title: '实测 3 个免费 AI 工作流', hook: '前 3 秒痛点钩子', angle: '真人实操对比' }],
      },
      account: {
        ...sampleAccount,
        analysis: {
          mode: 'offline',
          positioning: '正处于 28,500 粉 5k–10w 黑马甜点区',
          hook_formulas: ['数字清单 + 时间压缩型'],
          visual_style: '首图大字报痛点标题',
          monetization: 'AI 效率工具商单',
          strengths: ['赞粉比高达 7.4x'],
          watchouts: ['避免纯新闻搬运'],
          remake_ideas: [{ title: '实测 3 个免费 AI 工作流', hook: '前 3 秒痛点钩子', angle: '真人实操对比' }],
        },
      },
    });

    render(<BenchmarksView aiConfigured={false} onToast={vi.fn()} />);

    await screen.findByText('效率AI黑马实验室');
    const scan = vi.spyOn(api, 'discoverOpenCLI').mockResolvedValue({
      scanned: 3, added: 1, updated: 0, posts: 2, warning: '',
    });
    fireEvent.click(screen.getByRole('button', { name: '采集小红书' }));
    await screen.findByText(/小红书用户扫描 3 条/);
    expect(scan).toHaveBeenCalledWith('xiaohongshu', 'AI工具');
    expect(screen.getByText('5k–10w 黑马区')).toBeInTheDocument();

    fireEvent.click(screen.getByText('效率AI黑马实验室'));
    await screen.findByText('对标账号深度拆解卡');
    fireEvent.click(screen.getByRole('button', { name: /一键生成对标拆解/ }));
    await screen.findByText(/正处于 28,500 粉 5k–10w 黑马甜点区/);
    expect(screen.getByText('实测 3 个免费 AI 工作流')).toBeInTheDocument();
  });
});

it('fetches only the OpenCLI source and shows connection failures', async () => {
  vi.spyOn(api, 'sources').mockResolvedValue({
    total: 1, sources: [{
      id: 'x-opencli-ai', platform: 'x', category: 'ai', name: 'X · OpenCLI', enabled: true,
      config: { mode: 'opencli', query: 'AI' }, last_fetched_at: null, last_status: 'idle',
      last_mode: null, last_error: null, consecutive_failures: 0, item_count_24h: 0,
      created_at: '', updated_at: '',
    }],
  });
  vi.spyOn(api, 'fetchRuns').mockResolvedValue({ runs: [] });
  const fetchOne = vi.spyOn(api, 'fetchOneSource').mockResolvedValue({
    id: 1, trigger: 'manual', status: 'failed', started_at: '', finished_at: '',
    total_fetched: 0, total_new: 0, total_updated: 0,
    details: { sources: [{ source_id: 'x-opencli-ai', platform: 'x', status: 'error',
      mode_used: 'opencli', item_count: 0, duration_ms: 50, error: '请连接 Chrome 扩展' }] },
  });
  render(<SourcesView refreshKey={0} onSourcesChanged={vi.fn()} onToast={vi.fn()} />);
  fireEvent.click(await screen.findByText('抓取 X'));
  expect(fetchOne).toHaveBeenCalledWith('x-opencli-ai');
  await screen.findByText('请连接 Chrome 扩展');
});
