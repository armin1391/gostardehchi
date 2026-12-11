# ==========================================
# سیستم کامل تبلیغات شبانه
# گسترده‌چی
# ==========================================

import logging

from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

from database.database import connect
from channels.identity import resolve_channel_target, resolve_channel_identity, get_verified_chat_id
from config import MAIN_CHANNEL_ID


# ==========================================
# تنظیمات اصلی
# ==========================================

TEHRAN = ZoneInfo("Asia/Tehran")

NIGHT_START_HOUR = 22
NIGHT_DELETE_HOUR = 9

AD_TYPE = "night"

logger = logging.getLogger(__name__)


# ==========================================
# توابع زمان و تاریخ
# ==========================================

def now_tehran():
    """
    زمان فعلی تهران
    """
    return datetime.now(TEHRAN)


def parse_datetime(value):
    """
    تبدیل تاریخ ذخیره‌شده در دیتابیس به datetime تهران
    """
    if not value:
        return None

    if isinstance(value, datetime):
        result = value
    else:
        try:
            result = datetime.fromisoformat(str(value))
        except (ValueError, TypeError):
            return None

    if result.tzinfo is None:
        result = result.replace(tzinfo=TEHRAN)
    else:
        result = result.astimezone(TEHRAN)

    return result


def datetime_text(value):
    """
    تبدیل datetime به متن قابل ذخیره در SQLite
    """
    if not value:
        return None

    return value.astimezone(TEHRAN).isoformat()


# ==========================================
# محاسبه زمان‌بندی تبلیغ شبانه
# ==========================================

def calculate_night_schedule(created_at=None):
    """
    محاسبه زمان انتشار و حذف تبلیغ شبانه

    قبل از ساعت ۲۲:
        انتشار امشب ساعت ۲۲

    ساعت ۲۲ یا بعد از آن:
        انتشار فردا شب ساعت ۲۲

    حذف:
        ساعت ۹ صبح روز بعد از انتشار
    """

    if created_at:
        current = parse_datetime(created_at)
    else:
        current = now_tehran()

    if current is None:
        current = now_tehran()

    today_start = current.replace(
        hour=NIGHT_START_HOUR,
        minute=0,
        second=0,
        microsecond=0
    )

    # اگر ساعت ۲۲ یا بعد از آن باشد،
    # نوبت تبلیغ به فردا شب منتقل می‌شود.
    if current.time() >= time(NIGHT_START_HOUR, 0):
        publish_at = today_start + timedelta(days=1)
    else:
        publish_at = today_start

    delete_at = (
        publish_at.replace(
            hour=NIGHT_DELETE_HOUR,
            minute=0,
            second=0,
            microsecond=0
        )
        + timedelta(days=1)
    )

    return {
        "publish_at": publish_at,
        "delete_at": delete_at
    }


# ==========================================
# ذخیره زمان‌بندی سفارش
# ==========================================

def prepare_order_schedule(order_id):
    """
    زمان‌بندی سفارش را فقط یک‌بار محاسبه و ذخیره می‌کند.

    مبنای زمان‌بندی، زمان ثبت سفارش مشتری است.
    """

    with connect() as conn:

        order = conn.execute(
            """
            SELECT
                id,
                ad_type,
                created_at,
                scheduled_at
            FROM orders
            WHERE id = ?
            """,
            (order_id,)
        ).fetchone()

        if not order:
            return None

        if order["ad_type"] != AD_TYPE:
            return None

        # اگر قبلاً زمان‌بندی شده، همان را برمی‌گردانیم.
        if order["scheduled_at"]:

            publish_at = parse_datetime(
                order["scheduled_at"]
            )

            if publish_at:
                delete_at = (
                    publish_at.replace(
                        hour=NIGHT_DELETE_HOUR,
                        minute=0,
                        second=0,
                        microsecond=0
                    )
                    + timedelta(days=1)
                )

                return {
                    "publish_at": publish_at,
                    "delete_at": delete_at
                }

        schedule = calculate_night_schedule(
            order["created_at"]
        )

        conn.execute(
            """
            UPDATE orders
            SET scheduled_at = ?
            WHERE id = ?
            """,
            (
                datetime_text(schedule["publish_at"]),
                order_id
            )
        )

        conn.commit()

        return schedule


