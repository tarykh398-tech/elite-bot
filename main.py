# ============================================================
# ELITE AZKAR BOT PRO
# بوت حصن المسلم - ملف واحد فقط للكود
# ============================================================

# 1) الإعدادات
import os
import threading

BOT_TOKEN = os.getenv("BOT_TOKEN", "9097107370:AAFHaFfZcZK55fMG2H9xcYHYCPnZeiCKnJ4")
TIMEZONE = "Africa/Cairo"
OWNER_ID = int(os.getenv("ADMIN_ID", "8831078167"))
DATA_DIR = os.getenv("DATA_DIR", "data")
os.makedirs(DATA_DIR, exist_ok=True)

# 2) المكتبات والاستيراد
import os
import io
import html
import json
import time
import sqlite3
import logging
import threading
import math
import random
import csv
import re
from collections import defaultdict, deque
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
import telebot
from telebot import types
from apscheduler.schedulers.background import BackgroundScheduler

# 3) الروابط والثوابت
DATA_URL = (
    "https://raw.githubusercontent.com/"
    "YousefAsalya/Islamic-Pro-azkar-API/main/data/ar.json"
)
AUDIO_BASE_URL = (
    "https://raw.githubusercontent.com/"
    "YousefAsalya/Islamic-Pro-azkar-API/main"
)
OFFICIAL_SITE = "https://www.hesnalmuslim.com/"
DB_FILE = os.path.join(DATA_DIR, "azkar_bot.db")
CACHE_FILE = os.path.join(DATA_DIR, "azkar_ar.json")
PAGE_SIZE = 8
HTTP_HEADERS = {"User-Agent": "ELITE-AZKAR-BOT/1.0"}
SURAH_API = "https://www.surah.pk/api/v1"
ALFURQAN_API = "https://alfurqan.online/api/v1"
MP3QURAN_API = "https://mp3quran.net/api/v3"
AI_FREE_BASE = "https://api.apiaifreekey.com/v1"
ENGLISH_AI_BASE = "https://api.apiaifree.com/v1"
QURAN_RECITERS_PAGE_SIZE = 12
# إعدادات النشر التلقائي للأذكار والرسائل القصيرة
INTERVAL_SECONDS = 300  # خمس دقائق افتراضيًا لتجنب إزعاج المشتركين
AUTO_POST_ENABLED_DEFAULT = "1"
# ملف المنشورات والقناة المستهدفة للنشر الدوري
AZKAR_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "azkar.txt")
AZKAR_CHANNEL_DEFAULT = os.getenv("AZKAR_CHANNEL", "@Sakina_Official_Channel")
CHANNEL_POSTS = []
CHANNEL_POST_LOCK = threading.Lock()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# 4) تحميل البيانات من المصدر وحفظ نسخة احتياطية
def load_azkar(force=False):
    if not force and os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as file:
                cached = json.load(file)
            if isinstance(cached, list) and cached:
                return cached
        except (OSError, json.JSONDecodeError):
            logging.warning("تعذر قراءة النسخة المحلية، سيتم التحميل من المصدر.")

    response = requests.get(DATA_URL, headers=HTTP_HEADERS, timeout=35)
    response.raise_for_status()
    data = response.json()

    if not isinstance(data, list) or not data:
        raise ValueError("مصدر الأذكار أعاد بيانات غير صحيحة.")

    with open(CACHE_FILE, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)

    return data


def load_channel_posts():
    """قراءة المنشورات من azkar.txt وفصلها عند سطر الشرطات."""
    if not os.path.isfile(AZKAR_FILE):
        raise FileNotFoundError("ملف azkar.txt غير موجود بجانب main.py")
    with open(AZKAR_FILE, "r", encoding="utf-8-sig") as file:
        raw = file.read()
    posts = [part.strip() for part in re.split(r"(?m)^\s*-+\s*$", raw) if part.strip()]
    if not posts:
        raise ValueError("ملف azkar.txt لا يحتوي على منشورات صالحة")
    return posts



