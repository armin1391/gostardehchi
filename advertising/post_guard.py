
# ==========================================
# GostardeChi - Post Guard
# مدیریت پیام‌های بعد از تبلیغات پست آخر و آزاد
# ==========================================

import logging

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from database.database import connect
from config import TIMEZONE


logger = logging.getLogger("GostardeChi.PostGuard")


# ==========================================
# تنظیمات
# ==========================================

FREE_POST_LIMIT_MINUTES = 10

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
            CREATE INDEX IF NOT EXISTS
            idx_post_guard_channel
            ON post_guard_events(channel_id)
        """)

        db.commit()

        logger.info(
            "Post guard tables initialized."
        )

    except Exception:

        db.rollback()

        logger.exception(
            "Post guard table initialization failed."
        )

        raise

    finally:

        db.close()


# ==========================================
# تبدیل تاریخ انتشار تبلیغ
# ==========================================

def parse_datetime(value):

    if not value:
        return None

    try:

        result = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if result.tzinfo is None:

            result = result.replace(
                tzinfo=LOCAL_TIMEZONE
            )

        return result.astimezone(
            LOCAL_TIMEZONE
        )

    except Exception:

        logger.exception(
            "Invalid published_at value: %s",
            value
        )

        return None


# ==========================================
# تبدیل تاریخ پیام دریافتی
# ==========================================

def get_message_datetime(message):

    message_date = message.get("date")

    if message_date is not None:

        try:

            from datetime import timezone

            return datetime.fromtimestamp(
                int(message_date),
                tz=timezone.utc
            ).astimezone(LOCAL_TIMEZONE)

        except Exception:

            logger.exception(
                "Could not parse channel message date."
            )

    return datetime.now(
        LOCAL_TIMEZONE
    )


# ==========================================
# دریافت تبلیغات فعال کانال
# ==========================================

def get_active_channel_ads(channel_id):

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
                c.title AS channel_title

            FROM order_channels AS oc

            INNER JOIN orders AS o
                ON o.id = oc.order_id

            INNER JOIN channels AS c
                ON c.id = oc.channel_id

            WHERE CAST(c.channel_id AS TEXT) = ?

            AND c.status = 'active'

            AND oc.status = 'published'

            AND o.status = 'in_progress'

            AND o.ad_type IN (
                'hourly',
                'views'
            )

            AND o.post_type IN (
                'last',
                'free'
            )

            AND oc.message_id IS NOT NULL

            AND oc.published_at IS NOT NULL

            ORDER BY oc.published_at DESC

            """,
            (
                str(channel_id),
            )
        ).fetchall()

        return rows

    finally:

        db.close()


# ==========================================
# بررسی اینکه پیام باید حذف شود یا نه
# ==========================================

def find_active_restriction(
    message,
    active_ads
):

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

    now = datetime.now(
        LOCAL_TIMEZONE
    )

    for ad in active_ads:

        try:

            ad_message_id = int(
                ad["message_id"]
            )

        except (TypeError, ValueError):

            continue

        # پیام باید بعد از تبلیغ منتشر شده باشد.

        if incoming_message_id <= ad_message_id:
            continue

        post_type = ad["post_type"]

        # ----------------------------------
        # پست آخر
        # ----------------------------------

        if post_type == "last":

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

            # فقط پیام‌های منتشرشده در بازه
            # ۱۰ دقیقه اول مشمول حذف هستند.

            if (
                message_datetime >= published_at
                and message_datetime <= deadline
                and now <= deadline
            ):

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

    except Exception:

        db.rollback()

        logger.exception(
            "Saving post guard event failed."
        )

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

    if ad["post_type"] == "last":

        return (
            "⚠️ اخطار انتشار تبلیغات\n\n"
            "پیامی بعد از تبلیغ فعال کانال شما منتشر شد "
            "و از کانال حذف گردید.\n\n"
            "📌 نوع تبلیغ: پست آخر\n\n"
            "لطفاً تا زمان تکمیل تبلیغ، "
            "هیچ پیام دیگری در کانال منتشر نکنید.\n\n"
            "پس از تکمیل تبلیغ، محدودیت به‌صورت خودکار برداشته می‌شود."
        )

    return (
        "⚠️ اخطار انتشار تبلیغات\n\n"
        "پیامی بعد از تبلیغ کانال شما منتشر شد "
        "و از کانال حذف گردید.\n\n"
        "📌 نوع تبلیغ: پست آزاد\n\n"
        "لطفاً تا پایان ۱۰ دقیقه اول پس از انتشار تبلیغ، "
        "پیام دیگری در کانال منتشر نکنید.\n\n"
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
        return False

    warning_text = build_warning_text(ad)

    try:

        result = bot.send_message(
            owner_id,
            warning_text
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
            "Owner notification exception | owner=%s",
            owner_id
        )

        return False


# ==========================================
# مدیریت پیام جدید کانال
# ==========================================

def handle_channel_post(bot, message):

    if not isinstance(message, dict):
        return False

    chat = message.get("chat") or {}

    channel_id = chat.get("id")

    message_id = message.get(
        "message_id"
    )

    if channel_id is None or message_id is None:
        return False

    # ----------------------------------
    # دریافت تبلیغات فعال
    # ----------------------------------

    try:

        active_ads = get_active_channel_ads(
            channel_id
        )

    except Exception:

        logger.exception(
            "Could not load active ads | channel=%s",
            channel_id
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

        return True

    if deleted is not True:

        logger.warning(
            "Channel message was not deleted | channel=%s | message=%s",
            channel_id,
            message_id
        )

        return True

    # ----------------------------------
    # ثبت رویداد حذف
    # ----------------------------------

    save_event(
        channel_id,
        message_id,
        ad,
        notification_sent=False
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
        "Post guard deleted message | channel=%s | message=%s | order=%s | type=%s",
        channel_id,
        message_id,
        ad["order_id"],
        ad["post_type"]
    )

    return True
