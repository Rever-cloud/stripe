import os
import re
import asyncio
import html as html_module
import logging

import aiohttp
from telegram import Update, Document
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

# ─── CONFIG ──────────────────────────────────────────────
API_BASE = "https://unruly-stripe-checker-production-xxxx.up.railway.app/stipeauth"  # Original endpoint
API_STRIPE1 = "https://unruly-stripe-checker-production-xxxx.up.railway.app/stripe1"  # New DirectRelief endpoint

MAX_WORKERS = 3
MAX_MCHK = 10
MAX_MTXT = 100

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# Controls concurrent outbound Stripe requests (3 workers)
stripe_sem = asyncio.Semaphore(MAX_WORKERS)

# ─── HELPERS ─────────────────────────────────────────────
def is_valid_cc(line: str) -> bool:
    return bool(re.fullmatch(r"\d{13,19}\|\d{1,2}\|\d{2,4}\|\d{3,4}", line.strip()))

def extract_cards(text: str):
    cards = []
    for line in re.split(r"[\r\n]+", text):
        line = line.strip()
        if line and is_valid_cc(line):
            cards.append(line)
    return cards

async def call_check(session: aiohttp.ClientSession, cc: str, endpoint: str):
    """Call your Railway endpoint with 3-worker concurrency."""
    async with stripe_sem:
        try:
            url = f"{endpoint}?cc={cc}"
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as resp:
                data = await resp.json()
                return cc, data
        except Exception as e:
            logger.error(f"API error for {cc}: {e}")
            return cc, {"success": False, "result": f"Network error: {str(e)}"}

# ─── COMMANDS ────────────────────────────────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "🔥 <b>UNRULY STRIPE CHECKER</b> 🔥\n\n"
        "👑 <b>Premium Stripe Auth Validation</b>\n"
        "⚡ <i>Fast • Concurrent • Reliable</i>\n\n"
        "📌 <u>Available Commands</u>:\n\n"
        "💳 <code>/chk cc|mm|yy|cvc</code>\n"
        "   └ Single card check (Gateway 1)\n\n"
        "💳 <code>/chk1 cc|mm|yy|cvc</code>\n"
        "   └ Single card check (Gateway 2 - DirectRelief)\n\n"
        "📋 <code>/mchk</code> <i>(reply to text or type cards)</i>\n"
        "   └ Mass check up to <b>10</b> cards (Gateway 1)\n\n"
        "📁 <code>/mtxt</code> <i>(reply to .txt file)</i>\n"
        "   └ File check up to <b>100</b> cards (Gateway 1)\n\n"
        "🛠 <b>Workers:</b> <code>3</code>\n"
        "🌐 <b>API:</b> <code>Railway Hosted</code>\n\n"
        "<i>Type /chk to start cooking...</i>"
    )
    await update.message.reply_html(text)

