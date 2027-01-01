from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from app.api import system
from app.models import Preferences
from app.pipeline import ai
from app.pipeline.humanizer_rules import VIDEO_RULES, safe_spoken_text, spoken_length, video_issue


@pytest.fixture
def agy(tmp_path, monkeypatch):
    # Use a real subprocess with the same envelope as "agy --output-format json".
    executable = tmp_path / "agy"
    executable.write_text(
        f"#!{sys.executable}\n"
        + r"""
import json, os, sys, time
from pathlib import Path

args = sys.argv[1:]
model = args[args.index("--model") + 1]
system, payload = args[args.index("-p") + 1].split("\n", 1)
data = json.loads(payload)
Path(__file__).with_suffix(".json").write_text(json.dumps({
    "args": args, "cwd": os.getcwd(), "env": list(os.environ),
    "data": data, "system": system, "model": model, "stdin": sys.stdin.read(),
}))
if model == "fail":
    sys.exit("sensitive-stderr")
if model == "timeout":
    time.sleep(30)
if model == "invalid":
    print(json.dumps({"status": "SUCCESS", "response": '{"title": "private-output"}'}))
    sys.exit()
if "style" in data:
    result = {
        "title": "离线转写真能省下 30 分钟？",
        "angle": data["angle_hint"] or "比较手工校对时间",
        "hook": "这段录音里有三个人同时说话。",
        "structure_type": "工具实测型",
        "sections": [{"heading": "交叉发言", "bullets": ["先听第 8 秒。"]}],
        "cta": "再用同一段录音做一次盲测。",
    }
    if data["style"] == "video":
        result.update(pain_point="人声混到一起。", attraction="重听交叉发言。",
                      spoken_script="你听听，AI 认出谁了呀？" * 28, estimated_seconds=590,
                      sections=[])
else:
    result = {"title_zh": "离线转写", "summary": "识别交叉发言", "why_trending": "证据不足", "tags": ["ASR"]}
print(json.dumps({"status": "SUCCESS", "response": "```json\n" + json.dumps(result) + "\n```"}))
"""
    )
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("LLM_API_KEY", "fake-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")
    assert ai.gemini_cli_path() == str(executable)
    return executable.with_suffix(".json")


@pytest.fixture
def item(client):
    return client.post(
        "/api/items/manual",
        json={"title": "离线会议 ASR", "note": "实测多人发言", "user_tags": ["对照组"]},
    ).json()


def test_cli_settings_persist_and_respect_explicit_engine(client, agy, settings):
    health = client.get("/api/health").json()
    assert health["gemini_cli_available"] and health["ai_configured"]
    assert health["effective_ai_backend"] == "gemini_cli"
    assert "gemini_app_available" in health
    values = {"ai_backend": "gemini_cli", "gemini_cli_model": "gemini-4-neon-medium"}
    assert client.patch("/api/settings", json=values).status_code == 200
    cfg = client.get("/api/settings").json()
    assert values.items() <= cfg.items() and not cfg["llm_key_configured"]
    assert client.app.state.db.preferences().gemini_cli_model == values["gemini_cli_model"]
    for patch in (
        {"voice_samples": "字" * 4001},
        {"ai_backend": "bogus"},
        {"gemini_cli_model": "abc --flag"},
        {"gemini_cli_model": "x" * 81},
    ):
        assert client.patch("/api/settings", json=patch).status_code == 422
    for backend in ("offline", "llm_api"):
        cfg = client.patch("/api/settings", json={"ai_backend": backend}).json()
        assert cfg["effective_ai_backend"] == "offline" and not cfg["ai_configured"]
    settings = replace(
        settings, llm_api_key="key", llm_model="model", llm_api_base="https://example.com"
    )
    assert ai.effective_settings(settings, Preferences())["effective_ai_backend"] == "llm_api"
    assert (
        ai.effective_settings(settings, Preferences(**values))["effective_ai_backend"]
        == "gemini_cli"
    )
    assert not agy.exists()


