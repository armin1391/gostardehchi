
# =============================================
# سیستم ثبت کانال گسترده‌چی
# =============================================

import json
import re

from database.database import connect, get_setting
from config import ADMIN_IDS


# =============================================
# تنظیمات
# =============================================

DAYS = [
    "شنبه",
    "یکشنبه",
    "دوشنبه",
    "سه‌شنبه",
    "چهارشنبه",
    "پنجشنبه",
    "جمعه"
]

MAX_DAILY_CAPACITY = 100


# =============================================
# دریافت نرخ فعلی پرداخت سین کانال
# =============================================

def get_channel_view_rate():

    try:

        rate = int(
            get_setting(
                "channel_view_price_per_1000",
                "20000"
            )
        )

        if rate <= 0:
            return 20000

        return rate

    except (ValueError, TypeError):

        return 20000


# =============================================
# محاسبه درآمد بر اساس تعداد بازدید
# =============================================

def calculate_view_income(views, rate):

    return round(
        int(views) * int(rate) / 1000
    )


# =============================================
# دسترسی مدیران
# =============================================

def is_admin(user_id):

    try:

        uid = int(user_id)

        return any(
            uid == int(admin_id)
            for admin_id in ADMIN_IDS
        )

    except (TypeError, ValueError):

        return False


# =============================================
# ابزارهای عمومی
# =============================================

def get_user_id(message):

    return int(message.get("from", {}).get("id", 0))


def get_chat_id(message):

    return message.get("chat", {}).get("id")


def get_user_info(message):

    user = message.get("from", {})

    return {
        "user_id": int(user.get("id", 0)),
        "first_name": user.get("first_name", ""),
        "username": user.get("username", "")
    }


def save_user(message):

    user = get_user_info(message)

    if not user["user_id"]:
        return

    with connect() as db:

        db.execute("""
            INSERT INTO users (
                user_id,
                first_name,
                username
            )
            VALUES (?, ?, ?)

            ON CONFLICT(user_id)
            DO UPDATE SET
                first_name = excluded.first_name,
                username = excluded.username
        """, (
            user["user_id"],
            user["first_name"],
            user["username"]
        ))


# =============================================
# مدیریت وضعیت کاربران
# =============================================

def save_state(user_id, step, data):

    with connect() as db:

        db.execute("""
            INSERT INTO user_states (
                user_id,
                step,
                data_json,
                updated_at
            )
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)

            ON CONFLICT(user_id)
            DO UPDATE SET
                step = excluded.step,
                data_json = excluded.data_json,
                updated_at = CURRENT_TIMESTAMP
        """, (
            user_id,
            step,
            json.dumps(data, ensure_ascii=False)
        ))


def get_state(user_id):

    with connect() as db:

        row = db.execute("""
            SELECT step, data_json
            FROM user_states
            WHERE user_id = ?
        """, (user_id,)).fetchone()

    if not row:
        return None

    try:

        data = json.loads(row["data_json"] or "{}")

    except (ValueError, TypeError):

        data = {}

    return {
        "step": row["step"],
        "data": data
    }


def delete_state(user_id):

    with connect() as db:

        db.execute("""
            DELETE FROM user_states
            WHERE user_id = ?
        """, (user_id,))


# =============================================
# دکمه‌های شیشه‌ای
# =============================================

def keyboard(rows):

    return {
        "inline_keyboard": rows
    }


def navigation_buttons():

    return [
        [
            {
                "text": "⬅️ مرحله قبل",
                "callback_data": "reg:back"
            },
            {
                "text": "❌ لغو ثبت",
                "callback_data": "reg:cancel"
            }
        ],
        [
            {
                "text": "🏠 صفحه اصلی",
                "callback_data": "reg:home"
            }
        ]
    ]


def send_step(bot, chat_id, text):

    bot.send_message(
        chat_id,
        text,
        reply_markup=keyboard(navigation_buttons())
    )


# =============================================
# ابزار بررسی لینک کانال
# =============================================

def normalize_channel_link(value):

    value = value.strip()

    if value.startswith("@"):
        return value

    match = re.fullmatch(
        r"https?://ble\.ir/([A-Za-z0-9_]+)/?",
        value
    )

    if match:
        return "@" + match.group(1)

    match = re.fullmatch(
        r"ble\.ir/([A-Za-z0-9_]+)/?",
        value
    )

    if match:
        return "@" + match.group(1)

    return None


# =============================================
# تشخیص خطای پیدا نشدن کانال
# =============================================

def is_channel_not_found_error(error):

    if not isinstance(error, dict):
        return False

    description = str(
        error.get("description", "")
    ).lower()

    not_found_phrases = [
        "chat not found",
        "channel not found",
        "not found",
        "chat_id_invalid",
        "invalid chat"
    ]

    return any(
        phrase in description
        for phrase in not_found_phrases
    )


# =============================================
# بررسی واقعی وجود کانال
# =============================================

def verify_channel(bot, channel_link):

    channel_identifier = normalize_channel_link(
        channel_link
    )

    if not channel_identifier:
        return False, None, "invalid"

    try:

        result, error = bot.get_chat_with_error(
            channel_identifier
        )

    except Exception:

        return False, None, "unknown"

    if not result:

        if is_channel_not_found_error(error):
            return False, None, "not_found"

        return False, None, "unknown"

    if not isinstance(result, dict):
        return False, None, "unknown"

    chat_type = result.get("type")

    if chat_type and chat_type != "channel":
        return False, None, "not_channel"

    channel_api_id = result.get("id")

    if not channel_api_id:
        channel_api_id = channel_identifier

    return True, {
        "channel_api_id": channel_api_id,
        "channel_api_username": result.get("username", ""),
        "channel_api_title": result.get("title", "")
    }, None


# =============================================
# درخواست ادمین کردن ربات در کانال
# =============================================

