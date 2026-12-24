"""Configuration management for WeLitHub."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "config.json"
EXAMPLE_CONFIG_PATH = REPO_ROOT / "config.example.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "host": "127.0.0.1",
    "port": 8765,
    "data_dir": "./data",
    "zotero_data_dir": "",
    "auto_save_on_share": False,
    "default_ai_provider": "deepseek",
    "ai_providers": [
        {
            "id": "deepseek",
            "name": "DeepSeek API (OpenAI Compatible)",
            "kind": "openai_api",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "",
            "model": "deepseek-chat",
        },
        {
            "id": "openai",
            "name": "OpenAI / Custom Compatible API",
            "kind": "openai_api",
            "base_url": "https://api.openai.com/v1",
            "api_key": "",
            "model": "gpt-4o-mini",
        },
        {
            "id": "ollama",
            "name": "Local Ollama",
            "kind": "openai_api",
            "base_url": "http://127.0.0.1:11434/v1",
            "api_key": "ollama",
            "model": "qwen2.5:7b",
        },
        {
            "id": "claude_cli",
            "name": "Claude Code CLI",
            "kind": "cli",
            "command": "claude -p {prompt}",
            "timeout_sec": 120,
        },
        {
            "id": "codex_cli",
            "name": "OpenAI Codex CLI",
            "kind": "cli",
            "command": "codex exec {prompt}",
            "timeout_sec": 120,
        },
        {
            "id": "ide_queue",
            "name": "Antigravity / Cursor / IDE Agent (MCP & Prompt Queue)",
            "kind": "mcp_queue",
        },
    ],
}


@dataclass(frozen=True)
class DataPaths:
    data_dir: Path
    db_path: Path
    pdf_dir: Path
    notes_dir: Path
    inbox_dir: Path


def load_config(config_path: Path | None = None) -> dict[str, Any]:
    path = config_path or CONFIG_PATH
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    src = path if path.exists() else (EXAMPLE_CONFIG_PATH if EXAMPLE_CONFIG_PATH.exists() else None)
    if src is not None:
        try:
            loaded = json.loads(src.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass
    if os.environ.get("WELITHUB_DATA_DIR"):
        cfg["data_dir"] = os.environ["WELITHUB_DATA_DIR"]
    if os.environ.get("WELITHUB_ZOTERO_DIR"):
        cfg["zotero_data_dir"] = os.environ["WELITHUB_ZOTERO_DIR"]
    if os.environ.get("WELITHUB_HOST"):
        cfg["host"] = os.environ["WELITHUB_HOST"]
    if os.environ.get("WELITHUB_PORT"):
        cfg["port"] = int(os.environ["WELITHUB_PORT"])
    return cfg


def save_config(new_cfg: dict[str, Any], config_path: Path | None = None) -> dict[str, Any]:
    path = config_path or CONFIG_PATH
    merged = load_config(path)
    merged.update(new_cfg)
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return merged


def get_data_paths(cfg: dict[str, Any] | None = None) -> DataPaths:
    cfg = cfg or load_config()
    raw_dir = Path(cfg.get("data_dir") or "./data")
    data_dir = raw_dir if raw_dir.is_absolute() else (REPO_ROOT / raw_dir).resolve()
    paths = DataPaths(
        data_dir=data_dir,
        db_path=data_dir / "welithub.sqlite",
        pdf_dir=data_dir / "vault" / "pdfs",
        notes_dir=data_dir / "vault" / "notes",
        inbox_dir=data_dir / "inbox",
    )
    for d in (paths.data_dir, paths.pdf_dir, paths.notes_dir, paths.inbox_dir):
        d.mkdir(parents=True, exist_ok=True)
    return paths
