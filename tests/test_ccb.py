"""CCB parser (docs/banks/ccb.md): the real sample, plus synthetic statements built with the
same layout for cases the single sample does not cover (spending, FX, deposits, no rows)."""

import dataclasses
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from autobill.fetch.message import RawMessage
from autobill.model import TxnType
from autobill.parse.base import TemplateChanged
from autobill.parse.ccb import CcbHtmlParser, CcbPdfParser, _Statement, pdf_rows, pdf_text

FIXTURE = Path(__file__).parent / "fixtures" / "ccb" / "ccb_visa_2026-07.eml"
SPENDING = FIXTURE.with_name("ccb_visa_2026-06.eml")  # 69 rows, travel in Europe
RESENT = FIXTURE.with_name("ccb_visa_2026-11_resent.eml")  # sent again on request: a PDF
D = Decimal
parser = CcbHtmlParser()


def load() -> RawMessage:
    return RawMessage.from_bytes(FIXTURE.read_bytes())


def parse_one(msg: RawMessage):
    (bill,) = parser.parse(msg)
    return bill


def with_html(msg: RawMessage, html: str) -> RawMessage:
    return dataclasses.replace(msg, html_parts=[html])


def replaced(old: str, new: str) -> RawMessage:
    msg = load()
    assert old in msg.html
    return with_html(msg, msg.html.replace(old, new))


def row(*cells: str) -> str:
    return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


def synthetic(summary, sections, txns, min_payment="-") -> RawMessage:
    """A CCB-shaped statement: nested container tables, like the real e-mail."""
    summary_rows = "".join(row(*r) for r in summary)
    txn_rows = "".join(row(*r) for r in sections + txns)
    html = f"""<table><tr><td>
      <table>{row("龙卡信用卡对账单 Credit Card Statement")}</table>
      <table><tr><td><table>
        {
        row(
            "账户币种Currency",
            "上期全部应还款额",
            "+",
            "消费/取现/其它费用",
            "-",
            "还款/退货/费用返还",
            "=",
            "本期全部应还款额",
        )
    }
        {summary_rows}
      </table></td></tr></table>
      <table>{row("信用信息 Credit Information")}{
        row("本期账单日 Statement Date", "2026-08-10")
    }</table>
      <table>
        {row("应还款信息 Payment Information")}
        {row("账单周期Statement Cycle", "2026/07/11-2026/08/10", "本期到期还款日", "2026/09/01")}
        {row("账户币种Currency", "本期全部应还款额", "最低还款额Min.Payment", "争议款/笔数")}
        {row("人民币（CNY）", "-", min_payment, "-")}
        <tr><td><table>{row("◇ 提示文字")}</table></td></tr>
      </table>
      <table>
        {row("【交易明细】")}
        {row("交易日", "银行记账日", "卡号后四位", "交易描述", "交易币/金额", "结算币/金额")}
        {row("T-Date", "P-Date", "Card Number", "Description", "Trans.Curr/Amt", "Sett.Curr/Amt")}
        {txn_rows}
        {row("*** 结束 The End ***")}
      </table>
    </td></tr></table>"""
    return with_html(load(), html)


# --- the real sample ----------------------------------------------------------


def test_snapshot(snapshot):
    snapshot("ccb/ccb_visa_2026-07", parse_one(load()).model_dump(mode="json"))


def test_real_sample_fields():
    bill = parse_one(load())
    assert bill.status == "OK" and bill.warnings == []
    assert bill.account_id == "CCB:0004" and bill.cards == ["0004"]
    assert str(bill.statement_date) == "2026-07-10"
    assert (str(bill.period_start), str(bill.period_end)) == ("2026-06-11", "2026-07-10")
    assert str(bill.due_date) == "2026-08-01" and str(bill.email_date) == "2026-07-11"
    (b,) = bill.balances  # all-zero USD and EUR rows are skipped
    assert (b.currency, b.previous_balance, b.new_charges, b.payments_credits, b.amount_due) == (
        "CNY",
        D("15450.83"),
        D("0.00"),
        D("15450.83"),
        D("0.00"),
    )
    assert b.min_payment == D("0")  # printed as "-"


