
# ==========================================
# سیستم حذف تبلیغات و تکمیل سفارش‌ها
# گسترده‌چی
# اتصال تبلیغات شمارشی، ساعتی، شبانه و ریپلای
# ==========================================

import logging

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from database.database import connect

from config import (
    MAIN_CHANNEL_ID,
    ADMIN_IDS
)


# ==========================================
# تنظیمات
# ==========================================

logger = logging.getLogger("GostardeChi.Cleanup")

RETRY_INTERVAL = 30

TEHRAN = ZoneInfo("Asia/Tehran")

last_attempts = {}


# ==========================================
# ابزارهای عمومی
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    try:
        return obj[key]

    except Exception:
        return getattr(obj, key, default)


def get_message_id(result):

    if not result:
        return None

    message_id = get_value(result, "message_id")

    if message_id:
        return message_id

    nested = get_value(result, "result")

    if nested:
        message_id = get_value(nested, "message_id")

        if message_id:
            return message_id

    message = get_value(result, "message")

    if message:
        message_id = get_value(message, "message_id")

        if message_id:
            return message_id

    return get_value(result, "id")


def get_admin_id():

    for admin_id in ADMIN_IDS:
        if admin_id:
            return admin_id

    return None


def now_text():

    return datetime.now(TEHRAN).isoformat()


def now_datetime():

    return datetime.now(TEHRAN)


def parse_datetime(value):

    if not value:
        return None

    try:
        result = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if result.tzinfo is None:
            result = result.replace(tzinfo=TEHRAN)

        return result.astimezone(TEHRAN)

    except Exception:
        logger.exception("Invalid datetime: %s", value)
        return None


def delete_success(result):

    return result is True


# ==========================================
# ابزارهای سیستم ریپلای
# ==========================================

def get_reply_record(order_channel_id):

    db = connect()

    try:
        return db.execute(
            """
            SELECT
                id,
                order_channel_id,
                order_id,
                channel_id,
                reply_message_id,
                reply_text,
                status,
                error_message,
                deleted_at

            FROM ad_replies

            WHERE order_channel_id = ?

            LIMIT 1
            """,
            (order_channel_id,)
        ).fetchone()

    except Exception:
        # ممکن است جدول ریپلای هنوز ساخته نشده باشد.
        logger.debug(
            "Reply record unavailable | record=%s",
            order_channel_id,
            exc_info=True
        )
        return None

    finally:
        db.close()


def save_reply_deleted(order_channel_id):

    db = connect()

    try:
        cursor = db.execute(
            """
            UPDATE ad_replies

            SET
                status = 'deleted',
                deleted_at = ?,
                error_message = NULL

            WHERE order_channel_id = ?
            """,
            (
                now_text(),
                order_channel_id
            )
        )

        db.commit()

        return cursor.rowcount > 0

    except Exception:
        db.rollback()

        logger.exception(
            "Saving reply deletion failed | record=%s",
            order_channel_id
        )

        return False

    finally:
        db.close()


def save_reply_delete_error(
    order_channel_id,
    error_message
):

    db = connect()

    try:
        cursor = db.execute(
            """
            UPDATE ad_replies

            SET
                status = 'delete_failed',
                error_message = ?

            WHERE order_channel_id = ?
            """,
            (
                str(error_message or "خطای نامشخص")[:500],
                order_channel_id
            )
        )

        db.commit()

        return cursor.rowcount > 0

    except Exception:
        db.rollback()

        logger.exception(
            "Saving reply deletion error failed | record=%s",
            order_channel_id
        )

        return False

    finally:
        db.close()


def delete_channel_reply(bot, channel):

    """
    حذف ریپلای متنی متصل به بنر.

    این تابع فقط پس از حذف موفق بنر فراخوانی می‌شود.
    خطای حذف ریپلای نباید وضعیت حذف بنر را تغییر دهد.
    """

    record_id = channel["id"]

    try:
        reply = get_reply_record(record_id)

        # جدول یا رکورد ریپلای وجود ندارد.
        if not reply:
            return True

        reply_status = reply["status"]

        # ریپلای قبلاً حذف شده است.
        if reply_status == "deleted":
            return True

        reply_message_id = reply["reply_message_id"]

        # ریپلای ارسال نشده یا شناسه پیام ندارد.
        # چنین رکوردی نیازی به حذف ندارد.
        if not reply_message_id:
            return True

        target_channel = channel["telegram_channel_id"]

        if not target_channel:
            error_text = "شناسه کانال برای حذف ریپلای موجود نیست."

            save_reply_delete_error(
                record_id,
                error_text
            )

            return False

        try:
            result = bot.delete_message(
                chat_id=target_channel,
                message_id=reply_message_id
            )

            if delete_success(result):

                saved = save_reply_deleted(record_id)

                if not saved:
                    logger.error(
                        "Reply deleted but database update failed | record=%s",
                        record_id
                    )

                    return False

                logger.info(
                    "Reply deleted successfully | record=%s | message=%s",
                    record_id,
                    reply_message_id
                )

                return True

            error_text = "API حذف ریپلای را تأیید نکرد."

            save_reply_delete_error(
                record_id,
                error_text
            )

            logger.warning(
                "Reply deletion was not confirmed | record=%s",
                record_id
            )

            return False

        except Exception as error:

            logger.exception(
                "Reply deletion exception | record=%s",
                record_id
            )

            error_text = str(error).strip()

            if not error_text:
                error_text = "خطای نامشخص هنگام حذف ریپلای"

            save_reply_delete_error(
                record_id,
                error_text
            )

            return False

    except Exception:

        # خطای ریپلای نباید عملیات حذف بنر را خراب کند.
        logger.exception(
            "Unexpected reply cleanup error | record=%s",
            record_id
        )

        return False


def get_reply_cleanup_summary(order_id):

    db = connect()

    try:
        rows = db.execute(
            """
            SELECT
                status,
                error_message,
                order_channel_id,
                reply_message_id

            FROM ad_replies

            WHERE order_id = ?
            """,
            (order_id,)
        ).fetchall()

        reply_deleted = 0
        reply_failed = 0
        reply_errors = []

        for row in rows:

            if row["status"] == "deleted":
                reply_deleted += 1

            elif row["status"] == "delete_failed":

                reply_failed += 1

                reply_errors.append({
                    "order_channel_id": row["order_channel_id"],
                    "message_id": row["reply_message_id"],
                    "error": row["error_message"] or "خطای نامشخص"
                })

        return {
            "reply_deleted": reply_deleted,
            "reply_failed": reply_failed,
            "reply_errors": reply_errors
        }

    except Exception:

        logger.exception(
            "Getting reply cleanup summary failed | order=%s",
            order_id
        )

        return {
            "reply_deleted": 0,
            "reply_failed": 0,
            "reply_errors": []
        }

    finally:
        db.close()


