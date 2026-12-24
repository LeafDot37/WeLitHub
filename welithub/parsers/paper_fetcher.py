"""Academic paper metadata resolver and PDF downloader."""

from __future__ import annotations

import io
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import requests

USER_AGENT = "WeLitHub/0.1 (Open-Source Literature Relay)"
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


@dataclass
class ResolvedPaper:
    title: str
    authors: list[str] = field(default_factory=list)
    year: str = ""
    date: str = ""
    venue: str = ""
    arxiv_id: str = ""
    doi: str = ""
    url: str = ""
    pdf_url: str = ""
    abstract: str = ""
    tags: list[str] = field(default_factory=list)


def extract_arxiv_id(text: str | None) -> str:
    if not text:
        return ""
    m = re.search(r"(\d{4}\.\d{4,5})(?:v\d+)?", text)
    return m.group(1) if m else ""


def _parse_arxiv_xml(xml_text: str) -> list[ResolvedPaper]:
    root = ET.fromstring(xml_text)
    out: list[ResolvedPaper] = []
    for entry in root.findall("atom:entry", ATOM_NS):
        id_url = (entry.findtext("atom:id", "", ATOM_NS) or "").strip()
        aid = extract_arxiv_id(id_url)
        title = re.sub(r"\s+", " ", (entry.findtext("atom:title", "", ATOM_NS) or "")).strip()
        if not title or title == "Error":
            continue
        abstract = re.sub(r"\s+", " ", (entry.findtext("atom:summary", "", ATOM_NS) or "")).strip()
        pub = (entry.findtext("atom:published", "", ATOM_NS) or "").strip()[:10]
        authors = [
            (a.findtext("atom:name", "", ATOM_NS) or "").strip()
            for a in entry.findall("atom:author", ATOM_NS)
        ]
        doi = entry.findtext("arxiv:doi", "", ATOM_NS) or (f"10.48550/arXiv.{aid}" if aid else "")
        cats = [c.attrib.get("term", "") for c in entry.findall("atom:category", ATOM_NS) if c.attrib.get("term")]
        out.append(
            ResolvedPaper(
                title=title,
                authors=[a for a in authors if a],
                year=pub[:4],
                date=pub,
                venue="arXiv",
                arxiv_id=aid,
                doi=doi,
                url=f"https://arxiv.org/abs/{aid}" if aid else id_url,
                pdf_url=f"https://arxiv.org/pdf/{aid}.pdf" if aid else "",
                abstract=abstract,
                tags=cats,
            )
        )
    return out


def resolve_arxiv(arxiv_id: str) -> ResolvedPaper | None:
    aid = extract_arxiv_id(arxiv_id)
    if not aid:
        return None
    for attempt in range(2):
        try:
            r = requests.get(
                f"https://export.arxiv.org/api/query?id_list={aid}&max_results=1",
                headers={"User-Agent": USER_AGENT},
                timeout=25,
            )
            if r.status_code == 200:
                hits = _parse_arxiv_xml(r.text)
                if hits:
                    return hits[0]
        except Exception:
            time.sleep(1.0 * (attempt + 1))
    return None


def _reconstruct_abstract(inv_idx: dict[str, list[int]] | None) -> str:
    if not inv_idx:
        return ""
    words: dict[int, str] = {}
    for tok, pos_list in inv_idx.items():
        for p in pos_list:
            words[p] = tok
    return " ".join(words[k] for k in sorted(words))


def search_openalex(query: str, limit: int = 3) -> list[ResolvedPaper]:
    try:
        r = requests.get(
            "https://api.openalex.org/works",
            params={"search": query, "per-page": limit},
            headers={"User-Agent": USER_AGENT},
            timeout=20,
        )
        if r.status_code != 200:
            return []
        results: list[ResolvedPaper] = []
        for w in r.json().get("results", []):
            title = (w.get("title") or "").strip()
            if not title:
                continue
            doi_raw = w.get("doi") or ""
            doi = doi_raw.replace("https://doi.org/", "").strip()
            aid = ""
            pdf_url = (w.get("open_access") or {}).get("oa_url") or ""
            for loc in [w.get("primary_location") or {}, *(w.get("locations") or [])]:
                aid = aid or extract_arxiv_id(loc.get("landing_page_url")) or extract_arxiv_id(loc.get("pdf_url"))
                pdf_url = pdf_url or (loc.get("pdf_url") or "")
            if aid and not pdf_url:
                pdf_url = f"https://arxiv.org/pdf/{aid}.pdf"
            authors = [(a.get("author") or {}).get("display_name", "") for a in w.get("authorships", [])]
            venue = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
            results.append(
                ResolvedPaper(
                    title=title,
                    authors=[a for a in authors if a],
                    year=str(w.get("publication_year") or ""),
                    date=w.get("publication_date") or "",
                    venue=venue,
                    arxiv_id=aid,
                    doi=doi,
                    url=(w.get("primary_location") or {}).get("landing_page_url") or doi_raw or "",
                    pdf_url=pdf_url,
                    abstract=_reconstruct_abstract(w.get("abstract_inverted_index")),
                )
            )
        return results
    except Exception:
        return []


def resolve_paper_metadata(
    arxiv_id: str = "",
    doi: str = "",
    url: str = "",
    title: str = "",
) -> ResolvedPaper | None:
    aid = extract_arxiv_id(arxiv_id) or extract_arxiv_id(url) or extract_arxiv_id(doi)
    if aid:
        pm = resolve_arxiv(aid)
        if pm:
            return pm
    query = title or doi or url
    if not query:
        return None
    hits = search_openalex(query, limit=3)
    if hits:
        return hits[0]
    try:
        r = requests.get(
            "https://export.arxiv.org/api/query",
            params={"search_query": f'all:"{query[:120]}"', "max_results": 2},
            headers={"User-Agent": USER_AGENT},
            timeout=20,
        )
        if r.status_code == 200:
            ax = _parse_arxiv_xml(r.text)
            if ax:
                return ax[0]
    except Exception:
        pass
    return None


def download_pdf(candidates: list[str], timeout: int = 30) -> bytes | None:
    seen: set[str] = set()
    for raw in candidates:
        u = (raw or "").strip()
        if not u or u in seen:
            continue
        seen.add(u)
        aid = extract_arxiv_id(u)
        if aid and "arxiv.org/abs/" in u:
            u = f"https://arxiv.org/pdf/{aid}.pdf"
        try:
            r = requests.get(u, headers={"User-Agent": USER_AGENT}, timeout=timeout, allow_redirects=True)
            if r.status_code == 200 and len(r.content) > 4096 and r.content.lstrip().startswith(b"%PDF"):
                return r.content
        except Exception:
            continue
    return None


def extract_pdf_text(pdf_bytes: bytes, max_pages: int = 12) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages = []
        for pg in reader.pages[:max_pages]:
            txt = (pg.extract_text() or "").strip()
            if txt:
                pages.append(txt)
        return "\n\n".join(pages)
    except Exception:
        return ""
