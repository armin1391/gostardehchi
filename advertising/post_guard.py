
# ==========================================
# GostardeChi - Post Guard
# مدیریت پیام‌های بعد از تبلیغات پست آخر و آزاد
# پشتیبانی از تبلیغات بازدیدی، ساعتی و شبانه
# ==========================================

import logging
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from database.database import connect
from config import TIMEZONE


logger = logging.getLogger("GostardeChi.PostGuard")


# ==========================================
# تنظیمات
# ==========================================

FREE_POST_LIMIT_MINUTES = 10

SUPPORTED_AD_TYPES = ("views", "hourly", "night")
SUPPORTED_POST_TYPES = ("last", "free")

try:
    LOCAL_TIMEZONE = ZoneInfo(TIMEZONE)
except Exception:
    LOCAL_TIMEZONE = ZoneInfo("Asia/Tehran")


# ==========================================
# ساخت جدول اختصاصی
# ==========================================

def ensure_tables():

    db = connect()

    try:

        db.execute("""
            CREATE TABLE IF NOT EXISTS post_guard_events (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                channel_id TEXT NOT NULL,

                message_id TEXT NOT NULL,

                order_id INTEGER,

                owner_id INTEGER,

                post_type TEXT,

                deleted_at TEXT DEFAULT CURRENT_TIMESTAMP,

                notification_sent INTEGER DEFAULT 0,

                UNIQUE(channel_id, message_id)

            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_post_guard_channel
            ON post_guard_events(channel_id)
        """)

        db.commit()

        logger.info("Post guard tables initialized.")

    except Exception:

        db.rollback()

        logger.exception("Post guard table initialization failed.")

        raise

    finally:

        db.close()


# ==========================================
# نرمال‌سازی شناسه کانال
# ==========================================

def normalize_channel_identifier(value):

    """تبدیل @username و لینک ble.ir به username یکسان."""

    if value is None:
        return ""

    value = str(value).strip().lower()

    if not value:
        return ""

    value = re.sub(r"^https?://", "", value)
    value = re.sub(r"^www\.", "", value)

    if value.startswith("ble.ir/"):
        value = value[len("ble.ir/"):]

    value = value.strip().strip("/")

    if value.startswith("@"):
        value = value[1:]

    return value.strip()


def channel_matches(ad, chat_id, chat_username):

    """مقایسه شناسه عددی یا username کانال با اطلاعات ذخیره‌شده."""

    numeric_id = (
        str(chat_id).strip()
        if chat_id is not None
        else ""
    )

    stored_values = (
        ad["stored_channel_id"],
        ad["stored_channel_link"],
        ad["stored_channel_username"],
    )

    incoming_username = normalize_channel_identifier(
        chat_username
    )

    for stored in stored_values:

        if stored is None:
            continue

        stored_text = str(stored).strip()

        if not stored_text:
            continue

        # پشتیبانی از دیتابیس‌هایی که شناسه عددی ذخیره کرده‌اند.
        if numeric_id and stored_text == numeric_id:
            return True

        stored_username = normalize_channel_identifier(
            stored_text
        )

        if (
            incoming_username
            and stored_username == incoming_username
        ):
            return True

    return False


# ==========================================
# تبدیل تاریخ انتشار تبلیغ
# ==========================================

def parse_datetime(value):

    if not value:
        return None

    try:

        result = datetime.fromisoformat(
            str(value).strip().replace("Z", "+00:00")
        )

        if result.tzinfo is None:

            result = result.replace(
                tzinfo=LOCAL_TIMEZONE
            )

        return result.astimezone(
            LOCAL_TIMEZONE
        )

    except (TypeError, ValueError, OverflowError):

        logger.warning(
            "Invalid published_at value: %r",
            value
        )

        return None


# ==========================================
# تبدیل تاریخ پیام دریافتی
# ==========================================

def get_message_datetime(message):

    message_date = message.get("date")

    if message_date is None:
        return None

    try:

        return datetime.fromtimestamp(
            int(message_date),
            tz=timezone.utc
        ).astimezone(LOCAL_TIMEZONE)

    except (TypeError, ValueError, OverflowError, OSError):

        logger.warning(
            "Could not parse channel message date: %r",
            message_date
        )

        return None


# ==========================================
# دریافت تبلیغات فعال کانال
# ==========================================