# ==========================================
# دریافت اطلاعات سفارش
# ==========================================

def get_order(order_id):

    db = connect()

    try:
        return db.execute(
            """
            SELECT
                orders.*,
                users.first_name,
                users.username

            FROM orders

            LEFT JOIN users
                ON users.user_id = orders.customer_id

            WHERE orders.id = ?
            """,
            (order_id,)
        ).fetchone()

    finally:
        db.close()


# ==========================================
# دریافت پیام‌های منتشرشده سفارش
# ==========================================

def get_order_channels(order_id):

    db = connect()

    try:
        return db.execute(
            """
            SELECT
                order_channels.id,
                order_channels.order_id,
                order_channels.channel_id,
                order_channels.status,

                order_channels.message_id,
                order_channels.point_message_id,

                order_channels.admin_point_message_id,
                order_channels.admin_chat_id,

                order_channels.point_forwarded_at,
                order_channels.view_request_sent_at,

                order_channels.point_deleted_at,
                order_channels.banner_deleted_at,

                order_channels.views_count,

                order_channels.published_at,
                order_channels.deleted_at,
                order_channels.error_message,

                order_channels.counting_started_at,
                order_channels.counting_delete_at,

                order_channels.night_published_at,
                order_channels.night_delete_at,

                COALESCE(
                    order_channels.target_chat_id,
                    channels.channel_id
                ) AS telegram_channel_id,
                channels.title AS channel_title,
                channels.username AS channel_username

            FROM order_channels

            LEFT JOIN channels
                ON channels.id = order_channels.channel_id

            WHERE order_channels.order_id = ?

            AND order_channels.published_at IS NOT NULL

            AND order_channels.message_id IS NOT NULL

            ORDER BY order_channels.id ASC
            """,
            (order_id,)
        ).fetchall()

    finally:
        db.close()


# ==========================================
# دریافت پیام‌های شمارشی یک کانال
# ==========================================

def get_counting_messages(order_channel_id):

    db = connect()

    try:
        return db.execute(
            """
            SELECT
                id,
                order_channel_id,
                message_type,
                message_id,
                sort_order,
                status,
                deleted_at,
                error_message

            FROM order_channel_messages

            WHERE order_channel_id = ?

            ORDER BY sort_order ASC
            """,
            (order_channel_id,)
        ).fetchall()

    finally:
        db.close()


# ==========================================
# دریافت نقطه یگانه تبلیغ شمارشی
# ==========================================

def get_counting_dot(order_channel_id):

    db = connect()

    try:
        return db.execute(
            """
            SELECT
                id,
                order_channel_id,
                message_type,
                message_id,
                sort_order,
                status

            FROM order_channel_messages

            WHERE order_channel_id = ?

            AND message_type = 'counting_dot'

            AND sort_order = 0

            LIMIT 1
            """,
            (order_channel_id,)
        ).fetchone()

    finally:
        db.close()


# ==========================================
# ثبت حذف یک پیام شمارشی
# ==========================================

def save_counting_message_deleted(message_record_id):

    db = connect()

    try:
        db.execute(
            """
            UPDATE order_channel_messages

            SET
                status = 'deleted',
                deleted_at = ?,
                error_message = NULL

            WHERE id = ?
            """,
            (
                now_text(),
                message_record_id
            )
        )

        db.commit()

        return True

    except Exception:

        db.rollback()

        logger.exception(
            "Saving counting message deletion failed: %s",
            message_record_id
        )

        return False

    finally:
        db.close()


# ==========================================
# ثبت خطای حذف پیام شمارشی
# ==========================================

def save_counting_message_error(
    message_record_id,
    error_message
):

    db = connect()

    try:
        db.execute(
            """
            UPDATE order_channel_messages

            SET
                status = 'delete_failed',
                error_message = ?

            WHERE id = ?
            """,
            (
                str(error_message)[:500],
                message_record_id
            )
        )

        db.commit()

        return True

    except Exception:

        db.rollback()

        logger.exception(
            "Saving counting message error failed: %s",
            message_record_id
        )

        return False

    finally:
        db.close()


# ==========================================
# ذخیره پیام فورواردشده برای مدیر
# ==========================================

def save_admin_point_message(
    record_id,
    message_id,
    admin_id
):

    db = connect()

    try:
        db.execute(
            """
            UPDATE order_channels

            SET
                admin_point_message_id = ?,
                admin_chat_id = ?,
                point_forwarded_at = ?

            WHERE id = ?

            AND admin_point_message_id IS NULL
            """,
            (
                message_id,
                admin_id,
                now_text(),
                record_id
            )
        )

        db.commit()

        record = db.execute(
            """
            SELECT
                admin_point_message_id,
                admin_chat_id

            FROM order_channels

            WHERE id = ?
            """,
            (record_id,)
        ).fetchone()

        if not record:
            return False

        return (
            str(record["admin_point_message_id"]) == str(message_id)
            and str(record["admin_chat_id"]) == str(admin_id)
        )

    except Exception:

        db.rollback()

        logger.exception(
            "Saving admin point message failed: %s",
            record_id
        )

        return False

    finally:
        db.close()


# ==========================================
# ذخیره وضعیت ارسال درخواست ثبت سین
# ==========================================

def save_views_prompt_status(record_id):

    db = connect()

    try:
        db.execute(
            """
            UPDATE order_channels

            SET view_request_sent_at = ?

            WHERE id = ?

            AND view_request_sent_at IS NULL
            """,
            (
                now_text(),
                record_id
            )
        )

        db.commit()

        record = db.execute(
            """
            SELECT view_request_sent_at

            FROM order_channels

            WHERE id = ?
            """,
            (record_id,)
        ).fetchone()

        return bool(
            record and record["view_request_sent_at"]
        )

    except Exception:

        db.rollback()

        logger.exception(
            "Saving views prompt status failed: %s",
            record_id
        )

        return False

    finally:
        db.close()


# ==========================================
# دریافت وضعیت فوروارد و ثبت سین
# ==========================================