# ==========================================
# دریافت زمان‌بندی سفارش
# ==========================================

def get_order_schedule(order_id):
    """
    دریافت زمان انتشار و حذف سفارش
    """
    return prepare_order_schedule(order_id)


# ==========================================
# بررسی زمان مجاز انتشار
# ==========================================

def can_publish_order(order_id):
    """
    بررسی می‌کند که آیا سفارش در بازه مجاز انتشار است یا نه.

    انتشار قبل از ساعت ۲۲ مجاز نیست.
    انتشار بعد از ساعت ۹ صبح هم مجاز نیست.
    """

    schedule = get_order_schedule(order_id)

    if not schedule:
        return False, "زمان‌بندی سفارش پیدا نشد."

    current = now_tehran()

    publish_at = schedule["publish_at"]
    delete_at = schedule["delete_at"]

    if current < publish_at:

        return (
            False,
            "زمان انتشار این تبلیغ هنوز نرسیده است.\n"
            f"زمان انتشار: {format_datetime(publish_at)}"
        )

    if current >= delete_at:

        return (
            False,
            "مهلت انتشار این سفارش گذشته است.\n"
            "این سفارش باید برای شب بعد زمان‌بندی شود."
        )

    return True, "زمان انتشار مجاز است."


# ==========================================
# فرمت تاریخ برای نمایش
# ==========================================

def format_datetime(value):
    """
    نمایش تاریخ و ساعت به فارسی
    """

    if not value:
        return "نامشخص"

    value = parse_datetime(value)

    if not value:
        return "نامشخص"

    return value.strftime("%Y/%m/%d - %H:%M")


def get_customer_schedule_text(order_id):
    """
    متن زمان‌بندی برای نمایش به مشتری
    """

    schedule = get_order_schedule(order_id)

    if not schedule:
        return "زمان‌بندی تبلیغ مشخص نیست."

    publish_at = schedule["publish_at"]
    delete_at = schedule["delete_at"]

    return (
        "🌙 زمان‌بندی تبلیغات شبانه\n\n"
        f"🕙 زمان انتشار: {format_datetime(publish_at)}\n"
        f"🕘 زمان حذف: {format_datetime(delete_at)}\n\n"
        "تبلیغ شما از ساعت ۲۲ تا ساعت ۹ صبح روز بعد "
        "در کانال‌های مقصد نمایش داده می‌شود."
    )


# ==========================================
# متن گزارش ادمین
# ==========================================

def get_admin_schedule_text(order_id):
    """
    متن زمان‌بندی برای پنل مدیریت
    """

    schedule = get_order_schedule(order_id)

    if not schedule:
        return "زمان‌بندی سفارش مشخص نیست."

    return (
        "🌙 سفارش تبلیغات شبانه\n\n"
        f"🕙 زمان برنامه‌ریزی‌شده انتشار:\n"
        f"{format_datetime(schedule['publish_at'])}\n\n"
        f"🕘 زمان قطعی حذف:\n"
        f"{format_datetime(schedule['delete_at'])}\n\n"
        "📌 انتشار توسط مدیریت انجام می‌شود.\n"
        "📌 حذف تبلیغ رأس ساعت ۹ صبح انجام می‌شود."
    )


# ==========================================
# دریافت سفارش
# ==========================================

def get_order(order_id):

    with connect() as conn:

        row = conn.execute(
            """
            SELECT *
            FROM orders
            WHERE id = ?
            """,
            (order_id,)
        ).fetchone()

        return dict(row) if row else None


# ==========================================
# دریافت شناسه پیام از پاسخ API
# ==========================================

def get_message_id(result):
    """
    استخراج message_id از پاسخ‌های مختلف API
    """

    if result is None:
        return None

    if isinstance(result, dict):

        message_id = result.get("message_id")

        if message_id:
            return message_id

        message = result.get("message")

        if isinstance(message, dict):
            return message.get("message_id")

    message_id = getattr(
        result,
        "message_id",
        None
    )

    if message_id:
        return message_id

    message = getattr(
        result,
        "message",
        None
    )

    if message:
        return getattr(message, "message_id", None)

    return None


# ==========================================
# دریافت شناسه مقصد کانال
# ==========================================

