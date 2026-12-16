"""AI classification of merchants the rules miss. See docs/notify.md#ai-分类.

A purchase is categorised by your rules.yaml, then the built-in rules, then the
answers stored here; if none has it, it is 未分类. Each merchant is asked once:

  1. all new merchants together, from the model's own knowledge (cheap);
  2. those it was not sure of, one at a time, with web search (ai.web_search).

A "high" answer from step 1 or a "high"/"medium" one from step 2 is used. Every answer
is stored in ai_categories, so a merchant is asked once only and a report never changes
from one run to the next. One the model could not place counts as 其他 (one try, no
retries: a few hard-to-find shops are not worth paying for again); `autobill classify
--retry` asks those again by hand. A rule in rules.yaml always wins over a stored answer.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass, field, replace

from autobill.categories.names import allowed_label, merchant_key, shown_name, tidy
from autobill.categories.provider import (
    BadAnswer,
    CategorySuggester,
    MerchantInfo,
    SuggesterError,
    Verdict,
    keep_valid,
)
from autobill.categories.rules import UNCATEGORISED, Rules
from autobill.config import AiConfig
from autobill.model import TxnType
from autobill.store.db import now

BATCH = 10  # merchants per step-1 request: the model thinks at length about each
USE_UNSEARCHED = {"high"}
USE_SEARCHED = {"high", "medium"}
CHINA = {"CN", "CHN"}  # the country code a location ends with at home


@dataclass
class ClassifyResult:
    verdicts: dict[str, Verdict] = field(default_factory=dict)  # merchant -> final answer
    used: set[str] = field(default_factory=set)  # merchants whose answer now categorises them
    left: int = 0  # merchants still waiting for a later run (ai.per_run)
    error: SuggesterError | None = None  # the model failed part way; the rest wait


def choosable(categories: list[str]) -> list[str]:
    """Categories a model may pick: not the catch-all for payments whose shop is unknown."""
    return [c for c in categories if "未细分" not in c]


def pending_merchants(conn: sqlite3.Connection, rules: Rules) -> list[MerchantInfo]:
    """Uncategorised purchase merchants never asked before, the most frequent first.
    Only the name, the printed location and the currency paid in are kept."""
    asked = {merchant_key(*r) for r in conn.execute("SELECT merchant, location FROM ai_categories")}
    found = {}
    counts = Counter()
    paid = {}
    rows = conn.execute(
        "SELECT description_raw, merchant, merchant_location, currency, orig_currency"
        " FROM transactions WHERE txn_type = ? AND merchant IS NOT NULL",
        (TxnType.PURCHASE.value,),
    )
    for r in rows:
        raw = r["merchant"]
        name = shown_name(tidy(raw))
        place = tidy(r["merchant_location"] or "") or None
        if not allowed_label(name) or (place and not allowed_label(place, 40)):
            continue
        key = merchant_key(raw, place)
        if (
            key in asked
            or rules.categorize(r["description_raw"], TxnType.PURCHASE, raw, place) != UNCATEGORISED
        ):
            continue
        counts[key] += 1
        found.setdefault(key, MerchantInfo(name, place))
        paid.setdefault(key, []).append(r["orig_currency"] or r["currency"])
    return [
        replace(found[k], currency=paid_in(paid[k], found[k].location))
        for k in sorted(found, key=lambda k: (-counts[k], k))
    ]


def _batches(todo):
    # Provider responses are keyed by name, so two branches need distinct requests.
    batch = []
    for m in todo:
        if len(batch) == BATCH or any(other.name == m.name for other in batch):
            yield batch
            batch = []
        batch.append(m)
    if batch:
        yield batch


def paid_in(currencies: list[str], location: str | None) -> str | None:
    """The currency a shop charged, as far as the statements tell. A card kept in yuan books
    a purchase abroad in CNY and shows nothing else (BOC): "CNY" with "AUS" made the model
    turn down the Sydney shop it had found, so then no currency is given. A foreign one
    seen on any of the shop's purchases is taken first."""
    foreign = Counter(c for c in currencies if c and c != "CNY")
    if foreign:
        return foreign.most_common(1)[0][0]
    if location and location.split()[-1].upper() not in CHINA:
        return None  # booked in yuan abroad: what the shop charged is not known
    return "CNY" if currencies else None


def classify_merchants(
    conn: sqlite3.Connection,
    suggester: CategorySuggester,
    rules: Rules,
    config: AiConfig,
    *,
    limit: int | None = None,
    save: bool = True,
) -> ClassifyResult:
    """Ask about up to `limit` (default ai.per_run) new merchants. Answers are saved one
    by one. A bad answer about one merchant leaves just that one unsure; when the service
    itself fails (key, balance, network), the answers before it are kept, the error is in
    `result.error` and the merchants not answered are asked on a later run."""
    pending = pending_merchants(conn, rules)
    todo = pending[: limit or config.per_run]
    result = ClassifyResult(left=len(pending) - len(todo))
    categories = choosable(rules.categories)
    try:
        for batch in _batches(todo):
            first = _ask(suggester, batch, categories)
            for merchant in batch:
                verdict = first.get(merchant.name) or Verdict(None, "low", "AI 没有回答")
                if not _usable(verdict) and config.web_search:
                    verdict = _search(suggester, merchant, categories, verdict)
                _record(conn, result, merchant, verdict, suggester.model, save)
    except SuggesterError as exc:
        result.error = exc
        result.left += len(todo) - len(result.verdicts)
    return result


def _ask(suggester, batch: list[MerchantInfo], categories: list[str]) -> dict[str, Verdict]:
    """Step 1 for a batch. A bad or cut-off answer is asked again in halves; about a
    single merchant it is no answer (that merchant goes on to step 2)."""
    try:
        return keep_valid(suggester.classify(batch, categories, search=False), batch, categories)
    except BadAnswer:
        if len(batch) == 1:
            return {}
        half = len(batch) // 2
        return _ask(suggester, batch[:half], categories) | _ask(suggester, batch[half:], categories)


def _search(suggester, merchant: MerchantInfo, categories: list[str], before: Verdict) -> Verdict:
    """Step 2: look one merchant up. A bad answer keeps step 1's verdict."""
    try:
        asked = suggester.classify([merchant], categories, search=True)
    except BadAnswer as exc:
        return Verdict(before.category, before.confidence, f"联网查询没有结果：{exc}", True)
    return keep_valid(asked, [merchant], categories).get(merchant.name, before)


def _usable(verdict: Verdict) -> bool:
    wanted = USE_SEARCHED if verdict.searched else USE_UNSEARCHED
    return verdict.category is not None and verdict.confidence in wanted


def _record(conn, result, merchant: MerchantInfo, verdict: Verdict, model: str, save: bool):
    used = _usable(verdict)
    label = merchant.name
    if label in result.verdicts:
        label += f" ({merchant.location or '未知地点'})"
    result.verdicts[label] = verdict
    if used:
        result.used.add(label)
    if save:
        conn.execute(
            """INSERT OR REPLACE INTO ai_categories
               (merchant, category, guess, confidence, reason, searched, location, currency,
                model, asked_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                merchant.name,
                verdict.category if used else None,
                verdict.category,
                verdict.confidence,
                verdict.reason,
                int(verdict.searched),
                merchant.location,
                merchant.currency,
                model,
                now(),
            ),
        )


def forget_unsure(conn: sqlite3.Connection) -> int:
    """Drop the stored "not sure" answers, so those merchants are asked again."""
    return conn.execute("DELETE FROM ai_categories WHERE category IS NULL").rowcount
