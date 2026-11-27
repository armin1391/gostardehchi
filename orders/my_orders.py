
# ==========================================
# پیگیری سفارش‌های کاربران
# گسترده‌چی
# ==========================================

import logging

from datetime import datetime
from zoneinfo import ZoneInfo

from database.database import connect

from config import MAIN_CHANNEL_ID


# ==========================================
# تنظیمات
# ==========================================

logger = logging.getLogger("GostardeChi.MyOrders")

TEHRAN = ZoneInfo("Asia/Tehran")

MENU_TEXT = "📋 پیگیری سفارش‌های من"


# ==========================================
# نام فارسی انواع تبلیغات
# ==========================================

AD_NAMES = {
    "members": "ممبر تضمینی",
    "hourly": "تبلیغات ساعتی",
    "views": "تبلیغات بازدیدی",
    "counting": "تبلیغات شمارشی",
    "night": "تبلیغات شبانه"
}


POST_NAMES = {
    "last": "پست آخر",
    "free": "پست آزاد"
}


# ==========================================
# تبدیل اعداد انگلیسی به فارسی
# ==========================================

def persian_digits(value):

    translation = str.maketrans(
        "0123456789",
        "۰۱۲۳۴۵۶۷۸۹"
    )

    return str(value).translate(translation)


# ==========================================
# تبدیل تاریخ میلادی به شمسی
# ==========================================