def show_channel_admin_request(bot, chat_id):

    rows = [
        [
            {
                "text": "✅ رباتو ادمین کردم",
                "callback_data": "reg:admin_done"
            }
        ],
        [
            {
                "text": "❓ رباتو نتونستم ادمین کنم 😕",
                "callback_data": "reg:admin_help"
            }
        ],
        [
            {
                "text": "❌ لغو",
                "callback_data": "reg:cancel"
            }
        ]
    ]

    bot.send_message(
        chat_id,
        "✅ کانال پیدا شد.\n\n"
        "حالا ربات گسترده‌چی رو داخل کانالت ادمین کن.\n\n"
        "⚠️ تمام مجوزهای لازم رو به ربات بده؛ "
        "به‌خصوص اجازه انتشار و حذف پیام‌ها.\n\n"
        "بعد از ادمین کردن ربات، روی دکمه «رباتو ادمین کردم» بزن "
        "تا دسترسی‌ها بررسی بشن.",
        reply_markup=keyboard(rows)
    )


# =============================================
# راهنمای ادمین کردن ربات
# =============================================

def show_channel_admin_help(bot, chat_id):

    bot.send_message(
        chat_id,
        "📌 راهنمای ادمین کردن گسترده‌چی\n\n"
        "۱. وارد کانالت شو.\n\n"
        "۲. وارد قسمت مدیران کانال شو.\n\n"
        "۳. گزینه افزودن مدیر جدید رو انتخاب کن.\n\n"
        "۴. عبارت «گسترده‌چی» رو جستجو کن.\n\n"
        "۵. ربات گسترده‌چی رو انتخاب کن.\n\n"
        "۶. تمام مجوزهای لازم رو فعال کن و ربات رو به مدیران اضافه کن.\n\n"
        "۷. به اینجا برگرد و روی دکمه «رباتو ادمین کردم» بزن.\n\n"
        "⚠️ دسترسی‌های ربات رو بعداً حذف نکن؛ "
        "برای انجام تبلیغات به این دسترسی‌ها نیاز داریم."
    )


# =============================================
# بررسی وضعیت و مجوزهای ربات در کانال
# =============================================

def check_bot_channel_permissions(bot, channel_api_id):

    try:

        bot_info = bot.get_me()

    except Exception:

        return False, "unknown"

    if not isinstance(bot_info, dict):
        return False, "unknown"

    bot_id = bot_info.get("id")

    if not bot_id:
        return False, "unknown"

    try:

        member, error = bot.get_chat_member_with_error(
            channel_api_id,
            bot_id
        )

    except Exception:

        return False, "unknown"

    if not isinstance(member, dict):

        if is_channel_not_found_error(error):
            return False, "channel_error"

        return False, "unknown"

    status = member.get("status")

    if status not in ("administrator", "creator"):
        return False, "not_admin"

    # مالک اصلی کانال تمام دسترسی‌ها را دارد.
    if status == "creator":
        return True, "ok"

    # برای انتشار و حذف تبلیغات این دو مجوز لازم‌اند.
    can_post = member.get("can_post_messages")
    can_delete = member.get("can_delete_messages")

    if can_post is None or can_delete is None:
        return False, "permissions_unknown"

    if can_post is not True or can_delete is not True:
        return False, "permissions_missing"

    return True, "ok"


# =============================================
# ادامه فرم پس از تأیید دسترسی ربات
# =============================================

def continue_registration_after_admin(bot, user_id, chat_id, data):

    save_state(
        user_id,
        "views",
        data
    )

    send_step(
        bot,
        chat_id,
        "👁 میانگین بازدید پست‌های کانالت در ۲۴ ساعت چقدره؟\n\n"
        "عدد تقریبی رو وارد کن.\n"
        "مثلاً: 100"
    )


# =============================================
# شروع ثبت کانال
# =============================================

def start_registration(bot, user_id, chat_id):

    with connect() as db:

        db.execute("""
            INSERT OR IGNORE INTO users (user_id)
            VALUES (?)
        """, (user_id,))

    save_state(
        user_id,
        "link",
        {}
    )

    send_step(
        bot,
        chat_id,
        "📢 ثبت کانال در گسترده‌چی\n\n"
        "لطفاً آیدی کانالت رو ارسال کن.\n\n"
        "مثال:\n"
        "@mychanel"
    )
# =============================================
# اعتبارسنجی لینک کانال
# =============================================

def valid_channel_link(value):

    value = value.strip()

    if re.fullmatch(
        r"@[A-Za-z0-9_]{3,64}",
        value
    ):

        return True

    if re.fullmatch(
        r"(https?://)?ble\.ir/[A-Za-z0-9_]+/?",
        value
    ):

        return True

    return False


# =============================================
# تبدیل اعداد فارسی و عربی
# =============================================

def normalize_number(value):

    translation = str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
        "01234567890123456789"
    )

    return value.translate(translation)


def valid_number(value):

    value = normalize_number(value)

    value = (
        value.replace(",", "")
        .replace("٬", "")
        .replace(" ", "")
    )

    if not value.isdigit():
        return None

    number = int(value)

    if number <= 0:
        return None

    return number


# =============================================
# ظرفیت هفتگی
# =============================================

def calculate_weekly_capacity(daily_capacity, holidays):

    holidays = set(holidays)

    if any(day < 0 or day >= 7 for day in holidays):
        return 0

    active_days = 7 - len(holidays)

    return daily_capacity * active_days


# =============================================
# نمایش روزهای تعطیل
# =============================================

