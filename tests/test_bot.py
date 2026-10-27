"""A1 and A2: the Telegram wiring, with fake Telegram objects (no token, no network)."""
import asyncio
import logging
from datetime import date
from types import SimpleNamespace

import pytest

import auth
import bot
import db
import phone
import reminders
from tests.test_app import web  # noqa: F401
from tests.test_phone import user_id
from tests.test_reminders import won_deal


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text):
        self.sent.append((chat_id, text))


class FakeMessage:
    def __init__(self, text):
        self.text, self.replies = text, []

    async def reply_text(self, text):
        self.replies.append(text)


def context_for(db_path):
    return SimpleNamespace(application=SimpleNamespace(bot_data={"db_path": db_path, "insights": None}), bot=FakeBot())


def message_from(chat_id, text):
    return SimpleNamespace(message=FakeMessage(text), effective_chat=SimpleNamespace(id=chat_id))


@pytest.fixture
def con(web):
    c = db.connect(web[0])
    yield c
    c.close()


def link(con, username, chat):
    phone.link_chat(con, chat, phone.new_link_code(con, user_id(con, username)), throttle=auth.LoginThrottle())


def test_a_message_is_answered_by_the_phone_module(web, con):
    link(con, "sales", 5)
    update, ctx = message_from(5, "/digest"), context_for(web[0])
    asyncio.run(bot.on_message(update, ctx))
    assert len(update.message.replies) == 1 and update.message.replies[0].startswith("Good morning, Asha Rao.")
    stranger = message_from(6, "/digest")
    asyncio.run(bot.on_message(stranger, ctx))
    assert stranger.message.replies == [phone.NOT_LINKED]


def test_updates_without_a_message_are_ignored(web):
    ctx = context_for(web[0])
    asyncio.run(bot.on_message(SimpleNamespace(message=None, effective_chat=None), ctx))  # for example an edited-channel update
    assert ctx.bot.sent == []


def test_a_reminder_is_pushed_once_to_each_seller_chat_and_never_to_the_buyer_side(web, con):
    link(con, "sales", 1)
    link(con, "salesmgr", 2)
    link(con, "procure", 3)
    deal = won_deal(con, created=date.today().isoformat(), payment_days=10)  # due in 10 days: its first reminder comes 7 days from now
    ctx = context_for(web[0])
    assert asyncio.run(bot.push_reminders(ctx)) == 0
    reminders.move_clock(con, 7)
    assert asyncio.run(bot.push_reminders(ctx)) == 2  # two seller chats
    assert sorted(c for c, _ in ctx.bot.sent) == [1, 2] and all("falls due" in t and f"deal {deal}" in t for _, t in ctx.bot.sent)
    assert asyncio.run(bot.push_reminders(ctx)) == 0  # not again
    reminders.move_clock(con, 3)  # now it is due: a firmer reminder
    assert asyncio.run(bot.push_reminders(ctx)) == 2 and "is due today" in ctx.bot.sent[-1][1]
    reminders.record_payment(con, deal, "salesperson")
    assert asyncio.run(bot.push_reminders(ctx)) == 0  # the payment came: nothing more


def test_the_digest_goes_to_every_linked_chat_in_its_own_role(web, con):
    link(con, "salesmgr", 10)
    link(con, "finance", 11)
    won_deal(con, created="2026-09-01", payment_days=30)
    ctx = context_for(web[0])
    assert asyncio.run(bot.send_digests(ctx)) == 2
    sent = dict(ctx.bot.sent)
    assert "Payments overdue" in sent[10] and "Payments overdue" not in sent[11]  # receivables are the seller's business
    assert sent[10].startswith("Good morning, Manoj Shetty.") and sent[11].startswith("Good morning, Rahul Gowda.")


def test_no_linked_chat_means_nothing_is_sent(web):
    ctx = context_for(web[0])
    assert asyncio.run(bot.send_digests(ctx)) == 0 and asyncio.run(bot.push_reminders(ctx)) == 0 and ctx.bot.sent == []


def test_the_application_has_the_handler_and_the_two_scheduled_jobs(web):
    app = bot.build_application("123456:TEST-token-for-tests-only-0123456789", web[0], "07:30")
    assert app.bot_data["db_path"] == web[0] and len(app.handlers[0]) == 1
    jobs = {j.name: j for j in app.job_queue.jobs()}
    assert set(jobs) == {"morning digest", "payment reminders"}
    assert jobs["morning digest"].trigger.fields[5].expressions[0].first == 7 and jobs["morning digest"].trigger.fields[6].expressions[0].first == 30


def test_the_digest_time_is_read_as_hours_and_minutes():
    assert bot.parse_time("08:00").hour == 8 and bot.parse_time(" 7:45 ").minute == 45 and bot.parse_time("9").hour == 9
    with pytest.raises(ValueError):
        bot.parse_time("late")


def test_the_models_are_trained_only_when_first_needed(web, monkeypatch):
    calls = []
    import insights

    monkeypatch.setattr(insights, "Insights", lambda path: calls.append(path) or "models")
    lazy = bot.LazyInsights(web[0])
    assert calls == [] and lazy() == "models" and lazy() == "models" and calls == [web[0]]


def test_the_bot_will_not_start_without_a_token(monkeypatch):
    monkeypatch.setattr(bot, "load_dotenv", lambda: None)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(SystemExit) as err:
        bot.main()
    assert "TELEGRAM_BOT_TOKEN" in str(err.value) and "BotFather" in str(err.value)


def test_starting_the_bot_never_prints_the_token_and_quiets_the_library_that_would(monkeypatch, capsys, web):
    secret = "123456:SECRET-token-must-not-appear-0123456789"
    started = []
    monkeypatch.setattr(bot, "load_dotenv", lambda: None)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", secret)
    monkeypatch.setenv("DEALBRIDGE_DB", web[0])
    monkeypatch.setattr(bot, "build_application", lambda token, db_path, digest_time: SimpleNamespace(run_polling=lambda: started.append((token, db_path, digest_time))))
    bot.main()
    out = capsys.readouterr()
    assert started == [(secret, web[0], "08:00")] and secret not in out.out and secret not in out.err
    assert logging.getLogger("httpx").level >= logging.WARNING  # httpx logs every request URL at INFO, and the URL contains the token