def get_views_forward_status(record_id):

    db = connect()

    try:
        return db.execute(
            """
            SELECT
                point_message_id,

                admin_point_message_id,
                admin_chat_id,

                point_forwarded_at,
                view_request_sent_at,

                point_deleted_at,
                banner_deleted_at,

                views_count

            FROM order_channels

            WHERE id = ?
            """,
            (record_id,)
        ).fetchone()

    finally:
        db.close()


# ==========================================
# فوروارد پیام نقطه برای مدیر
# ==========================================

def forward_point_to_admin(
    bot,
    channel,
    point_message_id_override=None
):

    record_id = channel["id"]

    if point_message_id_override is not None:
        point_message_id = point_message_id_override

    else:
        point_message_id = channel["point_message_id"]

    if not point_message_id:
        return True

    status = get_views_forward_status(record_id)

    if not status:
        return False

    if status["views_count"] is not None:
        return True

    admin_id = get_admin_id()

    if not admin_id:
        logger.error("No admin ID configured.")
        return False

    admin_point_message_id = status["admin_point_message_id"]

    # =================================
    # فوروارد پیام نقطه برای مدیر
    # =================================

    if not admin_point_message_id:

        target_channel = channel["telegram_channel_id"]

        if not target_channel:
            logger.error(
                "Destination channel ID missing: %s",
                record_id
            )
            return False

        try:
            result = bot.forward_message(
                chat_id=admin_id,
                from_chat_id=target_channel,
                message_id=point_message_id
            )

            forwarded_id = get_message_id(result)

            if not forwarded_id:
                logger.error(
                    "Forward point failed: %s",
                    record_id
                )
                return False

            saved = save_admin_point_message(
                record_id,
                forwarded_id,
                admin_id
            )

            if not saved:
                return False

            admin_point_message_id = forwarded_id

        except Exception:
            logger.exception(
                "Forward point exception: %s",
                record_id
            )
            return False

    # =================================
    # ارسال درخواست ثبت سین
    # =================================

    status = get_views_forward_status(record_id)

    if not status:
        return False

    if status["views_count"] is not None:
        return True

    if status["view_request_sent_at"]:
        return True

    channel_title = (
        channel["channel_title"]
        or "کانال بدون نام"
    )

    channel_username = (
        channel["channel_username"]
        or channel["telegram_channel_id"]
        or "نامشخص"
    )

    prompt_text = (
        "📊 ثبت آمار بازدید تبلیغات\n\n"
        f"📢 کانال: {channel_title}\n"
        f"🔗 شناسه کانال: {channel_username}\n"
        f"🆔 شناسه سفارش: #{channel['order_id']}\n\n"
        "برای ثبت تعداد سین این کانال، "
        "دکمه زیر را انتخاب کنید."
    )

    keyboard = {
        "inline_keyboard": [
            [
                {
                    "text": "📊 ثبت سین",
                    "callback_data": (
                        f"views:register:{record_id}"
                    )
                }
            ]
        ]
    }

    try:
        result = bot.send_message(
            chat_id=admin_id,
            text=prompt_text,
            reply_markup=keyboard
        )

        if not result:
            return False

        saved = save_views_prompt_status(record_id)

        if not saved:
            logger.error(
                "Saving views prompt status failed: %s",
                record_id
            )
            return False

        return True

    except Exception:
        logger.exception(
            "Sending views prompt failed: %s",
            record_id
        )
        return False


# ==========================================
# ذخیره زمان حذف پیام نقطه
# ==========================================

def save_point_deleted(record_id):

    db = connect()

    try:
        db.execute(
            """
            UPDATE order_channels

            SET point_deleted_at = ?

            WHERE id = ?

            AND point_deleted_at IS NULL
            """,
            (
                now_text(),
                record_id
            )
        )

        db.commit()

        return True

    except Exception:

        db.rollback()

        logger.exception(
            "Saving point deletion failed: %s",
            record_id
        )

        return False

    finally:
        db.close()


# ==========================================
# ذخیره زمان حذف بنر
# ==========================================

def save_banner_deleted(record_id):

    db = connect()

    try:
        db.execute(
            """
            UPDATE order_channels

            SET banner_deleted_at = ?

            WHERE id = ?

            AND banner_deleted_at IS NULL
            """,
            (
                now_text(),
                record_id
            )
        )

        db.commit()

        return True

    except Exception:

        db.rollback()

        logger.exception(
            "Saving banner deletion failed: %s",
            record_id
        )

        return False

    finally:
        db.close()


# ==========================================
# ذخیره نتیجه حذف
# ==========================================

def save_delete_result(
    record_id,
    status,
    error_message=None
):

    db = connect()

    try:

        if status == "deleted":

            db.execute(
                """
                UPDATE order_channels

                SET
                    status = 'deleted',
                    deleted_at = ?,
                    error_message = NULL

                WHERE id = ?
                """,
                (
                    now_text(),
                    record_id
                )
            )

        else:

            db.execute(
                """
                UPDATE order_channels

                SET
                    status = 'delete_failed',
                    error_message = ?

                WHERE id = ?
                """,
                (
                    str(
                        error_message or "خطای نامشخص"
                    )[:500],
                    record_id
                )
            )

        db.commit()

        return True

    except Exception:

        db.rollback()

        logger.exception(
            "Saving delete result failed: %s",
            record_id
        )

        return False

    finally:
        db.close()


# ==========================================
# بررسی فاصله تلاش مجدد
# ==========================================

def can_retry(record_id, force=False):

    if force:
        return True

    last_attempt = last_attempts.get(record_id)

    if last_attempt is None:
        return True

    return (
        datetime.now() - last_attempt
    ).total_seconds() >= RETRY_INTERVAL


# ==========================================
# حذف پیام‌های شمارشی یک کانال
# ==========================================