def test_repayment_sign_is_kept():
    (txn,) = parse_one(load()).transactions
    assert txn.txn_type == TxnType.REPAYMENT
    assert txn.amount == D("-15450.83")  # CCB already prints repayments as negative
    assert txn.description_raw == "手机银行 按卡转账还款 张三"  # &nbsp; padding normalised


def test_matches_only_ccb():
    for path in sorted(FIXTURE.parent.parent.rglob("*.eml")):
        msg = RawMessage.from_bytes(path.read_bytes())
        ccb = path.parent.name == "ccb"
        assert parser.matches(msg) == (ccb and path != RESENT), path.name
        assert CcbPdfParser().matches(msg) == (path == RESENT), path.name


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("【交易明细】", "交易"),
        ("上期全部应还款额", "上期"),
        (">交易日<", "><"),
    ],
)
def test_missing_key_parts_raise_template_changed(old, new):
    with pytest.raises(TemplateChanged):
        parser.parse(replaced(old, new))


def test_missing_dates_raise_template_changed():
    msg = load()
    assert "本期账单日" in msg.html and "账单周期" in msg.html
    html = msg.html.replace("本期账单日", "账单日").replace("账单周期", "周期")
    with pytest.raises(TemplateChanged):
        parser.parse(with_html(msg, html))


# --- synthetic statements (inferred formats, docs/banks/ccb.md §7) -------------

CNY_SECTION = ("[人民币账户] RMB Account", "上期账单余额(Previous Balance)", "1,000.00")


def test_spending_statement_reconciles():
    msg = synthetic(
        summary=[("人民币（CNY）", "1,000.00", "350.00", "1,000.00", "350.00")],
        sections=[CNY_SECTION],
        txns=[
            ("2026-07-12", "2026-07-12", "0004", "手机银行 按卡转账还款",
             "CNY", "-1,000.00", "CNY", "-1,000.00"),
            ("2026-07-20", "2026-07-21", "0004", "某某超市", "CNY", "300.00", "CNY", "300.00"),
            ("2026-08-01", "2026-08-02", "0004", "年费", "CNY", "50.00", "CNY", "50.00"),
        ],
        min_payment="35.00",
    )  # fmt: skip
    bill = parse_one(msg)
    assert bill.status == "OK", bill.warnings
    assert [t.txn_type for t in bill.transactions] == [
        TxnType.REPAYMENT,
        TxnType.PURCHASE,
        TxnType.FEE,
    ]
    assert bill.transactions[1].merchant == "某某超市"
    assert bill.balances[0].min_payment == D("35.00")


def test_foreign_currency_purchase():
    msg = synthetic(
        summary=[
            ("人民币（CNY）", "0.00", "0.00", "0.00", "0.00"),
            ("美元（USD）", "0.00", "20.00", "0.00", "20.00"),
        ],
        sections=[("[美元账户] USD Account", "上期账单余额(Previous Balance)", "0.00")],
        txns=[("2026-07-20", "2026-07-21", "0004", "AMAZON", "AUD", "30.00", "USD", "20.00")],
    )  # fmt: skip
    bill = parse_one(msg)
    assert bill.status == "OK", bill.warnings
    assert [b.currency for b in bill.balances] == ["CNY", "USD"]  # CNY is always kept
    (txn,) = bill.transactions
    assert (txn.amount, txn.currency, txn.orig_amount, txn.orig_currency) == (
        D("20.00"),
        "USD",
        D("30.00"),
        "AUD",
    )


def test_negative_balance_is_read_as_deposit():
    msg = synthetic(
        summary=[("人民币（CNY）", "100.00", "0.00", "150.00", "-50.00")],
        sections=[("[人民币账户] RMB Account", "上期账单余额(Previous Balance)", "100.00")],
        txns=[("2026-07-12", "2026-07-12", "0004", "按卡转账还款",
               "CNY", "-150.00", "CNY", "-150.00")],
    )  # fmt: skip
    bill = parse_one(msg)
    assert bill.status == "OK", bill.warnings
    (b,) = bill.balances
    assert (b.amount_due, b.deposit) == (D("0"), D("50.00"))


