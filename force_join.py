
# ==========================================
# Force Join - سیستم جوین اجباری گسترده‌چی
# ==========================================

import json
import re
import time
import threading

from concurrent.futures import ThreadPoolExecutor

from api import BaleAPI
from config import ADMIN_IDS
from database.database import get_setting, set_setting


# ==========================================
# تنظیمات
# ==========================================

SETTING_KEY = "force_join_channels"

# مدت اعتبار کش عضویت کاربران
MEMBER_CACHE_TTL = 20

# حداکثر تعداد بررسی هم‌زمان کانال‌ها
MAX_WORKERS = 8

# متن پیام جوین اجباری
JOIN_MESSAGE = (
    "🔒 **دسترسی به گسترده‌چی محدود شده است.**\n\n"
    "برای استفاده از امکانات ربات، ابتدا باید در تمام "
    "کانال‌های زیر عضو شوید.\n\n"
    "پس از عضویت در کانال‌ها، روی دکمه «عضو شدم» بزنید "
    "تا عضویت شما بررسی شود. 🌱"
)


# ==========================================
# حافظه موقت
# ==========================================

_channels_cache = []
_channels_loaded = False

_member_cache = {}

_admin_states = {}
_prompt_messages = {}

_cache_lock = threading.RLock()
_state_lock = threading.RLock()

_thread_local = threading.local()


# ==========================================
# ابزارهای عمومی
# ==========================================

def is_admin(user_id):

    try:

        return int(user_id) in [
            int(item) for item in ADMIN_IDS
        ]

    except (TypeError, ValueError):

        return False


def keyboard(rows):

    return {
        "inline_keyboard": rows
    }


def button(text, callback_data):

    return {
        "text": text,
        "callback_data": callback_data
    }


def answer_callback(bot, callback, text=None, alert=False):

    callback_id = callback.get("id")

    if not callback_id:
        return

    try:

        bot.answer_callback_query(
            callback_id,
            text,
            alert
        )

    except Exception as error:

        print(
            "Force Join Callback Error:",
            error
        )


def get_message_id(result):

    if not isinstance(result, dict):
        return None

    if isinstance(result.get("result"), dict):

        return result["result"].get("message_id")

    return result.get("message_id")


# ==========================================
# دریافت API مستقل برای هر Thread
# ==========================================

def get_thread_bot():

    client = getattr(
        _thread_local,
        "client",
        None
    )

    if client is None:

        client = BaleAPI()

        _thread_local.client = client

    return client


# ==========================================
# دریافت فهرست کانال‌ها
# ==========================================

def get_channels():

    global _channels_cache
    global _channels_loaded

    with _cache_lock:

        if _channels_loaded:
            return list(_channels_cache)

        try:

            raw_data = get_setting(
                SETTING_KEY,
                "[]"
            )

            channels = json.loads(
                raw_data or "[]"
            )

            if not isinstance(channels, list):
                channels = []

            valid_channels = []

            for channel in channels:

                if not isinstance(channel, dict):
                    continue

                channel_id = channel.get("id")
                username = channel.get("username")

                if not channel_id or not username:
                    continue

                valid_channels.append({
                    "id": str(channel_id),
                    "username": str(username),
                    "title": str(
                        channel.get("title") or username
                    ),
                    "link": str(
                        channel.get("link") or ""
                    )
                })

            _channels_cache = valid_channels
            _channels_loaded = True

            return list(_channels_cache)

        except Exception as error:

            print(
                "Force Join Load Error:",
                error
            )

            # در صورت خطای دیتابیس، کش را خالی فرض نمی‌کنیم.
            # تلاش بعدی دوباره دیتابیس را می‌خواند.
            return []


# ==========================================
# ذخیره فهرست کانال‌ها
# ==========================================

def save_channels(channels):

    global _channels_cache
    global _channels_loaded

    try:

        data = json.dumps(
            channels,
            ensure_ascii=False
        )

        set_setting(
            SETTING_KEY,
            data
        )

        with _cache_lock:

            _channels_cache = list(channels)
            _channels_loaded = True

        # پاک‌سازی کش عضویت کاربران
        with _cache_lock:

            _member_cache.clear()

        return True

    except Exception as error:

        print(
            "Force Join Save Error:",
            error
        )

        return False


# ==========================================
# دریافت شناسه ربات
# ==========================================

_bot_id = None
_bot_id_checked = False


