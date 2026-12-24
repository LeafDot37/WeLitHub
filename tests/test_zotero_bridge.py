"""Tests for optional Zotero 7 SQLite bridge using an isolated temporary database."""

import sqlite3
from pathlib import Path

from welithub.config import DataPaths
from welithub.connectors.zotero_bridge import check_zotero_dir, import_from_zotero, push_paper_to_zotero
from welithub.db import VaultDB


def _create_minimal_zotero_db(zdir: Path) -> None:
    zdir.mkdir(parents=True, exist_ok=True)
    (zdir / "storage").mkdir(exist_ok=True)
    conn = sqlite3.connect(zdir / "zotero.sqlite")
    conn.executescript(
        """
        CREATE TABLE libraries (libraryID INTEGER PRIMARY KEY);
        INSERT INTO libraries VALUES (1);
        CREATE TABLE itemTypes (itemTypeID INTEGER PRIMARY KEY, typeName TEXT);
        INSERT INTO itemTypes VALUES (3, 'attachment'), (28, 'note'), (31, 'preprint');
        CREATE TABLE fieldsCombined (fieldID INTEGER PRIMARY KEY, fieldName TEXT);
        INSERT INTO fieldsCombined VALUES (1, 'title'), (2, 'abstractNote'), (6, 'date'), (8, 'DOI'), (10, 'url'), (107, 'archiveID');
        CREATE TABLE creatorTypes (creatorTypeID INTEGER PRIMARY KEY, creatorType TEXT);
        INSERT INTO creatorTypes VALUES (10, 'author');
        CREATE TABLE items (
            itemID INTEGER PRIMARY KEY, itemTypeID INT, dateAdded TEXT, dateModified TEXT,
            clientDateModified TEXT, libraryID INT, key TEXT, version INT, synced INT, clientVersion INT
        );
        CREATE TABLE deletedItems (itemID INTEGER PRIMARY KEY);
        CREATE TABLE itemDataValues (valueID INTEGER PRIMARY KEY, value UNIQUE);
        CREATE TABLE itemData (itemID INT, fieldID INT, valueID INT, PRIMARY KEY (itemID, fieldID));
        CREATE TABLE creators (creatorID INTEGER PRIMARY KEY, firstName TEXT, lastName TEXT, fieldMode INT);
        CREATE TABLE itemCreators (itemID INT, creatorID INT, creatorTypeID INT, orderIndex INT, PRIMARY KEY (itemID, creatorID, creatorTypeID, orderIndex));
        CREATE TABLE collections (
            collectionID INTEGER PRIMARY KEY, collectionName TEXT, parentCollectionID INT,
            clientDateModified TEXT, libraryID INT, key TEXT, version INT, synced INT, clientVersion INT
        );
        CREATE TABLE collectionItems (collectionID INT, itemID INT, orderIndex INT, PRIMARY KEY (collectionID, itemID));
        CREATE TABLE itemAttachments (
            itemID INTEGER PRIMARY KEY, parentItemID INT, linkMode INT, contentType TEXT,
            charsetID INT, path TEXT, syncState INT, storageModTime INT, storageHash TEXT
        );
        CREATE TABLE itemNotes (itemID INTEGER PRIMARY KEY, parentItemID INT, note TEXT, title TEXT);
        """
    )
    conn.commit()
    conn.close()


def test_push_and_import_zotero_roundtrip(tmp_path: Path, monkeypatch) -> None:
    zdir = tmp_path / "zotero"
    _create_minimal_zotero_db(zdir)
    monkeypatch.setattr("welithub.connectors.zotero_bridge.is_zotero_running", lambda: False)

    status = check_zotero_dir(zdir)
    assert status["exists"] is True

    res = push_paper_to_zotero(
        zdir,
        paper={
            "title": "Zotero Bridge Paper",
            "authors": ["Jane Doe"],
            "year": "2026",
            "arxiv_id": "2601.12345",
            "abstract": "Testing Zotero roundtrip.",
        },
        pdf_bytes=b"%PDF-1.4\n%%EOF",
        markdown_content="# Note\nHello Zotero",
        collection_name="TestCol",
    )
    assert res["collection"] == "TestCol"

    vdir = tmp_path / "vault_data"
    paths = DataPaths(vdir, vdir / "w.sqlite", vdir / "pdfs", vdir / "notes", vdir / "inbox")
    for d in (paths.data_dir, paths.pdf_dir, paths.notes_dir, paths.inbox_dir):
        d.mkdir(parents=True, exist_ok=True)
    vault = VaultDB(paths)

    imp = import_from_zotero(zdir, vault, collection_name="TestCol")
    assert imp["imported"] == 1
    papers = vault.list_papers()
    assert len(papers) == 1
    assert papers[0]["has_pdf"] is True
