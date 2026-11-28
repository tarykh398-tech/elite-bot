#!/usr/bin/env python3
"""
elite fx status bot
-------------------
Telegram bot: send it a song, get back a 15-second vertical (1080x1920)
status video with the lyrics burned on screen.

Flow:
  /start            -> explains what the bot does
  send audio        -> mp3 / m4a / ogg
  send song title   -> bot searches LRCLIB (free, no API key)
  confirm lyrics    -> or paste your own
  pick start point  -> default: middle of the song
  receive video     -> 15s mp4 with lyrics timed on screen

Requires: python-telegram-bot v21+, requests, ffmpeg with libass,
and an Arabic-capable font installed (Noto Sans Arabic or Amiri).
"""

import os
import re
import json
import logging
import tempfile
import subprocess
import shutil

import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
)
log = logging.getLogger("status-bot")

BOT_TOKEN = "9076377406:AAE_xrOgGBgJeO9zLisLIIHynEJt692bbu4"

CLIP_SECONDS = 15
MAX_FILE_MB = 20          # Telegram bots can only download files up to 20 MB
FONT_NAME = "Noto Sans Arabic"   # install fonts-noto (Ubuntu) or the TTF
LRCLIB_SEARCH = "https://lrclib.net/api/search"

# Conversation states
WAITING_AUDIO, ASK_TITLE, LYRICS_CHOICE, PASTE_LYRICS, ASK_START = range(5)


# --------------------------------------------------------------------------
# Media helpers
# --------------------------------------------------------------------------

def probe(path):
    """Return (duration_seconds, title_or_None) for an audio file."""
    out = subprocess.run(
        [
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_format", "-show_streams", path,
        ],
        capture_output=True, text=True, check=True,
    )
    info = json.loads(out.stdout)
    duration = float(info.get("format", {}).get("duration", 0))
    title = info.get("format", {}).get("tags", {}).get("title")
    return duration, title


def search_lyrics(query):
    """Search LRCLIB. Return the best match dict or None."""
    try:
        r = requests.get(
            LRCLIB_SEARCH,
            params={"q": query},
            headers={"User-Agent": "elite-fx-status-bot/1.0"},
            timeout=15,
        )
        r.raise_for_status()
        results = r.json()
    except Exception as e:
        log.warning("LRCLIB search failed: %s", e)
        return None
    for item in results:
        if item.get("plainLyrics") or item.get("syncedLyrics"):
            return item
    return None


SYNCED_RE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def parse_synced(synced):
    """Parse LRC text -> list of (time_seconds, text)."""
    out = []
    for line in synced.splitlines():
        m = SYNCED_RE.match(line.strip())
        if not m:
            continue
        t = int(m.group(1)) * 60 + float(m.group(2))
        text = SYNCED_RE.sub("", line).strip()
        if text:
            out.append((t, text))
    return out


def pick_segment_lines(track, start, clip=CLIP_SECONDS, max_lines=6):
    """
    Choose the lyric lines for the chosen segment.

    Returns a list of (offset_in_clip, duration, text) so lines are timed
    across the clip. Uses synced lyrics when LRCLIB has them; otherwise
    takes a few consecutive lines from the middle of the plain lyrics and
    spreads them evenly.
    """
    synced = track.get("syncedLyrics")
    if synced:
        rows = parse_synced(synced)
        seg = [(t, txt) for t, txt in rows if start <= t < start + clip]
        if seg:
            seg = seg[:max_lines]
            timed = []
            for i, (t, txt) in enumerate(seg):
                off = t - start
                end = (seg[i + 1][0] - start) if i + 1 < len(seg) else clip
                timed.append((off, max(0.5, min(end, clip) - off), txt))
            return timed

    plain = (track.get("plainLyrics") or "").strip()
    lines = [l.strip() for l in plain.splitlines() if len(l.strip()) >= 3]
    if not lines:
        return []
    mid = len(lines) // 2
    chosen = lines[mid : mid + 4] if len(lines) >= 4 else lines
    each = clip / len(chosen)
    return [(i * each, each, txt) for i, txt in enumerate(chosen)]


def pick_lines_from_text(text, clip=CLIP_SECONDS, max_lines=4):
    """For user-pasted lyrics: take the first short lines, spread evenly."""
    lines = [l.strip() for l in text.splitlines() if len(l.strip()) >= 2]
    chosen = lines[:max_lines] or [text.strip()[:80]]
    each = clip / len(chosen)
    return [(i * each, each, txt) for i, txt in enumerate(chosen)]


def ass_timestamp(seconds):
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def make_ass(timed_lines, clip, path):
    """
    Build the ASS subtitle file. libass handles Arabic shaping and
    right-to-left rendering; we never use drawtext.
    Style: centred, large, white with a dark outline, readable on a phone.
    """
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,{FONT_NAME},78,&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,5,60,60,120,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for off, dur, text in timed_lines:
        clean = " ".join(text.split())
        events.append(
            f"Dialogue: 0,{ass_timestamp(off)},{ass_timestamp(off + dur)},Main,,0,0,0,,{clean}"
        )
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(events) + "\n")