def delete_counting_messages(
    bot,
    channel
):

    record_id = channel["id"]

    target_channel = channel["telegram_channel_id"]

    if not target_channel:

        save_delete_result(
            record_id,
            "delete_failed",
            "شناسه کانال مقصد موجود نیست."
        )

        return False

    messages = get_counting_messages(record_id)

    if not messages:

        save_delete_result(
            record_id,
            "delete_failed",
            "پیام‌های شمارشی در دیتابیس پیدا نشدند."
        )

        logger.error(
            "Counting messages not found | record=%s",
            record_id
        )

        return False

    # =================================
    # پیدا کردن نقطه یگانه شمارشی
    # =================================

    counting_dot = get_counting_dot(record_id)

    if not counting_dot:

        save_delete_result(
            record_id,
            "delete_failed",
            "پیام نقطه یگانه شمارشی در دیتابیس پیدا نشد."
        )

        logger.error(
            "Counting dot not found | record=%s",
            record_id
        )

        return False

    point_message_id = counting_dot["message_id"]

    if (
        not point_message_id
        or str(point_message_id) == "0"
        or counting_dot["status"] != "published"
    ):

        save_delete_result(
            record_id,
            "delete_failed",
            "شناسه واقعی نقطه شمارشی هنوز ثبت نشده است."
        )

        logger.error(
            "Counting dot is not published | record=%s",
            record_id
        )

        return False

    errors = []

    # =================================
    # فوروارد نقطه یگانه برای ثبت سین
    # =================================

    forwarded = forward_point_to_admin(
        bot,
        channel,
        point_message_id_override=point_message_id
    )

    if not forwarded:

        save_delete_result(
            record_id,
            "delete_failed",
            "فوروارد نقطه شمارشی یا ارسال درخواست ثبت سین ناموفق بود."
        )

        logger.error(
            "Counting dot forwarding failed | record=%s",
            record_id
        )

        # تا زمانی که نقطه برای ثبت سین به مدیر ارسال نشده،
        # هیچ‌کدام از پیام‌های شمارشی حذف نمی‌شوند.

        return False

    # =================================
    # حذف پیام‌های شمارشی
    # =================================

    for message in messages:

        if message["status"] == "deleted":
            continue

        message_record_id = message["id"]
        message_id = message["message_id"]

        if (
            not message_id
            or str(message_id) == "0"
        ):

            error_text = "شناسه پیام موجود نیست."

            save_counting_message_error(
                message_record_id,
                error_text
            )

            errors.append(
                f"مرحله {message['sort_order']}: {error_text}"
            )

            continue

        try:

            result = bot.delete_message(
                chat_id=target_channel,
                message_id=message_id
            )

            if delete_success(result):

                saved = save_counting_message_deleted(
                    message_record_id
                )

                if not saved:
                    errors.append(
                        f"ذخیره حذف پیام مرحله {message['sort_order']} ناموفق بود."
                    )

            else:

                error_text = "API حذف پیام را تأیید نکرد."

                save_counting_message_error(
                    message_record_id,
                    error_text
                )

                errors.append(
                    f"مرحله {message['sort_order']}: {error_text}"
                )

        except Exception as error:

            logger.exception(
                "Counting message deletion failed | record=%s | message=%s",
                record_id,
                message_id
            )

            error_text = str(error).strip()

            if not error_text:
                error_text = "خطای نامشخص هنگام حذف پیام"

            save_counting_message_error(
                message_record_id,
                error_text
            )

            errors.append(
                f"مرحله {message['sort_order']}: {error_text[:250]}"
            )

    # =================================
    # بررسی نهایی پیام‌های شمارشی
    # =================================

    remaining = get_counting_messages(record_id)

    messages_done = all(
        message["status"] == "deleted"
        for message in remaining
    )

    if messages_done:

        saved = save_banner_deleted(record_id)

        if not saved:
            return False

        saved = save_delete_result(
            record_id,
            "deleted"
        )

        if saved:

            last_attempts.pop(record_id, None)

            # حذف ریپلای فقط پس از تکمیل حذف شمارشی
            delete_channel_reply(bot, channel)

        return saved

    if not errors:
        errors.append(
            "حذف تمام پیام‌های شمارشی تکمیل نشده است."
        )

    save_delete_result(
        record_id,
        "delete_failed",
        " | ".join(errors)
    )

    return False


# ==========================================
# حذف پیام‌های یک کانال مقصد
# ==========================================

def delete_channel_message(
    bot,
    channel,
    force=False
):

    record_id = channel["id"]

    # اگر بنر قبلاً حذف شده، فقط ریپلای باقی‌مانده را بررسی کن.
    if channel["status"] == "deleted":

        delete_channel_reply(
            bot,
            channel
        )

        # پاک‌سازی نوبت‌های انتشار مجدد حتی اگر انتشار اصلی
        # در اجرای قبلی حذف شده باشد.
        return delete_channel_publications(
            bot,
            record_id
        )

    if not can_retry(record_id, force):
        return False

    last_attempts[record_id] = datetime.now()

    # =================================
    # تشخیص نوع سفارش
    # =================================

    order = get_order(channel["order_id"])

    if not order:
        return False

    # =================================
    # حذف اختصاصی تبلیغ شمارشی
    # =================================

    if order["ad_type"] == "counting":

        return delete_counting_messages(
            bot,
            channel
        )

    # =================================
    # منطق حذف تبلیغات عادی، ساعتی و شبانه
    # =================================

    target_channel = channel["telegram_channel_id"]

    banner_message_id = channel["message_id"]

    point_message_id = channel["point_message_id"]

    if not target_channel or not banner_message_id:

        save_delete_result(
            record_id,
            "delete_failed",
            "شناسه کانال یا پیام موجود نیست."
        )

        return False

    status = get_views_forward_status(record_id)

    if not status:
        return False

    # =================================
    # فوروارد نقطه و درخواست ثبت سین
    # =================================

    if point_message_id:

        forwarded = forward_point_to_admin(
            bot,
            channel
        )

        if not forwarded:

            save_delete_result(
                record_id,
                "delete_failed",
                "فوروارد پیام نقطه یا ارسال درخواست ثبت سین ناموفق بود."
            )

            return False

    status = get_views_forward_status(record_id)

    if not status:
        return False

    errors = []

    # =================================
    # حذف پیام نقطه
    # =================================

    if point_message_id and not status["point_deleted_at"]:

        try:

            result = bot.delete_message(
                chat_id=target_channel,
                message_id=point_message_id
            )

            if delete_success(result):

                saved = save_point_deleted(record_id)

                if not saved:
                    errors.append(
                        "ذخیره وضعیت حذف پیام نقطه ناموفق بود."
                    )

            else:
                errors.append(
                    "حذف پیام نقطه: API حذف پیام را تأیید نکرد."
                )

        except Exception as error:

            logger.exception(
                "Delete point failed | record=%s",
                record_id
            )

            error_text = str(error).strip()

            if not error_text:
                error_text = "خطای نامشخص هنگام حذف پیام نقطه"

            errors.append(
                f"حذف پیام نقطه: {error_text[:250]}"
            )

    # =================================
    # حذف بنر تبلیغاتی
    # =================================

    status = get_views_forward_status(record_id)

    if not status:
        return False

    if not status["banner_deleted_at"]:

        try:

            result = bot.delete_message(
                chat_id=target_channel,
                message_id=banner_message_id
            )

            if delete_success(result):

                saved = save_banner_deleted(record_id)

                if not saved:
                    errors.append(
                        "ذخیره وضعیت حذف بنر ناموفق بود."
                    )

            else:
                errors.append(
                    "حذف بنر تبلیغاتی: API حذف پیام را تأیید نکرد."
                )

        except Exception as error:

            logger.exception(
                "Delete banner failed | record=%s",
                record_id
            )

            error_text = str(error).strip()

            if not error_text:
                error_text = "خطای نامشخص هنگام حذف بنر"

            errors.append(
                f"حذف بنر تبلیغاتی: {error_text[:250]}"
            )

    # =================================
    # بررسی نهایی حذف پیام‌ها
    # =================================

    status = get_views_forward_status(record_id)

    if not status:
        return False

    point_done = (
        not point_message_id
        or bool(status["point_deleted_at"])
    )

    banner_done = bool(status["banner_deleted_at"])

    if point_done and banner_done:

        saved = save_delete_result(
            record_id,
            "deleted"
        )

        if saved:

            last_attempts.pop(record_id, None)

            # ریپلای فقط بعد از ثبت موفق حذف بنر پاک می‌شود.
            # خطای این تابع روی نتیجه حذف بنر اثر ندارد.
            delete_channel_reply(bot, channel)

            # حذف خودکار و دستی انتشار اصلی باید تمام نوبت‌های
            # انتشار مجدد همان کانال را نیز پاک کند.
            if not delete_channel_publications(
                bot,
                record_id
            ):
                return False

        return saved

    if not errors:
        errors.append(
            "حذف همه پیام‌های تبلیغاتی هنوز تکمیل نشده است."
        )

    save_delete_result(
        record_id,
        "delete_failed",
        " | ".join(errors)
    )

    return False


