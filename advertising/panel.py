# ==========================================
# پنل مدیریت تبلیغات - گسترده‌چی
# نسخه توسعه‌یافته با سیستم ثبت سین
# اتصال سیستم تبلیغات شبانه
# ==========================================

import logging

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import jdatetime

from database.database import connect
from channels.identity import (
    resolve_channel_identity,
    get_verified_chat_id,
    channel_display_name
)
from config import ADMIN_IDS, MAIN_CHANNEL_ID


# ==========================================
# تنظیمات
# ==========================================

logger = logging.getLogger("GostardeChi.Panel")

PAGE_SIZE = 8
COMPLETED_PAGE_SIZE = 5


# ==========================================
# ابزارهای عمومی
# ==========================================

def is_admin(user_id):

    try:

        return int(user_id) in [
            int(admin_id) for admin_id in ADMIN_IDS
        ]

    except Exception:
        return False


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    try:
        return obj[key]

    except Exception:
        return getattr(obj, key, default)


def get_callback_data(callback):
    return get_value(callback, "data", "")


def get_callback_id(callback):
    return get_value(callback, "id")


def get_callback_user_id(callback):

    user = get_value(callback, "from", {})

    return get_value(user, "id")


def get_callback_chat_id(callback):

    message = get_value(callback, "message", {})

    chat = get_value(message, "chat", {})

    return get_value(chat, "id")


def get_callback_message_id(callback):

    message = get_value(callback, "message", {})

    return get_value(message, "message_id")


def button(text, callback_data):

    return {
        "text": str(text),
        "callback_data": str(callback_data)
    }


def keyboard(buttons):

    if not buttons:
        return None

    return {
        "inline_keyboard": buttons
    }


def send_text(bot, chat_id, text, buttons=None):

    return bot.send_message(
        chat_id,
        text,
        reply_markup=keyboard(buttons)
    )


def edit_text(bot, chat_id, message_id, text, buttons=None):

    try:

        return bot.edit_message_text(
            chat_id,
            message_id,
            text,
            reply_markup=keyboard(buttons)
        )

    except Exception as error:

        logger.warning(
            "Edit message error: %s",
            error
        )

        return send_text(
            bot,
            chat_id,
            text,
            buttons
        )


def answer_callback(bot, callback, text=None):

    callback_id = get_callback_id(callback)

    if not callback_id:
        return

    try:

        if text:

            bot.answer_callback_query(
                callback_id,
                text
            )

        else:

            bot.answer_callback_query(
                callback_id
            )

    except Exception as error:

        logger.warning(
            "Callback answer error: %s",
            error
        )


def get_message_id(result):

    if not result:
        return None

    message_id = get_value(
        result,
        "message_id"
    )

    if message_id:
        return message_id

    result_data = get_value(
        result,
        "result"
    )

    if result_data:

        return get_value(
            result_data,
            "message_id"
        )

    return None


def money(value):

    try:
        return f"{int(value):,} تومان"

    except Exception:
        return "نامشخص"


def display(value, default="ثبت نشده"):

    if value is None or value == "":
        return default

    return str(value)


def persian_number(value):

    return str(value).translate(
        str.maketrans(
            "0123456789",
            "۰۱۲۳۴۵۶۷۸۹"
        )
    )


# ==========================================
# تبدیل تاریخ و ساعت به شمسی و تهران
# ==========================================

def format_tehran_datetime(value):

    try:

        if not value:
            return "نامشخص"

        dt = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if dt.tzinfo is None:

            dt = dt.replace(
                tzinfo=timezone.utc
            )

        dt = dt.astimezone(
            ZoneInfo("Asia/Tehran")
        )

        jalali_date = jdatetime.date.fromgregorian(
            date=dt.date()
        ).strftime("%Y/%m/%d")

        result = (
            f"{jalali_date} - "
            f"{dt.strftime('%H:%M:%S')}"
        )

        return persian_number(result)

    except Exception:

        return display(value)


# ==========================================
# تبدیل زمان‌های محلی ثبت‌شده در سفارش‌ها
# ==========================================

def format_local_datetime(value):

    try:

        if not value:
            return "نامشخص"

        dt = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if dt.tzinfo is None:

            dt = dt.replace(
                tzinfo=ZoneInfo("Asia/Tehran")
            )

        dt = dt.astimezone(
            ZoneInfo("Asia/Tehran")
        )

        jalali_date = jdatetime.date.fromgregorian(
            date=dt.date()
        ).strftime("%Y/%m/%d")

        result = (
            f"{jalali_date} - "
            f"{dt.strftime('%H:%M:%S')}"
        )

        return persian_number(result)

    except Exception:

        return display(value)


def get_connection():
    return connect()


# ==========================================
# دریافت اطلاعات سفارش
# ==========================================

def get_order(order_id):

    db = get_connection()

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
# دریافت سفارش‌های آماده انتشار
# ==========================================

def get_pending_orders(page=0):

    page = max(0, int(page))

    db = get_connection()

    try:

        total = db.execute(
            """
            SELECT COUNT(*)
            FROM orders
            WHERE status = 'approved'
            """
        ).fetchone()[0]

        orders = db.execute(
            """
            SELECT
                orders.id,
                orders.customer_id,
                orders.service_type,
                orders.total_price,
                orders.created_at,
                users.first_name,
                users.username

            FROM orders

            LEFT JOIN users
                ON users.user_id = orders.customer_id

            WHERE orders.status = 'approved'

            ORDER BY orders.id DESC

            LIMIT ? OFFSET ?

            """,
            (
                PAGE_SIZE,
                page * PAGE_SIZE
            )
        ).fetchall()

        return total, orders

    finally:
        db.close()


# ==========================================
# دریافت سفارش‌های تکمیل‌شده
# ==========================================