def get_bot_id(bot):

    global _bot_id
    global _bot_id_checked

    if _bot_id_checked:
        return _bot_id

    try:

        result = bot.get_me()

        if isinstance(result, dict):

            _bot_id = result.get("id")

            if isinstance(result.get("result"), dict):

                _bot_id = result["result"].get("id")

        _bot_id_checked = True

        return _bot_id

    except Exception as error:

        print(
            "Force Join GetMe Error:",
            error
        )

        return None


# ==========================================
# بررسی ادمین بودن ربات در کانال
# ==========================================

def check_bot_admin(bot, channel_id):

    bot_id = get_bot_id(bot)

    if not bot_id:
        return False

    try:

        member = bot.get_chat_member(
            channel_id,
            bot_id
        )

        if not isinstance(member, dict):
            return False

        status = member.get("status")

        return status in [
            "administrator",
            "creator"
        ]

    except Exception as error:

        print(
            "Force Join Admin Check Error:",
            error
        )

        return False


# ==========================================
# افزودن کانال
# ==========================================

def add_channel(bot, username):

    username = username.strip()

    if not username.startswith("@"):

        username = "@" + username

    if not re.fullmatch(
        r"@[A-Za-z0-9_]{5,}",
        username
    ):

        return "invalid"

    channels = get_channels()

    # بررسی تکراری نبودن کانال
    for channel in channels:

        if channel["username"].lower() == username.lower():
            return "duplicate"

    # دریافت اطلاعات کانال
    try:

        chat = bot.get_chat(username)

    except Exception as error:

        print(
            "Force Join GetChat Error:",
            error
        )

        return "not_found"

    if not isinstance(chat, dict):
        return "not_found"

    channel_id = chat.get("id")

    if not channel_id:

        return "not_found"

    # بررسی ادمین بودن ربات
    if not check_bot_admin(bot, channel_id):

        return "not_admin"

    # دریافت اطلاعات نهایی
    channel_username = chat.get("username") or username.lstrip("@")

    channel_title = chat.get("title") or channel_username

    invite_link = (
        chat.get("invite_link")
        or f"https://ble.ir/{channel_username}"
    )

    channels.append({
        "id": str(channel_id),
        "username": "@" + channel_username.lstrip("@"),
        "title": channel_title,
        "link": invite_link
    })

    if not save_channels(channels):
        return "save_error"

    return "success"


# ==========================================
# حذف کانال
# ==========================================

def remove_channel(channel_id):

    channels = get_channels()

    new_channels = [
        channel
        for channel in channels
        if str(channel["id"]) != str(channel_id)
    ]

    if len(new_channels) == len(channels):
        return False

    return save_channels(new_channels)


# ==========================================
# بررسی عضویت یک کاربر در یک کانال
# ==========================================

def check_one_channel(channel, user_id):

    try:

        client = get_thread_bot()

        member = client.get_chat_member(
            channel["id"],
            user_id
        )

        if not isinstance(member, dict):
            return False

        status = member.get("status")

        if status in [
            "creator",
            "administrator",
            "member"
        ]:
            return True

        # وضعیت restricted در صورتی عضو محسوب می‌شود
        # که فیلد is_member برابر True باشد.
        if status == "restricted":

            return bool(
                member.get("is_member", False)
            )

        return False

    except Exception as error:

        print(
            "Force Join Member Check Error:",
            channel.get("username"),
            error
        )

        # در صورت خطای API، عضویت تأییدشده محسوب نمی‌شود.
        return False


# ==========================================
# بررسی عضویت در تمام کانال‌ها
# ==========================================

def check_membership(user_id, force=False):

    channels = get_channels()

    # اگر کانالی وجود نداشته باشد، هیچ بررسی انجام نمی‌شود.
    if not channels:
        return True

    user_id = str(user_id)

    current_time = time.monotonic()

    # بررسی کش عضویت
    if not force:

        with _cache_lock:

            cached = _member_cache.get(user_id)

            if cached:

                expires_at, is_member = cached

                if current_time < expires_at:
                    return is_member

                _member_cache.pop(
                    user_id,
                    None
                )

    # بررسی هم‌زمان کانال‌ها
    try:

        worker_count = min(
            MAX_WORKERS,
            len(channels)
        )

        with ThreadPoolExecutor(
            max_workers=worker_count
        ) as executor:

            futures = [
                executor.submit(
                    check_one_channel,
                    channel,
                    user_id
                )
                for channel in channels
            ]

            results = [
                future.result()
                for future in futures
            ]

        is_member = all(results)

    except Exception as error:

        print(
            "Force Join Parallel Check Error:",
            error
        )

        is_member = False

    # ذخیره نتیجه در کش
    with _cache_lock:

        _member_cache[user_id] = (
            time.monotonic() + MEMBER_CACHE_TTL,
            is_member
        )

    return is_member


