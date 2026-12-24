"""Optional Zotero 7 SQLite + local storage bridge (import & export/write)."""

from __future__ import annotations

import hashlib
import html
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..db import VaultDB, sanitize_filename

ZOTERO_ALPHABET = "23456789ABCDEFGHIJKLMNPQRSTUVWXZ"


def is_zotero_running() -> bool:
    if os.name != "nt":
        return False
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq zotero.exe", "/NH"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return "zotero.exe" in out.lower()
    except Exception:
        return False


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _extract_arxiv_id(text: str | None) -> str:
    if not text:
        return ""
    m = re.search(r"(\d{4}\.\d{4,5})(?:v\d+)?", text)
    return m.group(1) if m else ""


def check_zotero_dir(zotero_dir: str | Path) -> dict[str, Any]:
    p = Path(zotero_dir) if zotero_dir else None
    if not p or not str(zotero_dir).strip():
        return {"configured": False, "exists": False, "running": False, "collections": []}
    db_path = p / "zotero.sqlite"
    if not db_path.exists():
        return {"configured": True, "exists": False, "running": is_zotero_running(), "collections": []}
    fd, tmp = tempfile.mkstemp(suffix=".sqlite", prefix="welithub_zro_")
    os.close(fd)
    try:
        shutil.copy2(db_path, tmp)
        conn = sqlite3.connect(tmp)
        conn.row_factory = sqlite3.Row
        cols = [
            dict(r)
            for r in conn.execute(
                "SELECT collectionID, collectionName, parentCollectionID FROM collections WHERE libraryID=1 ORDER BY parentCollectionID, collectionID"
            ).fetchall()
        ]
        conn.close()
        return {"configured": True, "exists": True, "running": is_zotero_running(), "collections": cols}
    finally:
        Path(tmp).unlink(missing_ok=True)