def get_completed_orders(page=0):

    page = max(0, int(page))

    db = get_connection()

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
                orders.id,
                orders.customer_id,
                orders.service_type,
                orders.total_price,
                orders.created_at,
                orders.completed_at,
                users.first_name,
                users.username

            FROM orders

            LEFT JOIN users
                ON users.user_id = orders.customer_id

            WHERE orders.status = 'completed'

            ORDER BY orders.completed_at DESC, orders.id DESC

            LIMIT ? OFFSET ?

            """,
            (
                COMPLETED_PAGE_SIZE,
                page * COMPLETED_PAGE_SIZE
            )
        ).fetchall()

        return total, orders

    finally:
        db.close()


# ==========================================
# دریافت کانال‌های فعال
# ==========================================

def get_active_channels():

    db = get_connection()

    try:

        return db.execute(
            """
            SELECT
                channels.*,
                users.first_name AS owner_name,
                users.username AS owner_username

            FROM channels

            LEFT JOIN users
                ON users.user_id = channels.owner_id

            WHERE channels.status = 'active'

            ORDER BY channels.average_views DESC

            """
        ).fetchall()

    finally:
        db.close()


# ==========================================
# محاسبه شروع هفته از شنبه
# ==========================================

def get_week_start():

    now = datetime.now()

    days_since_saturday = (
        now.weekday() + 2
    ) % 7

    start = now.replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0
    )

    return start - timedelta(
        days=days_since_saturday
    )


# ==========================================
# دریافت آمار تبلیغات کانال
# ==========================================

def get_channel_stats(channel_id):

    db = get_connection()

    try:

        now = datetime.now()

        day_start = now.replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0
        )

        week_start = get_week_start()

        daily_count = db.execute(
            """
            SELECT COUNT(*)

            FROM order_channels

            WHERE channel_id = ?
            AND published_at IS NOT NULL
            AND published_at >= ?

            """,
            (
                channel_id,
                day_start.isoformat()
            )
        ).fetchone()[0]

        # نوبت‌های انتشار مجدد نیز ظرفیت روزانه و هفتگی کانال
        # را مصرف می‌کنند؛ تعداد سفارش‌های درحال‌اجرا تغییر نمی‌کند.
        daily_republication_count = db.execute(
            """
            SELECT COUNT(*)
            FROM order_channel_publications p
            JOIN order_channels oc
                ON oc.id = p.order_channel_id
            WHERE oc.channel_id = ?
              AND p.published_at IS NOT NULL
              AND p.published_at >= ?
            """,
            (
                channel_id,
                day_start.isoformat()
            )
        ).fetchone()[0]

        weekly_count = db.execute(
            """
            SELECT COUNT(*)

            FROM order_channels

            WHERE channel_id = ?
            AND published_at IS NOT NULL
            AND published_at >= ?

            """,
            (
                channel_id,
                week_start.isoformat()
            )
        ).fetchone()[0]

        weekly_republication_count = db.execute(
            """
            SELECT COUNT(*)
            FROM order_channel_publications p
            JOIN order_channels oc
                ON oc.id = p.order_channel_id
            WHERE oc.channel_id = ?
              AND p.published_at IS NOT NULL
              AND p.published_at >= ?
            """,
            (
                channel_id,
                week_start.isoformat()
            )
        ).fetchone()[0]

        daily_count += daily_republication_count
        weekly_count += weekly_republication_count

        running_count = db.execute(
            """
            SELECT COUNT(*)

            FROM order_channels

            INNER JOIN orders
                ON orders.id = order_channels.order_id

            WHERE order_channels.channel_id = ?
            AND order_channels.status = 'published'
            AND orders.status = 'in_progress'

            """,
            (channel_id,)
        ).fetchone()[0]

        return {
            "daily": daily_count,
            "weekly": weekly_count,
            "running": running_count
        }

    finally:
        db.close()


# ==========================================
# بررسی ظرفیت کانال
# ==========================================

def get_channel_capacity(channel):

    stats = get_channel_stats(
        channel["id"]
    )

    daily_limit = int(
        channel["daily_capacity"] or 0
    )

    weekly_limit = int(
        channel["weekly_capacity"] or 0
    )

    if daily_limit and stats["daily"] >= daily_limit:

        return False, stats, "ظرفیت روزانه تکمیل شده است."

    if weekly_limit and stats["weekly"] >= weekly_limit:

        return False, stats, "ظرفیت هفتگی تکمیل شده است."

    return True, stats, None


# ==========================================
# ثبت نتیجه انتشار
# ==========================================

def save_channel_result(
    order_id,
    channel_id,
    status,
    message_id=None,
    error_message=None,
    point_message_id=None,
    target_chat_id=None
):

    db = get_connection()

    try:

        now = datetime.now().isoformat()

        existing = db.execute(
            """
            SELECT
                id,
                status,
                published_at

            FROM order_channels

            WHERE order_id = ?
            AND channel_id = ?

            """,
            (
                order_id,
                channel_id
            )
        ).fetchone()

        if existing:

            # جلوگیری از انتشار مجدد تبلیغی که قبلاً منتشر شده

            if (
                existing["published_at"] is not None
                or existing["status"] in (
                    "published",
                    "deleted",
                    "delete_failed"
                )
            ):

                return False

            db.execute(
                """
                UPDATE order_channels

                SET
                    status = ?,

                    target_chat_id = COALESCE(
                        ?,
                        target_chat_id
                    ),

                    message_id = COALESCE(
                        ?,
                        message_id
                    ),

                    point_message_id = COALESCE(
                        ?,
                        point_message_id
                    ),

                    published_at = CASE
                        WHEN ? = 'published' THEN ?
                        ELSE published_at
                    END,

                    error_message = ?

                WHERE order_id = ?
                AND channel_id = ?

                """,
                (
                    status,
                    target_chat_id,
                    message_id,
                    point_message_id,
                    status,
                    now,
                    error_message,
                    order_id,
                    channel_id
                )
            )

        else:

            db.execute(
                """
                INSERT INTO order_channels (

                    order_id,
                    channel_id,
                    status,
                    message_id,
                    point_message_id,
                    published_at,
                    error_message,
                    target_chat_id

                )

                VALUES (?, ?, ?, ?, ?, ?, ?, ?)

                """,
                (
                    order_id,
                    channel_id,
                    status,
                    message_id,
                    point_message_id,
                    now if status == "published" else None,
                    error_message,
                    target_chat_id
                )
            )

        db.commit()

        return True

    except Exception:

        logger.exception(
            "Saving channel result failed | order=%s | channel=%s",
            order_id,
            channel_id
        )

        return False

    finally:
        db.close()


# ==========================================
# حذف پیام نقطه در صورت نیاز
# ==========================================

def remove_point_message(
    bot,
    target_channel,
    point_message_id
):

    if not point_message_id:
        return True

    try:

        result = bot.delete_message(
            target_channel,
            point_message_id
        )

        return result is True

    except Exception as error:

        logger.warning(
            "Point message deletion failed | channel=%s | message=%s | error=%s",
            target_channel,
            point_message_id,
            error
        )

        return False


# ==========================================
# انتشار نقطه و بنر تبلیغ
# ==========================================

def forward_banner(
    bot,
    order_id,
    channel
):

    order = get_order(order_id)

    if not order:
        return False, "سفارش پیدا نشد."

    if order["status"] not in (
        "approved",
        "in_progress"
    ):

        return False, "این سفارش آماده انتشار نیست."

    banner_message_id = order["main_channel_banner_message_id"]

    if not banner_message_id:

        return False, "بنر سفارش در کانال اصلی پیدا نشد."

    channel_id = channel["id"]

    db = get_connection()

    try:

        previous = db.execute(
            """
            SELECT
                id,
                status,
                published_at,
                point_message_id,
                message_id,
                target_chat_id

            FROM order_channels

            WHERE order_id = ?
            AND channel_id = ?

            """,
            (
                order_id,
                channel_id
            )
        ).fetchone()

    finally:
        db.close()

    # جلوگیری از انتشار مجدد

    if previous:

        if (
            previous["published_at"] is not None
            or previous["status"] in (
                "published",
                "deleted",
                "delete_failed"
            )
        ):

            return False, "این تبلیغ قبلاً در این کانال منتشر شده است."

    # بررسی ظرفیت کانال

    allowed, stats, reason = get_channel_capacity(
        channel
    )

    if not allowed:

        save_channel_result(
            order_id,
            channel_id,
            "skipped",
            error_message=reason
        )

        return False, reason

    target_identity = resolve_channel_identity(
        bot,
        channel,
        use_snapshot=False
    )

    if not target_identity:
        save_channel_result(
            order_id,
            channel_id,
            "failed",
            error_message="هویت فعلی کانال از API بله قابل تأیید نیست."
        )
        return False, "هویت فعلی کانال از بله قابل تأیید نیست؛ لینک کانال و ادمین بودن ربات را بررسی کن."

    target_channel = target_identity["send_target"]
    target_snapshot = target_identity["chat_id"]

    if previous and previous["message_id"]:
        return False, "برای این مقصد پیام بنر قبلی ثبت شده؛ برای جلوگیری از انتشار تکراری، عملیات متوقف شد."

    if previous and previous["point_message_id"]:
        previous_target = previous["target_chat_id"]
        if not previous_target:
            return False, "مقصد پیام نقطه قبلی مشخص نیست؛ برای جلوگیری از حذف یا انتشار در کانال اشتباه، عملیات متوقف شد."

        previous_target_id = (
            get_verified_chat_id(bot, previous_target)
            or str(previous_target)
        )

        if str(previous_target_id) != str(target_snapshot):
            deleted_old_point = remove_point_message(
                bot,
                previous_target,
                previous["point_message_id"]
            )
            if not deleted_old_point:
                return False, (
                    "شناسه کانال تغییر کرده، اما پاک‌سازی نقطه قبلی در مقصد قدیمی "
                    "تأیید نشد؛ برای جلوگیری از پیام تکراری، انتشار متوقف شد."
                )

            reset_db = get_connection()
            try:
                reset = reset_db.execute(
                    """
                    UPDATE order_channels
                    SET
                        point_message_id = NULL,
                        target_chat_id = NULL,
                        status = 'failed',
                        error_message = NULL
                    WHERE order_id = ?
                      AND channel_id = ?
                      AND published_at IS NULL
                    """,
                    (order_id, channel_id)
                )
                reset_db.commit()
                if reset.rowcount != 1:
                    return False, "به‌روزرسانی مقصد انتشار قبلی در دیتابیس انجام نشد."
            except Exception:
                reset_db.rollback()
                logger.exception(
                    "Could not reset failed publication destination | order=%s channel=%s",
                    order_id,
                    channel_id
                )
                return False, "به‌روزرسانی مقصد انتشار قبلی ناموفق بود."
            finally:
                reset_db.close()

            previous = None

    elif previous and previous["target_chat_id"]:
        previous_target_id = (
            get_verified_chat_id(bot, previous["target_chat_id"])
            or str(previous["target_chat_id"])
        )

        if str(previous_target_id) != str(target_snapshot):
            reset_db = get_connection()
            try:
                reset = reset_db.execute(
                    """
                    UPDATE order_channels
                    SET
                        target_chat_id = NULL,
                        status = 'failed',
                        error_message = NULL
                    WHERE order_id = ?
                      AND channel_id = ?
                      AND point_message_id IS NULL
                      AND message_id IS NULL
                      AND published_at IS NULL
                    """,
                    (order_id, channel_id)
                )
                reset_db.commit()
                if reset.rowcount != 1:
                    return False, "مقصد انتشار قبلی در دیتابیس قابل بروزرسانی نیست."
            except Exception:
                reset_db.rollback()
                logger.exception(
                    "Could not refresh empty publication destination | order=%s channel=%s",
                    order_id,
                    channel_id
                )
                return False, "بروزرسانی مقصد انتشار قبلی ناموفق بود."
            finally:
                reset_db.close()

            previous = None

    point_message_id = None

    # ==================================
    # استفاده از نقطه قبلی در صورت وجود
    # ==================================

    if previous and previous["point_message_id"]:

        point_message_id = previous["point_message_id"]

    else:

        # ارسال پیام مستقل نقطه

        try:

            point_result = bot.send_message(
                target_channel,
                "."
            )

            point_message_id = get_message_id(
                point_result
            )

            if not point_message_id:

                save_channel_result(
                    order_id,
                    channel_id,
                    "failed",
                    error_message="شناسه پیام نقطه دریافت نشد."
                )

                return False, "شناسه پیام نقطه دریافت نشد."

            # ذخیره فوری شناسه نقطه
            # تا در صورت توقف برنامه دوباره ارسال نشود.

            saved_point = save_channel_result(
                order_id,
                channel_id,
                "failed",
                point_message_id=point_message_id,
                error_message="پیام نقطه ارسال شده؛ انتشار بنر در انتظار انجام است.",
                target_chat_id=target_snapshot
            )

            if not saved_point:

                remove_point_message(
                    bot,
                    target_channel,
                    point_message_id
                )

                return False, "ذخیره پیام نقطه در دیتابیس ناموفق بود."

        except Exception as error:

            logger.exception(
                "Point message send failed | order=%s | channel=%s",
                order_id,
                target_channel
            )

            return False, (
                "ارسال پیام نقطه ناموفق بود: "
                + str(error)[:150]
            )

    # ==================================
    # فوروارد بنر بعد از پیام نقطه
    # ==================================

    try:

        result = bot.forward_message(
            target_channel,
            MAIN_CHANNEL_ID,
            banner_message_id
        )

        message_id = get_message_id(result)

        if not message_id:

            deleted = remove_point_message(
                bot,
                target_channel,
                point_message_id
            )

            save_channel_result(
                order_id,
                channel_id,
                "failed",
                point_message_id=(
                    None if deleted else point_message_id
                ),
                error_message="شناسه پیام بنر دریافت نشد.",
                target_chat_id=target_snapshot
            )

            return False, "شناسه پیام بنر دریافت نشد."

        # ذخیره اطلاعات انتشار

        saved = save_channel_result(
            order_id,
            channel_id,
            "published",
            message_id=message_id,
            point_message_id=point_message_id,
            target_chat_id=target_snapshot
        )

        if not saved:

            logger.error(
                "Could not save published banner | order=%s | channel=%s",
                order_id,
                target_channel
            )

            return False, "ثبت اطلاعات انتشار در دیتابیس ناموفق بود."

        # تغییر وضعیت سفارش

        db = get_connection()

        try:

            db.execute(
                """
                UPDATE orders

                SET
                    status = 'in_progress',
                    updated_at = ?

                WHERE id = ?
                AND status = 'approved'

                """,
                (
                    datetime.now().isoformat(),
                    order_id
                )
            )

            db.commit()

        finally:
            db.close()

        return True, "تبلیغ با موفقیت منتشر شد."

    except Exception as error:

        logger.exception(
            "Banner forward failed | order=%s | channel=%s",
            order_id,
            target_channel
        )

        # در صورت خطای فوروارد بنر،
        # نقطه نیز حذف می‌شود.

        deleted = remove_point_message(
            bot,
            target_channel,
            point_message_id
        )

        save_channel_result(
            order_id,
            channel_id,
            "failed",
            point_message_id=(
                None if deleted else point_message_id
            ),
            error_message=str(error)[:500],
            target_chat_id=target_snapshot
        )

        return False, str(error)[:200]


# ==========================================
# انتشار در تمام کانال‌ها
# ==========================================

def forward_to_all(bot, order_id):

    channels = get_active_channels()

    if not channels:

        return {
            "success": 0,
            "failed": 0,
            "skipped": 0,
            "details": []
        }

    success_count = 0
    failed_count = 0
    skipped_count = 0

    details = []

    for channel in channels:

        title = channel_display_name(channel)

        success, message = forward_banner(
            bot,
            order_id,
            channel
        )

        if success:

            success_count += 1

            details.append(
                f"✅ {title}"
            )

        else:

            if (
                "قبلاً" in message
                or "ظرفیت" in message
            ):

                skipped_count += 1

                details.append(
                    f"⏭️ {title}: {message}"
                )

            else:

                failed_count += 1

                details.append(
                    f"❌ {title}: {message}"
                )

    return {
        "success": success_count,
        "failed": failed_count,
        "skipped": skipped_count,
        "details": details
    }


# ==========================================
# نمایش گزارش انتشار
# ==========================================

def show_publish_report(
    bot,
    chat_id,
    order_id,
    result
):

    text = (
        f"📢 گزارش انتشار تبلیغ #{order_id}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"✅ ارسال موفق: {result['success']}\n"
        f"❌ ارسال ناموفق: {result['failed']}\n"
        f"⏭️ ارسال‌نشده: {result['skipped']}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
    )

    if result["details"]:

        text += "\n📋 جزئیات:\n\n"

        text += "\n".join(
            result["details"][:50]
        )

        if len(result["details"]) > 50:

            text += (
                "\n\nسایر نتایج در گزارش نمایش داده نشدند."
            )

    buttons = [

        [
            button(
                "🔙 بازگشت به کانال‌ها",
                f"adpanel:publish:{order_id}"
            )
        ],

        [
            button(
                "📋 بازگشت به سفارش",
                f"adpanel:order:{order_id}"
            )
        ]

    ]

    send_text(
        bot,
        chat_id,
        text,
        buttons
    )


# ==========================================
# اطلاعات کامل سفارش
# ==========================================

def get_order_information(order):

    customer = (
        order["first_name"]
        or "کاربر"
    )

    username = order["username"]

    if username:
        customer += f" (@{username})"

    service = display(
        order["service_type"]
    )

    ad_type = display(
        order["ad_type"]
    )

    post_type = display(
        order["post_type"]
    )

    distribution = display(
        order["distribution_type"]
    )

    text = (
        f"📢 اطلاعات تبلیغ شماره #{order['id']}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👤 مشتری: {customer}\n"
        f"🆔 شناسه مشتری: {order['customer_id']}\n"
        f"📅 زمان ثبت: {display(order['created_at'])}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📌 نوع سرویس: {service}\n"
        f"📢 نوع تبلیغ: {ad_type}\n"
        f"📊 تعداد ممبر: {display(order['target_members'])}\n"
        f"👁 تعداد بازدید: {display(order['target_views'])}\n"
        f"⏱ مدت تبلیغ: {display(order['duration_hours'])} ساعت\n"
        f"📝 نوع پست: {post_type}\n"
        f"📡 نحوه انتشار: {distribution}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"💰 مبلغ سفارش: {money(order['total_price'])}\n"
        f"💳 وضعیت پرداخت: {display(order['payment_status'])}\n"
        f"🕒 زمان برنامه‌ریزی: {display(order['scheduled_at'])}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
    )

    # ==========================================
    # زمان‌بندی اختصاصی تبلیغات شبانه
    # ==========================================

    if order["ad_type"] == "night":

        from orders import night

        text += (
            "\n"
            + night.get_admin_schedule_text(order["id"])
            + "\n"
            "━━━━━━━━━━━━━━━━━━\n"
        )

    caption = order["ad_caption"]
    ad_text = order["ad_text"]
    join_link = order["join_link"]

    if caption:

        text += (
            f"\n📝 کپشن تبلیغ:\n{caption}\n"
        )

    if ad_text:

        text += (
            f"\n📄 متن تبلیغ:\n{ad_text}\n"
        )

    if join_link:

        text += (
            f"\n🔗 لینک تبلیغ:\n{join_link}\n"
        )

    text += (
        "\n━━━━━━━━━━━━━━━━━━\n"
        "وضعیت: آماده انتشار"
    )

    return text


# ==========================================
# دریافت وضعیت انتشار کانال‌های سفارش
# ==========================================

def get_order_channel_details(order_id):

    db = get_connection()

    try:

        return db.execute(
            """
            SELECT
                oc.*,
                c.title AS channel_title,
                COALESCE(oc.target_chat_id, c.channel_id) AS telegram_channel_id,
                c.channel_link,
                c.username AS channel_username

            FROM order_channels oc

            LEFT JOIN channels c
                ON c.id = oc.channel_id

            WHERE oc.order_id = ?

            ORDER BY oc.id DESC

            """,
            (order_id,)
        ).fetchall()

    finally:
        db.close()


# ==========================================
# دریافت گزارش خطاهای حذف سفارش
# ==========================================

def get_delete_error_report(order_id, ad_type=None):

    db = get_connection()

    try:

        order_channels = db.execute(
            """
            SELECT
                oc.id,
                oc.status,
                oc.error_message,
                c.title AS channel_title,
                c.username AS channel_username,
                COALESCE(oc.target_chat_id, c.channel_id) AS telegram_channel_id

            FROM order_channels oc

            LEFT JOIN channels c
                ON c.id = oc.channel_id

            WHERE oc.order_id = ?

            ORDER BY oc.id ASC
            """,
            (order_id,)
        ).fetchall()

        report = []

        if ad_type == "counting":

            message_errors = db.execute(
                """
                SELECT
                    ocm.sort_order,
                    ocm.message_type,
                    ocm.error_message,
                    oc.id AS order_channel_id,
                    c.title AS channel_title,
                    c.username AS channel_username,
                    COALESCE(oc.target_chat_id, c.channel_id) AS telegram_channel_id

                FROM order_channel_messages ocm

                INNER JOIN order_channels oc
                    ON oc.id = ocm.order_channel_id

                LEFT JOIN channels c
                    ON c.id = oc.channel_id

                WHERE oc.order_id = ?
                AND ocm.status = 'delete_failed'
                AND ocm.error_message IS NOT NULL

                ORDER BY oc.id ASC, ocm.sort_order ASC
                """,
                (order_id,)
            ).fetchall()

            grouped = {}

            for item in message_errors:

                channel_key = item["order_channel_id"]

                if channel_key not in grouped:
                    grouped[channel_key] = {
                        "title": (
                            item["channel_title"]
                            or "کانال خصوصی"
                        ),
                        "username": item["channel_username"],
                        "telegram_channel_id": item["telegram_channel_id"],
                        "errors": []
                    }

                message_type = display(
                    item["message_type"],
                    "پیام"
                )

                sort_order = item["sort_order"]

                grouped[channel_key]["errors"].append(
                    f"مرحله {sort_order} ({message_type}): "
                    f"{item['error_message']}"
                )

            for channel in order_channels:

                channel_key = channel["id"]

                if channel_key in grouped:
                    continue

                if channel["error_message"]:
                    grouped[channel_key] = {
                        "title": (
                            channel["channel_title"]
                            or "کانال خصوصی"
                        ),
                        "username": channel["channel_username"],
                        "telegram_channel_id": channel["telegram_channel_id"],
                        "errors": [channel["error_message"]]
                    }

            for item in grouped.values():

                username = item["username"]

                if username:
                    channel_name = "@" + str(username).lstrip("@")
                else:
                    channel_name = (
                        item["title"]
                        or "کانال خصوصی"
                    )

                report.append(
                    (
                        channel_name,
                        item["errors"]
                    )
                )

        else:

            for channel in order_channels:

                if (
                    channel["status"] != "delete_failed"
                    and not channel["error_message"]
                ):
                    continue

                username = channel["channel_username"]

                if username:
                    channel_name = "@" + str(username).lstrip("@")
                else:
                    channel_name = (
                        channel["channel_title"]
                        or "کانال خصوصی"
                    )

                error_text = (
                    channel["error_message"]
                    or "علت خطا در دیتابیس ثبت نشده است."
                )

                report.append(
                    (
                        channel_name,
                        [error_text]
                    )
                )

        return report

    except Exception:

        logger.exception(
            "Getting delete error report failed | order=%s",
            order_id
        )

        return []

    finally:
        db.close()


# ==========================================
# نمایش سفارش‌های انجام‌نشده
# ==========================================

def show_pending_orders(
    bot,
    chat_id,
    page=0
):

    page = max(0, int(page))

    total, orders = get_pending_orders(page)

    text = (
        "📋 تبلیغات انجام‌نشده\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"تعداد کل: {total}\n"
        "━━━━━━━━━━━━━━━━━━\n"
    )

    buttons = []

    if not orders:

        text += (
            "\n❌ تبلیغ آماده انتشاری وجود ندارد."
        )

    else:

        for order in orders:

            name = (
                order["first_name"]
                or "کاربر"
            )

            username = order["username"]

            username_text = (
                f"@{username}"
                if username
                else "ثبت نشده"
            )

            text += (
                f"\n🆔 سفارش #{order['id']}\n"
                f"👤 مشتری: {name}\n"
                f"🔗 نام کاربری: {username_text}\n"
                f"📅 تاریخ و ساعت ثبت: {format_tehran_datetime(order['created_at'])}\n"
                f"📌 سرویس: {display(order['service_type'])}\n"
                f"💰 مبلغ: {money(order['total_price'])}\n"
                "━━━━━━━━━━━━━━━━━━\n"
            )

            buttons.append([
                button(
                    f"📢 مشاهده تبلیغ #{order['id']}",
                    f"adpanel:order:{order['id']}"
                )
            ])

    navigation = []

    if page > 0:

        navigation.append(
            button(
                "⬅️ قبلی",
                f"adpanel:pending:{page - 1}"
            )
        )

    if (page + 1) * PAGE_SIZE < total:

        navigation.append(
            button(
                "➡️ بعدی",
                f"adpanel:pending:{page + 1}"
            )
        )

    if navigation:
        buttons.append(navigation)

    buttons.append([
        button(
            "🔙 بازگشت",
            "adpanel:home"
        )
    ])

    send_text(
        bot,
        chat_id,
        text,
        buttons
    )


# ==========================================
# نمایش بنر و جزئیات سفارش
# ==========================================

def show_order(bot, chat_id, order_id):

    order = get_order(order_id)

    if not order:

        send_text(
            bot,
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    if order["status"] not in (
        "approved",
        "in_progress"
    ):

        send_text(
            bot,
            chat_id,
            "❌ این سفارش دیگر آماده انتشار نیست."
        )

        return

    banner_id = order["main_channel_banner_message_id"]

    if banner_id:

        try:

            bot.forward_message(
                chat_id,
                MAIN_CHANNEL_ID,
                banner_id
            )

        except Exception as error:

            logger.exception(
                "Admin banner forward error"
            )

            send_text(
                bot,
                chat_id,
                "⚠️ فوروارد بنر برای ادمین ناموفق بود.\n"
                f"{str(error)[:200]}"
            )

    else:

        send_text(
            bot,
            chat_id,
            "⚠️ شناسه بنر سفارش در کانال اصلی ثبت نشده است."
        )

    text = get_order_information(order)

    buttons = []

    
    if order["status"] == "approved":

        buttons.append([
            button(
                "🚀 انتشار تبلیغ",
                f"adpanel:publish:{order_id}"
            )
        ])

    elif order["status"] == "in_progress":

        buttons.append([
            button(
                "🚀 ادامه انتشار در کانال‌ها",
                f"adpanel:publish:{order_id}"
            )
        ])
        
            # ارسال ریپلای برای هر دو وضعیت سفارش

    buttons.append([
        button(
            "💬 ارسال ریپلای",
            f"adreply:start:{order_id}"
        )
    ])

    # دکمه تغییر بنر برای هر دو وضعیت

    buttons.append([
        button(
            "🖼 تغییر بنر کاربر",
            f"adpanel:change_banner:{order_id}"
        )
    ])


    buttons.append([
        button(
            "🗑 حذف تبلیغ از تمام کانال‌ها",
            f"adpanel:delete:{order_id}"
        )
    ])

    buttons.append([
        button(
            "🔙 بازگشت",
            "adpanel:pending:0"
        )
    ])

    send_text(
        bot,
        chat_id,
        text,
        buttons
    )


# ==========================================
# نمایش جزئیات سفارش تکمیل‌شده
# ==========================================

def show_completed_order(
    bot,
    chat_id,
    order_id,
    page=0
):

    order = get_order(order_id)

    if not order:

        send_text(
            bot,
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    if order["status"] != "completed":

        send_text(
            bot,
            chat_id,
            "❌ این سفارش در فهرست تکمیل‌شده‌ها نیست."
        )

        return

    text = (
        f"✅ جزئیات تبلیغ تکمیل‌شده #{order_id}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👤 مشتری: {display(order['first_name'])}\n"
        f"🆔 شناسه مشتری: {order['customer_id']}\n"
        f"🔗 نام کاربری: {display(order['username'])}\n"
        f"📌 سرویس: {display(order['service_type'])}\n"
        f"📢 نوع تبلیغ: {display(order['ad_type'])}\n"
        f"📊 تعداد ممبر: {display(order['target_members'])}\n"
        f"👁 تعداد بازدید: {display(order['target_views'])}\n"
        f"⏱ مدت: {display(order['duration_hours'])} ساعت\n"
        f"💰 مبلغ: {money(order['total_price'])}\n"
        f"💳 پرداخت: {display(order['payment_status'])}\n"
        f"📅 ثبت سفارش: {format_local_datetime(order['created_at'])}\n"
        f"✅ تکمیل سفارش: {format_local_datetime(order['completed_at'])}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📡 وضعیت کانال‌های سفارش:\n"
    )

    channels = get_order_channel_details(order_id)

    if not channels:

        text += "\nکانالی برای این سفارش ثبت نشده است.\n"

    else:

        for channel in channels:

            title = (
                channel["channel_title"]
                or channel["channel_username"]
                or "کانال خصوصی"
            )

            status = channel["status"]

            if status == "deleted":
                status_text = "🗑 حذف شده"

            elif status == "delete_failed":
                status_text = "⚠️ حذف ناموفق"

            elif status == "published":
                status_text = "📢 منتشر شده"

            elif status == "failed":
                status_text = "❌ انتشار ناموفق"

            else:
                status_text = display(status)

            text += (
                f"\n📢 {title}\n"
                f"وضعیت: {status_text}\n"
                f"زمان انتشار: {format_local_datetime(channel['published_at'])}\n"
                f"زمان حذف: {format_local_datetime(channel['deleted_at'])}\n"
            )

            # نمایش آمار ثبت‌شده برای این کانال

            views_count = channel["views_count"]
            payment_amount = channel["payment_amount"]

            if views_count is not None:

                text += (
                    f"👁 سین ثبت‌شده: {persian_number(views_count)}\n"
                    f"💰 مبلغ سهم کانال: {money(payment_amount)}\n"
                    f"📌 وضعیت پرداخت: {display(channel['payout_status'])}\n"
                )

            else:

                text += (
                    "👁 سین: هنوز ثبت نشده\n"
                )

            if channel["error_message"]:

                text += (
                    f"خطا: {str(channel['error_message'])[:150]}\n"
                )

            text += "━━━━━━━━━━━━━━━━━━\n"

    buttons = [

        [
            button(
                "🔙 بازگشت به تبلیغات انجام‌شده",
                f"adpanel:completed:{page}"
            )
        ],

        [
            button(
                "🏠 پنل اصلی",
                "adpanel:home"
            )
        ]

    ]

    send_text(
        bot,
        chat_id,
        text,
        buttons
    )


# ==========================================
# نمایش فهرست تبلیغات تکمیل‌شده
# ==========================================

def show_completed_orders(
    bot,
    chat_id,
    page=0
):

    page = max(0, int(page))

    total, orders = get_completed_orders(page)

    text = (
        "✅ تبلیغات انجام‌شده\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"تعداد کل: {persian_number(total)}\n"
        "━━━━━━━━━━━━━━━━━━\n"
    )

    buttons = []

    if not orders:

        text += "\n❌ هنوز تبلیغ تکمیل‌شده‌ای وجود ندارد."

    else:

        for order in orders:

            name = (
                order["first_name"]
                or "کاربر"
            )

            text += (
                f"\n🆔 سفارش #{order['id']}\n"
                f"👤 مشتری: {name}\n"
                f"📌 سرویس: {display(order['service_type'])}\n"
                f"💰 مبلغ: {money(order['total_price'])}\n"
                f"📅 ثبت: {format_local_datetime(order['created_at'])}\n"
                f"✅ تکمیل: {format_local_datetime(order['completed_at'])}\n"
                "━━━━━━━━━━━━━━━━━━\n"
            )

            buttons.append([
                button(
                    f"📋 جزئیات سفارش #{order['id']}",
                    f"adpanel:completed_order:{order['id']}:{page}"
                )
            ])

    navigation = []

    if page > 0:

        navigation.append(
            button(
                "⬅️ قبلی",
                f"adpanel:completed:{page - 1}"
            )
        )

    if (page + 1) * COMPLETED_PAGE_SIZE < total:

        navigation.append(
            button(
                "➡️ بعدی",
                f"adpanel:completed:{page + 1}"
            )
        )

    if navigation:
        buttons.append(navigation)

    buttons.append([
        button(
            "🔙 بازگشت به پنل",
            "adpanel:home"
        )
    ])

    send_text(
        bot,
        chat_id,
        text,
        buttons
    )


def get_order_channel_by_id(order_channel_id):
    db = get_connection()
    try:
        return db.execute(
            """
            SELECT oc.*, COALESCE(oc.target_chat_id, c.channel_id) AS telegram_channel_id,
                   c.title AS channel_title, c.username AS channel_username
            FROM order_channels oc
            JOIN channels c ON c.id = oc.channel_id
            WHERE oc.id = ?
            """,
            (order_channel_id,)
        ).fetchone()
    finally:
        db.close()


def get_order_channel_for_republication(order_id, channel_id):
    db = get_connection()
    try:
        return db.execute(
            """
            SELECT oc.*, COALESCE(oc.target_chat_id, c.channel_id) AS telegram_channel_id,
                   c.title AS channel_title, c.username AS channel_username
            FROM order_channels oc
            JOIN channels c ON c.id = oc.channel_id
            WHERE oc.order_id = ? AND oc.channel_id = ?
              AND oc.published_at IS NOT NULL
            ORDER BY oc.id ASC LIMIT 1
            """,
            (order_id, channel_id)
        ).fetchone()
    finally:
        db.close()


def show_republication_options(bot, chat_id, order_id, channel_id):
    from database.database import get_channel_publications

    order = get_order(order_id)
    if not order or order["ad_type"] in ("night", "counting"):
        send_text(bot, chat_id, "⚠️ این نوع تبلیغ از مسیر انتشار مجدد پشتیبانی نمی‌کند.")
        return

    record = get_order_channel_for_republication(order_id, channel_id)
    if not record:
        send_text(bot, chat_id, "❌ سابقه انتشار این تبلیغ در کانال پیدا نشد.")
        return

    publications = get_channel_publications(record["id"])
    active = [
        item for item in publications
        if item["deleted_at"] is None
        and item["status"] not in ("deleted", "cancelled")
    ]

    text = (
        f"📢 کانال: {record['channel_title'] or record['channel_username'] or 'کانال خصوصی'}\n"
        f"🆔 سفارش: #{order_id}\n"
        f"🔁 دفعات انتشار مجدد قبلی: {sum(1 for item in publications if item['published_at'] is not None)}\n"
    )
    buttons = []

    if record["status"] != "deleted" or active:
        text += (
            "\n⚠️ این تبلیغ هنوز در کانال موجود است. "
            "ابتدا آن را از همین کانال حذف کنید و سپس دوباره تلاش کنید."
        )
        buttons.append([button(
            "🗑 حذف تبلیغ فقط از این کانال",
            f"adpanel:repub_delete:{record['id']}"
        )])
    else:
        text += "\n✅ تبلیغ از این کانال حذف شده است."
        buttons.append([button(
            "🔁 انتشار مجدد در همین کانال",
            f"adpanel:repub_ask:{record['id']}"
        )])

    buttons.append([button("🔙 بازگشت", f"adpanel:publish:{order_id}")])
    send_text(bot, chat_id, text, buttons)


def delete_latest_republication(bot, record):
    from database.database import (
        get_active_channel_publications,
        get_channel_publication_messages,
        update_channel_publication,
        update_channel_publication_message
    )

    active = get_active_channel_publications(record["id"])
    if not active:
        return False

    publication = active[-1]
    publication_id = publication["id"]
    target = (
        publication["target_chat_id"]
        or record["telegram_channel_id"]
    )
    point_id = publication["point_message_id"]
    admin_id = next((x for x in ADMIN_IDS if x), None)

    if not target:
        return False

    # نقطه قبل از حذف، با همان سازوکار فوروارد فعلی برای مدیر ارسال می‌شود.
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
                from_chat_id=target,
                message_id=point_id
            )
            forwarded_id = get_message_id(forwarded)
            if not forwarded_id:
                return False
            saved = update_channel_publication(
                publication_id,
                admin_point_message_id=forwarded_id,
                admin_chat_id=admin_id,
                point_forwarded_at=datetime.now().isoformat()
            )
            if not saved:
                return False
        except Exception:
            logger.exception("Republication point forwarding failed.")
            return False

    success = True
    messages = get_channel_publication_messages(publication_id)

    for item in messages:
        if item["status"] == "deleted":
            continue
        try:
            result = bot.delete_message(
                chat_id=target,
                message_id=int(item["message_id"])
            )
            if result is not True:
                success = False
                if not update_channel_publication_message(
                    item["id"],
                    status="delete_failed",
                    error_message="API حذف پیام را تأیید نکرد."
                ):
                    logger.error(
                        "Could not save republication delete failure | message=%s",
                        item["id"]
                    )
            else:
                if not update_channel_publication_message(
                    item["id"],
                    status="deleted",
                    deleted_at=datetime.now().isoformat()
                ):
                    success = False
        except Exception as error:
            success = False
            update_channel_publication_message(
                item["id"],
                status="delete_failed",
                error_message=str(error)[:500]
            )

    # پیام نقطه در حالت عادی در جدول پیام‌های نوبت ثبت شده است؛
    # این بررسی از باقی ماندن نقطه در داده‌های قدیمی/ناقص جلوگیری می‌کند.
    point_is_listed = any(
        str(item["message_id"]) == str(point_id)
        for item in messages
    ) if point_id else True

    if point_id and not point_is_listed:
        try:
            point_deleted = bot.delete_message(
                chat_id=target,
                message_id=int(point_id)
            )
            if point_deleted is not True:
                success = False
        except Exception:
            success = False
            logger.exception(
                "Republication untracked point deletion failed | publication=%s",
                publication_id
            )

    if not success:
        return False

    if (
        point_id
        and publication["published_at"] is not None
        and admin_id
        and publication["views_count"] is None
        and not publication["view_request_sent_at"]
    ):
        prompt_result = bot.send_message(
            admin_id,
            "📊 ثبت تعداد سین انتشار مجدد\n\n"
            f"🆔 سفارش: #{record['order_id']}\n"
            f"🔁 نوبت انتشار: #{publication_id}",
            reply_markup={"inline_keyboard": [[{
                "text": "📊 ثبت سین",
                "callback_data": f"views:publication:{publication_id}"
            }]]}
        )
        if not prompt_result:
            return False
        if not update_channel_publication(
            publication_id,
            view_request_sent_at=datetime.now().isoformat()
        ):
            return False

    # فقط بعد از حذف کامل پیام‌ها و ارسال درخواست ثبت سین،
    # نوبت در دیتابیس حذف‌شده علامت‌گذاری می‌شود.
    if not update_channel_publication(
        publication_id,
        status="deleted",
        deleted_at=datetime.now().isoformat(),
        point_deleted_at=datetime.now().isoformat(),
        banner_deleted_at=datetime.now().isoformat()
    ):
        return False

    return True


def publish_republication(bot, chat_id, record):
    from database.database import (
        create_channel_publication,
        add_channel_publication_message,
        update_channel_publication,
        get_channel_publication_messages,
        update_channel_publication_message
    )

    order = get_order(record["order_id"])
    if not order or order["ad_type"] in ("night", "counting"):
        send_text(bot, chat_id, "⚠️ این نوع تبلیغ از مسیر انتشار مجدد پشتیبانی نمی‌کند.")
        return
    if order["status"] not in ("approved", "in_progress"):
        send_text(bot, chat_id, "❌ این سفارش آماده انتشار نیست.")
        return

    banner_id = order["main_channel_banner_message_id"]
    if not banner_id:
        send_text(bot, chat_id, "❌ بنر سفارش پیدا نشد.")
        return

    # شناسه مقصد با API بله تأیید و برای کانال‌های قدیمی ذخیره می‌شود.
    db = get_connection()
    try:
        channel = db.execute(
            "SELECT * FROM channels WHERE id = ? AND status = 'active'",
            (record["channel_id"],)
        ).fetchone()
    finally:
        db.close()

    if not channel:
        send_text(bot, chat_id, "❌ کانال فعال پیدا نشد.")
        return

    target_identity = resolve_channel_identity(
        bot,
        channel,
        use_snapshot=False
    )
    if not target_identity:
        send_text(bot, chat_id, "❌ هویت فعلی کانال از API بله قابل تأیید نیست.")
        return

    target = target_identity["send_target"]
    target_snapshot = target_identity["chat_id"]

    allowed, stats, reason = get_channel_capacity(channel)
    if not allowed:
        send_text(
            bot,
            chat_id,
            "❌ امکان انتشار مجدد وجود ندارد.\n\n"
            f"📢 کانال: {record['channel_title'] or target}\n"
            f"علت: {reason}"
        )
        return

    publication_id = create_channel_publication(record["id"], status="pending")
    if not publication_id:
        send_text(bot, chat_id, "❌ ایجاد نوبت انتشار ناموفق بود.")
        return

    if not update_channel_publication(
        publication_id,
        target_chat_id=target_snapshot
    ):
        send_text(bot, chat_id, "❌ ذخیره شناسه مقصد انتشار ناموفق بود.")
        return

    point_id = None
    banner_message_id = None
    published = False
    try:
        point_id = get_message_id(bot.send_message(target, "."))
        if not point_id:
            raise RuntimeError("شناسه پیام نقطه دریافت نشد.")

        point_record_id = add_channel_publication_message(
            publication_id, "point", point_id, sort_order=0
        )
        if not point_record_id:
            raise RuntimeError("ذخیره پیام نقطه در دیتابیس ناموفق بود.")

        if not update_channel_publication(
            publication_id, point_message_id=point_id
        ):
            raise RuntimeError("ذخیره شناسه نقطه انتشار ناموفق بود.")

        banner_message_id = get_message_id(
            bot.forward_message(target, MAIN_CHANNEL_ID, banner_id)
        )
        if not banner_message_id:
            raise RuntimeError("شناسه پیام بنر دریافت نشد.")

        banner_record_id = add_channel_publication_message(
            publication_id, "banner", banner_message_id, sort_order=1
        )
        if not banner_record_id:
            raise RuntimeError("ذخیره پیام بنر در دیتابیس ناموفق بود.")

        if not update_channel_publication(
            publication_id,
            status="published",
            published_at=datetime.now().isoformat()
        ):
            raise RuntimeError("ثبت وضعیت انتشار مجدد ناموفق بود.")

        published = True

    except Exception as error:
        logger.exception("Republication failed | publication=%s", publication_id)
        rollback_ok = True
        for message_id in (banner_message_id, point_id):
            if message_id:
                try:
                    deleted = bot.delete_message(target, message_id)
                    if deleted is not True:
                        rollback_ok = False
                except Exception:
                    rollback_ok = False

        if rollback_ok:
            for item in get_channel_publication_messages(publication_id):
                if not update_channel_publication_message(
                    item["id"],
                    status="deleted",
                    deleted_at=datetime.now().isoformat(),
                    error_message="انتشار ناقص بود و پیام پاک‌سازی شد."
                ):
                    rollback_ok = False

            if rollback_ok:
                rollback_ok = update_channel_publication(
                    publication_id,
                    status="deleted",
                    deleted_at=datetime.now().isoformat(),
                    point_deleted_at=datetime.now().isoformat(),
                    banner_deleted_at=datetime.now().isoformat(),
                    error_message=str(error)[:500]
                )
        else:
            update_channel_publication(
                publication_id,
                status="failed",
                error_message=str(error)[:500]
            )

        send_text(
            bot,
            chat_id,
            "❌ انتشار مجدد کامل نشد؛ وضعیت پیام‌های ارسال‌شده ثبت شد."
        )
        return

    # خطای ارسال پیام اطلاع‌رسانی نباید انتشار موفق را rollback کند.
    if published:
        try:
            send_text(
                bot,
                chat_id,
                "✅ تبلیغ با موفقیت دوباره در همین کانال منتشر شد.\n\n"
                f"📢 کانال: {record['channel_title'] or target}\n"
                f"🔁 نوبت انتشار: #{publication_id}"
            )
        except Exception:
            logger.exception(
                "Republication succeeded but admin notification failed | publication=%s",
                publication_id
            )


# ==========================================
# نمایش فهرست کانال‌ها برای انتشار
# ==========================================

def show_publish_channels(
    bot,
    chat_id,
    order_id
):

    order = get_order(order_id)

    if not order:

        send_text(
            bot,
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    # ==========================================
    # هدایت سفارش شمارشی به سیستم اختصاصی خودش
    # ==========================================

    if order["ad_type"] == "counting":

        from orders import counting

        counting.show_counting_channels(
            bot,
            chat_id,
            order_id
        )

        return

    # ==========================================
    # دریافت کانال‌های فعال
    # ==========================================

    channels = get_active_channels()

    if not channels:

        send_text(
            bot,
            chat_id,
            "❌ هیچ کانال فعالی برای انتشار وجود ندارد."
        )

        return

    running_total = 0

    text = (
        f"📡 انتخاب کانال برای تبلیغ #{order_id}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
    )

    # ==========================================
    # زمان‌بندی سفارش شبانه برای ادمین
    # ==========================================

    if order["ad_type"] == "night":

        from orders import night

        text += (
            night.get_admin_schedule_text(order_id)
            + "\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
        )

    buttons = []

    for channel in channels:

        channel_id = channel["id"]

        title = channel_display_name(channel)
        username = channel_display_name(channel)

        owner = (
            channel["owner_name"]
            or str(channel["owner_id"])
        )

        allowed, stats, reason = get_channel_capacity(
            channel
        )

        daily_limit = int(
            channel["daily_capacity"] or 0
        )

        weekly_limit = int(
            channel["weekly_capacity"] or 0
        )

        if stats["running"] > 0:
            running_total += 1

        daily_text = (
            f"{stats['daily']}/{daily_limit}"
            if daily_limit
            else f"{stats['daily']}/نامحدود"
        )

        weekly_text = (
            f"{stats['weekly']}/{weekly_limit}"
            if weekly_limit
            else f"{stats['weekly']}/نامحدود"
        )

        text += (
            f"\n📢 کانال: {title}\n"
            f"🔗 یوزرنیم کانال: {username}\n"
            f"👤 مالک: {owner}\n"
            f"👥 اعضا: {display(channel['members'])}\n"
            f"👁 بازدید روزانه: {display(channel['average_views'])}\n"
            f"📅 ظرفیت روزانه: {daily_text}\n"
            f"📆 ظرفیت هفتگی: {weekly_text}\n"
            f"🔄 تبلیغات در حال اجرا: {stats['running']}\n"
        )

        existing_publication = get_order_channel_for_republication(
            order_id,
            channel_id
        )

        if existing_publication and order["ad_type"] != "night":
            text += "🔁 این تبلیغ قبلاً در این کانال منتشر شده است.\n"
            buttons.append([
                button(
                    f"🔁 {title[:30]}",
                    f"adpanel:repub:{order_id}:{channel_id}"
                )
            ])

        elif allowed:

            text += "🟢 وضعیت: آماده انتشار\n"

            buttons.append([
                button(
                    f"📢 {title[:30]}",
                    f"adpanel:send:{order_id}:{channel_id}"
                )
            ])

        else:

            text += (
                f"🔴 وضعیت: {reason}\n"
            )

        text += (
            "━━━━━━━━━━━━━━━━━━\n"
        )

    text += (
        "\n📊 آمار کلی کانال‌ها\n"
        "\n"
        f"📡 تعداد کل کانال‌ها: {len(channels)}\n"
        f"🔄 کانال‌های دارای تبلیغ در حال اجرا: {running_total}\n"
    )

    buttons.append([
        button(
            "🚀 ارسال به تمام کانال‌ها",
            f"adpanel:all:{order_id}"
        )
    ])

    buttons.append([
        button(
            "🔙 بازگشت",
            f"adpanel:order:{order_id}"
        )
    ])

    send_text(
        bot,
        chat_id,
        text,
        buttons
    )


# ==========================================
# ارسال تبلیغ به یک کانال
# ==========================================

def send_to_channel(
    bot,
    chat_id,
    order_id,
    channel_id
):

    order = get_order(order_id)

    if not order:

        send_text(
            bot,
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    db = get_connection()

    try:

        channel = db.execute(
            """
            SELECT *
            FROM channels

            WHERE id = ?
            AND status = 'active'

            """,
            (channel_id,)
        ).fetchone()

    finally:
        db.close()

    if not channel:

        send_text(
            bot,
            chat_id,
            "❌ این کانال فعال نیست یا پیدا نشد."
        )

        return

    title = channel_display_name(channel)
    target = channel_display_name(channel)

    # ==========================================
    # انتشار اختصاصی تبلیغ شبانه
    # ==========================================

    if order["ad_type"] == "night":

        from orders import night

        allowed, stats, reason = get_channel_capacity(
            channel
        )

        if not allowed:

            send_text(
                bot,
                chat_id,
                "❌ انتشار انجام نشد.\n\n"
                f"📢 کانال: {title}\n"
                f"علت: {reason}"
            )

            show_publish_channels(
                bot,
                chat_id,
                order_id
            )

            return

        # night.py با دیکشنری کار می‌کند.
        # sqlite3.Row را به dict تبدیل می‌کنیم.

        success, message = night.publish_to_channel(
            bot,
            order_id,
            dict(channel)
        )

        if success:

            send_text(
                bot,
                chat_id,
                "✅ تبلیغ شبانه با موفقیت منتشر شد.\n\n"
                f"📢 کانال: {title}\n"
                f"🔗 یوزرنیم کانال: {target}\n\n"
                "🕘 حذف تبلیغ طبق زمان‌بندی ساعت ۹ صبح انجام می‌شود."
            )

        else:

            send_text(
                bot,
                chat_id,
                "❌ انتشار تبلیغ شبانه انجام نشد.\n\n"
                f"📢 کانال: {title}\n"
                f"🔗 یوزرنیم کانال: {target}\n"
                f"علت: {message}"
            )

        show_publish_channels(
            bot,
            chat_id,
            order_id
        )

        return

    # ==========================================
    # انتشار تبلیغات عادی
    # ==========================================

    success, message = forward_banner(
        bot,
        order_id,
        channel
    )

    if success:

        send_text(
            bot,
            chat_id,
            "✅ پیام نقطه و بنر با موفقیت منتشر شدند.\n\n"
            f"📢 کانال: {title}\n"
            f"🔗 آیدی کانال: {target}"
        )

    else:

        send_text(
            bot,
            chat_id,
            "❌ انتشار انجام نشد.\n\n"
            f"📢 کانال: {title}\n"
            f"🔗 یوزرنیم کانال: {target}\n"
            f"علت: {message}"
        )

    show_publish_channels(
        bot,
        chat_id,
        order_id
    )


# ==========================================
# ارسال تبلیغ به تمام کانال‌ها
# ==========================================

def send_to_all_channels(
    bot,
    chat_id,
    order_id
):

    order = get_order(order_id)

    if not order:

        send_text(
            bot,
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    # ==========================================
    # انتشار اختصاصی تبلیغ شبانه
    # ==========================================

    if order["ad_type"] == "night":

        from orders import night

        channels = get_active_channels()

        if not channels:

            send_text(
                bot,
                chat_id,
                "❌ هیچ کانال فعالی برای انتشار وجود ندارد."
            )

            return

        send_text(
            bot,
            chat_id,
            "⏳ انتشار تبلیغ شبانه در کانال‌های فعال شروع شد..."
        )

        success_count = 0
        failed_count = 0
        skipped_count = 0

        details = []

        for channel in channels:

            title = channel_display_name(channel)

            # بررسی ظرفیت کانال

            allowed, stats, reason = get_channel_capacity(
                channel
            )

            if not allowed:

                skipped_count += 1

                details.append(
                    f"⏭️ {title}: {reason}"
                )

                continue

            # تبدیل sqlite3.Row به dict

            success, message = night.publish_to_channel(
                bot,
                order_id,
                dict(channel)
            )

            if success:

                success_count += 1

                details.append(
                    f"✅ {title}"
                )

            else:

                # انتشار قبلی نباید خطای واقعی محسوب شود.

                if (
                    "قبلاً" in message
                    or "نقطه ثبت شده" in message
                    or "ظرفیت" in message
                ):

                    skipped_count += 1

                    details.append(
                        f"⏭️ {title}: {message}"
                    )

                else:

                    failed_count += 1

                    details.append(
                        f"❌ {title}: {message}"
                    )

        result = {
            "success": success_count,
            "failed": failed_count,
            "skipped": skipped_count,
            "details": details
        }

        show_publish_report(
            bot,
            chat_id,
            order_id,
            result
        )

        return

    # ==========================================
    # انتشار تبلیغات عادی
    # ==========================================

    send_text(
        bot,
        chat_id,
        "⏳ ارسال نقطه و بنر به کانال‌های فعال شروع شد..."
    )

    result = forward_to_all(
        bot,
        order_id
    )

    show_publish_report(
        bot,
        chat_id,
        order_id,
        result
    )


# ==========================================
# حذف دستی تبلیغ از تمام کانال‌ها
# ==========================================

def delete_order_manually(
    bot,
    chat_id,
    order_id
):

    from advertising import cleanup

    order = get_order(order_id)

    if not order:

        send_text(
            bot,
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    if order["status"] == "completed":

        send_text(
            bot,
            chat_id,
            "✅ این سفارش قبلاً تکمیل شده است."
        )

        return

    send_text(
        bot,
        chat_id,
        f"⏳ در حال حذف تبلیغ سفارش #{order_id} از کانال‌ها..."
    )

    result = cleanup.delete_order_ads(
        bot,
        order_id,
        force=True
    )

    if not isinstance(result, dict):

        send_text(
            bot,
            chat_id,
            "❌ پاسخ سیستم حذف معتبر نیست."
        )

        return

    deleted = result.get("deleted", 0)
    failed = result.get("failed", 0)
    already_deleted = result.get("already_deleted", 0)
    completed = result.get("completed", False)

    text = (
        f"🗑 گزارش حذف تبلیغ #{order_id}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"✅ حذف موفق: {deleted}\n"
        f"♻️ قبلاً حذف‌شده: {already_deleted}\n"
        f"❌ حذف ناموفق: {failed}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
    )

    if completed:

        text += (
            "\n✅ تمام تبلیغات منتشرشده حذف شدند و سفارش تکمیل شد."
        )

    elif failed:

        text += (
            "\n⚠️ تعدادی از پیام‌ها حذف نشدند. "
            "می‌توانی دوباره عملیات حذف را اجرا کنی."
        )

    else:

        text += (
            "\n⚠️ هنوز پیام منتشرشده‌ای برای حذف ثبت نشده است."
        )

    # نمایش علت واقعی خطاهای ثبت‌شده برای هر کانال
    if failed:

        error_report = get_delete_error_report(
            order_id,
            order["ad_type"]
        )

        if error_report:

            text += "\n\n━━━━━━━━━━━━━━━━━━\n"
            text += "📋 جزئیات خطاهای حذف:\n"

            for channel_name, errors in error_report[:25]:

                text += f"\n📢 کانال: {channel_name}\n"

                for error_text in errors[:10]:

                    text += f"❌ {error_text}\n"

            if len(error_report) > 25:
                text += "\nسایر کانال‌ها در این گزارش نمایش داده نشدند."

        else:

            text += (
                "\n\n⚠️ جزئیات خطا در دیتابیس ثبت نشده است."
            )

    buttons = [

        [
            button(
                "🔄 تلاش مجدد برای حذف",
                f"adpanel:delete:{order_id}"
            )
        ],

        [
            button(
                "📋 مشاهده سفارش",
                f"adpanel:order:{order_id}"
            )
        ],

        [
            button(
                "🏠 پنل اصلی",
                "adpanel:home"
            )
        ]

    ]

    if order["status"] == "in_progress" and not completed:

        buttons.insert(
            1,
            [
                button(
                    "✅ تکمیل سفارش",
                    f"adpanel:complete:{order_id}"
                )
            ]
        )

    send_text(
        bot,
        chat_id,
        text,
        buttons
    )


# ==========================================
# نمایش پنل اصلی
# ==========================================

def show_panel(bot, chat_id):

    db = get_connection()

    try:

        pending = db.execute(
            """
            SELECT COUNT(*)
            FROM orders
            WHERE status = 'approved'
            """
        ).fetchone()[0]

        running = db.execute(
            """
            SELECT COUNT(*)
            FROM orders
            WHERE status = 'in_progress'
            """
        ).fetchone()[0]

        completed = db.execute(
            """
            SELECT COUNT(*)
            FROM orders
            WHERE status = 'completed'
            """
        ).fetchone()[0]

        active_channels = db.execute(
            """
            SELECT COUNT(*)
            FROM channels
            WHERE status = 'active'
            """
        ).fetchone()[0]

    finally:
        db.close()

    text = (
        "📢 پنل مدیریت تبلیغات گسترده‌چی\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📋 تبلیغات انجام‌نشده: {pending}\n"
        f"🔄 تبلیغات در حال اجرا: {running}\n"
        f"✅ تبلیغات تکمیل‌شده: {completed}\n"
        "\n"
        f"📡 کانال‌های فعال: {active_channels}\n"
        "\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "بخش موردنظر را انتخاب کن:"
    )

    buttons = [

        [
            button(
                "📋 تبلیغات انجام‌نشده",
                "adpanel:pending:0"
            )
        ],

        [
            button(
                "🔄 تبلیغات در حال اجرا",
                "adpanel:running:0"
            )
        ],

        [
            button(
                "✅ تبلیغات انجام‌شده",
                "adpanel:completed:0"
            )
        ],

        [
            button(
                "🔙 بازگشت به پنل مدیریت",
                "admin:panel"
            )
        ]

    ]

    send_text(
        bot,
        chat_id,
        text,
        buttons
    )


# ==========================================
# نمایش تبلیغات در حال اجرا
# ==========================================

def show_running_orders(
    bot,
    chat_id,
    page=0
):

    page = max(0, int(page))

    db = get_connection()

    try:

        total = db.execute(
            """
            SELECT COUNT(*)
            FROM orders
            WHERE status = 'in_progress'
            """
        ).fetchone()[0]

        orders = db.execute(
            """
            SELECT
                orders.id,
                orders.customer_id,
                orders.service_type,
                orders.total_price,
                orders.created_at,
                users.first_name

            FROM orders

            LEFT JOIN users
                ON users.user_id = orders.customer_id

            WHERE orders.status = 'in_progress'

            ORDER BY orders.id DESC

            LIMIT ? OFFSET ?

            """,
            (
                PAGE_SIZE,
                page * PAGE_SIZE
            )
        ).fetchall()

    finally:
        db.close()

    text = (
        "🔄 تبلیغات در حال اجرا\n"
        "\n"
        f"تعداد کل: {total}\n"
        "━━━━━━━━━━━━━━━━━━\n"
    )

    buttons = []

    for order in orders:

        name = (
            order["first_name"]
            or "کاربر"
        )

        text += (
            f"\n🆔 سفارش #{order['id']}\n"
            f"👤 مشتری: {name}\n"
            f"📌 سرویس: {display(order['service_type'])}\n"
            f"💰 مبلغ: {money(order['total_price'])}\n"
            "━━━━━━━━━━━━━━━━━━\n"
        )

        buttons.append([
            button(
                f"مشاهده سفارش #{order['id']}",
                f"adpanel:order:{order['id']}"
            )
        ])

    if not orders:

        text += "\nتبلیغی در حال اجرا نیست."

    navigation = []

    if page > 0:

        navigation.append(
            button(
                "⬅️ قبلی",
                f"adpanel:running:{page - 1}"
            )
        )

    if (page + 1) * PAGE_SIZE < total:

        navigation.append(
            button(
                "➡️ بعدی",
                f"adpanel:running:{page + 1}"
            )
        )

    if navigation:
        buttons.append(navigation)

    buttons.append([
        button(
            "🔙 بازگشت",
            "adpanel:home"
        )
    ])

    send_text(
        bot,
        chat_id,
        text,
        buttons
    )


# ==========================================
# نمایش کانال‌های همکار
# ==========================================

def show_channels(bot, chat_id, back_callback="adpanel:home"):

    channels = get_active_channels()

    text = (
        "📡 کانال‌های همکار گسترده‌چی\n"
        "\n"
        f"تعداد کانال‌های فعال: {len(channels)}\n"
        "━━━━━━━━━━━━━━━━━━\n"
    )

    for channel in channels:

        title = channel_display_name(channel)

        text += (
            f"\n📢 {title}\n"
            f"🔗 شناسه کانال: {channel_display_name(channel)}\n"
            f"👥 اعضا: {display(channel['members'])}\n"
            f"👁 بازدید: {display(channel['average_views'])}\n"
            "━━━━━━━━━━━━━━━━━━\n"
        )

    send_text(
        bot,
        chat_id,
        text,
        [
            [
                button(
                    "🔙 بازگشت",
                    back_callback
                )
            ]
        ]
    )


# ==========================================
# مدیریت Callbackهای پنل
# ==========================================

def handle_callback(bot, callback):

    user_id = get_callback_user_id(callback)

    chat_id = get_callback_chat_id(callback)

    data = get_callback_data(callback)

    if not is_admin(user_id):

        answer_callback(
            bot,
            callback,
            "⛔ دسترسی ندارید."
        )

        return

    if not chat_id or not data:

        answer_callback(
            bot,
            callback
        )

        return

    answer_callback(
        bot,
        callback
    )

    try:

        parts = data.split(":")

        # صفحه اصلی

        if data == "adpanel:home":

            show_panel(
                bot,
                chat_id
            )

            return

        # تبلیغات انجام‌نشده

        if len(parts) == 3 and parts[1] == "pending":

            page = max(0, int(parts[2]))

            show_pending_orders(
                bot,
                chat_id,
                page
            )

            return

        # تبلیغات در حال اجرا

        if len(parts) == 3 and parts[1] == "running":

            page = max(0, int(parts[2]))

            show_running_orders(
                bot,
                chat_id,
                page
            )

            return

        # تبلیغات تکمیل‌شده

        if len(parts) == 3 and parts[1] == "completed":

            page = max(0, int(parts[2]))

            show_completed_orders(
                bot,
                chat_id,
                page
            )

            return

        # جزئیات سفارش تکمیل‌شده

        if len(parts) == 4 and parts[1] == "completed_order":

            order_id = int(parts[2])
            page = max(0, int(parts[3]))

            show_completed_order(
                bot,
                chat_id,
                order_id,
                page
            )

            return

        # حذف دستی تبلیغ

        if len(parts) == 3 and parts[1] == "delete":

            order_id = int(parts[2])

            delete_order_manually(
                bot,
                chat_id,
                order_id
            )

            return

        # تکمیل دستی سفارش در حال اجرا

        if len(parts) == 3 and parts[1] == "complete":

            order_id = int(parts[2])

            from advertising import cleanup

            result = cleanup.complete_order_manually(
                bot,
                order_id
            )

            if result == "completed":

                send_text(
                    bot,
                    chat_id,
                    f"✅ سفارش #{order_id} با موفقیت تکمیل شد."
                )

            elif result == "already_completed":

                send_text(
                    bot,
                    chat_id,
                    "✅ این سفارش قبلاً تکمیل شده است."
                )

            elif result == "not_found":

                send_text(
                    bot,
                    chat_id,
                    "❌ سفارش پیدا نشد."
                )

            elif result == "invalid_status":

                send_text(
                    bot,
                    chat_id,
                    "⚠️ فقط سفارش در حال اجرا قابل تکمیل دستی است."
                )

            else:

                send_text(
                    bot,
                    chat_id,
                    "❌ تکمیل سفارش ناموفق بود."
                )

            return

        # مشاهده سفارش

        if len(parts) == 3 and parts[1] == "order":

            order_id = int(parts[2])

            show_order(
                bot,
                chat_id,
                order_id
            )

            return
            
        if len(parts) == 3 and parts[1] == "change_banner":

            order_id = int(parts[2])

            from advertising import banner_editor

            banner_editor.start_change(
                bot,
                callback,
                order_id
            )

            return   

        if len(parts) == 4 and parts[1] == "repub":
            show_republication_options(
                bot, chat_id, int(parts[2]), int(parts[3])
            )
            return

        if len(parts) == 3 and parts[1] == "repub_delete":
            record_id = int(parts[2])
            record = get_order_channel_by_id(record_id)
            order = get_order(record["order_id"]) if record else None
            if order and order["ad_type"] in ("night", "counting"):
                send_text(bot, chat_id, "⚠️ این نوع تبلیغ از مسیر انتشار مجدد پشتیبانی نمی‌کند.")
                return
            if not record:
                send_text(bot, chat_id, "❌ اطلاعات انتشار پیدا نشد.")
                return

            if record["status"] != "deleted":
                from advertising import cleanup
                original = next(
                    (item for item in cleanup.get_order_channels(record["order_id"])
                     if item["id"] == record_id),
                    None
                )
                # حذف همچنان با منطق فعلی انجام می‌شود؛
                # اگر پیام قبلاً خارج از ربات حذف شده باشد، شکست API
                # نباید مانع نمایش تأیید انتشار مجدد شود.
                if original:
                    cleanup.delete_channel_message(
                        bot, original, force=True
                    )
            else:
                from database.database import get_active_channel_publications
                while get_active_channel_publications(record_id):
                    if not delete_latest_republication(bot, record):
                        send_text(
                            bot,
                            chat_id,
                            "❌ حذف نوبت انتشار مجدد کامل نشد."
                        )
                        return

            send_text(
                bot,
                chat_id,
                "این تبلیغ قبلاً منتشر شده و از این کانال حذف شده است. "
                "آیا از انتشار مجدد آن مطمئن هستید؟",
                [[
                    button("✅ بله، منتشر کن", f"adpanel:repub_confirm:{record_id}"),
                    button("❌ خیر", f"adpanel:repub_cancel:{record_id}")
                ]]
            )
            return

        if len(parts) == 3 and parts[1] == "repub_ask":
            record = get_order_channel_by_id(int(parts[2]))
            if not record:
                send_text(bot, chat_id, "❌ اطلاعات کانال پیدا نشد.")
                return
            send_text(
                bot,
                chat_id,
                "این تبلیغ قبلاً در این کانال منتشر شده و اکنون حذف شده است. "
                "آیا از انتشار مجدد آن مطمئن هستید؟",
                [[
                    button("✅ بله، منتشر کن", f"adpanel:repub_confirm:{record['id']}"),
                    button("❌ خیر", f"adpanel:repub_cancel:{record['id']}")
                ]]
            )
            return

        if len(parts) == 3 and parts[1] == "repub_confirm":
            record = get_order_channel_by_id(int(parts[2]))
            if not record:
                send_text(bot, chat_id, "❌ اطلاعات کانال پیدا نشد.")
                return
            # تأیید صریح مدیر یعنی انتشار اصلی از کانال حذف شده است؛
            # فقط وجود نوبت انتشار مجدد فعال باید مانع انتشار جدید شود.
            from database.database import get_active_channel_publications
            if get_active_channel_publications(record["id"]):
                send_text(
                    bot, chat_id,
                    "⚠️ ابتدا تبلیغ را از این کانال حذف کنید."
                )
                return
            publish_republication(bot, chat_id, record)
            return

        if len(parts) == 3 and parts[1] == "repub_cancel":
            record = get_order_channel_by_id(int(parts[2]))
            if record:
                show_republication_options(
                    bot, chat_id, record["order_id"], record["channel_id"]
                )
            return

        # نمایش کانال‌ها برای انتشار

        if len(parts) == 3 and parts[1] == "publish":

            order_id = int(parts[2])

            show_publish_channels(
                bot,
                chat_id,
                order_id
            )

            return

        # ==========================================
        # انتشار در یک کانال
        # سفارش شمارشی به فایل counting هدایت می‌شود
        # ==========================================

        if len(parts) == 4 and parts[1] == "send":

            order_id = int(parts[2])

            channel_id = int(parts[3])

            order = get_order(order_id)

            if order and order["ad_type"] == "counting":

                from orders import counting

                counting.select_counting_channel(
                    bot,
                    chat_id,
                    order_id,
                    channel_id
                )

                return

            send_to_channel(
                bot,
                chat_id,
                order_id,
                channel_id
            )

            return

        # ==========================================
        # انتشار در تمام کانال‌ها
        # سفارش شمارشی به فایل counting هدایت می‌شود
        # ==========================================

        if len(parts) == 3 and parts[1] == "all":

            order_id = int(parts[2])

            order = get_order(order_id)

            if order and order["ad_type"] == "counting":

                from orders import counting

                counting.select_all_counting_channels(
                    bot,
                    chat_id,
                    order_id
                )

                return

            send_to_all_channels(
                bot,
                chat_id,
                order_id
            )

            return

        # نمایش کانال‌های همکار

        if data == "adpanel:channels":

            show_channels(
                bot,
                chat_id
            )

            return

    except Exception as error:

        logger.exception(
            "Advertising panel callback error"
        )

        send_text(
            bot,
            chat_id,
            "❌ هنگام اجرای عملیات خطایی رخ داد.\n\n"
            f"جزئیات: {str(error)[:300]}"
        )


# ==========================================
# پایان پنل مدیریت تبلیغات
# ==========================================