# ==========================================
# ساخت متن پیام اطلاعات سفارش
# ==========================================

def build_order_info_text(order):

    order_id = order["id"]
    ad_type = order["ad_type"]

    if ad_type == "members":

        ad_type_text = (
            f"{order['target_members']} ممبر تضمینی"
        )

    elif ad_type == "hourly":

        post_names = {
            "last": "پست آخر",
            "free": "پست آزاد"
        }

        post_name = post_names.get(
            order["post_type"],
            "نامشخص"
        )

        ad_type_text = (
            f"{order['duration_hours']} ساعت تبلیغات {post_name}"
        )

    elif ad_type == "views":

        ad_type_text = (
            f"{order['target_views']} بازدید"
        )

    elif ad_type == "counting":

        minutes = (
            order["counting_duration_minutes"]
            or 0
        )

        ad_type_text = (
            f"تبلیغات شمارشی {minutes} دقیقه‌ای"
        )

    elif ad_type == "night":

        ad_type_text = "تبلیغات شبانه"

    else:

        ad_type_text = "نامشخص"

    bot_username = "gostardechi_bot"

    try:

        import config

        bot_username = getattr(
            config,
            "BOT_USERNAME",
            bot_username
        )

    except Exception:
        pass

    bot_username = str(
        bot_username
    ).lstrip("@")

    return (
        f"سفارش شماره: #{order_id}\n"
        f"نوع: {ad_type_text}\n"
        "وضعیت: #تکمیل\n\n"
        "جهت ثبت سفارش 👇\n"
        f"@{bot_username}"
    )


# ==========================================
# تغییر وضعیت پیام اطلاعات سفارش
# ==========================================

def update_main_channel_status(bot, order_id):

    order = get_order(order_id)

    if not order:
        return False

    message_id = order["main_channel_message_id"]

    if not message_id or not MAIN_CHANNEL_ID:
        return False

    text = build_order_info_text(order)

    try:

        result = bot.edit_message_text(
            chat_id=MAIN_CHANNEL_ID,
            message_id=int(message_id),
            text=text
        )

        if result is True:

            logger.info(
                "Main channel order status updated: %s",
                order_id
            )

            return True

        logger.error(
            "Main channel status edit failed: %s",
            order_id
        )

        return False

    except Exception:

        logger.exception(
            "Main channel status edit exception: %s",
            order_id
        )

        return False


# ==========================================
# تکمیل دستی سفارش توسط مدیر
# ==========================================

def complete_order_manually(bot, order_id):

    db = connect()

    try:

        order = db.execute(
            """
            SELECT status

            FROM orders

            WHERE id = ?
            """,
            (order_id,)
        ).fetchone()

        if not order:
            return "not_found"

        if order["status"] == "completed":
            return "already_completed"

        if order["status"] != "in_progress":
            return "invalid_status"

        now = now_text()

        cursor = db.execute(
            """
            UPDATE orders

            SET
                status = 'completed',
                completed_at = ?,
                updated_at = ?

            WHERE id = ?

            AND status = 'in_progress'
            """,
            (
                now,
                now,
                order_id
            )
        )

        db.commit()

        if cursor.rowcount != 1:

            changed = db.execute(
                """
                SELECT status

                FROM orders

                WHERE id = ?
                """,
                (order_id,)
            ).fetchone()

            if changed and changed["status"] == "completed":
                return "already_completed"

            return "invalid_status"

    except Exception:

        db.rollback()

        logger.exception(
            "Manual order completion failed: %s",
            order_id
        )

        return "error"

    finally:
        db.close()

    update_main_channel_status(
        bot,
        order_id
    )

    logger.info(
        "Order manually completed: %s",
        order_id
    )

    return "completed"


# ==========================================
# بررسی تکمیل سفارش
# ==========================================