def test_cli_outline_context_and_variety(client, agy, item, monkeypatch):
    item.update(
        transcript="第八秒交叉发言",
        cluster_items=[
            {
                "title": "开源 ASR",
                "platform": "github",
                "summary": "离线识别",
                "note": "private-peer",
            }
        ],
    )
    monkeypatch.setattr("app.api.items.get_item", lambda *_: item)
    client.patch("/api/settings", json={"gemini_cli_model": "gemini-4-neon-low"})
    url = f"/api/items/{item['id']}/outline"
    previous = {"angle": "旧角度", "headings": ["旧标题"], "structure_type": "行业拆解型"}
    params = {"style": "article", "angle_hint": "小白上手", "variety": True}
    response = client.post(url, params=params, json=previous)
    assert response.status_code == 200
    result = response.json()
    assert result["mode"] == "gemini_cli" and result["style"] == "article"
    assert result["structure_type"] == "工具实测型" and result["angle"] == "小白上手"
    assert len(result["sections"]) == 1
    call = json.loads(agy.read_text())
    assert Path(call["cwd"]).samefile(tempfile.gettempdir())
    assert not {"LLM_API_KEY", "GITHUB_TOKEN"} & set(call["env"])
    assert "--sandbox" in call["args"] and "--disable-slash-commands" in call["args"]
    assert call["model"] == "gemini-4-neon-low" and call["stdin"] == ""
    assert "全新角度" in call["system"] and "严禁固定四段式" in call["system"]
    data = call["data"]
    assert data["previous"] == previous and data["variety"] is True
    assert "metrics" not in data and "platform" not in data
    assert (
        data["related_facts"][0]["excerpt"] == "离线识别" and "private-peer" not in agy.read_text()
    )
    for key in ("note", "user_tags", "transcript", "is_manual"):
        assert data[key] == item[key]
    assert client.post(url, params={"angle_hint": "字" * 201}).status_code == 422
    assert client.post(url, params={"style": "bad"}).status_code == 422