def render_clip(audio_path, timed_lines, start, out_path, workdir):
    """Render the 15s 1080x1920 mp4. Returns (ok, error_message)."""
    duration, _ = probe(audio_path)
    clip = min(CLIP_SECONDS, duration)
    if clip <= 0:
        return False, "مش قادر أقرا الملف الصوتي."
    start = max(0.0, min(start, max(0.0, duration - clip)))

    ass_path = os.path.join(workdir, "lyrics.ass")
    make_ass(timed_lines, clip, ass_path)
    # ffmpeg filter parsing: escape drive-letter colons and use / separators
    ass_filter = ass_path.replace("\\", "/").replace(":", "\\:")

    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"color=c=0x101418:s=1080x1920:d={clip:.3f}:r=30",
        "-ss", f"{start:.3f}", "-t", f"{clip:.3f}", "-i", audio_path,
        "-vf", f"ass={ass_filter}",
        "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", "-movflags", "+faststart",
        out_path,
    ]
    log.info("render: %s", " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        log.error("ffmpeg failed: %s", proc.stderr[-2000:])
        return False, "حصل خطأ وأنا بجهز الفيديو. جرب ملف تاني."
    return True, None


# --------------------------------------------------------------------------
# Bot handlers
# --------------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "أهلاً بيك 👋\n\n"
        "البوت ده بيحوّل أي أغنية لفيديو حالة ١٥ ثانية بالكلمات على الشاشة، "
        "مقاس 1080x1920 جاهز للنشر.\n\n"
        "ابعتلي ملف الأغنية (mp3 أو m4a أو ogg) ونبدأ 🎧"
    )
    return WAITING_AUDIO


async def receive_audio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    audio = msg.audio or msg.document
    if audio is None:
        await msg.reply_text("ده مش ملف صوتي. ابعت أغنية mp3 أو m4a أو ogg 🎵")
        return WAITING_AUDIO

    size = getattr(audio, "file_size", 0) or 0
    if size > MAX_FILE_MB * 1024 * 1024:
        await msg.reply_text(
            f"الملف كبير أوي (أكتر من {MAX_FILE_MB} ميجا). "
            "تيليجرام مش بيسمح للبوتات تنزل أكتر من كده. ابعت نسخة أصغر 🙏"
        )
        return WAITING_AUDIO

    workdir = tempfile.mkdtemp(prefix="statusbot_")
    path = os.path.join(workdir, "song_input")
    try:
        tg_file = await audio.get_file()
        await tg_file.download_to_drive(path)
        duration, title = probe(path)
    except Exception as e:
        log.warning("download/probe failed: %s", e)
        shutil.rmtree(workdir, ignore_errors=True)
        await msg.reply_text("معرفتش أقرا الملف ده. جرب صيغة تانية (mp3 مثلاً).")
        return WAITING_AUDIO

    context.user_data.update(workdir=workdir, audio_path=path, duration=duration)
    if title:
        context.user_data["meta_title"] = title
        kb = [[InlineKeyboardButton(f"استخدم: {title}", callback_data="title:meta")]]
        await msg.reply_text(
            "اسم الأغنية إيه؟ اكتبه، أو دوس على الاسم اللي جوه الملف:",
            reply_markup=InlineKeyboardMarkup(kb),
        )
    else:
        await msg.reply_text("اسم الأغنية إيه؟ (اكتب الاسم عشان أدور على الكلمات)")
    return ASK_TITLE