def show_holidays(bot, chat_id, user_id, data):

    selected = data.get("holidays", [])

    rows = []

    for index, day in enumerate(DAYS):

        mark = "✅" if index in selected else "▫️"

        rows.append([
            {
                "text": f"{mark} {day}",
                "callback_data": f"reg:day:{index}"
            }
        ])

    rows.append([
        {
            "text": "✅ تأیید روزهای تعطیل",
            "callback_data": "reg:days_ok"
        }
    ])

    rows.extend(navigation_buttons())

    bot.send_message(
        chat_id,
        "📅 روزهای تعطیل کانالت رو انتخاب کن.\n\n"
        "می‌تونی چند روز رو انتخاب کنی.\n"
        "تبلیغات فقط در روزهای فعال منتشر می‌شن.\n\n"
        f"روزهای انتخاب‌شده: "
        f"{'، '.join(DAYS[i] for i in selected) if selected else 'هیچ‌کدام'}",
        reply_markup=keyboard(rows)
    )


# =============================================
# نمایش تأیید نهایی برای مالک کانال
# =============================================

def show_final_confirmation(bot, chat_id, data):

    holidays = sorted(set(data.get("holidays", [])))

    holidays_text = (
        "، ".join(DAYS[i] for i in holidays)
        if holidays
        else "بدون تعطیلی"
    )

    daily_capacity = data["daily_capacity"]

    weekly_capacity = calculate_weekly_capacity(
        daily_capacity,
        holidays
    )

    rate = get_channel_view_rate()

    income_500 = calculate_view_income(500, rate)
    income_1000 = calculate_view_income(1000, rate)
    income_2000 = calculate_view_income(2000, rate)

    text = (
        "📋 بررسی نهایی اطلاعات کانال\n\n"
        f"🔗 لینک کانال: {data['channel_link']}\n"
        f"👁 میانگین بازدید روزانه: {data['average_views']:,}\n"
        f"👥 تعداد اعضا: {data['members']:,}\n"
        f"📢 ظرفیت تبلیغ روزانه: {daily_capacity}\n"
        f"📅 روزهای تعطیل: {holidays_text}\n"
        f"📊 ظرفیت تبلیغ هفتگی: {weekly_capacity}\n\n"

        "━━━━━━━━━━━━━━━━━━\n"
        "💰 نحوه محاسبه درآمد شما\n\n"

        "درآمد کانال بر اساس تعداد بازدید واقعی تبلیغات محاسبه می‌شود.\n\n"

        f"💵 به‌ازای هر ۱۰۰۰ بازدید، {rate:,} تومان دریافت می‌کنید.\n\n"

        "بازدید تمام تبلیغاتی که در طول هفته در کانالت منتشر می‌شوند، "
        "با یکدیگر جمع خواهند شد و درآمد شما بر اساس مجموع بازدیدها "
        "در پایان هفته محاسبه می‌شود.\n\n"

        "مثال:\n"
        f"👁 ۵۰۰ بازدید = {income_500:,} تومان\n"
        f"👁 ۱۰۰۰ بازدید = {income_1000:,} تومان\n"
        f"👁 ۲۰۰۰ بازدید = {income_2000:,} تومان\n\n"

        "حتی اگر هر تبلیغ بازدید کمی داشته باشد، "
        "تمام بازدیدها روی هم جمع می‌شوند و مبلغ نهایی "
        "بر اساس مجموع آن‌ها محاسبه خواهد شد.\n\n"

        "💳 پرداخت درآمد به‌صورت هفتگی انجام می‌شود.\n"
        "برای دریافت مبلغ، باید شناسه کاربری یا شماره کارت "
        "خود را ثبت کنید.\n\n"

        "━━━━━━━━━━━━━━━━━━\n"
        "آیا با این شرایط همکاری موافقی؟"
    )

    rows = [
        [
            {
                "text": "✅ تأیید می‌کنم",
                "callback_data": "reg:confirm"
            },
            {
                "text": "❌ رد می‌کنم",
                "callback_data": "reg:decline"
            }
        ]
    ]

    bot.send_message(
        chat_id,
        text,
        reply_markup=keyboard(rows)
    )


# =============================================
# ارسال درخواست کانال برای ادمین‌ها
# =============================================

def send_admin_channel_request(bot, channel_id, admin_text):

    buttons = keyboard([
        [
            {
                "text": "✅ تأیید کانال",
                "callback_data": f"channeladmin:approve:{channel_id}"
            }
        ],
        [
            {
                "text": "✉️ ارسال پیام به کاربر",
                "callback_data": f"channeladmin:message:{channel_id}"
            }
        ],
        [
            {
                "text": "❌ رد کانال",
                "callback_data": f"channeladmin:reject:{channel_id}"
            }
        ]
    ])

    for admin_id in ADMIN_IDS:

        bot.send_message(
            admin_id,
            admin_text,
            reply_markup=buttons
        )


# =============================================
# ثبت نهایی درخواست کانال
# =============================================

