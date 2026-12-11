
# =============================================
# سیستم ریپلای تبلیغات
# گسترده‌چی
# ارسال ریپلای متنی به بنر منتشرشده در کانال‌ها
# =============================================

import logging

from database.database import connect
from config import ADMIN_IDS


logger = logging.getLogger("GostardeChi.Replies")


# =============================================
# وضعیت موقت مدیران
# =============================================

REPLY_STATES = {}


def state_key(admin_id):
    return str(admin_id)


# =============================================
# ابزارهای عمومی
# =============================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    try:
        return obj[key]

    except Exception:
        return getattr(obj, key, default)


def is_admin(user_id):

    try:
        return int(user_id) in [
            int(admin_id)
            for admin_id in ADMIN_IDS
        ]

    except Exception:
        return False


def get_callback_data(callback):
    return get_value(callback, "data", "")


def get_callback_user_id(callback):

    user = get_value(callback, "from", {})

    return get_value(user, "id")


def get_callback_chat_id(callback):

    message = get_value(callback, "message", {})
    chat = get_value(message, "chat", {})

    return get_value(chat, "id")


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

    return None


def get_error_text(error):

    if not error:
        return "خطای نامشخص"

    description = get_value(error, "description")

    if description:
        return str(description)

    return str(error)


# =============================================
# ابزارهای کیبورد
# =============================================

def make_button(text, callback_data):

    return {
        "text": text,
        "callback_data": callback_data
    }


def make_keyboard(buttons):

    return {
        "inline_keyboard": buttons
    }


# =============================================
# پاسخ به دکمه
# =============================================

def answer_callback(
    bot,
    callback,
    text=None,
    show_alert=False
):

    try:

        callback_id = get_value(
            callback,
            "id"
        )

        if not callback_id:
            return

        bot.answer_callback_query(
            callback_id,
            text or "",
            show_alert
        )

    except Exception:

        logger.exception(
            "Reply callback answer failed."
        )


# =============================================
# ارسال پیام به مدیر
# =============================================

def send_text(
    bot,
    chat_id,
    text,
    buttons=None
):

    if chat_id is None:
        return None

    try:

        if buttons:

            return bot.send_message(
                chat_id,
                text,
                reply_markup=make_keyboard(buttons)
            )

        return bot.send_message(
            chat_id,
            text
        )

    except Exception:

        logger.exception(
            "Reply system admin message failed."
        )

        return None


# =============================================
# دریافت ستون‌های جدول
# =============================================

def get_table_columns(db, table_name):

    try:

        rows = db.execute(
            f"PRAGMA table_info({table_name})"
        ).fetchall()

        return {
            row["name"]
            for row in rows
        }

    except Exception:

        logger.exception(
            "Getting table columns failed | table=%s",
            table_name
        )

        return set()


# =============================================
# ساخت جدول ریپلای‌ها
# =============================================