def get_target_channel_id(channel, bot=None):
    """
    استخراج شناسه واقعی کانال مقصد
    """

    if bot is not None:
        return resolve_channel_target(bot, channel)

    return (
        channel.get("telegram_chat_id")
        or channel.get("telegram_channel_id")
        or channel.get("chat_id")
        or channel.get("channel_id")
        or channel.get("username")
    )


# ==========================================
# بررسی انتشار قبلی در کانال
# ==========================================

def get_existing_order_channel(order_id, channel_id):

    with connect() as conn:

        row = conn.execute(
            """
            SELECT *
            FROM order_channels
            WHERE order_id = ?
              AND channel_id = ?
            LIMIT 1
            """,
            (order_id, channel_id)
        ).fetchone()

        return dict(row) if row else None


# ==========================================
# ذخیره نقطه قبل از تبلیغ
# ==========================================

def save_night_point(
    order_id,
    channel_id,
    point_message_id,
    target_chat_id=None
):

    with connect() as conn:

        existing = conn.execute(
            """
            SELECT id
            FROM order_channels
            WHERE order_id = ?
              AND channel_id = ?
            LIMIT 1
            """,
            (order_id, channel_id)
        ).fetchone()

        if existing:

            conn.execute(
                """
                UPDATE order_channels
                SET
                    point_message_id = ?,
                    target_chat_id = COALESCE(?, target_chat_id),
                    status = 'failed'
                WHERE id = ?
                """,
                (
                    point_message_id,
                    target_chat_id,
                    existing["id"]
                )
            )

        else:

            conn.execute(
                """
                INSERT INTO order_channels (
                    order_id,
                    channel_id,
                    point_message_id,
                    target_chat_id,
                    status
                )
                VALUES (?, ?, ?, ?, 'failed')
                """,
                (
                    order_id,
                    channel_id,
                    point_message_id,
                    target_chat_id
                )
            )

        conn.commit()


# ==========================================
# ثبت انتشار موفق تبلیغ شبانه
# ==========================================

def save_night_publication(
    order_id,
    channel_id,
    banner_message_id,
    point_message_id,
    publish_at,
    delete_at,
    target_chat_id=None
):

    with connect() as conn:

        conn.execute(
            """
            UPDATE order_channels
            SET
                status = 'published',
                message_id = ?,
                point_message_id = ?,
                published_at = ?,
                night_published_at = ?,
                night_delete_at = ?,
                target_chat_id = COALESCE(?, target_chat_id),
                error_message = NULL
            WHERE order_id = ?
              AND channel_id = ?
            """,
            (
                banner_message_id,
                point_message_id,
                datetime_text(now_tehran()),
                datetime_text(now_tehran()),
                datetime_text(delete_at),
                target_chat_id,
                order_id,
                channel_id
            )
        )

        conn.execute(
            """
            UPDATE orders
            SET status = 'in_progress'
            WHERE id = ?
            """,
            (order_id,)
        )

        conn.commit()


# ==========================================
# انتشار تبلیغ شبانه در یک کانال
# ==========================================