def submit_channel(bot, user_id, chat_id, data):

    holidays = sorted(set(data.get("holidays", [])))

    daily_capacity = data["daily_capacity"]

    weekly_capacity = calculate_weekly_capacity(
        daily_capacity,
        holidays
    )

    if weekly_capacity <= 0:

        bot.send_message(
            chat_id,
            "❌ ظرفیت هفتگی معتبر نیست."
        )

        return

    link = data["channel_link"]

    with connect() as db:

        duplicate = db.execute("""
            SELECT id, status
            FROM channels
            WHERE channel_id = ?
        """, (link,)).fetchone()

        if duplicate and duplicate["status"] != "rejected":

            send_step(
                bot,
                chat_id,
                "❌ این کانال قبلاً ثبت شده یا درخواست ثبت آن وجود دارد."
            )

            delete_state(user_id)

            return

        if duplicate:

            result = db.execute("""
                UPDATE channels
                SET
                    owner_id = ?,
                    channel_link = ?,
                    average_views = ?,
                    members = ?,
                    daily_capacity = ?,
                    weekly_capacity = ?,
                    holidays = ?,
                    status = 'pending',
                    submitted_at = CURRENT_TIMESTAMP,
                    approved_at = NULL
                WHERE id = ?
                  AND status = 'rejected'
            """, (
                user_id,
                link,
                data["average_views"],
                data["members"],
                daily_capacity,
                weekly_capacity,
                json.dumps(holidays),
                duplicate["id"]
            ))

            if result.rowcount != 1:

                send_step(
                    bot,
                    chat_id,
                    "❌ وضعیت درخواست تغییر کرده؛ لطفاً دوباره تلاش کن."
                )

                delete_state(user_id)

                return

            channel_id = duplicate["id"]

        else:

            cursor = db.execute("""
                INSERT INTO channels (
                    owner_id,
                    channel_id,
                    channel_link,
                    average_views,
                    members,
                    daily_capacity,
                    weekly_capacity,
                    holidays,
                    status,
                    submitted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', CURRENT_TIMESTAMP)
            """, (
                user_id,
                link,
                link,
                data["average_views"],
                data["members"],
                daily_capacity,
                weekly_capacity,
                json.dumps(holidays)
            ))

            channel_id = cursor.lastrowid

    delete_state(user_id)

    holidays_text = (
        "، ".join(DAYS[i] for i in holidays)
        if holidays
        else "بدون تعطیلی"
    )

    summary = (
        "✅ درخواست ثبت کانال با موفقیت ارسال شد.\n\n"
        f"🔗 لینک کانال: {link}\n"
        f"👁 بازدید تقریبی روزانه: {data['average_views']:,}\n"
        f"👥 تعداد اعضا: {data['members']:,}\n"
        f"📢 ظرفیت روزانه: {daily_capacity}\n"
        f"📅 روزهای تعطیل: {holidays_text}\n"
        f"📊 ظرفیت هفتگی: {weekly_capacity}\n\n"
        "درخواستت برای مدیریت ارسال شد.\n"
        "پس از بررسی، نتیجه از طریق ربات بهت اطلاع داده می‌شه."
    )

    bot.send_message(
        chat_id,
        summary
    )

    rate = get_channel_view_rate()

    admin_text = (
        "📥 درخواست جدید ثبت کانال\n\n"
        f"🆔 شناسه درخواست: {channel_id}\n"
        f"👤 شناسه مالک: {user_id}\n"
        f"🔗 لینک کانال: {link}\n"
        f"👁 میانگین بازدید روزانه: {data['average_views']:,}\n"
        f"👥 تعداد اعضا: {data['members']:,}\n"
        f"📢 ظرفیت روزانه: {daily_capacity}\n"
        f"📅 روزهای تعطیل: {holidays_text}\n"
        f"📊 ظرفیت هفتگی: {weekly_capacity}\n\n"
        "💰 شرایط درآمد:\n"
        f"به‌ازای هر ۱۰۰۰ بازدید واقعی، {rate:,} تومان."
    )

    send_admin_channel_request(
        bot,
        channel_id,
        admin_text
    )


# =============================================
# دریافت پیام ادمین برای مالک کانال
# =============================================

def handle_admin_message(bot, user_id, chat_id, data, text):

    if not is_admin(user_id):
        return True

    channel_id = data.get("channel_id")

    with connect() as db:

        channel = db.execute("""
            SELECT *
            FROM channels
            WHERE id = ?
              AND status = 'pending'
        """, (channel_id,)).fetchone()

    if not channel:

        delete_state(user_id)

        bot.send_message(
            chat_id,
            "❌ این درخواست دیگر در انتظار بررسی نیست."
        )

        return True

    if not text:

        bot.send_message(
            chat_id,
            "❌ لطفاً متن پیام رو ارسال کن."
        )

        return True

    bot.send_message(
        channel["owner_id"],
        "📩 پیام مدیریت گسترده‌چی درباره درخواست کانالت:\n\n"
        f"{text}"
    )

    delete_state(user_id)

    bot.send_message(
        chat_id,
        "✅ پیام با موفقیت برای مالک کانال ارسال شد."
    )

    return True


# =============================================
# مدیریت پیام‌های فرم
# =============================================

