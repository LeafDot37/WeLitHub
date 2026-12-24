"""Tests for Zotero-like folder tree, MD+PDF vault, highlights, and margin notes."""

from pathlib import Path

import pytest

from welithub.config import DataPaths
from welithub.db import VaultDB


def _make_vault(tmp_path: Path) -> VaultDB:
    paths = DataPaths(
        data_dir=tmp_path,
        db_path=tmp_path / "welithub.sqlite",
        pdf_dir=tmp_path / "vault" / "pdfs",
        notes_dir=tmp_path / "vault" / "notes",
        inbox_dir=tmp_path / "inbox",
    )
    for d in (paths.data_dir, paths.pdf_dir, paths.notes_dir, paths.inbox_dir):
        d.mkdir(parents=True, exist_ok=True)
    return VaultDB(paths)


def test_folder_crud_and_cycle_guard(tmp_path: Path) -> None:
    db = _make_vault(tmp_path)
    root = db.create_folder("Safety")
    child = db.create_folder("Guardrails", parent_id=root["id"])
    renamed = db.rename_folder(child["id"], "Runtime Guardrails")
    assert renamed["name"] == "Runtime Guardrails"

    with pytest.raises(ValueError):
        db.move_folder(root["id"], child["id"])

    db.move_folder(child["id"], None)
    folders = {f["id"]: f for f in db.list_folders()}
    assert folders[child["id"]]["parent_id"] is None

    db.delete_folder(child["id"])
    assert child["id"] not in {f["id"] for f in db.list_folders()}


def test_paper_pdf_md_and_highlights(tmp_path: Path) -> None:
    db = _make_vault(tmp_path)
    f1 = db.create_folder("Benchmarks")
    f2 = db.create_folder("Harness")

    fake_pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
    paper = db.create_or_update_paper(
        title="Sample Paper on Agent Safety",
        authors=["Alice Smith", "Bob Lee"],
        year="2026",
        arxiv_id="2601.00001",
        folder_ids=[f1["id"], f2["id"]],
        pdf_bytes=fake_pdf,
    )
    assert paper["has_pdf"] is True
    assert len(paper["folders"]) == 2
    assert (db.paths.pdf_dir / paper["pdf_filename"]).read_bytes().startswith(b"%PDF")

    db.save_markdown(paper["id"], "# Sample\n\nUpdated note.")
    assert "Updated note." in db.get_markdown(paper["id"])

    hl = db.add_highlight(
        paper_id=paper["id"],
        page=2,
        selected_text="important theorem",
        note_text="Key insight for rollback",
        color="green",
        rects=[{"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.03}],
    )
    assert hl["page"] == 2
    upd = db.update_highlight(hl["id"], note_text="Revised margin note")
    assert upd["note_text"] == "Revised margin note"
    assert len(db.list_highlights(paper["id"])) == 1

    db.delete_highlight(hl["id"])
    assert db.list_highlights(paper["id"]) == []
