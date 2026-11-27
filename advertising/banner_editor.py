
# =============================================
# سیستم تغییر بنر سفارش توسط مدیر
# گسترده‌چی
# =============================================

import logging

from database.database import connect
from config import ADMIN_IDS, MAIN_CHANNEL_ID


logger = logging.getLogger(__name__)


# =============================================
# وضعیت موقت تغییر بنر مدیران
# =============================================

ADMIN_BANNER_STATES = {}


# =============================================
# ابزارهای کمکی
# =============================================

def get_value(data, key, default=None):

    try:
        if isinstance(data, dict):
            return data.get(key, default)

        return data[key]

    except (KeyError, IndexError, TypeError):
        return default


def is_admin(user_id):

    try:
        return int(user_id) in {
            int(admin_id) for admin_id in ADMIN_IDS
        }

    except (TypeError, ValueError):
        return False


def get_message_id(result):

    if not result:
        return None

    if isinstance(result, dict):

        message_id = result.get("message_id")

        if message_id is not None:
            return message_id

        nested = result.get("result")

        if isinstance(nested, dict):
            return nested.get("message_id")

    message_id = get_value(result, "message_id")

    if message_id is not None:
        return message_id

    return None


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


def remove_cancel_keyboard():

    return {
        "remove_keyboard": True
    }


def cancel_keyboard():

    return {
        "keyboard": [
            [
                {
                    "text": "❌ لغو تغییر بنر"
                }
            ]
        ],
        "resize_keyboard": True,
        "one_time_keyboard": True
    }


# =============================================
# شروع تغییر بنر
# =============================================

def start_change(bot, callback, order_id):

    user_id = get_value(
        get_value(callback, "from", {}),
        "id"
    )

    chat_id = get_value(
        get_value(callback, "message", {}),
        "chat",
        {}
    )

    chat_id = get_value(chat_id, "id")

    if not is_admin(user_id):
        return False

    if not chat_id:
        return False

    try:
        order_id = int(order_id)

    except (TypeError, ValueError):

        bot.send_message(
            chat_id,
            "❌ شناسه سفارش نامعتبر است."
        )

        return False

    order = get_order(order_id)

    if not order:

        bot.send_message(
            chat_id,
            "❌ سفارش موردنظر پیدا نشد."
        )

        return False

    if order["status"] not in ("approved", "in_progress"):

        bot.send_message(
            chat_id,
            "⚠️ این سفارش در وضعیت قابل تغییر بنر نیست."
        )

        return False

    ADMIN_BANNER_STATES[int(user_id)] = {
        "order_id": order_id,
        "chat_id": chat_id
    }

    bot.send_message(
        chat_id,
        (
            f"🖼 **تغییر بنر سفارش #{order_id}**\n\n"
            "متن جدید بنر را ارسال کن.\n\n"
            "می‌توانی متن ساده یا عکس همراه کپشن بفرستی.\n\n"
            "⚠️ عکس قبلی تغییر نمی‌کند؛ فقط متن یا کپشن "
            "همان پیام ویرایش می‌شود.\n\n"
            "برای انصراف، دکمه لغو را بزن."
        ),
        reply_markup=cancel_keyboard()
    )

    return True


# =============================================
# لغو تغییر بنر
# =============================================

def cancel_change(bot, user_id, chat_id):

    ADMIN_BANNER_STATES.pop(
        int(user_id),
        None
    )

    bot.send_message(
        chat_id,
        "❌ عملیات تغییر بنر لغو شد.\nبنر قبلی بدون تغییر باقی ماند.",
        reply_markup=remove_cancel_keyboard()
    )

    return True


# =============================================
# ویرایش متن پیام متنی
# =============================================

def edit_text_banner(bot, message_id, text):

    try:

        return bot.edit_message_text(
            MAIN_CHANNEL_ID,
            message_id,
            text
        )

    except Exception:

        logger.exception(
            "Failed to edit text banner: %s",
            message_id
        )

        return None


# =============================================
# ویرایش کپشن پیام عکس‌دار
# =============================================

def edit_photo_caption(bot, message_id, caption):

    try:

        return bot.edit_message_caption(
            MAIN_CHANNEL_ID,
            message_id,
            caption
        )

    except Exception:

        logger.exception(
            "Failed to edit photo banner caption: %s",
            message_id
        )

        return None


# =============================================
# ذخیره اطلاعات بنر در دیتابیس
# =============================================

def save_banner(
    order_id,
    photo,
    text,
    caption,
    message_id
):

    db = connect()

    try:

        db.execute("BEGIN IMMEDIATE")

        cursor = db.execute(
            """
            UPDATE orders

            SET
                ad_photo = ?,
                ad_text = ?,
                ad_caption = ?,
                main_channel_banner_message_id = ?,
                updated_at = CURRENT_TIMESTAMP

            WHERE
                id = ?
                AND status IN ('approved', 'in_progress')

            """,
            (
                photo,
                text,
                caption,
                str(message_id),
                order_id
            )
        )

        if cursor.rowcount != 1:

            db.rollback()
            return False

        db.commit()

        return True

    except Exception:

        db.rollback()

        logger.exception(
            "Failed to save banner for order #%s",
            order_id
        )

        return False

    finally:

        db.close()


# =============================================
# پردازش پیام جدید مدیر
# =============================================