def complete_order(bot, order_id):

    channels = get_order_channels(order_id)

    if not channels:
        return False

    for channel in channels:

        if channel["status"] != "deleted":
            return False

    # سفارش تا زمانی که حتی یک نوبت انتشار مجدد فعال باشد
    # نباید تکمیل شود.
    db = connect()

    try:
        active_publications = db.execute(
            """
            SELECT COUNT(*)
            FROM order_channel_publications p
            JOIN order_channels oc
                ON oc.id = p.order_channel_id
            WHERE oc.order_id = ?
              AND p.deleted_at IS NULL
              AND p.status NOT IN ('deleted', 'cancelled')
            """,
            (order_id,)
        ).fetchone()[0]

        if active_publications:
            return False

    finally:
        db.close()

    db = connect()

    try:

        order = db.execute(
            """
            SELECT status

            FROM orders

            WHERE id = ?
            """,
            (order_id,)
        ).fetchone()

        if not order:
            return False

        if order["status"] == "completed":
            return True

        now = now_text()

        db.execute(
            """
            UPDATE orders

            SET
                status = 'completed',
                completed_at = ?,
                updated_at = ?

            WHERE id = ?

            AND status = 'in_progress'
            """,
            (
                now,
                now,
                order_id
            )
        )

        db.commit()

        changed = db.execute(
            """
            SELECT status

            FROM orders

            WHERE id = ?
            """,
            (order_id,)
        ).fetchone()

        if not changed or changed["status"] != "completed":
            return False

    except Exception:

        db.rollback()

        logger.exception(
            "Completing order failed: %s",
            order_id
        )

        return False

    finally:
        db.close()

    update_main_channel_status(
        bot,
        order_id
    )

    logger.info(
        "Order completed: %s",
        order_id
    )

    return True


# ==========================================
# حذف تمام نوبت‌های انتشار مجدد یک انتشار اصلی
# ==========================================

def delete_channel_publications(
    bot,
    order_channel_id
):

    from database.database import (
        get_channel_publications,
        get_channel_publication,
        get_channel_publication_messages,
        update_channel_publication,
        update_channel_publication_message
    )

    db = connect()

    try:
        channel = db.execute(
            """
            SELECT
                oc.target_chat_id AS parent_target_chat_id,
                c.channel_id AS legacy_channel_id
            FROM order_channels oc
            JOIN channels c ON c.id = oc.channel_id
            WHERE oc.id = ?
            """,
            (order_channel_id,)
        ).fetchone()
    finally:
        db.close()

    if not channel:
        return False

    success = True

    for publication in get_channel_publications(order_channel_id):

        target_channel = (
            publication["target_chat_id"]
            or channel["parent_target_chat_id"]
            or channel["legacy_channel_id"]
        )

        if not target_channel:
            success = False
            continue

        publication_id = publication["id"]
        messages = get_channel_publication_messages(
            publication_id
        )

        # نقطه هر نوبت پیش از حذف، با همان روند فوروارد فعلی
        # برای مدیر ارسال و مسیر ثبت سین انتشار مجدد فعال می‌شود.
        point_id = publication["point_message_id"]
        admin_id = get_admin_id()

        if (
            point_id
            and publication["published_at"] is not None
            and not publication["admin_point_message_id"]
        ):
            if not admin_id:
                return False
            try:
                forwarded = bot.forward_message(
                    chat_id=admin_id,
                    from_chat_id=target_channel,
                    message_id=point_id
                )
                forwarded_id = get_message_id(forwarded)
                if not forwarded_id:
                    return False
                saved = update_channel_publication(
                    publication_id,
                    admin_point_message_id=forwarded_id,
                    admin_chat_id=admin_id,
                    point_forwarded_at=now_text()
                )
                if not saved:
                    return False
            except Exception:
                logger.exception(
                    "Forward republication point failed | publication=%s",
                    publication_id
                )
                return False

        if (
            point_id
            and publication["published_at"] is not None
            and admin_id
            and publication["views_count"] is None
            and not publication["view_request_sent_at"]
        ):
            try:
                publication_details = get_channel_publication(
                    publication_id
                )
                order_id = (
                    publication_details["order_id"]
                    if publication_details else "نامشخص"
                )
                prompt_result = bot.send_message(
                    admin_id,
                    "📊 ثبت تعداد سین انتشار مجدد\n\n"
                    f"🆔 سفارش: #{order_id}\n"
                    f"🔁 نوبت انتشار: #{publication_id}",
                    reply_markup={
                        "inline_keyboard": [[{
                            "text": "📊 ثبت سین",
                            "callback_data": f"views:publication:{publication_id}"
                        }]]
                    }
                )
                if not prompt_result:
                    return False
                if not update_channel_publication(
                    publication_id,
                    view_request_sent_at=now_text()
                ):
                    return False
            except Exception:
                logger.exception(
                    "Republication views prompt failed | publication=%s",
                    publication_id
                )
                return False

        # همه پیام‌های ثبت‌شده این نوبت حذف می‌شوند.
        for message in messages:

            if message["status"] == "deleted":
                continue

            try:
                result = bot.delete_message(
                    chat_id=target_channel,
                    message_id=int(message["message_id"])
                )

                if not delete_success(result):
                    success = False
                    update_channel_publication_message(
                        message["id"],
                        status="delete_failed",
                        error_message="API حذف پیام را تأیید نکرد."
                    )
                    continue

                update_channel_publication_message(
                    message["id"],
                    status="deleted",
                    deleted_at=now_text()
                )

            except Exception as error:
                success = False
                logger.exception(
                    "Republication message deletion failed | publication=%s",
                    publication_id
                )
                update_channel_publication_message(
                    message["id"],
                    status="delete_failed",
                    error_message=str(error)[:500]
                )

        # نقطه معمولاً در جدول پیام‌های این نوبت نیز ثبت شده است.
        point_is_listed = any(
            str(item["message_id"]) == str(point_id)
            for item in messages
        ) if point_id else True

        if point_id and not point_is_listed:
            try:
                result = bot.delete_message(
                    chat_id=target_channel,
                    message_id=point_id
                )
                if not delete_success(result):
                    success = False
            except Exception:
                success = False
                logger.exception(
                    "Republication point deletion failed | publication=%s",
                    publication_id
                )

        remaining = get_channel_publication_messages(
            publication_id
        )

        messages_done = all(
            item["status"] == "deleted"
            for item in remaining
        )

        if messages_done:
            if not update_channel_publication(
                publication_id,
                status="deleted",
                deleted_at=now_text(),
                point_deleted_at=now_text(),
                banner_deleted_at=now_text()
            ):
                success = False
        else:
            success = False

    return success


# ==========================================
# حذف تمام پیام‌های منتشرشده سفارش
# ==========================================