def _zotero_html_to_markdown(title: str, raw_html: str) -> str:
    """Convert Zotero rich-text HTML note into clean Markdown."""
    text = raw_html
    text = re.sub(r"<h2[^>]*>(.*?)</h2>", r"\n## \1\n", text, flags=re.S | re.I)
    text = re.sub(r"<h3[^>]*>(.*?)</h3>", r"\n### \1\n", text, flags=re.S | re.I)
    text = re.sub(r"<li[^>]*>(.*?)</li>", r"\n- \1", text, flags=re.S | re.I)
    text = re.sub(r"</?(?:p|div|br|ul|ol)[^>]*>", "\n", text, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    lines = [ln.rstrip() for ln in text.splitlines()]
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if not cleaned:
        return ""
    if cleaned.startswith("#"):
        return cleaned + "\n"
    return f"# {title}\n\n{cleaned}\n"


def import_from_zotero(
    zotero_dir: str | Path,
    vault: VaultDB,
    collection_name: str = "",
    limit: int = 500,
) -> dict[str, int]:
    """Safely read a temporary copy of Zotero SQLite and import papers/PDFs/notes into WeLitHub."""
    db_path = Path(zotero_dir) / "zotero.sqlite"
    storage_dir = Path(zotero_dir) / "storage"
    if not db_path.exists():
        raise FileNotFoundError(f"zotero.sqlite not found at {db_path}")

    fd, tmp = tempfile.mkstemp(suffix=".sqlite", prefix="welithub_zimp_")
    os.close(fd)
    imported = 0
    try:
        shutil.copy2(db_path, tmp)
        conn = sqlite3.connect(tmp)
        conn.row_factory = sqlite3.Row

        z_cols = [
            dict(r)
            for r in conn.execute(
                "SELECT collectionID, collectionName, parentCollectionID FROM collections WHERE libraryID=1 ORDER BY COALESCE(parentCollectionID, 0), collectionID"
            ).fetchall()
        ]
        children_by_parent: dict[int | None, list[dict[str, Any]]] = {}
        for c in z_cols:
            children_by_parent.setdefault(c["parentCollectionID"], []).append(c)

        selected_z_cids: set[int] | None = None
        root_parent_override: dict[int, int | None] = {}
        if collection_name:
            roots = [c for c in z_cols if c["collectionName"] == collection_name]
            selected_z_cids = set()
            q = list(roots)
            for r in roots:
                root_parent_override[r["collectionID"]] = None
            while q:
                cur = q.pop(0)
                cid = cur["collectionID"]
                if cid in selected_z_cids:
                    continue
                selected_z_cids.add(cid)
                q.extend(children_by_parent.get(cid, []))

        # Map Zotero collections -> WeLitHub folders in topological parent-first order
        existing_folders = {(f["parent_id"], f["name"]): f["id"] for f in vault.list_folders()}
        col_id_to_folder: dict[int, int] = {}
        pending = [c for c in z_cols if selected_z_cids is None or c["collectionID"] in selected_z_cids]
        while pending:
            progressed = False
            next_pending = []
            for c in pending:
                cid = c["collectionID"]
                raw_pid = root_parent_override.get(cid, c["parentCollectionID"])
                if raw_pid is not None and raw_pid not in col_id_to_folder:
                    next_pending.append(c)
                    continue
                parent_fid = col_id_to_folder.get(raw_pid) if raw_pid is not None else None
                fid = existing_folders.get((parent_fid, c["collectionName"]))
                if not fid:
                    fid = vault.create_folder(c["collectionName"], parent_id=parent_fid)["id"]
                    existing_folders[(parent_fid, c["collectionName"])] = fid
                col_id_to_folder[cid] = fid
                progressed = True
            if not progressed:
                for c in next_pending:
                    fid = existing_folders.get((None, c["collectionName"]))
                    if not fid:
                        fid = vault.create_folder(c["collectionName"], parent_id=None)["id"]
                        existing_folders[(None, c["collectionName"])] = fid
                    col_id_to_folder[c["collectionID"]] = fid
                break
            pending = next_pending

        sql = (
            "SELECT DISTINCT i.itemID, i.key FROM items i "
            "JOIN itemTypes it ON i.itemTypeID=it.itemTypeID "
            "WHERE i.itemID NOT IN (SELECT itemID FROM deletedItems) "
            "AND it.typeName NOT IN ('attachment','note','annotation') "
        )
        params: list[Any] = []
        if selected_z_cids is not None:
            if not selected_z_cids:
                conn.close()
                return {"imported": 0}
            ph = ",".join("?" for _ in selected_z_cids)
            sql += f"AND i.itemID IN (SELECT ci.itemID FROM collectionItems ci WHERE ci.collectionID IN ({ph})) "
            params.extend(sorted(selected_z_cids))
        sql += "ORDER BY i.itemID DESC"
        if limit and limit > 0:
            sql += " LIMIT ?"
            params.append(limit)

        for row in conn.execute(sql, params).fetchall():
            iid = row["itemID"]
            fields = {
                r["fieldName"]: r["value"]
                for r in conn.execute(
                    "SELECT f.fieldName, iv.value FROM itemData id JOIN fieldsCombined f ON id.fieldID=f.fieldID JOIN itemDataValues iv ON id.valueID=iv.valueID WHERE id.itemID=?",
                    (iid,),
                ).fetchall()
            }
            title = fields.get("title", "").strip()
            if not title:
                continue
            authors = [
                f"{r['firstName'] or ''} {r['lastName'] or ''}".strip()
                for r in conn.execute(
                    "SELECT c.firstName, c.lastName FROM itemCreators ic JOIN creators c ON ic.creatorID=c.creatorID WHERE ic.itemID=? ORDER BY ic.orderIndex",
                    (iid,),
                ).fetchall()
            ]
            fids = [
                col_id_to_folder[r["collectionID"]]
                for r in conn.execute("SELECT collectionID FROM collectionItems WHERE itemID=?", (iid,)).fetchall()
                if r["collectionID"] in col_id_to_folder
            ]
            pdf_bytes = None
            for att in conn.execute(
                "SELECT i.key, ia.path, ia.contentType FROM itemAttachments ia JOIN items i ON ia.itemID=i.itemID WHERE ia.parentItemID=? AND ia.contentType='application/pdf'",
                (iid,),
            ).fetchall():
                if (att["path"] or "").startswith("storage:"):
                    p = storage_dir / att["key"] / att["path"][8:]
                    if p.exists():
                        pdf_bytes = p.read_bytes()
                        break
            note_row = conn.execute(
                "SELECT note FROM itemNotes WHERE parentItemID=? AND itemID NOT IN (SELECT itemID FROM deletedItems) LIMIT 1",
                (iid,),
            ).fetchone()
            md_content = None
            if note_row and note_row["note"]:
                md_content = _zotero_html_to_markdown(title, note_row["note"]) or None

            arxiv_id = _extract_arxiv_id(fields.get("url")) or _extract_arxiv_id(fields.get("DOI"))
            vault.create_or_update_paper(
                title=title,
                authors=authors,
                year=(fields.get("date") or "")[:4],
                date=(fields.get("date") or "")[:10],
                venue=fields.get("publicationTitle") or fields.get("proceedingsTitle") or "",
                arxiv_id=arxiv_id,
                doi=fields.get("DOI", ""),
                url=fields.get("url", ""),
                abstract=fields.get("abstractNote", ""),
                source="zotero_import",
                folder_ids=fids,
                pdf_bytes=pdf_bytes,
                markdown_content=md_content,
                zotero_key=row["key"],
            )
            imported += 1
        conn.close()
    finally:
        Path(tmp).unlink(missing_ok=True)
    return {"imported": imported}


def push_paper_to_zotero(
    zotero_dir: str | Path,
    paper: dict[str, Any],
    pdf_bytes: bytes | None = None,
    markdown_content: str = "",
    collection_name: str = "WeLitHub",
) -> dict[str, Any]:
    """Push a WeLitHub paper + PDF + rich-text summary note into local Zotero 7 SQLite."""
    if is_zotero_running():
        raise RuntimeError("Zotero desktop (zotero.exe) is currently running. Please close Zotero before writing.")
    p = Path(zotero_dir)
    db_path = p / "zotero.sqlite"
    storage_dir = p / "storage"
    if not db_path.exists():
        raise FileNotFoundError(f"zotero.sqlite not found at {db_path}")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(db_path, p / f"zotero.sqlite.welithub_bak.{stamp}")

    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    def gen_key(table: str) -> str:
        while True:
            k = "".join(secrets.choice(ZOTERO_ALPHABET) for _ in range(8))
            if not conn.execute(f"SELECT 1 FROM {table} WHERE libraryID=1 AND key=?", (k,)).fetchone():
                return k

    try:
        item_types = {r["typeName"]: r["itemTypeID"] for r in conn.execute("SELECT itemTypeID, typeName FROM itemTypes")}
        fields_map = {r["fieldName"]: r["fieldID"] for r in conn.execute("SELECT fieldID, fieldName FROM fieldsCombined")}
        author_ct = conn.execute("SELECT creatorTypeID FROM creatorTypes WHERE creatorType='author'").fetchone()[0]

        now = _utc_now()
        col_row = conn.execute(
            "SELECT collectionID FROM collections WHERE libraryID=1 AND collectionName=?",
            (collection_name or "WeLitHub",),
        ).fetchone()
        if col_row:
            col_id = int(col_row["collectionID"])
        else:
            col_id = int(
                conn.execute(
                    "INSERT INTO collections(collectionName, parentCollectionID, clientDateModified, libraryID, key, version, synced, clientVersion) "
                    "VALUES (?, NULL, ?, 1, ?, 0, 0, 0)",
                    (collection_name or "WeLitHub", now, gen_key("collections")),
                ).lastrowid
            )

        item_key = gen_key("items")
        item_id = int(
            conn.execute(
                "INSERT INTO items(itemTypeID, dateAdded, dateModified, clientDateModified, libraryID, key, version, synced, clientVersion) "
                "VALUES (?, ?, ?, ?, 1, ?, 0, 0, 0)",
                (item_types.get("preprint", 31), now, now, now, item_key),
            ).lastrowid
        )

        def set_field(iid: int, fname: str, val: str) -> None:
            if not val or fname not in fields_map:
                return
            conn.execute("INSERT OR IGNORE INTO itemDataValues(value) VALUES (?)", (val,))
            vid = conn.execute("SELECT valueID FROM itemDataValues WHERE value=?", (val,)).fetchone()[0]
            conn.execute("INSERT OR REPLACE INTO itemData(itemID, fieldID, valueID) VALUES (?, ?, ?)", (iid, fields_map[fname], vid))

        set_field(item_id, "title", paper.get("title", ""))
        set_field(item_id, "abstractNote", paper.get("abstract", ""))
        set_field(item_id, "date", paper.get("date") or paper.get("year") or "")
        set_field(item_id, "DOI", paper.get("doi", ""))
        set_field(item_id, "url", paper.get("url", ""))
        if paper.get("arxiv_id"):
            set_field(item_id, "archiveID", f"arXiv:{paper['arxiv_id']}")

        for idx, author in enumerate(paper.get("authors") or []):
            parts = author.strip().rsplit(" ", 1)
            fn, ln, fm = (parts[0], parts[1], 0) if len(parts) == 2 else ("", parts[0], 1)
            if not ln:
                continue
            cr = conn.execute(
                "SELECT creatorID FROM creators WHERE lastName=? AND firstName=? AND fieldMode=?",
                (ln, fn, fm),
            ).fetchone()
            cid = int(cr[0]) if cr else int(
                conn.execute("INSERT INTO creators(firstName, lastName, fieldMode) VALUES (?, ?, ?)", (fn, ln, fm)).lastrowid
            )
            conn.execute(
                "INSERT OR IGNORE INTO itemCreators(itemID, creatorID, creatorTypeID, orderIndex) VALUES (?, ?, ?, ?)",
                (item_id, cid, author_ct, idx),
            )

        conn.execute("INSERT OR IGNORE INTO collectionItems(collectionID, itemID, orderIndex) VALUES (?, ?, 0)", (col_id, item_id))

        if pdf_bytes and pdf_bytes.lstrip().startswith(b"%PDF"):
            att_key = gen_key("items")
            att_id = int(
                conn.execute(
                    "INSERT INTO items(itemTypeID, dateAdded, dateModified, clientDateModified, libraryID, key, version, synced, clientVersion) "
                    "VALUES (?, ?, ?, ?, 1, ?, 0, 0, 0)",
                    (item_types["attachment"], now, now, now, att_key),
                ).lastrowid
            )
            fname = sanitize_filename(paper.get("title", "paper"), 70) + ".pdf"
            (storage_dir / att_key).mkdir(parents=True, exist_ok=True)
            target_pdf = storage_dir / att_key / fname
            target_pdf.write_bytes(pdf_bytes)
            conn.execute(
                "INSERT INTO itemAttachments(itemID, parentItemID, linkMode, contentType, charsetID, path, syncState, storageModTime, storageHash) "
                "VALUES (?, ?, 0, 'application/pdf', NULL, ?, 0, ?, ?)",
                (att_id, item_id, f"storage:{fname}", int(target_pdf.stat().st_mtime * 1000), hashlib.md5(pdf_bytes).hexdigest()),
            )
            set_field(att_id, "title", "Full Text PDF")

        if markdown_content.strip():
            note_key = gen_key("items")
            note_id = int(
                conn.execute(
                    "INSERT INTO items(itemTypeID, dateAdded, dateModified, clientDateModified, libraryID, key, version, synced, clientVersion) "
                    "VALUES (?, ?, ?, ?, 1, ?, 0, 0, 0)",
                    (item_types["note"], now, now, now, note_key),
                ).lastrowid
            )
            paras = "".join(f"<p>{html.escape(line)}</p>" for line in markdown_content.splitlines() if line.strip())
            wrapped = f'<div class="zotero-note znv1"><div data-schema-version="9">{paras}</div></div>'
            conn.execute(
                "INSERT INTO itemNotes(itemID, parentItemID, note, title) VALUES (?, ?, ?, ?)",
                (note_id, item_id, wrapped, f"WeLitHub: {paper.get('title', '')[:120]}"),
            )

        conn.commit()
        return {"zotero_key": item_key, "collection": collection_name or "WeLitHub"}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