def test_no_transactions_means_unknown_card():
    msg = synthetic(
        summary=[("人民币（CNY）", "0.00", "0.00", "0.00", "0.00")],
        sections=[],
        txns=[],
    )
    bill = parse_one(msg)
    assert bill.account_id == "CCB:unknown" and bill.cards == []
    assert bill.status == "WARN"
    assert any("取不到卡号" in w for w in bill.warnings)
    # The CNY row is always kept, so a zero statement is still reconciled (not UNVERIFIED).
    assert [b.currency for b in bill.balances] == ["CNY"]
    assert not any(w.startswith("对账") for w in bill.warnings)


def test_section_balance_cross_check():
    msg = synthetic(
        summary=[("人民币（CNY）", "1,000.00", "0.00", "1,000.00", "0.00")],
        sections=[("[人民币账户] RMB Account", "上期账单余额(Previous Balance)", "999.00")],
        txns=[("2026-07-12", "2026-07-12", "0004", "还款", "CNY", "-1,000.00", "CNY", "-1,000.00")],
    )  # fmt: skip
    bill = parse_one(msg)
    assert bill.status == "WARN"
    assert any("上期账单余额 999.00" in w for w in bill.warnings)


def test_unrecognised_row_in_transactions_is_flagged():
    msg = synthetic(
        summary=[("人民币（CNY）", "1,000.00", "0.00", "1,000.00", "0.00")],
        sections=[CNY_SECTION],
        txns=[
            ("2026-07-12", "2026-07-12", "0004", "还款", "CNY", "-1,000.00", "CNY", "-1,000.00"),
            ("小计", "1,000.00"),
        ],
    )  # fmt: skip
    bill = parse_one(msg)
    assert bill.status == "WARN"
    assert any("无法识别的明细行" in w for w in bill.warnings)


def test_blank_card_cell_keeps_row_positions():
    # Rows such as instalment principal may have no card number (as with ABC); the empty
    # cell must not shift the other columns.
    msg = synthetic(
        summary=[("人民币（CNY）", "1,000.00", "100.00", "1,000.00", "100.00")],
        sections=[CNY_SECTION],
        txns=[
            ("2026-07-12", "2026-07-12", "0004", "还款", "CNY", "-1,000.00", "CNY", "-1,000.00"),
            ("2026-07-15", "2026-07-15", "", "账单分期本金", "CNY", "100.00", "CNY", "100.00"),
        ],
    )  # fmt: skip
    bill = parse_one(msg)
    assert bill.status == "OK", bill.warnings
    principal = bill.transactions[1]
    assert (principal.card_last4, principal.txn_type, principal.amount) == (
        None,
        TxnType.INSTALLMENT,
        D("100.00"),
    )


# --- the sample with spending (2026-06) -----------------------------------------


def spending_bill():
    return parse_one(RawMessage.from_bytes(SPENDING.read_bytes()))


def test_spending_sample_snapshot(snapshot):
    snapshot("ccb/ccb_visa_2026-06", spending_bill().model_dump(mode="json"))


def test_spending_sample_reconciles():
    bill = spending_bill()
    assert bill.status == "OK" and bill.warnings == []
    assert (str(bill.statement_date), str(bill.due_date)) == ("2026-06-10", "2026-07-01")
    (b,) = bill.balances
    assert (b.previous_balance, b.new_charges, b.payments_credits, b.amount_due) == (
        D("0.00"),
        D("15560.87"),
        D("110.04"),
        D("15450.83"),
    )
    assert b.min_payment == D("1545.08")
    types = [t.txn_type for t in bill.transactions]
    assert (types.count(TxnType.PURCHASE), types.count(TxnType.REBATE)) == (28, 41)


def test_apple_pay_device_number_is_folded_into_the_card():
    # The card cell reads "0004/0007" for Apple Pay: physical card / device number.
    msg = RawMessage.from_bytes(SPENDING.read_bytes())
    assert "0004/0007" in msg.html
    bill = parse_one(msg)
    assert bill.account_id == "CCB:0004" and bill.cards == ["0004"]
    assert {t.card_last4 for t in bill.transactions} == {"0004"}


def test_foreign_spending_keeps_original_currency():
    bill = spending_bill()
    chf = [t for t in bill.transactions if t.orig_currency == "CHF"]
    assert len(chf) == 8 and all(t.currency == "CNY" and t.amount > 0 for t in chf)
    assert all(t.orig_amount > 0 for t in chf)