def delete_order_ads(
    bot,
    order_id,
    force=True
):

    order = get_order(order_id)

    if not order:

        return {
            "success": False,
            "deleted": 0,
            "failed": 0,
            "already_deleted": 0,
            "completed": False,
            "reply_deleted": 0,
            "reply_failed": 0,
            "reply_errors": []
        }

    channels = get_order_channels(order_id)

    if not channels:

        return {
            "success": False,
            "deleted": 0,
            "failed": 0,
            "already_deleted": 0,
            "completed": False,
            "reply_deleted": 0,
            "reply_failed": 0,
            "reply_errors": []
        }

    deleted = 0
    failed = 0
    already_deleted = 0

    for channel in channels:

        was_deleted = channel["status"] == "deleted"

        # همین تابع هم انتشار اصلی و هم نوبت‌های انتشار مجدد
        # را مدیریت می‌کند؛ از اجرای دوباره پاک‌سازی جلوگیری می‌شود.
        success = delete_channel_message(
            bot,
            channel,
            force=force
        )

        if was_deleted:
            already_deleted += 1

        elif success:
            deleted += 1

        if not success:
            failed += 1

    completed = False

    if failed == 0:

        completed = complete_order(
            bot,
            order_id
        )

    # نتیجه حذف ریپلای مستقل از نتیجه حذف بنر است.
    reply_summary = get_reply_cleanup_summary(order_id)

    return {
        "success": failed == 0,
        "deleted": deleted,
        "failed": failed,
        "already_deleted": already_deleted,
        "completed": completed,

        "reply_deleted": reply_summary["reply_deleted"],
        "reply_failed": reply_summary["reply_failed"],
        "reply_errors": reply_summary["reply_errors"]
    }


# ==========================================
# تبدیل زمان انتشار به datetime
# ==========================================

def parse_published_at(value):

    if not value:
        return None

    try:

        dt = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if dt.tzinfo is not None:

            dt = dt.astimezone(
                TEHRAN
            ).replace(
                tzinfo=None
            )

        return dt

    except Exception:

        logger.exception(
            "Invalid published_at: %s",
            value
        )

        return None


# ==========================================
# بررسی پایان زمان تبلیغات شمارشی
# ==========================================

def check_expired_counting_ads(bot):

    db = connect()

    try:

        records = db.execute(
            """
            SELECT
                order_channels.id,
                order_channels.order_id,
                order_channels.counting_delete_at,
                order_channels.status

            FROM order_channels

            JOIN orders
                ON orders.id = order_channels.order_id

            WHERE orders.ad_type = 'counting'

            AND orders.status = 'in_progress'

            AND order_channels.counting_delete_at IS NOT NULL

            AND order_channels.status IN (
                'counting_running',
                'delete_failed'
            )

            ORDER BY order_channels.counting_delete_at ASC
            """
        ).fetchall()

    finally:
        db.close()

    now = now_datetime()

    checked_orders = set()

    for record in records:

        record_id = record["id"]
        order_id = record["order_id"]

        delete_at = parse_datetime(
            record["counting_delete_at"]
        )

        if not delete_at:
            continue

        if now < delete_at:
            continue

        checked_orders.add(order_id)

        channels = get_order_channels(order_id)

        target = None

        for channel in channels:

            if channel["id"] == record_id:
                target = channel
                break

        if not target:
            continue

        try:

            delete_channel_message(
                bot,
                target,
                force=False
            )

        except Exception:

            logger.exception(
                "Counting automatic deletion failed | order=%s | record=%s",
                order_id,
                record_id
            )

    # =================================
    # بررسی تکمیل سفارش‌های شمارشی
    # =================================

    # حذف خودکار نباید سفارش را تکمیل کند؛
    # تکمیل فقط با اقدام دستی مدیر یا حذف همه کانال‌ها انجام می‌شود.


# ==========================================
# بررسی پایان زمان تبلیغات ساعتی
# ==========================================

def check_expired_hourly_ads(bot):

    db = connect()

    try:

        orders = db.execute(
            """
            SELECT
                id,
                duration_hours

            FROM orders

            WHERE status = 'in_progress'

            AND ad_type = 'hourly'

            AND duration_hours > 0

            ORDER BY id ASC
            """
        ).fetchall()

    finally:
        db.close()

    now = datetime.now()

    for order in orders:

        order_id = order["id"]

        duration_hours = int(
            order["duration_hours"] or 0
        )

        channels = get_order_channels(order_id)

        if not channels:
            continue

        for channel in channels:

            if channel["status"] == "deleted":
                continue

            published_at = parse_published_at(
                channel["published_at"]
            )

            if not published_at:
                continue

            expire_at = (
                published_at
                + timedelta(hours=duration_hours)
            )

            if now < expire_at:
                continue

            delete_channel_message(
                bot,
                channel,
                force=False
            )

        # تکمیل خودکار سفارش پس از پایان زمان حذف شد؛
        # سفارش با اقدام دستی یا حذف همه کانال‌ها تکمیل می‌شود.


# ==========================================
# بررسی پایان زمان تبلیغات شبانه
# ==========================================

def check_expired_night_ads(bot):

    db = connect()

    try:

        records = db.execute(
            """
            SELECT
                order_channels.id,
                order_channels.order_id,
                order_channels.night_delete_at,
                order_channels.status

            FROM order_channels

            JOIN orders
                ON orders.id = order_channels.order_id

            WHERE orders.ad_type = 'night'

            AND orders.status = 'in_progress'

            AND order_channels.night_delete_at IS NOT NULL

            AND order_channels.status IN (
                'published',
                'delete_failed'
            )

            ORDER BY order_channels.night_delete_at ASC
            """
        ).fetchall()

    finally:
        db.close()

    now = now_datetime()

    checked_orders = set()

    for record in records:

        record_id = record["id"]
        order_id = record["order_id"]

        delete_at = parse_datetime(
            record["night_delete_at"]
        )

        if not delete_at:
            continue

        if now < delete_at:
            continue

        checked_orders.add(order_id)

        channels = get_order_channels(order_id)

        target = None

        for channel in channels:

            if channel["id"] == record_id:
                target = channel
                break

        if not target:
            continue

        try:

            delete_channel_message(
                bot,
                target,
                force=False
            )

        except Exception:

            logger.exception(
                "Night automatic deletion failed | order=%s | record=%s",
                order_id,
                record_id
            )

    # =================================
    # بررسی تکمیل سفارش‌های شبانه
    # =================================

    # حذف خودکار تبلیغات شبانه نباید سفارش را تکمیل کند.


# ==========================================
# تابع اصلی بررسی حذف خودکار
# ==========================================

