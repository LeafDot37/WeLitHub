"""SQLite + local MD/PDF vault storage for WeLitHub."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DataPaths


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def sanitize_filename(name: str, max_len: int = 80) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name or "").strip()
    cleaned = re.sub(r"\s+", "_", cleaned)
    return (cleaned[:max_len].strip("_") or "paper")


def normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (title or "").lower())


class VaultDB:
    """Manages Zotero-like folders, papers, PDFs, Markdown notes, highlights, margin notes, and relay tasks."""

    def __init__(self, paths: DataPaths) -> None:
        self.paths = paths
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.paths.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS folders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    parent_id INTEGER REFERENCES folders(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS papers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    authors_json TEXT NOT NULL DEFAULT '[]',
                    year TEXT NOT NULL DEFAULT '',
                    date TEXT NOT NULL DEFAULT '',
                    venue TEXT NOT NULL DEFAULT '',
                    arxiv_id TEXT NOT NULL DEFAULT '',
                    doi TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    pdf_filename TEXT NOT NULL DEFAULT '',
                    md_filename TEXT NOT NULL DEFAULT '',
                    abstract TEXT NOT NULL DEFAULT '',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    source TEXT NOT NULL DEFAULT 'manual',
                    zotero_key TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS paper_folders (
                    paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                    folder_id INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
                    PRIMARY KEY (paper_id, folder_id)
                );
                CREATE TABLE IF NOT EXISTS highlights (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                    page INTEGER NOT NULL DEFAULT 1,
                    color TEXT NOT NULL DEFAULT 'yellow',
                    selected_text TEXT NOT NULL DEFAULT '',
                    note_text TEXT NOT NULL DEFAULT '',
                    rects_json TEXT NOT NULL DEFAULT '[]',
                    author TEXT NOT NULL DEFAULT 'user',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS relay_batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    source_type TEXT NOT NULL DEFAULT 'manual',
                    raw_filename TEXT NOT NULL DEFAULT '',
                    raw_text TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS relay_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id INTEGER REFERENCES relay_batches(id) ON DELETE CASCADE,
                    sender TEXT NOT NULL DEFAULT '',
                    source_group TEXT NOT NULL DEFAULT '',
                    raw_text TEXT NOT NULL DEFAULT '',
                    candidate_title TEXT NOT NULL DEFAULT '',
                    arxiv_id TEXT NOT NULL DEFAULT '',
                    doi TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    attached_pdf_path TEXT NOT NULL DEFAULT '',
                    target_ai TEXT NOT NULL DEFAULT 'ide_queue',
                    custom_prompt TEXT NOT NULL DEFAULT '',
                    save_target TEXT NOT NULL DEFAULT 'vault',
                    target_folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL,
                    target_zotero_collection TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    result_paper_id INTEGER REFERENCES papers(id) ON DELETE SET NULL,
                    ai_response TEXT NOT NULL DEFAULT '',
                    error_msg TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS companion_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    provider_id TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    context_ref TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            cnt = conn.execute("SELECT COUNT(*) FROM folders").fetchone()[0]
            if cnt == 0:
                now = utc_now()
                for name in ("Inbox", "AI Safety & Agents", "Benchmarks"):
                    conn.execute(
                        "INSERT INTO folders(name, parent_id, created_at, updated_at) VALUES (?, NULL, ?, ?)",
                        (name, now, now),
                    )

    # ---------------- Folder operations ----------------
    def list_folders(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT f.*, (SELECT COUNT(*) FROM paper_folders pf WHERE pf.folder_id = f.id) AS paper_count
                FROM folders f
                ORDER BY COALESCE(f.parent_id, 0), f.id
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def create_folder(self, name: str, parent_id: int | None = None) -> dict[str, Any]:
        clean = name.strip()
        if not clean:
            raise ValueError("Folder name cannot be empty")
        now = utc_now()
        with self._connect() as conn:
            if parent_id is not None:
                exists = conn.execute("SELECT 1 FROM folders WHERE id=?", (parent_id,)).fetchone()
                if not exists:
                    raise ValueError(f"Parent folder {parent_id} not found")
            cur = conn.execute(
                "INSERT INTO folders(name, parent_id, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (clean, parent_id, now, now),
            )
            row = conn.execute("SELECT * FROM folders WHERE id=?", (cur.lastrowid,)).fetchone()
            return dict(row)

    def rename_folder(self, folder_id: int, new_name: str) -> dict[str, Any]:
        clean = new_name.strip()
        if not clean:
            raise ValueError("Folder name cannot be empty")
        now = utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE folders SET name=?, updated_at=? WHERE id=?",
                (clean, now, folder_id),
            )
            if cur.rowcount == 0:
                raise ValueError(f"Folder {folder_id} not found")
            row = conn.execute("SELECT * FROM folders WHERE id=?", (folder_id,)).fetchone()
            return dict(row)

    def move_folder(self, folder_id: int, new_parent_id: int | None) -> dict[str, Any]:
        if new_parent_id == folder_id:
            raise ValueError("Cannot move a folder into itself")
        now = utc_now()
        with self._connect() as conn:
            # Prevent cycle
            cur_pid = new_parent_id
            while cur_pid is not None:
                if cur_pid == folder_id:
                    raise ValueError("Cannot move folder into its own descendant")
                r = conn.execute("SELECT parent_id FROM folders WHERE id=?", (cur_pid,)).fetchone()
                cur_pid = r["parent_id"] if r else None
            conn.execute(
                "UPDATE folders SET parent_id=?, updated_at=? WHERE id=?",
                (new_parent_id, now, folder_id),
            )
            row = conn.execute("SELECT * FROM folders WHERE id=?", (folder_id,)).fetchone()
            return dict(row)

    def delete_folder(self, folder_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM folders WHERE id=?", (folder_id,))

    # ---------------- Paper & Vault operations ----------------
    def _row_to_paper(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["authors"] = json.loads(d.pop("authors_json", "[]"))
        d["tags"] = json.loads(d.pop("tags_json", "[]"))
        frows = conn.execute(
            "SELECT f.id, f.name FROM folders f JOIN paper_folders pf ON f.id=pf.folder_id WHERE pf.paper_id=?",
            (d["id"],),
        ).fetchall()
        d["folders"] = [dict(fr) for fr in frows]
        d["has_pdf"] = bool(d["pdf_filename"] and (self.paths.pdf_dir / d["pdf_filename"]).exists())
        d["highlight_count"] = conn.execute(
            "SELECT COUNT(*) FROM highlights WHERE paper_id=?", (d["id"],)
        ).fetchone()[0]
        return d

    def list_papers(
        self,
        folder_id: int | None = None,
        query: str = "",
        tag: str = "",
        unfiled_only: bool = False,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            sql = "SELECT DISTINCT p.* FROM papers p "
            params: list[Any] = []
            wheres: list[str] = []
            if folder_id is not None:
                # Include child folders recursively
                col_ids = [folder_id]
                queue = [folder_id]
                while queue:
                    cid = queue.pop(0)
                    for ch in conn.execute("SELECT id FROM folders WHERE parent_id=?", (cid,)).fetchall():
                        if ch["id"] not in col_ids:
                            col_ids.append(ch["id"])
                            queue.append(ch["id"])
                placeholders = ",".join("?" for _ in col_ids)
                sql += f"JOIN paper_folders pf ON p.id=pf.paper_id "
                wheres.append(f"pf.folder_id IN ({placeholders})")
                params.extend(col_ids)
            elif unfiled_only:
                wheres.append("p.id NOT IN (SELECT paper_id FROM paper_folders)")

            if query.strip():
                like = f"%{query.strip()}%"
                wheres.append("(p.title LIKE ? OR p.abstract LIKE ? OR p.authors_json LIKE ? OR p.arxiv_id LIKE ?)")
                params.extend([like, like, like, like])
            if tag.strip():
                wheres.append("p.tags_json LIKE ?")
                params.append(f"%{tag.strip()}%")
            if wheres:
                sql += "WHERE " + " AND ".join(wheres) + " "
            sql += "ORDER BY p.updated_at DESC, p.id DESC"
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_paper(conn, r) for r in rows]

    def get_paper(self, paper_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM papers WHERE id=?", (paper_id,)).fetchone()
            if not row:
                return None
            p = self._row_to_paper(conn, row)
            p["markdown"] = self.get_markdown(paper_id, _paper=p)
            p["highlights"] = self.list_highlights(paper_id)
            return p

    def find_paper(
        self, arxiv_id: str = "", doi: str = "", title: str = ""
    ) -> dict[str, Any] | None:
        nt = normalize_title(title)
        with self._connect() as conn:
            for r in conn.execute("SELECT * FROM papers").fetchall():
                if arxiv_id and r["arxiv_id"] == arxiv_id:
                    return self._row_to_paper(conn, r)
                if doi and r["doi"] and r["doi"].lower() == doi.lower():
                    return self._row_to_paper(conn, r)
                if nt and len(nt) >= 10 and normalize_title(r["title"]) == nt:
                    return self._row_to_paper(conn, r)
        return None

    def create_or_update_paper(
        self,
        title: str,
        authors: list[str] | None = None,
        year: str = "",
        date: str = "",
        venue: str = "",
        arxiv_id: str = "",
        doi: str = "",
        url: str = "",
        abstract: str = "",
        tags: list[str] | None = None,
        source: str = "manual",
        folder_ids: list[int] | None = None,
        pdf_bytes: bytes | None = None,
        markdown_content: str | None = None,
        zotero_key: str = "",
    ) -> dict[str, Any]:
        now = utc_now()
        existing = self.find_paper(arxiv_id=arxiv_id, doi=doi, title=title)
        with self._connect() as conn:
            if existing:
                pid = existing["id"]
                merged_tags = list(dict.fromkeys((existing["tags"] or []) + (tags or [])))
                conn.execute(
                    """
                    UPDATE papers SET
                      authors_json = CASE WHEN ? != '[]' THEN ? ELSE authors_json END,
                      year = COALESCE(NULLIF(?, ''), year),
                      date = COALESCE(NULLIF(?, ''), date),
                      venue = COALESCE(NULLIF(?, ''), venue),
                      arxiv_id = COALESCE(NULLIF(?, ''), arxiv_id),
                      doi = COALESCE(NULLIF(?, ''), doi),
                      url = COALESCE(NULLIF(?, ''), url),
                      abstract = COALESCE(NULLIF(?, ''), abstract),
                      tags_json = ?,
                      zotero_key = COALESCE(NULLIF(?, ''), zotero_key),
                      updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        json.dumps(authors or [], ensure_ascii=False),
                        json.dumps(authors or [], ensure_ascii=False),
                        year,
                        date,
                        venue,
                        arxiv_id,
                        doi,
                        url,
                        abstract,
                        json.dumps(merged_tags, ensure_ascii=False),
                        zotero_key,
                        now,
                        pid,
                    ),
                )
            else:
                cur = conn.execute(
                    """
                    INSERT INTO papers(
                      title, authors_json, year, date, venue, arxiv_id, doi, url,
                      abstract, tags_json, source, zotero_key, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        title.strip(),
                        json.dumps(authors or [], ensure_ascii=False),
                        year,
                        date,
                        venue,
                        arxiv_id,
                        doi,
                        url,
                        abstract,
                        json.dumps(tags or [], ensure_ascii=False),
                        source,
                        zotero_key,
                        now,
                        now,
                    ),
                )
                pid = int(cur.lastrowid)

            if folder_ids:
                for fid in folder_ids:
                    conn.execute(
                        "INSERT OR IGNORE INTO paper_folders(paper_id, folder_id) VALUES (?, ?)",
                        (pid, fid),
                    )

            row = conn.execute("SELECT * FROM papers WHERE id=?", (pid,)).fetchone()
            md_name = row["md_filename"] or f"{pid}_{sanitize_filename(title, 50)}.md"
            pdf_name = row["pdf_filename"]

            if pdf_bytes and pdf_bytes.lstrip().startswith(b"%PDF"):
                pdf_name = pdf_name or f"{pid}_{sanitize_filename(title, 50)}.pdf"
                (self.paths.pdf_dir / pdf_name).write_bytes(pdf_bytes)

            conn.execute(
                "UPDATE papers SET md_filename=?, pdf_filename=?, updated_at=? WHERE id=?",
                (md_name, pdf_name, now, pid),
            )

        md_path = self.paths.notes_dir / md_name
        if markdown_content is not None:
            md_path.write_text(markdown_content, encoding="utf-8")
        elif not md_path.exists():
            md_path.write_text(
                self._default_markdown(
                    title=title,
                    authors=authors or [],
                    year=year,
                    arxiv_id=arxiv_id,
                    doi=doi,
                    url=url,
                    abstract=abstract,
                ),
                encoding="utf-8",
            )
        result = self.get_paper(pid)
        assert result is not None
        return result

    def set_paper_folders(self, paper_id: int, folder_ids: list[int]) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as conn:
            conn.execute("DELETE FROM paper_folders WHERE paper_id=?", (paper_id,))
            for fid in folder_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO paper_folders(paper_id, folder_id) VALUES (?, ?)",
                    (paper_id, fid),
                )
            conn.execute("UPDATE papers SET updated_at=? WHERE id=?", (now, paper_id))
        res = self.get_paper(paper_id)
        if not res:
            raise ValueError(f"Paper {paper_id} not found")
        return res

    def delete_paper(self, paper_id: int) -> None:
        with self._connect() as conn:
            row = conn.execute("SELECT pdf_filename, md_filename FROM papers WHERE id=?", (paper_id,)).fetchone()
            if row:
                if row["pdf_filename"]:
                    (self.paths.pdf_dir / row["pdf_filename"]).unlink(missing_ok=True)
                if row["md_filename"]:
                    (self.paths.notes_dir / row["md_filename"]).unlink(missing_ok=True)
            conn.execute("DELETE FROM papers WHERE id=?", (paper_id,))

    def _default_markdown(
        self,
        title: str,
        authors: list[str],
        year: str,
        arxiv_id: str,
        doi: str,
        url: str,
        abstract: str,
    ) -> str:
        return "\n".join(
            [
                f"# {title}",
                "",
                f"- **Authors**: {', '.join(authors) if authors else '-'}",
                f"- **Year**: {year or '-'}",
                f"- **arXiv / DOI**: `{arxiv_id or '-'}` / `{doi or '-'}`",
                f"- **URL**: {url or '-'}",
                "",
                "## 1. What It Does / 项目做了什么",
                "（待 AI 或手动补充）",
                "",
                "## 2. How It Works / 怎么做的",
                "（待 AI 或手动补充）",
                "",
                "## 3. Key Innovations / 创新点是什么",
                "（待 AI 或手动补充）",
                "",
                "## 4. Takeaways / 对我们的启发",
                "（待 AI 或手动补充）",
                "",
                "## Abstract",
                f"> {abstract or 'No abstract available.'}",
                "",
            ]
        )

    def get_markdown(self, paper_id: int, _paper: dict[str, Any] | None = None) -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT md_filename, title, authors_json, year, arxiv_id, doi, url, abstract FROM papers WHERE id=?", (paper_id,)).fetchone()
            if not row:
                return ""
            if row["md_filename"]:
                p = self.paths.notes_dir / row["md_filename"]
                if p.exists():
                    return p.read_text(encoding="utf-8")
            return self._default_markdown(
                row["title"],
                json.loads(row["authors_json"] or "[]"),
                row["year"],
                row["arxiv_id"],
                row["doi"],
                row["url"],
                row["abstract"],
            )

    def save_markdown(self, paper_id: int, content: str) -> Path:
        now = utc_now()
        with self._connect() as conn:
            row = conn.execute("SELECT md_filename, title FROM papers WHERE id=?", (paper_id,)).fetchone()
            if not row:
                raise ValueError(f"Paper {paper_id} not found")
            md_name = row["md_filename"] or f"{paper_id}_{sanitize_filename(row['title'], 50)}.md"
            p = self.paths.notes_dir / md_name
            p.write_text(content, encoding="utf-8")
            conn.execute("UPDATE papers SET md_filename=?, updated_at=? WHERE id=?", (md_name, now, paper_id))
            return p

    # ---------------- Highlights & Margin Notes ----------------
    def list_highlights(self, paper_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM highlights WHERE paper_id=? ORDER BY page ASC, id ASC",
                (paper_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["rects"] = json.loads(d.pop("rects_json", "[]"))
                out.append(d)
            return out

    def add_highlight(
        self,
        paper_id: int,
        page: int,
        selected_text: str,
        note_text: str = "",
        color: str = "yellow",
        rects: list[dict[str, float]] | None = None,
        author: str = "user",
    ) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO highlights(paper_id, page, color, selected_text, note_text, rects_json, author, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    paper_id,
                    max(1, int(page)),
                    color,
                    selected_text,
                    note_text,
                    json.dumps(rects or []),
                    author,
                    now,
                    now,
                ),
            )
            r = conn.execute("SELECT * FROM highlights WHERE id=?", (cur.lastrowid,)).fetchone()
            d = dict(r)
            d["rects"] = json.loads(d.pop("rects_json", "[]"))
            return d

    def update_highlight(self, highlight_id: int, note_text: str | None = None, color: str | None = None) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM highlights WHERE id=?", (highlight_id,)).fetchone()
            if not row:
                raise ValueError(f"Highlight {highlight_id} not found")
            new_note = row["note_text"] if note_text is None else note_text
            new_color = row["color"] if color is None else color
            conn.execute(
                "UPDATE highlights SET note_text=?, color=?, updated_at=? WHERE id=?",
                (new_note, new_color, now, highlight_id),
            )
            r = conn.execute("SELECT * FROM highlights WHERE id=?", (highlight_id,)).fetchone()
            d = dict(r)
            d["rects"] = json.loads(d.pop("rects_json", "[]"))
            return d

    def delete_highlight(self, highlight_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM highlights WHERE id=?", (highlight_id,))

    # ---------------- Relay Batches & Tasks ----------------
    def create_relay_batch(
        self,
        title: str,
        source_type: str,
        raw_filename: str,
        raw_text: str,
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO relay_batches(title, source_type, raw_filename, raw_text, created_at) VALUES (?, ?, ?, ?, ?)",
                (title, source_type, raw_filename, raw_text, now),
            )
            batch_id = int(cur.lastrowid)
            created_tasks = []
            for it in items:
                tcur = conn.execute(
                    """
                    INSERT INTO relay_tasks(
                      batch_id, sender, source_group, raw_text, candidate_title,
                      arxiv_id, doi, url, attached_pdf_path, target_ai, custom_prompt,
                      save_target, target_folder_id, target_zotero_collection, status,
                      created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        batch_id,
                        it.get("sender", ""),
                        it.get("source_group", ""),
                        it.get("raw_text", ""),
                        it.get("candidate_title", ""),
                        it.get("arxiv_id", ""),
                        it.get("doi", ""),
                        it.get("url", ""),
                        it.get("attached_pdf_path", ""),
                        it.get("target_ai", "ide_queue"),
                        it.get("custom_prompt", ""),
                        it.get("save_target", "vault"),
                        it.get("target_folder_id"),
                        it.get("target_zotero_collection", ""),
                        it.get("status", "pending"),
                        now,
                        now,
                    ),
                )
                row = conn.execute("SELECT * FROM relay_tasks WHERE id=?", (tcur.lastrowid,)).fetchone()
                created_tasks.append(dict(row))
        return {"batch_id": batch_id, "title": title, "tasks": created_tasks}

    def list_relay_tasks(self, status: str = "") -> list[dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM relay_tasks WHERE status=? ORDER BY id DESC", (status,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM relay_tasks ORDER BY id DESC LIMIT 200").fetchall()
            return [dict(r) for r in rows]

    def get_relay_task(self, task_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM relay_tasks WHERE id=?", (task_id,)).fetchone()
            return dict(r) if r else None

    def update_relay_task(self, task_id: int, **fields: Any) -> dict[str, Any]:
        if not fields:
            t = self.get_relay_task(task_id)
            if not t:
                raise ValueError(f"Task {task_id} not found")
            return t
        fields["updated_at"] = utc_now()
        cols = ", ".join(f"{k}=?" for k in fields)
        vals = list(fields.values()) + [task_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE relay_tasks SET {cols} WHERE id=?", vals)
            r = conn.execute("SELECT * FROM relay_tasks WHERE id=?", (task_id,)).fetchone()
            if not r:
                raise ValueError(f"Task {task_id} not found")
            return dict(r)

    def delete_relay_task(self, task_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM relay_tasks WHERE id=?", (task_id,))

    # ---------------- AI Companion Chat History ----------------
    def list_companion_messages(self, paper_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM companion_messages WHERE paper_id=? ORDER BY id ASC",
                (paper_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def add_companion_message(
        self,
        paper_id: int,
        role: str,
        content: str,
        provider_id: str = "",
        context_ref: str = "",
    ) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO companion_messages(paper_id, role, provider_id, content, context_ref, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (paper_id, role, provider_id, content, context_ref, now),
            )
            r = conn.execute("SELECT * FROM companion_messages WHERE id=?", (cur.lastrowid,)).fetchone()
            return dict(r)