def test_rebates_are_rebates_not_refunds():
    bill = spending_bill()
    rebates = [t for t in bill.transactions if t.txn_type == TxnType.REBATE]
    assert all(t.amount < 0 for t in rebates)
    assert {t.description_raw for t in rebates} == {
        "Visa 26 Apr-Sep FX RewardCashback",
        "CCB CXMUSE 1pct Rebate",
    }


@pytest.mark.parametrize(
    ("description", "kind"),
    [
        # paid in from another bank's card: it settled the previous balance with a 还款 row
        ("银联入账 张三 0009", TxnType.REPAYMENT),
        ("手机银行 按卡转账还款 张三", TxnType.REPAYMENT),
        ("CCB CXMUSE 1pct Rebate", TxnType.REBATE),
        ("2025年龙卡安心用返现活动", TxnType.REBATE),
        ("银联入账", TxnType.REFUND),  # no payer: a few yuan, not known what it is
        ("某某商户", TxnType.REFUND),
    ],
)
def test_money_in_types(description, kind):
    from autobill.parse.ccb import _classify

    assert _classify(description, Decimal("-12.34")) == kind


# --- the statement sent again on request: a PDF (docs/banks/ccb.md §8) -------------------


def resent():
    (bill,) = CcbPdfParser().parse(RawMessage.from_bytes(RESENT.read_bytes()))
    return bill


def test_resent_snapshot(snapshot):
    snapshot("ccb/ccb_visa_2026-11_resent", resent().model_dump(mode="json"))


def test_resent_pdf_is_read_like_the_html_statement():
    bill = resent()
    assert (bill.parser_name, bill.status, bill.warnings) == ("ccb_pdf", "OK", [])
    assert (bill.account_id, bill.cards) == ("CCB:0004", ["0004"])
    assert (bill.period_start, bill.statement_date, bill.due_date) == (
        date(2026, 10, 11), date(2026, 11, 10), date(2026, 12, 1)
    )  # fmt: skip
    (cny,) = bill.balances  # USD and EUR are all zero
    assert (cny.new_charges, cny.payments_credits, cny.amount_due, cny.min_payment) == (
        D("72929.49"), D("7.24"), D("72922.25"), D("18922.25")
    )  # fmt: skip
    assert len(bill.transactions) == 17  # every row, shaded or not
    assert sum(t.amount for t in bill.transactions) == cny.amount_due
    tuition = bill.transactions[-1]
    assert (tuition.merchant, tuition.amount, tuition.orig_amount, tuition.orig_currency) == (
        "UNSW RANDWICK", D("72204.65"), D("15364.00"), "AUD"
    )  # fmt: skip
    assert {t.card_last4 for t in bill.transactions} == {"0004"}  # Apple Pay folded in
    assert sum(t.txn_type == TxnType.REBATE for t in bill.transactions) == 8


def resent_lines(edit) -> list[str]:
    msg = RawMessage.from_bytes(RESENT.read_bytes())
    lines = pdf_text(next(a for a in msg.attachments if a.is_pdf).data).splitlines()
    return edit(lines) or lines


def walk(lines: list[str]):
    msg = RawMessage.from_bytes(RESENT.read_bytes())
    return _Statement(msg, pdf_rows("\n".join(lines)), CcbPdfParser()).build()


def test_a_line_in_the_transactions_that_is_not_one_is_a_warning():
    def add(lines):
        at = next(i for i, x in enumerate(lines) if x.startswith("2026-10-10"))
        lines[at:at] = ["0203", "某个没见过的说明行"]  # a page code is skipped, the rest is not

    bill = walk(resent_lines(add))
    assert bill.warnings == ["无法识别的明细行：某个没见过的说明行"]


def test_a_pdf_without_the_statement_raises_template_changed(monkeypatch):
    monkeypatch.setattr(
        "autobill.parse.ccb.pdf_text", lambda data: "尊敬的客户：您申请的资料见附件"
    )
    with pytest.raises(TemplateChanged):
        CcbPdfParser().parse(RawMessage.from_bytes(RESENT.read_bytes()))