# ==========================================
# ساخت پیام جوین اجباری
# ==========================================

def build_join_keyboard(channels):

    rows = []

    for channel in channels:

        link = channel.get("link")

        if not link:
            continue

        rows.append([
            {
                "text": f"📢 عضویت در {channel['username']}",
                "url": link
            }
        ])

    rows.append([
        button(
            "✅ عضو شدم",
            "force_join:check"
        )
    ])

    return keyboard(rows)


# ==========================================
# نمایش پیام جوین اجباری
# ==========================================

def show_join_message(bot, chat_id, user_id):

    channels = get_channels()

    if not channels:
        return

    user_id = str(user_id)

    # اگر قبلاً پیام جوین برای این کاربر ارسال شده،
    # پیام جدید و تکراری ارسال نمی‌کنیم.
    with _state_lock:

        if user_id in _prompt_messages:
            return

    try:

        result = bot.send_message(
            chat_id,
            JOIN_MESSAGE,
            reply_markup=build_join_keyboard(channels)
        )

        message_id = get_message_id(result)

        if message_id:

            with _state_lock:

                _prompt_messages[user_id] = {
                    "chat_id": chat_id,
                    "message_id": message_id
                }

    except Exception as error:

        print(
            "Force Join Send Message Error:",
            error
        )


# ==========================================
# حذف پیام جوین اجباری
# ==========================================

def delete_join_message(bot, user_id):

    user_id = str(user_id)

    with _state_lock:

        prompt = _prompt_messages.pop(
            user_id,
            None
        )

    if not prompt:
        return

    try:

        bot.delete_message(
            chat_id=prompt["chat_id"],
            message_id=prompt["message_id"]
        )

    except Exception as error:

        print(
            "Force Join Delete Message Error:",
            error
        )


# ==========================================
# پنل اصلی مدیریت جوین اجباری
# ==========================================

def show_admin_menu(bot, chat_id):

    bot.send_message(
        chat_id,
        "🔐 **مدیریت جوین اجباری گسترده‌چی**\n\n"
        "از بخش زیر می‌تونی کانال‌های جوین اجباری رو مدیریت کنی.",
        reply_markup=keyboard([
            [
                button(
                    "➕ افزودن جوین اجباری",
                    "force_join:add"
                )
            ],
            [
                button(
                    "➖ حذف جوین اجباری",
                    "force_join:remove"
                )
            ],
            [
                button(
                    "📋 لیست جوین اجباری",
                    "force_join:list"
                )
            ],
            [
                button(
                    "🔙 بازگشت",
                    "force_join:close"
                )
            ]
        ])
    )


# ==========================================
# نمایش لیست کانال‌ها
# ==========================================

def show_channel_list(bot, chat_id):

    channels = get_channels()

    if not channels:

        bot.send_message(
            chat_id,
            "📋 **لیست جوین اجباری**\n\n"
            "در حال حاضر هیچ کانالی ثبت نشده است.",
            reply_markup=keyboard([
                [
                    button(
                        "🔙 بازگشت",
                        "force_join:open"
                    )
                ]
            ])
        )

        return

    text = (
        "📋 **کانال‌های جوین اجباری**\n\n"
        f"تعداد کانال‌ها: {len(channels)}\n\n"
    )

    for index, channel in enumerate(channels, 1):

        text += (
            f"{index}. {channel['username']}\n"
        )

    bot.send_message(
        chat_id,
        text,
        reply_markup=keyboard([
            [
                button(
                    "🔙 بازگشت",
                    "force_join:open"
                )
            ]
        ])
    )


# ==========================================
# نمایش لیست حذف کانال‌ها
# ==========================================