def publish_to_channel(bot, order_id, channel):
    """
    انتشار تبلیغ شبانه در یک کانال

    ترتیب:
        1. بررسی سفارش
        2. بررسی زمان مجاز
        3. بررسی انتشار تکراری
        4. ارسال نقطه
        5. ذخیره شناسه نقطه
        6. ارسال بنر
        7. ذخیره شناسه بنر و زمان حذف
    """

    order = get_order(order_id)

    if not order:
        return False, "سفارش پیدا نشد."

    if order.get("ad_type") != AD_TYPE:
        return False, "این سفارش شبانه نیست."

    if order.get("status") not in (
        "approved",
        "in_progress"
    ):
        return False, "وضعیت سفارش اجازه انتشار نمی‌دهد."

    # بررسی زمان انتشار
    allowed, message = can_publish_order(order_id)

    if not allowed:
        return False, message

    # اطلاعات کانال
    channel_id = channel.get("id")

    target_identity = resolve_channel_identity(
        bot,
        channel,
        use_snapshot=False
    )
    if not channel_id or not target_identity:
        return False, "هویت فعلی کانال از API بله قابل تأیید نیست."

    target_channel = target_identity["send_target"]
    target_snapshot = target_identity["chat_id"]

    # بررسی انتشار قبلی
    existing = get_existing_order_channel(
        order_id,
        channel_id
    )

    if existing:

        if (
            existing.get("status") in (
                "published",
                "deleted",
                "delete_failed"
            )
            or existing.get("message_id")
        ):
            return False, "این سفارش قبلاً در این کانال منتشر شده است."

        if existing.get("point_message_id"):
            previous_target = existing.get("target_chat_id")
            if not previous_target:
                return (
                    False,
                    "مقصد نقطه قبلی مشخص نیست؛ برای جلوگیری از انتشار اشتباه، عملیات متوقف شد."
                )

            previous_target_id = (
                get_verified_chat_id(bot, previous_target)
                or str(previous_target)
            )

            if str(previous_target_id) == str(target_snapshot):
                return (
                    False,
                    "برای این کانال قبلاً نقطه ثبت شده؛ "
                    "برای جلوگیری از ارسال تکراری، انتشار متوقف شد."
                )

            try:
                deleted = bot.delete_message(
                    previous_target,
                    existing["point_message_id"]
                )
            except Exception:
                deleted = False

            if deleted is not True:
                return (
                    False,
                    "شناسه کانال تغییر کرده، اما پاک‌سازی نقطه قبلی در مقصد قدیمی "
                    "تأیید نشد؛ انتشار متوقف شد."
                )

            with connect() as conn:
                reset = conn.execute(
                    """
                    UPDATE order_channels
                    SET
                        point_message_id = NULL,
                        target_chat_id = NULL,
                        status = 'failed',
                        error_message = NULL
                    WHERE order_id = ?
                      AND channel_id = ?
                      AND message_id IS NULL
                      AND published_at IS NULL
                    """,
                    (order_id, channel_id)
                )
                if reset.rowcount != 1:
                    return (
                        False,
                        "به‌روزرسانی مقصد انتشار شبانه در دیتابیس ناموفق بود."
                    )

            existing = None

        elif (
            existing.get("target_chat_id")
            and not existing.get("message_id")
            and not existing.get("published_at")
        ):
            previous_target_id = (
                get_verified_chat_id(bot, existing["target_chat_id"])
                or str(existing["target_chat_id"])
            )
            if str(previous_target_id) != str(target_snapshot):
                with connect() as conn:
                    conn.execute(
                        """
                        UPDATE order_channels
                        SET
                            target_chat_id = NULL,
                            status = 'failed',
                            error_message = NULL
                        WHERE order_id = ?
                          AND channel_id = ?
                          AND message_id IS NULL
                          AND published_at IS NULL
                        """,
                        (order_id, channel_id)
                    )

    # شناسه بنر موجود در کانال اصلی
    banner_message_id = order.get(
        "main_channel_banner_message_id"
    )

    if not banner_message_id:
        return False, "بنر سفارش در کانال اصلی پیدا نشد."

    schedule = get_order_schedule(order_id)

    if not schedule:
        return False, "زمان‌بندی سفارش پیدا نشد."

    point_message_id = None

    try:

        # ----------------------------------
        # ارسال نقطه
        # ----------------------------------

        point_result = bot.send_message(
            target_channel,
            "."
        )

        point_message_id = get_message_id(
            point_result
        )

        if not point_message_id:
            return False, "شناسه پیام نقطه دریافت نشد."

        # ذخیره فوری نقطه برای جلوگیری از ارسال تکراری
        save_night_point(
            order_id,
            channel_id,
            point_message_id,
            target_chat_id=target_snapshot
        )

        # ----------------------------------
        # ارسال بنر
        # ----------------------------------

        banner_result = bot.forward_message(
            target_channel,
            MAIN_CHANNEL_ID,
            banner_message_id
        )

        real_banner_message_id = get_message_id(
            banner_result
        )

        if not real_banner_message_id:
            raise Exception(
                "شناسه پیام بنر دریافت نشد."
            )

        # ----------------------------------
        # ثبت انتشار موفق
        # ----------------------------------

        save_night_publication(
            order_id=order_id,
            channel_id=channel_id,
            banner_message_id=real_banner_message_id,
            point_message_id=point_message_id,
            publish_at=schedule["publish_at"],
            delete_at=schedule["delete_at"],
            target_chat_id=target_snapshot
        )

        logger.info(
            "Night ad published: order=%s channel=%s",
            order_id,
            channel_id
        )

        return True, "تبلیغ شبانه با موفقیت منتشر شد."

    except Exception as error:

        logger.exception(
            "Night publication failed: order=%s channel=%s",
            order_id,
            channel_id
        )

        # اگر نقطه ارسال شده باشد، آن را حذف می‌کنیم.
        if point_message_id:

            try:

                bot.delete_message(
                    target_channel,
                    point_message_id
                )

            except Exception:
                logger.exception(
                    "Could not remove failed night point"
                )

        with connect() as conn:

            conn.execute(
                """
                UPDATE order_channels
                SET
                    status = 'failed',
                    error_message = ?
                WHERE order_id = ?
                  AND channel_id = ?
                """,
                (
                    str(error),
                    order_id,
                    channel_id
                )
            )

            conn.commit()

        return False, str(error)


