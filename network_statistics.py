# =====================================
# آمار شبکه گسترده‌چی
# =====================================

import time
from datetime import datetime

from database.database import connect


# =====================================
# تنظیمات
# =====================================

REFRESH_INTERVAL = 60 * 60

STATISTICS_BUTTON = "📊 آمار مجموعه گسترده‌چی"

_cached_statistics = None
_last_refresh_time = 0


# =====================================
# محاسبه آمار از دیتابیس
# =====================================

def calculate_statistics():

    db = connect()

    try:

        # تعداد کانال‌ها و مجموع اعضای کانال‌های فعال
        channels = db.execute("""
            SELECT
                COUNT(*) AS total_channels,
                COALESCE(SUM(members), 0) AS total_members
            FROM channels
            WHERE status = 'active'
        """).fetchone()

        # تعداد تبلیغات منتشرشده
        ads = db.execute("""
            SELECT COUNT(*) AS total_ads
            FROM order_channels
            WHERE
                published_at IS NOT NULL
                OR message_id IS NOT NULL
        """).fetchone()

        return {
            "total_channels": int(channels["total_channels"] or 0),
            "total_members": int(channels["total_members"] or 0),
            "total_ads": int(ads["total_ads"] or 0)
        }

    finally:

        db.close()


# =====================================
# بروزرسانی آمار
# =====================================

def refresh_statistics(force=False):

    global _cached_statistics
    global _last_refresh_time

    current_time = time.monotonic()

    # اگر هنوز زمان بروزرسانی نرسیده
    if (
        not force
        and _cached_statistics is not None
        and current_time - _last_refresh_time < REFRESH_INTERVAL
    ):
        return _cached_statistics

    try:

        new_statistics = calculate_statistics()

        _cached_statistics = new_statistics
        _last_refresh_time = current_time

        new_statistics["last_updated"] = (
            datetime.now().strftime("%Y/%m/%d - %H:%M:%S")
        )

        return new_statistics

    except Exception as error:

        print("Network Statistics Error:", error)

        # در صورت خطا، آمار قبلی حفظ می‌شود
        if _cached_statistics is not None:
            return _cached_statistics

        return None


# =====================================
# بررسی زمان بروزرسانی خودکار
# =====================================

def refresh_if_needed():

    return refresh_statistics(force=False)


# =====================================
# دریافت متن آمار مجموعه
# =====================================

def get_statistics_text():

    statistics = refresh_statistics()

    if statistics is None:
        return "❌ دریافت آمار مجموعه با مشکل مواجه شد."

    total_channels = statistics["total_channels"]
    total_members = statistics["total_members"]

    text = (
        "📊 آمار مجموعه گسترده‌چی\n"
        "🌐 این آمار مجموع کل کانال‌های عضو گسترده‌چی است.\n\n"
        f"📢 تعداد کانال‌های فعال: بیش از {total_channels:,}\n"
        f"👥 مجموع آمار کانال‌ها: بیش از {total_members:,}\n\n"
        "💎 گسترده‌چی؛ شبکه‌ای برای تبلیغات گسترده\n"
        "📌 آمار بر اساس اطلاعات ثبت‌شده در سامانه محاسبه شده است و دقیق محاسبه شده."
    )

    return text
# =====================================
# ارسال آمار برای کاربر
# =====================================

def send_statistics(bot, chat_id):

    text = get_statistics_text()

    return bot.send_message(
        chat_id,
        text
    )


# =====================================
# مدیریت درخواست آمار
# =====================================

def handle_message(bot, message):

    if not isinstance(message, dict):
        return False

    message_text = message.get("text", "")

    if message_text != STATISTICS_BUTTON:
        return False

    chat = message.get("chat") or {}
    chat_id = chat.get("id")

    if not chat_id:
        return True

    send_statistics(bot, chat_id)

    return True