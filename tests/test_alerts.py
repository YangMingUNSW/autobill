"""Alert e-mails (docs/notify.md#提醒邮件): only against fake IMAP and SMTP servers."""

import email
import email.policy
from email.message import EmailMessage
from pathlib import Path

import pytest
from fakes import FakeFrankfurter, FakeIMAP, FakeSMTP
from typer.testing import CliRunner

from autobill import fx as fx_module
from autobill.cli import app
from autobill.fetch.message import RawMessage
from autobill.fetch.mime import is_own_report
from autobill.notify import alerts
from autobill.parse.abc import AbcHtmlParser
from autobill.parse.registry import carrier as carrier_of
from autobill.parse.registry import sender_bank
from autobill.pipeline import Outcome
from autobill.store.db import connect

FIXTURES = Path(__file__).parent / "fixtures"
ABC = sorted((FIXTURES / "abc").glob("*.eml"))
ALIAS = "bills.alias@icloud.com"
RATES = {("USD", "2026-09-02"): "6.7215", ("USD", "2026-09-04"): "6.7109"}
runner = CliRunner()


@pytest.fixture(autouse=True)
def reset_fakes():
    FakeIMAP.instances.clear()
    FakeSMTP.instances.clear()


@pytest.fixture
def env(isolated_data_dir, monkeypatch):
    monkeypatch.setattr(fx_module, "http_fetch", FakeFrankfurter(RATES))
    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    monkeypatch.setattr("autobill.cli.find_browser", lambda configured=None: None)
    monkeypatch.setenv("AUTOBILL_IMAP_PASSWORD", "app-password")
    (isolated_data_dir / "config.yaml").write_text(
        "mail_fetcher:\n  enabled: true\n  imap_server: imap.example.invalid\n"
        f"  username: me@icloud.com\n  folders: [AutoBill]\n  only_to: {ALIAS}\n"
        "notifier:\n  smtp_report:\n    enabled: true\n    smtp_server: smtp.example.invalid\n"
        "    smtp_port: 587\n    security: starttls\n"
        "    username: me@icloud.com\n    to_addr: me@icloud.com\n",
        encoding="utf-8",
    )
    return isolated_data_dir


def to_alias(data: bytes) -> bytes:
    msg = email.message_from_bytes(data, policy=email.policy.compat32)
    del msg["To"]
    msg["To"] = ALIAS
    return msg.as_bytes()


def mail(subject: str, sender: str, body: str, message_id: str) -> bytes:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, ALIAS, subject
    msg["Message-ID"] = message_id
    msg["Date"] = "Wed, 02 Sep 2026 18:01:38 +0800"
    msg.set_content(body, subtype="html")
    return msg.as_bytes()


def mailbox_with(monkeypatch, messages: dict[int, bytes]):
    folders = {"AutoBill": (7, messages)}
    monkeypatch.setattr("imaplib.IMAP4_SSL", FakeIMAP.factory(folders))
    return folders


def sent(kind: str = "提醒"):
    return [m for s in FakeSMTP.instances for m in s.sent if kind in str(m["Subject"])]


def test_unrecognized_mail_is_alerted_once(env, monkeypatch):
    notice = mail("您的账单邮箱已变更", "notice@bank.example", "<p>验证码 123456</p>", "<n1@x>")
    folders = mailbox_with(monkeypatch, {1: notice})
    result = runner.invoke(app, ["run"])
    assert result.exit_code == 0, result.output
    (alert,) = sent()
    assert "收到一封不认识的邮件" in str(alert["Subject"])
    text = alert.get_body(("plain",)).get_content()
    assert "您的账单邮箱已变更" in text and "notice@bank.example" in text
    assert is_own_report(alert.as_bytes())  # never read back as a statement

    runner.invoke(app, ["run", "--rescan"])  # the same mail met again: retried, not re-alerted
    assert len(sent()) == 1
    folders["AutoBill"][1][2] = mail("again", "x@y.example", "<p>x</p>", "<n2@x>")
    runner.invoke(app, ["run"])
    assert len(sent()) == 2  # a different mail is a new alert


def with_pdf(subject: str, sender: str, message_id: str, pdf: bytes) -> bytes:
    """A bank's statement as a PDF attachment, labelled text/plain (as CCB once did)."""
    msg = email.message_from_bytes(
        mail(subject, sender, "<p>附件是您申请的电子版信用卡账单</p>", message_id),
        policy=email.policy.default,
    )
    msg.add_attachment(pdf, maintype="text", subtype="plain", filename="20261110.pdf")
    return msg.as_bytes()


