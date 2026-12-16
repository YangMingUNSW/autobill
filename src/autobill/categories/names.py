"""Merchant names without the payment markers banks glue to them, so one shop has one name
whether a model is asked about it or the year in review counts its visits."""

from __future__ import annotations

import re
import unicodedata

# Bank markers around a merchant name that are not part of it. "AUSVISA Apple Pay" means
# "Australia, Visa card, Apple Pay", but a model reads it as an Australian visa office.
_CHANNEL = re.compile(
    r"^(?:[A-Z]{3} )?(?:跨行无卡消费|跨行预授权完成|跨行消费|境外消费|网上消费|跨境消费)\s*"
)
_WALLET = re.compile(r"(?:[A-Z]{3})?(?:VISA|CUP|MC)\s*apple\s*pay.*$", re.IGNORECASE)


def shown_name(name: str) -> str:
    """The merchant name as a model is shown it, without the bank's payment markers:
    "GM SYDNEY PTY LTDAUSVISA Apple Pay" -> "GM SYDNEY PTY LTD"."""
    cleaned = _WALLET.sub("", _CHANNEL.sub("", name)).strip()
    return cleaned or name


def tidy(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def merchant_key(name: str, location: str | None) -> tuple[str, str]:
    """Keep punctuation, branch suffixes and the distinction between known and unknown places."""
    return shown_name(tidy(name)).lower(), tidy(location or "").lower()


_PRIVATE = re.compile(
    r"\b(?:ref(?:erence)?|receipt|order|invoice|account|card|amount|date|tel|phone|txn|auth|id)\b"
    r"|流水|参考|交易号|账号|卡号|尾号|金额|订单|单号|日期|电话|手机|姓名|地址|转账|人民币|验证码",
    re.I,
)


def allowed_label(value: str, limit: int = 64) -> bool:
    """A conservative alphabet for model input. Ambiguous labels stay local."""
    return (
        1 < len(value) <= limit
        and any(c.isalpha() for c in value)
        and all(c.isalpha() or c in " &.'-·" for c in value)
        and not _PRIVATE.search(value)
    )
