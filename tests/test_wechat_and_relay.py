"""Tests for WeChat 4.x chat/zip parsing and sender filtering."""

import io
import zipfile
from pathlib import Path

from welithub.parsers.wechat_parser import parse_chat_text, parse_uploaded_payload


def test_parse_wechat4_blocks_and_sender_filter() -> None:
    sample = """·张三
2026年12月18日 09:00
今天开会吗？

·陈斌(Bin Chen)
2026年12月18日 10:52
[链接] Vigil：给GUI Agent装上确定性安全护栏 https://arxiv.org/abs/2612.08860

·陈斌(Bin Chen)
2026年12月18日 11:34
[文件] NMI-Multi-agent-collapse.pdf
"""
    items = parse_chat_text(
        sample,
        source_group="安全研究小组",
        sender_filter="陈斌",
        pdf_attachments={"NMI-Multi-agent-collapse.pdf": "/tmp/nmi.pdf"},
    )
    assert len(items) == 2
    assert items[0].arxiv_id == "2612.08860"
    assert "Vigil" in items[0].candidate_title
    assert items[1].attached_pdf_path == "/tmp/nmi.pdf"


def test_parse_uploaded_wechat_zip(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "聊天记录.txt",
            "·陈斌(Bin Chen)\n2026年12月19日 12:00\n[文件] paper.pdf\n",
        )
        zf.writestr("聊天记录内的图片、视频和文件/paper.pdf", b"%PDF-1.4\n%%EOF")

    raw_text, items = parse_uploaded_payload(
        "聊天记录_test.zip",
        buf.getvalue(),
        extract_dir=tmp_path / "ext",
        sender_filter="陈斌",
    )
    assert "paper.pdf" in raw_text
    assert len(items) == 1
    assert Path(items[0].attached_pdf_path).exists()