# ==========================================
# انتشار در چند کانال
# ==========================================

def publish_to_channels(bot, order_id, channels):
    """
    انتشار سفارش شبانه در کانال‌های انتخاب‌شده توسط ادمین

    channels:
        لیستی از کانال‌ها
    """

    results = {
        "success": [],
        "failed": []
    }

    for channel in channels:

        success, message = publish_to_channel(
            bot,
            order_id,
            channel
        )

        channel_name = (
            channel.get("channel_title")
            or channel.get("title")
            or str(channel.get("id"))
        )

        if success:

            results["success"].append(
                channel_name
            )

        else:

            results["failed"].append({
                "channel": channel_name,
                "reason": message
            })

    return results


# ==========================================
# دریافت زمان حذف یک کانال
# ==========================================

def get_channel_delete_time(order_channel_id):

    with connect() as conn:

        row = conn.execute(
            """
            SELECT night_delete_at
            FROM order_channels
            WHERE id = ?
            """,
            (order_channel_id,)
        ).fetchone()

        if not row or not row["night_delete_at"]:
            return None

        return parse_datetime(
            row["night_delete_at"]
        )


# ==========================================
# بررسی انقضای تبلیغ شبانه
# ==========================================

def is_channel_expired(order_channel):
    """
    بررسی می‌کند زمان حذف تبلیغ این کانال رسیده یا نه.
    """

    delete_at = parse_datetime(
        order_channel.get("night_delete_at")
    )

    if not delete_at:
        return False

    return now_tehran() >= delete_at


# ==========================================
# دریافت سفارش‌های شبانه منتشرشده
# ==========================================

def get_expired_night_channels():
    """
    دریافت تبلیغات شبانه‌ای که زمان حذفشان رسیده است.
    """

    current = datetime_text(
        now_tehran()
    )

    with connect() as conn:

        rows = conn.execute(
            """
            SELECT
                oc.id,
                oc.order_id,
                oc.channel_id,
                oc.status,
                oc.message_id,
                oc.point_message_id,
                oc.night_published_at,
                oc.night_delete_at
            FROM order_channels oc
            INNER JOIN orders o
                ON o.id = oc.order_id
            WHERE
                o.ad_type = 'night'
                AND oc.status = 'published'
                AND oc.message_id IS NOT NULL
                AND oc.night_delete_at IS NOT NULL
                AND oc.night_delete_at <= ?
            ORDER BY oc.night_delete_at ASC
            """,
            (current,)
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]


# ==========================================
# اطلاعات خلاصه سفارش شبانه
# ==========================================

def get_night_order_info(order_id):

    order = get_order(order_id)

    if not order:
        return None

    schedule = get_order_schedule(order_id)

    if not schedule:
        return None

    with connect() as conn:

        channels = conn.execute(
            """
            SELECT
                id,
                channel_id,
                status,
                message_id,
                point_message_id,
                night_published_at,
                night_delete_at
            FROM order_channels
            WHERE order_id = ?
            """,
            (order_id,)
        ).fetchall()

    return {
        "order": order,
        "schedule": schedule,
        "channels": [
            dict(row)
            for row in channels
        ]
    }


# ==========================================
# پایان فایل تبلیغات شبانه
# ==========================================