# 5) قاعدة البيانات
def db_connect():
    connection = sqlite3.connect(DB_FILE, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    return connection


def init_database():
    with db_connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT DEFAULT '',
                username TEXT DEFAULT '',
                joined_at TEXT DEFAULT '',
                last_seen TEXT DEFAULT '',
                reminders INTEGER DEFAULT 0,
                morning_time TEXT DEFAULT '08:00',
                evening_time TEXT DEFAULT '20:00',
                last_morning TEXT DEFAULT '',
                last_evening TEXT DEFAULT ''
            )
        """)
        # ترقية قواعد البيانات القديمة تلقائيًا دون حذف بيانات المستخدمين.
        columns = {row[1] for row in db.execute("PRAGMA table_info(users)").fetchall()}
        for column, definition in (
            ("username", "TEXT DEFAULT ''"),
            ("joined_at", "TEXT DEFAULT ''"),
            ("last_seen", "TEXT DEFAULT ''"),
            ("language", "TEXT DEFAULT 'ar'"),
        ):
            if column not in columns:
                db.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")

        db.execute("""
            CREATE TABLE IF NOT EXISTS favorites (
                user_id INTEGER,
                category_id INTEGER,
                item_id INTEGER,
                PRIMARY KEY(user_id, category_id, item_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS tasbeeh_counters (
                user_id INTEGER NOT NULL,
                dhikr_id TEXT NOT NULL,
                count INTEGER DEFAULT 0,
                daily_count INTEGER DEFAULT 0,
                lifetime_count INTEGER DEFAULT 0,
                goal INTEGER DEFAULT 33,
                daily_date TEXT DEFAULT '',
                updated_at TEXT DEFAULT '',
                PRIMARY KEY(user_id, dhikr_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS tasbeeh_history (
                user_id INTEGER NOT NULL,
                dhikr_id TEXT NOT NULL,
                day TEXT NOT NULL,
                amount INTEGER DEFAULT 0,
                PRIMARY KEY(user_id, dhikr_id, day)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS custom_dhikr (
                user_id INTEGER NOT NULL,
                dhikr_id TEXT NOT NULL,
                title TEXT NOT NULL,
                PRIMARY KEY(user_id, dhikr_id)
            )
        """)
        db.execute("""CREATE TABLE IF NOT EXISTS khatma (
            user_id INTEGER PRIMARY KEY, pages_per_day INTEGER NOT NULL DEFAULT 5,
            completed_pages INTEGER NOT NULL DEFAULT 0, updated_at TEXT DEFAULT '',
            last_done_date TEXT DEFAULT ''
        )""")
        khatma_cols = {row[1] for row in db.execute("PRAGMA table_info(khatma)").fetchall()}
        if "last_done_date" not in khatma_cols:
            db.execute("ALTER TABLE khatma ADD COLUMN last_done_date TEXT DEFAULT ''")
        user_cols = {row[1] for row in db.execute("PRAGMA table_info(users)").fetchall()}
        for col, definition in (("banned", "INTEGER DEFAULT 0"), ("id", "INTEGER"), ("last_active", "TEXT DEFAULT ''"), ("warnings", "INTEGER DEFAULT 0")):
            if col not in user_cols:
                db.execute(f"ALTER TABLE users ADD COLUMN {col} {definition}")
        db.execute("UPDATE users SET id=user_id WHERE id IS NULL")
        db.execute("UPDATE users SET last_active=last_seen WHERE last_active IS NULL OR last_active=''")
        db.execute("""CREATE TABLE IF NOT EXISTS admin_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id INTEGER NOT NULL DEFAULT 0,
            action TEXT NOT NULL DEFAULT '',
            details TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT ''
        )""")
        admin_log_cols = {row[1] for row in db.execute("PRAGMA table_info(admin_logs)").fetchall()}
        if "details" not in admin_log_cols:
            db.execute("ALTER TABLE admin_logs ADD COLUMN details TEXT NOT NULL DEFAULT ''")
        db.execute("CREATE TABLE IF NOT EXISTS scheduled_broadcasts (id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL, run_at TEXT NOT NULL, sent INTEGER DEFAULT 0, created_by INTEGER)")
        db.execute("CREATE TABLE IF NOT EXISTS blocked_bot_users (user_id INTEGER PRIMARY KEY, detected_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        db.execute("""CREATE TABLE IF NOT EXISTS auto_publish_chats (
            chat_id INTEGER PRIMARY KEY, chat_type TEXT DEFAULT '', title TEXT DEFAULT '', added_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS auto_publish_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, message TEXT NOT NULL, added_by INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        db.execute("CREATE TABLE IF NOT EXISTS maintenance_waiters (user_id INTEGER PRIMARY KEY, tried_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        db.execute("CREATE TABLE IF NOT EXISTS auto_publish_history (id INTEGER PRIMARY KEY AUTOINCREMENT, message TEXT NOT NULL, sent_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        # بيانات تحدي العشرين مهمة: سجل يومي وإحصائيات تراكمية لكل مستخدم.
        db.execute("""CREATE TABLE IF NOT EXISTS habit_daily (
            user_id INTEGER NOT NULL, day TEXT NOT NULL, completed_json TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY(user_id, day)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS habit_stats (
            user_id INTEGER PRIMARY KEY, current_streak INTEGER NOT NULL DEFAULT 0,
            longest_streak INTEGER NOT NULL DEFAULT 0, total_tasks INTEGER NOT NULL DEFAULT 0,
            last_completed_day TEXT NOT NULL DEFAULT ''
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS banned_users (
            user_id INTEGER PRIMARY KEY,
            username TEXT DEFAULT '',
            banned_at TEXT DEFAULT '',
            reason TEXT DEFAULT ''
        )""")
        # ترحيل المحظورين الحاليين إلى الجدول المستقل دون فقدان بياناتهم.
        db.execute("""INSERT OR IGNORE INTO banned_users(user_id, username, banned_at, reason)
            SELECT user_id, COALESCE(username,''), ?, 'حظر سابق'
            FROM users WHERE COALESCE(banned,0)=1""",
            (datetime.now(ZoneInfo(TIMEZONE)).strftime('%Y-%m-%d %H:%M:%S'),))
        db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        for key, value in (("maintenance", "0"), ("force_sub", "0"), ("force_channels", "[]"), ("admins", "[]"), ("welcome_text", ""), ("prayer_publish_enabled", "1"), ("prayer_publish_channels", "[]"), ("prayer_city", "Cairo"), ("prayer_country", "Egypt"), ("auto_publish_enabled", "1"), ("auto_publish_interval", str(INTERVAL_SECONDS)), ("azkar_publish_enabled", "1"), ("azkar_publish_interval_minutes", "60"), ("azkar_publish_channel", AZKAR_CHANNEL_DEFAULT), ("azkar_publish_order", "[]"), ("azkar_publish_cursor", "0"), ("azkar_last_post_index", "-1"), ("azkar_last_publish_ts", "0"), ("azkar_retry_at", "0")):
            db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, value))
        # القناتان المطلوبتان تُضافان تلقائيًا إذا لم تكن هناك قنوات مضبوطة مسبقًا.
        row = db.execute("SELECT value FROM settings WHERE key='force_channels'").fetchone()
        if not row or row[0] in ('', '[]', 'null'):
            db.execute("UPDATE settings SET value=? WHERE key='force_channels'",
                       (json.dumps(["@GEGO_GENOREX", "@Sakina_Official_Channel"]),))
            db.execute("UPDATE settings SET value='1' WHERE key='force_sub'")



# رسائل النشر التلقائي: أذكار وأدعية وصلاة على النبي وكلمات طيبة
AUTO_POST_MESSAGES = [
    "🤲 اللهم اغفر لنا وارحمنا واهدنا وعافنا وارزقنا.",
    "🌿 سبحان الله وبحمده، سبحان الله العظيم.",
    "💚 لا حول ولا قوة إلا بالله.",
    "🕊️ اللهم صل وسلم وبارك على نبينا محمد.",
    "✨ استغفر الله العظيم وأتوب إليه.",
    "🤍 اللهم اجعل قلوبنا عامرة بذكرك وشكرك وحسن عبادتك.",
    "🌸 الحمد لله على كل حال، وفي كل وقت.",
    "📿 سبحان الله، والحمد لله، ولا إله إلا الله، والله أكبر.",
    "🤲 ربنا آتنا في الدنيا حسنة وفي الآخرة حسنة وقنا عذاب النار.",
    "🌙 أذكار المساء حصن للقلب وطمأنينة للنفس، فلا تنسوها.",
    "☀️ ابدأ يومك بذكر الله، ففي ذكره راحة وطمأنينة.",
    "💛 الكلمة الطيبة صدقة، فاجعل كلامك جبرًا للخواطر.",
    "🌱 من توكل على الله كفاه، ومن استعان به أعانه.",
    "🤲 اللهم ارزقنا حسن الخاتمة والثبات على الحق.",
    "🕋 لا إله إلا الله وحده لا شريك له، له الملك وله الحمد وهو على كل شيء قدير.",
    "🌼 اللهم طهر ألسنتنا من الغيبة، وقلوبنا من الحقد، وأعمالنا من الرياء.",
    "🕊️ أكثروا من الصلاة والسلام على رسول الله ﷺ.",
    "💚 اللهم إنا نسألك العفو والعافية في الدنيا والآخرة.",
    "📖 قراءة القرآن نور للقلب وهدى ورحمة.",
    "🌿 ما خاب من قال: يا رب، وفوض أمره إلى الله.",
    "🤲 اللهم أصلح لنا شأننا كله ولا تكلنا إلى أنفسنا طرفة عين.",
    "✨ أستغفر الله، أستغفر الله، أستغفر الله.",
    "🌸 اللهم اجعلنا من الذاكرين الشاكرين الصابرين.",
    "💫 ابتسم، وأحسن الظن بالله، فرب الخير لا يأتي إلا بالخير.",
    "🕊️ اللهم ارزقنا قلوبًا سليمة ونفوسًا مطمئنة.",
    "📿 سبحان الله وبحمده عدد خلقه ورضا نفسه وزنة عرشه ومداد كلماته.",
    "🤍 لا تنسَ أن تدعو لمن تحب بظهر الغيب.",
    "🌿 اجعل لك وردًا من القرآن لا تتركه مهما انشغلت.",
    "🤲 يا رب، فرّج هم المهمومين ونفّس كرب المكروبين.",
    "💚 اللهم بارك لنا في أوقاتنا وأعمالنا وأهلينا.",
    "🌙 اللهم اختم يومنا برضاك ومغفرتك.",
    "☀️ اللهم افتح لنا أبواب رحمتك ورزقك وتوفيقك.",
    "🕊️ خير الناس أنفعهم للناس، فكن سببًا في الخير.",
    "✨ من جميل الذكر: لا إله إلا أنت سبحانك إني كنت من الظالمين.",
    "🤲 اللهم إنا نسألك الهدى والتقى والعفاف والغنى.",
    "🌸 الرفق زينة، واللين يجمع القلوب.",
    "📿 اللهم صل على محمد وعلى آل محمد.",
    "💛 لا تؤجل التوبة؛ فباب الله مفتوح.",
    "🌱 ازرع خيرًا ولو كان صغيرًا، فالله لا يضيع أجر المحسنين.",
    "🤲 اللهم أعنا على ذكرك وشكرك وحسن عبادتك.",
    "🕋 رضيت بالله ربًا، وبالإسلام دينًا، وبمحمد ﷺ نبيًا.",
    "🌿 اللهم اجعل القرآن ربيع قلوبنا ونور صدورنا.",
    "💚 الحمد لله الذي بنعمته تتم الصالحات.",
    "🕊️ سلامٌ على قلبٍ يطمئن بأن تدبير الله خير.",
    "🤲 اللهم اقضِ حوائجنا ويسر أمورنا واكتب لنا الخير.",
    "✨ سبحانك اللهم وبحمدك، أشهد أن لا إله إلا أنت، أستغفرك وأتوب إليك.",
    "🌸 تهادوا الدعاء؛ فالدعاء محبة لا تحتاج إلى موعد.",
    "📿 أكثروا من ذكر الله، ألا بذكر الله تطمئن القلوب.",
    "💛 أحسن إلى الناس كما تحب أن يحسن الله إليك.",
    "🤍 اللهم اجعل هذا اليوم بداية خير وفرح وبركة.",
]

def auto_publish_chats():
    # النشر القصير السابق يستمر في المجموعات فقط؛ القناة لها ملف azkar.txt ومجدول مستقل.
    with db_connect() as db:
        return [r[0] for r in db.execute("SELECT chat_id FROM auto_publish_chats WHERE chat_type IN ('group','supergroup')").fetchall()]

def auto_publish_once():
    if setting_get("auto_publish_enabled", AUTO_POST_ENABLED_DEFAULT) != "1":
        return
    try:
        with db_connect() as db:
            custom = [r[0] for r in db.execute("SELECT message FROM auto_publish_messages ORDER BY id DESC LIMIT 100").fetchall()]
            recent = {r[0] for r in db.execute("SELECT message FROM auto_publish_history ORDER BY id DESC LIMIT 8").fetchall()}
        pool = [item for item in (AUTO_POST_MESSAGES + custom) if item not in recent]
        if not pool:
            pool = AUTO_POST_MESSAGES + custom
        message = random.choice(pool)
        with db_connect() as db:
            db.execute("INSERT INTO auto_publish_history(message) VALUES(?)", (message,))
            db.execute("DELETE FROM auto_publish_history WHERE id NOT IN (SELECT id FROM auto_publish_history ORDER BY id DESC LIMIT 30)")
        for chat_id in auto_publish_chats():
            try:
                bot.send_message(chat_id, message, disable_web_page_preview=True)
            except Exception as exc:
                # التعامل مع Flood control دون إيقاف العامل
                retry_after = 0
                result_json = getattr(exc, "result_json", None) or {}
                if isinstance(result_json, dict):
                    retry_after = (result_json.get("parameters") or {}).get("retry_after", 0)
                if retry_after:
                    time.sleep(int(retry_after) + 1)
                    try:
                        bot.send_message(chat_id, message, disable_web_page_preview=True)
                    except Exception:
                        logging.exception("تعذر إعادة إرسال النشر التلقائي إلى %s", chat_id)
                elif getattr(exc, "error_code", None) == 403 or "forbidden" in str(exc).lower():
                    with db_connect() as db:
                        db.execute("DELETE FROM auto_publish_chats WHERE chat_id=?", (chat_id,))
                    logging.info("تم حذف وجهة نشر حجبت البوت أو أزالت صلاحياته: %s", chat_id)
                else:
                    logging.exception("فشل النشر التلقائي إلى %s", chat_id)
                time.sleep(0.15)
    except Exception:
        logging.exception("حدث خطأ في عامل النشر التلقائي")

def auto_publish_worker():
    while True:
        try:
            interval = int(setting_get("auto_publish_interval", str(INTERVAL_SECONDS)))
            interval = max(60, min(interval, 604800))
            auto_publish_once()
        except Exception:
            interval = INTERVAL_SECONDS
            logging.exception("تعذر تنفيذ دورة النشر التلقائي")
        time.sleep(interval)


# ============================================================
# النشر الدوري من ملف azkar.txt
# ============================================================
def _channel_post_state():
    try:
        order = json.loads(setting_get("azkar_publish_order", "[]"))
        cursor = int(setting_get("azkar_publish_cursor", "0"))
        if (not isinstance(order, list) or len(order) != len(CHANNEL_POSTS)
                or set(order) != set(range(len(CHANNEL_POSTS)))):
            raise ValueError("ترتيب المنشورات غير صالح")
        if cursor < 0 or cursor > len(order):
            cursor = 0
        return order, cursor
    except Exception:
        order = list(range(len(CHANNEL_POSTS)))
        random.shuffle(order)
        setting_set("azkar_publish_order", json.dumps(order))
        setting_set("azkar_publish_cursor", "0")
        return order, 0


def _split_channel_post(post):
    if len(post) <= 3500:
        return [post]
    # الملف الحالي يحتوي منشورات لا تتجاوز بضعة آلاف من الأحرف؛ نقسم عند أقرب سطر مناسب.
    cut = post.rfind("\n", 1500, 3500)
    if cut < 1500:
        cut = 3500
    first, second = post[:cut].strip(), post[cut:].strip()
    return [part for part in (first, second) if part]


def publish_next_channel_post(force=False):
    if not CHANNEL_POSTS:
        logging.error("لا توجد منشورات محملة من azkar.txt")
        return False
    if not force and setting_get("azkar_publish_enabled", "1") != "1":
        return False
    with CHANNEL_POST_LOCK:
        try:
            channel = setting_get("azkar_publish_channel", AZKAR_CHANNEL_DEFAULT).strip()
            if not channel:
                logging.error("لم يتم ضبط قناة النشر. استخدم /channel @username")
                return False
            order, cursor = _channel_post_state()
            if cursor >= len(order):
                order = list(range(len(CHANNEL_POSTS)))
                random.shuffle(order)
                previous_index = int(setting_get("azkar_last_post_index", "-1"))
                if len(order) > 1 and order[0] == previous_index:
                    order[0], order[1] = order[1], order[0]
                cursor = 0
                setting_set("azkar_publish_order", json.dumps(order))
                setting_set("azkar_publish_cursor", "0")
            post_index = order[cursor]
            post = CHANNEL_POSTS[post_index]
            for part in _split_channel_post(post):
                try:
                    bot.send_message(channel, part, disable_web_page_preview=True)
                except Exception as send_error:
                    result_json = getattr(send_error, "result_json", None) or {}
                    retry_after = 0
                    if isinstance(result_json, dict):
                        retry_after = (result_json.get("parameters") or {}).get("retry_after", 0)
                    if retry_after:
                        time.sleep(min(int(retry_after) + 1, 3600))
                        bot.send_message(channel, part, disable_web_page_preview=True)
                    else:
                        raise
                time.sleep(0.25)
            setting_set("azkar_publish_cursor", str(cursor + 1))
            setting_set("azkar_last_post_index", str(post_index))
            setting_set("azkar_last_publish_ts", str(time.time()))
            setting_set("azkar_retry_at", "0")
            logging.info("تم نشر المنشور %s/%s في %s", cursor + 1, len(order), channel)
            return True
        except Exception:
            logging.exception("فشل نشر منشور القناة؛ سيعاد المحاولة دون تخطي المنشور")
            setting_set("azkar_retry_at", str(time.time() + 60))
            return False


def channel_post_worker():
    while True:
        try:
            if setting_get("azkar_publish_enabled", "1") == "1":
                minutes = max(1, min(int(setting_get("azkar_publish_interval_minutes", "60")), 10080))
                last_sent = float(setting_get("azkar_last_publish_ts", "0") or 0)
                now = time.time()
                retry_at = float(setting_get("azkar_retry_at", "0") or 0)
                # أول منشور بعد مرور الفترة المحددة من بدء التشغيل.
                if last_sent <= 0:
                    setting_set("azkar_last_publish_ts", str(now))
                elif now >= retry_at and now - last_sent >= minutes * 60:
                    publish_next_channel_post()
        except Exception:
            logging.exception("خطأ في مجدول منشورات القناة")
        time.sleep(5)


# ============================================================
# تحدي العشرين مهمة - دعم لطيف دون لوم أو إحراج
# ============================================================
HABIT_TASKS = [
    "🕌 حافظ على الصلاة القادمة في وقتها.",
    "📖 اقرأ صفحة من القرآن أو استمع إليها.",
    "🌅 اقرأ أذكار الصباح أو المساء.",
    "🤲 استغفر الله بهدوء لبعض الوقت.",
    "💚 صلِّ على النبي ﷺ عدة مرات.",
    "💧 اشرب كوبًا من الماء.",
    "🚶 امشِ لمدة 10 دقائق إن أمكن.",
    "🧘 قم بتمدد خفيف لمدة 3 دقائق.",
    "🧹 رتّب مكتبك أو جزءًا صغيرًا من غرفتك.",
    "🏡 ساعد أحد أفراد أسرتك في مهمة بسيطة.",
    "📚 ذاكر أو راجع شيئًا لمدة 20 دقيقة.",
    "🧠 تعلّم معلومة أو مهارة جديدة.",
    "📘 اقرأ خمس صفحات من كتاب مفيد.",
    "📵 ابتعد عن الهاتف لمدة 20 دقيقة.",
    "👨‍👩‍👧 اجلس قليلًا مع أسرتك أو في مكان مشترك.",
    "🌿 اكتب ثلاثة أشياء جميلة تشكر الله عليها.",
    "✅ أنجز مهمة صغيرة كنت تؤجلها.",
    "☎️ تواصل مع صديق أو قريب تثق به.",
    "🌙 جهّز نفسك لنوم هادئ وفي وقت مناسب.",
    "📝 راجع يومك واكتب هدفًا بسيطًا للغد.",
]

URGE_ACTIONS = [
    "💧 اغسل وجهك بماء بارد معتدل واشرب كوب ماء.",
    "🕌 توضأ وصلِّ ركعتين إن كان الوقت مناسبًا.",
    "🚶 غيّر مكانك وامشِ خمس إلى عشر دقائق.",
    "🧘 خذ نفسًا هادئًا وبطيئًا، ثم قم بتمدد خفيف.",
    "📵 ضع الهاتف جانبًا وانتقل إلى مكان مشترك في البيت.",
    "📚 اشغل يديك بمهمة قصيرة: ترتيب، قراءة، أو مذاكرة.",
    "☎️ تحدث مع شخص تثق به أو اجلس بالقرب من أسرتك.",
]


def cairo_today():
    return datetime.now(ZoneInfo(TIMEZONE)).date().isoformat()


def habit_get_completed(user_id, day=None):
    day = day or cairo_today()
    with db_connect() as db:
        db.execute("INSERT OR IGNORE INTO habit_daily(user_id, day, completed_json) VALUES(?,?, '[]')", (user_id, day))
        row = db.execute("SELECT completed_json FROM habit_daily WHERE user_id=? AND day=?", (user_id, day)).fetchone()
    try:
        return set(int(x) for x in json.loads(row[0]))
    except Exception:
        return set()


def habit_progress_text(user_id):
    day = cairo_today()
    completed = habit_get_completed(user_id, day)
    count = len(completed)
    bar = "🟩" * count + "⬜" * (20 - count)
    lines = [f"{'☑️' if i in completed else '▫️'} {task}" for i, task in enumerate(HABIT_TASKS)]
    return (
        f"🎯 تحدي اليوم | {day}\n\n"
        f"📊 تقدمك: {count}/20\n{bar}\n\n" + "\n".join(lines) +
        "\n\n🌱 خذها خطوة خطوة، وكل إنجاز صغير يستحق التقدير."
    )


def habit_progress_keyboard(user_id):
    completed = habit_get_completed(user_id)
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    buttons = []
    for i in range(20):
        label = f"☑️ تمت {i+1}" if i in completed else f"✅ خلصت {i+1}"
        callback = "habit:noop" if i in completed else f"habit:done:{i}"
        buttons.append(types.InlineKeyboardButton(label, callback_data=callback))
    for i in range(0, len(buttons), 2):
        keyboard.row(*buttons[i:i+2])
    keyboard.row(types.InlineKeyboardButton("🆘 حسيت برغبة", callback_data="habit:urge"),
                 types.InlineKeyboardButton("📊 إحصائياتي", callback_data="habit:stats"))
    keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
    return keyboard


def habit_mark_task(user_id, task_index):
    day = cairo_today()
    if task_index < 0 or task_index >= len(HABIT_TASKS):
        return len(habit_get_completed(user_id, day)), False, False
    just_finished = False
    with db_connect() as db:
        db.execute("INSERT OR IGNORE INTO habit_daily(user_id, day, completed_json) VALUES(?,?, '[]')", (user_id, day))
        row = db.execute("SELECT completed_json FROM habit_daily WHERE user_id=? AND day=?", (user_id, day)).fetchone()
        try:
            completed = set(int(x) for x in json.loads(row[0]))
        except Exception:
            completed = set()
        if task_index not in completed:
            completed.add(task_index)
            db.execute("UPDATE habit_daily SET completed_json=? WHERE user_id=? AND day=?",
                       (json.dumps(sorted(completed)), user_id, day))
            db.execute("INSERT OR IGNORE INTO habit_stats(user_id) VALUES(?)", (user_id,))
            db.execute("UPDATE habit_stats SET total_tasks=total_tasks+1 WHERE user_id=?", (user_id,))
            if len(completed) == 20:
                stats = db.execute("SELECT current_streak,longest_streak,last_completed_day FROM habit_stats WHERE user_id=?", (user_id,)).fetchone()
                if stats["last_completed_day"] != day:
                    yesterday = (datetime.now(ZoneInfo(TIMEZONE)).date() - timedelta(days=1)).isoformat()
                    streak = int(stats["current_streak"] or 0) + 1 if stats["last_completed_day"] == yesterday else 1
                    longest = max(int(stats["longest_streak"] or 0), streak)
                    db.execute("UPDATE habit_stats SET current_streak=?,longest_streak=?,last_completed_day=? WHERE user_id=?",
                               (streak, longest, day, user_id))
                    just_finished = True
        stats_row = db.execute("SELECT last_completed_day FROM habit_stats WHERE user_id=?", (user_id,)).fetchone()
        all_done = len(completed) == 20
        return len(completed), just_finished, all_done


def habit_stats_text(user_id):
    today = datetime.now(ZoneInfo(TIMEZONE)).date()
    with db_connect() as db:
        row = db.execute("SELECT current_streak,longest_streak,total_tasks,last_completed_day FROM habit_stats WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return "📊 إحصائياتك\n\n🔥 الأيام المتتالية: 0\n🏆 أطول فترة: 0 يوم\n✅ إجمالي المهام: 0\n\nابدأ تحدي اليوم، وكل خطوة تُحسب لك."
    last = row["last_completed_day"] or ""
    valid = {today.isoformat(), (today - timedelta(days=1)).isoformat()}
    current = int(row["current_streak"] or 0) if last in valid else 0
    return ("📊 إحصائياتك\n\n"
            f"🔥 الأيام المتتالية: {current}\n"
            f"🏆 أطول فترة: {int(row['longest_streak'] or 0)} يوم\n"
            f"✅ إجمالي المهام المنجزة: {int(row['total_tasks'] or 0)}\n\n"
            "استمر بهدوء، ولو تعثرت تقدر تبدأ من جديد دون لوم.")


def habit_admin_stats_text():
    with db_connect() as db:
        users = db.execute("SELECT COUNT(*) FROM habit_stats").fetchone()[0]
        tasks = db.execute("SELECT COALESCE(SUM(total_tasks),0) FROM habit_stats").fetchone()[0]
        rows = db.execute("SELECT completed_json FROM habit_daily").fetchall()
    completed_days = 0
    for row in rows:
        try:
            if len(json.loads(row[0])) >= 20:
                completed_days += 1
        except Exception:
            pass
    return ("📊 إحصائيات تحدي العشرين (عامة فقط)\n\n"
            f"👥 عدد المشاركين: {users}\n"
            f"✅ إجمالي المهام المنجزة: {tasks}\n"
            f"🏁 الأيام المكتملة بالكامل: {completed_days}\n\n"
            "لا يتم عرض بيانات أو تفاصيل أي مستخدم.")


def maintenance_notify_waiters():
    with db_connect() as db:
        ids = [r[0] for r in db.execute("SELECT user_id FROM maintenance_waiters").fetchall()]
        db.execute("DELETE FROM maintenance_waiters")
    for uid in ids:
        try:
            bot.send_message(uid, "رجع البوت للعمل ✅")
        except Exception:
            logging.exception("تعذر إخطار مستخدم بعودة البوت: %s", uid)


def get_language(user_id):
    user = get_user(user_id)
    return (user["language"] if user and user["language"] in ("ar", "en") else "ar")


def set_language(user_id, language):
    if language in ("ar", "en"):
        with db_connect() as db:
            db.execute("UPDATE users SET language=? WHERE user_id=?", (language, user_id))


TRANSLATION_LANGUAGES = {
    "ar": "العربية 🇸🇦", "en": "English 🇬🇧", "fr": "Français 🇫🇷",
    "tr": "Türkçe 🇹🇷", "es": "Español 🇪🇸", "it": "Italiano 🇮🇹",
    "de": "Deutsch 🇩🇪", "pt": "Português 🇵🇹", "ru": "Русский 🇷🇺",
    "hi": "हिन्दी 🇮🇳", "ja": "日本語 🇯🇵", "ko": "한국어 🇰🇷"
}


def translate_text(text, target_language):
    response = requests.get(
        "https://api.mymemory.translated.net/get",
        params={"q": text, "langpair": f"autodetect|{target_language}"},
        headers=HTTP_HEADERS, timeout=25
    )
    response.raise_for_status()
    payload = response.json()
    translated = payload.get("responseData", {}).get("translatedText")
    if not translated:
        raise ValueError("Translation service returned no text")
    return html.unescape(translated)


def save_user(user):
    now = datetime.now(ZoneInfo(TIMEZONE)).strftime("%Y-%m-%d %H:%M:%S")
    with db_connect() as db:
        db.execute("""
            INSERT INTO users(user_id, id, first_name, username, joined_at, last_seen, last_active)
            VALUES(?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                id=excluded.id,
                first_name=excluded.first_name,
                username=excluded.username,
                last_seen=excluded.last_seen,
                last_active=excluded.last_active
        """, (user.id, user.id, user.first_name or "", user.username or "", now, now, now))


def managed_admin_ids():
    try:
        values = json.loads(setting_get("admins", "[]"))
        return {int(value) for value in values}
    except Exception:
        return set()

def is_admin(user_id):
    uid = int(user_id)
    return (OWNER_ID != 0 and uid == int(OWNER_ID)) or uid in managed_admin_ids()

def is_owner(user_id):
    return OWNER_ID != 0 and int(user_id) == int(OWNER_ID)


def admin_stats():
    with db_connect() as db:
        total = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        today = datetime.now(ZoneInfo(TIMEZONE)).strftime("%Y-%m-%d")
        new_today = db.execute(
            "SELECT COUNT(*) FROM users WHERE substr(joined_at, 1, 10)=?", (today,)
        ).fetchone()[0]
        active_today = db.execute(
            "SELECT COUNT(*) FROM users WHERE substr(last_seen, 1, 10)=?", (today,)
        ).fetchone()[0]
    return total, new_today, active_today


def admin_users(page=0):
    with db_connect() as db:
        return db.execute(
            "SELECT * FROM users ORDER BY last_seen DESC LIMIT ? OFFSET ?",
            (PAGE_SIZE, page * PAGE_SIZE)
        ).fetchall()


def admin_user_count():
    with db_connect() as db:
        return db.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def get_user(user_id):
    with db_connect() as db:
        return db.execute(
            "SELECT * FROM users WHERE user_id=?", (user_id,)
        ).fetchone()


def set_reminders(user_id, enabled):
    with db_connect() as db:
        db.execute(
            "UPDATE users SET reminders=? WHERE user_id=?",
            (1 if enabled else 0, user_id)
        )


def reminder_users():
    with db_connect() as db:
        return db.execute(
            "SELECT * FROM users WHERE reminders=1"
        ).fetchall()


def mark_sent(user_id, kind, day):
    column = "last_morning" if kind == "morning" else "last_evening"
    with db_connect() as db:
        db.execute(
            f"UPDATE users SET {column}=? WHERE user_id=?",
            (day, user_id)
        )


def favorite_exists(user_id, category_id, item_id):
    with db_connect() as db:
        row = db.execute("""
            SELECT 1 FROM favorites
            WHERE user_id=? AND category_id=? AND item_id=?
        """, (user_id, category_id, item_id)).fetchone()
        return bool(row)


def toggle_favorite(user_id, category_id, item_id):
    if favorite_exists(user_id, category_id, item_id):
        with db_connect() as db:
            db.execute("""
                DELETE FROM favorites
                WHERE user_id=? AND category_id=? AND item_id=?
            """, (user_id, category_id, item_id))
        return False

    with db_connect() as db:
        db.execute(
            "INSERT OR IGNORE INTO favorites VALUES(?, ?, ?)",
            (user_id, category_id, item_id)
        )
    return True


def list_favorites(user_id):
    with db_connect() as db:
        return db.execute("""
            SELECT category_id, item_id FROM favorites
            WHERE user_id=? ORDER BY category_id, item_id
        """, (user_id,)).fetchall()


# 6) أدوات مساعدة للبيانات
def find_category(category_id):
    for category in CATEGORIES:
        if int(category.get("id", -1)) == int(category_id):
            return category
    return None


def find_item(category_id, item_id):
    category = find_category(category_id)
    if not category:
        return None, None
    for item in category.get("array", []):
        if int(item.get("id", -1)) == int(item_id):
            return category, item
    return category, None


def clean_text(value, limit=3500):
    value = str(value or "").strip()
    if len(value) > limit:
        value = value[:limit] + "\n\n… تم اختصار النص."
    return value or "لا يوجد نص متاح لهذا الذكر."


def audio_url(path):
    if not path:
        return None
    if str(path).startswith(("http://", "https://")):
        return path
    return AUDIO_BASE_URL.rstrip("/") + "/" + str(path).lstrip("/")


# 7) تصميم لوحات الأزرار
def home_keyboard(user_id=None):
    language = get_language(user_id) if user_id is not None else "ar"
    if language == "en":
        labels = ["📚 Hisn al-Muslim", "☀️ Morning Azkar", "🌙 Evening Azkar",
                  "🔎 Search Azkar", "❤️ Favorites", "🔔 Daily Reminders",
                  "📿 Digital Tasbeeh", "📖 Holy Quran", "🌐 Automatic Translation",
                  "🌍 Change Bot Language", "🕌 أذان ومواقيت الصلاة", "📚 Quran Khatmah",
                  "🕌 Qibla Direction", "✨ Allah's Names", "📜 Prophets' Stories",
                  "🧠 Islamic Quiz", "🤖 AI", "💬 English chat"]
    else:
        labels = ["📚 كتاب حصن المسلم", "☀️ أذكار الصباح", "🌙 أذكار المساء",
                  "🔎 البحث عن ذكر", "❤️ المفضلة", "🔔 التذكير اليومي",
                  "📿 السبحة الإلكترونية المطوّرة", "📖 القرآن الكريم",
                  "🌐 الترجمة التلقائية", "🌍 تغيير لغة البوت", "🕌 أذان ومواقيت الصلاة",
                  "📚 ختمة القرآن", "🕌 اتجاه القبلة", "✨ أسماء الله الحسنى",
                  "📜 قصص الأنبياء", "🧠 مسابقة دينية", "🤖 AI", "💬 English chat"]
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    callbacks = ["cats:0", "quick:morning", "quick:evening", "search", "favorites:0",
                 "reminders", "tb:menu", "quran:home", "translate:home", "language:home",
                 "prayer:home", "feature:khatma", "feature:qibla", "feature:names",
                 "feature:stories", "feature:quiz", "ai:home", "english:home"]
    for i in range(0, len(callbacks), 2):
        keyboard.row(*[types.InlineKeyboardButton(labels[j], callback_data=callbacks[j])
                       for j in range(i, min(i+2, len(callbacks)))])
    keyboard.row(types.InlineKeyboardButton("🎯 تحدي اليوم", callback_data="habit:today"),
                 types.InlineKeyboardButton("🆘 حسيت برغبة", callback_data="habit:urge"))
    keyboard.add(types.InlineKeyboardButton("📊 إحصائياتي", callback_data="habit:stats"))
    keyboard.add(types.InlineKeyboardButton("🌙 المزيد من خدمات سكينة", callback_data="sx:menu"))
    keyboard.add(types.InlineKeyboardButton("❤️ التبرع لمستشفى 57357", url="https://www.57357.org/ar/donate"))
    keyboard.add(types.InlineKeyboardButton("🇵🇸 التبرع لغزة", url="https://arab.org/portal/palestine/where-to-donate/"))
    keyboard.add(types.InlineKeyboardButton("👨‍💻 المطور | إذا وجدت أخطاء أرسلها الآن وفورًا", url="https://t.me/elite_fx_editor"))
    if user_id is not None and is_admin(user_id):
        keyboard.add(types.InlineKeyboardButton("🛠 لوحة تحكم الأدمن", callback_data="adm:home"))
    return keyboard


def admin_keyboard():
    return admin_panel_keyboard()


def categories_keyboard(page):
    keyboard = types.InlineKeyboardMarkup(row_width=1)
    start = page * PAGE_SIZE
    current = CATEGORIES[start:start + PAGE_SIZE]

    for category in current:
        title = str(category.get("category", "قسم"))[:55]
        keyboard.add(types.InlineKeyboardButton(
            "📖 " + title,
            callback_data=f"cat:{category.get('id', 0)}:0"
        ))

    navigation = []
    if page > 0:
        navigation.append(types.InlineKeyboardButton(
            "⬅️ السابق", callback_data=f"cats:{page-1}"
        ))
    if start + PAGE_SIZE < len(CATEGORIES):
        navigation.append(types.InlineKeyboardButton(
            "التالي ➡️", callback_data=f"cats:{page+1}"
        ))
    if navigation:
        keyboard.row(*navigation)

    keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
    return keyboard


def items_keyboard(category_id, page=0):
    category = find_category(category_id)
    keyboard = types.InlineKeyboardMarkup(row_width=1)
    if not category:
        return keyboard

    items = category.get("array", [])
    start = page * PAGE_SIZE

    for item in items[start:start + PAGE_SIZE]:
        item_id = item.get("id", 0)
        preview = clean_text(item.get("text", "ذكر"), 42).replace("\n", " ")
        keyboard.add(types.InlineKeyboardButton(
            f"ذكر {item_id}: {preview}",
            callback_data=f"item:{category_id}:{item_id}"
        ))

    navigation = []
    if page > 0:
        navigation.append(types.InlineKeyboardButton(
            "⬅️ السابق", callback_data=f"cat:{category_id}:{page-1}"
        ))
    if start + PAGE_SIZE < len(items):
        navigation.append(types.InlineKeyboardButton(
            "التالي ➡️", callback_data=f"cat:{category_id}:{page+1}"
        ))
    if navigation:
        keyboard.row(*navigation)

    keyboard.add(types.InlineKeyboardButton("⬅️ فهرس الكتاب", callback_data="cats:0"))
    keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
    return keyboard


def one_item_keyboard(user_id, category_id, item_id):
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    saved = favorite_exists(user_id, category_id, item_id)
    keyboard.row(
        types.InlineKeyboardButton(
            "🔊 تشغيل الصوت",
            callback_data=f"audio:{category_id}:{item_id}"
        ),
        types.InlineKeyboardButton(
            "💔 إزالة من المفضلة" if saved else "❤️ أضف للمفضلة",
            callback_data=f"fav:{category_id}:{item_id}"
        )
    )
    keyboard.row(
        types.InlineKeyboardButton(
            "📖 العودة للقسم", callback_data=f"cat:{category_id}:0"
        ),
        types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home")
    )
    return keyboard


DHIKR_PRESETS = [
    ("subhan", "سُبْحَانَ اللهِ", 33),
    ("hamd", "الْحَمْدُ للهِ", 33),
    ("akbar", "اللهُ أَكْبَر", 33),
    ("tahlil", "لا إلهَ إلاَّ اللَّه", 33),
    ("hawqala", "لَا حَوْلَ وَلَا قُوَّةَ إِلَّا بِاللهِ", 100),
    ("istighfar", "أَسْتَغْفِرُ اللهَ", 100),
    ("salawat", "اللَّهُمَّ صَلِّ عَلَى مُحَمَّدٍ", 100),
    ("hasbuna", "حَسْبُنَا اللهُ وَنِعْمَ الْوَكِيلُ", 100),
    ("yunus", "لَا إِلَهَ إِلَّا أَنْتَ سُبْحَانَكَ إِنِّي كُنْتُ مِنَ الظَّالِمِينَ", 100),
    ("great", "سُبْحَانَ اللَّهِ وَبِحَمْدِهِ، سُبْحَانَ اللَّهِ الْعَظِيمِ", 100),
    ("tahlil100", "لا إلهَ إلاَّ اللَّه وحْدهُ لاَ شَرِيكَ لهُ، لَهُ المُلْكُ، ولَهُ الحمْدُ، وَهُو عَلَى كُلِّ شَيءٍ قَدِيرٌ", 10),
]

def today_key():
    return datetime.now(ZoneInfo(TIMEZONE)).strftime("%Y-%m-%d")

def get_dhikr_title(user_id, dhikr_id):
    for key, title, _goal in DHIKR_PRESETS:
        if key == dhikr_id:
            return title
    with db_connect() as db:
        row = db.execute("SELECT title FROM custom_dhikr WHERE user_id=? AND dhikr_id=?",
                         (user_id, dhikr_id)).fetchone()
    return row["title"] if row else "ذكر مخصص"

def get_tasbeeh_state(user_id, dhikr_id):
    today = today_key()
    with db_connect() as db:
        row = db.execute("SELECT * FROM tasbeeh_counters WHERE user_id=? AND dhikr_id=?",
                         (user_id, dhikr_id)).fetchone()
        if row is None:
            default_goal = next((g for k, _t, g in DHIKR_PRESETS if k == dhikr_id), 100)
            db.execute("INSERT INTO tasbeeh_counters(user_id,dhikr_id,goal,daily_date) VALUES(?,?,?,?)",
                       (user_id, dhikr_id, default_goal, today))
            row = db.execute("SELECT * FROM tasbeeh_counters WHERE user_id=? AND dhikr_id=?",
                             (user_id, dhikr_id)).fetchone()
        elif row["daily_date"] != today:
            db.execute("UPDATE tasbeeh_counters SET daily_count=0,daily_date=? WHERE user_id=? AND dhikr_id=?",
                       (today, user_id, dhikr_id))
            row = db.execute("SELECT * FROM tasbeeh_counters WHERE user_id=? AND dhikr_id=?",
                             (user_id, dhikr_id)).fetchone()
        return dict(row)

def tasbeeh_menu_keyboard(user_id):
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    buttons = [types.InlineKeyboardButton(title[:28], callback_data=f"tb:open:{key}")
               for key, title, _goal in DHIKR_PRESETS]
    for i in range(0, len(buttons), 2):
        keyboard.row(*buttons[i:i+2])
    with db_connect() as db:
        custom = db.execute("SELECT dhikr_id,title FROM custom_dhikr WHERE user_id=? ORDER BY rowid DESC",
                            (user_id,)).fetchall()
    for row in custom:
        keyboard.add(types.InlineKeyboardButton("✍️ " + row["title"][:35],
                                                callback_data=f"tb:open:{row['dhikr_id']}"))
    keyboard.row(types.InlineKeyboardButton("➕ إضافة ذكر خاص", callback_data="tb:addcustom"),
                 types.InlineKeyboardButton("📊 إحصائياتي", callback_data="tb:stats"))
    keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
    return keyboard

def tasbeeh_counter_keyboard(dhikr_id, state):
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    keyboard.add(types.InlineKeyboardButton("➕ تسبيحة واحدة", callback_data=f"tb:add:{dhikr_id}"))
    keyboard.row(types.InlineKeyboardButton("↩️ تراجع", callback_data=f"tb:undo:{dhikr_id}"),
                 types.InlineKeyboardButton("🎯 تغيير الهدف", callback_data=f"tb:goals:{dhikr_id}"))
    keyboard.row(types.InlineKeyboardButton("🔄 تصفير العداد", callback_data=f"tb:reset:{dhikr_id}"),
                 types.InlineKeyboardButton("📊 الإحصائيات", callback_data="tb:stats"))
    keyboard.add(types.InlineKeyboardButton("📿 اختيار ذكر آخر", callback_data="tb:menu"))
    keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
    return keyboard

def tasbeeh_screen(chat_id, message_id, user_id, dhikr_id, answer_callback=None):
    state = get_tasbeeh_state(user_id, dhikr_id)
    title = get_dhikr_title(user_id, dhikr_id)
    goal = max(1, int(state["goal"]))
    progress = min(100, int((state["count"] / goal) * 100))
    filled = min(10, int(progress / 10))
    bar = "🟩" * filled + "⬜" * (10 - filled)
    text = (
        "📿 السبحة الإلكترونية المطوّرة\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"🕋 الذكر الحالي: {html.escape(title)}\n\n"
        f"<b>{state['count']}</b> / {goal}\n"
        f"{bar} {progress}%\n\n"
        f"📅 تسبيحات اليوم: {state['daily_count']}\n"
        f"🏆 إجمالي التسبيحات: {state['lifetime_count']}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "اضغط على زر (تسبيحة واحدة) بعد كل ذكر."
    )
    try:
        bot.edit_message_text(text, chat_id, message_id, reply_markup=tasbeeh_counter_keyboard(dhikr_id, state),
                              parse_mode="HTML")
    except Exception:
        bot.send_message(chat_id, text, reply_markup=tasbeeh_counter_keyboard(dhikr_id, state),
                         parse_mode="HTML")
    if answer_callback:
        bot.answer_callback_query(answer_callback)

def add_tasbeeh(user_id, dhikr_id, delta):
    state = get_tasbeeh_state(user_id, dhikr_id)
    today = today_key()
    now = datetime.now(ZoneInfo(TIMEZONE)).strftime("%Y-%m-%d %H:%M:%S")
    with db_connect() as db:
        row = db.execute("SELECT count,daily_count,lifetime_count FROM tasbeeh_counters WHERE user_id=? AND dhikr_id=?",
                         (user_id, dhikr_id)).fetchone()
        if delta > 0:
            db.execute("UPDATE tasbeeh_counters SET count=count+1,daily_count=daily_count+1,lifetime_count=lifetime_count+1,updated_at=? WHERE user_id=? AND dhikr_id=?",
                       (now, user_id, dhikr_id))
            db.execute("INSERT INTO tasbeeh_history(user_id,dhikr_id,day,amount) VALUES(?,?,?,1) ON CONFLICT(user_id,dhikr_id,day) DO UPDATE SET amount=amount+1",
                       (user_id, dhikr_id, today))
        elif row and row["count"] > 0:
            db.execute("UPDATE tasbeeh_counters SET count=MAX(0,count-1),daily_count=MAX(0,daily_count-1),lifetime_count=MAX(0,lifetime_count-1),updated_at=? WHERE user_id=? AND dhikr_id=?",
                       (now, user_id, dhikr_id))
            db.execute("UPDATE tasbeeh_history SET amount=MAX(0,amount-1) WHERE user_id=? AND dhikr_id=? AND day=?",
                       (user_id, dhikr_id, today))

def tasbeeh_stats_text(user_id):
    today = today_key()
    month = today[:7]
    with db_connect() as db:
        daily = db.execute("SELECT COALESCE(SUM(amount),0) FROM tasbeeh_history WHERE user_id=? AND day=?",
                           (user_id, today)).fetchone()[0]
        monthly = db.execute("SELECT COALESCE(SUM(amount),0) FROM tasbeeh_history WHERE user_id=? AND substr(day,1,7)=?",
                             (user_id, month)).fetchone()[0]
        weekly = db.execute("SELECT COALESCE(SUM(amount),0) FROM tasbeeh_history WHERE user_id=? AND day>=date(?, '-6 day')",
                            (user_id, today)).fetchone()[0]
        lifetime = db.execute("SELECT COALESCE(SUM(lifetime_count),0) FROM tasbeeh_counters WHERE user_id=?",
                              (user_id,)).fetchone()[0]
        top = db.execute("SELECT dhikr_id,SUM(amount) AS total FROM tasbeeh_history WHERE user_id=? GROUP BY dhikr_id ORDER BY total DESC LIMIT 5",
                         (user_id,)).fetchall()
        active_days = {r[0] for r in db.execute("SELECT DISTINCT day FROM tasbeeh_history WHERE user_id=? AND amount>0", (user_id,)).fetchall()}
    streak = 0
    from datetime import timedelta
    day_cursor = datetime.now(ZoneInfo(TIMEZONE)).date()
    while day_cursor.strftime("%Y-%m-%d") in active_days:
        streak += 1
        day_cursor -= timedelta(days=1)
    badge = "🥉 بداية طيبة" if lifetime >= 33 else "🌱 ابدأ وردك اليوم"
    if lifetime >= 1000:
        badge = "🏅 ذاكر مجتهد"
    if lifetime >= 10000:
        badge = "👑 همة عالية"
    lines = ["📊 إحصائيات السبحة", "━━━━━━━━━━━━━━━━━━",
             f"📅 اليوم: {daily}", f"📆 آخر 7 أيام: {weekly}", f"🗓 هذا الشهر: {monthly}", f"🏆 الإجمالي: {lifetime}",
             f"🔥 أيام المواظبة المتتالية: {streak}", f"🎖 شارتك: {badge}", "", "⭐ أكثر الأذكار تكرارًا:"]
    for row in top:
        lines.append(f"• {get_dhikr_title(user_id, row['dhikr_id'])[:45]}: {row['total']}")
    if not top:
        lines.append("لا توجد تسبيحات مسجلة بعد.")
    return "\n".join(lines)


# 8) إرسال الذكر بشكل واضح ومريح للقراءة
def send_item(chat_id, category_id, item_id, user_id=None, edit_message_id=None):
    category, item = find_item(category_id, item_id)
    if not category or not item:
        return

    count = item.get("count", 1)
    text = (
        f"📖 {category.get('category', 'حصن المسلم')}\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"{clean_text(item.get('text'))}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🔢 عدد مرات التكرار: {count}"
    )

    reference = item.get("reference") or item.get("source")
    if reference:
        text += "\n\n📚 المصدر:\n" + clean_text(reference, 500)

    keyboard = one_item_keyboard(user_id or chat_id, category_id, item_id)

    if edit_message_id:
        try:
            bot.edit_message_text(
                text, chat_id, edit_message_id, reply_markup=keyboard
            )
            return
        except Exception:
            pass

    bot.send_message(chat_id, text, reply_markup=keyboard)


# 9) البحث في جميع الأذكار
def perform_search(chat_id, query):
    query = query.strip().casefold()
    if not query:
        bot.send_message(chat_id, "اكتب كلمة للبحث عنها.")
        return

    results = []
    for category in CATEGORIES:
        for item in category.get("array", []):
            if query in str(item.get("text", "")).casefold():
                results.append((category, item))
                if len(results) >= 20:
                    break
        if len(results) >= 20:
            break

    if not results:
        bot.send_message(chat_id, "لم أجد نتائج. جرّب كلمة أخرى.")
        return

    keyboard = types.InlineKeyboardMarkup(row_width=1)
    for category, item in results:
        label = f"{category.get('category', 'قسم')} - ذكر {item.get('id')}"
        keyboard.add(types.InlineKeyboardButton(
            label[:60],
            callback_data=f"item:{category.get('id')}:{item.get('id')}"
        ))
    bot.send_message(
        chat_id, f"🔎 نتائج البحث عن: {query}", reply_markup=keyboard
    )


# 10) الصوت وإرساله داخل تيليجرام
def send_audio(chat_id, category_id, item_id, callback_id):
    category, item = find_item(category_id, item_id)
    if not category or not item:
        bot.answer_callback_query(callback_id, "الذكر غير موجود.")
        return

    path = item.get("audio") or category.get("audio")
    url = audio_url(path)

    if not url:
        bot.answer_callback_query(callback_id, "لا يوجد تسجيل منفصل لهذا الذكر.")
        bot.send_message(
            chat_id,
            "🔊 لا يتوفر رابط صوتي لهذا الذكر في مصدر البيانات.\n"
            "يمكنك الرجوع إلى موقع حصن المسلم:\n" + OFFICIAL_SITE
        )
        return

    bot.answer_callback_query(callback_id, "جارٍ تحميل التسجيل...")
    try:
        response = requests.get(url, headers=HTTP_HEADERS, timeout=50)
        response.raise_for_status()
        audio_file = io.BytesIO(response.content)
        audio_file.name = f"azkar_{category_id}_{item_id}.mp3"
        bot.send_audio(
            chat_id,
            audio_file,
            caption=f"🔊 {category.get('category', 'حصن المسلم')} - ذكر {item_id}"
        )
    except Exception as error:
        logging.exception("Audio sending failed: %s", error)
        bot.send_message(
            chat_id,
            "تعذر إرسال التسجيل الصوتي الآن. جرّب لاحقًا.\n"
            f"رابط الملف: {url}"
        )


# 10.5) قسم القرآن الكريم - قراءة واستماع داخل البوت دون أزرار مواقع

def surah_api_get(path):
    """قراءة بيانات القرآن من واجهة Surah.pk."""
    response = requests.get(
        f"{SURAH_API}/{path.lstrip('/')}",
        headers=HTTP_HEADERS,
        timeout=25,
    )
    response.raise_for_status()
    return response.json()


def alfurqan_get(path):
    response = requests.get(f"{ALFURQAN_API}/{path.lstrip('/')}",
                            headers=HTTP_HEADERS, timeout=25)
    response.raise_for_status()
    return response.json()


def quran_chapters():
    """فهرس السور من Surah.pk، مع توحيد أسماء الحقول لباقي البوت."""
    data = surah_api_get("surahs.json")
    if not isinstance(data, list):
        raise ValueError("قائمة السور غير صالحة")
    return [{
        "id": int(item["number"]),
        "name_arabic": item.get("name_ar") or item.get("name") or f"سورة {item['number']}",
        "verses_count": int(item.get("ayahs_count", 0) or 0),
    } for item in data]

def quran_reciters():
    data = alfurqan_get("reciters")
    return data.get("reciters", [])


def mp3quran_get(endpoint, params=None):
    response = requests.get(
        f"{MP3QURAN_API}/{endpoint.lstrip('/')}",
        params=params or {"language": "ar"},
        headers=HTTP_HEADERS,
        timeout=25,
    )
    response.raise_for_status()
    return response.json()


def mp3quran_surahs():
    payload = mp3quran_get("suwar", {"language": "ar"})
    return payload.get("suwar", [])


def mp3quran_reciters_for_surah(surah_id):
    # قسم سماع قرآن 2 مخصص للقارئ ياسر الدوسري (معرف القارئ 92).
    # هذا هو نفس مسار API الذي حدده المستخدم.
    payload = mp3quran_get("reciters", {"language": "ar", "reciter": 92})
    result = []
    for reciter in payload.get("reciters", []):
        for moshaf in reciter.get("moshaf", []):
            available = str(moshaf.get("surah_list", ""))
            if available and str(int(surah_id)) not in [x.strip() for x in available.split(",") if x.strip()]:
                continue
            if moshaf.get("server"):
                result.append({
                    "reciter_id": reciter.get("id"),
                    "reciter_name": reciter.get("name", "ياسر الدوسري"),
                    "moshaf_id": moshaf.get("id"),
                    "moshaf_name": moshaf.get("name", "رواية"),
                    "server": moshaf.get("server"),
                })
    return result


def mp3quran_surah_url(surah_id, reciter_id, moshaf_id):
    payload = mp3quran_get("reciters", {"language": "ar", "reciter": int(reciter_id)})
    for reciter in payload.get("reciters", []):
        for moshaf in reciter.get("moshaf", []):
            if str(moshaf.get("id")) == str(moshaf_id):
                server = str(moshaf.get("server", "")).rstrip("/") + "/"
                available = str(moshaf.get("surah_list", ""))
                if available and str(int(surah_id)) not in [x.strip() for x in available.split(",") if x.strip()]:
                    raise ValueError("هذه السورة غير متاحة لهذا القارئ")
                if not server.startswith("https://"):
                    raise ValueError("رابط التسجيل غير صالح")
                return server + f"{int(surah_id):03d}.mp3"
    raise ValueError("لم يتم العثور على التسجيل المطلوب")


def quran_home_keyboard():
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    keyboard.add(
        types.InlineKeyboardButton("📖 قراءة القرآن", callback_data="quran:readlist:0"),
        types.InlineKeyboardButton("🎧 الاستماع للآيات", callback_data="quran:listenlist:0"),
    )
    keyboard.add(types.InlineKeyboardButton("🎼 سماع سورة كاملة", callback_data="quran:fullsurah:list:0"))
    keyboard.add(types.InlineKeyboardButton("🎼 سماع قرآن 2 | سورة كاملة", callback_data="quran2:surahs:0"))
    keyboard.add(types.InlineKeyboardButton("🎙 جرّب صوتك في القرآن", callback_data="quran:voice"))
    keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
    return keyboard


def quran_chapters_keyboard(mode, page=0):
    chapters = quran_chapters()
    page_size = 12
    start = page * page_size
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    for chapter in chapters[start:start + page_size]:
        cid = int(chapter["id"])
        name = chapter.get("name_arabic") or f"سورة {cid}"
        keyboard.add(types.InlineKeyboardButton(
            f"{cid}. {name}"[:60], callback_data=f"quran:{mode}:{cid}:0"
        ))
    nav = []
    if page > 0:
        nav.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"quran:{mode}list:{page-1}"))
    if start + page_size < len(chapters):
        nav.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"quran:{mode}list:{page+1}"))
    if nav:
        keyboard.row(*nav)
    keyboard.add(types.InlineKeyboardButton("🔙 القرآن الكريم", callback_data="quran:home"))
    return keyboard


def quran_reciters_keyboard(chapter_id, page=0):
    reciters = quran_reciters()
    page_size = QURAN_RECITERS_PAGE_SIZE
    start = page * page_size
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    for reciter in reciters[start:start + page_size]:
        reciter_id = str(reciter.get("id", "")).strip()
        reciter_name = reciter.get("arabicName") or reciter.get("name") or reciter_id
        if reciter_id:
            keyboard.add(types.InlineKeyboardButton(
                reciter_name[:60], callback_data=f"quran:play:{chapter_id}:{reciter_id}:1"
            ))
    nav = []
    if page > 0:
        nav.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"quran:reciters:{chapter_id}:{page-1}"))
    if start + page_size < len(reciters):
        nav.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"quran:reciters:{chapter_id}:{page+1}"))
    if nav:
        keyboard.row(*nav)
    keyboard.add(types.InlineKeyboardButton("🔙 اختيار السورة", callback_data="quran:listenlist:0"))
    return keyboard


