"""General-purpose WeChat & chat log parser for .zip / .txt / pasted messages."""

from __future__ import annotations

import html
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import requests

# Matches WeChat 4.x merged export headers: "·Alice(Alice Smith)" followed by "2026年12月19日 12:51"
WECHAT4_SENDER_RE = re.compile(r"^·(?P<sender>.{1,40})$")
WECHAT4_TIME_RE = re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日\s+\d{1,2}:\d{2}(?::\d{2})?$")
DATE_ONLY_RE = re.compile(r"^\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?$")
LEGACY_HEADER_RE = re.compile(
    r"^(?P<sender>[\u4e00-\u9fffA-Za-z0-9_\-\.\s\(\)]{1,32}?)"
    r"(?:\s+(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+)?\d{1,2}:\d{2}(?::\d{2})?|\s*[:：])\s*$"
)
INLINE_SENDER_RE = re.compile(
    r"^(?P<sender>[\u4e00-\u9fffA-Za-z0-9_\-]{1,20})\s*[:：]\s*(?P<body>.+)$"
)
URL_RE = re.compile(r"https?://[^\s<>\]\)\"']+")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
LINK_TAG_RE = re.compile(r"^\[(?:链接|小程序|分享|文章|文件)\]\s*(.+)$")
ARXIV_RE = re.compile(r"(?:arxiv\.org/(?:abs|pdf|html)/|arXiv\s*[:：]?\s*)(\d{4}\.\d{4,5})", re.I)


@dataclass
class ParsedRelayItem:
    sender: str
    source_group: str
    raw_text: str
    candidate_title: str = ""
    arxiv_id: str = ""
    doi: str = ""
    url: str = ""
    attached_pdf_path: str = ""
    extra_urls: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "sender": self.sender,
            "source_group": self.source_group,
            "raw_text": self.raw_text,
            "candidate_title": self.candidate_title,
            "arxiv_id": self.arxiv_id,
            "doi": self.doi,
            "url": self.url,
            "attached_pdf_path": self.attached_pdf_path,
        }


def _split_chat_blocks(text: str) -> list[tuple[str, str]]:
    lines = text.splitlines()
    blocks: list[tuple[str, list[str]]] = []
    cur_sender = ""
    cur_lines: list[str] = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        m4 = WECHAT4_SENDER_RE.match(s)
        if m4 and i + 1 < len(lines) and WECHAT4_TIME_RE.match(lines[i + 1].strip()):
            if cur_lines:
                blocks.append((cur_sender, cur_lines))
            cur_sender = m4.group("sender").strip()
            cur_lines = []
            i += 2
            continue
        ml = LEGACY_HEADER_RE.match(s)
        if ml and not s.startswith("http") and not DATE_ONLY_RE.match(s):
            cand_l = ml.group("sender").strip()
            if not DATE_ONLY_RE.match(cand_l):
                if cur_lines:
                    blocks.append((cur_sender, cur_lines))
                cur_sender = cand_l
                cur_lines = []
                i += 1
                continue
        mi = INLINE_SENDER_RE.match(s)
        if mi and not s.startswith(("http", "https", "DOI", "arXiv")):
            cand = mi.group("sender").strip()
            if len(cand) <= 14 and not DATE_ONLY_RE.match(cand) and not any(w in cand for w in ("标题", "链接", "摘要", "来源", "题目")):
                if cur_lines:
                    blocks.append((cur_sender, cur_lines))
                cur_sender = cand
                cur_lines = [mi.group("body").strip()]
                i += 1
                continue
        cur_lines.append(lines[i])
        i += 1

    if cur_lines:
        blocks.append((cur_sender, cur_lines))
    return [(snd, "\n".join(ls).strip()) for snd, ls in blocks if "\n".join(ls).strip()]


def inspect_article_page(url: str) -> tuple[str, str, str]:
    """Fetch WeChat MP / blog / GitHub page to extract (page_title, arxiv_id, doi)."""
    try:
        r = requests.get(
            url,
            timeout=6,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
        )
        if r.status_code != 200:
            return "", "", ""
        body = html.unescape(r.text[:180000])
        m_title = re.search(r'<meta property="og:title" content="(.*?)"', body) or re.search(
            r"<title>(.*?)</title>", body, re.S
        )
        title = re.sub(r"\s+", " ", m_title.group(1)).strip() if m_title else ""
        # Skip sidebar digest noise by taking first direct arxiv mention
        m_ax = re.search(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5})", body)
        aid = m_ax.group(1) if m_ax else ""
        m_doi = DOI_RE.search(body)
        doi = ""
        if m_doi and "10.48550/arXiv." not in m_doi.group(1):
            doi = m_doi.group(1).rstrip(".,;)\"'<")
        return title, aid, doi
    except Exception:
        return "", "", ""


