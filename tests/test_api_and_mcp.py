"""End-to-end FastAPI WebUI API and MCP Server tests."""

from pathlib import Path

from fastapi.testclient import TestClient

from welithub.config import get_data_paths, load_config
from welithub.db import VaultDB
from welithub.mcp_server import process_rpc_message
from welithub.server import create_app


def test_fastapi_endpoints_and_relay_dispatch(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WELITHUB_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("WELITHUB_NO_DEMO", "1")
    app = create_app()
    client = TestClient(app)

    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    # Verify vendored PDF.js module is served as application/javascript (critical on Windows)
    rmjs = client.get("/static/vendor/pdfjs/pdf.min.js")
    assert rmjs.status_code == 200
    assert "javascript" in rmjs.headers.get("content-type", "")

    # Folder CRUD
    rf = client.post("/api/folders", json={"name": "EvoSafety"})
    assert rf.status_code == 200
    fid = rf.json()["id"]

    # Ingest chat text & dispatch to ide_queue (no external network needed when PDF attached)
    ring = client.post(
        "/api/relay/ingest",
        json={
            "raw_text": "Alice: AgentDojo benchmark https://arxiv.org/abs/2406.13352",
            "sender_filter": "Alice",
            "target_ai": "ide_queue",
            "target_folder_id": fid,
        },
    )
    assert ring.status_code == 200
    tasks = ring.json()["tasks"]
    assert len(tasks) == 1
    tid = tasks[0]["id"]

    # Mock metadata & PDF download to keep unit test offline-safe
    from welithub.parsers import paper_fetcher
    from welithub import server as srv_mod

    monkeypatch.setattr(
        srv_mod,
        "resolve_paper_metadata",
        lambda **kw: paper_fetcher.ResolvedPaper(
            title="AgentDojo Mocked",
            authors=["Edoardo Debenedetti"],
            year="2024",
            arxiv_id="2406.13352",
            url="https://arxiv.org/abs/2406.13352",
            abstract="Dynamic prompt injection benchmark.",
        ),
    )
    monkeypatch.setattr(srv_mod, "download_pdf", lambda cands, **kw: b"%PDF-1.4\n%%EOF")

    rdisp = client.post(
        f"/api/relay/tasks/{tid}/dispatch",
        json={"target_ai": "ide_queue", "custom_prompt": "Focus on defense"},
    )
    assert rdisp.status_code == 200
    payload = rdisp.json()
    assert payload["dispatch"]["status"] == "queued_for_mcp"
    pid = payload["paper_id"]

    # Highlight + export to Markdown + Companion chat
    rhl = client.post(
        f"/api/papers/{pid}/highlights",
        json={"page": 1, "selected_text": "dynamic suite", "note_text": "Great benchmark", "color": "blue"},
    )
    assert rhl.status_code == 200
    rexp = client.post(f"/api/papers/{pid}/export-highlights-to-md")
    assert rexp.status_code == 200
    assert "Great benchmark" in rexp.json()["content"]

    rcomp = client.post(
        f"/api/papers/{pid}/companion",
        json={"provider_id": "ide_queue", "prompt": "Explain section 2", "context_mode": "highlights"},
    )
    assert rcomp.status_code == 200
    assert "[WeLitHub ->" in rcomp.json()["message"]["content"]

    # Upload with RFC-2047 encoded filename (as sent by .NET HttpClient)
    import io, zipfile
    from email.header import Header

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("聊天记录.txt", "·Alice\n2026年12月21日 12:00\n[链接] Demo https://arxiv.org/abs/2210.03629\n")
    encoded_name = Header("聊天记录_20261225.zip", "utf-8").encode()
    rup = client.post(
        "/api/relay/upload",
        files={"file": (encoded_name, zbuf.getvalue(), "application/octet-stream")},
        data={"fetch_web_hints": "false"},
    )
    assert rup.status_code == 200
    assert rup.json()["title"] == "聊天记录_20261225.zip"
    assert len(rup.json()["tasks"]) == 1
    assert rup.json()["tasks"][0]["arxiv_id"] == "2210.03629"


def test_mcp_server_rpc(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WELITHUB_DATA_DIR", str(tmp_path))
    db = VaultDB(get_data_paths(load_config()))
    p = db.create_or_update_paper(title="MCP Test Paper", abstract="Testing MCP tool calls.")

    init_resp = process_rpc_message(db, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp["result"]["serverInfo"]["name"] == "welithub-mcp"

    list_resp = process_rpc_message(db, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    assert "get_paper_content" in tool_names

    call_resp = process_rpc_message(
        db,
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "update_markdown_note", "arguments": {"paper_id": p["id"], "content": "# Updated via MCP"}},
        },
    )
    assert '"saved": true' in call_resp["result"]["content"][0]["text"]
    assert db.get_markdown(p["id"]) == "# Updated via MCP"
