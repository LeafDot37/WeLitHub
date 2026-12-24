"""FastAPI backend for WeLitHub WebUI + open REST API."""

from __future__ import annotations

import mimetypes
import os
import webbrowser
from email.header import decode_header, make_header
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("application/javascript", ".js")

from .config import get_data_paths, load_config, save_config
from .connectors.ai_dispatcher import build_summary_prompt, dispatch_to_ai
from .connectors.zotero_bridge import check_zotero_dir, import_from_zotero, push_paper_to_zotero
from .db import VaultDB
from .demo import seed_demo_data
from .parsers.paper_fetcher import download_pdf, extract_pdf_text, resolve_paper_metadata
from .parsers.wechat_parser import parse_chat_text, parse_uploaded_payload

STATIC_DIR = Path(__file__).resolve().parent / "static"


class FolderCreate(BaseModel):
    name: str
    parent_id: int | None = None


class FolderUpdate(BaseModel):
    name: str | None = None
    parent_id: int | None = None
    move_to_root: bool = False


class PaperImportReq(BaseModel):
    arxiv_id: str = ""
    doi: str = ""
    url: str = ""
    title: str = ""
    folder_ids: list[int] = Field(default_factory=list)


class PaperFoldersReq(BaseModel):
    folder_ids: list[int]


class MarkdownUpdateReq(BaseModel):
    content: str


class HighlightCreateReq(BaseModel):
    page: int = 1
    selected_text: str = ""
    note_text: str = ""
    color: str = "yellow"
    rects: list[dict[str, float]] = Field(default_factory=list)


class HighlightUpdateReq(BaseModel):
    note_text: str | None = None
    color: str | None = None


class CompanionChatReq(BaseModel):
    provider_id: str = "ide_queue"
    prompt: str
    context_mode: str = "full"  # full | highlights | excerpt
    selected_text: str = ""
    page: int | None = None


class RelayTextReq(BaseModel):
    raw_text: str
    source_group: str = "WebUI Paste"
    sender_filter: str = ""
    fetch_web_hints: bool = False
    target_ai: str = "ide_queue"
    save_target: str = "vault"
    target_folder_id: int | None = None
    target_zotero_collection: str = ""


class RelayDispatchReq(BaseModel):
    target_ai: str | None = None
    custom_prompt: str | None = None
    save_target: str | None = None  # vault | zotero | both
    target_folder_id: int | None = None
    target_zotero_collection: str | None = None


class ZoteroImportReq(BaseModel):
    collection_name: str = ""
    limit: int = 500


class ZoteroPushReq(BaseModel):
    collection_name: str = "WeLitHub"


def _decode_upload_filename(raw_name: str | None) -> str:
    name = (raw_name or "chat_drop.txt").strip()
    if "=?" in name and "?=" in name:
        try:
            name = str(make_header(decode_header(name)))
        except Exception:
            pass
    return Path(name).name or "chat_drop.txt"