async def chk(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_html(
            "⚠️ <b>Usage:</b> <code>/chk 4111111111111111|12|25|123</code>"
        )
        return

    cc = context.args[0].strip()
    if not is_valid_cc(cc):
        await update.message.reply_html(
            "❌ <b>Invalid format.</b> Use: <code>number|mm|yy|cvc</code>"
        )
        return

    msg = await update.message.reply_text("⏳ Checking card...")

    async with aiohttp.ClientSession() as session:
        _, data = await call_check(session, cc, API_BASE)

    success = data.get("success", False)
    result = html_module.escape(str(data.get("result", "Unknown")))

    if success:
        text = (
            f"✅ <b>APPROVED</b> ✅\n\n"
            f"💳 <code>{html_module.escape(cc)}</code>\n"
            f"📌 <b>Result:</b> <code>{result}</code>\n\n"
            f"⚡ <i>UNRULY STRIPE CHECKER</i>"
        )
    else:
        text = (
            f"❌ <b>DECLINED</b> ❌\n\n"
            f"💳 <code>{html_module.escape(cc)}</code>\n"
            f"📌 <b>Result:</b> <code>{result}</code>\n\n"
            f"⚡ <i>UNRULY STRIPE CHECKER</i>"
        )

    await msg.edit_text(text, parse_mode="HTML")

async def chk1(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_html(
            "⚠️ <b>Usage:</b> <code>/chk1 4111111111111111|12|25|123</code>"
        )
        return

    cc = context.args[0].strip()
    if not is_valid_cc(cc):
        await update.message.reply_html(
            "❌ <b>Invalid format.</b> Use: <code>number|mm|yy|cvc</code>"
        )
        return

    msg = await update.message.reply_text("⏳ Checking card via DirectRelief Gateway...")

    async with aiohttp.ClientSession() as session:
        _, data = await call_check(session, cc, API_STRIPE1)

    success = data.get("success", False)
    result = html_module.escape(str(data.get("result", "Unknown")))

    if success:
        text = (
            f"✅ <b>APPROVED</b> ✅\n\n"
            f"💳 <code>{html_module.escape(cc)}</code>\n"
            f"📌 <b>Result:</b> <code>{result}</code>\n\n"
            f"⚡ <i>UNRULY STRIPE CHECKER — Gateway 2</i>"
        )
    else:
        text = (
            f"❌ <b>DECLINED</b> ❌\n\n"
            f"💳 <code>{html_module.escape(cc)}</code>\n"
            f"📌 <b>Result:</b> <code>{result}</code>\n\n"
            f"⚡ <i>UNRULY STRIPE CHECKER — Gateway 2</i>"
        )

    await msg.edit_text(text, parse_mode="HTML")

async def mchk(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cards = []

    # 1) From replied message or the same message text/caption
    target = update.message.reply_to_message or update.message
    raw_text = target.text or target.caption
    if raw_text:
        cards.extend(extract_cards(raw_text))

    # 2) From inline arguments
    if context.args:
        for arg in context.args:
            arg = arg.strip()
            if is_valid_cc(arg) and arg not in cards:
                cards.append(arg)

    if not cards:
        await update.message.reply_html(
            "⚠️ <b>No valid cards found.</b>\n\n"
            "<b>Usage:</b>\n"
            "• Reply to a message with cards using <code>/mchk</code>\n"
            "• Or type: <code>/mchk 4111...|12|25|123 4012...|11|26|123</code>"
        )
        return

    truncated = False
    if len(cards) > MAX_MCHK:
        cards = cards[:MAX_MCHK]
        truncated = True

    msg = await update.message.reply_text(
        f"⏳ Checking <b>{len(cards)}</b> cards with 3 workers...", parse_mode="HTML"
    )

    async with aiohttp.ClientSession() as session:
        tasks = [call_check(session, cc, API_BASE) for cc in cards]
        results = await asyncio.gather(*tasks)

    approved = []
    declined = []

    for cc, data in results:
        if data.get("success"):
            approved.append((cc, html_module.escape(str(data.get("result", "Approved")))))
        else:
            declined.append((cc, html_module.escape(str(data.get("result", "Declined")))))

    total, a_count, d_count = len(results), len(approved), len(declined)

    lines = []
    lines.append("🔥 <b>UNRULY STRIPE CHECKER</b> 🔥")
    lines.append(f"📊 <b>Mass Check Report</b>\n")
    lines.append(
        f"👤 Total: <code>{total}</code> | ✅ Approved: <code>{a_count}</code> | ❌ Declined: <code>{d_count}</code>"
    )

    if approved:
        lines.append("")
        lines.append("━" * 18)
        lines.append(f"🟢 <b>APPROVED — {a_count}</b>")
        for cc, res in approved:
            lines.append(f"💳 <code>{html_module.escape(cc)}</code>")
            lines.append(f"   └─ 📌 <code>{res}</code>")

    if declined:
        lines.append("")
        lines.append("━" * 18)
        lines.append(f"🔴 <b>DECLINED — {d_count}</b>")
        for cc, res in declined[:10]:
            lines.append(f"💳 <code>{html_module.escape(cc)}</code>")
            lines.append(f"   └─ 📌 <code>{res}</code>")
        if len(declined) > 10:
            lines.append(f"   └─ ... and <b>{len(declined) - 10}</b> more declined")

    if truncated:
        lines.append("")
        lines.append("⚠️ <i>Truncated to first 10 cards</i>")

    lines.append("")
    lines.append("⚡ <i>Checked by UNRULY STRIPE CHECKER</i>")

    final = "\n".join(lines)
    if len(final) > 4000:
        final = final[:4000] + "\n\n<i>Message truncated.</i>"

    await msg.edit_text(final, parse_mode="HTML")

async def mtxt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = None
    if update.message.document:
        doc = update.message.document
    elif update.message.reply_to_message and update.message.reply_to_message.document:
        doc = update.message.reply_to_message.document

    if not doc:
        await update.message.reply_html(
            "⚠️ <b>Reply to a .txt file</b> with <code>/mtxt</code> to check it.\n"
            "Max <b>100</b> cards per file."
        )
        return

    if not doc.file_name.lower().endswith(".txt"):
        await update.message.reply_html("❌ Only <b>.txt</b> files are supported.")
        return

    try:
        file = await doc.get_file()
        byte_arr = await file.download_as_bytearray()
        content = byte_arr.decode("utf-8", errors="ignore")
    except Exception as e:
        await update.message.reply_html(
            f"❌ <b>Download Error:</b> <code>{html_module.escape(str(e))}</code>"
        )
        return

    cards = extract_cards(content)
    if not cards:
        await update.message.reply_html("❌ <b>No valid cards found in file.</b>")
        return

    truncated = False
    if len(cards) > MAX_MTXT:
        cards = cards[:MAX_MTXT]
        truncated = True

    msg = await update.message.reply_text(
        f"📁 <b>{html_module.escape(doc.file_name)}</b> loaded: <b>{len(cards)}</b> cards.\n"
        f"⏳ Starting <b>3-worker</b> check...",
        parse_mode="HTML",
    )

    async with aiohttp.ClientSession() as session:
        tasks = [call_check(session, cc, API_BASE) for cc in cards]
        results = await asyncio.gather(*tasks)

    approved = []
    declined = []

    for cc, data in results:
        if data.get("success"):
            approved.append((cc, html_module.escape(str(data.get("result", "Approved")))))
        else:
            declined.append((cc, html_module.escape(str(data.get("result", "Declined")))))

    total, a_count, d_count = len(results), len(approved), len(declined)

    lines = []
    lines.append("🚀 <b>UNRULY STRIPE CHECKER — FILE REPORT</b> 🚀")
    lines.append(f"📁 File: <code>{html_module.escape(doc.file_name)}</code>\n")
    lines.append(
        f"👤 Checked: <code>{total}</code> | ✅ Hits: <code>{a_count}</code> | ❌ Dead: <code>{d_count}</code>"
    )

    if approved:
        lines.append("")
        lines.append("━" * 22)
        lines.append(f"🟢 <b>APPROVED — {a_count}</b>")
        for cc, res in approved:
            lines.append(f"💳 <code>{html_module.escape(cc)}</code> → <code>{res}</code>")

    if declined:
        lines.append("")
        lines.append("━" * 22)
        lines.append(f"🔴 <b>DECLINED — {d_count}</b>")
        for cc, res in declined[:20]:
            lines.append(f"💳 <code>{html_module.escape(cc)}</code> → <code>{res}</code>")
        if len(declined) > 20:
            lines.append(f"... and <b>{len(declined) - 20}</b> more declined")

    if truncated:
        lines.append("")
        lines.append("⚠️ <i>File truncated to first 100 cards</i>")

    lines.append("")
    lines.append("⚡ <i>Powered by UNRULY STRIPE CHECKER</i>")

    final = "\n".join(lines)
    if len(final) > 4000:
        final = final[:4000] + "\n\n<i>Report truncated due to length.</i>"

    await msg.edit_text(final, parse_mode="HTML")

# ─── MAIN ───────────────────────────────────────────────
def main():
    token = os.environ.get("BOT_TOKEN")
    if not token:
        raise ValueError("❌ BOT_TOKEN environment variable not set!")

    app = (
        ApplicationBuilder()
        .token(token)
        .concurrent_updates(True)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("chk", chk))
    app.add_handler(CommandHandler("chk1", chk1))
    app.add_handler(CommandHandler("mchk", mchk))
    app.add_handler(CommandHandler("mtxt", mtxt))

    logger.info("🤖 UNRULY STRIPE CHECKER started polling...")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
