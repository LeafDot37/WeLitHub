"""Zero-dependency stdio MCP (Model Context Protocol) server for WeLitHub.

Allows Antigravity, Claude Code, Codex, or Cursor to inspect relay queue tasks,
browse folders, read papers/PDF text/highlights, add margin notes, and update Markdown notes.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from .config import get_data_paths, load_config
from .db import VaultDB
from .parsers.paper_fetcher import extract_pdf_text

TOOLS = [
    {
        "name": "list_relay_tasks",
        "description": "List incoming chat relay tasks queued for AI processing (status: pending, queued_for_mcp, completed).",
        "inputSchema": {
            "type": "object",
            "properties": {"status": {"type": "string", "description": "Optional status filter"}},
        },
    },
    {
        "name": "complete_relay_task",
        "description": "Mark a relay task completed and optionally store the generated summary/paper link.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer"},
                "ai_response": {"type": "string"},
                "paper_id": {"type": "integer"},
                "status": {"type": "string", "default": "completed"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "list_folders",
        "description": "List Zotero-style folders in the WeLitHub vault.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "search_papers",
        "description": "Search papers in WeLitHub vault by keyword or folder_id.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "folder_id": {"type": "integer"},
            },
        },
    },
    {
        "name": "get_paper_content",
        "description": "Get paper metadata, Markdown note, highlights/margin notes, and extracted PDF text.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paper_id": {"type": "integer"},
                "include_pdf_text": {"type": "boolean", "default": True},
            },
            "required": ["paper_id"],
        },
    },
    {
        "name": "add_highlight_note",
        "description": "Add a highlight or margin annotation to a paper in WeLitHub.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paper_id": {"type": "integer"},
                "page": {"type": "integer", "default": 1},
                "selected_text": {"type": "string"},
                "note_text": {"type": "string"},
                "color": {"type": "string", "default": "blue"},
            },
            "required": ["paper_id", "selected_text"],
        },
    },
    {
        "name": "update_markdown_note",
        "description": "Overwrite or append to a paper's Markdown note in the WeLitHub vault.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paper_id": {"type": "integer"},
                "content": {"type": "string"},
                "append": {"type": "boolean", "default": False},
            },
            "required": ["paper_id", "content"],
        },
    },
]


def handle_tool_call(db: VaultDB, name: str, args: dict[str, Any]) -> Any:
    if name == "list_relay_tasks":
        return db.list_relay_tasks(status=args.get("status", ""))
    if name == "complete_relay_task":
        upd: dict[str, Any] = {"status": args.get("status", "completed")}
        if "ai_response" in args:
            upd["ai_response"] = args["ai_response"]
        if "paper_id" in args:
            upd["result_paper_id"] = args["paper_id"]
        return db.update_relay_task(int(args["task_id"]), **upd)
    if name == "list_folders":
        return db.list_folders()
    if name == "search_papers":
        return db.list_papers(folder_id=args.get("folder_id"), query=args.get("query", ""))
    if name == "get_paper_content":
        paper = db.get_paper(int(args["paper_id"]))
        if not paper:
            return {"error": "Paper not found"}
        if args.get("include_pdf_text", True) and paper.get("has_pdf"):
            pdf_path = db.paths.pdf_dir / paper["pdf_filename"]
            paper["pdf_text_excerpt"] = extract_pdf_text(pdf_path.read_bytes(), max_pages=10)[:12000]
        return paper
    if name == "add_highlight_note":
        return db.add_highlight(
            paper_id=int(args["paper_id"]),
            page=int(args.get("page", 1)),
            selected_text=args["selected_text"],
            note_text=args.get("note_text", ""),
            color=args.get("color", "blue"),
            author="ai",
        )
    if name == "update_markdown_note":
        pid = int(args["paper_id"])
        content = args["content"]
        if args.get("append"):
            prev = db.get_markdown(pid)
            content = prev.rstrip() + "\n\n" + content
        path = db.save_markdown(pid, content)
        return {"saved": True, "path": str(path)}
    raise ValueError(f"Unknown tool: {name}")


def process_rpc_message(db: VaultDB, msg: dict[str, Any]) -> dict[str, Any] | None:
    mid = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "welithub-mcp", "version": "0.1.0"},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        try:
            res = handle_tool_call(db, params["name"], params.get("arguments") or {})
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True},
            }
    if mid is not None:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return None


def main() -> int:
    db = VaultDB(get_data_paths(load_config()))
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = process_rpc_message(db, msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
