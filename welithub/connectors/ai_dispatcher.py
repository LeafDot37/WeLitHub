"""Three-way AI dispatcher: OpenAI-compatible API, local CLI, and IDE/MCP Queue."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import requests


def build_summary_prompt(
    title: str,
    abstract: str = "",
    pdf_text: str = "",
    custom_prompt: str = "",
    extra_context: str = "",
) -> str:
    parts = [
        f"Paper Title: {title}",
    ]
    if abstract:
        parts.append(f"Abstract:\n{abstract[:2500]}")
    if pdf_text:
        parts.append(f"Paper Excerpt:\n{pdf_text[:8000]}")
    if extra_context:
        parts.append(f"Selected Highlights / Context:\n{extra_context[:3000]}")
    instruction = custom_prompt.strip() or (
        "Please summarize this paper concisely in 4 sections:\n"
        "1. What It Does (项目做了什么)\n"
        "2. How It Works (怎么做的)\n"
        "3. Key Innovations (创新点是什么)\n"
        "4. Takeaways & Research Inspiration (对我们的启发)"
    )
    parts.append(f"Task Instruction:\n{instruction}")
    return "\n\n".join(parts)


def build_ide_prompt_pack(
    provider_name: str,
    paper_id: int | None,
    task_id: int | None,
    title: str,
    md_path: str = "",
    pdf_path: str = "",
    custom_prompt: str = "",
) -> str:
    lines = [
        f"[WeLitHub -> {provider_name} Task]",
        f"Title: {title}",
    ]
    if task_id is not None:
        lines.append(f"Relay Task ID: {task_id} (MCP: get_relay_tasks / complete_relay_task)")
    if paper_id is not None:
        lines.append(f"Vault Paper ID: {paper_id} (MCP: get_paper_content / update_markdown_note)")
    if pdf_path:
        lines.append(f"Local PDF: {pdf_path}")
    if md_path:
        lines.append(f"Markdown Note: {md_path}")
    lines.append("")
    lines.append("Instructions:")
    lines.append(
        custom_prompt.strip()
        or "Read this paper (via MCP or local PDF path), summarize What/How/Innovations/Takeaways, and write the result back to WeLitHub Markdown notes."
    )
    return "\n".join(lines)


def dispatch_to_ai(
    provider: dict[str, Any],
    prompt: str,
    system_prompt: str = "You are a rigorous academic research assistant.",
    paper_id: int | None = None,
    task_id: int | None = None,
    title: str = "",
    md_path: str = "",
    pdf_path: str = "",
    custom_prompt: str = "",
) -> dict[str, Any]:
    """Execute or queue an AI request across OpenAI API, local CLI, or MCP queue."""
    kind = provider.get("kind", "mcp_queue")
    pid = provider.get("id", "unknown")

    if kind == "openai_api":
        base_url = (provider.get("base_url") or "https://api.openai.com/v1").rstrip("/")
        api_key = (provider.get("api_key") or "").strip()
        model = provider.get("model") or "gpt-4o-mini"
        if not api_key and "127.0.0.1" not in base_url and "localhost" not in base_url:
            return {
                "ok": False,
                "mode": "openai_api",
                "status": "needs_config",
                "output": "",
                "error": f"Provider '{pid}' has no API key configured in Settings.",
            }
        try:
            resp = requests.post(
                f"{base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key or 'ollama'}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.3,
                },
                timeout=90,
            )
            if resp.status_code != 200:
                return {
                    "ok": False,
                    "mode": "openai_api",
                    "status": "failed",
                    "output": "",
                    "error": f"HTTP {resp.status_code}: {resp.text[:300]}",
                }
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return {
                "ok": True,
                "mode": "openai_api",
                "status": "completed",
                "output": content,
                "error": "",
            }
        except Exception as exc:
            return {
                "ok": False,
                "mode": "openai_api",
                "status": "failed",
                "output": "",
                "error": str(exc),
            }

    if kind == "cli":
        cmd_tpl = (provider.get("command") or "").strip()
        if not cmd_tpl:
            return {
                "ok": False,
                "mode": "cli",
                "status": "needs_config",
                "output": "",
                "error": f"CLI provider '{pid}' has an empty command template.",
            }
        exe = shlex.split(cmd_tpl, posix=(os.name != "nt"))[0]
        if shutil.which(exe) is None:
            return {
                "ok": False,
                "mode": "cli",
                "status": "cli_not_found",
                "output": "",
                "error": f"CLI executable '{exe}' not found in PATH.",
            }
        timeout_sec = int(provider.get("timeout_sec") or 120)
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
            tf.write(f"{system_prompt}\n\n{prompt}")
            tmp_path = tf.name
        try:
            short_ref = f"Read the full task prompt from {tmp_path} and answer concisely."
            if "{prompt}" in cmd_tpl:
                # Replace {prompt} with quoted short reference if long, else direct
                arg_text = short_ref if len(prompt) > 1500 else prompt
                args = [
                    arg_text if tok == "{prompt}" else tok.replace("{prompt}", arg_text)
                    for tok in shlex.split(cmd_tpl, posix=(os.name != "nt"))
                ]
                proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout_sec)
            else:
                args = shlex.split(cmd_tpl, posix=(os.name != "nt"))
                proc = subprocess.run(
                    args,
                    input=f"{system_prompt}\n\n{prompt}",
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                )
            if proc.returncode == 0:
                return {
                    "ok": True,
                    "mode": "cli",
                    "status": "completed",
                    "output": proc.stdout.strip(),
                    "error": "",
                }
            return {
                "ok": False,
                "mode": "cli",
                "status": "failed",
                "output": proc.stdout.strip(),
                "error": (proc.stderr or f"Exit code {proc.returncode}").strip()[:400],
            }
        except Exception as exc:
            return {
                "ok": False,
                "mode": "cli",
                "status": "failed",
                "output": "",
                "error": str(exc),
            }
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    # Default: mcp_queue (for Antigravity / Cursor / IDE Agents)
    pack = build_ide_prompt_pack(
        provider_name=provider.get("name", pid),
        paper_id=paper_id,
        task_id=task_id,
        title=title,
        md_path=md_path,
        pdf_path=pdf_path,
        custom_prompt=custom_prompt,
    )
    return {
        "ok": True,
        "mode": "mcp_queue",
        "status": "queued_for_mcp",
        "output": pack,
        "error": "",
    }