def test_gemini_prompt_fetches_article_and_excludes_platform_metrics(client, item, monkeypatch):
    async def fake_fetch(_client, _item):
        return (
            "https://example.com/post",
            "原帖详细拆解了本地缓存排查过程和实测复现步骤，没有平台分数。",
        )

    monkeypatch.setattr(ai, "fetch_source_article", fake_fetch)
    client.patch("/api/settings", json={"voice_samples": "咱就说，这样听得清吗？"})
    res = client.post(
        f"/api/items/{item['id']}/gemini-prompt",
        headers={"X-Workbench-Client": "web"},
        json={"note": "重点讲对普通用户的影响", "angle_hint": "白话科普"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["fetched_article"] is True
    assert body["source_url"] == "https://example.com/post"
    assert "原帖详细拆解了本地缓存排查过程" in body["prompt"]
    assert "白话科普" in body["prompt"]
    assert VIDEO_RULES in body["prompt"] and "咱就说，这样听得清吗？" in body["prompt"]
    assert "不复用" in body["prompt"] and "痛点" in body["prompt"]
    assert "绝对不要提 X、Reddit、Hacker News" in body["prompt"]


def test_cli_summary_is_cached_and_excludes_notes(client, agy, item):
    url = f"/api/items/{item['id']}/summarize"
    summary = client.post(url).json()
    assert summary["summary"] == "识别交叉发言" and not summary["cached"]
    payload = json.loads(agy.read_text())["data"]
    assert "note" not in payload and "user_tags" not in payload
    agy.unlink()
    assert client.post(url).json()["cached"] and not agy.exists()


@pytest.mark.parametrize("model", ["fail", "invalid", "timeout"])
def test_cli_errors_and_timeout_are_sanitized(client, agy, item, model, monkeypatch):
    monkeypatch.setattr(ai, "CLI_TIMEOUT", 1)
    client.patch("/api/settings", json={"gemini_cli_model": model})
    res = client.post(f"/api/items/{item['id']}/outline")
    assert res.status_code == 502 and agy.exists()
    assert "sensitive-stderr" not in res.text and "private-output" not in res.text
    if model == "timeout":
        assert "超时" in res.text


def test_open_gemini_is_fixed_and_csrf_protected(client, monkeypatch, tmp_path):
    path = tmp_path / "Gemini.app"
    monkeypatch.setattr(system, "GEMINI_APP", path)
    run = Mock()
    monkeypatch.setattr(system.subprocess, "run", run)
    url = "/api/system/open-gemini-app"
    assert client.post(url).status_code == 404
    path.mkdir()
    headers = {"Origin": "http://127.0.0.1:8765"}
    assert client.post(url, headers=headers).status_code == 403
    assert client.post(url, json={"path": "other"}).status_code == 422
    assert client.post(url + "?app=other").status_code == 422
    run.assert_not_called()
    headers["X-Workbench-Client"] = "web"
    assert client.post(url, headers=headers).json() == {"opened": True}
    run.assert_called_once()
    assert run.call_args.args[0] == ["/usr/bin/open", "-a", str(path)]


async def test_external_outline_compatible_without_structure_type(database, agy):
    import httpx

    from app.db import Database

    settings = replace(
        database.settings,
        llm_api_key="test-key",
        llm_api_base="https://test.example/v1",
        llm_model="test-model",
    )

    def reply(request):
        assert request.url == "https://test.example/v1/chat/completions"
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        assert data["note"] == "从脚本计时切入"
        assert data["angle_hint"] == "做对比"
        assert "raw_payload" not in data
        outline = {
            "title": "两条脚本谁更快？",
            "pain_point": "跑一遍不能说明问题。",
            "attraction": "冷启动要单独计时。",
            "spoken_script": "冷启动到底需要多久？" * 30,
            "hook": "开始计时",
            "angle": "同时运行",
            "sections": [{"heading": "计时", "bullets": ["先记录冷启动"]}],
            "cta": "再跑一次",
        }
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(outline)}}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        result = await ai.AIClient(Database(settings), client).outline_item(
            {"note": "从脚本计时切入", "raw_payload": "private"},
            angle_hint="做对比",
        )
    assert result["mode"] == "ai" and result["structure_type"] == ""
    assert result["estimated_seconds"] == 60
    assert not agy.exists()


def test_voice_samples_persist_and_only_reach_spoken_prompts(client, item, agy):
    sample = "咱就说。\n你再听一下。"
    assert client.get("/api/settings").json()["voice_samples"] == ""
    assert client.patch("/api/settings", json={"voice_samples": sample}).status_code == 200
    assert client.get("/api/settings").json()["voice_samples"] == sample
    assert "voice_samples" not in client.get("/api/health").json()
    url = f"/api/items/{item['id']}"
    before = client.get(url).json()
    response = client.post(url + "/outline?style=video")
    assert response.status_code == 200
    result = response.json()
    assert result["pain_point"] == "人声混到一起。"
    assert result["attraction"] == "重听交叉发言。"
    assert spoken_length(result["spoken_script"]) == 280
    assert result["estimated_seconds"] == 62 and result["sections"] == []
    assert client.get(url).json() == before
    call = json.loads(agy.read_text())
    assert call["data"]["voice_samples"] == sample
    assert VIDEO_RULES in call["system"] and "不复用" in call["system"]
    prompt = client.post(url + "/gemini-prompt", json={"outline": result}).json()["prompt"]
    assert result["spoken_script"] in prompt and sample in prompt
    for endpoint in ("/outline?style=article", "/summarize"):
        assert client.post(url + endpoint).status_code == 200
        assert "voice_samples" not in json.loads(agy.read_text())["data"]
    assert client.patch("/api/settings", json={"voice_samples": ""}).status_code == 200
    assert client.get("/api/settings").json()["voice_samples"] == ""