def parse_chat_text(
    raw_text: str,
    source_group: str = "",
    sender_filter: str = "",
    fetch_web_hints: bool = False,
    pdf_attachments: dict[str, str] | None = None,
) -> list[ParsedRelayItem]:
    """Parse chat text into structured relay candidate items."""
    pdf_attachments = pdf_attachments or {}
    blocks = _split_chat_blocks(raw_text)
    if not blocks:
        blocks = [("", raw_text.strip())]

    items: list[ParsedRelayItem] = []
    filt = sender_filter.strip().lower()

    for sender, body in blocks:
        if filt and sender and filt not in sender.lower():
            continue

        urls = URL_RE.findall(body)
        m_ax = ARXIV_RE.search(body)
        arxiv_id = m_ax.group(1) if m_ax else ""
        m_doi = DOI_RE.search(body)
        doi = m_doi.group(1).rstrip(".,;)\"'<") if m_doi else ""

        title = ""
        attached_pdf = ""
        for ln in body.splitlines():
            s = ln.strip()
            if not s:
                continue
            m_tag = LINK_TAG_RE.match(s)
            if m_tag:
                inner = URL_RE.sub("", m_tag.group(1)).strip()
                if s.startswith("[文件]") and inner in pdf_attachments:
                    attached_pdf = pdf_attachments[inner]
                    title = title or Path(inner).stem
                elif inner:
                    title = title or inner
            elif not s.startswith("http") and not title and len(s) >= 8:
                title = s[:140]

        main_url = urls[0] if urls else ""
        if fetch_web_hints and main_url and not arxiv_id and any(
            d in main_url for d in ("mp.weixin.qq.com", "github.com", "zhuanlan.zhihu.com")
        ):
            pt, waid, wdoi = inspect_article_page(main_url)
            title = pt or title
            arxiv_id = arxiv_id or waid
            doi = doi or wdoi

        # Skip pure small-talk messages with no URL, arXiv, DOI, file, or paper-like hint
        if not (urls or arxiv_id or doi or attached_pdf or "[链接]" in body or "[小程序]" in body):
            if len(body) < 25 or not re.search(r"[A-Za-z]{4,}", body):
                continue

        items.append(
            ParsedRelayItem(
                sender=sender or "Unknown",
                source_group=source_group,
                raw_text=body,
                candidate_title=title or main_url or arxiv_id or "Untitled Shared Item",
                arxiv_id=arxiv_id,
                doi=doi,
                url=main_url,
                attached_pdf_path=attached_pdf,
                extra_urls=urls,
            )
        )
    return items


def parse_uploaded_payload(
    filename: str,
    data: bytes,
    extract_dir: Path,
    sender_filter: str = "",
    fetch_web_hints: bool = False,
) -> tuple[str, list[ParsedRelayItem]]:
    """Parse an uploaded .zip (WeChat share), .txt/.md, or .pdf file."""
    suf = Path(filename).suffix.lower()
    group = Path(filename).stem
    is_zip = suf == ".zip" or data[:4] in (b"PK\x03\x04", b"PK\x05\x06")
    if is_zip:
        extract_dir.mkdir(parents=True, exist_ok=True)
        pdfs: dict[str, str] = {}
        chat_texts: list[str] = []
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                base_name = Path(member.filename).name
                if base_name.lower().endswith(".txt"):
                    chat_texts.append(zf.read(member).decode("utf-8", errors="ignore"))
                elif base_name.lower().endswith(".pdf"):
                    dest = extract_dir / base_name
                    dest.write_bytes(zf.read(member))
                    pdfs[base_name] = str(dest)
        combined = "\n".join(chat_texts)
        return combined, parse_chat_text(
            combined,
            source_group=group,
            sender_filter=sender_filter,
            fetch_web_hints=fetch_web_hints,
            pdf_attachments=pdfs,
        )

    if suf == ".pdf" or data.lstrip()[:5] == b"%PDF-":
        extract_dir.mkdir(parents=True, exist_ok=True)
        dest = extract_dir / Path(filename).name
        dest.write_bytes(data)
        item = ParsedRelayItem(
            sender="upload",
            source_group=group,
            raw_text=f"[文件] {filename}",
            candidate_title=Path(filename).stem,
            attached_pdf_path=str(dest),
        )
        return f"[PDF] {filename}", [item]

    text = data.decode("utf-8", errors="ignore")
    return text, parse_chat_text(
        text,
        source_group=group,
        sender_filter=sender_filter,
        fetch_web_hints=fetch_web_hints,
    )