def show_remove_list(
    bot,
    chat_id,
    message_id=None
):

    channels = get_channels()

    if not channels:

        text = (
            "➖ **حذف جوین اجباری**\n\n"
            "هیچ کانالی برای حذف وجود ندارد."
        )

        markup = keyboard([
            [
                button(
                    "🔙 بازگشت",
                    "force_join:open"
                )
            ]
        ])

    else:

        text = (
            "➖ **حذف کانال جوین اجباری**\n\n"
            "کانالی که می‌خوای حذف بشه رو انتخاب کن:\n\n"
        )

        rows = []

        for index, channel in enumerate(channels, 1):

            text += (
                f"{index}. {channel['username']}\n"
            )

            rows.append([
                button(
                    f"❌ حذف {channel['username']}",
                    f"force_join:remove_channel:{channel['id']}"
                )
            ])

        rows.append([
            button(
                "🔙 بازگشت",
                "force_join:open"
            )
        ])

        markup = keyboard(rows)

    try:

        if message_id:

            result = bot.edit_message_text(
                chat_id,
                message_id,
                text,
                reply_markup=markup
            )

            if result:
                return

        bot.send_message(
            chat_id,
            text,
            reply_markup=markup
        )

    except Exception as error:

        print(
            "Force Join Remove List Error:",
            error
        )

        bot.send_message(
            chat_id,
            text,
            reply_markup=markup
        )


# ==========================================
# شروع افزودن کانال
# ==========================================

def start_add_channel(bot, chat_id, user_id):

    with _state_lock:

        _admin_states[str(user_id)] = "add_channel"

    bot.send_message(
        chat_id,
        "➕ **افزودن کانال به جوین اجباری**\n\n"
        "آیدی کانال موردنظرت رو ارسال کن.\n\n"
        "مثال:\n"
        "`@channel_username`\n\n"
        "⚠️ توجه: ربات باید در کانال ادمین باشد.",
        reply_markup=keyboard([
            [
                button(
                    "❌ لغو",
                    "force_join:cancel_add"
                )
            ]
        ])
    )


# ==========================================
# پردازش آیدی کانال مدیر
# ==========================================

def handle_admin_message(bot, message):

    sender = message.get("from") or {}

    user_id = sender.get("id")

    chat = message.get("chat") or {}

    chat_id = chat.get("id")

    if not user_id or not chat_id:
        return False

    if not is_admin(user_id):
        return False

    user_id = str(user_id)

    with _state_lock:

        state = _admin_states.get(user_id)

    if state != "add_channel":
        return False

    text = (
        message.get("text") or ""
    ).strip()

    if text in [
        "/cancel",
        "لغو",
        "❌ لغو"
    ]:

        with _state_lock:

            _admin_states.pop(
                user_id,
                None
            )

        bot.send_message(
            chat_id,
            "❌ عملیات افزودن کانال لغو شد."
        )

        return True

    if not re.fullmatch(
        r"@?[A-Za-z0-9_]{5,}",
        text
    ):

        bot.send_message(
            chat_id,
            "❌ آیدی کانال معتبر نیست.\n\n"
            "لطفاً آیدی را به شکل زیر ارسال کن:\n"
            "`@channel_username`"
        )

        return True

    result = add_channel(
        bot,
        text
    )

    if result == "success":

        with _state_lock:

            _admin_states.pop(
                user_id,
                None
            )

        bot.send_message(
            chat_id,
            "✅ **کانال با موفقیت اضافه شد.**\n\n"
            f"کانال: {text if text.startswith('@') else '@' + text}\n\n"
            "از این پس کاربران برای استفاده از ربات باید عضو این کانال باشند."
        )

    elif result == "duplicate":

        bot.send_message(
            chat_id,
            "⚠️ این کانال قبلاً در فهرست جوین اجباری ثبت شده است."
        )

    elif result == "not_admin":

        bot.send_message(
            chat_id,
            "❌ ربات در این کانال ادمین نیست.\n\n"
            "ابتدا ربات را به کانال اضافه کن و دسترسی ادمین بده، "
            "سپس دوباره تلاش کن."
        )

    elif result == "not_found":

        bot.send_message(
            chat_id,
            "❌ کانال پیدا نشد.\n\n"
            "آیدی کانال را بررسی کن و مطمئن شو کانال عمومی است."
        )

    elif result == "invalid":

        bot.send_message(
            chat_id,
            "❌ آیدی کانال معتبر نیست."
        )

    else:

        bot.send_message(
            chat_id,
            "❌ هنگام ثبت کانال خطایی رخ داد. دوباره تلاش کن."
        )

    return True


# ==========================================
# پردازش پیام‌های کاربران
# ==========================================