def test_legacy_outline_defaults_and_video_duration():
    old = ai.Outline(title="旧稿", hook="开场", angle="角度", cta="收尾")
    assert old.sections == [] and old.spoken_script == "" and old.estimated_seconds == 0
    for supplied, expected in [(0, 60), (62, 62), (599, 60)]:
        updated = ai.Outline.model_validate(
            {
                **old.model_dump(),
                "spoken_script": "字。" * 270,
                "estimated_seconds": supplied,
            }
        )
        assert updated.estimated_seconds == expected


@pytest.mark.parametrize(
    "bad",
    [
        "不仅省事，而且更快",
        "首先得说",
        "核心在于",
        "Reddit",
        "r/AI",
        "Hacker News",
        "X 博主",
        "1.2 万赞",
        "两万浏览",
        "300 Stars",
        "【开场】",
        "**标题**",
        "00:15",
        "点赞收藏",
    ],
)
def test_spoken_filter(bad):
    assert not safe_spoken_text(bad)
    assert safe_spoken_text("你得再花三分钟对一遍。")


def test_rewrites_short_script_once_and_rejects_repeated_violations(client, agy, item, monkeypatch):
    draft = ai.Outline(
        title="选题",
        hook="开场",
        angle="角度",
        cta="结尾",
        pain_point="麻烦",
        attraction="办法",
        spoken_script="开口太短了。",
    ).model_dump()
    good = {**draft, "spoken_script": "你听听，AI 认出谁了呀？" * 28}
    generate = AsyncMock(side_effect=[draft, good, draft, {**good, "pain_point": "热帖"}])
    monkeypatch.setattr(client.app.state.ai, "_generate", generate)
    url = f"/api/items/{item['id']}/outline"
    assert client.post(url).json()["spoken_script"] == good["spoken_script"]
    assert "有效字数" in generate.await_args.args[1]
    assert client.post(url).status_code == 502
    assert generate.await_count == 4


async def test_readme_omits_embedded_images_before_truncation():
    import httpx

    body = '<img src="data:image/png;base64,' + "A" * 9000 + '">' + "这才是正文。" * 30
    transport = httpx.MockTransport(lambda _: httpx.Response(200, text=body))
    async with httpx.AsyncClient(transport=transport) as client:
        _, article = await ai.fetch_source_article(client, {"url": "https://github.com/abc/def"})
    assert "这才是正文。" in article and "base64" not in article


def test_long_sentences_require_a_rewrite():
    draft = ai.Outline(
        title="选题",
        hook="开场",
        angle="视角",
        cta="收尾",
        pain_point="麻烦",
        attraction="办法",
        spoken_script="字" * 30 + "。" + ("字" * 15 + "。") * 14,
    )
    assert "第1句30字" in video_issue(draft.model_dump())


def test_sentence_draft_becomes_one_readable_script():
    outline = ai.Outline.model_validate(
        {
            "title": "选题",
            "hook": "开场",
            "angle": "角度",
            "cta": "结尾",
            "pain_point": "麻烦",
            "attraction": "办法",
            "spoken_script": [" 你能找到原来的页码吗？", "这次让它把页码也写上"] * 12,
        }
    )
    assert outline.spoken_script == "你能找到原来的页码吗？这次让它把页码也写上。" * 12
    assert video_issue(outline.model_dump()) == ""
    assert outline.estimated_seconds == round(spoken_length(outline.spoken_script) / 4.5)


def test_join_does_not_add_period_after_a_pause():
    assert ai.Outline.join_sentences(
        ["查表的时候，", "记得再看一眼。", "你就问它：", "原文在哪？"]
    ) == ("查表的时候，记得再看一眼。你就问它：原文在哪？")