def handle_message(bot, message):

    user = message.get("from") or {}

    user_id = user.get("id")

    if not is_admin(user_id):
        return False

    try:
        user_id = int(user_id)

    except (TypeError, ValueError):
        return False

    state = ADMIN_BANNER_STATES.get(user_id)

    if not state:
        return False

    chat = message.get("chat") or {}

    chat_id = chat.get("id")

    if str(chat_id) != str(state["chat_id"]):
        return False

    # =================================
    # لغو عملیات
    # =================================

    text = message.get("text") or ""

    if text.strip() in (
        "/cancel",
        "لغو",
        "❌ لغو تغییر بنر"
    ):

        return cancel_change(
            bot,
            user_id,
            chat_id
        )

    # =================================
    # تشخیص متن و کپشن
    # =================================

    photo_list = message.get("photo") or []

    ad_text = ""
    caption = ""

    if photo_list:

        # عکس ارسالی مدیر ذخیره یا جایگزین نمی‌شود.
        # فقط کپشن آن برای ویرایش متن استفاده می‌شود.

        caption = message.get("caption") or ""

        if not caption.strip():

            bot.send_message(
                chat_id,
                (
                    "⚠️ عکس بدون کپشن ارسال شده است.\n\n"
                    "لطفاً متن جدید بنر را ارسال کن."
                ),
                reply_markup=cancel_keyboard()
            )

            return True

    elif text.strip():

        ad_text = text

    else:

        bot.send_message(
            chat_id,
            (
                "⚠️ لطفاً متن جدید یا عکس همراه کپشن ارسال کن.\n\n"
                "برای انصراف هم می‌توانی دکمه لغو را بزنی."
            ),
            reply_markup=cancel_keyboard()
        )

        return True

    order_id = state["order_id"]

    # =================================
    # بررسی مجدد وضعیت سفارش
    # =================================

    order = get_order(order_id)

    if not order or order["status"] not in (
        "approved",
        "in_progress"
    ):

        ADMIN_BANNER_STATES.pop(
            user_id,
            None
        )

        bot.send_message(
            chat_id,
            "⚠️ وضعیت سفارش تغییر کرده و امکان تغییر بنر وجود ندارد.",
            reply_markup=remove_cancel_keyboard()
        )

        return True

    old_message_id = order["main_channel_banner_message_id"]

    if not old_message_id:

        bot.send_message(
            chat_id,
            (
                "❌ شناسه پیام بنر قبلی در دیتابیس ثبت نشده است.\n\n"
                "امکان ویرایش پیام وجود ندارد."
            ),
            reply_markup=cancel_keyboard()
        )

        return True

    # =================================
    # تشخیص نوع پیام قبلی
    # =================================

    old_photo = order["ad_photo"]

    # =================================
    # ویرایش همان پیام قبلی
    # =================================

    if old_photo:

        # پیام قبلی عکس دارد.
        # فقط کپشن ویرایش می‌شود.

        new_caption = caption if photo_list else ad_text

        result = edit_photo_caption(
            bot,
            old_message_id,
            new_caption
        )

    else:

        # پیام قبلی متنی است.
        # فقط متن همان پیام ویرایش می‌شود.
        # عکس جدید مدیر نادیده گرفته می‌شود.

        new_text = caption if photo_list else ad_text

        result = edit_text_banner(
            bot,
            old_message_id,
            new_text
        )

    if result is None:

        bot.send_message(
            chat_id,
            (
                "❌ ویرایش پیام بنر در کانال اصلی ناموفق بود.\n\n"
                "اطلاعات سفارش در دیتابیس تغییر نکرده است.\n"
                "لطفاً دوباره تلاش کن."
            ),
            reply_markup=cancel_keyboard()
        )

        return True

    # =================================
    # آماده‌سازی اطلاعات جدید دیتابیس
    # =================================

    if old_photo:

        # عکس قبلی حفظ می‌شود.
        new_photo = order["ad_photo"]
        new_text = ""
        new_caption = caption if photo_list else ad_text

    else:

        # پیام متنی باقی می‌ماند.
        new_photo = None
        new_text = caption if photo_list else ad_text
        new_caption = ""

    # =================================
    # ذخیره اطلاعات بنر در دیتابیس
    # =================================

    saved = save_banner(
        order_id,
        new_photo,
        new_text,
        new_caption,
        old_message_id
    )

    if not saved:

        bot.send_message(
            chat_id,
            (
                "⚠️ پیام کانال ویرایش شد، اما ذخیره اطلاعات "
                "در دیتابیس ناموفق بود.\n\n"
                "شناسه پیام قبلی حفظ شده است. "
                "لطفاً وضعیت سفارش بررسی شود."
            ),
            reply_markup=cancel_keyboard()
        )

        return True

    # =================================
    # پایان عملیات
    # =================================

    ADMIN_BANNER_STATES.pop(
        user_id,
        None
    )

    bot.send_message(
        chat_id,
        (
            f"✅ بنر سفارش #{order_id} با موفقیت ویرایش شد.\n\n"
            "همان پیام قبلی در کانال اصلی ویرایش شد.\n"
            "پیام جدیدی ارسال یا پیام قبلی حذف نشد."
        ),
        reply_markup=remove_cancel_keyboard()
    )

    # =================================
    # نمایش مجدد اطلاعات سفارش
    # =================================

    try:

        from advertising import panel

        panel.show_order(
            bot,
            chat_id,
            order_id
        )

    except Exception:

        logger.exception(
            "Failed to refresh order panel after banner update"
        )

    return True