def handle_message(bot, message):

    user_id = get_user_id(message)
    chat_id = get_chat_id(message)

    if not user_id or not chat_id:
        return False

    save_user(message)

    text = message.get("text", "").strip()

    state = get_state(user_id)

    if not state:
        return False

    step = state["step"]
    data = state["data"]

    # =================================
    # لینک کانال
    # =================================

    if step == "link":

        if not valid_channel_link(text):

            send_step(
                bot,
                chat_id,
                "❌ لینک معتبر نیست.\n"
                "لطفاً لینک کانال رو دوباره ارسال کن."
            )

            return True

        # بررسی واقعی وجود کانال

        found, channel_info, error_type = verify_channel(
            bot,
            text
        )

        if not found:

            if error_type == "not_found":

                bot.send_message(
                    chat_id,
                    "❌ کانالی با این لینک پیدا نشد.\n\n"
                    "لطفاً لینک صحیح کانالت رو دوباره ارسال کن."
                )

            elif error_type == "not_channel":

                bot.send_message(
                    chat_id,
                    "❌ لینکی که فرستادی مربوط به یک کانال نیست.\n\n"
                    "لطفاً لینک کانال رو ارسال کن."
                )

            else:

                bot.send_message(
                    chat_id,
                    "⚠️ در حال حاضر امکان بررسی لینک کانال وجود نداره.\n\n"
                    "لطفاً چند لحظه بعد دوباره لینک کانالت رو ارسال کن."
                )

            # وضعیت همچنان link باقی می‌ماند.

            save_state(
                user_id,
                "link",
                data
            )

            return True

        data["channel_link"] = text
        data["channel_api_id"] = channel_info["channel_api_id"]
        data["channel_api_username"] = channel_info["channel_api_username"]

        save_state(
            user_id,
            "channel_admin",
            data
        )

        show_channel_admin_request(
            bot,
            chat_id
        )

        return True

    # =================================
    # انتظار برای ادمین کردن ربات
    # =================================

    if step == "channel_admin":

        bot.send_message(
            chat_id,
            "⏳ ابتدا ربات گسترده‌چی رو در کانالت ادمین کن.\n\n"
            "بعد از انجام این کار، دکمه «رباتو ادمین کردم» رو بزن."
        )

        return True

    # =================================
    # بازدید روزانه
    # =================================

    if step == "views":

        number = valid_number(text)

        if number is None:

            send_step(
                bot,
                chat_id,
                "❌ لطفاً فقط یک عدد معتبر وارد کن."
            )

            return True

        data["average_views"] = number

        save_state(user_id, "members", data)

        send_step(
            bot,
            chat_id,
            "👥 کانالت چند عضو داره؟\n\n"
            "تعداد تقریبی اعضا رو وارد کن."
        )

        return True

    # =================================
    # تعداد اعضا
    # =================================

    if step == "members":

        number = valid_number(text)

        if number is None:

            send_step(
                bot,
                chat_id,
                "❌ لطفاً تعداد اعضا رو به صورت عدد وارد کن."
            )

            return True

        data["members"] = number

        save_state(user_id, "capacity", data)

        send_step(
            bot,
            chat_id,
            "📢 روزانه حداکثر چند تبلیغ می‌خوای در کانالت منتشر بشه؟\n\n"
            "مثلاً اگر عدد ۲ رو وارد کنی، "
            "در روزهای فعال حداکثر ۲ تبلیغ منتشر می‌شه.\n\n"
            "ظرفیت بیشتر می‌تونه درآمد بیشتری ایجاد کنه."
        )

        return True

    # =================================
    # ظرفیت روزانه
    # =================================

    if step == "capacity":

        number = valid_number(text)

        if number is None:

            send_step(
                bot,
                chat_id,
                "❌ لطفاً ظرفیت روزانه رو به صورت عدد وارد کن."
            )

            return True

        if number > MAX_DAILY_CAPACITY:

            send_step(
                bot,
                chat_id,
                f"❌ ظرفیت روزانه نمی‌تونه بیشتر از {MAX_DAILY_CAPACITY} باشه."
            )

            return True

        data["daily_capacity"] = number
        data["holidays"] = []

        weekly = number * 7

        save_state(user_id, "holidays", data)

        bot.send_message(
            chat_id,
            f"📊 ظرفیت هفتگی اولیه کانالت: {weekly} تبلیغ\n\n"
            "حالا روزهای تعطیل کانالت رو انتخاب کن.\n"
            "ظرفیت نهایی بر اساس روزهای فعال محاسبه می‌شه."
        )

        show_holidays(
            bot,
            chat_id,
            user_id,
            data
        )

        return True

    # =================================
    # پیام ادمین به مالک کانال
    # =================================

    if step == "admin_message":

        return handle_admin_message(
            bot,
            user_id,
            chat_id,
            data,
            text
        )

    # =================================
    # قیمت ادمین - بخش قدیمی
    # =================================

    if step == "admin_price":

        return handle_admin_price(
            bot,
            user_id,
            chat_id,
            data,
            text
        )

    # =================================
    # پیشنهاد قیمت مالک - بخش قدیمی
    # =================================

    if step == "owner_counter":

        return handle_owner_counter(
            bot,
            user_id,
            chat_id,
            data,
            text
        )

    return False


# =============================================
# بازگشت به مرحله قبل
# =============================================

def go_back(bot, user_id, chat_id):

    state = get_state(user_id)

    if not state:
        return

    step = state["step"]
    data = state["data"]

    previous = {
        "views": "link",
        "members": "views",
        "capacity": "members",
        "holidays": "capacity"
    }

    if step not in previous:

        bot.send_message(
            chat_id,
            "امکان بازگشت از این مرحله وجود نداره."
        )

        return

    new_step = previous[step]

    save_state(
        user_id,
        new_step,
        data
    )

    messages = {
        "link": "لینک کانالت رو ارسال کن.",
        "views": "میانگین بازدید ۲۴ ساعته کانالت رو وارد کن.",
        "members": "تعداد اعضای کانالت رو وارد کن.",
        "capacity": "حداکثر تعداد تبلیغ روزانه رو وارد کن."
    }

    send_step(
        bot,
        chat_id,
        messages[new_step]
    )


# =============================================
# فعال‌سازی قرارداد - بخش قدیمی
# =============================================

def activate_contract(channel_id, price, offer_id):

    if price <= 0:
        return False

    with connect() as db:

        channel = db.execute("""
            SELECT *
            FROM channels
            WHERE id = ?
              AND status = 'pending'
        """, (channel_id,)).fetchone()

        if not channel:
            return False

        capacity = channel["weekly_capacity"]

        if capacity <= 0:
            return False

        existing = db.execute("""
            SELECT id
            FROM contracts
            WHERE channel_id = ?
              AND status = 'active'
        """, (channel_id,)).fetchone()

        if existing:
            return False

        offer = db.execute("""
            SELECT *
            FROM price_offers
            WHERE id = ?
              AND channel_id = ?
              AND weekly_price = ?
              AND status = 'pending'
        """, (
            offer_id,
            channel_id,
            price
        )).fetchone()

        if not offer:
            return False

        db.execute("""
            UPDATE channels
            SET
                status = 'active',
                agreed_weekly_price = ?,
                approved_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND status = 'pending'
        """, (
            price,
            channel_id
        ))

        db.execute("""
            UPDATE price_offers
            SET status = 'accepted'
            WHERE id = ?
        """, (offer_id,))

        db.execute("""
            UPDATE price_offers
            SET status = 'rejected'
            WHERE channel_id = ?
              AND id != ?
              AND status = 'pending'
        """, (
            channel_id,
            offer_id
        ))

        db.execute("""
            INSERT INTO contracts (
                channel_id,
                weekly_price,
                weekly_capacity,
                price_per_ad,
                status
            )
            VALUES (?, ?, ?, ?, 'active')
        """, (
            channel_id,
            price,
            capacity,
            price / capacity
        ))

    return True