def get_active_channel_ads(channel_id, chat_username=None):

    db = connect()

    try:

        rows = db.execute(
            """
            SELECT

                oc.id AS order_channel_id,

                oc.order_id,
                oc.message_id,
                oc.published_at,

                o.ad_type,
                o.post_type,
                o.status AS order_status,

                c.owner_id,
                c.title AS channel_title,

                c.channel_id AS stored_channel_id,
                c.channel_link AS stored_channel_link,
                c.username AS stored_channel_username

            FROM order_channels AS oc

            INNER JOIN orders AS o
                ON o.id = oc.order_id

            INNER JOIN channels AS c
                ON c.id = oc.channel_id

            WHERE c.status = 'active'

            AND oc.status = 'published'

            AND o.status = 'in_progress'

            AND o.ad_type IN (
                'views',
                'hourly',
                'night'
            )

            AND o.post_type IN (
                'last',
                'free'
            )

            AND oc.message_id IS NOT NULL

            AND oc.published_at IS NOT NULL

            ORDER BY
                oc.published_at DESC,
                oc.id DESC

            """
        ).fetchall()

        # در دیتابیس فعلی channel_id معمولاً @username
        # یا لینک ble.ir است؛ بنابراین با username
        # موجود در channel_post هم تطبیق داده می‌شود.

        return [
            row
            for row in rows
            if channel_matches(
                row,
                channel_id,
                chat_username
            )
        ]

    finally:

        db.close()


# ==========================================
# بررسی اینکه پیام باید حذف شود یا نه
# ==========================================

def find_active_restriction(message, active_ads):

    incoming_message_id = message.get(
        "message_id"
    )

    if incoming_message_id is None:
        return None

    try:

        incoming_message_id = int(
            incoming_message_id
        )

    except (TypeError, ValueError):

        return None

    message_datetime = get_message_datetime(
        message
    )

    if message_datetime is None:

        # بدون زمان معتبر، پیام را به‌اشتباه حذف نمی‌کنیم.
        return None

    for ad in active_ads:

        try:

            ad_message_id = int(
                ad["message_id"]
            )

        except (TypeError, ValueError):

            continue

        # فقط پیام‌هایی که بعد از پیام تبلیغ منتشر شده‌اند.

        if incoming_message_id <= ad_message_id:
            continue

        post_type = str(
            ad["post_type"] or ""
        ).strip().lower()

        # ----------------------------------
        # پست آخر
        # ----------------------------------

        if post_type == "last":

            # تا زمان تکمیل سفارش محدودیت ادامه دارد.
            return ad

        # ----------------------------------
        # پست آزاد
        # ----------------------------------

        if post_type == "free":

            published_at = parse_datetime(
                ad["published_at"]
            )

            if published_at is None:
                continue

            deadline = (
                published_at
                + timedelta(
                    minutes=FREE_POST_LIMIT_MINUTES
                )
            )

            # فقط زمان خود پیام ملاک است،
            # نه زمان دریافت آپدیت.

            if published_at <= message_datetime <= deadline:

                return ad

    return None


# ==========================================
# بررسی تکراری نبودن پیام
# ==========================================

def event_exists(channel_id, message_id):

    db = connect()

    try:

        row = db.execute(
            """
            SELECT id

            FROM post_guard_events

            WHERE channel_id = ?
            AND message_id = ?

            LIMIT 1
            """,
            (
                str(channel_id),
                str(message_id)
            )
        ).fetchone()

        return bool(row)

    finally:

        db.close()


# ==========================================
# ثبت حذف پیام
# ==========================================

def save_event(
    channel_id,
    message_id,
    ad,
    notification_sent=False
):

    db = connect()

    try:

        db.execute(
            """
            INSERT OR IGNORE INTO post_guard_events (

                channel_id,
                message_id,
                order_id,
                owner_id,
                post_type,
                notification_sent

            )

            VALUES (?, ?, ?, ?, ?, ?)

            """,
            (
                str(channel_id),
                str(message_id),
                ad["order_id"],
                ad["owner_id"],
                ad["post_type"],
                1 if notification_sent else 0
            )
        )

        db.commit()

        return True

    except Exception:

        db.rollback()

        logger.exception(
            "Saving post guard event failed."
        )

        return False

    finally:

        db.close()


# ==========================================
# ثبت موفقیت ارسال اخطار
# ==========================================

def mark_notification_sent(
    channel_id,
    message_id
):

    db = connect()

    try:

        db.execute(
            """
            UPDATE post_guard_events

            SET notification_sent = 1

            WHERE channel_id = ?
            AND message_id = ?

            """,
            (
                str(channel_id),
                str(message_id)
            )
        )

        db.commit()

    except Exception:

        db.rollback()

        logger.exception(
            "Updating notification status failed."
        )

    finally:

        db.close()


# ==========================================
# ساخت متن اخطار خصوصی
# ==========================================

