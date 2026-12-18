"""A1 and A2 on a phone: the Telegram bot. It only carries phone.py's answers and sends the scheduled messages.

Setup, once:
    1. In Telegram open @BotFather, send /newbot, and copy the token it gives you.
    2. python setup_env.py --telegram      (the token is typed hidden and saved only in .env)
    3. python bot.py                       (leave it running; stop it with Ctrl+C)
    4. In the web app open "Morning digest", press "Get this on your phone", and send the code to the bot: /link 123456

What it does while it runs:
    every message      answered by phone.handle (commands, or a deal on one line)
    every morning      the digest to every linked chat (DIGEST_TIME in .env, default 08:00 local time)
    every 30 minutes   payment reminders that have come due are sent once to each linked seller chat

Telegram sees every message and reply. It is not end-to-end encrypted for bots, so the bot only sends customer names and amounts, never passwords.
"""
import asyncio
import logging
import os
from datetime import time as clock_time

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, ContextTypes, MessageHandler, filters

import auth
import db
import digest
import fullspeed
import phone
import reminders

log = logging.getLogger("dealbridge.bot")
PUSH_MINUTES = 30


class LazyInsights:
    """The models are trained on the first deal check, not when the bot starts."""

    def __init__(self, db_path: str):
        self.db_path, self._value = db_path, None

    def __call__(self):
        if self._value is None:
            from insights import Insights

            self._value = Insights(self.db_path)
        return self._value


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None or update.effective_chat is None:
        return
    d = context.application.bot_data
    answer = await asyncio.to_thread(phone.handle, d["db_path"], update.effective_chat.id, update.message.text or "", d["insights"])
    await update.message.reply_text(answer)


async def push_reminders(context: ContextTypes.DEFAULT_TYPE) -> int:
    """Send each reminder that has come due once to every linked chat of the selling company it belongs to. Returns how many messages were sent."""
    db_path = context.application.bot_data["db_path"]
    con = db.connect(db_path)
    try:
        reminders.sync(con)
        sent = 0
        for chat_id, user in phone.linked_chats(con, "seller"):
            for r in reminders.open_reminders(con, seller_id=user.seller_id):  # only that person's own company's
                if con.execute("SELECT 1 FROM reminder_pushes WHERE reminder_id = ? AND chat_id = ?", (r["reminder_id"], chat_id)).fetchone():
                    continue
                await context.bot.send_message(chat_id=chat_id, text="Reminder: " + r["message"])
                con.execute("INSERT INTO reminder_pushes (reminder_id, chat_id) VALUES (?, ?)", (r["reminder_id"], chat_id))
                con.commit()
                sent += 1
        return sent
    finally:
        con.close()


async def send_digests(context: ContextTypes.DEFAULT_TYPE) -> int:
    """The morning digest to every linked chat. Returns how many were sent."""
    db_path = context.application.bot_data["db_path"]
    con = db.connect(db_path)
    try:
        reminders.sync(con)
        chats = phone.linked_chats(con)
        company = {user.user_id: auth.company_of(con, user) for _, user in chats}  # a buying company's digest has only its own deals
    finally:
        con.close()
    for chat_id, user in chats:
        await context.bot.send_message(chat_id=chat_id, text=digest.to_text(digest.build(db_path, user.role, company_id=company[user.user_id],
                                                                                          seller_id=user.seller_id),
                                                                             user.full_name))
    return len(chats)


def parse_time(text: str) -> clock_time:
    hh, _, mm = text.strip().partition(":")
    return clock_time(int(hh), int(mm or 0))


def build_application(token: str, db_path: str, digest_time: str = "08:00") -> Application:
    app = Application.builder().token(token).build()
    app.bot_data.update(db_path=db_path, insights=LazyInsights(db_path))
    app.add_handler(MessageHandler(filters.TEXT, on_message))  # commands arrive as text too; phone.handle reads them
    if app.job_queue is not None:
        app.job_queue.run_daily(send_digests, parse_time(digest_time), name="morning digest")
        app.job_queue.run_repeating(push_reminders, interval=PUSH_MINUTES * 60, first=60, name="payment reminders")
    else:
        log.warning("The scheduler is not installed (pip install apscheduler), so the digest and reminders will not be pushed.")
    return app


def main() -> None:
    load_dotenv()
    fullspeed.keep_full_speed()  # the bot runs in a background terminal (see fullspeed.py)
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("There is no TELEGRAM_BOT_TOKEN in .env. Make a bot with @BotFather in Telegram, then run: python setup_env.py --telegram")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # the library logs every request URL, which contains the token
    app = build_application(token, os.getenv("DEALBRIDGE_DB", "dealbridge.db"), os.getenv("DIGEST_TIME", "08:00"))
    print("DealBridge bot is running. Press Ctrl+C to stop.")
    app.run_polling()


if __name__ == "__main__":
    main()