def check_expired_ads(bot):

    # =================================
    # تبلیغات شمارشی
    # =================================

    try:

        check_expired_counting_ads(bot)

    except Exception:

        logger.exception(
            "Counting cleanup checker failed."
        )

    # =================================
    # تبلیغات ساعتی
    # =================================

    try:

        check_expired_hourly_ads(bot)

    except Exception:

        logger.exception(
            "Hourly cleanup checker failed."
        )

    # =================================
    # تبلیغات شبانه
    # =================================

    try:

        check_expired_night_ads(bot)

    except Exception:

        logger.exception(
            "Night cleanup checker failed."
        )


# ==========================================
# دریافت سفارش‌های تکمیل‌شده
# ==========================================

def get_completed_orders(
    page=0,
    page_size=5
):

    page = max(
        0,
        int(page)
    )

    page_size = max(
        1,
        int(page_size)
    )

    db = connect()

    try:

        total = db.execute(
            """
            SELECT COUNT(*)

            FROM orders

            WHERE status = 'completed'
            """
        ).fetchone()[0]

        orders = db.execute(
            """
            SELECT
                orders.*,
                users.first_name,
                users.username

            FROM orders

            LEFT JOIN users
                ON users.user_id = orders.customer_id

            WHERE orders.status = 'completed'

            ORDER BY orders.id DESC

            LIMIT ? OFFSET ?
            """,
            (
                page_size,
                page * page_size
            )
        ).fetchall()

        return total, orders

    finally:
        db.close()


# ==========================================
# جزئیات کانال‌های سفارش تکمیل‌شده
# ==========================================

def get_completed_order_channels(order_id):

    return get_order_channels(order_id)


# ==========================================
# دسترسی مجدد به نقطه‌های ثبت‌نشده
# گسترده‌چی
# ==========================================

def get_pending_forwarded_points():

    db = connect()

    try:

        return db.execute(
            """
            SELECT

                oc.id AS record_id,
                oc.order_id,

                oc.admin_point_message_id,
                oc.admin_chat_id,

                oc.views_count,

                c.title AS channel_title,
                c.username AS channel_username,
                COALESCE(oc.target_chat_id, c.channel_id) AS telegram_channel_id

            FROM order_channels AS oc

            LEFT JOIN channels AS c
                ON c.id = oc.channel_id

            WHERE oc.views_count IS NULL

            AND oc.admin_point_message_id IS NOT NULL

            AND oc.admin_chat_id IS NOT NULL

            ORDER BY oc.id ASC
            """
        ).fetchall()

    finally:
        db.close()


# ==========================================
# ارسال مجدد یک نقطه فورواردشده
# ==========================================

def resend_forwarded_point(
    bot,
    record,
    admin_id
):

    record_id = record["record_id"]

    source_admin_id = record["admin_chat_id"]

    source_message_id = record["admin_point_message_id"]

    # =================================
    # بررسی وضعیت ثبت سین
    # =================================

    status = get_views_forward_status(record_id)

    if not status:
        return False

    if status["views_count"] is not None:
        return True

    if not source_admin_id or not source_message_id:

        logger.warning(
            "Missing forwarded point information | record=%s",
            record_id
        )

        return False

    # =================================
    # فوروارد مجدد از پیام قبلی ادمین
    # =================================

    try:

        result = bot.forward_message(
            chat_id=admin_id,
            from_chat_id=source_admin_id,
            message_id=source_message_id
        )

        forwarded_id = get_message_id(result)

        if not forwarded_id:

            logger.error(
                "Resending forwarded point failed | record=%s | admin=%s",
                record_id,
                admin_id
            )

            return False

    except Exception:

        logger.exception(
            "Resending point exception | record=%s | admin=%s",
            record_id,
            admin_id
        )

        return False

    # =================================
    # ارسال درخواست ثبت سین
    # همان callback قبلی
    # =================================

    channel_title = (
        record["channel_title"]
        or "کانال بدون نام"
    )

    channel_username = (
        record["channel_username"]
        or record["telegram_channel_id"]
        or "نامشخص"
    )

    prompt_text = (
        "📊 ثبت آمار بازدید تبلیغات\n\n"
        f"📢 کانال: {channel_title}\n"
        f"🔗 شناسه کانال: {channel_username}\n"
        f"🆔 شناسه سفارش: #{record['order_id']}\n"
        f"🆔 شناسه رکورد: {record_id}\n\n"
        "این نقطه قبلاً برای ثبت سین ارسال شده بود.\n"
        "برای ثبت تعداد سین، دکمه زیر را انتخاب کنید."
    )

    keyboard = {
        "inline_keyboard": [
            [
                {
                    "text": "📊 ثبت سین",
                    "callback_data": (
                        f"views:register:{record_id}"
                    )
                }
            ]
        ]
    }

    try:

        prompt_result = bot.send_message(
            chat_id=admin_id,
            text=prompt_text,
            reply_markup=keyboard
        )

        if not prompt_result:

            logger.error(
                "Resend views prompt failed | record=%s",
                record_id
            )

            return False

        logger.info(
            "Pending point resent successfully | record=%s | admin=%s",
            record_id,
            admin_id
        )

        return True

    except Exception:

        logger.exception(
            "Resend views prompt exception | record=%s",
            record_id
        )

        return False


# ==========================================
# ارسال تمام نقطه‌های ثبت‌نشده برای ادمین
# ==========================================

def resend_all_pending_points(
    bot,
    admin_id
):

    if not admin_id:

        return {
            "success": False,
            "total": 0,
            "sent": 0,
            "failed": 0
        }

    records = get_pending_forwarded_points()

    total = len(records)

    sent = 0
    failed = 0

    for record in records:

        try:

            status = get_views_forward_status(
                record["record_id"]
            )

            if not status:
                failed += 1
                continue

            if status["views_count"] is not None:
                continue

            result = resend_forwarded_point(
                bot,
                record,
                admin_id
            )

            if result:
                sent += 1

            else:
                failed += 1

        except Exception:

            failed += 1

            logger.exception(
                "Pending point processing failed | record=%s",
                record["record_id"]
            )

    logger.info(
        "Pending points resend finished | admin=%s | total=%s | sent=%s | failed=%s",
        admin_id,
        total,
        sent,
        failed
    )

    return {
        "success": failed == 0,
        "total": total,
        "sent": sent,
        "failed": failed
    }


# ==========================================
# پایان قابلیت دسترسی مجدد به نقطه‌ها
# ==========================================


# ==========================================
# پایان فایل
# ==========================================