def build_warning_text(ad):

    ad_type_names = {
        "views": "بازدیدی",
        "hourly": "ساعتی",
        "night": "شبانه",
    }

    ad_type = ad_type_names.get(
        str(ad["ad_type"] or "").lower(),
        "تبلیغ"
    )

    if str(ad["post_type"] or "").lower() == "last":

        return (
            "⚠️ اخطار انتشار تبلیغات\n\n"
            "پیامی بعد از تبلیغ فعال کانال شما منتشر شد و حذف گردید.\n\n"
            f"📢 نوع تبلیغ: {ad_type}\n"
            "📌 نوع پست: پست آخر\n\n"
            "لطفاً تا زمان تکمیل سفارش، پیام دیگری در کانال منتشر نکنید.\n"
            "پس از تکمیل تبلیغ، محدودیت به‌صورت خودکار برداشته می‌شود."
        )

    return (
        "⚠️ اخطار انتشار تبلیغات\n\n"
        "پیامی در بازه محدودیت پس از انتشار تبلیغ در کانال شما منتشر شد و حذف گردید.\n\n"
        f"📢 نوع تبلیغ: {ad_type}\n"
        "📌 نوع پست: پست آزاد\n\n"
        "در پست آزاد، فقط پیام‌های ۱۰ دقیقه اول پس از انتشار تبلیغ حذف می‌شوند.\n"
        "پس از پایان این مدت، محدودیت به‌صورت خودکار برداشته می‌شود."
    )


# ==========================================
# ارسال اخطار خصوصی به صاحب کانال
# ==========================================

def notify_channel_owner(
    bot,
    ad,
    channel_id,
    message_id
):

    owner_id = ad["owner_id"]

    if not owner_id:

        logger.warning(
            "Owner ID missing for channel=%s",
            channel_id
        )

        return False

    try:

        result = bot.send_message(
            owner_id,
            build_warning_text(ad)
        )

        if result is None or result is False:

            logger.warning(
                "Owner notification failed | owner=%s | channel=%s",
                owner_id,
                channel_id
            )

            return False

        mark_notification_sent(
            channel_id,
            message_id
        )

        return True

    except Exception:

        logger.exception(
            "Owner notification exception | owner=%s | channel=%s",
            owner_id,
            channel_id
        )

        return False


# ==========================================
# مدیریت پیام جدید کانال
# ==========================================

def handle_channel_post(bot, message):

    if not isinstance(message, dict):
        return False

    chat = message.get("chat") or {}

    if not isinstance(chat, dict):
        return False

    channel_id = chat.get("id")

    chat_username = chat.get("username")

    message_id = message.get("message_id")

    if channel_id is None or message_id is None:
        return False

    # اگر بله username را در channel_post نفرستاده باشد،
    # فقط در همین حالت از getChat برای پیدا کردن آن استفاده می‌کنیم.

    if not chat_username:

        try:

            chat_info, chat_error = bot.get_chat_with_error(
                channel_id
            )

            if isinstance(chat_info, dict):
                chat_username = chat_info.get("username")

        except Exception:

            logger.debug(
                "Could not resolve channel username | channel=%s",
                channel_id,
                exc_info=True
            )

    # ----------------------------------
    # دریافت تبلیغات فعال
    # ----------------------------------

    try:

        active_ads = get_active_channel_ads(
            channel_id,
            chat_username
        )

    except Exception:

        logger.exception(
            "Could not load active ads | channel=%s | username=%s",
            channel_id,
            chat_username
        )

        return False

    if not active_ads:
        return False

    # ----------------------------------
    # تشخیص محدودیت فعال
    # ----------------------------------

    ad = find_active_restriction(
        message,
        active_ads
    )

    if ad is None:
        return False

    # ----------------------------------
    # جلوگیری از پردازش تکراری
    # ----------------------------------

    try:

        if event_exists(
            channel_id,
            message_id
        ):
            return True

    except Exception:

        logger.exception(
            "Could not check duplicate event."
        )

        return False

    # ----------------------------------
    # حذف پیام از کانال
    # ----------------------------------

    try:

        deleted = bot.delete_message(
            channel_id,
            message_id
        )

    except Exception:

        logger.exception(
            "Deleting channel message failed | channel=%s | message=%s",
            channel_id,
            message_id
        )

        return False

    if deleted is not True:

        logger.warning(
            "Channel message was not deleted | channel=%s | message=%s | result=%r",
            channel_id,
            message_id,
            deleted
        )

        return False

    # ----------------------------------
    # ثبت رویداد حذف
    # ----------------------------------

    if not save_event(
        channel_id,
        message_id,
        ad,
        notification_sent=False
    ):

        logger.error(
            "Message deleted but event could not be saved | channel=%s | message=%s",
            channel_id,
            message_id
        )

    # ----------------------------------
    # اخطار خصوصی به صاحب کانال
    # ----------------------------------

    notify_channel_owner(
        bot,
        ad,
        channel_id,
        message_id
    )

    logger.info(
        "Post guard deleted message | channel=%s | username=%s | message=%s | order=%s | ad_type=%s | post_type=%s",
        channel_id,
        chat_username,
        message_id,
        ad["order_id"],
        ad["ad_type"],
        ad["post_type"]
    )

    return True