def test_a_known_bank_in_a_format_not_read_yet_is_named(env, monkeypatch):
    # ICBC sends HTML statements only: a PDF from ICBC is a format with no parser yet.
    as_pdf = with_pdf("中国工商银行客户对账单", "webmaster@icbc.com.cn", "<r1@x>", b"%PDF-1.6 x")
    mailbox_with(monkeypatch, {1: as_pdf})
    result = runner.invoke(app, ["run"])
    assert "UNRECOGNIZED" in result.output and "ICBC PDF 附件" in result.output
    (alert,) = sent()
    assert "收到工商银行的账单（PDF 附件），还不会读" in str(alert["Subject"])
    text = alert.get_body(("plain",)).get_content()
    assert "认出是工商银行发来的" in text and "可能是新银行" not in text


@pytest.mark.parametrize(
    ("sender", "attachment", "body", "bank", "carrier"),
    [
        ("service@vip.ccb.com", b"%PDF-1.6 x", "<p>x</p>", "CCB", "PDF 附件"),
        ("a@creditcard.abchina.com.cn", b"%PDF-1.4 /Encrypt 5 0 R", "", "ABC", "加密的 PDF 附件"),
        ("webmaster@icbc.com.cn", None, "<p>新版账单</p>", "ICBC", "HTML 正文"),
        ("x@notccb.com", None, "<p>x</p>", None, "HTML 正文"),  # a domain only ending like one
        ("bills@newbank.example", None, "", None, "空邮件"),
    ],
)
def test_the_sender_bank_and_where_the_statement_is(sender, attachment, body, bank, carrier):
    msg = EmailMessage()
    msg["From"], msg["Subject"] = sender, "账单"
    if body:
        msg.set_content(body, subtype="html")
    if attachment:
        msg.add_attachment(attachment, maintype="application", subtype="pdf", filename="s.pdf")
    raw = RawMessage.from_bytes(msg.as_bytes())
    assert (sender_bank(raw), carrier_of(raw)) == (bank, carrier)


def test_failed_statement_is_alerted(env, monkeypatch):
    broken = mail(
        "中国农业银行金穗信用卡电子对账单", "e-statement@creditcard.abchina.com.cn",
        "<p>您的信用卡账户信息</p><p>账务说明</p><p>交易明细</p>", "<broken@x>",
    )  # fmt: skip
    mailbox_with(monkeypatch, {1: broken})
    result = runner.invoke(app, ["run"])
    assert "FAILED" in result.output
    (alert,) = sent()
    assert "账单解析失败（ABC）" in str(alert["Subject"])
    assert "TemplateChanged" in alert.get_body(("plain",)).get_content()


def test_new_card_is_alerted_but_not_on_the_first_import(env, monkeypatch):
    folders = mailbox_with(monkeypatch, {1: to_alias(ABC[0].read_bytes())})
    runner.invoke(app, ["run"])
    assert sent() == []  # first statement ever: every card is new, that is not news
    folders["AutoBill"][1][2] = to_alias(ABC[1].read_bytes())  # another ABC card
    runner.invoke(app, ["run"])
    (alert,) = sent()
    assert "发现新卡：农业银行" in str(alert["Subject"])
    assert "card_aliases" in alert.get_body(("plain",)).get_content()


def test_login_failure_alerts_once_and_again_after_recovery(env, monkeypatch):
    mailbox_with(monkeypatch, {})
    monkeypatch.setenv("AUTOBILL_IMAP_PASSWORD", "revoked")
    monkeypatch.setenv("AUTOBILL_SMTP_PASSWORD", "smtp-still-works")
    result = runner.invoke(app, ["run"])
    assert result.exit_code == 1 and "收信失败" in result.output
    assert not sent("连续两轮收信未成功")
    assert "health mail down" in runner.invoke(app, ["run"]).output
    runner.invoke(app, ["run"])
    assert len(sent("连续两轮收信未成功")) == 1  # still broken: no repeat every half hour
    monkeypatch.setenv("AUTOBILL_IMAP_PASSWORD", "app-password")
    assert "health mail recovered" in runner.invoke(app, ["run"]).output
    monkeypatch.setenv("AUTOBILL_IMAP_PASSWORD", "revoked-again")
    runner.invoke(app, ["run"])
    runner.invoke(app, ["run"])
    assert len(sent("连续两轮收信未成功")) == 2  # a new incident


def test_no_send_keeps_alerts_for_the_next_run(env, monkeypatch):
    mailbox_with(monkeypatch, {1: mail("x", "a@b.example", "<p>x</p>", "<n@x>")})
    result = runner.invoke(app, ["run", "--no-send"])
    assert "没有发送报表和提醒邮件" in result.output and sent() == []
    runner.invoke(app, ["run"])
    assert len(sent()) == 1


def test_alerts_table_dedupes_by_kind_and_key(isolated_data_dir):
    conn = connect(isolated_data_dir / "autobill.db")
    a = alerts.new_card("ABC:0001")
    assert alerts.record(conn, [a, a]) == 1
    assert alerts.record(conn, [a]) == 0
    assert [x.key for _, x in alerts.pending(conn)] == ["ABC:0001"]