# =============================================
# دریافت آخرین پیشنهاد معتبر - بخش قدیمی
# =============================================

def get_latest_offer(channel_id, offer_type):

    with connect() as db:

        return db.execute("""
            SELECT *
            FROM price_offers
            WHERE channel_id = ?
              AND offer_type = ?
              AND status = 'pending'
            ORDER BY id DESC
            LIMIT 1
        """, (
            channel_id,
            offer_type
        )).fetchone()


# =============================================
# دریافت قیمت پیشنهادی ادمین - بخش قدیمی
# =============================================

def handle_admin_price(bot, user_id, chat_id, data, text):

    if not is_admin(user_id):
        return True

    price = valid_number(text)

    if price is None:

        bot.send_message(
            chat_id,
            "❌ مبلغ معتبر نیست.\n"
            "مبلغ رو به تومان و به صورت عدد وارد کن."
        )

        return True

    channel_id = data.get("channel_id")

    with connect() as db:

        channel = db.execute("""
            SELECT *
            FROM channels
            WHERE id = ?
              AND status = 'pending'
        """, (channel_id,)).fetchone()

        if not channel:

            delete_state(user_id)

            bot.send_message(
                chat_id,
                "❌ این درخواست دیگر در انتظار قیمت‌گذاری نیست."
            )

            return True

        db.execute("""
            INSERT INTO price_offers (
                channel_id,
                offered_by,
                weekly_price,
                offer_type,
                status
            )
            VALUES (?, ?, ?, 'admin', 'pending')
        """, (
            channel_id,
            user_id,
            price
        ))

    delete_state(user_id)

    bot.send_message(
        channel["owner_id"],
        "💰 قیمت پیشنهادی گسترده‌چی\n\n"
        f"مبلغ هفتگی: {price:,} تومان\n\n"
        "این مبلغ بر اساس اطلاعات کانالت پیشنهاد شده.\n"
        "می‌تونی قبولش کنی یا مبلغ دیگه‌ای پیشنهاد بدی.",
        reply_markup=keyboard([
            [
                {
                    "text": "✅ تأیید قیمت",
                    "callback_data": f"owner:accept:{channel_id}"
                },
                {
                    "text": "✏️ تغییر قیمت",
                    "callback_data": f"owner:counter:{channel_id}"
                }
            ]
        ])
    )

    bot.send_message(
        chat_id,
        "✅ قیمت پیشنهادی برای مالک ارسال شد."
    )

    return True


# =============================================
# دریافت پیشنهاد قیمت مالک - بخش قدیمی
# =============================================

def handle_owner_counter(bot, user_id, chat_id, data, text):

    channel_id = data.get("channel_id")

    with connect() as db:

        channel = db.execute("""
            SELECT *
            FROM channels
            WHERE id = ?
              AND status = 'pending'
        """, (channel_id,)).fetchone()

    if not channel or channel["owner_id"] != user_id:

        delete_state(user_id)

        return True

    price = valid_number(text)

    if price is None:

        bot.send_message(
            chat_id,
            "❌ لطفاً مبلغ پیشنهادی رو به تومان و به صورت عدد وارد کن."
        )

        return True

    with connect() as db:

        db.execute("""
            INSERT INTO price_offers (
                channel_id,
                offered_by,
                weekly_price,
                offer_type,
                status
            )
            VALUES (?, ?, ?, 'owner', 'pending')
        """, (
            channel_id,
            user_id,
            price
        ))

    delete_state(user_id)

    bot.send_message(
        chat_id,
        "✅ پیشنهاد قیمتت برای مدیریت ارسال شد."
    )

    send_owner_offer_to_admins(
        bot,
        channel_id,
        user_id,
        channel,
        price
    )

    return True


# =============================================
# مدیریت کلیک دکمه‌ها
# =============================================

