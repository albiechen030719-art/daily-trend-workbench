from __future__ import annotations

import json

import pytest

from app.db import Database
from app.ingest import InboxWatcher, MuseParseError, parse_muse


def test_parse_muse_json_csv_and_markdown():
    fenced = """```json
    {
      "items": [
        {
          "title": "DeepSeek releases fast reasoning weights",
          "title_zh": "DeepSeek 开源高速推理权重",
          "url": "https://twitter.com/deepseek_ai/status/19000000001?s=20",
          "external_url": "https://github.com/deepseek-ai/demo",
          "category": "ai",
          "likes": "4.2K",
          "reposts": 910,
          "views": "1.2M",
          "tags": ["DeepSeek", "OpenSource"]
        }
      ]
    }
    ```"""
    items = parse_muse(fenced)
    assert len(items) == 1
    assert items[0].author == "@deepseek_ai"
    assert items[0].metrics["likes"] == 4200
    assert items[0].metrics["views"] == 1200000
    assert items[0].category == "ai"

    csv_bom = (
        "\ufefftitle,url,likes,category,tags\n"
        '"Mac efficiency launcher v3","https://x.com/maker/status/19000000002",680,productivity,"Mac;Launcher"\n'
    ).encode("utf-8")
    csv_items = parse_muse(csv_bom, filename="muse.csv")
    assert len(csv_items) == 1
    assert csv_items[0].metrics["likes"] == 680
    assert csv_items[0].category == "productivity"

    markdown = """
## 开源项目
- [Awesome MCP Server](https://x.com/builder/status/19000000003) · @builder · 点赞 1.5K · 转发 320 · 浏览 8.5万
"""
    md_items = parse_muse(markdown, format="markdown")
    assert len(md_items) == 1
    assert md_items[0].category == "opensource"
    assert md_items[0].metrics["likes"] == 1500
    assert md_items[0].metrics["views"] == 85000

    with pytest.raises(MuseParseError):
        parse_muse("not valid content without links")


def test_inbox_watcher_processes_and_quarantines(database: Database):
    inbox = database.settings.inbox
    good = inbox / "x_good.json"
    bad = inbox / "x_bad.json"
    good.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "title": "Muse inbox test trend",
                        "url": "https://x.com/karpathy/status/19000000099",
                        "likes": 1200,
                        "category": "ai",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    bad.write_text("{broken json", encoding="utf-8")

    watcher = InboxWatcher(database)
    summary = watcher.scan()
    assert summary["processed"] == 1
    assert summary["failed"] == 1
    assert summary["total_new"] == 1
    assert not good.exists()
    assert not bad.exists()
    assert len(list((inbox / "processed").glob("*x_good.json"))) == 1
    assert len(list((inbox / "failed").glob("*x_bad.json"))) == 1
    assert len(list((inbox / "failed").glob("*x_bad.json.error.txt"))) == 1


def test_muse_parser_edge_cases_and_long_filename_recovery(database: Database):
    # CRLF fenced JSON
    crlf = '```json\r\n{"items":[{"title":"CRLF item","url":"https://x.com/u/status/19000002001","likes":10}]}\r\n```'
    assert len(parse_muse(crlf)) == 1

    # Markdown report with unrelated JSON metadata keeps real X posts
    mixed = """# 今日报告
```json
{"generated_by": "muse", "version": 2}
```
- [Real X AI post](https://x.com/karpathy/status/19000002002) · 点赞 900
"""
    parsed = parse_muse(mixed)
    assert len(parsed) == 1
    assert parsed[0].url == "https://x.com/karpathy/status/19000002002"

    # Non-finite float & lone surrogate raise MuseParseError (never unhandled 500)
    with pytest.raises(MuseParseError):
        parse_muse([{"title": "Bad", "url": "https://x.com/a/status/19000002003", "extra": float("inf")}])
    with pytest.raises(MuseParseError):
        parse_muse([{"title": "Bad \ud800", "url": "https://x.com/a/status/19000002004"}])

    # Overlong filename archives cleanly without exceeding POSIX NAME_MAX
    inbox = database.settings.inbox
    long_name = ("很长的文件名_" * 20) + ".json"
    (inbox / long_name).write_text(
        json.dumps([{"title": "Long name drop", "url": "https://x.com/u/status/19000002005", "likes": 42}]),
        encoding="utf-8",
    )
    summary = InboxWatcher(database).scan()
    assert summary["processed"] == 1
    assert summary["total_new"] == 1
    assert not (inbox / long_name).exists()


def test_muse_mixed_x_and_reddit_routing_and_resonance(database: Database):
    from app.db import queries
    from app.ingest import ingest_data

    shared_repo = "https://github.com/demo/local-agent-kit"
    mixed_drop = {
        "items": [
            {
                "platform": "x",
                "title": "Local Agent Kit trending on X",
                "url": "https://x.com/builder/status/19000003001",
                "external_url": shared_repo,
                "category": "opensource",
                "likes": 2100,
                "reposts": 420,
            },
            {
                "platform": "reddit",
                "subreddit": "LocalLLaMA",
                "title": "Local Agent Kit benchmark discussion",
                "url": "https://www.reddit.com/r/LocalLLaMA/comments/xyz987/local_agent_kit/",
                "external_url": shared_repo,
                "category": "ai",
                "score": 980,
                "comments": 240,
            },
        ]
    }
    res = ingest_data(database, mixed_drop)
    assert res["total_new"] == 2
    assert set(res["sources_updated"]) == {"x-muse-feed", "reddit-muse-feed"}

    with database.connect() as db:
        x_items = queries.list_items(db, days=2, platform="x")["items"]
        r_items = queries.list_items(db, days=2, platform="reddit")["items"]
        assert len(x_items) == 1
        assert len(r_items) == 1
        assert r_items[0]["source_id"] == "reddit-muse-feed"
        assert r_items[0]["metrics"]["score"] == 980
        assert r_items[0]["metrics"]["comments"] == 240
        assert "r/LocalLLaMA" in r_items[0]["tags"]
        # Both share external_url -> automatically form a 2-platform resonance cluster!
        clusters = queries.list_clusters(db, days=2, min_platforms=2)
        assert len(clusters) == 1
        assert set(clusters[0]["platforms"]) == {"x", "reddit"}

    # Markdown with Reddit link also parses cleanly
    md_reddit = "- [Awesome Selfhosted AI](https://www.reddit.com/r/selfhosted/comments/abc777/ai_tool/) · 赞同 620 · 评论 88\n"
    parsed_md = parse_muse(md_reddit, format="markdown")
    assert len(parsed_md) == 1
    assert parsed_md[0].platform == "reddit"
    assert parsed_md[0].metrics["score"] == 620
    assert parsed_md[0].metrics["comments"] == 88