def gregorian_to_jalali(gy, gm, gd):

    g_days_in_month = [
        31, 28, 31, 30, 31, 30,
        31, 31, 30, 31, 30, 31
    ]

    j_days_in_month = [
        31, 31, 31, 31, 31, 31,
        30, 30, 30, 30, 30, 29
    ]

    gy -= 1600
    gm -= 1
    gd -= 1

    g_day_no = (
        365 * gy
        + (gy + 3) // 4
        - (gy + 99) // 100
        + (gy + 399) // 400
    )

    for i in range(gm):

        g_day_no += g_days_in_month[i]

    if gm > 1 and (
        (gy + 1600) % 4 == 0
        and (
            (gy + 1600) % 100 != 0
            or (gy + 1600) % 400 == 0
        )
    ):

        g_day_no += 1

    g_day_no += gd

    j_day_no = g_day_no - 79

    j_np = j_day_no // 12053

    j_day_no %= 12053

    jy = (
        979
        + 33 * j_np
        + 4 * (j_day_no // 1461)
    )

    j_day_no %= 1461

    if j_day_no >= 366:

        jy += (j_day_no - 1) // 365

        j_day_no = (j_day_no - 1) % 365

    jm = 0

    for i in range(11):

        if j_day_no < j_days_in_month[i]:
            break

        j_day_no -= j_days_in_month[i]

        jm += 1

    jd = j_day_no + 1

    return jy, jm + 1, jd


# ==========================================
# تبدیل زمان ذخیره‌شده به تاریخ و ساعت شمسی
# ==========================================

def format_completed_at(value):

    if not value:
        return "نامشخص", "نامشخص"

    try:

        dt = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if dt.tzinfo is None:

            dt = dt.replace(
                tzinfo=TEHRAN
            )

        dt = dt.astimezone(TEHRAN)

        jy, jm, jd = gregorian_to_jalali(
            dt.year,
            dt.month,
            dt.day
        )

        date_text = (
            f"{jy:04d}/{jm:02d}/{jd:02d}"
        )

        time_text = dt.strftime("%H:%M")

        return (
            persian_digits(time_text),
            persian_digits(date_text)
        )

    except Exception:

        logger.exception(
            "Formatting completed_at failed: %s",
            value
        )

        return "نامشخص", "نامشخص"


# ==========================================
# دریافت سفارش‌های کاربر
# ==========================================

def get_user_orders(user_id, category):

    db = connect()

    try:

        if category == "pending":

            statuses = ("payment_submitted",)

        elif category == "active":

            statuses = (
                "approved",
                "in_progress"
            )

        elif category == "completed":

            statuses = ("completed",)

        else:

            return []

        placeholders = ",".join(
            "?" for _ in statuses
        )

        query = f"""
            SELECT *

            FROM orders

            WHERE customer_id = ?

            AND status IN ({placeholders})

            ORDER BY id DESC
        """

        return db.execute(
            query,
            (user_id, *statuses)
        ).fetchall()

    finally:
        db.close()


# ==========================================
# دریافت نام و تعداد سفارش
# ==========================================

def get_order_description(order):

    ad_type = (
        order["ad_type"]
        or order["service_type"]
    )

    if ad_type == "members":

        quantity = int(
            order["target_members"] or 0
        )

        return (
            f"{persian_digits(f'{quantity:,}')} ممبر تضمینی"
        )

    if ad_type == "views":

        quantity = int(
            order["target_views"] or 0
        )

        return (
            f"{persian_digits(f'{quantity:,}')} بازدید"
        )

    if ad_type == "hourly":

        hours = int(
            order["duration_hours"] or 0
        )

        post_name = POST_NAMES.get(
            order["post_type"],
            "نامشخص"
        )

        return (
            f"{persian_digits(hours)} ساعت تبلیغات {post_name}"
        )

    if ad_type == "counting":

        minutes = int(
            order["counting_duration_minutes"] or 0
        )

        return (
            f"تبلیغات شمارشی "
            f"{persian_digits(minutes)} دقیقه‌ای"
        )

    if ad_type == "night":

        return "تبلیغات شبانه"

    return AD_NAMES.get(
        ad_type,
        "تبلیغات نامشخص"
    )


# ==========================================
# ساخت متن اطلاعات سفارش در حال انجام
# ==========================================

def active_order_caption(order):

    return (
        "📢 تبلیغ شما در کانال‌های عضو گسترده منتشر شده است.\n\n"
        "لطفاً صبور باشید تا تبلیغ شما تکمیل شود.\n\n"
        "در صورت داشتن هرگونه سؤال، با بخش پشتیبانی "
        "در ارتباط باشید.\n\n"
        f"🆔 شماره سفارش: #{order['id']}"
    )


# ==========================================
# ساخت متن سفارش در انتظار تأیید
# ==========================================

def pending_order_caption(order):

    return (
        "⏳ این تبلیغ هنوز توسط تیم مدیریت گسترده ثبت نشده است.\n\n"
        "لطفاً صبور باشید تا سفارش شما بررسی و تأیید شود.\n\n"
        "در صورت داشتن هرگونه سؤال، با بخش پشتیبانی "
        "در ارتباط باشید.\n\n"
        f"🆔 شماره سفارش: #{order['id']}"
    )


# ==========================================
# ساخت متن سفارش تکمیل‌شده
# ==========================================

def completed_order_caption(order):

    hour, date = format_completed_at(
        order["completed_at"]
    )

    description = get_order_description(
        order
    )

    return (
        "✅ تبلیغ شما با موفقیت تکمیل شده است.\n\n"
        f"📢 نوع تبلیغ: {description}\n"
        f"🆔 شماره سفارش: #{order['id']}\n\n"
        f"🕒 ساعت: {hour}\n"
        f"📅 تاریخ: {date}\n\n"
        "در صورت داشتن هرگونه سؤال، با بخش پشتیبانی "
        "در ارتباط باشید.\n\n"
        "👤 پشتیبانی: @pv_ahzar"
    )


# ==========================================
# دریافت شناسه پیام اصلی تبلیغ
# ==========================================

def get_main_banner_message_id(order):

    banner_id = order["main_channel_banner_message_id"]

    if banner_id:
        return banner_id

    return order["main_channel_message_id"]


# ==========================================
# دریافت مقدار از پاسخ API
# ==========================================

def get_value(obj, key):

    if obj is None:
        return None

    if isinstance(obj, dict):
        return obj.get(key)

    try:
        return obj[key]

    except Exception:
        return getattr(obj, key, None)


# ==========================================
# دریافت شناسه پیام از پاسخ API
# ==========================================

def get_message_id(result):

    if not result:
        return None

    message_id = get_value(
        result,
        "message_id"
    )

    if message_id:
        return message_id

    nested = get_value(
        result,
        "result"
    )

    if nested:

        message_id = get_value(
            nested,
            "message_id"
        )

        if message_id:
            return message_id

    message = get_value(
        result,
        "message"
    )

    if message:

        message_id = get_value(
            message,
            "message_id"
        )

        if message_id:
            return message_id

    return get_value(
        result,
        "id"
    )


# ==========================================
# فوروارد تبلیغ از کانال اصلی
# ==========================================

def forward_main_ad(bot, chat_id, order):

    if not MAIN_CHANNEL_ID:
        return False

    message_id = get_main_banner_message_id(
        order
    )

    if not message_id:
        return False

    try:

        result = bot.forward_message(
            chat_id=chat_id,
            from_chat_id=MAIN_CHANNEL_ID,
            message_id=int(message_id)
        )

        return bool(
            get_message_id(result)
            or result is True
        )

    except Exception:

        logger.exception(
            "Forwarding main ad failed | order=%s",
            order["id"]
        )

        return False


# ==========================================
# ارسال محتوای سفارش در انتظار تأیید
# ==========================================

def send_pending_ad(bot, chat_id, order):

    photo = order["ad_photo"]

    caption = (
        order["ad_caption"]
        or order["ad_text"]
        or "متن تبلیغ ثبت نشده است."
    )

    try:

        if photo:

            from orders.purchase import send_photo

            send_photo(
                bot,
                chat_id,
                photo,
                caption=caption
            )

            return True

        result = bot.send_message(
            chat_id,
            caption
        )

        return bool(result)

    except Exception:

        logger.exception(
            "Sending pending ad failed | order=%s",
            order["id"]
        )

        return False


# ==========================================
# ارسال توضیحات زیر تبلیغ
# ==========================================

def send_order_description(
    bot,
    chat_id,
    order,
    category
):

    if category == "active":

        caption = active_order_caption(
            order
        )

    elif category == "pending":

        caption = pending_order_caption(
            order
        )

    else:

        caption = completed_order_caption(
            order
        )

    bot.send_message(
        chat_id,
        caption
    )


# ==========================================
# ارسال یک سفارش
# ==========================================

def send_order(
    bot,
    chat_id,
    order,
    category
):

    order_id = order["id"]

    if category == "pending":

        sent = send_pending_ad(
            bot,
            chat_id,
            order
        )

    else:

        sent = forward_main_ad(
            bot,
            chat_id,
            order
        )

    if not sent:

        bot.send_message(
            chat_id,
            f"⚠️ نمایش محتوای سفارش #{order_id} "
            "در حال حاضر ممکن نیست.\n\n"
            "لطفاً با پشتیبانی گسترده‌چی ارتباط بگیرید."
        )

    send_order_description(
        bot,
        chat_id,
        order,
        category
    )


# ==========================================
# ساخت منوی پیگیری سفارش‌ها
# ==========================================

def tracking_keyboard():

    return {
        "inline_keyboard": [

            [
                {
                    "text": "⏳ سفارش‌های در حال انجام",
                    "callback_data": "myorders:active"
                }
            ],

            [
                {
                    "text": "🕓 سفارش‌های در انتظار تأیید",
                    "callback_data": "myorders:pending"
                }
            ],

            [
                {
                    "text": "✅ تبلیغات انجام‌شده من",
                    "callback_data": "myorders:completed"
                }
            ]

        ]
    }


# ==========================================
# نمایش منوی پیگیری
# ==========================================

def show_tracking_menu(bot, chat_id):

    bot.send_message(
        chat_id,
        "📋 پیگیری سفارش‌های من\n\n"
        "از بخش زیر وضعیت سفارش‌های خود را مشاهده کنید:",
        reply_markup=tracking_keyboard()
    )


# ==========================================
# نمایش سفارش‌های یک دسته
# ==========================================

def show_orders(
    bot,
    user_id,
    chat_id,
    category
):

    titles = {
        "active": "⏳ سفارش‌های در حال انجام",
        "pending": "🕓 سفارش‌های در انتظار تأیید",
        "completed": "✅ تبلیغات انجام‌شده من"
    }

    title = titles.get(
        category
    )

    if not title:
        return

    try:

        orders = get_user_orders(
            user_id,
            category
        )

        if not orders:

            empty_messages = {
                "active": "در حال حاضر سفارش در حال انجامی ندارید.",
                "pending": "سفارشی در انتظار تأیید مدیریت ندارید.",
                "completed": "هنوز تبلیغ تکمیل‌شده‌ای ندارید."
            }

            bot.send_message(
                chat_id,
                f"{title}\n\n"
                f"{empty_messages[category]}",
                reply_markup=tracking_keyboard()
            )

            return

        bot.send_message(
            chat_id,
            f"{title}\n\n"
            f"تعداد سفارش‌ها: {persian_digits(len(orders))}"
        )

        for order in orders:

            try:

                send_order(
                    bot,
                    chat_id,
                    order,
                    category
                )

            except Exception:

                logger.exception(
                    "Sending order failed | order=%s | user=%s",
                    order["id"],
                    user_id
                )

                bot.send_message(
                    chat_id,
                    f"❌ نمایش سفارش #{order['id']} با خطا مواجه شد."
                )

        bot.send_message(
            chat_id,
            "برای مشاهده بخش‌های دیگر پیگیری سفارش‌ها:",
            reply_markup=tracking_keyboard()
        )

    except Exception:

        logger.exception(
            "Showing user orders failed | user=%s | category=%s",
            user_id,
            category
        )

        bot.send_message(
            chat_id,
            "❌ هنگام دریافت سفارش‌ها خطایی رخ داد.\n"
            "لطفاً کمی بعد دوباره تلاش کنید."
        )


# ==========================================
# پردازش پیام‌های پیگیری سفارش
# ==========================================

def handle_message(bot, message):

    text = (
        message.get("text") or ""
    ).strip()

    if text != MENU_TEXT:
        return False

    chat = message.get("chat") or {}

    sender = message.get("from") or {}

    chat_id = chat.get("id")

    user_id = sender.get("id")

    if chat_id is None or user_id is None:
        return True

    show_tracking_menu(
        bot,
        chat_id
    )

    return True


# ==========================================
# پردازش دکمه‌های پیگیری سفارش
# ==========================================

def handle_callback(bot, callback):

    data = callback.get("data", "")

    if not data.startswith("myorders:"):
        return False

    callback_id = callback.get("id")

    sender = callback.get("from") or {}

    user_id = sender.get("id")

    message = callback.get("message") or {}

    chat = message.get("chat") or {}

    chat_id = chat.get("id")

    if user_id is None or chat_id is None:

        if callback_id:

            bot.answer_callback_query(
                callback_id,
                "اطلاعات کاربر دریافت نشد.",
                True
            )

        return True

    category = data.split(":", 1)[1]

    if category == "menu":

        bot.answer_callback_query(
            callback_id,
            "منوی پیگیری سفارش‌ها"
        )

        show_tracking_menu(
            bot,
            chat_id
        )

        return True

    if category not in (
        "active",
        "pending",
        "completed"
    ):

        bot.answer_callback_query(
            callback_id,
            "درخواست نامعتبر است.",
            True
        )

        return True

    bot.answer_callback_query(
        callback_id,
        "در حال دریافت سفارش‌ها..."
    )

    show_orders(
        bot,
        user_id,
        chat_id,
        category
    )

    return True


# ==========================================
# پایان سیستم پیگیری سفارش‌ها
# ==========================================