def create_app() -> FastAPI:
    app = FastAPI(
        title="WeLitHub API",
        version="0.1.0",
        description="Open-source Chat-to-Paper Relay Hub & Local Literature Manager",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _ensure_esm_mime_types(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path.lower()
        if path.startswith("/static/"):
            response.headers["cache-control"] = "no-cache"
            if path.endswith(".mjs") or path.endswith(".js"):
                response.headers["content-type"] = "application/javascript; charset=utf-8"
            elif path.endswith(".css"):
                response.headers["content-type"] = "text/css; charset=utf-8"
        return response

    def _get_ctx() -> tuple[dict[str, Any], VaultDB]:
        cfg = load_config()
        paths = get_data_paths(cfg)
        db = VaultDB(paths)
        return cfg, db

    # Seed public demo data once on empty startup unless disabled
    if os.environ.get("WELITHUB_NO_DEMO") != "1":
        _, init_db = _get_ctx()
        seed_demo_data(init_db, force=False)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def root_index() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "index.html",
            headers={"Cache-Control": "no-store, must-revalidate"},
        )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        cfg, db = _get_ctx()
        return {
            "status": "ok",
            "version": "0.1.0",
            "papers_count": len(db.list_papers()),
            "folders_count": len(db.list_folders()),
            "relay_pending": len(db.list_relay_tasks(status="pending")),
            "zotero_configured": bool(cfg.get("zotero_data_dir")),
        }

    # ---------------- Config ----------------
    @app.get("/api/config")
    def get_cfg() -> dict[str, Any]:
        return load_config()

    @app.post("/api/config")
    def update_cfg(payload: dict[str, Any]) -> dict[str, Any]:
        return save_config(payload)

    # ---------------- Folders (Zotero-style) ----------------
    @app.get("/api/folders")
    def api_list_folders() -> list[dict[str, Any]]:
        _, db = _get_ctx()
        return db.list_folders()

    @app.post("/api/folders")
    def api_create_folder(req: FolderCreate) -> dict[str, Any]:
        _, db = _get_ctx()
        try:
            return db.create_folder(req.name, req.parent_id)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    @app.patch("/api/folders/{folder_id}")
    def api_update_folder(folder_id: int, req: FolderUpdate) -> dict[str, Any]:
        _, db = _get_ctx()
        try:
            res = None
            if req.name is not None:
                res = db.rename_folder(folder_id, req.name)
            if req.move_to_root:
                res = db.move_folder(folder_id, None)
            elif req.parent_id is not None:
                res = db.move_folder(folder_id, req.parent_id)
            return res or {"id": folder_id}
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    @app.delete("/api/folders/{folder_id}")
    def api_delete_folder(folder_id: int) -> dict[str, bool]:
        _, db = _get_ctx()
        db.delete_folder(folder_id)
        return {"deleted": True}

    # ---------------- Papers ----------------
    @app.get("/api/papers")
    def api_list_papers(
        folder_id: int | None = None,
        q: str = "",
        tag: str = "",
        unfiled: bool = False,
    ) -> list[dict[str, Any]]:
        _, db = _get_ctx()
        return db.list_papers(folder_id=folder_id, query=q, tag=tag, unfiled_only=unfiled)

    @app.post("/api/papers/import")
    def api_import_paper(req: PaperImportReq) -> dict[str, Any]:
        _, db = _get_ctx()
        pm = resolve_paper_metadata(arxiv_id=req.arxiv_id, doi=req.doi, url=req.url, title=req.title)
        if not pm:
            raise HTTPException(status_code=404, detail="Could not resolve paper metadata from given identifier.")
        pdf_bytes = download_pdf([pm.pdf_url, f"https://arxiv.org/pdf/{pm.arxiv_id}.pdf" if pm.arxiv_id else "", pm.url])
        return db.create_or_update_paper(
            title=pm.title,
            authors=pm.authors,
            year=pm.year,
            date=pm.date,
            venue=pm.venue,
            arxiv_id=pm.arxiv_id,
            doi=pm.doi,
            url=pm.url,
            abstract=pm.abstract,
            tags=pm.tags,
            source="import",
            folder_ids=req.folder_ids,
            pdf_bytes=pdf_bytes,
        )

    @app.post("/api/papers/upload-pdf")
    async def api_upload_pdf(
        file: UploadFile = File(...),
        title: str = Form(""),
        folder_id: int | None = Form(None),
    ) -> dict[str, Any]:
        _, db = _get_ctx()
        raw = await file.read()
        if not raw.lstrip().startswith(b"%PDF"):
            raise HTTPException(status_code=400, detail="Uploaded file is not a valid PDF.")
        paper_title = title.strip() or Path(file.filename or "paper.pdf").stem
        pm = resolve_paper_metadata(title=paper_title)
        return db.create_or_update_paper(
            title=pm.title if pm else paper_title,
            authors=pm.authors if pm else [],
            year=pm.year if pm else "",
            date=pm.date if pm else "",
            venue=pm.venue if pm else "",
            arxiv_id=pm.arxiv_id if pm else "",
            doi=pm.doi if pm else "",
            url=pm.url if pm else "",
            abstract=pm.abstract if pm else "",
            source="pdf_upload",
            folder_ids=[folder_id] if folder_id else [],
            pdf_bytes=raw,
        )

    @app.get("/api/papers/{paper_id}")
    def api_get_paper(paper_id: int) -> dict[str, Any]:
        _, db = _get_ctx()
        p = db.get_paper(paper_id)
        if not p:
            raise HTTPException(status_code=404, detail="Paper not found")
        return p

    @app.post("/api/papers/{paper_id}/fetch-pdf")
    def api_fetch_pdf_for_paper(paper_id: int) -> dict[str, Any]:
        _, db = _get_ctx()
        p = db.get_paper(paper_id)
        if not p:
            raise HTTPException(status_code=404, detail="Paper not found")
        cands = []
        if p.get("arxiv_id"):
            cands.append(f"https://arxiv.org/pdf/{p['arxiv_id']}.pdf")
        if p.get("url"):
            cands.append(p["url"])
        pdf_bytes = download_pdf(cands)
        if not pdf_bytes:
            raise HTTPException(status_code=502, detail="Could not download PDF from source URL.")
        return db.create_or_update_paper(title=p["title"], arxiv_id=p.get("arxiv_id", ""), pdf_bytes=pdf_bytes)

    @app.put("/api/papers/{paper_id}/folders")
    def api_set_paper_folders(paper_id: int, req: PaperFoldersReq) -> dict[str, Any]:
        _, db = _get_ctx()
        try:
            return db.set_paper_folders(paper_id, req.folder_ids)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))

    @app.delete("/api/papers/{paper_id}")
    def api_delete_paper(paper_id: int) -> dict[str, bool]:
        _, db = _get_ctx()
        db.delete_paper(paper_id)
        return {"deleted": True}

    @app.get("/api/papers/{paper_id}/pdf")
    def api_get_paper_pdf(paper_id: int) -> FileResponse:
        _, db = _get_ctx()
        p = db.get_paper(paper_id)
        if not p or not p.get("has_pdf"):
            raise HTTPException(status_code=404, detail="PDF not available for this paper")
        return FileResponse(db.paths.pdf_dir / p["pdf_filename"], media_type="application/pdf")

    @app.get("/api/papers/{paper_id}/markdown")
    def api_get_markdown(paper_id: int) -> dict[str, str]:
        _, db = _get_ctx()
        if not db.get_paper(paper_id):
            raise HTTPException(status_code=404, detail="Paper not found")
        return {"content": db.get_markdown(paper_id)}

    @app.put("/api/papers/{paper_id}/markdown")
    def api_save_markdown(paper_id: int, req: MarkdownUpdateReq) -> dict[str, Any]:
        _, db = _get_ctx()
        try:
            path = db.save_markdown(paper_id, req.content)
            return {"saved": True, "path": str(path)}
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))

    @app.post("/api/papers/{paper_id}/export-highlights-to-md")
    def api_export_highlights_to_md(paper_id: int) -> dict[str, Any]:
        _, db = _get_ctx()
        p = db.get_paper(paper_id)
        if not p:
            raise HTTPException(status_code=404, detail="Paper not found")
        hls = p.get("highlights") or []
        if not hls:
            return {"content": p["markdown"], "exported": 0}
        lines = ["", "## Highlights & Margin Notes / 高亮与旁侧批注", ""]
        for h in hls:
            lines.append(f"- **[P.{h['page']} | {h['color']}]** > {h['selected_text']}")
            if h.get("note_text"):
                lines.append(f"  - 批注：{h['note_text']}")
        updated_md = (p["markdown"] or "").rstrip() + "\n" + "\n".join(lines) + "\n"
        db.save_markdown(paper_id, updated_md)
        return {"content": updated_md, "exported": len(hls)}

    # ---------------- Highlights & Margin Notes ----------------
    @app.get("/api/papers/{paper_id}/highlights")
    def api_list_highlights(paper_id: int) -> list[dict[str, Any]]:
        _, db = _get_ctx()
        return db.list_highlights(paper_id)

    @app.post("/api/papers/{paper_id}/highlights")
    def api_add_highlight(paper_id: int, req: HighlightCreateReq) -> dict[str, Any]:
        _, db = _get_ctx()
        if not db.get_paper(paper_id):
            raise HTTPException(status_code=404, detail="Paper not found")
        return db.add_highlight(
            paper_id=paper_id,
            page=req.page,
            selected_text=req.selected_text,
            note_text=req.note_text,
            color=req.color,
            rects=req.rects,
        )

    @app.patch("/api/highlights/{highlight_id}")
    def api_update_highlight(highlight_id: int, req: HighlightUpdateReq) -> dict[str, Any]:
        _, db = _get_ctx()
        try:
            return db.update_highlight(highlight_id, note_text=req.note_text, color=req.color)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))

    @app.delete("/api/highlights/{highlight_id}")
    def api_delete_highlight(highlight_id: int) -> dict[str, bool]:
        _, db = _get_ctx()
        db.delete_highlight(highlight_id)
        return {"deleted": True}

    # ---------------- AI Companion Reading ----------------
    @app.get("/api/papers/{paper_id}/companion")
    def api_list_companion(paper_id: int) -> list[dict[str, Any]]:
        _, db = _get_ctx()
        return db.list_companion_messages(paper_id)

    @app.post("/api/papers/{paper_id}/companion")
    def api_chat_companion(paper_id: int, req: CompanionChatReq) -> dict[str, Any]:
        cfg, db = _get_ctx()
        paper = db.get_paper(paper_id)
        if not paper:
            raise HTTPException(status_code=404, detail="Paper not found")

        provider = next(
            (p for p in cfg.get("ai_providers", []) if p.get("id") == req.provider_id),
            {"id": req.provider_id, "name": req.provider_id, "kind": "mcp_queue"},
        )

        pdf_text = ""
        if req.context_mode == "full" and paper.get("has_pdf"):
            pdf_bytes = (db.paths.pdf_dir / paper["pdf_filename"]).read_bytes()
            pdf_text = extract_pdf_text(pdf_bytes, max_pages=10)

        hl_lines = [
            f"[P.{h['page']}] {h['selected_text']}" + (f" (Note: {h['note_text']})" if h.get("note_text") else "")
            for h in paper.get("highlights", [])
        ]
        extra_ctx_parts = []
        if req.selected_text.strip():
            extra_ctx_parts.append(f"Current Selection (Page {req.page or '?'}):\n{req.selected_text}")
        if hl_lines and req.context_mode in ("full", "highlights"):
            extra_ctx_parts.append("Existing Highlights & Notes:\n" + "\n".join(hl_lines))
        extra_ctx = "\n\n".join(extra_ctx_parts)

        full_prompt = build_summary_prompt(
            title=paper["title"],
            abstract=paper.get("abstract", ""),
            pdf_text=pdf_text,
            custom_prompt=req.prompt,
            extra_context=extra_ctx,
        )

        db.add_companion_message(
            paper_id=paper_id,
            role="user",
            content=req.prompt,
            provider_id=req.provider_id,
            context_ref=req.selected_text[:200],
        )

        md_path = str(db.paths.notes_dir / paper["md_filename"]) if paper.get("md_filename") else ""
        pdf_path = str(db.paths.pdf_dir / paper["pdf_filename"]) if paper.get("has_pdf") else ""
        res = dispatch_to_ai(
            provider=provider,
            prompt=full_prompt,
            paper_id=paper_id,
            title=paper["title"],
            md_path=md_path,
            pdf_path=pdf_path,
            custom_prompt=req.prompt,
        )
        reply = res.get("output") or f"[{res.get('status')}] {res.get('error')}"
        msg = db.add_companion_message(
            paper_id=paper_id,
            role="assistant",
            content=reply,
            provider_id=req.provider_id,
        )
        return {"dispatch": res, "message": msg}

    def _auto_save_shared_tasks(cfg: dict[str, Any], db: VaultDB, tasks: list[dict[str, Any]]) -> None:
        if not cfg.get("auto_save_on_share"):
            return
        inbox_id = next((f["id"] for f in db.list_folders() if f["name"] == "Inbox"), None)
        for t in tasks:
            if t.get("result_paper_id"):
                continue
            pdf_bytes: bytes | None = None
            if t.get("attached_pdf_path") and Path(t["attached_pdf_path"]).exists():
                pdf_bytes = Path(t["attached_pdf_path"]).read_bytes()
            pm = resolve_paper_metadata(
                arxiv_id=t.get("arxiv_id", ""),
                doi=t.get("doi", ""),
                url=t.get("url", ""),
                title=t.get("candidate_title", ""),
            )
            if pdf_bytes is None and pm:
                cands = [u for u in [pm.pdf_url, f"https://arxiv.org/pdf/{pm.arxiv_id}.pdf" if pm.arxiv_id else "", pm.url] if u]
                pdf_bytes = download_pdf(cands, timeout=15)
            title = (pm.title if pm else "") or t.get("candidate_title") or "Untitled Shared Paper"
            fids = [t["target_folder_id"]] if t.get("target_folder_id") else ([inbox_id] if inbox_id else [])
            paper = db.create_or_update_paper(
                title=title,
                authors=pm.authors if pm else [],
                year=pm.year if pm else "",
                date=pm.date if pm else "",
                venue=pm.venue if pm else "",
                arxiv_id=(pm.arxiv_id if pm else "") or t.get("arxiv_id", ""),
                doi=(pm.doi if pm else "") or t.get("doi", ""),
                url=(pm.url if pm else "") or t.get("url", ""),
                abstract=pm.abstract if pm else "",
                tags=list(filter(None, [t.get("source_group", ""), f"sender:{t.get('sender', '')}" if t.get("sender") else ""])),
                source="relay_autosave",
                folder_ids=fids,
                pdf_bytes=pdf_bytes,
            )
            db.update_relay_task(t["id"], result_paper_id=paper["id"])

    # ---------------- Chat Relay Hub ----------------
    def _ingest_pending_inbox_files(cfg: dict[str, Any], db: VaultDB) -> None:
        archive_dir = db.paths.inbox_dir / "processed"
        extract_dir = db.paths.inbox_dir / "extracted"
        archive_dir.mkdir(parents=True, exist_ok=True)
        for fp in sorted(db.paths.inbox_dir.iterdir()):
            if not fp.is_file() or fp.suffix.lower() not in (".zip", ".txt", ".md", ".pdf"):
                continue
            raw_text, parsed = parse_uploaded_payload(
                filename=fp.name,
                data=fp.read_bytes(),
                extract_dir=extract_dir,
                sender_filter="",
                fetch_web_hints=True,
            )
            items = [{**it.to_dict(), "target_ai": "ide_queue", "save_target": "vault"} for it in parsed]
            if items:
                batch = db.create_relay_batch(
                    title=fp.name,
                    source_type="inbox_drop",
                    raw_filename=fp.name,
                    raw_text=raw_text[:20000],
                    items=items,
                )
                _auto_save_shared_tasks(cfg, db, batch["tasks"])
            fp.replace(archive_dir / fp.name)

    @app.get("/api/relay/tasks")
    def api_list_relay_tasks(status: str = "") -> list[dict[str, Any]]:
        cfg, db = _get_ctx()
        _ingest_pending_inbox_files(cfg, db)
        return db.list_relay_tasks(status=status)

    @app.post("/api/relay/ingest")
    def api_ingest_relay_text(req: RelayTextReq) -> dict[str, Any]:
        _, db = _get_ctx()
        parsed = parse_chat_text(
            req.raw_text,
            source_group=req.source_group,
            sender_filter=req.sender_filter,
            fetch_web_hints=req.fetch_web_hints,
        )
        items = [
            {
                **it.to_dict(),
                "target_ai": req.target_ai,
                "save_target": req.save_target,
                "target_folder_id": req.target_folder_id,
                "target_zotero_collection": req.target_zotero_collection,
            }
            for it in parsed
        ]
        return db.create_relay_batch(
            title=req.source_group or "Pasted Chat",
            source_type="text",
            raw_filename="",
            raw_text=req.raw_text,
            items=items,
        )

    @app.post("/api/relay/upload")
    async def api_upload_relay_file(
        file: UploadFile = File(...),
        sender_filter: str = Form(""),
        fetch_web_hints: bool = Form(True),
        target_ai: str = Form("ide_queue"),
        save_target: str = Form("vault"),
        target_folder_id: int | None = Form(None),
        target_zotero_collection: str = Form(""),
    ) -> dict[str, Any]:
        cfg, db = _get_ctx()
        raw = await file.read()
        fname = _decode_upload_filename(file.filename)
        extract_dir = db.paths.inbox_dir / "extracted"
        raw_text, parsed = parse_uploaded_payload(
            filename=fname,
            data=raw,
            extract_dir=extract_dir,
            sender_filter=sender_filter,
            fetch_web_hints=fetch_web_hints,
        )
        items = [
            {
                **it.to_dict(),
                "target_ai": target_ai,
                "save_target": save_target,
                "target_folder_id": target_folder_id,
                "target_zotero_collection": target_zotero_collection,
            }
            for it in parsed
        ]
        batch = db.create_relay_batch(
            title=fname,
            source_type="upload",
            raw_filename=fname,
            raw_text=raw_text[:20000],
            items=items,
        )
        _auto_save_shared_tasks(cfg, db, batch["tasks"])
        batch["tasks"] = [db.get_relay_task(t["id"]) or t for t in batch["tasks"]]
        return batch

    @app.post("/api/relay/tasks/{task_id}/dispatch")
    def api_dispatch_relay_task(task_id: int, req: RelayDispatchReq) -> dict[str, Any]:
        cfg, db = _get_ctx()
        task = db.get_relay_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Relay task not found")

        target_ai = req.target_ai or task.get("target_ai") or cfg.get("default_ai_provider", "ide_queue")
        custom_prompt = req.custom_prompt if req.custom_prompt is not None else task.get("custom_prompt", "")
        save_target = req.save_target or task.get("save_target") or "vault"
        target_folder_id = req.target_folder_id if req.target_folder_id is not None else task.get("target_folder_id")
        target_z_col = (
            req.target_zotero_collection
            if req.target_zotero_collection is not None
            else task.get("target_zotero_collection", "")
        )

        # 1. Resolve metadata & PDF
        pm = resolve_paper_metadata(
            arxiv_id=task.get("arxiv_id", ""),
            doi=task.get("doi", ""),
            url=task.get("url", ""),
            title=task.get("candidate_title", ""),
        )
        pdf_bytes: bytes | None = None
        if task.get("attached_pdf_path") and Path(task["attached_pdf_path"]).exists():
            pdf_bytes = Path(task["attached_pdf_path"]).read_bytes()
        elif pm:
            cands = [u for u in [pm.pdf_url, f"https://arxiv.org/pdf/{pm.arxiv_id}.pdf" if pm.arxiv_id else "", pm.url] if u]
            pdf_bytes = download_pdf(cands)

        title = pm.title if pm else (task.get("candidate_title") or "Untitled Paper")
        abstract = pm.abstract if pm else ""
        pdf_text = extract_pdf_text(pdf_bytes, max_pages=10) if pdf_bytes else ""

        # 2. Save paper into WeLitHub Vault (if save_target in vault/both)
        folder_ids = [target_folder_id] if target_folder_id else []
        if not folder_ids:
            inbox = next((f["id"] for f in db.list_folders() if f["name"] == "Inbox"), None)
            if inbox:
                folder_ids = [inbox]

        paper = db.create_or_update_paper(
            title=title,
            authors=pm.authors if pm else [],
            year=pm.year if pm else "",
            date=pm.date if pm else "",
            venue=pm.venue if pm else "",
            arxiv_id=(pm.arxiv_id if pm else "") or task.get("arxiv_id", ""),
            doi=(pm.doi if pm else "") or task.get("doi", ""),
            url=(pm.url if pm else "") or task.get("url", ""),
            abstract=abstract,
            tags=list(filter(None, [task.get("source_group", ""), f"sender:{task.get('sender', '')}" if task.get("sender") else ""])),
            source="relay",
            folder_ids=folder_ids if save_target in ("vault", "both") else [],
            pdf_bytes=pdf_bytes,
        )

        # 3. Dispatch to chosen AI tool
        provider = next(
            (p for p in cfg.get("ai_providers", []) if p.get("id") == target_ai),
            {"id": target_ai, "name": target_ai, "kind": "mcp_queue"},
        )
        prompt = build_summary_prompt(
            title=title,
            abstract=abstract,
            pdf_text=pdf_text,
            custom_prompt=custom_prompt,
            extra_context=task.get("raw_text", ""),
        )
        md_path = str(db.paths.notes_dir / paper["md_filename"]) if paper.get("md_filename") else ""
        pdf_path = str(db.paths.pdf_dir / paper["pdf_filename"]) if paper.get("has_pdf") else ""
        res = dispatch_to_ai(
            provider=provider,
            prompt=prompt,
            paper_id=paper["id"],
            task_id=task_id,
            title=title,
            md_path=md_path,
            pdf_path=pdf_path,
            custom_prompt=custom_prompt,
        )

        final_md = paper["markdown"]
        if res["ok"] and res["mode"] in ("openai_api", "cli") and res["output"].strip():
            final_md = f"# {title}\n\n{res['output'].strip()}\n\n## Abstract\n> {abstract or '-'}\n"
            db.save_markdown(paper["id"], final_md)

        # 4. Optional push to Zotero
        zotero_info: dict[str, Any] = {}
        if save_target in ("zotero", "both"):
            zdir = cfg.get("zotero_data_dir", "")
            if not zdir:
                zotero_info = {"error": "Zotero data directory is not configured in Settings."}
            else:
                try:
                    zotero_info = push_paper_to_zotero(
                        zdir,
                        paper=paper,
                        pdf_bytes=pdf_bytes,
                        markdown_content=final_md,
                        collection_name=target_z_col or "WeLitHub",
                    )
                except Exception as exc:
                    zotero_info = {"error": str(exc)}

        updated_task = db.update_relay_task(
            task_id,
            target_ai=target_ai,
            custom_prompt=custom_prompt,
            save_target=save_target,
            target_folder_id=target_folder_id,
            target_zotero_collection=target_z_col,
            status=res.get("status", "completed"),
            result_paper_id=paper["id"],
            ai_response=res.get("output", ""),
            error_msg=res.get("error", "") or zotero_info.get("error", ""),
        )
        return {"task": updated_task, "paper_id": paper["id"], "dispatch": res, "zotero": zotero_info}

    @app.delete("/api/relay/tasks/{task_id}")
    def api_delete_relay_task(task_id: int) -> dict[str, bool]:
        _, db = _get_ctx()
        db.delete_relay_task(task_id)
        return {"deleted": True}

    # ---------------- Zotero Bridge ----------------
    @app.get("/api/zotero/status")
    def api_zotero_status() -> dict[str, Any]:
        cfg, _ = _get_ctx()
        return check_zotero_dir(cfg.get("zotero_data_dir", ""))

    @app.post("/api/zotero/import")
    def api_zotero_import(req: ZoteroImportReq) -> dict[str, int]:
        cfg, db = _get_ctx()
        zdir = cfg.get("zotero_data_dir", "")
        if not zdir:
            raise HTTPException(status_code=400, detail="Zotero data directory is not configured.")
        try:
            return import_from_zotero(zdir, db, collection_name=req.collection_name, limit=req.limit)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    @app.post("/api/papers/{paper_id}/push-zotero")
    def api_push_paper_to_zotero(paper_id: int, req: ZoteroPushReq) -> dict[str, Any]:
        cfg, db = _get_ctx()
        zdir = cfg.get("zotero_data_dir", "")
        if not zdir:
            raise HTTPException(status_code=400, detail="Zotero data directory is not configured.")
        paper = db.get_paper(paper_id)
        if not paper:
            raise HTTPException(status_code=404, detail="Paper not found")
        pdf_bytes = (db.paths.pdf_dir / paper["pdf_filename"]).read_bytes() if paper.get("has_pdf") else None
        try:
            return push_paper_to_zotero(
                zdir,
                paper=paper,
                pdf_bytes=pdf_bytes,
                markdown_content=paper.get("markdown", ""),
                collection_name=req.collection_name,
            )
        except Exception as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    return app


def main() -> None:
    cfg = load_config()
    host = cfg.get("host", "127.0.0.1")
    port = int(cfg.get("port", 8765))
    if os.environ.get("WELITHUB_NO_BROWSER") != "1":
        webbrowser.open(f"http://{host}:{port}")
    uvicorn.run("welithub.server:create_app", factory=True, host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