def handle_callback(bot, callback):

    user = callback.get("from", {})

    user_id = int(user.get("id", 0))

    callback_id = callback.get("id")

    data = callback.get("data", "")

    message = callback.get("message", {})

    chat_id = message.get("chat", {}).get("id")

    if not user_id or not callback_id:
        return False

    bot.answer_callback_query(callback_id)

    if not chat_id:
        return True

    # =================================
    # دکمه‌های فرم ثبت کانال
    # =================================

    if data == "reg:back":

        go_back(
            bot,
            user_id,
            chat_id
        )

        return True

    # =================================
    # لغو ثبت کانال
    # =================================

    if data == "reg:cancel":

        delete_state(user_id)

        bot.send_message(
            chat_id,
            "ثبت کانال لغو شد.\n\n"
            "به صفحه اصلی برگشتی."
        )

        return True

    # =================================
    # بازگشت بی‌سروصدا به صفحه اصلی
    # مدیریت نمایش منوی اصلی در main.py است
    # =================================

    if data == "reg:home":

        state = get_state(user_id)

        if state and state["step"] in (
            "link",
            "channel_admin",
            "views",
            "members",
            "capacity",
            "holidays",
            "final_confirmation"
        ):

            delete_state(user_id)

        return True

    # =================================
    # راهنمای ادمین کردن ربات
    # =================================

    if data == "reg:admin_help":

        state = get_state(user_id)

        if not state or state["step"] != "channel_admin":
            return True

        show_channel_admin_help(
            bot,
            chat_id
        )

        return True

    # =================================
    # بررسی ادمین بودن ربات
    # =================================

    if data == "reg:admin_done":

        state = get_state(user_id)

        if not state or state["step"] != "channel_admin":
            return True

        channel_api_id = state["data"].get("channel_api_id")

        if not channel_api_id:

            bot.send_message(
                chat_id,
                "❌ اطلاعات کانال پیدا نشد.\n\n"
                "لطفاً ثبت کانال رو از ابتدا شروع کن."
            )

            delete_state(user_id)

            return True

        success, result = check_bot_channel_permissions(
            bot,
            channel_api_id
        )

        if not success:

            if result == "not_admin":

                message_text = (
                    "❌ ربات گسترده‌چی هنوز در کانالت ادمین نیست.\n\n"
                    "لطفاً ربات رو به مدیران کانال اضافه کن "
                    "و تمام مجوزهای لازم رو فعال کن.\n\n"
                    "بعد دوباره روی «رباتو ادمین کردم» بزن."
                )

            elif result == "permissions_missing":

                message_text = (
                    "⚠️ ربات ادمین کانال هست، اما تمام مجوزهای لازم رو نداره.\n\n"
                    "لطفاً اجازه انتشار پیام و حذف پیام‌ها رو فعال کن.\n\n"
                    "بعد دوباره روی «رباتو ادمین کردم» بزن."
                )

            elif result == "permissions_unknown":

                message_text = (
                    "⚠️ وضعیت مجوزهای ربات از طرف API قابل تأیید نیست.\n\n"
                    "لطفاً وارد تنظیمات مدیران کانال شو و مطمئن شو "
                    "مجوز انتشار و حذف پیام‌ها برای ربات فعال هستند.\n\n"
                    "سپس دوباره بررسی رو انجام بده."
                )

            elif result == "channel_error":

                message_text = (
                    "❌ هنگام بررسی کانال خطایی رخ داد.\n\n"
                    "لطفاً مطمئن شو کانال همچنان در دسترسه "
                    "و دوباره تلاش کن."
                )

            else:

                message_text = (
                    "⚠️ در حال حاضر امکان بررسی دسترسی ربات وجود نداره.\n\n"
                    "لطفاً چند لحظه بعد دوباره تلاش کن."
                )

            bot.send_message(
                chat_id,
                message_text
            )

            return True

        # دسترسی‌ها تأیید شدند؛ ادامه فرم قبلی

        continue_registration_after_admin(
            bot,
            user_id,
            chat_id,
            state["data"]
        )

        return True

    # =================================
    # انتخاب روز تعطیل
    # =================================

    if data.startswith("reg:day:"):

        state = get_state(user_id)

        if not state or state["step"] != "holidays":
            return True

        try:

            index = int(data.split(":")[2])

        except (ValueError, IndexError):

            return True

        if index < 0 or index >= 7:
            return True

        holidays = state["data"].get("holidays", [])

        if index in holidays:

            holidays.remove(index)

        else:

            holidays.append(index)

        holidays.sort()

        state["data"]["holidays"] = holidays

        save_state(
            user_id,
            "holidays",
            state["data"]
        )

        show_holidays(
            bot,
            chat_id,
            user_id,
            state["data"]
        )

        return True

    # =================================
    # تأیید روزهای تعطیل
    # =================================

    if data == "reg:days_ok":

        state = get_state(user_id)

        if not state or state["step"] != "holidays":
            return True

        show_final_confirmation(
            bot,
            chat_id,
            state["data"]
        )

        save_state(
            user_id,
            "final_confirmation",
            state["data"]
        )

        return True

    # =================================
    # تأیید نهایی مالک کانال
    # =================================

    if data == "reg:confirm":

        state = get_state(user_id)

        if not state or state["step"] != "final_confirmation":
            return True

        submit_channel(
            bot,
            user_id,
            chat_id,
            state["data"]
        )

        return True

    # =================================
    # رد شرایط همکاری توسط مالک
    # =================================

    if data == "reg:decline":

        state = get_state(user_id)

        if not state or state["step"] != "final_confirmation":
            return True

        delete_state(user_id)

        bot.send_message(
            chat_id,
            "❌ شرایط همکاری تأیید نشد.\n\n"
            "درخواست ثبت کانال لغو شد."
        )

        return True

    # =================================
    # دکمه‌های مدیریت کانال
    # =================================

    if data.startswith("channeladmin:"):

        if not is_admin(user_id):
            return True

        parts = data.split(":")

        if len(parts) != 3:
            return True

        action = parts[1]

        try:

            channel_id = int(parts[2])

        except ValueError:

            return True

        with connect() as db:

            channel = db.execute("""
                SELECT *
                FROM channels
                WHERE id = ?
            """, (channel_id,)).fetchone()

        if not channel:

            bot.send_message(
                chat_id,
                "درخواست پیدا نشد."
            )

            return True

        if channel["status"] != "pending":

            bot.send_message(
                chat_id,
                "این درخواست دیگر در وضعیت انتظار نیست."
            )

            return True

        # ---------------------------------
        # ارسال پیام به مالک کانال
        # ---------------------------------

        if action == "message":

            save_state(
                user_id,
                "admin_message",
                {"channel_id": channel_id}
            )

            bot.send_message(
                chat_id,
                "✉️ پیام موردنظرت رو برای مالک کانال ارسال کن."
            )

            return True

        # ---------------------------------
        # تأیید کانال
        # ---------------------------------

        if action == "approve":

            with connect() as db:

                result = db.execute("""
                    UPDATE channels
                    SET
                        status = 'active',
                        approved_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                      AND status = 'pending'
                """, (channel_id,))

            if result.rowcount == 0:

                bot.send_message(
                    chat_id,
                    "❌ این درخواست قبلاً بررسی شده."
                )

                return True

            bot.send_message(
                channel["owner_id"],
                "🎉 کانالت در گسترده‌چی تأیید شد!\n\n"
                f"🔗 لینک کانال: {channel['channel_link']}\n\n"
                "درخواست ثبت کانالت با موفقیت تأیید شد.\n"
                "برای شروع انتشار تبلیغات، مراحل بعدی از طریق ربات بهت اطلاع داده می‌شه."
            )

            bot.send_message(
                chat_id,
                "✅ کانال با موفقیت تأیید شد."
            )

            return True

        # ---------------------------------
        # رد کانال
        # ---------------------------------

        if action == "reject":

            with connect() as db:

                db.execute("""
                    UPDATE channels
                    SET status = 'rejected'
                    WHERE id = ?
                      AND status = 'pending'
                """, (channel_id,))

            delete_state(user_id)

            bot.send_message(
                channel["owner_id"],
                "❌ درخواست ثبت کانالت توسط مدیریت رد شد."
            )

            bot.send_message(
                chat_id,
                "✅ درخواست رد شد."
            )

            return True

        return True

    # =================================
    # دکمه‌های مالک کانال - بخش قدیمی
    # =================================

    if data.startswith("owner:"):

        parts = data.split(":")

        if len(parts) != 3:
            return True

        action = parts[1]

        try:

            channel_id = int(parts[2])

        except ValueError:

            return True

        with connect() as db:

            channel = db.execute("""
                SELECT *
                FROM channels
                WHERE id = ?
                  AND owner_id = ?
                  AND status = 'pending'
            """, (
                channel_id,
                user_id
            )).fetchone()

        if not channel:
            return True

        # ---------------------------------
        # قبول قیمت ادمین
        # ---------------------------------

        if action == "accept":

            offer = get_latest_offer(
                channel_id,
                "admin"
            )

            if not offer:
                return True

            success = activate_contract(
                channel_id,
                offer["weekly_price"],
                offer["id"]
            )

            if not success:

                bot.send_message(
                    chat_id,
                    "❌ این پیشنهاد دیگر قابل تأیید نیست."
                )

                return True

            bot.send_message(
                chat_id,
                "🎉 قیمت توافق شد!\n\n"
                f"مبلغ هفتگی: {offer['weekly_price']:,} تومان\n"
                f"ظرفیت هفتگی: {channel['weekly_capacity']}\n\n"
                "قرارداد ثبت شد.\n"
                "برای شروع همکاری، دسترسی‌های لازم ربات باید بررسی بشه."
            )

            return True

        # ---------------------------------
        # پیشنهاد قیمت جدید مالک
        # ---------------------------------

        if action == "counter":

            save_state(
                user_id,
                "owner_counter",
                {"channel_id": channel_id}
            )

            bot.send_message(
                chat_id,
                "✏️ مبلغ پیشنهادی خودت رو به تومان وارد کن."
            )

            return True

        return True

    return False