def test_alert_email_is_clean(isolated_data_dir):
    msg = alerts.build_email(
        [alerts.new_card("ABC:0001"), alerts.mailbox("登录被拒绝")], "me@x.example", "me@x.example"
    )
    assert str(msg["Subject"]) == "⚠ AutoBill 提醒：发现新卡：农业银行 0001 等 2 条"
    html = msg.get_body(("html",)).get_content()
    assert "format-detection" in html and "prefers-color-scheme: dark" in html
    assert "<script" not in html and "http" not in html
    assert chr(0xFE0F) not in str(msg["Subject"])  # no invisible variation selector


# --- after an update that changed a parser (docs/pipeline.md#运行层) -------------------------


def older_abc_parser_read_everything(conn):
    conn.execute("UPDATE bills SET parser_version = parser_version - 1")
    conn.execute("UPDATE parser_versions SET version = version - 1 WHERE name = 'abc_html'")


def test_a_run_after_a_parser_update_reads_stored_statements_again(env, monkeypatch):
    mailbox_with(monkeypatch, {1: to_alias(ABC[0].read_bytes())})
    runner.invoke(app, ["run"])
    reports = len(sent("月账单"))
    assert reports == 1
    conn = connect(env / "autobill.db")
    older_abc_parser_read_everything(conn)
    result = runner.invoke(app, ["run"])
    assert "解析器更新了（abc_html" in result.output, result.output
    assert "重新解析了 1 封：OK 1" in result.output
    versions = {r[0] for r in conn.execute("SELECT parser_version FROM bills")}
    assert versions == {AbcHtmlParser.version}
    assert len(sent("月账单")) == reports  # reported_at kept: nothing sent twice
    assert "重新解析" not in runner.invoke(app, ["run"]).output  # once only


def test_a_statement_missed_before_is_read_and_reported_after_a_parser_update(env, monkeypatch):
    mailbox_with(monkeypatch, {1: to_alias(ABC[0].read_bytes())})
    with monkeypatch.context() as m:  # the parser of the time did not know this template
        m.setattr(AbcHtmlParser, "matches", lambda self, msg: False)
        runner.invoke(app, ["run"])
    (alert,) = sent()
    assert "收到农业银行的账单（HTML 正文），还不会读" in str(alert["Subject"])
    assert sent("月账单") == []
    conn = connect(env / "autobill.db")
    older_abc_parser_read_everything(conn)
    result = runner.invoke(app, ["run"])
    assert "重新解析了 1 封：OK 1" in result.output, result.output
    assert len(sent("月账单")) == 1  # read for the first time: reported as new
    assert len(sent()) == 1  # and no second alert


def warn_every_statement(monkeypatch):
    """The ABC parser reads as before, but every statement comes out WARN."""
    original = AbcHtmlParser.parse
    reason = "对账：CNY 第 2 步贷方不符：明细合计 7417.04，汇总块 7457.84，差 -40.80"

    def parse(self, msg):
        return [
            b.model_copy(update={"status": "WARN", "warnings": [reason]})
            for b in original(self, msg)
        ]

    monkeypatch.setattr(AbcHtmlParser, "parse", parse)


def test_a_statement_that_does_not_add_up_is_alerted_once(env, monkeypatch):
    warn_every_statement(monkeypatch)
    mailbox_with(monkeypatch, {1: to_alias(ABC[0].read_bytes())})
    result = runner.invoke(app, ["run"])
    assert "WARN" in result.output, result.output
    (alert,) = sent()
    subject = str(alert["Subject"])
    assert "农业银行 0001 " in subject and "的账单有地方对不上" in subject
    text = alert.get_body(("plain",)).get_content()
    assert "第 2 步贷方不符" in text and "补上、更新程序后会自动重读" in text

    older_abc_parser_read_everything(connect(env / "autobill.db"))
    result = runner.invoke(app, ["run"])  # read again after an update: still WARN
    assert "重新解析了 1 封：WARN 1" in result.output, result.output
    assert len(sent()) == 1  # the same statement is not alerted twice


@pytest.mark.parametrize(
    ("status", "alerted"),
    [("OK", False), ("UNVERIFIED", False), ("WARN", True)],  # docs/data-model.md#对账
)
def test_only_a_statement_that_does_not_add_up_is_alerted(status, alerted):
    (bill,) = AbcHtmlParser().parse(RawMessage.from_bytes(ABC[0].read_bytes()))
    bill = bill.model_copy(update={"status": status})
    found = alerts.from_outcomes([Outcome("t", status, "ABC", [bill])], {bill.account_id})
    assert [a.kind for a in found] == (["warn"] if alerted else [])