def handle_message(bot, message):

    sender = message.get("from") or {}

    user_id = sender.get("id")

    chat = message.get("chat") or {}

    chat_id = chat.get("id")

    if user_id is None or chat_id is None:
        return False

    # فقط چت خصوصی کاربران بررسی می‌شود.
    if chat.get("type") != "private":
        return False

    # دریافت پیام‌های مرحله افزودن کانال مدیر
    if handle_admin_message(bot, message):
        return True

    # مدیران محدودیت جوین اجباری ندارند.
    if is_admin(user_id):
        return False

    # اگر هیچ کانالی وجود ندارد، بدون بررسی خارج می‌شویم.
    channels = get_channels()

    if not channels:
        return False

    # بررسی عضویت
    if check_membership(user_id):
        return False

    # کاربر عضو نیست؛ پیام راهنما نمایش داده شود.
    show_join_message(
        bot,
        chat_id,
        user_id
    )

    return True


# ==========================================
# پردازش دکمه‌های جوین اجباری
# ==========================================

def handle_callback(bot, callback):

    data = callback.get("data") or ""

    callback_message = callback.get("message") or {}

    chat = callback_message.get("chat") or {}

    chat_id = chat.get("id")

    message_id = callback_message.get("message_id")

    sender = callback.get("from") or {}

    user_id = sender.get("id")

    if chat_id is None or user_id is None:
        return False

    # ======================================
    # بررسی عضویت کاربر
    # ======================================

    if data == "force_join:check":

        if is_admin(user_id):

            answer_callback(
                bot,
                callback,
                "شما مدیر ربات هستید."
            )

            return True

        answer_callback(
            bot,
            callback,
            "در حال بررسی عضویت شما..."
        )

        # بررسی اجباری و بدون استفاده از کش
        is_member = check_membership(
            user_id,
            force=True
        )

        if is_member:

            # حذف پیام جوین
            delete_join_message(
                bot,
                user_id
            )

            # پاک کردن پیام ثبت‌شده در صورت وجود
            with _state_lock:

                _prompt_messages.pop(
                    str(user_id),
                    None
                )

            bot.send_message(
                chat_id,
                "✅ عضویت شما با موفقیت تأیید شد.\n\n"
                "🎉 به گسترده‌چی خوش آمدید!\n"
                "اکنون می‌توانید از امکانات ربات استفاده کنید."
            )

            return True

        answer_callback(
            bot,
            callback,
            "❌ هنوز عضویت شما در تمام کانال‌ها تأیید نشده است.",
            True
        )

        return True

    # ======================================
    # بررسی دسترسی مدیریت
    # ======================================

    if not is_admin(user_id):

        answer_callback(
            bot,
            callback,
            "⛔ شما اجازه دسترسی به این بخش را ندارید.",
            True
        )

        return True

    # ======================================
    # باز کردن پنل
    # ======================================

    if data == "force_join:open":

        answer_callback(
            bot,
            callback
        )

        show_admin_menu(
            bot,
            chat_id
        )

        return True

    # ======================================
    # افزودن کانال
    # ======================================

    if data == "force_join:add":

        answer_callback(
            bot,
            callback
        )

        start_add_channel(
            bot,
            chat_id,
            user_id
        )

        return True

    # ======================================
    # لغو افزودن کانال
    # ======================================

    if data == "force_join:cancel_add":

        with _state_lock:

            _admin_states.pop(
                str(user_id),
                None
            )

        answer_callback(
            bot,
            callback,
            "عملیات لغو شد."
        )

        bot.send_message(
            chat_id,
            "❌ افزودن کانال لغو شد."
        )

        return True

    # ======================================
    # نمایش لیست کانال‌ها
    # ======================================

    if data == "force_join:list":

        answer_callback(
            bot,
            callback
        )

        show_channel_list(
            bot,
            chat_id
        )

        return True

    # ======================================
    # نمایش لیست حذف
    # ======================================

    if data == "force_join:remove":

        answer_callback(
            bot,
            callback
        )

        show_remove_list(
            bot,
            chat_id
        )

        return True

    # ======================================
    # حذف یک کانال
    # ======================================

    if data.startswith("force_join:remove_channel:"):

        channel_id = data.split(
            "force_join:remove_channel:",
            1
        )[1]

        success = remove_channel(
            channel_id
        )

        if success:

            answer_callback(
                bot,
                callback,
                "✅ کانال از جوین اجباری حذف شد."
            )

            show_remove_list(
                bot,
                chat_id,
                message_id
            )

        else:

            answer_callback(
                bot,
                callback,
                "❌ کانال پیدا نشد یا حذف آن ناموفق بود.",
                True
            )

        return True

    # ======================================
    # بستن پنل
    # ======================================

    if data == "force_join:close":

        answer_callback(
            bot,
            callback
        )

        try:

            bot.delete_message(
                chat_id,
                message_id
            )

        except Exception:
            pass

        return True

    return False