# =============================================
# ارسال مجدد درخواست‌های ثبت کانال برای ادمین
# گسترده‌چی
# =============================================

def resend_channel_request_to_admin(
    bot,
    admin_id,
    channel
):

    holidays = []

    try:

        holidays = json.loads(
            channel["holidays"] or "[]"
        )

    except (ValueError, TypeError):

        holidays = []

    holidays_text = (
        "، ".join(
            DAYS[i]
            for i in holidays
            if isinstance(i, int) and 0 <= i < 7
        )
        if holidays
        else "بدون تعطیلی"
    )

    rate = get_channel_view_rate()

    admin_text = (
        "📥 درخواست ثبت کانال\n\n"
        f"🆔 شناسه درخواست: {channel['id']}\n"
        f"👤 شناسه مالک: {channel['owner_id']}\n"
        f"🔗 لینک کانال: {channel['channel_link']}\n"
        f"👁 میانگین بازدید روزانه: {channel['average_views']:,}\n"
        f"👥 تعداد اعضا: {channel['members']:,}\n"
        f"📢 ظرفیت روزانه: {channel['daily_capacity']}\n"
        f"📅 روزهای تعطیل: {holidays_text}\n"
        f"📊 ظرفیت هفتگی: {channel['weekly_capacity']}\n\n"
        "💰 شرایط درآمد:\n"
        f"به‌ازای هر ۱۰۰۰ بازدید واقعی، {rate:,} تومان."
    )

    buttons = keyboard([
        [
            {
                "text": "✅ تأیید کانال",
                "callback_data": (
                    f"channeladmin:approve:{channel['id']}"
                )
            }
        ],
        [
            {
                "text": "✉️ ارسال پیام به کاربر",
                "callback_data": (
                    f"channeladmin:message:{channel['id']}"
                )
            }
        ],
        [
            {
                "text": "❌ رد کانال",
                "callback_data": (
                    f"channeladmin:reject:{channel['id']}"
                )
            }
        ]
    ])

    bot.send_message(
        admin_id,
        admin_text,
        reply_markup=buttons
    )


# =============================================
# دریافت درخواست‌های در انتظار بررسی
# =============================================

def get_pending_channel_requests():

    with connect() as db:

        rows = db.execute("""
            SELECT *
            FROM channels
            WHERE status = 'pending'
            ORDER BY id DESC
        """).fetchall()

    return rows


# =============================================
# ارسال مجدد تمام درخواست‌های در انتظار
# فقط برای ادمین درخواست‌کننده
# =============================================

def resend_all_pending_channel_requests(
    bot,
    admin_id
):

    if not is_admin(admin_id):
        return

    requests = get_pending_channel_requests()

    if not requests:

        bot.send_message(
            admin_id,
            "✅ هیچ درخواست ثبت کانالِ در انتظار بررسی وجود نداره."
        )

        return

    bot.send_message(
        admin_id,
        f"📢 تعداد درخواست‌های در انتظار بررسی: {len(requests)}\n\n"
        "درخواست‌ها در ادامه ارسال می‌شن."
    )

    sent = 0

    for channel in requests:

        try:

            resend_channel_request_to_admin(
                bot,
                admin_id,
                channel
            )

            sent += 1

        except Exception:

            import logging

            logging.exception(
                "Failed to resend channel request: %s",
                channel["id"]
            )

    bot.send_message(
        admin_id,
        "📊 ارسال درخواست‌ها به پایان رسید.\n\n"
        f"✅ ارسال موفق: {sent}\n"
        f"📥 کل درخواست‌های انتظار: {len(requests)}"
    )