def quran_read_page(chapter_id, page=0):
    """يجلب السورة من Surah.pk ثم يعرض 7 آيات في كل صفحة."""
    payload = surah_api_get(f"surahs/{int(chapter_id)}.json")
    ayahs = payload.get("ayahs", [])
    page_size = 7
    total_pages = max(1, (len(ayahs) + page_size - 1) // page_size)
    page = max(0, min(int(page), total_pages - 1))
    selected = ayahs[page * page_size:(page + 1) * page_size]
    text_parts = []
    for verse in selected:
        arabic = verse.get("ar", "")
        english = verse.get("en", "")
        number = verse.get("ayah", "")
        part = f"﴿{arabic}﴾  ۞ ({number})"
        if english:
            part += f"\n{english}"
        text_parts.append(part)
    return "\n\n".join(text_parts), total_pages, payload

def quran_audio_url(reciter_id, surah_number, ayah_number):
    return (f"{ALFURQAN_API}/audio/{reciter_id}/surah/"
            f"{int(surah_number)}/ayah/{int(ayah_number)}")


# 11) التذكيرات اليومية
# ميزات إضافية: الختمة، القبلة، أسماء الله، القصص، المسابقة
ALLAH_NAMES = [
("الله", "المعبود بحق، ذو الألوهية والعبودية على خلقه"), ("الرحمن", "واسع الرحمة لجميع الخلق"),
("الرحيم", "الذي يرحم عباده المؤمنين"), ("الملك", "المالك المتصرف في خلقه"),
("القدوس", "المنزه عن كل نقص"), ("السلام", "السالم من العيوب والآفات"),
("المؤمن", "الذي يؤمن عباده ولا يظلمهم"), ("المهيمن", "الرقيب والحافظ"),
("العزيز", "الغالب الذي لا يُغلب"), ("الجبار", "العالي القاهر وجابر الضعيف"),
("المتكبر", "المتعالي عن صفات الخلق"), ("الخالق", "الذي أوجد الخلق"),
("البارئ", "الذي خلق الخلق بريئًا من التفاوت"), ("المصور", "الذي أعطى كل مخلوق صورته"),
("الغفار", "كثير المغفرة لعباده"), ("القهار", "الغالب لكل شيء"),
("الوهاب", "كثير العطاء"), ("الرزاق", "المتكفل بأرزاق خلقه"),
("الفتاح", "يفتح أبواب الرحمة والرزق"), ("العليم", "المحيط علمه بكل شيء"),
("القابض", "يقبض الرزق والأرواح بحكمته"), ("الباسط", "يبسط الرزق والرحمة"),
("الخافض", "يخفض من شاء بحكمته"), ("الرافع", "يرفع من شاء بفضله"),
("المعز", "يعز من شاء"), ("المذل", "يذل من شاء بعدله"),
("السميع", "الذي يسمع جميع الأصوات"), ("البصير", "الذي يرى كل شيء"),
("الحكم", "الذي يحكم بالحق"), ("العدل", "المنزه عن الظلم"),
("اللطيف", "الرفيق بعباده العالم بدقائق الأمور"), ("الخبير", "العالم ببواطن الأمور"),
("الحليم", "الذي لا يعجل بالعقوبة"), ("العظيم", "ذو العظمة والكبرياء"),
("الغفور", "الذي يستر الذنوب ويغفرها"), ("الشكور", "الذي يثيب على العمل القليل بالكثير"),
("العلي", "المتعالي فوق خلقه"), ("الكبير", "العظيم الذي كل شيء دونه"),
("الحفيظ", "الحافظ لكل شيء"), ("المقيت", "الموصل أقوات الخلق"),
("الحسيب", "الكافي لعباده"), ("الجليل", "العظيم ذو الجلال"),
("الكريم", "كثير الخير والعطاء"), ("الرقيب", "المطلع على أعمال عباده"),
("المجيب", "الذي يجيب دعاء الداعين"), ("الواسع", "الذي وسع كل شيء رحمة وعلمًا"),
("الحكيم", "الذي يضع الأمور مواضعها"), ("الودود", "المحب لعباده الصالحين"),
("المجيد", "العظيم واسع الكرم"), ("الباعث", "يبعث الخلق يوم القيامة"),
("الشهيد", "المطلع على كل شيء"), ("الحق", "الثابت الذي لا شك فيه"),
("الوكيل", "الكفيل بأرزاق العباد"), ("القوي", "كامل القوة"),
("المتين", "شديد القوة"), ("الولي", "ناصر المؤمنين ومتولي أمورهم"),
("الحميد", "المستحق للحمد والثناء"), ("المحصي", "الذي أحصى كل شيء عددًا"),
("المبدئ", "الذي بدأ الخلق"), ("المعيد", "الذي يعيد الخلق بعد الموت"),
("المحيي", "الذي يحيي الموتى"), ("المميت", "الذي يقدر الموت على خلقه"),
("الحي", "كامل الحياة"), ("القيوم", "القائم بنفسه المقيم لغيره"),
("الواجد", "الذي لا يعوزه شيء"), ("الماجد", "كثير الإحسان"),
("الواحد", "المنفرد الذي لا شريك له"), ("الصمد", "السيد المقصود في الحوائج"),
("القادر", "تام القدرة"), ("المقتدر", "كامل الاقتدار"),
("المقدم", "يقدم من شاء بحكمته"), ("المؤخر", "يؤخر من شاء بحكمته"),
("الأول", "ليس قبله شيء"), ("الآخر", "ليس بعده شيء"),
("الظاهر", "العالي فوق كل شيء"), ("الباطن", "المحيط بكل شيء علمًا"),
("الوالي", "المالك للأشياء والمتصرف فيها"), ("المتعالي", "المنزه عن صفات الخلق"),
("البر", "كثير الإحسان"), ("التواب", "الذي يقبل التوبة"),
("المنتقم", "الذي يعاقب من يستحق بعدله"), ("العفو", "الذي يمحو السيئات"),
("الرؤوف", "شديد الرحمة"), ("مالك الملك", "المتصرف في ملكه"),
("ذو الجلال والإكرام", "صاحب العظمة والكرم"), ("المقسط", "العادل في حكمه"),
("الجامع", "الذي يجمع الخلائق ليوم الحساب"), ("الغني", "المستغني عن كل ما سواه"),
("المغني", "الذي يغني من يشاء من عباده"), ("المانع", "الذي يمنع بحكمته"),
("الضار", "المقدر للضر لحكمة"), ("النافع", "المقدر للنفع والفضل"),
("النور", "هادي أهل السماوات والأرض"), ("الهادي", "الذي يهدي من يشاء"),
("البديع", "الذي أبدع الخلق بلا مثال سابق"), ("الباقي", "الدائم الذي لا يفنى"),
("الوارث", "الباقي بعد فناء الخلق"), ("الرشيد", "المرشد إلى مصالح عباده"),
("الصبور", "الذي لا يعجل بالعقوبة")]

PROPHET_STORIES = [
    ("آدم عليه السلام", "خلق الله آدم وعلّمه الأسماء، وأسكنه الجنة. وبعد أن وقع في الخطأ تاب إلى الله فتاب عليه، ثم بدأت حياة ذريته في الأرض."),
    ("إدريس عليه السلام", "ذكر الله إدريس بالصدق والنبوة ورفع مكانته. وتعرض قصته معنى الإيمان والصبر والعمل الصالح."),
    ("نوح عليه السلام", "دعا نوح قومه إلى عبادة الله وحده وصبر على أذاهم زمنًا طويلًا. ولما أصر المكذبون، أمره الله بصنع السفينة فنجّاه ومن آمن معه."),
    ("هود عليه السلام", "أرسل الله هودًا إلى قوم عاد، فدعاهم إلى التوحيد وترك التكبر. فلما كذبوه نجا هود والمؤمنون وأخذت عادًا عاقبة تكذيبها."),
    ("صالح عليه السلام", "أرسل الله صالحًا إلى ثمود، وأيّده بالناقة آيةً لهم. لكن كثيرًا منهم عقروا الناقة وكذبوا، فنزل بهم العذاب ونجّى الله صالحًا والمؤمنين."),
    ("إبراهيم عليه السلام", "دعا إبراهيم قومه إلى التوحيد ورفض عبادة الأصنام، وابتلاه الله فصبر وتوكل عليه. ورفع مع إسماعيل قواعد الكعبة وجعل الله في ذريته النبوة."),
    ("لوط عليه السلام", "دعا لوط قومه إلى الطهارة وترك الفواحش، وحذرهم من عاقبة المعصية. ولما أصروا على التكذيب نجّى الله لوطًا وأهله المؤمنين إلا من استثنى الله."),
    ("إسماعيل عليه السلام", "كان إسماعيل صادق الوعد، صابرًا، وأمر أهله بالصلاة والزكاة. وشارك أباه إبراهيم في رفع قواعد الكعبة، فكان مثالًا للطاعة والتسليم."),
    ("إسحاق عليه السلام", "وهب الله إسحاق لإبراهيم وزوجه بعد الكِبَر، وجعله نبيًا مباركًا. ومن ذريته يعقوب، واستمر في ذريته الخير والنبوة."),
    ("يعقوب عليه السلام", "كان يعقوب نبيًا صابرًا، وابتُلي بفراق ابنه يوسف. لم يفقد رجاءه في رحمة الله، حتى جمع الله شمله بأبنائه وردّ إليه بصره."),
    ("يوسف عليه السلام", "رأى يوسف رؤيا، ثم مر بابتلاءات متتابعة من إخوته إلى السجن. ثبت على العفة والإيمان، ومكّنه الله في الأرض وجمعه بأهله فعفا عن إخوته."),
    ("أيوب عليه السلام", "ابتُلي أيوب في صحته وأهله وماله، فصبر ولم ييأس من رحمة الله. دعا ربه فأزال عنه الضر وردّ عليه الخير."),
    ("ذو الكفل", "ذكر الله ذا الكفل في جملة الصابرين والأخيار. وتُبرز قصته قيمة الصبر والوفاء والاستقامة، دون الجزم بتفاصيل لم يثبت بها دليل صحيح."),
    ("شعيب عليه السلام", "أرسل شعيب إلى مدين، فدعا قومه إلى عبادة الله وإيفاء الكيل والميزان وترك الفساد. فلما كذبوه نجّى الله شعيبًا والذين آمنوا معه."),
    ("موسى عليه السلام", "أرسل الله موسى إلى فرعون، وأيده بالآيات ودعاه إلى إطلاق بني إسرائيل. وبعد مواجهة الطغيان، شق الله البحر لموسى ومن معه وأغرق فرعون."),
    ("هارون عليه السلام", "كان هارون نبيًا وأخًا لموسى، فطلب موسى من الله أن يشد أزره به. أعانه هارون في دعوة فرعون، وذكّر بني إسرائيل بالحق."),
    ("يوشع عليه السلام", "يُذكر يوشع عليه السلام في سياق مواصلة الهداية والقيادة بعد موسى، وتُبرز سيرته معنى الثبات على الحق."),
    ("أنبياء أهل القرية", "تتناول القصة رسلًا أُرسلوا إلى أهل قرية فواجهوا التكذيب، ثم جاء رجل مؤمن يدعو قومه إلى اتباع المرسلين. وهي تذكير بالثبات على الحق."),
    ("داوود عليه السلام", "آتَى الله داوود الملك والحكمة، وأنزل عليه الزبور، وسخّر معه الجبال والطير تسبّح. وكان عبدًا أوّابًا يحكم بالعدل."),
    ("سليمان عليه السلام", "ورث سليمان داوود في النبوة والملك، وعلّمه الله منطق الطير وسخّر له الجن والريح. وشكر نعم الله ودعا ملكة سبأ إلى عبادة الله."),
    ("إلياس عليه السلام", "دعا إلياس قومه إلى عبادة الله وترك عبادة بعل. فذكّرهم بأن الله أحسن الخالقين وربهم ورب آبائهم، وأثنى الله عليه."),
    ("اليسع عليه السلام", "ذكر الله اليسع في جملة الأخيار والأنبياء. وتعرض قصته بإيجاز معنى مواصلة الدعوة والثبات على طاعة الله."),
    ("يونس عليه السلام", "دعا يونس قومه ثم خرج مغاضبًا، فابتلعه الحوت. فنادى ربه في الظلمات: لا إله إلا أنت سبحانك إني كنت من الظالمين، فاستجاب الله له ونجّاه."),
    ("عزير", "يُذكر في القرآن مثال إحياء الله للموتى في قصة الذي مرّ على قرية، مع وجود خلاف في تعيين عزير؛ لذلك لا نجزم بالتعيين."),
    ("زكريا عليه السلام", "دعا زكريا ربه أن يهب له ذرية طيبة رغم كبر سنه، فبشره الله بيحيى. وفي قصته درس في حسن الظن بالله وعدم اليأس من رحمته."),
    ("يحيى عليه السلام", "وهب الله يحيى لزكريا، وآتاه الحكم صبيًا، وجعله بارًا بوالديه وزكيًا. وكان مثالًا للطهارة والتقوى والرحمة."),
    ("محمد ﷺ خاتم الأنبياء", "بعث الله محمدًا ﷺ رحمة للعالمين، يدعو إلى توحيد الله ومكارم الأخلاق. نزل عليه القرآن، وصبر على الأذى حتى أتم الله به الدين."),
]

QUIZ = [
("ما أول سورة في المصحف؟", ["الفاتحة", "البقرة", "الإخلاص"], 0),
("كم عدد أركان الإسلام؟", ["أربعة", "خمسة", "ستة"], 1),
("من النبي الذي ابتلعه الحوت؟", ["موسى", "يونس", "يوسف"], 1),
("ما أطول سورة في القرآن؟", ["آل عمران", "النساء", "البقرة"], 2),
("في أي شهر يصوم المسلمون؟", ["رمضان", "شوال", "محرم"], 0),
("ما قبلة المسلمين؟", ["المسجد الأقصى", "الكعبة", "المسجد النبوي"], 1)]

QIBLA_LAT, QIBLA_LON = 21.4225, 39.8262

def qibla_bearing(lat, lon):
    lat1, lat2 = math.radians(lat), math.radians(QIBLA_LAT)
    dlon = math.radians(QIBLA_LON - lon)
    y = math.sin(dlon)
    x = math.cos(lat1) * math.tan(lat2) - math.sin(lat1) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360) % 360

