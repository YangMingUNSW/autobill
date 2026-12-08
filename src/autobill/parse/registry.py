"""All bank parsers, newest template version first within a bank.

See docs/banks/README.md#注册表 and docs/parsing.md#接口. Adding a bank = adding its
parser here, and the domain it sends from.
"""

from __future__ import annotations

from autobill.fetch.message import RawMessage
from autobill.parse.abc import AbcHtmlParser
from autobill.parse.base import BaseParser
from autobill.parse.boc import BocPdfParser
from autobill.parse.ccb import CcbHtmlParser, CcbPdfParser
from autobill.parse.icbc import IcbcHtmlParser

PARSERS: list[BaseParser] = [
    AbcHtmlParser(),
    CcbHtmlParser(),
    CcbPdfParser(),
    BocPdfParser(),
    IcbcHtmlParser(),
]

# Where each bank's e-mails come from. An e-mail no parser reads is still put down to its
# bank, so the alert can say which bank sent a format that is not read yet.
SENDER_DOMAINS = {
    "abchina.com.cn": "ABC",  # e-statement@creditcard.abchina.com.cn
    "ccb.com": "CCB",  # service@vip.ccb.com
    "bankofchina.com": "BOC",  # boczhangdan@bankofchina.com
    "icbc.com.cn": "ICBC",  # webmaster@icbc.com.cn
}


def find_parser(msg: RawMessage) -> BaseParser | None:
    """The first parser that recognises the e-mail, or None (-> UNRECOGNIZED)."""
    return next((p for p in PARSERS if p.matches(msg)), None)


def sender_bank(msg: RawMessage) -> str | None:
    """The bank whose domain the e-mail comes from, or None for anyone else."""
    domain = msg.from_addr.rpartition("@")[2]
    return next(
        (bank for d, bank in SENDER_DOMAINS.items() if domain == d or domain.endswith("." + d)),
        None,
    )


def carrier(msg: RawMessage) -> str:
    """Where a statement in this e-mail would be: "PDF 附件", "HTML 正文", ..."""
    pdfs = [a for a in msg.attachments if a.is_pdf]
    if pdfs:
        return "加密的 PDF 附件" if any(b"/Encrypt" in a.data for a in pdfs) else "PDF 附件"
    if msg.html.strip():
        return "HTML 正文"
    if any(t.strip() for t in msg.text_parts):
        return "纯文本正文"
    return "附件" if msg.attachments else "空邮件"