def ensure_tables():

    db = connect()

    try:

        db.execute("""
            CREATE TABLE IF NOT EXISTS ad_replies (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                order_channel_id INTEGER NOT NULL UNIQUE,

                order_id INTEGER NOT NULL,

                channel_id INTEGER NOT NULL,

                reply_message_id TEXT,

                reply_text TEXT NOT NULL,

                status TEXT DEFAULT 'published',

                error_message TEXT,

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                deleted_at TEXT

            )
        """)

        # =====================================
        # بررسی ستون‌های موردنیاز
        # =====================================

        columns = get_table_columns(
            db,
            "ad_replies"
        )

        required_columns = {

            "order_id": "INTEGER",

            "channel_id": "INTEGER",

            "reply_message_id": "TEXT",

            "reply_text": "TEXT",

            "status": "TEXT DEFAULT 'published'",

            "error_message": "TEXT",

            "created_at": "TEXT",

            "deleted_at": "TEXT"

        }

        for column, column_type in required_columns.items():

            if column not in columns:

                db.execute(
                    f"""
                    ALTER TABLE ad_replies
                    ADD COLUMN {column} {column_type}
                    """
                )

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_ad_replies_order

            ON ad_replies(order_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_ad_replies_status

            ON ad_replies(status)
        """)

        db.commit()

    except Exception:

        db.rollback()

        logger.exception(
            "Creating ad_replies table failed."
        )

        raise

    finally:
        db.close()


# =============================================
# دریافت سفارش
# =============================================

def get_order(order_id):

    db = connect()

    try:

        return db.execute(
            """
            SELECT *
            FROM orders
            WHERE id = ?
            """,
            (order_id,)
        ).fetchone()

    finally:
        db.close()


# =============================================
# دریافت کانال‌های منتشرشده سفارش
# سازگار با ستون‌های مختلف جدول channels
# =============================================

def get_published_channels(order_id):

    ensure_tables()

    db = connect()

    try:

        channel_columns = get_table_columns(
            db,
            "channels"
        )

        # =====================================
        # تشخیص شناسه واقعی کانال
        # =====================================

        target_column = None

        for column in (
            "telegram_chat_id",
            "channel_id",
            "chat_id"
        ):

            if column in channel_columns:

                target_column = column
                break

        # =====================================
        # تشخیص عنوان کانال
        # =====================================

        title_column = None

        for column in (
            "title",
            "name",
            "channel_name"
        ):

            if column in channel_columns:

                title_column = column
                break

        # =====================================
        # تشخیص لینک یا آیدی کانال
        # =====================================

        username_column = None

        for column in (
            "username",
            "channel_link",
            "channel_username"
        ):

            if column in channel_columns:

                username_column = column
                break

        if not target_column:

            raise Exception(
                "ستون شناسه واقعی کانال در جدول channels پیدا نشد."
            )

        if (
            "channel_id" in channel_columns
            and "telegram_chat_id" in channel_columns
        ):
            target_expression = (
                "COALESCE(oc.target_chat_id, c.channel_id, c.telegram_chat_id)"
            )
        else:
            target_expression = (
                f"COALESCE(oc.target_chat_id, c.{target_column})"
            )

        title_expression = (
            f"c.{title_column}"
            if title_column
            else "NULL"
        )

        if (
            "username" in channel_columns
            and "channel_link" in channel_columns
        ):
            username_expression = "COALESCE(c.username, c.channel_link)"
        else:
            username_expression = (
                f"c.{username_column}"
                if username_column
                else "NULL"
            )

        query = f"""
            SELECT

                oc.id AS order_channel_id,

                oc.order_id,

                oc.channel_id,

                oc.message_id,

                oc.status AS publish_status,

                {target_expression} AS telegram_channel_id,

                {title_expression} AS channel_title,

                {username_expression} AS channel_username,

                ar.reply_message_id,

                ar.status AS reply_status

            FROM order_channels oc

            INNER JOIN channels c
                ON c.id = oc.channel_id

            LEFT JOIN ad_replies ar
                ON ar.order_channel_id = oc.id

            WHERE oc.order_id = ?

            AND oc.status = 'published'

            AND oc.message_id IS NOT NULL

            AND oc.message_id != ''

            ORDER BY oc.id ASC
        """

        return db.execute(
            query,
            (order_id,)
        ).fetchall()

    except Exception:

        logger.exception(
            "Getting published channels failed | order=%s",
            order_id
        )

        raise

    finally:
        db.close()


# =============================================
# ذخیره نتیجه ارسال ریپلای
# =============================================

def save_reply_result(
    order_channel_id,
    order_id,
    channel_id,
    reply_message_id,
    reply_text
):

    ensure_tables()

    db = connect()

    try:

        db.execute(
            """
            INSERT INTO ad_replies (

                order_channel_id,
                order_id,
                channel_id,
                reply_message_id,
                reply_text,
                status,
                error_message,
                created_at,
                deleted_at

            )

            VALUES (?, ?, ?, ?, ?, 'published', NULL, CURRENT_TIMESTAMP, NULL)

            ON CONFLICT(order_channel_id)

            DO UPDATE SET

                order_id = excluded.order_id,

                channel_id = excluded.channel_id,

                reply_message_id = excluded.reply_message_id,

                reply_text = excluded.reply_text,

                status = 'published',

                error_message = NULL,

                created_at = CURRENT_TIMESTAMP,

                deleted_at = NULL

            """,
            (
                order_channel_id,
                order_id,
                channel_id,
                str(reply_message_id),
                reply_text
            )
        )

        db.commit()

        return True

    except Exception:

        db.rollback()

        logger.exception(
            "Saving reply result failed | order_channel=%s",
            order_channel_id
        )

        return False

    finally:
        db.close()


# =============================================
# دریافت ریپلای ذخیره‌شده
# =============================================

def get_reply(order_channel_id):

    ensure_tables()

    db = connect()

    try:

        return db.execute(
            """
            SELECT *
            FROM ad_replies
            WHERE order_channel_id = ?
            LIMIT 1
            """,
            (order_channel_id,)
        ).fetchone()

    finally:
        db.close()


# =============================================
# ثبت خطای ارسال ریپلای
# =============================================

def save_reply_error(
    order_channel_id,
    order_id,
    channel_id,
    reply_text,
    error_message
):

    ensure_tables()

    db = connect()

    try:

        db.execute(
            """
            INSERT INTO ad_replies (

                order_channel_id,
                order_id,
                channel_id,
                reply_message_id,
                reply_text,
                status,
                error_message,
                created_at

            )

            VALUES (?, ?, ?, NULL, ?, 'failed', ?, CURRENT_TIMESTAMP)

            ON CONFLICT(order_channel_id)

            DO UPDATE SET

                reply_message_id = NULL,

                reply_text = excluded.reply_text,

                status = 'failed',

                error_message = excluded.error_message,

                created_at = CURRENT_TIMESTAMP

            """,
            (
                order_channel_id,
                order_id,
                channel_id,
                reply_text,
                str(error_message)
            )
        )

        db.commit()

        return True

    except Exception:

        db.rollback()

        logger.exception(
            "Saving reply error failed."
        )

        return False

    finally:
        db.close()


# =============================================
# ارسال ریپلای به یک کانال
# =============================================

def send_reply_to_channel(
    bot,
    order_id,
    channel,
    reply_text
):

    order_channel_id = channel["order_channel_id"]

    channel_id = channel["channel_id"]

    target_channel = channel["telegram_channel_id"]

    banner_message_id = channel["message_id"]

    if not reply_text:

        return {
            "success": False,
            "reason": "متن ریپلای مشخص نشده است."
        }

    if not target_channel:

        return {
            "success": False,
            "reason": "شناسه کانال مقصد موجود نیست."
        }

    if not banner_message_id:

        return {
            "success": False,
            "reason": "شناسه پیام اصلی بنر موجود نیست."
        }

    # =========================================
    # جلوگیری از ارسال ریپلای تکراری
    # =========================================

    old_reply = get_reply(order_channel_id)

    if (
        old_reply
        and old_reply["status"] == "published"
        and old_reply["reply_message_id"]
    ):

        return {
            "success": False,
            "skipped": True,
            "reason": "برای این کانال قبلاً ریپلای ارسال شده است."
        }

    # =========================================
    # ارسال ریپلای به پیام اصلی بنر
    # =========================================

    try:

        payload = {

            "chat_id": target_channel,

            "text": reply_text,

            "reply_to_message_id": int(
                banner_message_id
            )

        }

        result, error = bot.request_with_error(
            "sendMessage",
            payload
        )

        if error:

            error_reason = get_error_text(error)

            save_reply_error(
                order_channel_id,
                order_id,
                channel_id,
                reply_text,
                error_reason
            )

            logger.error(
                "Reply sending failed | order=%s | channel=%s | error=%s",
                order_id,
                target_channel,
                error_reason
            )

            return {
                "success": False,
                "reason": error_reason
            }

        reply_message_id = get_message_id(result)

        if not reply_message_id:

            error_reason = (
                "شناسه پیام ریپلای از API دریافت نشد."
            )

            save_reply_error(
                order_channel_id,
                order_id,
                channel_id,
                reply_text,
                error_reason
            )

            return {
                "success": False,
                "reason": error_reason
            }

        # =====================================
        # ذخیره شناسه پیام ریپلای
        # =====================================

        saved = save_reply_result(
            order_channel_id,
            order_id,
            channel_id,
            reply_message_id,
            reply_text
        )

        if not saved:

            logger.error(
                "Reply sent but saving message id failed | order=%s | channel=%s",
                order_id,
                target_channel
            )

            return {
                "success": False,
                "reason": (
                    "ریپلای ارسال شد اما ذخیره شناسه آن در دیتابیس ناموفق بود."
                )
            }

        logger.info(
            "Reply published | order=%s | channel=%s | message=%s",
            order_id,
            target_channel,
            reply_message_id
        )

        return {
            "success": True,
            "message_id": reply_message_id
        }

    except Exception as error:

        logger.exception(
            "Unexpected reply sending error | order=%s | channel=%s",
            order_id,
            target_channel
        )

        return {
            "success": False,
            "reason": str(error)
        }


# =============================================
# شروع ارسال ریپلای
# =============================================

def start_reply(
    bot,
    chat_id,
    admin_id,
    order_id
):

    if not is_admin(admin_id):

        send_text(
            bot,
            chat_id,
            "⛔ شما اجازه ارسال ریپلای را ندارید."
        )

        return

    try:

        order = get_order(order_id)

    except Exception:

        logger.exception(
            "Getting order failed | order=%s",
            order_id
        )

        send_text(
            bot,
            chat_id,
            "❌ هنگام دریافت اطلاعات سفارش خطایی رخ داد."
        )

        return

    if not order:

        send_text(
            bot,
            chat_id,
            "❌ سفارش موردنظر پیدا نشد."
        )

        return

    if order["status"] not in (
        "approved",
        "in_progress"
    ):

        send_text(
            bot,
            chat_id,
            "⚠️ فقط سفارش‌های انجام‌نشده و در حال اجرا قابل ریپلای هستند."
        )

        return

    try:

        channels = get_published_channels(order_id)

    except Exception:

        logger.exception(
            "Getting reply channels failed | order=%s",
            order_id
        )

        send_text(
            bot,
            chat_id,
            "❌ هنگام دریافت کانال‌های سفارش خطایی رخ داد. جزئیات در گزارش ربات ثبت شد."
        )

        return

    if not channels:

        send_text(
            bot,
            chat_id,
            "❌ هنوز بنر این سفارش در هیچ کانالی منتشر نشده است."
        )

        return

    REPLY_STATES[state_key(admin_id)] = {

        "step": "waiting_text",

        "order_id": order_id,

        "text": None

    }

    send_text(
        bot,
        chat_id,

        (
            f"💬 ارسال ریپلای برای سفارش #{order_id}\n\n"
            "متن ریپلای را ارسال کنید.\n\n"
            "⚠️ فقط پیام متنی قابل قبول است.\n"
            "عکس، فایل، ویدیو و سایر رسانه‌ها پذیرفته نمی‌شوند.\n\n"
            "برای لغو، دکمه زیر را بزنید."
        ),

        [
            [
                make_button(
                    "❌ لغو عملیات",
                    "adreply:cancel"
                )
            ]
        ]
    )


# =============================================
# نمایش انتخاب کانال‌ها
# =============================================

def show_reply_channels(
    bot,
    chat_id,
    admin_id,
    order_id
):

    state = REPLY_STATES.get(
        state_key(admin_id)
    )

    if not state:

        send_text(
            bot,
            chat_id,
            "⚠️ وضعیت ارسال ریپلای پیدا نشد. دوباره شروع کنید."
        )

        return

    if state.get("order_id") != order_id:

        send_text(
            bot,
            chat_id,
            "❌ سفارش با وضعیت فعلی مطابقت ندارد."
        )

        return

    try:

        channels = get_published_channels(order_id)

    except Exception:

        logger.exception(
            "Getting reply channels for selection failed."
        )

        send_text(
            bot,
            chat_id,
            "❌ دریافت فهرست کانال‌ها با خطا مواجه شد."
        )

        return

    if not channels:

        REPLY_STATES.pop(
            state_key(admin_id),
            None
        )

        send_text(
            bot,
            chat_id,
            "❌ هیچ کانال منتشرشده‌ای برای این سفارش پیدا نشد."
        )

        return

    buttons = []

    # =========================================
    # ارسال به تمام کانال‌ها
    # =========================================

    buttons.append([
        make_button(
            "📢 ارسال ریپلای به تمام کانال‌ها",
            f"adreply:all:{order_id}"
        )
    ])

    # =========================================
    # دکمه اختصاصی هر کانال
    # =========================================

    for channel in channels:

        title = (
            channel["channel_title"]
            or channel["channel_username"]
            or "کانال بدون نام"
        )

        if (
            channel["reply_message_id"]
            and channel["reply_status"] == "published"
        ):

            title = f"✅ {title}"

        else:

            title = f"📢 {title}"

        buttons.append([
            make_button(
                title,
                (
                    f"adreply:channel:"
                    f"{order_id}:"
                    f"{channel['order_channel_id']}"
                )
            )
        ])

    buttons.append([
        make_button(
            "❌ لغو عملیات",
            "adreply:cancel"
        )
    ])

    send_text(
        bot,
        chat_id,

        (
            f"💬 انتخاب کانال برای ریپلای سفارش #{order_id}\n\n"
            "متن ریپلای:\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"{state['text']}\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            "کانال موردنظر را انتخاب کنید."
        ),

        buttons
    )


# =============================================
# ارسال ریپلای به یک کانال
# =============================================

def handle_single_channel(
    bot,
    chat_id,
    admin_id,
    order_id,
    order_channel_id
):

    state = REPLY_STATES.get(
        state_key(admin_id)
    )

    if not state or state.get("order_id") != order_id:

        send_text(
            bot,
            chat_id,
            "⚠️ اطلاعات عملیات ریپلای پیدا نشد."
        )

        return

    try:

        channels = get_published_channels(order_id)

    except Exception:

        logger.exception(
            "Getting single reply channel failed."
        )

        send_text(
            bot,
            chat_id,
            "❌ دریافت اطلاعات کانال با خطا مواجه شد."
        )

        return

    channel = None

    for item in channels:

        if int(item["order_channel_id"]) == int(order_channel_id):

            channel = item
            break

    if not channel:

        send_text(
            bot,
            chat_id,
            "❌ این کانال جزو کانال‌های منتشرشده این سفارش نیست."
        )

        return

    result = send_reply_to_channel(
        bot,
        order_id,
        channel,
        state["text"]
    )

    title = (
        channel["channel_title"]
        or channel["channel_username"]
        or "کانال"
    )

    if result.get("success"):

        send_text(
            bot,
            chat_id,

            (
                "✅ ریپلای با موفقیت ارسال شد.\n\n"
                f"🆔 سفارش: #{order_id}\n"
                f"📢 کانال: {title}\n"
                f"🆔 شناسه ریپلای: {result['message_id']}"
            )
        )

    elif result.get("skipped"):

        send_text(
            bot,
            chat_id,

            (
                "⚠️ برای این کانال قبلاً ریپلای ثبت شده است.\n\n"
                f"📢 کانال: {title}"
            )
        )

    else:

        send_text(
            bot,
            chat_id,

            (
                "❌ ارسال ریپلای ناموفق بود.\n\n"
                f"📢 کانال: {title}\n"
                f"⚠️ دلیل: {result.get('reason')}"
            )
        )

    show_reply_channels(
        bot,
        chat_id,
        admin_id,
        order_id
    )


# =============================================
# ارسال ریپلای به تمام کانال‌های سفارش
# =============================================

def handle_all_channels(
    bot,
    chat_id,
    admin_id,
    order_id
):

    state = REPLY_STATES.get(
        state_key(admin_id)
    )

    if not state or state.get("order_id") != order_id:

        send_text(
            bot,
            chat_id,
            "⚠️ اطلاعات عملیات ریپلای پیدا نشد."
        )

        return

    try:

        channels = get_published_channels(order_id)

    except Exception:

        logger.exception(
            "Getting all reply channels failed."
        )

        send_text(
            bot,
            chat_id,
            "❌ دریافت کانال‌های سفارش با خطا مواجه شد."
        )

        return

    if not channels:

        send_text(
            bot,
            chat_id,
            "❌ کانال منتشرشده‌ای برای این سفارش وجود ندارد."
        )

        return

    reply_text = state.get("text")

    success = 0
    failed = 0
    skipped = 0

    errors = []

    for channel in channels:

        result = send_reply_to_channel(
            bot,
            order_id,
            channel,
            reply_text
        )

        title = (
            channel["channel_title"]
            or channel["channel_username"]
            or "کانال بدون نام"
        )

        if result.get("success"):

            success += 1

        elif result.get("skipped"):

            skipped += 1

        else:

            failed += 1

            errors.append(
                f"• {title}: {result.get('reason', 'خطای نامشخص')}"
            )

    report = (
        f"📊 گزارش ارسال ریپلای سفارش #{order_id}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"✅ ارسال موفق: {success}\n"
        f"❌ ارسال ناموفق: {failed}\n"
        f"⏭️ قبلاً ارسال شده: {skipped}\n"
        "━━━━━━━━━━━━━━━━━━"
    )

    if errors:

        report += (
            "\n\n⚠️ جزئیات خطاها:\n\n"
            + "\n".join(errors[:30])
        )

    send_text(
        bot,
        chat_id,
        report
    )

    show_reply_channels(
        bot,
        chat_id,
        admin_id,
        order_id
    )


# =============================================
# مدیریت پیام متنی مدیر
# =============================================

def handle_message(
    bot,
    message
):

    sender = get_value(
        message,
        "from",
        {}
    )

    admin_id = get_value(
        sender,
        "id"
    )

    if not is_admin(admin_id):
        return False

    state = REPLY_STATES.get(
        state_key(admin_id)
    )

    if not state:
        return False

    if state.get("step") != "waiting_text":
        return False

    chat = get_value(
        message,
        "chat",
        {}
    )

    chat_id = get_value(
        chat,
        "id"
    )

    # =========================================
    # فقط متن ساده
    # =========================================

    reply_text = get_value(
        message,
        "text",
        ""
    )

    if not isinstance(reply_text, str):

        send_text(
            bot,
            chat_id,
            "❌ فقط متن ساده ارسال کنید."
        )

        return True

    reply_text = reply_text.strip()

    if not reply_text:

        send_text(
            bot,
            chat_id,
            "❌ متن ریپلای نمی‌تواند خالی باشد."
        )

        return True

    if len(reply_text) > 4000:

        send_text(
            bot,
            chat_id,
            "❌ متن ریپلای بیش از حد طولانی است. متن کوتاه‌تری ارسال کنید."
        )

        return True

    order_id = state["order_id"]

    state["step"] = "select_channel"

    state["text"] = reply_text

    show_reply_channels(
        bot,
        chat_id,
        admin_id,
        order_id
    )

    return True


# =============================================
# مدیریت دکمه‌های ریپلای
# =============================================

def handle_callback(
    bot,
    callback
):

    data = get_callback_data(callback)

    admin_id = get_callback_user_id(callback)

    chat_id = get_callback_chat_id(callback)

    if not is_admin(admin_id):

        answer_callback(
            bot,
            callback,
            "⛔ دسترسی غیرمجاز",
            True
        )

        return

    if not data.startswith("adreply:"):
        return

    if chat_id is None:

        answer_callback(
            bot,
            callback,
            "شناسه گفتگو دریافت نشد.",
            True
        )

        return

    parts = data.split(":")

    logger.info(
        "Reply callback received | admin=%s | data=%s",
        admin_id,
        data
    )

    # =========================================
    # لغو عملیات
    # =========================================

    if len(parts) == 2 and parts[1] == "cancel":

        REPLY_STATES.pop(
            state_key(admin_id),
            None
        )

        answer_callback(
            bot,
            callback,
            "عملیات لغو شد."
        )

        send_text(
            bot,
            chat_id,
            "❌ عملیات ارسال ریپلای لغو شد."
        )

        return

    # =========================================
    # شروع ارسال ریپلای
    # =========================================

    if len(parts) == 3 and parts[1] == "start":

        try:
            order_id = int(parts[2])

        except (TypeError, ValueError):

            answer_callback(
                bot,
                callback,
                "شناسه سفارش نامعتبر است.",
                True
            )

            return

        answer_callback(
            bot,
            callback,
            "در حال آماده‌سازی..."
        )

        start_reply(
            bot,
            chat_id,
            admin_id,
            order_id
        )

        return

    # =========================================
    # ارسال به یک کانال
    # =========================================

    if len(parts) == 4 and parts[1] == "channel":

        try:

            order_id = int(parts[2])

            order_channel_id = int(parts[3])

        except (TypeError, ValueError):

            answer_callback(
                bot,
                callback,
                "اطلاعات کانال نامعتبر است.",
                True
            )

            return

        answer_callback(
            bot,
            callback,
            "در حال ارسال ریپلای..."
        )

        handle_single_channel(
            bot,
            chat_id,
            admin_id,
            order_id,
            order_channel_id
        )

        return

    # =========================================
    # ارسال به تمام کانال‌ها
    # =========================================

    if len(parts) == 3 and parts[1] == "all":

        try:
            order_id = int(parts[2])

        except (TypeError, ValueError):

            answer_callback(
                bot,
                callback,
                "شناسه سفارش نامعتبر است.",
                True
            )

            return

        answer_callback(
            bot,
            callback,
            "در حال ارسال به کانال‌ها..."
        )

        handle_all_channels(
            bot,
            chat_id,
            admin_id,
            order_id
        )

        return

    # =========================================
    # Callback ناشناخته
    # =========================================

    answer_callback(
        bot,
        callback,
        "دستور ریپلای نامعتبر است.",
        True
    )

    logger.warning(
        "Unknown reply callback | admin=%s | data=%s",
        admin_id,
        data
    )


# =============================================
# پایان فایل
# =============================================