def khatma_status(user_id):
    with db_connect() as db:
        row = db.execute("SELECT * FROM khatma WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            db.execute("INSERT INTO khatma(user_id,pages_per_day,completed_pages,updated_at) VALUES(?,5,0,?)",
                       (user_id, today_key()))
            row = db.execute("SELECT * FROM khatma WHERE user_id=?", (user_id,)).fetchone()
    return dict(row)

# ---------------- النشر التلقائي لمواقيت الصلاة والأذان ----------------
ADHAN_SOUNDS = {
    "makkah": "https://www.islamcan.com/audio/adhan/azan1.mp3",
    "madinah": "https://www.islamcan.com/audio/adhan/azan2.mp3",
    "egypt": "https://www.islamcan.com/audio/adhan/azan3.mp3",
    "turkey": "https://www.islamcan.com/audio/adhan/azan4.mp3",
    "alaqsa": "https://www.islamcan.com/audio/adhan/azan5.mp3",
}
PRAYER_NAMES = [("الفجر", "Fajr"), ("الظهر", "Dhuhr"), ("العصر", "Asr"),
                ("المغرب", "Maghrib"), ("العشاء", "Isha")]


def get_egypt_prayer_times():
    city = setting_get("prayer_city", "Cairo") or "Cairo"
    country = setting_get("prayer_country", "Egypt") or "Egypt"
    today = datetime.now(ZoneInfo(TIMEZONE)).strftime("%Y-%m-%d")
    cache_key = f"prayer_timings_cache_{today}_{city}_{country}"
    cached = setting_get(cache_key, "")
    if cached:
        try:
            saved = json.loads(cached)
            return saved["timings"], saved.get("readable_date", "")
        except (ValueError, KeyError, TypeError):
            pass
    response = requests.get(
        "https://api.aladhan.com/v1/timingsByCity",
        params={"city": city, "country": country, "method": 5},
        headers=HTTP_HEADERS, timeout=20
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != 200:
        raise ValueError("AlAdhan API returned an unsuccessful response")
    timings = payload["data"]["timings"]
    readable = payload["data"].get("date", {}).get("readable", "")
    setting_set(cache_key, json.dumps({"timings": timings, "readable_date": readable}, ensure_ascii=False))
    return timings, readable


def prayer_targets():
    try:
        channels = json.loads(setting_get("prayer_publish_channels", "[]"))
        if not isinstance(channels, list):
            return []
        return [str(ch).strip() for ch in channels if str(ch).strip()]
    except Exception:
        return []


def prayer_send_to_all(text, audio_url=None, title=""):
    """Send to configured publication channels and opted-in bot users."""
    sent = 0
    for target in prayer_targets():
        try:
            if audio_url:
                bot.send_audio(target, audio_url, title=title or "أذان", caption=text)
            else:
                bot.send_message(target, text)
            sent += 1
        except Exception:
            logging.exception("Prayer publication to channel %s failed", target)
    with db_connect() as db:
        users = db.execute("SELECT user_id FROM users WHERE COALESCE(banned,0)=0").fetchall()
    for row in users:
        uid = row["user_id"]
        try:
            if audio_url:
                bot.send_audio(uid, audio_url, title=title or "أذان", caption=text)
            else:
                bot.send_message(uid, text)
            sent += 1
            time.sleep(0.035)
        except Exception:
            # A user may have blocked the bot; do not stop delivery to others.
            continue
    return sent


def prayer_auto_worker_tick():
    if setting_get("prayer_publish_enabled", "1") != "1":
        return
    now = datetime.now(ZoneInfo(TIMEZONE))
    today = now.strftime("%Y-%m-%d")
    try:
        timings, readable_date = get_egypt_prayer_times()
    except Exception:
        logging.exception("Automatic prayer times fetch failed")
        return

    # Publish the complete daily timetable once per Egyptian calendar day.
    daily_key = "prayer_daily_sent_" + today
    if setting_get(daily_key, "0") != "1":
        lines = [f"🕌 مواقيت الصلاة في {setting_get('prayer_city','Cairo')}، {setting_get('prayer_country','Egypt')}",
                 f"📅 {readable_date or today}", ""]
        for ar_name, api_name in [("الفجر", "Fajr"), ("الشروق", "Sunrise"), ("الظهر", "Dhuhr"),
                                  ("العصر", "Asr"), ("المغرب", "Maghrib"), ("العشاء", "Isha")]:
            lines.append(f"{ar_name}: {timings.get(api_name, '—')}")
        try:
            prayer_send_to_all("\n".join(lines))
            setting_set(daily_key, "1")
        except Exception:
            logging.exception("Daily prayer timetable publication failed")

    # Send Egyptian adhan audio once at each prayer time.
    clock = now.strftime("%H:%M")
    for ar_name, api_name in PRAYER_NAMES:
        prayer_time = str(timings.get(api_name, ""))[:5]
        sent_key = f"prayer_adhan_sent_{today}_{api_name}"
        if prayer_time == clock and setting_get(sent_key, "0") != "1":
            try:
                caption = f"🕌 حان الآن موعد أذان {ar_name}\n📍 {setting_get('prayer_city','Cairo')}، {setting_get('prayer_country','Egypt')}"
                prayer_send_to_all(caption, ADHAN_SOUNDS["egypt"], f"أذان {ar_name} - مصر")
                setting_set(sent_key, "1")
            except Exception:
                logging.exception("Automatic adhan delivery failed for %s", api_name)


def reminder_worker():
    while True:
        try:
            now = datetime.now(ZoneInfo(TIMEZONE))
            send_scheduled_broadcasts()
            prayer_auto_worker_tick()
            today = now.strftime("%Y-%m-%d")
            clock = now.strftime("%H:%M")

            for user in reminder_users():
                if user["morning_time"] == clock and user["last_morning"] != today:
                    try:
                        msg = ("☀️ Morning Azkar time. Open the bot and choose Morning Azkar."
                               if user["language"] == "en" else
                               "☀️ حان وقت أذكار الصباح. افتح البوت واختر أذكار الصباح.")
                        bot.send_message(user["user_id"], msg)
                        mark_sent(user["user_id"], "morning", today)
                    except Exception:
                        logging.exception("Morning reminder failed")

                if user["evening_time"] == clock and user["last_evening"] != today:
                    try:
                        msg = ("🌙 Evening Azkar time. Open the bot and choose Evening Azkar."
                               if user["language"] == "en" else
                               "🌙 حان وقت أذكار المساء. افتح البوت واختر أذكار المساء.")
                        bot.send_message(user["user_id"], msg)
                        mark_sent(user["user_id"], "evening", today)
                    except Exception:
                        logging.exception("Evening reminder failed")
        except Exception:
            logging.exception("Reminder loop error")

        time.sleep(25)


# 12) تشغيل البوت ومعالجة الأوامر والأزرار
# ---------------- لوحة الإدارة المتوسطة ----------------
ADMIN_PENDING = {}
VOICE_PENDING = set()
AI_PENDING = {}
AI_HISTORY = defaultdict(list)
SPAM_TRACKER = defaultdict(deque)
# حفظ رسائل طلب الاشتراك لكل مستخدم حتى تُحذف تلقائيًا بعد اكتمال الاشتراك
PENDING_SUB_MESSAGES = {}

def setting_get(key, default=""):
    with db_connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else default

def setting_set(key, value):
    with db_connect() as db:
        db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

def log_action(admin_id, action, details=""):
    """تسجيل عملية إدارية مع تفاصيلها في SQLite."""
    try:
        stamp = datetime.now(ZoneInfo(TIMEZONE)).strftime("%Y-%m-%d %H:%M:%S")
        with db_connect() as db:
            db.execute(
                "INSERT INTO admin_logs(admin_id, action, details, created_at) VALUES(?,?,?,?)",
                (int(admin_id or 0), str(action)[:300], str(details or "")[:1500], stamp)
            )
    except Exception:
        logging.exception("تعذر تسجيل عملية الأدمن")


def admin_log(admin_id, action, details=""):
    # توافق مع الاستدعاءات القديمة داخل المشروع.
    log_action(admin_id, action, details)

def record_ban(user_id, reason="حظر إداري"):
    """تحديث حالة الحظر في جدول المستخدمين وجدول banned_users معًا."""
    uid = int(user_id)
    stamp = datetime.now(ZoneInfo(TIMEZONE)).strftime("%Y-%m-%d %H:%M:%S")
    with db_connect() as db:
        row = db.execute("SELECT username FROM users WHERE user_id=?", (uid,)).fetchone()
        username = (row["username"] if row else "") or ""
        db.execute("INSERT OR IGNORE INTO users(user_id,id,username,banned) VALUES(?,?,?,1)",
                   (uid, uid, username))
        db.execute("UPDATE users SET banned=1 WHERE user_id=?", (uid,))
        db.execute("""INSERT INTO banned_users(user_id,username,banned_at,reason)
            VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
            username=excluded.username,banned_at=excluded.banned_at,reason=excluded.reason""",
            (uid, username, stamp, str(reason or "")[:500]))


def remove_ban(user_id):
    """إزالة الحظر من الجدولين معًا."""
    uid = int(user_id)
    with db_connect() as db:
        db.execute("UPDATE users SET banned=0 WHERE user_id=?", (uid,))
        db.execute("DELETE FROM banned_users WHERE user_id=?", (uid,))

def ai_chat_request(base_url, prompt, history=None, system_prompt=None):
    messages = [{"role": "system", "content": system_prompt or "أنت مساعد مفيد وواضح. أجب بلغة المستخدم."}]
    messages.extend((history or [])[-8:])
    messages.append({"role": "user", "content": prompt[:7000]})
    response = requests.post(base_url + "/chat/completions",
        json={"model": "free-ai", "messages": messages, "temperature": 0.7},
        headers={"Content-Type": "application/json", **HTTP_HEADERS}, timeout=60)
    response.raise_for_status()
    data = response.json()
    answer = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    if not answer:
        raise ValueError("لم يصل رد من خدمة الذكاء الاصطناعي")
    return answer[:3900]

def send_scheduled_broadcasts():
    now = datetime.now(ZoneInfo(TIMEZONE)).strftime("%Y-%m-%d %H:%M:%S")
    with db_connect() as db:
        rows = db.execute("SELECT * FROM scheduled_broadcasts WHERE sent=0 AND run_at<=? ORDER BY id LIMIT 10", (now,)).fetchall()
        for row in rows:
            db.execute("UPDATE scheduled_broadcasts SET sent=1 WHERE id=?", (row["id"],))
    for row in rows:
        try:
            broadcast_send(row["created_by"], json.loads(row["payload"]))
        except Exception:
            logging.exception("scheduled broadcast failed")

def is_banned(user_id):
    user = get_user(user_id)
    return bool(user and user["banned"])

def admin_panel_keyboard():
    k=types.InlineKeyboardMarkup(row_width=2)
    k.row(types.InlineKeyboardButton("📊 الإحصائيات",callback_data="adm:stats"),types.InlineKeyboardButton("📢 إذاعة",callback_data="adm:broadcast"))
    k.row(types.InlineKeyboardButton("✉️ رسالة لمستخدم",callback_data="adm:message"),types.InlineKeyboardButton("🚫 حظر مستخدم",callback_data="adm:ban"))
    k.row(types.InlineKeyboardButton("🔓 رفع حظر مستخدم",callback_data="adm:unban"),types.InlineKeyboardButton("🔗 الاشتراك الإجباري",callback_data="adm:sub"))
    k.row(types.InlineKeyboardButton("💾 نسخة احتياطية",callback_data="adm:backup"),types.InlineKeyboardButton("📤 رفع نسخة احتياطية",callback_data="adm:backup_upload"))
    maintenance_label = "🔴 الصيانة مفعّلة" if setting_get("maintenance", "0") == "1" else "🟢 البوت شغال"
    k.add(types.InlineKeyboardButton(maintenance_label,callback_data="adm:maintenance"))
    k.add(types.InlineKeyboardButton("🕌 إعدادات نشر الصلاة والأذان",callback_data="adm:prayerpub"))
    k.add(types.InlineKeyboardButton("🌱 إحصائيات تحدي العشرين (عامة)",callback_data="adm:habitstats"))
    k.add(types.InlineKeyboardButton("👥 عرض جميع أعضاء البوت",callback_data="admin:users:0"))
    k.row(types.InlineKeyboardButton("🚫 قائمة الأعضاء المحظورين",callback_data="adm:banned:0"),
          types.InlineKeyboardButton("⚠️ تحذير مستخدم",callback_data="adm:warn"))
    k.add(types.InlineKeyboardButton("🛡 إدارة الأدمن (حتى 9)",callback_data="adm:admins"))
    k.row(types.InlineKeyboardButton("⏰ بث مجدول",callback_data="adm:schedule"), types.InlineKeyboardButton("🔗 أزرار رابط للبث",callback_data="adm:broadcast_buttons"))
    k.row(types.InlineKeyboardButton("✍️ رسالة الترحيب",callback_data="adm:welcome"), types.InlineKeyboardButton("📄 تصدير CSV",callback_data="adm:csv"))
    k.row(types.InlineKeyboardButton("🧾 سجل العمليات",callback_data="adm:logs"), types.InlineKeyboardButton("🛡 حماية السبام",callback_data="adm:spaminfo"))
    k.add(types.InlineKeyboardButton("🏠 القائمة الرئيسية",callback_data="home"))
    return k

def admin_back_keyboard():
    k=types.InlineKeyboardMarkup(); k.add(types.InlineKeyboardButton("↩️ رجوع للوحة الأدمن",callback_data="adm:home")); return k

def admin_home(chat_id, message_id=None):
    text="🛠 لوحة تحكم الأدمن\\nاختر العملية المطلوبة:"
    if message_id:
        bot.edit_message_text(text,chat_id,message_id,reply_markup=admin_panel_keyboard())
    else: bot.send_message(chat_id,text,reply_markup=admin_panel_keyboard())

def subscription_is_ok(user_id):
    if setting_get("force_sub", "0") != "1": return True
    channels=json.loads(setting_get("force_channels", "[]"))
    for channel in channels:
        try:
            member=bot.get_chat_member(channel, user_id)
            if member.status in ("left", "kicked"): return False
        except Exception:
            return False
    return True

def subscription_prompt(chat_id):
    channels=json.loads(setting_get("force_channels", "[]"))
    kb=types.InlineKeyboardMarkup(row_width=1)
    for ch in channels:
        username = str(ch).strip()
        if username.startswith("@"):
            url = "https://t.me/" + username[1:]
        else:
            url = "https://t.me/" + username
        kb.add(types.InlineKeyboardButton("📢 اشترك في "+username,url=url))
    kb.add(types.InlineKeyboardButton("✅ تحققت من الاشتراك",callback_data="sub:check"))
    sent = bot.send_message(chat_id,"🔒 يجب الاشتراك في القنوات التالية أولًا لاستخدام البوت:",reply_markup=kb)
    PENDING_SUB_MESSAGES.setdefault(chat_id, []).append(sent.message_id)
    # احتفظ بآخر 5 رسائل فقط لتجنب تراكم الرسائل القديمة
    PENDING_SUB_MESSAGES[chat_id] = PENDING_SUB_MESSAGES[chat_id][-5:]


def user_count_stats():
    now=datetime.now(ZoneInfo(TIMEZONE)); today=now.strftime("%Y-%m-%d")
    since7=(now-timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    since24=(now-timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    with db_connect() as db:
        total=db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        today_n=db.execute("SELECT COUNT(*) FROM users WHERE substr(joined_at,1,10)=?",(today,)).fetchone()[0]
        week=db.execute("SELECT COUNT(*) FROM users WHERE joined_at>=?",(since7,)).fetchone()[0]
        active=db.execute("SELECT COUNT(*) FROM users WHERE last_active>=?",(since24,)).fetchone()[0]
        blocked=db.execute("SELECT COUNT(*) FROM blocked_bot_users").fetchone()[0]
    return total,today_n,week,active,blocked

def broadcast_send(admin_id, content):
    with db_connect() as db: ids=[r[0] for r in db.execute("SELECT user_id FROM users WHERE COALESCE(banned,0)=0").fetchall()]
    ok=fail=0
    for uid in ids:
        try:
            markup = None
            if content.get("buttons"):
                markup = types.InlineKeyboardMarkup(row_width=1)
                for item in content["buttons"][:8]:
                    markup.add(types.InlineKeyboardButton(item["text"][:50], url=item["url"]))
            if content.get("photo"):
                bot.send_photo(uid,content["photo"],caption=content.get("caption", ""), reply_markup=markup)
            else: bot.send_message(uid,content.get("text", ""), reply_markup=markup)
            ok+=1
        except Exception as exc:
            fail += 1
            if "403" in str(exc) or "bot was blocked" in str(exc).lower() or "user is deactivated" in str(exc).lower():
                try:
                    with db_connect() as db: db.execute("INSERT OR IGNORE INTO blocked_bot_users(user_id) VALUES(?)", (uid,))
                except Exception: pass
        time.sleep(0.035)
    bot.send_message(admin_id,f"📢 انتهت الإذاعة\\n✅ وصل: {ok}\\n❌ فشل: {fail}\\n👥 الإجمالي: {len(ids)}",reply_markup=admin_back_keyboard())

EXTRA_CALLBACK = None
EXTRA_LOCATION = None

def register_handlers():
    # يجب تسجيل حارس الصيانة قبل بقية معالجات الرسائل.
    maintenance_last_notice = {}

    @bot.message_handler(func=lambda m: bool(m.from_user and not is_admin(m.from_user.id) and (is_banned(m.from_user.id) or setting_get("maintenance", "0") == "1")))
    def maintenance_message_guard(message):
        uid = message.from_user.id
        if is_banned(uid):
            return
        now = time.time()
        with db_connect() as db:
            db.execute("INSERT OR IGNORE INTO maintenance_waiters(user_id) VALUES(?)", (uid,))
        if now - maintenance_last_notice.get(uid, 0) >= 60:
            try:
                bot.reply_to(message, "🛠️ البوت تحت الصيانة الآن، نرجع قريبًا بإذن الله")
                maintenance_last_notice[uid] = now
            except Exception:
                logging.exception("تعذر إرسال تنبيه الصيانة")

    @bot.my_chat_member_handler()
    def auto_publish_chat_membership(update):
        try:
            chat = update.chat
            status = update.new_chat_member.status
            if chat.type in ("group", "supergroup", "channel"):
                with db_connect() as db:
                    if status in ("member", "administrator", "creator"):
                        db.execute("INSERT OR REPLACE INTO auto_publish_chats(chat_id,chat_type,title) VALUES(?,?,?)",
                                   (chat.id, chat.type, getattr(chat, "title", "") or ""))
                        logging.info("تم تسجيل وجهة نشر تلقائي: %s (%s)", chat.id, chat.type)
                    elif status in ("left", "kicked"):
                        db.execute("DELETE FROM auto_publish_chats WHERE chat_id=?", (chat.id,))
        except Exception:
            logging.exception("فشل تحديث قائمة وجهات النشر التلقائي")

    @bot.message_handler(commands=["on"])
    def auto_publish_on(message):
        if not is_owner(message.from_user.id):
            return
        setting_set("auto_publish_enabled", "1")
        bot.reply_to(message, "✅ تم تشغيل النشر التلقائي.")

    @bot.message_handler(commands=["off"])
    def auto_publish_off(message):
        if not is_owner(message.from_user.id):
            return
        setting_set("auto_publish_enabled", "0")
        bot.reply_to(message, "⏸️ تم إيقاف النشر التلقائي.")

    @bot.message_handler(commands=["interval"])
    def channel_publish_interval_command(message):
        if not is_admin(message.from_user.id):
            return
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) == 1:
            current = setting_get("azkar_publish_interval_minutes", "60")
            bot.reply_to(message, f"⏱️ الفترة الحالية: {current} دقيقة\nلتغييرها استخدم: /interval 60")
            return
        try:
            minutes = int(parts[1].strip())
            if not 1 <= minutes <= 10080:
                raise ValueError
            setting_set("azkar_publish_interval_minutes", str(minutes))
            setting_set("azkar_last_publish_ts", str(time.time()))
            bot.reply_to(message, f"✅ تم ضبط النشر كل {minutes} دقيقة.")
        except ValueError:
            bot.reply_to(message, "استخدم /interval عدد_الدقائق (من 1 إلى 10080).")

    @bot.message_handler(commands=["stop"])
    def channel_publish_stop_command(message):
        if is_admin(message.from_user.id):
            setting_set("azkar_publish_enabled", "0")
            bot.reply_to(message, "⏸️ تم إيقاف نشر ملف الأذكار في القناة.")

    @bot.message_handler(commands=["resume"])
    def channel_publish_resume_command(message):
        if is_admin(message.from_user.id):
            setting_set("azkar_publish_enabled", "1")
            setting_set("azkar_last_publish_ts", str(time.time()))
            bot.reply_to(message, "▶️ عاد النشر التلقائي. سيُنشر المنشور التالي بعد الفترة المحددة.")

    @bot.message_handler(commands=["now"])
    def channel_publish_now_command(message):
        if not is_admin(message.from_user.id):
            return
        if publish_next_channel_post(force=True):
            bot.reply_to(message, "✅ تم نشر المنشور التالي الآن.")
        else:
            bot.reply_to(message, "❌ تعذر النشر. تأكد أن البوت مشرف في القناة وأن معرف القناة صحيح.")

    @bot.message_handler(commands=["count"])
    def channel_publish_count_command(message):
        if not is_admin(message.from_user.id):
            return
        order, cursor = _channel_post_state()
        bot.reply_to(message, f"📚 إجمالي المنشورات: {len(CHANNEL_POSTS)}\n✅ تم نشرها في الدورة الحالية: {min(cursor, len(order))}\n🕒 المتبقي قبل إعادة الدورة: {max(0, len(order)-cursor)}\n📡 القناة: {setting_get('azkar_publish_channel', AZKAR_CHANNEL_DEFAULT)}")

    @bot.message_handler(commands=["channel"])
    def channel_publish_set_channel_command(message):
        if not is_admin(message.from_user.id):
            return
        value = (message.text or "").partition(" ")[2].strip()
        if not value:
            bot.reply_to(message, "القناة الحالية: " + setting_get("azkar_publish_channel", AZKAR_CHANNEL_DEFAULT) + "\nلتغييرها: /channel @ChannelUsername")
            return
        if not value.startswith("@") and not value.startswith("-"):
            bot.reply_to(message, "أرسل معرف قناة يبدأ بـ @ أو رقم Chat ID يبدأ بـ -")
            return
        setting_set("azkar_publish_channel", value)
        bot.reply_to(message, "✅ تم حفظ قناة النشر: " + value)

    @bot.message_handler(commands=["add"])

    def auto_publish_add_command(message):
        if not is_owner(message.from_user.id):
            return
        content = (message.text or "").partition(" ")[2].strip()
        if not content:
            bot.reply_to(message, "استخدم الأمر هكذا:\n/add نص الرسالة")
            return
        with db_connect() as db:
            db.execute("INSERT INTO auto_publish_messages(message,added_by) VALUES(?,?)", (content[:4000], message.from_user.id))
        bot.reply_to(message, "✅ تمت إضافة الرسالة إلى قائمة النشر.")

    @bot.message_handler(commands=["status"])
    def auto_publish_status_command(message):
        if not is_owner(message.from_user.id):
            return
        enabled = setting_get("auto_publish_enabled", "1") == "1"
        with db_connect() as db:
            custom_count = db.execute("SELECT COUNT(*) FROM auto_publish_messages").fetchone()[0]
        bot.reply_to(message, f"📊 حالة النشر التلقائي للمجموعات: {'يعمل ✅' if enabled else 'متوقف ⏸️'}\n⏱️ الفاصل: {setting_get('auto_publish_interval', str(INTERVAL_SECONDS))} ثانية\n📨 المجموعات: {len(auto_publish_chats())}\n📝 الرسائل المضافة: {custom_count}\n📚 الرسائل الأساسية: {len(AUTO_POST_MESSAGES)}\n\n📡 نشر ملف القناة: {'يعمل ✅' if setting_get('azkar_publish_enabled','1') == '1' else 'متوقف ⏸️'}\n⏰ كل: {setting_get('azkar_publish_interval_minutes','60')} دقيقة\n📄 منشورات الملف: {len(CHANNEL_POSTS)}")

    @bot.chat_member_handler()
    def subscription_membership_update(update):
        try:
            member = update.new_chat_member
            target_id = member.user.id
            if member.status not in ("member", "administrator", "creator"):
                return
            if target_id not in PENDING_SUB_MESSAGES:
                return
            # لا نفتح البوت إلا بعد الاشتراك في كل القنوات المفعّلة
            if not subscription_is_ok(target_id):
                return
            for message_id in PENDING_SUB_MESSAGES.pop(target_id, []):
                try:
                    bot.delete_message(target_id, message_id)
                except Exception:
                    pass
            if not is_banned(target_id) and setting_get("maintenance", "0") != "1":
                bot.send_message(target_id,
                    "✅ اكتمل اشتراكك في جميع القنوات! تم فتح البوت لك.",
                    reply_markup=home_keyboard(target_id))
        except Exception:
            logging.exception("Membership update handler failed")

    @bot.message_handler(commands=["admin"])
    def admin_command(message):
        if not is_admin(message.from_user.id):
            bot.reply_to(message,"⛔ هذا الأمر مخصص للأدمن فقط.")
            return
        admin_home(message.chat.id)

    @bot.message_handler(func=lambda m: m.from_user and m.from_user.id in VOICE_PENDING,
                         content_types=["voice", "audio"])
    def quran_voice_submission(message):
        user_id = message.from_user.id
        if OWNER_ID == 0:
            VOICE_PENDING.discard(user_id)
            bot.reply_to(message, "خدمة التقييم غير مهيأة حاليًا. حاول لاحقًا.")
            return
        VOICE_PENDING.discard(user_id)
        username = "@" + message.from_user.username if message.from_user.username else "بدون يوزر"
        review_kb = types.InlineKeyboardMarkup(row_width=2)
        review_kb.row(
            types.InlineKeyboardButton("✅ صوت جيد", callback_data=f"voice:review:good:{user_id}"),
            types.InlineKeyboardButton("🔁 إعادة التسجيل", callback_data=f"voice:review:retry:{user_id}")
        )
        try:
            bot.forward_message(OWNER_ID, message.chat.id, message.message_id)
            bot.send_message(OWNER_ID,
                f"🎙 طلب تقييم تلاوة قرآنية\n👤 {html.escape(message.from_user.first_name or 'مستخدم')}\n"
                f"🔗 {html.escape(username)}\n🆔 {user_id}\n\nاختر نتيجة المراجعة:",
                reply_markup=review_kb)
            bot.reply_to(message, "✅ تم إرسال تسجيلك للمطوّر للمراجعة. ستصلك النتيجة بعد التقييم.")
        except Exception:
            logging.exception("Quran voice submission forwarding failed")
            bot.reply_to(message, "تعذر إرسال التسجيل للمراجعة الآن. حاول لاحقًا.")

    @bot.message_handler(func=lambda m: m.from_user and m.from_user.id in ADMIN_PENDING, content_types=["text","photo"])
    def admin_pending_message(message):
        if not is_admin(message.from_user.id):
            ADMIN_PENDING.pop(message.from_user.id,None); return
        state=ADMIN_PENDING.get(message.from_user.id,{})
        kind=state.get("kind")
        if kind=="broadcast":
            payload={"text":message.text or "", "caption":message.caption or "", "buttons": state.get("buttons", [])}
            if message.photo: payload["photo"]=message.photo[-1].file_id
            if not payload.get("photo") and not payload.get("text"):
                bot.reply_to(message,"أرسل نصًا أو صورة مع وصف."); return
            state["payload"]=payload; state["kind"]="broadcast_confirm"
            kb=types.InlineKeyboardMarkup(row_width=2)
            kb.row(types.InlineKeyboardButton("✅ تأكيد الإذاعة",callback_data="adm:bc_yes"),types.InlineKeyboardButton("❌ إلغاء",callback_data="adm:bc_no"))
            if payload.get("photo"): bot.send_photo(message.chat.id,payload["photo"],caption=payload["caption"] or "معاينة الإذاعة",reply_markup=kb)
            else: bot.send_message(message.chat.id,"👁 معاينة الإذاعة:\\n\\n"+payload["text"],reply_markup=kb)
        elif kind in ("message_id","ban_id","unban_id"):
            try: target=int((message.text or "").strip())
            except ValueError: bot.reply_to(message,"أرسل Telegram ID صحيحًا."); return
            if kind=="message_id":
                state.update(kind="message_text",target=target); bot.reply_to(message,"أرسل نص الرسالة للمستخدم.")
            elif kind=="ban_id":
                record_ban(target, "حظر من لوحة الأدمن")
                log_action(message.from_user.id, "حظر مستخدم", f"معرف المستخدم: {target}")
                bot.send_message(message.chat.id,"🚫 تم حظر المستخدم إذا كان مسجلًا.",reply_markup=admin_back_keyboard()); ADMIN_PENDING.pop(message.from_user.id,None)
            else:
                remove_ban(target)
                log_action(message.from_user.id, "رفع حظر مستخدم", f"معرف المستخدم: {target}")
                bot.send_message(message.chat.id,"🔓 تم رفع الحظر عن المستخدم إذا كان مسجلًا.",reply_markup=admin_back_keyboard()); ADMIN_PENDING.pop(message.from_user.id,None)
        elif kind=="warn_id":
            try: target=int((message.text or "").strip())
            except ValueError: bot.reply_to(message,"أرسل Telegram ID صحيحًا."); return
            state.update(kind="warn_text",target=target)
            bot.reply_to(message,"اكتب نص التحذير الذي تريد إرساله للمستخدم.")
        elif kind=="warn_text":
            target=state.get("target")
            try:
                bot.send_message(target, "⚠️ **تحذير من إدارة سكينة**\n\n"+(message.text or ""), parse_mode="Markdown")
                with db_connect() as db:
                    db.execute("UPDATE users SET warnings=COALESCE(warnings,0)+1 WHERE user_id=?",(target,))
                result="✅ تم إرسال التحذير وتسجيله."
            except Exception:
                result="❌ تعذر إرسال التحذير. تأكد أن المستخدم بدأ البوت ولم يحظرك."
            ADMIN_PENDING.pop(message.from_user.id,None)
            log_action(message.from_user.id, "إرسال تحذير لمستخدم", f"معرف المستخدم: {target}; النتيجة: {result}")
            bot.send_message(message.chat.id,result,reply_markup=admin_back_keyboard())
        elif kind=="message_text":
            try: bot.send_message(state["target"],message.text or ""); result="✅ تم إرسال الرسالة."
            except Exception: result="❌ تعذر إرسال الرسالة لهذا المستخدم."
            log_action(message.from_user.id, "إرسال رسالة لمستخدم", f"معرف المستخدم: {state.get('target')}; النتيجة: {result}")
            ADMIN_PENDING.pop(message.from_user.id,None); bot.send_message(message.chat.id,result,reply_markup=admin_back_keyboard())
        elif kind=="admin_add":
            try:
                target = int((message.text or "").strip())
                if target <= 0: raise ValueError
            except ValueError:
                bot.reply_to(message, "أرسل Telegram ID رقميًا صحيحًا."); return
            if not is_owner(message.from_user.id):
                ADMIN_PENDING.pop(message.from_user.id, None)
                bot.reply_to(message, "هذه الصلاحية للمالك فقط."); return
            admins = sorted(managed_admin_ids())
            if target == OWNER_ID:
                bot.reply_to(message, "هذا الحساب هو المالك بالفعل."); return
            if target in admins:
                bot.reply_to(message, "هذا المستخدم أدمن بالفعل."); return
            if len(admins) >= 9:
                bot.reply_to(message, "وصلت للحد الأقصى: 9 أدمن إضافيين.", reply_markup=admin_back_keyboard()); ADMIN_PENDING.pop(message.from_user.id, None); return
            admins.append(target)
            setting_set("admins", json.dumps(admins))
            log_action(message.from_user.id, "إضافة أدمن", f"معرف الأدمن الجديد: {target}")
            ADMIN_PENDING.pop(message.from_user.id, None)
            bot.send_message(message.chat.id, f"✅ تمت إضافة الأدمن: {target}", reply_markup=admin_back_keyboard())
        elif kind == "broadcast_button_label":
            state["button_label"] = (message.text or "").strip()[:50]
            state["kind"] = "broadcast_button_url"
            bot.reply_to(message, "أرسل رابط الزر (https://...) الآن.")
        elif kind == "broadcast_button_url":
            url = (message.text or "").strip()
            if not url.startswith(("https://", "http://")):
                bot.reply_to(message, "الرابط غير صالح. أرسل رابطًا يبدأ بـ https://")
                return
            state.setdefault("buttons", []).append({"text": state.pop("button_label", "زيارة"), "url": url})
            state["kind"] = "broadcast_buttons_more"
            kb = types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("➕ زر آخر", callback_data="adm:bcbutton:add"), types.InlineKeyboardButton("✅ انتهيت", callback_data="adm:bcbutton:done"))
            bot.send_message(message.chat.id, "تمت إضافة الزر. هل تريد إضافة زر آخر؟", reply_markup=kb)
        elif kind == "welcome_text":
            setting_set("welcome_text", (message.text or "")[:3500])
            log_action(message.from_user.id, "تعديل رسالة الترحيب", "تم حفظ نص ترحيب جديد")
            ADMIN_PENDING.pop(message.from_user.id, None)
            bot.send_message(message.chat.id, "✅ تم تحديث رسالة الترحيب.", reply_markup=admin_back_keyboard())
        elif kind == "schedule_text":
            state["payload"] = {"text": (message.text or "")[:3500], "buttons": state.get("buttons", [])}
            state["kind"] = "schedule_time"
            bot.reply_to(message, "أرسل موعد الإرسال بصيغة YYYY-MM-DD HH:MM بتوقيت القاهرة، مثال 2026-12-05 18:30.")
        elif kind == "schedule_time":
            try:
                run_at = datetime.strptime((message.text or "").strip(), "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(TIMEZONE))
                if run_at <= datetime.now(ZoneInfo(TIMEZONE)): raise ValueError
            except ValueError:
                bot.reply_to(message, "صيغة أو موعد غير صحيح. أرسل موعدًا مستقبليًا: YYYY-MM-DD HH:MM")
                return
            with db_connect() as db:
                db.execute("INSERT INTO scheduled_broadcasts(payload,run_at,created_by) VALUES(?,?,?)", (json.dumps(state["payload"], ensure_ascii=False), run_at.strftime("%Y-%m-%d %H:%M:%S"), message.from_user.id))
            log_action(message.from_user.id, "جدولة إذاعة", run_at.strftime("%Y-%m-%d %H:%M"))
            ADMIN_PENDING.pop(message.from_user.id, None)
            bot.send_message(message.chat.id, "✅ تم جدولة الإذاعة بنجاح.", reply_markup=admin_back_keyboard())
        elif kind == "prayer_channel_add":
            channel = (message.text or "").strip()
            if not channel.startswith("@") or len(channel) < 3:
                bot.reply_to(message, "أرسل معرف القناة بالشكل @channelname.")
                return
            channels = prayer_targets()
            if channel not in channels:
                channels.append(channel)
            setting_set("prayer_publish_channels", json.dumps(channels, ensure_ascii=False))
            admin_log(message.from_user.id, f"إضافة قناة نشر الصلاة {channel}")
            ADMIN_PENDING.pop(message.from_user.id, None)
            bot.send_message(message.chat.id,
                "✅ تمت إضافة قناة النشر. تأكد أن البوت مشرف في القناة ولديه صلاحية النشر.",
                reply_markup=admin_back_keyboard())
        elif kind == "prayer_city":
            place = (message.text or "").strip()
            if not place or len(place) > 100:
                bot.reply_to(message, "أرسل المدينة والدولة مثل Cairo, Egypt.")
                return
            city = place.split(",", 1)[0].strip()
            country = place.split(",", 1)[1].strip() if "," in place else "Egypt"
            setting_set("prayer_city", city)
            setting_set("prayer_country", country)
            log_action(message.from_user.id, "تعديل مدينة مواقيت الصلاة", f"{city}, {country}")
            ADMIN_PENDING.pop(message.from_user.id, None)
            bot.send_message(message.chat.id, f"✅ تم ضبط المدينة على {city}, {country}.", reply_markup=admin_back_keyboard())
        elif kind=="channel_add":
            channel=(message.text or "").strip()
            if not channel.startswith("@"): bot.reply_to(message,"أرسل معرف القناة بالشكل @channelname."); return
            channels=json.loads(setting_get("force_channels","[]"));
            if channel not in channels: channels.append(channel)
            setting_set("force_channels",json.dumps(channels)); log_action(message.from_user.id, "إضافة قناة اشتراك", channel); ADMIN_PENDING.pop(message.from_user.id,None)
            bot.send_message(message.chat.id,"✅ تمت إضافة القناة.",reply_markup=admin_back_keyboard())

    @bot.message_handler(content_types=["document"], func=lambda m: bool(m.from_user and m.from_user.id in ADMIN_PENDING and ADMIN_PENDING[m.from_user.id].get("kind") == "backup_upload"))
    def admin_backup_upload(message):
        admin_id = message.from_user.id
        if not is_admin(admin_id):
            ADMIN_PENDING.pop(admin_id, None)
            return
        doc = message.document
        filename = (doc.file_name or "").lower()
        if not filename.endswith((".sqlite", ".sqlite3", ".db")):
            bot.reply_to(message, "❌ أرسل ملف SQLite بصيغة .sqlite أو .sqlite3 أو .db.", reply_markup=admin_back_keyboard())
            return
        if doc.file_size and doc.file_size > 20 * 1024 * 1024:
            bot.reply_to(message, "❌ حجم النسخة أكبر من الحد المسموح (20 ميجابايت).", reply_markup=admin_back_keyboard())
            ADMIN_PENDING.pop(admin_id, None)
            return
        temp_path = os.path.join(DATA_DIR, "restore_upload.tmp")
        try:
            info = bot.get_file(doc.file_id)
            payload = bot.download_file(info.file_path)
            if not payload or len(payload) > 20 * 1024 * 1024:
                raise ValueError("حجم الملف غير صالح")
            with open(temp_path, "wb") as out:
                out.write(payload)
            check = sqlite3.connect(temp_path)
            try:
                integrity = check.execute("PRAGMA integrity_check").fetchone()
                tables = {r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not integrity or integrity[0] != "ok":
                    raise ValueError("قاعدة البيانات تالفة")
                if not {"users", "settings"}.issubset(tables):
                    raise ValueError("الملف ليس نسخة احتياطية متوافقة مع البوت")
            finally:
                check.close()
            if os.path.exists(DB_FILE):
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                safety_copy = os.path.join(DATA_DIR, f"before_restore_{stamp}.sqlite3")
                with open(DB_FILE, "rb") as src, open(safety_copy, "wb") as dst:
                    dst.write(src.read())
            os.replace(temp_path, DB_FILE)
            ADMIN_PENDING.pop(admin_id, None)
            init_database()
            log_action(admin_id, "استعادة نسخة احتياطية", f"اسم الملف: {filename}")
            bot.send_message(message.chat.id,
                "✅ تمت استعادة النسخة الاحتياطية بنجاح.\n"
                "💾 تم الاحتفاظ بنسخة من قاعدة البيانات السابقة داخل مجلد data.",
                reply_markup=admin_back_keyboard())
        except Exception as exc:
            logging.exception("Backup restore failed")
            try:
                if os.path.exists(temp_path): os.remove(temp_path)
            except OSError:
                pass
            ADMIN_PENDING.pop(admin_id, None)
            bot.reply_to(message, f"❌ لم تتم الاستعادة: {exc}", reply_markup=admin_back_keyboard())

    def prayer_city_next(message):
        place=(message.text or "").strip()
        if not place or len(place)>100:
            bot.send_message(message.chat.id,"أرسل اسم مدينة ودولة صحيحًا.",reply_markup=home_keyboard(message.from_user.id)); return
        try:
            city=place.split(",")[0].strip()
            timings={}; date=""
            # AZAN.NET API: ابحث عن المدينة ثم اطلب مواقيتها.
            try:
                found=requests.get("https://azan.net/api/v1/cities/search",params={"q":city},headers=HTTP_HEADERS,timeout=15)
                found.raise_for_status(); search_data=found.json().get("data",[])
                if isinstance(search_data,dict): search_data=search_data.get("cities",[])
                city_id=(search_data[0].get("id") or search_data[0].get("city_id")) if search_data else None
                if city_id:
                    az=requests.get("https://azan.net/api/v1/prayer-times",params={"city_id":city_id},headers=HTTP_HEADERS,timeout=20)
                    az.raise_for_status(); azdata=az.json().get("data",{})
                    timings=azdata.get("times",{}); date=(azdata.get("date",{}) or {}).get("gregorian", "")
            except Exception:
                logging.info("AZAN.NET unavailable; falling back to AlAdhan")
            if not timings:
                response=requests.get("https://api.aladhan.com/v1/timingsByCity",params={"city":city,"country":place.split(",",1)[1].strip() if "," in place else "Egypt","method":5},headers=HTTP_HEADERS,timeout=20)
                response.raise_for_status(); payload=response.json(); timings=payload.get("data",{}).get("timings",{}); date=payload.get("data",{}).get("date",{}).get("readable","")
                names=[("الفجر","Fajr"),("الشروق","Sunrise"),("الظهر","Dhuhr"),("العصر","Asr"),("المغرب","Maghrib"),("العشاء","Isha")]
            else:
                names=[("الفجر","fajr"),("الشروق","sunrise"),("الظهر","dhuhr"),("العصر","asr"),("المغرب","maghrib"),("العشاء","isha")]
            body="\n".join(f"{ar}: {timings.get(en,'—')}" for ar,en in names)
            bot.send_message(message.chat.id,f"🕌 مواقيت الصلاة في {html.escape(place)}\n📅 {date}\n\n{body}",reply_markup=home_keyboard(message.from_user.id))
        except Exception:
            logging.exception("Prayer times request failed"); bot.send_message(message.chat.id,"تعذر جلب مواقيت الصلاة الآن. تحقق من اسم المدينة والدولة وحاول لاحقًا.",reply_markup=home_keyboard(message.from_user.id))

    def translate_next(message, target_language):
        source_text = (message.text or "").strip()
        if not source_text or source_text.startswith("/"):
            bot.send_message(message.chat.id, "لم أستلم نصًا صالحًا. افتح الترجمة وحاول مرة أخرى.", reply_markup=home_keyboard(message.from_user.id))
            return
        if len(source_text) > 4500:
            bot.send_message(message.chat.id, "النص طويل جدًا. أرسل نصًا أقل من 4500 حرف.", reply_markup=home_keyboard(message.from_user.id))
            return
        try:
            result = translate_text(source_text, target_language)
            bot.send_message(message.chat.id, f"🌐 الترجمة إلى {TRANSLATION_LANGUAGES[target_language]}:\n\n{result}", reply_markup=home_keyboard(message.from_user.id))
        except Exception:
            logging.exception("Translation request failed")
            bot.send_message(message.chat.id, "تعذرت الترجمة حاليًا. حاول مرة أخرى بعد قليل.", reply_markup=home_keyboard(message.from_user.id))

    @bot.message_handler(commands=["start", "menu"])
    def start(message):
        save_user(message.from_user)
        if is_banned(message.from_user.id) and not is_admin(message.from_user.id): return
        if not is_admin(message.from_user.id) and not subscription_is_ok(message.from_user.id):
            subscription_prompt(message.chat.id); return
        if get_language(message.from_user.id) == "en":
            welcome = setting_get("welcome_text", "").strip() or (
                "✨ Welcome to SAKINA BOT ✨\n\n"
                "📚 Hisn al-Muslim\n📝 Written Azkar\n"
                "🔊 Audio recitations when available\n❤️ Favorites and search\n"
                "🔔 Morning and evening reminders\n📿 Digital Tasbeeh\n\n"
                "Choose a service:"
            )
        else:
            custom_welcome = setting_get("welcome_text", "").strip()
            welcome = custom_welcome or (
                "✨ أهلاً بك في بوت سكينة | SAKINA BOT ✨\n\n"
                "📚 كتاب حصن المسلم كامل\n📝 أذكار مكتوبة بخط واضح\n"
                "🔊 تسجيلات صوتية عند توفرها\n❤️ المفضلة والبحث\n"
                "🔔 تذكير الصباح والمساء\n📿 مسبحة إلكترونية\n\n"
                "اختر الخدمة:"
            )
        bot.send_message(
            message.chat.id, welcome,
            reply_markup=home_keyboard(message.from_user.id)
        )

    @bot.message_handler(func=lambda m: bool(m.from_user and m.from_user.id not in AI_PENDING and not (m.content_type == "text" and (m.text or "").startswith("/"))), content_types=["text", "photo", "voice", "audio", "video", "document", "sticker", "animation", "video_note", "contact", "location"])
    def spam_guard_and_ai_fallback(message):
        uid = message.from_user.id
        if is_admin(uid) or uid in AI_PENDING:
            return
        now = time.time(); q = SPAM_TRACKER[uid]
        while q and now - q[0] > 60: q.popleft()
        q.append(now)
        if len(q) > 10:
            record_ban(uid, "حظر تلقائي بسبب السبام")
            bot.send_message(message.chat.id, "🚫 تم إيقاف حسابك تلقائيًا بسبب كثرة الرسائل خلال دقيقة واحدة.")
            log_action(0, "حظر تلقائي بسبب السبام", f"معرف المستخدم: {uid}")

    @bot.message_handler(commands=["search"])
    def search_command(message):
        query = message.text.partition(" ")[2].strip()
        if query:
            perform_search(message.chat.id, query)
        else:
            prompt = bot.send_message(message.chat.id, "اكتب كلمة البحث:")
            bot.register_next_step_handler(prompt, search_next)

    def search_next(message):
        if message.text:
            perform_search(message.chat.id, message.text)

    @bot.message_handler(func=lambda m: bool(m.from_user and m.from_user.id in AI_PENDING), content_types=["text"])
    def ai_chat_message(message):
        uid = message.from_user.id
        mode = AI_PENDING.get(uid, "ai")
        if not message.text or message.text.startswith("/"):
            return
        base = ENGLISH_AI_BASE if mode == "english" else AI_FREE_BASE
        system = "You are a helpful English conversation partner. Reply only in clear English and gently correct mistakes." if mode == "english" else "أنت مساعد ذكي مفيد. أجب بالعربية أو بلغة المستخدم، وكن واضحًا ومختصرًا."
        try:
            answer = ai_chat_request(base, message.text, AI_HISTORY[uid], system)
            AI_HISTORY[uid].extend([{"role":"user","content":message.text[:3000]}, {"role":"assistant","content":answer[:3500]}])
            AI_HISTORY[uid] = AI_HISTORY[uid][-12:]
            bot.send_message(message.chat.id, answer, reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("إنهاء المحادثة", callback_data="ai:stop")))
        except Exception:
            logging.exception("AI request failed")
            bot.send_message(message.chat.id, "تعذر الاتصال بخدمة الذكاء الاصطناعي الآن. حاول بعد قليل.")

    @bot.message_handler(commands=["help"])
    def help_command(message):
        bot.send_message(
            message.chat.id,
            "الأوامر المتاحة:\n"
            "/start - القائمة الرئيسية\n"
            "/search كلمة - البحث عن ذكر\n"
            "/help - المساعدة"
        )

    def save_custom_goal(message, dhikr_id):
        try:
            goal = int((message.text or "").strip())
            if not 1 <= goal <= 100000:
                raise ValueError
        except ValueError:
            bot.send_message(message.chat.id, "الهدف يجب أن يكون رقمًا من 1 إلى 100000.")
            return
        with db_connect() as db:
            db.execute("UPDATE tasbeeh_counters SET goal=? WHERE user_id=? AND dhikr_id=?",
                       (goal, message.from_user.id, dhikr_id))
        state = get_tasbeeh_state(message.from_user.id, dhikr_id)
        title = get_dhikr_title(message.from_user.id, dhikr_id)
        bot.send_message(message.chat.id, f"🎯 تم ضبط هدف {title} على {goal}.",
                         reply_markup=tasbeeh_counter_keyboard(dhikr_id, state))

    def save_custom_dhikr(message):
        title = (message.text or "").strip()
        if not title or title.startswith("/"):
            bot.send_message(message.chat.id, "لم يتم حفظ الذكر. أرسل نصًا صحيحًا من فضلك.")
            return
        title = title[:120]
        dhikr_id = "custom_" + str(int(time.time()))
        with db_connect() as db:
            db.execute("INSERT INTO custom_dhikr(user_id,dhikr_id,title) VALUES(?,?,?)",
                       (message.from_user.id, dhikr_id, title))
        get_tasbeeh_state(message.from_user.id, dhikr_id)
        bot.send_message(message.chat.id, "✅ تمت إضافة ذكرك الخاص.",
                         reply_markup=tasbeeh_menu_keyboard(message.from_user.id))

    @bot.message_handler(commands=["admin"])
    def admin_command(message):
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "⛔ هذه اللوحة مخصصة لمدير البوت فقط.")
            return
        total, new_today, active_today = admin_stats()
        bot.send_message(
            message.chat.id,
            "🛠 لوحة تحكم الأدمن\n━━━━━━━━━━━━━━━━\n"
            f"👥 إجمالي المستخدمين: {total}\n"
            f"🆕 مستخدمون جدد اليوم: {new_today}\n"
            f"🟢 نشطون اليوم: {active_today}\n\n"
            "اختر من القائمة:",
            reply_markup=admin_keyboard()
        )

    def save_reminder_time(message, kind):
        raw = (message.text or "").strip()
        try:
            datetime.strptime(raw, "%H:%M")
        except ValueError:
            bot.send_message(message.chat.id, "أرسل الوقت بصيغة 24 ساعة مثل 07:30 أو 19:45.")
            return
        column = "morning_time" if kind == "morning" else "evening_time"
        with db_connect() as db:
            db.execute(f"UPDATE users SET {column}=?, reminders=1 WHERE user_id=?", (raw, message.from_user.id))
        bot.send_message(message.chat.id, f"✅ تم ضبط تذكير {'الصباح' if kind == 'morning' else 'المساء'} على {raw}.",
                         reply_markup=home_keyboard(message.from_user.id))

    @bot.message_handler(content_types=["location"])
    def qibla_location(message):
        if not message.location:
            return
        bearing = qibla_bearing(message.location.latitude, message.location.longitude)
        bot.send_message(message.chat.id,
            f"🕌 اتجاه القبلة من موقعك: {bearing:.1f}° من الشمال باتجاه عقارب الساعة.\n"
            "استخدم بوصلة الهاتف، ووجّهها إلى هذه الدرجة. قد تتأثر الدقة بمعايرة البوصلة.",
            reply_markup=types.ReplyKeyboardRemove())
        bot.send_message(message.chat.id, "القائمة الرئيسية:", reply_markup=home_keyboard(message.from_user.id))
        if EXTRA_LOCATION:
            EXTRA_LOCATION(message)

    # معالج مستقل ومحدد لزر سجل العمليات، ويُسجّل قبل معالج الأزرار العام.
    @bot.callback_query_handler(func=lambda call: call.data == "adm:logs")
    def admin_logs_callback(call):
        try:
            if not is_admin(call.from_user.id):
                bot.answer_callback_query(call.id, "غير مصرح لك.", show_alert=True)
                return
            # يجب الرد على CallbackQuery فورًا قبل قراءة قاعدة البيانات.
            bot.answer_callback_query(call.id)
            with db_connect() as db:
                logs = db.execute(
                    "SELECT admin_id, action, details, created_at "
                    "FROM admin_logs ORDER BY id DESC LIMIT 20"
                ).fetchall()
            if not logs:
                body = "🧾 سجل العمليات\n\nلا توجد عمليات"
            else:
                entries = []
                for item in logs:
                    entry = (
                        f"🕒 الوقت: {item['created_at']}\n"
                        f"👤 الأدمن: {item['admin_id']}\n"
                        f"⚙️ العملية: {item['action']}"
                    )
                    if item["details"]:
                        entry += f"\n📌 التفاصيل: {item['details']}"
                    entries.append(entry)
                body = "🧾 آخر 20 عملية إدارية:\n\n" + "\n\n────────────\n\n".join(entries)
            bot.edit_message_text(
                body[:3900], call.message.chat.id, call.message.message_id,
                reply_markup=admin_back_keyboard()
            )
        except Exception:
            logging.exception("تعذر عرض سجل عمليات الأدمن")
            try:
                bot.answer_callback_query(call.id, "حدث خطأ أثناء تحميل السجل.", show_alert=True)
            except Exception:
                logging.exception("تعذر إرسال تنبيه خطأ سجل العمليات")

    @bot.callback_query_handler(func=lambda call: True)
    def callback_router(call):
        data = call.data or ""
        chat_id = call.message.chat.id
        user_id = call.from_user.id
        save_user(call.from_user)

        try:
            if is_banned(user_id) and not is_admin(user_id):
                bot.answer_callback_query(call.id); return
            if setting_get("maintenance", "0") == "1" and not is_admin(user_id):
                with db_connect() as db:
                    db.execute("INSERT OR IGNORE INTO maintenance_waiters(user_id) VALUES(?)", (user_id,))
                bot.answer_callback_query(call.id, "🛠️ البوت تحت الصيانة الآن، نرجع قريبًا بإذن الله", show_alert=True)
                return
            if data != "sub:check" and not is_admin(user_id) and not subscription_is_ok(user_id):
                bot.answer_callback_query(call.id, "اشترك في القنوات المطلوبة أولًا.", show_alert=True)
                return
            if data == "habit:today":
                bot.edit_message_text(habit_progress_text(user_id), chat_id, call.message.message_id,
                                      reply_markup=habit_progress_keyboard(user_id))
                bot.answer_callback_query(call.id)
            elif data == "habit:urge":
                action = random.choice(URGE_ACTIONS)
                urge_text = ("🆘 خذ لحظة واهدأ؛ الرغبة شعور مؤقت، ومش لازم تتصرف بناءً عليه.\n\n"
                             f"🎯 جرّب الآن: {action}\n\n"
                             "💚 أنت تتقدم بخطوات صغيرة، ومن حقك تتعامل مع نفسك برفق.\n"
                             "🤲 اللهم أعنّي على ذكرك وشكرك وحسن عبادتك، واصرف عني ما لا ينفعني.")
                keyboard = types.InlineKeyboardMarkup(row_width=2)
                keyboard.row(types.InlineKeyboardButton("🎯 ارجع لتحدي اليوم", callback_data="habit:today"),
                             types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(urge_text, chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)
            elif data == "habit:stats":
                keyboard = types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("🎯 تحدي اليوم", callback_data="habit:today"),
                                                              types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(habit_stats_text(user_id), chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)
            elif data.startswith("habit:done:"):
                task_index = int(data.rsplit(":", 1)[1])
                count, just_finished, all_done = habit_mark_task(user_id, task_index)
                bot.edit_message_text(habit_progress_text(user_id), chat_id, call.message.message_id,
                                      reply_markup=habit_progress_keyboard(user_id))
                bot.answer_callback_query(call.id, "تم تسجيل المهمة ✅")
                if just_finished:
                    bot.send_message(chat_id,
                        "🎉 أحسنت! أكملت مهام اليوم العشرين كلها.\n\n"
                        "🌱 كل يوم جديد فرصة طيبة، استمر برفق ومن غير ضغط.\n"
                        "🤲 اللهم ثبتنا على الخير وأعنّا على ما تحب وترضى.")
            elif data == "habit:noop":
                bot.answer_callback_query(call.id, "المهمة مكتملة بالفعل ☑️")
            elif data == "sub:check":
                if subscription_is_ok(user_id):
                    bot.answer_callback_query(call.id,"تم التحقق من اشتراكك ✅")
                    message_ids = PENDING_SUB_MESSAGES.pop(user_id, [])
                    if call.message.message_id not in message_ids:
                        message_ids.append(call.message.message_id)
                    for message_id in message_ids:
                        try:
                            bot.delete_message(chat_id, message_id)
                        except Exception:
                            pass
                    bot.send_message(chat_id,"✅ تم التحقق من اشتراكك في القنوات. تم فتح البوت.",reply_markup=home_keyboard(user_id))
                else: bot.answer_callback_query(call.id,"لم يكتمل الاشتراك في كل القنوات بعد.",show_alert=True)
            elif not is_admin(user_id) and not subscription_is_ok(user_id):
                bot.answer_callback_query(call.id,"اشترك في القنوات المطلوبة أولًا.",show_alert=True); return
            elif data.startswith("adm:") and not is_admin(user_id):
                bot.answer_callback_query(call.id,"غير مصرح لك.",show_alert=True); return
            if data == "adm:home":
                admin_home(chat_id,call.message.message_id); bot.answer_callback_query(call.id)
            elif data.startswith("voice:review:"):
                if not is_admin(user_id):
                    bot.answer_callback_query(call.id, "هذا الإجراء للمطوّر فقط.", show_alert=True)
                    return
                _, _, result, target_id = data.split(":", 3)
                target_id = int(target_id)
                if result == "good":
                    bot.send_message(target_id, "🌟 تمت مراجعة تسجيلك، أحسنت! شكرًا لمشاركتك.")
                    bot.edit_message_text("✅ تم تسجيل نتيجة التقييم: صوت جيد.", chat_id, call.message.message_id)
                else:
                    bot.send_message(target_id, "🎙 تمت مراجعة تسجيلك. يمكنك إعادة التسجيل وإرساله للمراجعة مرة أخرى.")
                    bot.edit_message_text("🔁 تم إرسال طلب إعادة التسجيل للمستخدم.", chat_id, call.message.message_id)
                bot.answer_callback_query(call.id, "تم إرسال النتيجة.")
            elif data == "adm:habitstats":
                bot.edit_message_text(habit_admin_stats_text(), chat_id, call.message.message_id, reply_markup=admin_back_keyboard())
                bot.answer_callback_query(call.id)
            elif data == "adm:stats":
                total,today_n,week,active,blocked=user_count_stats()
                bot.edit_message_text(f"📊 إحصائيات البوت\\n\\n👥 إجمالي المستخدمين: {total}\\n🆕 الجدد اليوم: {today_n}\\n📅 الجدد آخر 7 أيام: {week}\\n🟢 النشطون آخر 24 ساعة: {active}\n🚫 من حظروا البوت (تم رصدهم): {blocked}",chat_id,call.message.message_id,reply_markup=admin_back_keyboard()); bot.answer_callback_query(call.id)
            elif data == "adm:broadcast":
                ADMIN_PENDING[user_id]={"kind":"broadcast"}; bot.send_message(chat_id,"📢 أرسل نص الإذاعة أو صورة مع وصف.",reply_markup=admin_back_keyboard()); bot.answer_callback_query(call.id)
            elif data == "adm:bc_yes":
                st=ADMIN_PENDING.get(user_id,{})
                if st.get("kind")!="broadcast_confirm": bot.answer_callback_query(call.id,"لا توجد إذاعة معلقة."); return
                payload=st["payload"]; ADMIN_PENDING.pop(user_id,None); admin_log(user_id, "بدء إذاعة فورية"); bot.answer_callback_query(call.id,"بدأ إرسال الإذاعة")
                threading.Thread(target=broadcast_send,args=(user_id,payload),daemon=True).start()
            elif data == "adm:bc_no":
                ADMIN_PENDING.pop(user_id,None); bot.edit_message_text("❌ تم إلغاء الإذاعة.",chat_id,call.message.message_id,reply_markup=admin_back_keyboard()); bot.answer_callback_query(call.id)
            elif data in ("adm:message","adm:ban","adm:unban"):
                kind={"adm:message":"message_id","adm:ban":"ban_id","adm:unban":"unban_id"}[data]; ADMIN_PENDING[user_id]={"kind":kind}
                prompt={"message_id":"أرسل ID المستخدم الذي تريد مراسلته.","ban_id":"أرسل ID المستخدم المراد حظره.","unban_id":"أرسل ID المستخدم الذي تريد رفع الحظر عنه."}[kind]
                bot.send_message(chat_id,prompt,reply_markup=admin_back_keyboard()); bot.answer_callback_query(call.id)
            elif data.startswith("adm:banned:"):
                if not is_owner(user_id):
                    bot.answer_callback_query(call.id, "القائمة متاحة للمالك فقط.", show_alert=True)
                    return
                try:
                    page = max(0, int(data.rsplit(":", 1)[1]))
                    page_size = 10
                    with db_connect() as db:
                        total = db.execute("SELECT COUNT(*) FROM banned_users").fetchone()[0]
                        # عرض آخر 30 محظورًا فقط، مقسمة إلى 10 في الصفحة.
                        rows = db.execute("""SELECT user_id,username,banned_at,reason
                            FROM banned_users ORDER BY banned_at DESC, user_id DESC LIMIT 30""").fetchall()
                    page_rows = rows[page * page_size:(page + 1) * page_size]
                    kb = types.InlineKeyboardMarkup(row_width=1)
                    lines = [f"🚫 قائمة المحظورين (المعروض من آخر 30) — الإجمالي: {total}"]
                    for index, row in enumerate(page_rows, start=page * page_size + 1):
                        username = ("@" + row["username"]) if row["username"] else "بدون يوزر"
                        lines.append(
                            f"\n{index}. 🆔 <code>{row['user_id']}</code>"
                            f"\n👤 {html.escape(username)}"
                            f"\n🕒 {html.escape(row['banned_at'] or 'غير محدد')}"
                            f"\n📌 السبب: {html.escape(row['reason'] or 'غير محدد')}"
                        )
                        kb.add(types.InlineKeyboardButton(
                            f"🔓 رفع حظر {row['user_id']}",
                            callback_data=f"adm:unbanone:{row['user_id']}:{page}"
                        ))
                    if not rows:
                        body = "🚫 قائمة المحظورين\n\nلا يوجد محظورين"
                    else:
                        body = "\n".join(lines)
                        if page > 0:
                            kb.add(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"adm:banned:{page-1}"))
                        if (page + 1) * page_size < min(len(rows), 30):
                            kb.add(types.InlineKeyboardButton("التالي ➡️", callback_data=f"adm:banned:{page+1}"))
                    kb.add(types.InlineKeyboardButton("↩️ رجوع للوحة", callback_data="adm:home"))
                    bot.answer_callback_query(call.id)
                    bot.edit_message_text(body[:3900], chat_id, call.message.message_id,
                                          reply_markup=kb, parse_mode="HTML")
                except Exception:
                    logging.exception("تعذر عرض قائمة المحظورين")
                    bot.answer_callback_query(call.id, "حدث خطأ أثناء عرض المحظورين.", show_alert=True)
            elif data.startswith("adm:unbanone:"):
                if not is_owner(user_id):
                    bot.answer_callback_query(call.id, "رفع الحظر من هذه القائمة للمالك فقط.", show_alert=True)
                    return
                try:
                    parts = data.split(":")
                    target = int(parts[2])
                    page = int(parts[3]) if len(parts) > 3 else 0
                    remove_ban(target)
                    log_action(user_id, "رفع حظر مستخدم", f"معرف المستخدم: {target}")
                    bot.answer_callback_query(call.id, "تم رفع الحظر")
                    # إعادة تحميل الصفحة نفسها بعد إزالة المستخدم.
                    with db_connect() as db:
                        total = db.execute("SELECT COUNT(*) FROM banned_users").fetchone()[0]
                        rows = db.execute("""SELECT user_id,username,banned_at,reason
                            FROM banned_users ORDER BY banned_at DESC,user_id DESC LIMIT 30""").fetchall()
                    page_size = 10
                    if page * page_size >= len(rows) and page > 0:
                        page -= 1
                    page_rows = rows[page * page_size:(page + 1) * page_size]
                    kb = types.InlineKeyboardMarkup(row_width=1)
                    lines = [f"🚫 قائمة المحظورين (المعروض من آخر 30) — الإجمالي: {total}"]
                    for index, row in enumerate(page_rows, start=page * page_size + 1):
                        username = ("@" + row["username"]) if row["username"] else "بدون يوزر"
                        lines.append(f"\n{index}. 🆔 <code>{row['user_id']}</code>\n👤 {html.escape(username)}\n🕒 {html.escape(row['banned_at'] or 'غير محدد')}\n📌 السبب: {html.escape(row['reason'] or 'غير محدد')}")
                        kb.add(types.InlineKeyboardButton(f"🔓 رفع حظر {row['user_id']}", callback_data=f"adm:unbanone:{row['user_id']}:{page}"))
                    if not rows:
                        body = "🚫 قائمة المحظورين\n\nلا يوجد محظورين"
                    else:
                        body = "\n".join(lines)
                        if page > 0:
                            kb.add(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"adm:banned:{page-1}"))
                        if (page + 1) * page_size < min(len(rows), 30):
                            kb.add(types.InlineKeyboardButton("التالي ➡️", callback_data=f"adm:banned:{page+1}"))
                    kb.add(types.InlineKeyboardButton("↩️ رجوع للوحة", callback_data="adm:home"))
                    bot.edit_message_text(body[:3900], chat_id, call.message.message_id, reply_markup=kb, parse_mode="HTML")
                except Exception:
                    logging.exception("تعذر رفع الحظر من قائمة المحظورين")
                    bot.answer_callback_query(call.id, "حدث خطأ أثناء رفع الحظر.", show_alert=True)
            elif data == "adm:warn":
                ADMIN_PENDING[user_id]={"kind":"warn_id"}
                bot.send_message(chat_id,"⚠️ أرسل Telegram ID للمستخدم الذي تريد تحذيره.",reply_markup=admin_back_keyboard())
                bot.answer_callback_query(call.id)
            elif data == "adm:admins":
                if not is_owner(user_id):
                    bot.answer_callback_query(call.id, "إدارة الأدمن متاحة للمالك فقط.", show_alert=True); return
                admins = sorted(managed_admin_ids())
                kb = types.InlineKeyboardMarkup(row_width=1)
                kb.add(types.InlineKeyboardButton("➕ إضافة أدمن", callback_data="adm:adminadd"))
                for aid in admins:
                    kb.add(types.InlineKeyboardButton(f"🗑 حذف الأدمن {aid}", callback_data=f"adm:adminremove:{aid}"))
                kb.add(types.InlineKeyboardButton("↩️ رجوع للوحة الأدمن", callback_data="adm:home"))
                details = f"🛡 إدارة الأدمن\n\nالمالك: {OWNER_ID}\nالأدمن الإضافيون: {len(admins)}/9\n" + ("\n".join(str(x) for x in admins) if admins else "لا يوجد أدمن إضافيون")
                bot.edit_message_text(details, chat_id, call.message.message_id, reply_markup=kb)
                bot.answer_callback_query(call.id)
            elif data == "adm:adminadd":
                if not is_owner(user_id):
                    bot.answer_callback_query(call.id, "للمالك فقط.", show_alert=True); return
                if len(managed_admin_ids()) >= 9:
                    bot.answer_callback_query(call.id, "وصلت للحد الأقصى: 9 أدمن إضافيين.", show_alert=True); return
                ADMIN_PENDING[user_id] = {"kind": "admin_add"}
                bot.send_message(chat_id, "أرسل Telegram ID للشخص الذي تريد إضافته أدمن.", reply_markup=admin_back_keyboard())
                bot.answer_callback_query(call.id)
            elif data.startswith("adm:adminremove:"):
                if not is_owner(user_id):
                    bot.answer_callback_query(call.id, "للمالك فقط.", show_alert=True); return
                target = int(data.rsplit(":", 1)[1])
                admins = managed_admin_ids(); admins.discard(target)
                setting_set("admins", json.dumps(sorted(admins)))
                log_action(user_id, "حذف أدمن", f"معرف الأدمن المحذوف: {target}")
                bot.answer_callback_query(call.id, "تم حذف صلاحية الأدمن.")
                admins = sorted(admins); kb = types.InlineKeyboardMarkup(row_width=1)
                kb.add(types.InlineKeyboardButton("➕ إضافة أدمن", callback_data="adm:adminadd"))
                for aid in admins:
                    kb.add(types.InlineKeyboardButton(f"🗑 حذف الأدمن {aid}", callback_data=f"adm:adminremove:{aid}"))
                kb.add(types.InlineKeyboardButton("↩️ رجوع للوحة الأدمن", callback_data="adm:home"))
                bot.edit_message_text(f"🛡 إدارة الأدمن\nالأدمن الإضافيون: {len(admins)}/9", chat_id, call.message.message_id, reply_markup=kb)
            elif data == "adm:sub":
                enabled=setting_get("force_sub","0")=="1"; channels=json.loads(setting_get("force_channels","[]"))
                kb=types.InlineKeyboardMarkup(row_width=2); kb.row(types.InlineKeyboardButton("➕ إضافة قناة",callback_data="adm:subadd"),types.InlineKeyboardButton("🗑 حذف قناة",callback_data="adm:subdel"))
                kb.add(types.InlineKeyboardButton("⏸ إيقاف الاشتراك" if enabled else "▶️ تشغيل الاشتراك",callback_data="adm:subtoggle")); kb.add(types.InlineKeyboardButton("↩️ رجوع",callback_data="adm:home"))
                bot.edit_message_text("🔗 الاشتراك الإجباري\\nالحالة: "+("مفعل" if enabled else "متوقف")+"\\nالقنوات: "+(", ".join(channels) or "لا توجد"),chat_id,call.message.message_id,reply_markup=kb); bot.answer_callback_query(call.id)
            elif data == "adm:subadd":
                ADMIN_PENDING[user_id]={"kind":"channel_add"}; bot.send_message(chat_id,"أرسل معرف القناة مثل @channelname.",reply_markup=admin_back_keyboard()); bot.answer_callback_query(call.id)
            elif data == "adm:subdel":
                channels=json.loads(setting_get("force_channels","[]")); kb=types.InlineKeyboardMarkup()
                for ch in channels: kb.add(types.InlineKeyboardButton("🗑 "+ch,callback_data="adm:subremove:"+ch[1:]))
                kb.add(types.InlineKeyboardButton("↩️ رجوع",callback_data="adm:sub")); bot.edit_message_text("اختر القناة المراد حذفها:",chat_id,call.message.message_id,reply_markup=kb); bot.answer_callback_query(call.id)
            elif data.startswith("adm:subremove:"):
                name="@"+data.split(":",2)[2]; channels=json.loads(setting_get("force_channels","[]")); channels=[x for x in channels if x!=name]; setting_set("force_channels",json.dumps(channels)); log_action(user_id, "حذف قناة اشتراك", name); bot.answer_callback_query(call.id,"تم الحذف"); admin_home(chat_id,call.message.message_id)
            elif data == "adm:subtoggle":
                setting_set("force_sub","0" if setting_get("force_sub","0")=="1" else "1"); log_action(user_id, "تغيير حالة الاشتراك الإجباري", f"الحالة الجديدة: {setting_get('force_sub','0')}"); bot.answer_callback_query(call.id,"تم تحديث الحالة");
                channels=json.loads(setting_get("force_channels","[]")); enabled=setting_get("force_sub","0")=="1"; kb=types.InlineKeyboardMarkup(row_width=2); kb.row(types.InlineKeyboardButton("➕ إضافة قناة",callback_data="adm:subadd"),types.InlineKeyboardButton("🗑 حذف قناة",callback_data="adm:subdel")); kb.add(types.InlineKeyboardButton("⏸ إيقاف الاشتراك" if enabled else "▶️ تشغيل الاشتراك",callback_data="adm:subtoggle")); kb.add(types.InlineKeyboardButton("↩️ رجوع",callback_data="adm:home")); bot.edit_message_text("🔗 الاشتراك الإجباري\\nالحالة: "+("مفعل" if enabled else "متوقف")+"\\nالقنوات: "+(", ".join(channels) or "لا توجد"),chat_id,call.message.message_id,reply_markup=kb)
            elif data == "adm:prayerpub":
                enabled = setting_get("prayer_publish_enabled", "1") == "1"
                channels = prayer_targets()
                city = setting_get("prayer_city", "Cairo")
                country = setting_get("prayer_country", "Egypt")
                kb = types.InlineKeyboardMarkup(row_width=2)
                kb.row(types.InlineKeyboardButton("➕ إضافة قناة نشر", callback_data="adm:prayeradd"),
                       types.InlineKeyboardButton("🗑 حذف قناة", callback_data="adm:prayerdel"))
                kb.add(types.InlineKeyboardButton("📍 تغيير المدينة", callback_data="adm:prayercity"))
                kb.add(types.InlineKeyboardButton("⏸ إيقاف النشر" if enabled else "▶️ تشغيل النشر", callback_data="adm:prayertoggle"))
                kb.add(types.InlineKeyboardButton("↩️ رجوع للوحة الأدمن", callback_data="adm:home"))
                details = ("🕌 إعدادات النشر التلقائي\n\n"
                           f"الحالة: {'مفعل' if enabled else 'متوقف'}\n"
                           f"المدينة: {city}, {country}\n"
                           f"قنوات النشر: {', '.join(channels) if channels else 'لا توجد قنوات'}\n\n"
                           "سيتم إرسال جدول الصلاة يوميًا، وصوت الأذان عند كل صلاة إلى القنوات المضافة وجميع مستخدمي البوت.")
                bot.edit_message_text(details, chat_id, call.message.message_id, reply_markup=kb)
                bot.answer_callback_query(call.id)
            elif data == "adm:prayeradd":
                ADMIN_PENDING[user_id] = {"kind": "prayer_channel_add"}
                bot.send_message(chat_id, "أرسل معرف قناة النشر مثل @MyChannel. يجب أن يكون البوت مشرفًا وله صلاحية النشر.", reply_markup=admin_back_keyboard())
                bot.answer_callback_query(call.id)
            elif data == "adm:prayerdel":
                channels = prayer_targets()
                kb = types.InlineKeyboardMarkup(row_width=1)
                for index, channel in enumerate(channels):
                    kb.add(types.InlineKeyboardButton("🗑 " + channel, callback_data=f"adm:prayerremove:{index}"))
                kb.add(types.InlineKeyboardButton("↩️ رجوع", callback_data="adm:prayerpub"))
                bot.edit_message_text("اختر قناة النشر المراد حذفها:", chat_id, call.message.message_id, reply_markup=kb)
                bot.answer_callback_query(call.id)
            elif data.startswith("adm:prayerremove:"):
                try:
                    index = int(data.rsplit(":", 1)[1])
                    channels = prayer_targets()
                    removed = channels.pop(index)
                    setting_set("prayer_publish_channels", json.dumps(channels, ensure_ascii=False))
                    log_action(user_id, "حذف قناة نشر الصلاة", removed)
                    bot.answer_callback_query(call.id, "تم حذف القناة")
                    data = "adm:prayerpub"
                    enabled = setting_get("prayer_publish_enabled", "1") == "1"
                    kb = types.InlineKeyboardMarkup(row_width=2)
                    kb.row(types.InlineKeyboardButton("➕ إضافة قناة نشر", callback_data="adm:prayeradd"), types.InlineKeyboardButton("🗑 حذف قناة", callback_data="adm:prayerdel"))
                    kb.add(types.InlineKeyboardButton("📍 تغيير المدينة", callback_data="adm:prayercity"))
                    kb.add(types.InlineKeyboardButton("⏸ إيقاف النشر" if enabled else "▶️ تشغيل النشر", callback_data="adm:prayertoggle"))
                    kb.add(types.InlineKeyboardButton("↩️ رجوع للوحة الأدمن", callback_data="adm:home"))
                    bot.edit_message_text("🕌 إعدادات النشر التلقائي\n\n" + "\n".join(channels or ["لا توجد قنوات"]) + "\n\nيصل النشر أيضًا إلى مستخدمي البوت.", chat_id, call.message.message_id, reply_markup=kb)
                except Exception:
                    bot.answer_callback_query(call.id, "تعذر حذف القناة", show_alert=True)
            elif data == "adm:prayercity":
                ADMIN_PENDING[user_id] = {"kind": "prayer_city"}
                bot.send_message(chat_id, "أرسل المدينة والدولة بهذا الشكل: Cairo, Egypt", reply_markup=admin_back_keyboard())
                bot.answer_callback_query(call.id)
            elif data == "adm:prayertoggle":
                setting_set("prayer_publish_enabled", "0" if setting_get("prayer_publish_enabled", "1") == "1" else "1")
                log_action(user_id, "تغيير حالة النشر التلقائي لمواقيت الصلاة", f"الحالة الجديدة: {setting_get('prayer_publish_enabled','1')}")
                bot.answer_callback_query(call.id, "تم تحديث الحالة")
                enabled = setting_get("prayer_publish_enabled", "1") == "1"
                channels = prayer_targets()
                kb = types.InlineKeyboardMarkup(row_width=2)
                kb.row(types.InlineKeyboardButton("➕ إضافة قناة نشر", callback_data="adm:prayeradd"), types.InlineKeyboardButton("🗑 حذف قناة", callback_data="adm:prayerdel"))
                kb.add(types.InlineKeyboardButton("📍 تغيير المدينة", callback_data="adm:prayercity"))
                kb.add(types.InlineKeyboardButton("⏸ إيقاف النشر" if enabled else "▶️ تشغيل النشر", callback_data="adm:prayertoggle"))
                kb.add(types.InlineKeyboardButton("↩️ رجوع للوحة الأدمن", callback_data="adm:home"))
                bot.edit_message_text(f"🕌 إعدادات النشر التلقائي\nالحالة: {'مفعل' if enabled else 'متوقف'}\nالمدينة: {setting_get('prayer_city','Cairo')}, {setting_get('prayer_country','Egypt')}\nالقنوات: {', '.join(channels) if channels else 'لا توجد'}", chat_id, call.message.message_id, reply_markup=kb)
            elif data == "adm:backup":
                try:
                    with open(DB_FILE,"rb") as f: bot.send_document(chat_id,f,visible_file_name="sakina_backup.sqlite3",caption="💾 نسخة احتياطية من قاعدة البيانات",reply_markup=admin_back_keyboard())
                    log_action(user_id, "تنزيل نسخة احتياطية", "تم إرسال ملف قاعدة البيانات")
                except Exception:
                    logging.exception("Admin database backup failed")
                    bot.send_message(chat_id,"تعذر إنشاء النسخة الاحتياطية.",reply_markup=admin_back_keyboard())
                bot.answer_callback_query(call.id)
            elif data == "adm:backup_upload":
                if not is_admin(user_id):
                    bot.answer_callback_query(call.id, "غير مصرح لك.", show_alert=True)
                    return
                ADMIN_PENDING[user_id] = {"kind": "backup_upload"}
                kb = types.InlineKeyboardMarkup()
                kb.add(types.InlineKeyboardButton("↩️ إلغاء والعودة", callback_data="adm:home"))
                bot.send_message(chat_id,
                    "📤 أرسل ملف قاعدة البيانات الاحتياطية بصيغة .sqlite أو .sqlite3 أو .db.\n"
                    "سيتم فحص الملف أولًا، وحفظ نسخة من قاعدة البيانات الحالية قبل الاستعادة.",
                    reply_markup=kb)
                bot.answer_callback_query(call.id)
            elif data == "adm:broadcast_buttons":
                ADMIN_PENDING[user_id] = {"kind": "broadcast_button_label", "buttons": []}
                bot.send_message(chat_id, "ابدأ بإضافة أزرار الروابط: أرسل اسم الزر ثم رابطه. بعد الانتهاء اضغط (انتهيت)، ثم أرسل نص البث.", reply_markup=admin_back_keyboard())
                bot.answer_callback_query(call.id)
            elif data == "adm:bcbutton:add":
                st = ADMIN_PENDING.get(user_id, {})
                st["kind"] = "broadcast_button_label"
                bot.send_message(chat_id, "أرسل اسم الزر.")
                bot.answer_callback_query(call.id)
            elif data == "adm:bcbutton:done":
                st = ADMIN_PENDING.get(user_id, {})
                st["kind"] = "broadcast"
                bot.send_message(chat_id, "أرسل نص البث لإظهار المعاينة مع الأزرار.")
                bot.answer_callback_query(call.id)
            elif data == "adm:schedule":
                ADMIN_PENDING[user_id] = {"kind": "schedule_text", "buttons": []}
                bot.send_message(chat_id, "أرسل نص الإذاعة المجدولة.", reply_markup=admin_back_keyboard())
                bot.answer_callback_query(call.id)
            elif data == "adm:welcome":
                ADMIN_PENDING[user_id] = {"kind": "welcome_text"}
                bot.send_message(chat_id, "أرسل رسالة الترحيب الجديدة. سيتم حفظها كما هي.", reply_markup=admin_back_keyboard())
                bot.answer_callback_query(call.id)
            elif data == "adm:logs":
                # الزر adm:logs محمي بفحص is_admin في بداية callback_router.
                bot.answer_callback_query(call.id)
                with db_connect() as db:
                    logs = db.execute(
                        "SELECT admin_id, action, details, created_at FROM admin_logs ORDER BY id DESC LIMIT 20"
                    ).fetchall()
                if logs:
                    lines = []
                    for row in logs:
                        detail = (row["details"] or "").strip()
                        line = (f"🕒 {row['created_at']}\n"
                                f"👤 الأدمن: {row['admin_id']}\n"
                                f"⚙️ العملية: {row['action']}")
                        if detail:
                            line += f"\n📌 التفاصيل: {detail}"
                        lines.append(line)
                    body = "🧾 آخر 20 عملية إدارية:\n\n" + "\n\n────────────\n\n".join(lines)
                else:
                    body = "🧾 سجل العمليات\n\nلا توجد عمليات"
                bot.edit_message_text(body[:3900], chat_id, call.message.message_id, reply_markup=admin_back_keyboard())
            elif data == "adm:spaminfo":
                bot.answer_callback_query(call.id, "الحماية تحظر تلقائيًا بعد أكثر من 10 رسائل نصية خلال 60 ثانية.", show_alert=True)
            elif data == "adm:csv":
                if not is_owner(user_id):
                    bot.answer_callback_query(call.id, "تصدير المستخدمين متاح للمالك فقط.", show_alert=True)
                    return
                try:
                    bot.answer_callback_query(call.id)
                    with db_connect() as db:
                        rows = db.execute(
                            "SELECT user_id, username, first_name, joined_at FROM users ORDER BY joined_at, user_id"
                        ).fetchall()
                    if not rows:
                        bot.send_message(chat_id, "لا يوجد مستخدمين", reply_markup=admin_back_keyboard())
                    else:
                        text_buffer = io.StringIO(newline="")
                        writer = csv.writer(text_buffer)
                        writer.writerow(["user_id", "username", "first_name", "joined_at"])
                        writer.writerows([[row["user_id"], row["username"] or "",
                                           row["first_name"] or "", row["joined_at"] or ""] for row in rows])
                        file_buffer = io.BytesIO(text_buffer.getvalue().encode("utf-8-sig"))
                        file_buffer.name = "users.csv"
                        file_buffer.seek(0)
                        bot.send_document(chat_id, file_buffer, visible_file_name="users.csv",
                                           caption="📄 تصدير المستخدمين CSV", reply_markup=admin_back_keyboard())
                        log_action(user_id, "تصدير المستخدمين CSV", f"عدد السجلات: {len(rows)}")
                except Exception:
                    logging.exception("تعذر تصدير المستخدمين CSV")
                    bot.send_message(chat_id, "حدث خطأ أثناء تصدير ملف المستخدمين.", reply_markup=admin_back_keyboard())
            elif data == "adm:maintenance":
                current = setting_get("maintenance", "0") == "1"
                new_state = "0" if current else "1"
                setting_set("maintenance", new_state)
                log_action(user_id, "إيقاف الصيانة" if current else "تفعيل الصيانة", f"الحالة الجديدة: {'متوقف' if current else 'مفعل'}")
                if current:
                    maintenance_notify_waiters()
                bot.edit_message_text(
                    "🛠 وضع الصيانة: " + ("🟢 البوت شغال" if current else "🔴 الصيانة مفعّلة"),
                    chat_id, call.message.message_id, reply_markup=admin_panel_keyboard()
                )
                bot.answer_callback_query(call.id, "تم تحديث حالة الصيانة ✅")
            elif data == "language:home":
                keyboard = types.InlineKeyboardMarkup(row_width=2)
                keyboard.row(
                    types.InlineKeyboardButton("🇸🇦 العربية", callback_data="language:set:ar"),
                    types.InlineKeyboardButton("🇬🇧 English", callback_data="language:set:en")
                )
                keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text("🌍 اختر لغة واجهة البوت:", chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data.startswith("language:set:"):
                chosen = data.split(":")[-1]
                set_language(user_id, chosen)
                message_text = "Language saved. Choose a service:" if chosen == "en" else "✅ تم حفظ اللغة. اختر الخدمة:"
                bot.edit_message_text(message_text, chat_id, call.message.message_id, reply_markup=home_keyboard(user_id))
                bot.answer_callback_query(call.id)

            elif data == "translate:home":
                keyboard = types.InlineKeyboardMarkup(row_width=2)
                rows = list(TRANSLATION_LANGUAGES.items())
                for i in range(0, len(rows), 2):
                    keyboard.row(*[types.InlineKeyboardButton(name, callback_data=f"translate:to:{code}") for code, name in rows[i:i+2]])
                keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text("🌐 اختر لغة الترجمة. سيتم اكتشاف لغة النص تلقائيًا:", chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data.startswith("translate:to:"):
                target = data.split(":")[-1]
                if target not in TRANSLATION_LANGUAGES:
                    bot.answer_callback_query(call.id, "لغة غير مدعومة.", show_alert=True)
                    return
                prompt = bot.send_message(chat_id, f"🌐 أرسل النص لترجمته إلى {TRANSLATION_LANGUAGES[target]}:")
                bot.register_next_step_handler(prompt, lambda message, code=target: translate_next(message, code))
                bot.answer_callback_query(call.id, "أرسل النص في رسالة جديدة.")

            elif data == "admin:home":
                if not is_admin(user_id):
                    bot.answer_callback_query(call.id, "غير مصرح لك.", show_alert=True)
                    return
                total, new_today, active_today = admin_stats()
                bot.edit_message_text(
                    "🛠 لوحة تحكم الأدمن\n━━━━━━━━━━━━━━━━\n"
                    f"👥 إجمالي المستخدمين: {total}\n"
                    f"🆕 مستخدمون جدد اليوم: {new_today}\n"
                    f"🟢 نشطون اليوم: {active_today}\n\n"
                    "اختر من القائمة:",
                    chat_id, call.message.message_id,
                    reply_markup=admin_keyboard()
                )
                bot.answer_callback_query(call.id)

            elif data.startswith("admin:users:"):
                if not is_admin(user_id):
                    bot.answer_callback_query(call.id, "غير مصرح لك.", show_alert=True)
                    return
                page = max(0, int(data.split(":")[2]))
                rows = admin_users(page)
                total = admin_user_count()
                keyboard = types.InlineKeyboardMarkup(row_width=1)
                for row in rows:
                    display_name = row["first_name"] or "بدون اسم"
                    username = "@" + row["username"] if row["username"] else "بدون يوزر"
                    keyboard.add(types.InlineKeyboardButton(
                        f"👤 {display_name[:22]} | {username[:20]}",
                        callback_data=f"admin:user:{row['user_id']}"
                    ))
                nav = []
                if page > 0:
                    nav.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"admin:users:{page-1}"))
                if (page + 1) * PAGE_SIZE < total:
                    nav.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"admin:users:{page+1}"))
                if nav:
                    keyboard.row(*nav)
                keyboard.add(types.InlineKeyboardButton("🔙 لوحة الأدمن", callback_data="adm:home"))
                bot.edit_message_text(
                    f"👥 قائمة المستخدمين\nالعدد الكلي: {total}\nالصفحة: {page+1}",
                    chat_id, call.message.message_id, reply_markup=keyboard
                )
                bot.answer_callback_query(call.id)

            elif data.startswith("admin:user:"):
                if not is_admin(user_id):
                    bot.answer_callback_query(call.id, "غير مصرح لك.", show_alert=True)
                    return
                target_id = int(data.split(":")[2])
                target = get_user(target_id)
                if not target:
                    bot.answer_callback_query(call.id, "المستخدم غير موجود.")
                    return
                username = "@" + target["username"] if target["username"] else "غير محدد"
                details = (
                    "👤 بيانات المستخدم\n━━━━━━━━━━━━━━━━\n"
                    f"📝 الاسم: {target['first_name'] or 'غير محدد'}\n"
                    f"🔗 اليوزر: {username}\n"
                    f"🆔 ID: {target['user_id']}\n"
                    f"📅 أول دخول: {target['joined_at'] or 'غير متاح'}\n"
                    f"🕒 آخر نشاط: {target['last_seen'] or 'غير متاح'}\n"
                    f"🔔 التذكير: {'مفعّل' if target['reminders'] else 'متوقف'}"
                )
                keyboard = types.InlineKeyboardMarkup()
                keyboard.add(types.InlineKeyboardButton("⬅️ رجوع للمستخدمين", callback_data="admin:users:0"))
                bot.edit_message_text(details, chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data == "home":
                bot.edit_message_text(
                    "🌿 القائمة الرئيسية\nاختر الخدمة:",
                    chat_id, call.message.message_id,
                    reply_markup=home_keyboard(user_id)
                )

            elif data in ("ai:home", "english:home"):
                mode = "english" if data == "english:home" else "ai"
                AI_PENDING[user_id] = mode
                AI_HISTORY[user_id] = []
                title = "💬 English chat\nSend a message in English to practice conversation." if mode == "english" else "🤖 AI\nأرسل سؤالك أو ما تريد المساعدة فيه."
                kb = types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("إنهاء المحادثة", callback_data="ai:stop"), types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.send_message(chat_id, title, reply_markup=kb)
                bot.answer_callback_query(call.id)
            elif data == "ai:stop":
                AI_PENDING.pop(user_id, None); AI_HISTORY.pop(user_id, None)
                bot.send_message(chat_id, "تم إنهاء المحادثة.", reply_markup=home_keyboard(user_id))
                bot.answer_callback_query(call.id)
            elif data.startswith("quran:fullsurah:list:"):
                page = int(data.split(":")[-1])
                bot.edit_message_text("🎧 اختر السورة للاستماع إليها كاملة عبر تلاوات الآيات من Al Furqan:", chat_id, call.message.message_id, reply_markup=quran_chapters_keyboard("full", page))
                bot.answer_callback_query(call.id)
            elif data.startswith("quran:full:"):
                _, _, surah_id, ayah = data.split(":")
                surah_id, ayah = int(surah_id), int(ayah)
                try:
                    chapters = quran_chapters(); chapter = next(x for x in chapters if x["id"] == surah_id)
                    reciters = quran_reciters()
                    kb = types.InlineKeyboardMarkup(row_width=2)
                    for rec in reciters[:20]:
                        rid = str(rec.get("id", "")); rname = rec.get("arabicName") or rec.get("name") or rid
                        if rid: kb.add(types.InlineKeyboardButton(rname[:55], callback_data=f"quran:fullplay:{surah_id}:{rid}:1"))
                    kb.add(types.InlineKeyboardButton("🔙 اختيار سورة", callback_data="quran:fullsurah:list:0"))
                    bot.edit_message_text(f"🎙 اختر القارئ لسورة {chapter['name_arabic']} كاملة:", chat_id, call.message.message_id, reply_markup=kb)
                except Exception:
                    bot.send_message(chat_id, "تعذر تحميل قائمة القراء.")
                bot.answer_callback_query(call.id)
            elif data.startswith("quran:fullplay:"):
                _, _, sid, rid, ayah = data.split(":"); sid=int(sid); ayah=int(ayah)
                try:
                    chapters=quran_chapters(); chapter=next(x for x in chapters if x["id"]==sid)
                    if ayah > chapter["verses_count"]:
                        bot.send_message(chat_id, "🌙 انتهت السورة، تقبل الله استماعك.")
                    else:
                        url=quran_audio_url(rid,sid,ayah)
                        kb=types.InlineKeyboardMarkup(row_width=2)
                        if ayah < chapter["verses_count"]: kb.add(types.InlineKeyboardButton("⏭ الآية التالية",callback_data=f"quran:fullplay:{sid}:{rid}:{ayah+1}"))
                        kb.add(types.InlineKeyboardButton("⏹ إنهاء",callback_data="quran:home"))
                        rec=next((x for x in quran_reciters() if str(x.get("id"))==rid),{})
                        bot.send_audio(chat_id,url,caption=f"🎧 سورة {chapter['name_arabic']} كاملة\nالقارئ: {rec.get('arabicName') or rec.get('name') or rid}\nالآية {ayah}/{chapter['verses_count']}",reply_markup=kb,timeout=60)
                except Exception:
                    logging.exception("full surah Al Furqan playback failed")
                    bot.send_message(chat_id,"تعذر تشغيل الآية حاليًا. حاول مرة أخرى.")
                bot.answer_callback_query(call.id)
            elif data == "quran:home":
                bot.edit_message_text("📖 القرآن الكريم\n\nاختر القراءة أو الاستماع، وكل شيء من داخل البوت:",
                                      chat_id, call.message.message_id, reply_markup=quran_home_keyboard())
                bot.answer_callback_query(call.id)

            elif data == "quran:voice":
                VOICE_PENDING.add(user_id)
                bot.send_message(chat_id,
                    "🎙 جرّب صوتك في القرآن\nأرسل تسجيلًا صوتيًا لتلاوتك (رسالة صوتية أو ملف صوتي).\n"
                    "سيصل التسجيل إلى المطوّر لمراجعته، وستصلك نتيجة التقييم هنا.",
                    reply_markup=types.InlineKeyboardMarkup().add(
                        types.InlineKeyboardButton("↩️ رجوع للقرآن", callback_data="quran:home")))
                bot.answer_callback_query(call.id, "أرسل تسجيلك الصوتي الآن.")

            elif data.startswith("quran2:surahs:"):
                page = max(0, int(data.split(":")[2]))
                try:
                    surahs = mp3quran_surahs()
                    page_size = 16
                    kb = types.InlineKeyboardMarkup(row_width=2)
                    for surah in surahs[page*page_size:(page+1)*page_size]:
                        sid = int(surah.get("id", 0))
                        if sid:
                            kb.add(types.InlineKeyboardButton(
                                f"{sid}. {surah.get('name', 'سورة')}"[:60],
                                callback_data=f"quran2:reciters:{sid}:0"))
                    nav = []
                    if page > 0:
                        nav.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"quran2:surahs:{page-1}"))
                    if (page+1)*page_size < len(surahs):
                        nav.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"quran2:surahs:{page+1}"))
                    if nav: kb.row(*nav)
                    kb.add(types.InlineKeyboardButton("🔙 القرآن الكريم", callback_data="quran:home"))
                    bot.edit_message_text("🎼 سماع قرآن 2\nاختر السورة للاستماع إليها كاملة:",
                                          chat_id, call.message.message_id, reply_markup=kb)
                except Exception:
                    logging.exception("MP3Quran surahs list failed")
                    bot.send_message(chat_id, "تعذر تحميل قائمة السور الآن. حاول مرة أخرى لاحقًا.")
                bot.answer_callback_query(call.id)

            elif data.startswith("quran2:reciters:"):
                _, _, surah_id, page = data.split(":")
                surah_id, page = int(surah_id), int(page)
                try:
                    reciters = mp3quran_reciters_for_surah(surah_id)
                    page_size = 12
                    kb = types.InlineKeyboardMarkup(row_width=1)
                    for item in reciters[page*page_size:(page+1)*page_size]:
                        kb.add(types.InlineKeyboardButton(
                            f"🎙 {item['reciter_name']} — {item['moshaf_name']}"[:60],
                            callback_data=f"quran2:play:{surah_id}:{item['reciter_id']}:{item['moshaf_id']}"))
                    nav = []
                    if page > 0:
                        nav.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"quran2:reciters:{surah_id}:{page-1}"))
                    if (page+1)*page_size < len(reciters):
                        nav.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"quran2:reciters:{surah_id}:{page+1}"))
                    if nav: kb.row(*nav)
                    kb.add(types.InlineKeyboardButton("🔙 اختيار سورة", callback_data="quran2:surahs:0"))
                    bot.edit_message_text("🎧 اختر القارئ والرواية للسورة كاملة:",
                                          chat_id, call.message.message_id, reply_markup=kb)
                except Exception:
                    logging.exception("MP3Quran reciters list failed")
                    bot.send_message(chat_id, "تعذر تحميل قائمة القراء لهذه السورة الآن.")
                bot.answer_callback_query(call.id)

            elif data.startswith("quran2:play:"):
                _, _, surah_id, reciter_id, moshaf_id = data.split(":")
                surah_id, reciter_id = int(surah_id), int(reciter_id)
                bot.answer_callback_query(call.id, "جارٍ تجهيز السورة كاملة...")
                try:
                    surahs = mp3quran_surahs()
                    surah = next((x for x in surahs if int(x.get("id", 0)) == surah_id), None)
                    if not surah:
                        raise ValueError("السورة غير موجودة")
                    audio_url = mp3quran_surah_url(surah_id, reciter_id, moshaf_id)
                    controls = types.InlineKeyboardMarkup().add(
                        types.InlineKeyboardButton("🎼 سورة أخرى", callback_data="quran2:surahs:0"),
                        types.InlineKeyboardButton("🏠 القرآن الكريم", callback_data="quran:home"))
                    bot.send_audio(chat_id, audio_url,
                                   caption=f"🎧 سورة {surah.get('name', '')} كاملة\n🔊 من مكتبة سماع قرآن 2",
                                   reply_markup=controls, timeout=60)
                except Exception:
                    logging.exception("MP3Quran full surah playback failed")
                    bot.send_message(chat_id, "تعذر تشغيل السورة كاملة لهذا القارئ. جرّب قارئًا آخر.")

            elif data.startswith("quran:readlist:"):
                page = int(data.split(":")[2])
                bot.edit_message_text("📖 اختر السورة لقراءتها:", chat_id, call.message.message_id,
                                      reply_markup=quran_chapters_keyboard("read", page))
                bot.answer_callback_query(call.id)

            elif data.startswith("quran:listenlist:"):
                page = int(data.split(":")[2])
                bot.edit_message_text("🎧 اختر السورة التي تريد الاستماع إليها:", chat_id,
                                      call.message.message_id, reply_markup=quran_chapters_keyboard("listen", page))
                bot.answer_callback_query(call.id)

            elif data.startswith("quran:read:"):
                _, _, chapter_id, page = data.split(":")
                chapter_id, page = int(chapter_id), int(page)
                body, total_pages, surah_data = quran_read_page(chapter_id, page)
                title = surah_data.get("name_ar") or surah_data.get("name") or f"السورة {chapter_id}"
                keyboard = types.InlineKeyboardMarkup(row_width=2)
                nav=[]
                if page > 0: nav.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"quran:read:{chapter_id}:{page-1}"))
                if page + 1 < total_pages: nav.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"quran:read:{chapter_id}:{page+1}"))
                if nav: keyboard.row(*nav)
                keyboard.add(types.InlineKeyboardButton("📚 فهرس السور", callback_data="quran:readlist:0"))
                keyboard.add(types.InlineKeyboardButton("🏠 القرآن الكريم", callback_data="quran:home"))
                bot.edit_message_text(f"📖 {title}\nالصفحة {page+1}/{total_pages}\n\n{body}",
                                      chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data.startswith("quran:listen:"):
                chapter_id = int(data.split(":")[2])
                bot.edit_message_text("🎙 اختر القارئ المفضل من قائمة القراء:", chat_id,
                                      call.message.message_id,
                                      reply_markup=quran_reciters_keyboard(chapter_id, 0))
                bot.answer_callback_query(call.id)

            elif data.startswith("quran:reciters:"):
                _, _, chapter_id, page = data.split(":")
                chapter_id, page = int(chapter_id), int(page)
                bot.edit_message_text("🎙 اختر القارئ المفضل:", chat_id,
                                      call.message.message_id,
                                      reply_markup=quran_reciters_keyboard(chapter_id, page))
                bot.answer_callback_query(call.id)

            elif data.startswith("quran:play:"):
                _, _, chapter_id, reciter_id, ayah_number = data.split(":")
                chapter_id, ayah_number = int(chapter_id), int(ayah_number)
                bot.answer_callback_query(call.id, "جارٍ تجهيز الآية...")
                try:
                    chapters = quran_chapters()
                    chapter = next((x for x in chapters if int(x["id"]) == chapter_id), None)
                    if not chapter:
                        bot.send_message(chat_id, "لم أتمكن من العثور على السورة المطلوبة.")
                    elif ayah_number > int(chapter.get("verses_count", 0)):
                        bot.send_message(chat_id, "🌙 انتهت السورة. تقبّل الله استماعك.")
                    else:
                        reciters = quran_reciters()
                        reciter = next((x for x in reciters if x.get("id") == reciter_id), {})
                        reciter_name = reciter.get("arabicName") or reciter.get("name") or reciter_id
                        audio_url = quran_audio_url(reciter_id, chapter_id, ayah_number)
                        controls = types.InlineKeyboardMarkup(row_width=2)
                        if ayah_number < int(chapter.get("verses_count", 0)):
                            controls.add(types.InlineKeyboardButton(
                                "⏭ الآية التالية",
                                callback_data=f"quran:play:{chapter_id}:{reciter_id}:{ayah_number+1}"
                            ))
                        controls.add(types.InlineKeyboardButton("⏹ إنهاء الاستماع", callback_data="quran:home"))
                        bot.send_audio(
                            chat_id, audio_url,
                            caption=(f"🎧 سورة {chapter['name_arabic']}\n"
                                     f"القارئ: {reciter_name}\n"
                                     f"الآية {ayah_number} من {chapter['verses_count']}"),
                            reply_markup=controls
                        )
                except Exception as error:
                    logging.exception("Al Furqan audio error: %s", error)
                    bot.send_message(chat_id, "تعذر تشغيل الآية حاليًا. حاول مرة أخرى بعد قليل.")

            elif data.startswith("cats:"):
                page = int(data.split(":")[1])
                pages = max(1, (len(CATEGORIES) + PAGE_SIZE - 1) // PAGE_SIZE)
                bot.edit_message_text(
                    f"📚 فهرس حصن المسلم\nصفحة {page + 1} من {pages}",
                    chat_id, call.message.message_id,
                    reply_markup=categories_keyboard(page)
                )

            elif data.startswith("cat:"):
                _, category_id, page = data.split(":")
                category = find_category(int(category_id))
                if not category:
                    bot.answer_callback_query(call.id, "القسم غير موجود.")
                    return
                total = len(category.get("array", []))
                bot.edit_message_text(
                    f"📖 {category.get('category', 'قسم الأذكار')}\n"
                    f"عدد الأذكار: {total}\n\nاختر الذكر:",
                    chat_id, call.message.message_id,
                    reply_markup=items_keyboard(int(category_id), int(page))
                )

            elif data.startswith("quick:"):
                period = data.split(":")[1]
                # قد يضم المصدر الصباح والمساء في قسم واحد.
                words = ["الصباح", "المساء"] if period == "morning" else ["المساء", "الصباح"]
                match = next(
                    (c for c in CATEGORIES
                     if all(word in str(c.get("category", "")) for word in words)),
                    None
                )
                if not match:
                    match = next(
                        (c for c in CATEGORIES
                         if any(word in str(c.get("category", "")) for word in words)),
                        None
                    )
                if not match:
                    bot.answer_callback_query(call.id, "لم يتم العثور على القسم.")
                    return
                bot.edit_message_text(
                    f"☀️ أذكار {('الصباح' if period == 'morning' else 'المساء')}\n"
                    f"القسم: {match.get('category')}\nاختر الذكر:",
                    chat_id, call.message.message_id,
                    reply_markup=items_keyboard(int(match.get("id", 0)), 0)
                )

            elif data.startswith("item:"):
                _, category_id, item_id = data.split(":")
                send_item(
                    chat_id, int(category_id), int(item_id),
                    user_id=user_id
                )
                bot.answer_callback_query(call.id)

            elif data.startswith("audio:"):
                _, category_id, item_id = data.split(":")
                send_audio(chat_id, int(category_id), int(item_id), call.id)

            elif data.startswith("fav:"):
                _, category_id, item_id = data.split(":")
                saved = toggle_favorite(user_id, int(category_id), int(item_id))
                bot.answer_callback_query(
                    call.id,
                    "تمت الإضافة للمفضلة ❤️" if saved else "تمت الإزالة من المفضلة"
                )
                send_item(
                    chat_id, int(category_id), int(item_id),
                    user_id=user_id,
                    edit_message_id=call.message.message_id
                )

            elif data.startswith("favorites:"):
                page = int(data.split(":")[1])
                rows = list_favorites(user_id)
                if not rows:
                    bot.answer_callback_query(call.id, "المفضلة فارغة.")
                    return

                keyboard = types.InlineKeyboardMarkup(row_width=1)
                start = page * PAGE_SIZE
                for row in rows[start:start + PAGE_SIZE]:
                    category, item = find_item(row["category_id"], row["item_id"])
                    if item:
                        label = f"{category.get('category', 'قسم')} - ذكر {item.get('id')}"
                        keyboard.add(types.InlineKeyboardButton(
                            label[:60],
                            callback_data=f"item:{row['category_id']}:{row['item_id']}"
                        ))
                nav = []
                if page > 0:
                    nav.append(types.InlineKeyboardButton(
                        "⬅️ السابق", callback_data=f"favorites:{page-1}"
                    ))
                if start + PAGE_SIZE < len(rows):
                    nav.append(types.InlineKeyboardButton(
                        "التالي ➡️", callback_data=f"favorites:{page+1}"
                    ))
                if nav:
                    keyboard.row(*nav)
                keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(
                    "❤️ الأذكار المحفوظة:",
                    chat_id, call.message.message_id,
                    reply_markup=keyboard
                )

            elif data == "search":
                prompt = bot.send_message(chat_id, "🔎 اكتب كلمة البحث عن الذكر:")
                bot.register_next_step_handler(prompt, search_next)
                bot.answer_callback_query(call.id)

            elif data == "reminders":
                user = get_user(user_id)
                enabled = bool(user and user["reminders"])
                keyboard = types.InlineKeyboardMarkup()
                keyboard.add(types.InlineKeyboardButton(
                    "🔕 إيقاف التذكير" if enabled else "🔔 تفعيل التذكير",
                    callback_data="reminder:off" if enabled else "reminder:on"
                ))
                keyboard.add(types.InlineKeyboardButton("⏰ تحديد وقت الصباح والمساء", callback_data="reminders:times"))
                keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(
                    "🔔 التذكير اليومي\n\n"
                    "الصباح: 08:00\nالمساء: 20:00\n"
                    "التوقيت: القاهرة\n\n"
                    f"الحالة: {'مفعّل' if enabled else 'متوقف'}",
                    chat_id, call.message.message_id,
                    reply_markup=keyboard
                )

            elif data == "reminder:on":
                set_reminders(user_id, True)
                bot.answer_callback_query(call.id, "تم تفعيل التذكير.")
                bot.send_message(chat_id, "🔔 تم تفعيل تذكير الصباح والمساء.")

            elif data == "reminder:off":
                set_reminders(user_id, False)
                bot.answer_callback_query(call.id, "تم إيقاف التذكير.")
                bot.send_message(chat_id, "تم إيقاف التذكير اليومي.")

            elif data == "tb:menu":
                bot.edit_message_text("📿 اختر الذكر الذي تريد التسبيح به:", chat_id,
                                      call.message.message_id, reply_markup=tasbeeh_menu_keyboard(user_id))
                bot.answer_callback_query(call.id)

            elif data.startswith("tb:open:"):
                dhikr_id = data.split(":", 2)[2]
                get_tasbeeh_state(user_id, dhikr_id)
                tasbeeh_screen(chat_id, call.message.message_id, user_id, dhikr_id, call.id)

            elif data.startswith("tb:add:"):
                dhikr_id = data.split(":", 2)[2]
                add_tasbeeh(user_id, dhikr_id, 1)
                state = get_tasbeeh_state(user_id, dhikr_id)
                if state["count"] == state["goal"]:
                    bot.answer_callback_query(call.id, "🎯 أحسنت! وصلت إلى هدفك.", show_alert=True)
                    tasbeeh_screen(chat_id, call.message.message_id, user_id, dhikr_id)
                else:
                    tasbeeh_screen(chat_id, call.message.message_id, user_id, dhikr_id, call.id)

            elif data.startswith("tb:undo:"):
                dhikr_id = data.split(":", 2)[2]
                add_tasbeeh(user_id, dhikr_id, -1)
                tasbeeh_screen(chat_id, call.message.message_id, user_id, dhikr_id, call.id)

            elif data.startswith("tb:reset:"):
                dhikr_id = data.split(":", 2)[2]
                keyboard = types.InlineKeyboardMarkup(row_width=2)
                keyboard.row(types.InlineKeyboardButton("✅ نعم، صفّر", callback_data=f"tb:confirmreset:{dhikr_id}"),
                             types.InlineKeyboardButton("❌ إلغاء", callback_data=f"tb:open:{dhikr_id}"))
                bot.edit_message_text("هل تريد تصفير عداد الجلسة الحالية؟ لن يتم حذف إجمالي التسبيحات المحفوظ.",
                                      chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data.startswith("tb:confirmreset:"):
                dhikr_id = data.split(":", 2)[2]
                with db_connect() as db:
                    db.execute("UPDATE tasbeeh_counters SET count=0 WHERE user_id=? AND dhikr_id=?",
                               (user_id, dhikr_id))
                tasbeeh_screen(chat_id, call.message.message_id, user_id, dhikr_id, call.id)

            elif data.startswith("tb:goals:"):
                dhikr_id = data.split(":", 2)[2]
                keyboard = types.InlineKeyboardMarkup(row_width=3)
                keyboard.row(*[types.InlineKeyboardButton(str(n), callback_data=f"tb:setgoal:{dhikr_id}:{n}")
                               for n in (10, 33, 34, 100, 300, 1000)])
                keyboard.add(types.InlineKeyboardButton("✍️ هدف مخصص", callback_data=f"tb:customgoal:{dhikr_id}"))
                keyboard.add(types.InlineKeyboardButton("🔙 رجوع", callback_data=f"tb:open:{dhikr_id}"))
                bot.edit_message_text("🎯 اختر هدف التسبيح:", chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data.startswith("tb:setgoal:"):
                _prefix, _set, dhikr_id, goal = data.split(":", 3)
                goal = max(1, min(100000, int(goal)))
                with db_connect() as db:
                    db.execute("UPDATE tasbeeh_counters SET goal=? WHERE user_id=? AND dhikr_id=?",
                               (goal, user_id, dhikr_id))
                tasbeeh_screen(chat_id, call.message.message_id, user_id, dhikr_id, call.id)

            elif data.startswith("tb:customgoal:"):
                dhikr_id = data.split(":", 2)[2]
                prompt = bot.send_message(chat_id, "أرسل الهدف بالأرقام (من 1 إلى 100000):")
                bot.register_next_step_handler(prompt, lambda m: save_custom_goal(m, dhikr_id))
                bot.answer_callback_query(call.id)

            elif data == "tb:addcustom":
                prompt = bot.send_message(chat_id, "اكتب الذكر الذي تريد إضافته (بحد أقصى 120 حرفًا):")
                bot.register_next_step_handler(prompt, save_custom_dhikr)
                bot.answer_callback_query(call.id)

            elif data == "tb:stats":
                keyboard = types.InlineKeyboardMarkup()
                keyboard.add(types.InlineKeyboardButton("📿 العودة للسبحة", callback_data="tb:menu"))
                keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(tasbeeh_stats_text(user_id), chat_id,
                                      call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data.startswith("tasbeeh:"):
                count = int(data.split(":")[1])
                bot.edit_message_text(
                    f"📿 عدد التسبيحات: {count}",
                    chat_id, call.message.message_id,
                    reply_markup=tasbeeh_keyboard(count)
                )

            elif data.startswith("count:"):
                value = data.split(":")[1]
                count = 0 if value == "reset" else int(value) + 1
                bot.edit_message_text(
                    f"📿 عدد التسبيحات: {count}",
                    chat_id, call.message.message_id,
                    reply_markup=tasbeeh_keyboard(count)
                )

            elif data == "prayer:home":
                kb=types.InlineKeyboardMarkup(row_width=1)
                kb.add(types.InlineKeyboardButton("🕌 مواقيت الصلاة حسب المدينة والدولة",callback_data="prayer:city"))
                kb.add(types.InlineKeyboardButton("🌐 خدمة Azan.net API",url="https://azan.net/ar/api"))
                kb.add(types.InlineKeyboardButton("🌐 AlAdhan API",url="https://aladhan.com/"))
                kb.add(types.InlineKeyboardButton("↩️ الرئيسية",callback_data="home"))
                bot.edit_message_text("🕌 الأذان ومواقيت الصلاة\\nاختر الخدمة، ثم أرسل اسم المدينة والدولة للحصول على المواقيت.",chat_id,call.message.message_id,reply_markup=kb); bot.answer_callback_query(call.id)
            elif data == "prayer:city":
                prompt=bot.send_message(chat_id,"أرسل المدينة والدولة بهذا الشكل: Cairo, Egypt")
                bot.register_next_step_handler(prompt, prayer_city_next); bot.answer_callback_query(call.id)

            elif data == "feature:ayah":
                # AlQuran Cloud API response matches the JSON structure supplied by the user.
                # Select one ayah per calendar day, cycling through the Quran's 6236 ayahs.
                day_number = datetime.now(ZoneInfo(TIMEZONE)).date().toordinal()
                global_ayah_number = ((day_number - 1) % 6236) + 1
                api_url = (
                    "https://api.alquran.cloud/v1/ayah/"
                    f"{global_ayah_number}/quran-uthmani"
                )
                response = requests.get(api_url, headers=HTTP_HEADERS, timeout=25)
                response.raise_for_status()
                result = response.json()
                if result.get("code") != 200 or result.get("status") != "OK":
                    raise ValueError("Quran API returned an unsuccessful response")
                ayah = result.get("data") or {}
                surah = ayah.get("surah") or {}
                text_ayah = ayah.get("text", "").strip()
                if not text_ayah:
                    raise ValueError("Quran API returned an empty ayah")
                surah_name = surah.get("name") or surah.get("englishName") or ""
                surah_number = surah.get("number", "?")
                ayah_number = ayah.get("numberInSurah", "?")
                msg = (
                    "📖 <b>آية اليوم</b>\n"
                    f"📚 {html.escape(str(surah_name))} (السورة {surah_number})\n"
                    f"🔢 الآية: {ayah_number}\n\n"
                    f"{html.escape(text_ayah)}"
                )
                keyboard = types.InlineKeyboardMarkup()
                keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(
                    msg, chat_id, call.message.message_id,
                    parse_mode="HTML", reply_markup=keyboard
                )
                bot.answer_callback_query(call.id)

            elif data == "feature:khatma":
                st = khatma_status(user_id)
                keyboard = types.InlineKeyboardMarkup(row_width=3)
                keyboard.row(*[types.InlineKeyboardButton(f"{n} صفحة/يوم", callback_data=f"khatma:set:{n}") for n in (2,5,10)])
                keyboard.add(types.InlineKeyboardButton("✍️ عدد صفحات مخصص", callback_data="khatma:custom"))
                keyboard.add(types.InlineKeyboardButton("➕ سجّل إنجاز اليوم", callback_data="khatma:done"))
                keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(f"📚 ختمة القرآن\\nالورد اليومي: {st['pages_per_day']} صفحة\\nإجمالي الصفحات المنجزة: {st['completed_pages']}\\n\\nاختر وردك اليومي أو سجّل إنجازك.",
                    chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data == "khatma:custom":
                prompt = bot.send_message(chat_id, "أرسل عدد الصفحات التي تريد قراءتها يوميًا (من 1 إلى 100).")
                def save_khatma_pages(message):
                    try:
                        pages_value = int((message.text or "").strip())
                        if not 1 <= pages_value <= 100:
                            raise ValueError
                    except ValueError:
                        bot.send_message(message.chat.id, "أرسل رقمًا صحيحًا من 1 إلى 100.")
                        return
                    with db_connect() as db:
                        db.execute("UPDATE khatma SET pages_per_day=? WHERE user_id=?", (pages_value, message.from_user.id))
                    bot.send_message(message.chat.id, f"✅ تم ضبط وردك على {pages_value} صفحة يوميًا.", reply_markup=home_keyboard(message.from_user.id))
                bot.register_next_step_handler(prompt, save_khatma_pages)
                bot.answer_callback_query(call.id)

            elif data.startswith("khatma:set:"):
                pages = max(1, min(100, int(data.split(":")[-1])))
                with db_connect() as db:
                    db.execute("UPDATE khatma SET pages_per_day=? WHERE user_id=?", (pages, user_id))
                bot.answer_callback_query(call.id, f"تم ضبط وردك على {pages} صفحات يوميًا.", show_alert=True)
                st = khatma_status(user_id)
                keyboard = types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("➕ سجّل إنجاز اليوم", callback_data="khatma:done"),
                    types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(f"📚 وردك اليومي: {pages} صفحة\\nإجمالي الصفحات المنجزة: {st['completed_pages']}", chat_id, call.message.message_id, reply_markup=keyboard)

            elif data == "khatma:done":
                with db_connect() as db:
                    row = db.execute("SELECT last_done_date FROM khatma WHERE user_id=?", (user_id,)).fetchone()
                    if row and row["last_done_date"] == today_key():
                        bot.answer_callback_query(call.id, "سجّلت إنجاز اليوم بالفعل. يمكنك تحديثه غدًا.", show_alert=True)
                        return
                    db.execute("UPDATE khatma SET completed_pages=completed_pages+pages_per_day, updated_at=?, last_done_date=? WHERE user_id=?", (today_key(), today_key(), user_id))
                st = khatma_status(user_id)
                bot.answer_callback_query(call.id, "تقبّل الله منك 🌿", show_alert=True)
                bot.edit_message_text(f"✅ تم تسجيل ورد اليوم ({st['pages_per_day']} صفحة).\\nإجمالي الصفحات المنجزة: {st['completed_pages']}.",
                    chat_id, call.message.message_id, reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("📚 متابعة الختمة", callback_data="feature:khatma"), types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home")))

            elif data == "feature:names":
                idx = (datetime.now(ZoneInfo(TIMEZONE)).timetuple().tm_yday - 1) % len(ALLAH_NAMES)
                name, meaning = ALLAH_NAMES[idx]
                bot.edit_message_text(f"✨ اسم الله الحسن لهذا اليوم\\n\\n**{name}**\\n{meaning}\\n\\n({idx+1} من 99)", chat_id, call.message.message_id,
                    parse_mode="Markdown", reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home")))
                bot.answer_callback_query(call.id)

            elif data == "feature:stories":
                keyboard = types.InlineKeyboardMarkup(row_width=1)
                for i, (name, _story) in enumerate(PROPHET_STORIES):
                    keyboard.add(types.InlineKeyboardButton(name, callback_data=f"story:{i}"))
                keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text("📜 اختر قصة قصيرة من قصص الأنبياء:", chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data.startswith("story:"):
                idx = int(data.split(":")[-1])
                if idx < 0 or idx >= len(PROPHET_STORIES):
                    bot.answer_callback_query(call.id, "القصة غير موجودة.", show_alert=True)
                    return
                name, story = PROPHET_STORIES[idx]
                keyboard = types.InlineKeyboardMarkup(row_width=1)
                keyboard.row(types.InlineKeyboardButton("🔙 القصص", callback_data="feature:stories"),
                             types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(f"📜 {name}\n\n{story}",
                    chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data == "feature:quiz":
                idx = random.randrange(len(QUIZ))
                question, options, correct = QUIZ[idx]
                keyboard = types.InlineKeyboardMarkup(row_width=1)
                for i, option in enumerate(options):
                    keyboard.add(types.InlineKeyboardButton(option, callback_data=f"quiz:answer:{idx}:{i}"))
                keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(f"🧠 مسابقة دينية\\n\\n{question}", chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data.startswith("quiz:answer:"):
                _tag, _answer, qidx, selected = data.split(":")
                question, options, correct = QUIZ[int(qidx)]
                is_correct = int(selected) == correct
                response = "✅ إجابة صحيحة! أحسنت." if is_correct else f"❌ ليست صحيحة. الإجابة: {options[correct]}"
                keyboard = types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("🔄 سؤال آخر", callback_data="feature:quiz"), types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text(response, chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data == "feature:qibla":
                keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
                keyboard.add(types.KeyboardButton("📍 مشاركة موقعي لحساب القبلة", request_location=True))
                bot.send_message(chat_id, "🕌 أرسل موقعك الحالي باستخدام زر مشاركة الموقع لحساب اتجاه القبلة. لا يتم حفظ موقعك.", reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data == "reminders:times":
                keyboard = types.InlineKeyboardMarkup(row_width=2)
                keyboard.row(types.InlineKeyboardButton("☀️ ضبط الصباح", callback_data="reminder:set:morning"),
                             types.InlineKeyboardButton("🌙 ضبط المساء", callback_data="reminder:set:evening"))
                keyboard.add(types.InlineKeyboardButton("🏠 الرئيسية", callback_data="home"))
                bot.edit_message_text("اختر التذكير الذي تريد ضبط وقته. أرسل الوقت بصيغة HH:MM بنظام 24 ساعة.", chat_id, call.message.message_id, reply_markup=keyboard)
                bot.answer_callback_query(call.id)

            elif data.startswith("reminder:set:"):
                kind = data.split(":")[-1]
                prompt = bot.send_message(chat_id, "أرسل الوقت بصيغة 24 ساعة، مثال: 07:30")
                bot.register_next_step_handler(prompt, lambda m, k=kind: save_reminder_time(m, k))
                bot.answer_callback_query(call.id)

            else:
                if EXTRA_CALLBACK and EXTRA_CALLBACK(call):
                    try: bot.answer_callback_query(call.id)
                    except Exception: pass
                    return
                bot.answer_callback_query(call.id)

        except Exception as error:
            logging.exception("Callback error: %s", error)
            try:
                bot.answer_callback_query(call.id, "حدث خطأ. حاول مرة أخرى.")
            except Exception:
                pass


# 13) نقطة بداية البرنامج
def main():
    global CATEGORIES, bot, CHANNEL_POSTS, EXTRA_CALLBACK, EXTRA_LOCATION

    if not BOT_TOKEN or BOT_TOKEN == "PUT_YOUR_BOT_TOKEN_HERE":
        raise SystemExit(
            "ضع توكن البوت في أول ملف main.py داخل BOT_TOKEN."
        )

    logging.info("تحميل بيانات حصن المسلم...")
    CATEGORIES = load_azkar()
    logging.info("تم تحميل %s قسمًا.", len(CATEGORIES))

    init_database()
    CHANNEL_POSTS = load_channel_posts()
    logging.info("تم تحميل %s منشورًا من azkar.txt", len(CHANNEL_POSTS))
    bot = telebot.TeleBot(BOT_TOKEN)
    register_handlers()
    from sakina_extra import register_extra
    EXTRA_CALLBACK, EXTRA_LOCATION = register_extra(bot, db_connect, is_admin, OWNER_ID)

    threading.Thread(target=reminder_worker, daemon=True).start()
    threading.Thread(target=auto_publish_worker, daemon=True).start()
    threading.Thread(target=channel_post_worker, daemon=True).start()

    logging.info("ELITE AZKAR BOT PRO يعمل الآن.")
    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30,
        allowed_updates=["message", "callback_query", "chat_member", "my_chat_member"]
    )


if __name__ == "__main__":
    main()