async def _do_lyrics_search(message, context, title):
    context.user_data["title"] = title
    track = search_lyrics(title)
    if not track:
        kb = [[InlineKeyboardButton("هكتب الكلمات بنفسي ✍️", callback_data="lyrics:paste")]]
        await message.reply_text(
            "ملقيتش كلمات للأغنية دي 😕 تقدر تكتبها بنفسك:",
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return LYRICS_CHOICE

    context.user_data["track"] = track
    preview_src = track.get("plainLyrics") or ""
    preview = "\n".join(
        [l for l in preview_src.splitlines() if l.strip()][:4]
    )[:300]
    kb = [
        [InlineKeyboardButton("استخدم الكلمات دي ✅", callback_data="lyrics:use")],
        [InlineKeyboardButton("هكتب كلمات بنفسي ✍️", callback_data="lyrics:paste")],
    ]
    await message.reply_text(
        f"لقيت: {track.get('trackName','')} - {track.get('artistName','')}\n\n"
        f"أول الكلمات:\n{preview}\n\nدي الكلمات الصح؟",
        reply_markup=InlineKeyboardMarkup(kb),
    )
    return LYRICS_CHOICE


async def receive_title(update: Update, context: ContextTypes.DEFAULT_TYPE):
    title = update.message.text.strip()
    wait = await update.message.reply_text("بدور على الكلمات… 🔎")
    result = await _do_lyrics_search(update.message, context, title)
    try:
        await wait.delete()
    except Exception:
        pass
    return result


async def title_meta_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    title = context.user_data.get("meta_title") or ""
    return await _do_lyrics_search(q.message, context, title)


async def lyrics_choice_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data == "lyrics:paste":
        await q.message.reply_text(
            "ابعت الكلمات اللي عايزها تظهر في الفيديو (٢-٤ سطور كفاية):"
        )
        return PASTE_LYRICS

    duration = context.user_data.get("duration", 0)
    mid = max(0, int(duration / 2 - CLIP_SECONDS / 2))
    kb = [[InlineKeyboardButton(f"من النص (ثانية {mid})", callback_data=f"start:{mid}")]]
    await q.message.reply_text(
        "تبدأ الـ ١٥ ثانية منين في الأغنية؟ ابعت رقم الثانية، أو:",
        reply_markup=InlineKeyboardMarkup(kb),
    )
    return ASK_START


async def receive_pasted_lyrics(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if len(text) < 5:
        await update.message.reply_text("الكلمات قصيرة أوي، ابعت سطرين على الأقل.")
        return PASTE_LYRICS
    context.user_data["pasted"] = text
    duration = context.user_data.get("duration", 0)
    mid = max(0, int(duration / 2 - CLIP_SECONDS / 2))
    kb = [[InlineKeyboardButton(f"من النص (ثانية {mid})", callback_data=f"start:{mid}")]]
    await update.message.reply_text(
        "تمام ✅ تبدأ الـ ١٥ ثانية منين؟ ابعت رقم الثانية، أو:",
        reply_markup=InlineKeyboardMarkup(kb),
    )
    return ASK_START


async def _render_and_send(message, context, start):
    ud = context.user_data
    await message.reply_text("بجهز الفيديو… ⏳")
    out_path = os.path.join(ud["workdir"], "status.mp4")
    try:
        if ud.get("pasted"):
            timed = pick_lines_from_text(ud["pasted"])
        else:
            timed = pick_segment_lines(ud.get("track") or {}, start)
        if not timed:
            await message.reply_text("مفيش كلمات أحطها. ابعت كلمات بنفسك جرب كده.")
            return PASTE_LYRICS

        ok, err = render_clip(ud["audio_path"], timed, start, out_path, ud["workdir"])
        if not ok:
            await message.reply_text(err)
            return ConversationHandler.END

        with open(out_path, "rb") as f:
            await message.reply_video(
                video=f, width=1080, height=1920,
                caption="جاهز ✅ انشره ومتنساش توقيعك 😎",
            )
        await message.reply_text("عايز تعمل واحد تاني؟ ابعت أغنية جديدة 🎧")
        return WAITING_AUDIO
    except Exception as e:
        log.exception("render failed")
        await message.reply_text("حصلت مشكلة وأنا بجهز الفيديو. جرب تاني 🙏")
        return WAITING_AUDIO
    finally:
        shutil.rmtree(ud.get("workdir", ""), ignore_errors=True)


async def receive_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text.strip()
    try:
        start = float(txt)
        if start < 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("ابعت رقم صحيح، مثلاً: 45")
        return ASK_START
    return await _render_and_send(update.message, context, start)


async def start_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    start = float(q.data.split(":", 1)[1])
    return await _render_and_send(q.message, context, start)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    shutil.rmtree(context.user_data.get("workdir", ""), ignore_errors=True)
    context.user_data.clear()
    await update.message.reply_text("تمام، اتلغى. ابعت أغنية جديدة لما تحب 🎧")
    return WAITING_AUDIO


def main():
    if not BOT_TOKEN:
        raise SystemExit("Set the BOT_TOKEN environment variable first.")
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            MessageHandler(filters.AUDIO | filters.Document.AUDIO, receive_audio),
        ],
        states={
            WAITING_AUDIO: [
                MessageHandler(filters.AUDIO | filters.Document.AUDIO, receive_audio),
                MessageHandler(filters.TEXT & ~filters.COMMAND, start),
            ],
            ASK_TITLE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_title),
                CallbackQueryHandler(title_meta_cb, pattern=r"^title:meta$"),
            ],
            LYRICS_CHOICE: [
                CallbackQueryHandler(lyrics_choice_cb, pattern=r"^lyrics:"),
            ],
            PASTE_LYRICS: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_pasted_lyrics),
            ],
            ASK_START: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_start),
                CallbackQueryHandler(start_cb, pattern=r"^start:"),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel), CommandHandler("start", start)],
        per_message=False,
    )
    app.add_handler(conv)
    log.info("bot started")
    app.run_polling()


if __name__ == "__main__":
    main()
