"""Command-line interface for the same database and pipeline as the local server."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import secrets
import shlex
import shutil
import sys
from dataclasses import replace
from pathlib import Path

from dotenv import dotenv_values, set_key

from app.config import LOOPBACK_HOSTS, MIN_MCP_TOKEN_LENGTH, Settings
from app.connectors import http_client
from app.db import Database
from app.fetch import FetchConflict, FetchService
from app.ingest import ingest_data, read_drop
from app.models import PLATFORMS
from app.pipeline import refresh_pipeline
from app.pipeline.tagging import reindex_items


def _parser() -> argparse.ArgumentParser:
    parser=argparse.ArgumentParser(prog="workbench",description="Daily Trend Workbench · 本地趋势工作台")
    sub=parser.add_subparsers(dest="action",required=True)
    server=sub.add_parser("serve",help="Start the local API and scheduler")
    server.add_argument("--host")
    server.add_argument("--port",type=int,choices=range(1,65536),metavar="PORT")
    for command,help_text in (("fetch","Fetch enabled sources"),("doctor","Check every source without importing")):
        network=sub.add_parser(command,help=help_text)
        network.add_argument("--platform",choices=PLATFORMS)
        network.add_argument("--json",action="store_true",help="Print structured results")
    ingest=sub.add_parser("ingest",help="Import a Muse JSON, CSV, Markdown or text file in place")
    ingest.add_argument("file",type=Path)
    sub.add_parser("reindex", help="Recompute topics, automatic tags, scores and clusters offline")
    sub.add_parser("mcp-stdio", help="Run MCP over local stdin/stdout (no listener)")
    mcp_http = sub.add_parser("mcp-http", help="Serve authenticated MCP on a dedicated loopback port")
    mcp_http.add_argument("--host", choices=sorted(LOOPBACK_HOSTS), default="127.0.0.1")
    mcp_http.add_argument("--port", type=int, help="Override WORKBENCH_MCP_PORT (default 8766)")
    token = sub.add_parser("mcp-token", help="Create an MCP HTTP token in the workspace .env")
    token.add_argument("--rotate", action="store_true", help="Replace an existing token")
    return parser


def _mcp_token(settings: Settings, rotate: bool) -> None:
    """Use python-dotenv's atomic rewrite, keeping existing credentials private."""
    path = settings.root / ".env"
    key = "WORKBENCH_MCP_TOKEN"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("Refusing to update a symlink or non-regular .env file")
    if path.exists():
        path.chmod(0o600)
    existing = (dotenv_values(path).get(key) or "").strip()
    if rotate or len(existing) < MIN_MCP_TOKEN_LENGTH:
        set_key(path, key, secrets.token_urlsafe(32), quote_mode="never")
        action = "已更新"
    else:
        action = "已保留"
    path.chmod(0o600)
    print(f"{action} {key} → {path} (0600)。更新后请重启 MCP HTTP 服务。")
    if key in os.environ:
        print(f"注意：环境变量 {key} 会覆盖 .env。要使用文件中的值，请先 unset {key}。")

    uv = shutil.which("uv") or "uv"
    backend = str(settings.root / "backend")
    entry = {"type": "stdio", "command": uv,
             "args": ["run", "--directory", backend, "workbench", "mcp-stdio"]}
    print("Muse Code 本地配置（合并到 settings.json，无需令牌）")
    print(json.dumps({"schema_version": 1, "mcpServers": {"workbench": entry}},
                     ensure_ascii=False, indent=2))
    print("Meta Muse Desktop (Muse.app) · 在两个终端中分别运行")
    print(shlex.join([uv, "run", "--directory", backend, "workbench", "mcp-http"]))
    print(f"cloudflared tunnel --url http://127.0.0.1:{settings.mcp_port}")
    print("Streamable HTTP · https://<隧道域名>/mcp · Authorization: Bearer <令牌>")
    print("用以下命令复制令牌到 macOS 剪贴板，仅粘贴到连接器的凭证栏")
    copy = "from app.config import Settings; print(Settings.load().mcp_token, end='')"
    print(shlex.join([uv, "run", "--directory", backend, "python", "-c", copy]) + " | pbcopy")


def _mcp(settings: Settings, args: argparse.Namespace) -> None:
    if args.action == "mcp-token":
        _mcp_token(settings, args.rotate)
        return
    if args.action == "mcp-stdio":
        logging.basicConfig(level=logging.WARNING, stream=sys.stderr, force=True)
        from app.mcp_server import create_mcp_server

        create_mcp_server(settings).run(transport="stdio")
        return
    if not settings.mcp_configured:
        raise ValueError(
            f"WORKBENCH_MCP_TOKEN must contain at least {MIN_MCP_TOKEN_LENGTH} characters. "
            "Run 'workbench mcp-token' first."
        )
    if args.port is not None:
        settings = replace(settings, mcp_port=args.port)
    if settings.mcp_port == settings.port:
        raise ValueError("MCP needs a dedicated port different from WORKBENCH_PORT")
    import uvicorn

    from app.mcp_server import create_http_app

    uvicorn.run(create_http_app(settings), host=args.host, port=settings.mcp_port,
                access_log=False, proxy_headers=False)


def _print_report(report: dict,doctor: bool):
    if doctor:
        print("SQLite",report["database"])
        entries=report["sources"]
    else:
        entries=report["details"]["sources"]
    for row in entries:
        extra=" · ".join(str(row[k]) for k in ("channel_id","feed_title","format","error") if row.get(k))
        status=f"HTTP {row['http_status']}" if row.get("http_status") else ""
        print(f"{row['status']:15s} {row['source_id']:26s} {row['mode_used']:18s} "
              f"{row['item_count']:3d} items {row['duration_ms']:6d} ms {status} {extra}".rstrip())
    if doctor:
        print("Checked",len(entries),"sources ·",report["counts"])
    else:
        print(f"Run {report['id']} · {report['status']} · {report['total_fetched']} fetched, "
              f"{report['total_new']} new, {report['total_updated']} updated")


async def _network(db: Database,args: argparse.Namespace) -> int:
    async with http_client() as client:
        service=FetchService(db,client)
        doctor=args.action=="doctor"
        if doctor:
            result=await service.doctor(args.platform)
        else:
            result=await service.execute(service.reserve("cli",args.platform))
        if args.json:
            print(json.dumps(result,indent=2,ensure_ascii=False))
        else:
            _print_report(result,doctor)
        return int(not result["ok"] if doctor else result["status"]=="failed")


def main() -> int:
    args=_parser().parse_args()
    try:
        settings=Settings.load()
        if args.action.startswith("mcp-"):
            _mcp(settings, args)
            return 0
        if args.action=="serve":
            import uvicorn

            from app.main import create_app
            uvicorn.run(create_app(settings),host=args.host or settings.host,port=args.port or settings.port,
                        access_log=False)
            return 0
        db=Database(settings)
        db.initialize()
        if args.action=="reindex":
            with db.connect(write=True) as connection:
                indexed = reindex_items(connection)
                clusters = refresh_pipeline(connection)
            print(f"Reindexed {indexed} items · {clusters} active clusters")
            return 0
        if args.action=="ingest":
            path=args.file.expanduser()
            if not path.is_absolute() and not path.exists():
                path=settings.root/path
            result=ingest_data(db,read_drop(path),trigger="cli",filename=path.name)
            print(json.dumps(result,indent=2,ensure_ascii=False))
            return 0
        return asyncio.run(_network(db,args))
    except (ValueError,OSError,FetchConflict) as exc:
        print(f"workbench: {exc}",file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__=="__main__":
    sys.exit(main())
