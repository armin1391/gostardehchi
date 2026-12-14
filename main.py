
# =====================================
# فایل اصلی ربات گسترده‌چی
# =====================================

import time
import logging
import re
import broadcast
import force_join
from admin import ban_manager

from api import BaleAPI

from config import ADMIN_IDS

from database.database import (
    init_db,
    connect,
    register_channel_views,
    get_channel_view_record,
    get_channel_publication,
    get_channel_publications,
    save_publication_view_registration_state,
    get_publication_view_registration_state,
    remove_publication_view_registration_state,
    register_publication_views
)

from channels import register
from channels import owner_panel

from orders import purchase
from orders import counting
from orders import my_orders

from advertising import panel
from advertising import cleanup
from advertising import banner_editor
from advertising import replies

# سیستم مدیریت کدهای تخفیف
from discounts import admin as discount_admin

# آمار شبکه گسترده‌چی
import network_statistics


# =====================================
# تنظیم گزارش‌ها
# =====================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("GostardeChi")


# =====================================
# تنظیمات سیستم
# =====================================

CLEANUP_INTERVAL = 25


# =====================================
# اتصال به بله
# =====================================

bot = BaleAPI()


# =====================================
# بررسی مدیر بودن کاربر
# =====================================

def is_admin(user_id):

    try:

        return int(user_id) in [
            int(admin_id) for admin_id in ADMIN_IDS
        ]

    except (TypeError, ValueError):

        return False


# =====================================
# تبدیل اعداد فارسی و عربی
# =====================================

def normalize_digits(value):

    translation = str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
        "01234567890123456789"
    )

    return str(value).translate(translation)


# =====================================
# کیبورد اصلی پایین صفحه
# =====================================


def main_keyboard(user_id):

    rows = [
        [
            {"text": "📢 ثبت کانال", "style": "primary"},
            {"text": "🛒 خرید تبلیغات", "style": "danger"}
        ],
        [
            {"text": "📋 پیگیری سفارش‌های من"}
        ],
        [
            {"text": "📊 آمار مجموعه گسترده‌چی"}
        ],
        [
            {"text": "📞 ارتباط با مدیریت"},
            {"text": "📚 راهنمای گسترده‌چی"}
        ]
    ]

    # نمایش دکمه پنل مدیریت فقط برای مدیران
    if is_admin(user_id):
        rows.append([
            {"text": "⚙️ پنل مدیریت"}
        ])

    return {
        "keyboard": rows,
        "resize_keyboard": True,
        "is_persistent": True
    }



# =====================================
# منوی اصلی
# =====================================

def show_main_menu(chat_id, user_id):

    bot.send_message(
        chat_id,
        "سلام! 👋\n"
        "\n"
        "به گسترده‌چی خوش اومدی!\n"
        "\n"
        "مجموعه‌ای بزرگ از کانال‌های متنوع، همراه با تیمی حرفه‌ای، اینجاست تا مسیر تبلیغات و معرفی کسب‌وکارت رو هموارتر کنه.\n"
        "\n"
        "🛒 سفارش تبلیغ از بخش «خرید تبلیغات»\n"
        "💡 اگر مشکلی داشتی، از قسمت «راهنمایی» استفاده کن.\n"
        "\n"
        "از منوی زیر یکی از گزینه‌ها رو انتخاب کن:",
        reply_markup=main_keyboard(user_id)
    )

# ==========================================
# آماده‌سازی پیام برای پنل صاحب کانال
# ==========================================

def prepare_owner_message(message):

    prepared = dict(message)

    prepared["from_user"] = (
        message.get("from") or {}
    )

    return prepared


# ==========================================
# آماده‌سازی callback برای پنل صاحب کانال
# ==========================================

def prepare_owner_callback(callback):

    prepared = dict(callback)

    prepared["from_user"] = (
        callback.get("from") or {}
    )

    return prepared


# ==========================================
# دریافت وضعیت ثبت سین مدیر
# ==========================================

def get_view_registration_state(admin_id):

    db = connect()

    try:

        return db.execute(
            """
            SELECT
                admin_id,
                order_channel_id,
                created_at

            FROM view_registration_states

            WHERE admin_id = ?
            """,
            (admin_id,)
        ).fetchone()

    finally:
        db.close()


# ==========================================
# حذف وضعیت ثبت سین مدیر
# ==========================================

def remove_view_registration_state(admin_id):

    db = connect()

    try:

        db.execute(
            """
            DELETE FROM view_registration_states

            WHERE admin_id = ?
            """,
            (admin_id,)
        )

        db.commit()

    except Exception:

        db.rollback()

        logger.exception(
            "Removing view registration state failed."
        )

    finally:
        db.close()


# ==========================================
# شروع ثبت سین
# ==========================================

def start_view_registration(callback):

    callback_id = callback.get("id")

    sender = callback.get("from") or {}

    admin_id = sender.get("id")

    message = callback.get("message") or {}

    chat = message.get("chat") or {}

    chat_id = chat.get("id")

    data = callback.get("data", "")

    # =================================
    # بررسی دسترسی مدیر
    # =================================

    if not is_admin(admin_id):

        bot.answer_callback_query(
            callback_id,
            "⛔ فقط مدیران اجازه ثبت سین دارند.",
            True
        )

        return

    # =================================
    # دریافت شناسه سفارش کانال
    # =================================

    try:

        order_channel_id = int(
            data.split(":")[2]
        )

    except (IndexError, TypeError, ValueError):

        bot.answer_callback_query(
            callback_id,
            "شناسه درخواست نامعتبر است.",
            True
        )

        return

    if chat_id is None:

        bot.answer_callback_query(
            callback_id,
            "شناسه گفتگو دریافت نشد.",
            True
        )

        return

    # =================================
    # بررسی اطلاعات کانال
    # =================================

    record = get_channel_view_record(
        order_channel_id
    )

    if not record:

        bot.answer_callback_query(
            callback_id,
            "⛔ اطلاعات این کانال پیدا نشد.",
            True
        )

        return

    # =================================
    # جلوگیری از ثبت تکراری
    # =================================

    if record["views_count"] is not None:

        bot.answer_callback_query(
            callback_id,
            "⚠️ تعداد سین این کانال قبلاً ثبت شده است.",
            True
        )

        return

    # یک مدیر نباید هم‌زمان دو نوع درخواست ثبت سین باز داشته باشد.
    if get_publication_view_registration_state(admin_id):
        bot.answer_callback_query(
            callback_id,
            "ابتدا ثبت سین انتشار مجدد قبلی را تمام کنید.",
            True
        )
        return

    # =================================
    # ذخیره وضعیت ثبت سین مدیر
    # =================================

    db = connect()

    try:

        db.execute("BEGIN IMMEDIATE")

        publication_state = db.execute(
            """
            SELECT admin_id
            FROM publication_view_registration_states
            WHERE admin_id = ?
            """,
            (admin_id,)
        ).fetchone()

        if publication_state:
            db.rollback()
            bot.answer_callback_query(
                callback_id,
                "ابتدا ثبت سین انتشار مجدد قبلی را تمام کنید.",
                True
            )
            return

        db.execute(
            """
            INSERT INTO view_registration_states (
                admin_id,
                order_channel_id,
                created_at
            )

            VALUES (?, ?, CURRENT_TIMESTAMP)

            ON CONFLICT(admin_id)
            DO UPDATE SET

                order_channel_id = excluded.order_channel_id,

                created_at = CURRENT_TIMESTAMP
            """,
            (
                admin_id,
                order_channel_id
            )
        )

        db.commit()

    except Exception:

        db.rollback()

        logger.exception(
            "Creating view registration state failed."
        )

        bot.answer_callback_query(
            callback_id,
            "خطا در شروع ثبت سین.",
            True
        )

        return

    finally:
        db.close()

    # =================================
    # پاسخ به کلیک مدیر
    # =================================

    bot.answer_callback_query(
        callback_id,
        "درخواست ثبت سین فعال شد."
    )

    # =================================
    # درخواست تعداد سین
    # =================================

    bot.send_message(
        chat_id,
        "📊 ثبت تعداد سین\n\n"
        f"کانال: {record['title'] or 'بدون نام'}\n"
        f"شناسه سفارش: #{record['order_id']}\n\n"
        "لطفاً فقط تعداد سین را ارسال کنید."
    )


# =====================================
# پردازش تعداد سین ارسالی مدیر
# =====================================

def handle_view_registration_message(
    message,
    admin_id,
    chat_id,
    text
):

    if not is_admin(admin_id):
        return False

    # =================================
    # دریافت وضعیت ثبت سین
    # =================================

    state = get_view_registration_state(
        admin_id
    )

    if not state:
        return False

    # =================================
    # تبدیل و پاک‌سازی عدد
    # =================================

    normalized = normalize_digits(
        text.strip()
        .replace(",", "")
        .replace("٬", "")
        .replace("،", "")
        .replace(" ", "")
    )

    if not re.fullmatch(r"[0-9]+", normalized):

        bot.send_message(
            chat_id,
            "⚠️ مقدار نامعتبر است.\n\n"
            "لطفاً فقط تعداد سین را به‌صورت عدد ارسال کنید."
        )

        return True

    views_count = int(normalized)

    if views_count < 0:

        bot.send_message(
            chat_id,
            "تعداد سین نمی‌تواند منفی باشد."
        )

        return True

    # =================================
    # دریافت شناسه سفارش کانال
    # =================================

    order_channel_id = state["order_channel_id"]

    try:

        success = register_channel_views(
            order_channel_id=order_channel_id,
            views_count=views_count,
            admin_id=admin_id
        )

        if not success:

            record = get_channel_view_record(
                order_channel_id
            )

            if record and record["views_count"] is not None:

                bot.send_message(
                    chat_id,
                    "⚠️ تعداد سین این کانال قبلاً ثبت شده است."
                )

                remove_view_registration_state(
                    admin_id
                )

                return True

            bot.send_message(
                chat_id,
                "❌ ثبت تعداد سین انجام نشد. دوباره بررسی کنید."
            )

            return True

        record = get_channel_view_record(
            order_channel_id
        )

        if not record:

            bot.send_message(
                chat_id,
                "تعداد سین ثبت شد، اما دریافت جزئیات کانال ناموفق بود."
            )

            remove_view_registration_state(
                admin_id
            )

            return True

        amount = record["payment_amount"] or 0

        channel_name = (
            record["username"]
            or record["title"]
            or str(record["channel_id"])
        )

        if not str(channel_name).startswith("@"):

            if record["username"]:
                channel_name = "@" + str(channel_name)

        bot.send_message(
            chat_id,
            "✅ تعداد سین با موفقیت ثبت شد.\n\n"
            f"📢 کانال: {channel_name}\n"
            f"🆔 سفارش: #{record['order_id']}\n"
            f"📊 تعداد سین: {views_count:,}\n"
            f"💰 مبلغ قابل پرداخت: {amount:,} تومان\n"
            "📌 وضعیت پرداخت: ثبت‌شده / پرداخت‌نشده"
        )

        remove_view_registration_state(
            admin_id
        )

        logger.info(
            "Views registered | order_channel=%s | views=%s | admin=%s",
            order_channel_id,
            views_count,
            admin_id
        )

        return True

    except Exception:

        logger.exception(
            "View registration failed."
        )

        bot.send_message(
            chat_id,
            "❌ هنگام ثبت تعداد سین خطایی رخ داد."
        )

        return True


# =====================================
# ثبت سین یک نوبت انتشار مجدد
# =====================================

def start_publication_view_registration(callback):

    callback_id = callback.get("id")
    sender = callback.get("from") or {}
    admin_id = sender.get("id")
    message = callback.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    data = callback.get("data", "")

    if not is_admin(admin_id):
        bot.answer_callback_query(
            callback_id,
            "⛔ فقط مدیران اجازه ثبت سین دارند.",
            True
        )
        return

    try:
        publication_id = int(data.split(":")[2])
    except (IndexError, TypeError, ValueError):
        bot.answer_callback_query(
            callback_id,
            "شناسه انتشار نامعتبر است.",
            True
        )
        return

    publication = get_channel_publication(publication_id)

    if not publication:
        bot.answer_callback_query(
            callback_id,
            "این نوبت انتشار پیدا نشد.",
            True
        )
        return

    if publication["published_at"] is None:
        bot.answer_callback_query(
            callback_id,
            "این نوبت واقعاً منتشر نشده و امکان ثبت سین ندارد.",
            True
        )
        return

    # جلوگیری از هم‌زمانی دو وضعیت ثبت سین برای یک مدیر.
    if get_view_registration_state(admin_id):
        bot.answer_callback_query(
            callback_id,
            "ابتدا ثبت سین انتشار اصلی قبلی را تمام کنید.",
            True
        )
        return

    if get_publication_view_registration_state(admin_id):
        bot.answer_callback_query(
            callback_id,
            "ابتدا ثبت سین انتشار مجدد قبلی را تمام کنید.",
            True
        )
        return

    original_record = get_channel_view_record(
        publication["order_channel_id"]
    )

    if not original_record or original_record["views_count"] is None:
        bot.answer_callback_query(
            callback_id,
            "ابتدا تعداد سین انتشار اصلی این تبلیغ را ثبت کنید.",
            True
        )
        return

    if publication["views_count"] is not None:
        bot.answer_callback_query(
            callback_id,
            "سین این نوبت انتشار قبلاً ثبت شده است.",
            True
        )
        return

    earlier_pending = any(
        item["id"] < publication_id
        and item["published_at"] is not None
        and item["views_count"] is None
        for item in get_channel_publications(
            publication["order_channel_id"]
        )
    )

    if earlier_pending:
        bot.answer_callback_query(
            callback_id,
            "ابتدا تعداد سین نوبت‌های انتشار قبلی را ثبت کنید.",
            True
        )
        return

    if chat_id is None or not save_publication_view_registration_state(
        admin_id,
        publication_id
    ):
        bot.answer_callback_query(
            callback_id,
            "شروع ثبت سین ناموفق بود.",
            True
        )
        return

    bot.answer_callback_query(
        callback_id,
        "درخواست ثبت سین فعال شد."
    )
    bot.send_message(
        chat_id,
        "📊 ثبت سین انتشار مجدد\n\n"
        f"📢 کانال: {publication['channel_title'] or 'بدون نام'}\n"
        f"🆔 سفارش: #{publication['order_id']}\n"
        f"🔁 نوبت انتشار: #{publication_id}\n\n"
        "لطفاً تعداد سین تجمعی این نوبت را ارسال کنید."
    )


def handle_publication_view_registration_message(
    admin_id,
    chat_id,
    text
):

    if not is_admin(admin_id):
        return False

    state = get_publication_view_registration_state(admin_id)

    if not state:
        return False

    normalized = normalize_digits(
        text.strip()
        .replace(",", "")
        .replace("٬", "")
        .replace("،", "")
        .replace(" ", "")
    )

    if not re.fullmatch(r"[0-9]+", normalized):
        bot.send_message(
            chat_id,
            "⚠️ مقدار نامعتبر است. فقط تعداد سین را به‌صورت عدد ارسال کنید."
        )
        return True

    views_count = int(normalized)

    try:
        result = register_publication_views(
            state["publication_id"],
            views_count,
            admin_id
        )

        if not result:
            bot.send_message(
                chat_id,
                "❌ ثبت سین انجام نشد؛ ممکن است قبلاً ثبت شده باشد."
            )
            remove_publication_view_registration_state(admin_id)
            return True

        publication = get_channel_publication(
            state["publication_id"]
        )

        if not publication:
            bot.send_message(
                chat_id,
                "⚠️ سین ثبت شد، اما اطلاعات انتشار برای نمایش پیدا نشد."
            )
        else:
            bot.send_message(
                chat_id,
                "✅ سین این نوبت با موفقیت ثبت شد.\n\n"
                f"📢 کانال: {publication['channel_title'] or 'بدون نام'}\n"
                f"🆔 سفارش: #{publication['order_id']}\n"
                f"📊 سین تجمعی اعلام‌شده: {result['views_count']:,}\n"
                f"➕ سین خالص این نوبت: {result['views_incremental']:,}\n"
                "💰 درآمد جداگانه‌ای برای انتشار مجدد ثبت نشد."
            )

        remove_publication_view_registration_state(admin_id)
        return True

    except Exception:
        logger.exception("Publication view registration failed.")
        bot.send_message(
            chat_id,
            "❌ هنگام ثبت سین انتشار مجدد خطایی رخ داد."
        )
        return True


# =====================================
# مدیریت پیام‌ها
# =====================================

def handle_message(message):

    chat = message.get("chat") or {}

    chat_id = chat.get("id")

    sender = message.get("from") or {}

    user_id = sender.get("id")

    if chat_id is None or user_id is None:
        return

    # کاربران بن‌شده بدون هیچ پاسخی مسدود می‌شوند.
    if ban_manager.is_banned(user_id):
        return

    # دریافت پیام‌های در انتظار مدیرت بن
    if ban_manager.handle_message(bot, message):
        return

    # =================================
    # سیستم همگانی
    # =================================

    if broadcast.handle_message(bot, message):
        return

    text = (
        message.get("text") or ""
    ).strip()

    # =================================
    # سیستم جوین اجباری
    # =================================

    if force_join.handle_message(bot, message):
        return

    # =================================
    # دستور شروع
    # =================================

    if text:

        command = text.split()[0].split("@")[0]

        if command == "/start":

            purchase.ensure_user(sender)

            show_main_menu(
                chat_id,
                user_id
            )

            return


    # =================================
    # دکمه‌های منوی اصلی
    # =================================

    if text == "🏠 صفحه اصلی":

        show_main_menu(
            chat_id,
            user_id
        )

        return

    # =================================
    # آمار مجموعه گسترده‌چی
    # =================================

    if network_statistics.handle_message(bot, message):
        return

    # =================================
    # پیگیری سفارش‌های کاربر
    # =================================

    handled = my_orders.handle_message(
        bot,
        message
    )

    if handled:
        return

    # =================================
    # پنل صاحب کانال
    # =================================

    if text == "📢 ثبت کانال":

        owner_panel.ensure_tables()

        owner_panel.show_owner_panel(
            bot,
            user_id,
            chat_id
        )

        return

    # =================================
    # خرید تبلیغات
    # =================================

    if text == "🛒 خرید تبلیغات":

        purchase.start_purchase(
            bot,
            user_id,
            chat_id
        )

        return

    # =================================
    # ارتباط با مدیریت
    # =================================

    if text == "📞 ارتباط با مدیریت":

        bot.send_message(
            chat_id,
            "📞 برای ارتباط با مدیریت از طریق آیدی زیر اقدام کنید.\n\n"
            "👤 آیدی مدیریت: @pv_ahzar"
        )

        return

    # =================================
    # راهنمای گسترده‌چی
    # =================================

    if text == "📚 راهنمای گسترده‌چی":

        bot.send_message(
            chat_id,
            """━━━━━━━━━━━━━━
👤 کاربران عادی | خریداران تبلیغات
🛒 ثبت سفارش تبلیغ
وارد بخش «خرید تبلیغات» شوید.
نوع تبلیغ و جزئیات سفارش را انتخاب کنید.
سفارش شما بررسی و برای پرداخت آماده می‌شود.
شما می‌توانید هزینه سفارش را به ۲ روش پرداخت کنید.
1.کارت به کارت
2.پاکت هدیه
⏱️ زمان اجرا در شرایط عادی، کل مراحل ثبت سفارش تا اجرای تبلیغ کمتر از ۱۰ دقیقه زمان می‌برد.
📢 تبلیغ شما در کانال‌های عضو گسترده‌چی منتشر شده و پس از پایان زمان سفارش، به شما اطلاع داده می‌شود.
وضعیت تبلیغ خود را می‌توانید از کانال اصلی [گسترده‌چی](ble.ir/join/8q5zj2jEnR) مشاهده کنید.
━━━━━━━━━━━━━━
📢 صاحبان کانال
اول از همه توجه داشته باشید که ربات ادمین کانالتونه و تمام مجوزها را دارد.
از بخش «ثبت کانال»، وارد پنل صاحب کانال شوید.
از قسمت «افزودن کانال جدید»، کانال خود را ثبت کنید.
ظرفیت روزانه تبلیغات کانال را مشخص کنید.
پس از ثبت، کانال توسط مدیریت بررسی و تأیید می‌شود.
بابت تبلیغات منتشرشده درآمد دریافت می‌کنید.
از پنل صاحب کانال می‌توانید درآمد، گزارش هفتگی و درخواست برداشت را مشاهده کنید.
━━━━━━━━━━━━━━"""
        )

        return

    # =================================
    # پنل مدیریت
    # =================================

    if text == "⚙️ پنل مدیریت":

        if not is_admin(user_id):

            bot.send_message(
                chat_id,
                "⛔ شما اجازه دسترسی به پنل مدیریت را ندارید."
            )

            return

        purchase.show_admin_panel(
            bot,
            chat_id
        )

        return

    # =================================
    # سیستم دریافت متن ریپلای تبلیغات
    # =================================

    if is_admin(user_id):

        handled = replies.handle_message(
            bot,
            message
        )

        if handled:
            return

    # =================================
    # پیام‌های سیستم تغییر بنر
    # =================================

    if is_admin(user_id):

        handled = banner_editor.handle_message(
            bot,
            message
        )

        if handled:
            return

    # =================================
    # ثبت تعداد سین انتشار مجدد توسط مدیر
    # =================================

    if is_admin(user_id):

        handled = handle_publication_view_registration_message(
            user_id,
            chat_id,
            text
        )

        if handled:
            return

    # =================================
    # ثبت تعداد سین توسط مدیر
    # =================================

    if is_admin(user_id):

        handled = handle_view_registration_message(
            message,
            user_id,
            chat_id,
            text
        )

        if handled:
            return

    # =================================
    # پیام‌های مدیریت کدهای تخفیف
    # =================================

    if is_admin(user_id):

        handled = discount_admin.handle_message(
            bot,
            message
        )

        if handled:
            return

    # =================================
    # پیام‌های پنل مدیریت خرید
    # =================================

    if is_admin(user_id):

        handled = purchase.handle_admin_message(
            bot,
            message
        )

        if handled:
            return

    # =================================
    # پیام‌های مربوط به خرید
    # =================================

    handled = purchase.handle_message(
        bot,
        message
    )

    if handled:
        return

    # =================================
    # پیام‌های پنل صاحب کانال
    # =================================

    handled = owner_panel.handle_message(
        bot,
        prepare_owner_message(message)
    )

    if handled:
        return

    # =================================
    # سیستم ثبت کانال فعلی
    # =================================

    register.handle_message(
        bot,
        message
    )


# =====================================
# مدیریت دکمه‌ها
# =====================================

def handle_callback(callback):

    data = callback.get("data", "")

    callback_message = (
        callback.get("message") or {}
    )

    chat = (
        callback_message.get("chat") or {}
    )

    chat_id = chat.get("id")

    sender = (
        callback.get("from") or {}
    )

    user_id = sender.get("id")

    if chat_id is None or user_id is None:
        return

    # کاربران بن‌شده حتی از طریق دکمه‌های قدیمی هم دسترسی ندارند.
    if ban_manager.is_banned(user_id):
        return

    if data.startswith("ban:"):
        ban_manager.handle_callback(bot, callback)
        return

    # =================================
    # سیستم همگانی
    # =================================

    if data.startswith("broadcast:"):

        broadcast.handle_callback(
            bot,
            callback
        )

        return

    # =================================
    # سیستم جوین اجباری
    # =================================

    if data.startswith("force_join:"):

        handled = force_join.handle_callback(
            bot,
            callback
        )

        if handled:
            return

    # =================================
    # پیگیری سفارش‌های کاربر
    # =================================

    if data.startswith("myorders:"):

        my_orders.handle_callback(
            bot,
            callback
        )

        return

    # =================================
    # ثبت سین انتشار مجدد
    # =================================

    if data.startswith("views:publication:"):

        start_publication_view_registration(
            callback
        )

        return

    # =================================
    # ثبت سین کانال
    # =================================

    if data.startswith("views:register:"):

        start_view_registration(
            callback
        )

        return

    # =================================
    # سیستم انتشار تبلیغات شمارشی
    # =================================

    if data.startswith("counting:"):

        counting.handle_callback(
            bot,
            callback
        )

        return

    # =================================
    # پنل صاحب کانال
    # =================================

    if data.startswith("ownerpanel:"):

        owner_panel.handle_callback(
            bot,
            prepare_owner_callback(callback)
        )

        return

    # =================================
    # سیستم ریپلای تبلیغات
    # =================================

    if data.startswith("adreply:"):

        if not is_admin(user_id):

            bot.answer_callback_query(
                callback.get("id"),
                "⛔ شما اجازه ارسال ریپلای را ندارید.",
                True
            )

            return

        replies.handle_callback(
            bot,
            callback
        )

        return

    # =================================
    # پنل مدیریت تبلیغات
    # =================================

    if data.startswith("adpanel:"):

        if not is_admin(user_id):

            bot.answer_callback_query(
                callback.get("id"),
                "⛔ شما اجازه دسترسی به پنل تبلیغات را ندارید.",
                True
            )

            return

        panel.handle_callback(
            bot,
            callback
        )

        return

    # =================================
    # ورود به پنل اصلی مدیریت تخفیف
    # =================================

    if data == "admin:discounts":

        if not is_admin(user_id):

            bot.answer_callback_query(
                callback.get("id"),
                "⛔ شما اجازه دسترسی به مدیریت تخفیف را ندارید.",
                True
            )

            return

        discount_admin.show_discount_panel(
            bot,
            chat_id,
            user_id
        )

        return

    # =================================
    # دکمه‌های داخلی پنل تخفیف
    # =================================

    if data.startswith("discount_admin:"):

        if not is_admin(user_id):

            bot.answer_callback_query(
                callback.get("id"),
                "⛔ شما اجازه دسترسی به مدیریت تخفیف را ندارید.",
                True
            )

            return

        discount_admin.handle_callback(
            bot,
            callback
        )

        return

    # =================================
    # پنل مدیریت اصلی
    # =================================

    if data.startswith("admin:"):

        if not is_admin(user_id):

            bot.answer_callback_query(
                callback.get("id"),
                "⛔ شما اجازه دسترسی به پنل مدیریت را ندارید.",
                True
            )

            return

        purchase.handle_admin_callback(
            bot,
            callback
        )

        return

    # =================================
    # دکمه‌های خرید تبلیغات
    # =================================

    if data.startswith("buy:"):

        purchase.handle_callback(
            bot,
            callback
        )

        return

    # =================================
    # سایر دکمه‌ها مربوط به ثبت کانال
    # =================================

    register.handle_callback(
        bot,
        callback
    )


# =====================================
# مدیریت آپدیت‌های بله
# =====================================

def handle_update(update):

    message = update.get("message")

    if message:

        handle_message(message)

        return

    callback = update.get("callback_query")

    if callback:

        handle_callback(callback)


# =====================================
# بررسی خودکار تبلیغات منقضی‌شده
# =====================================

def run_cleanup():

    try:

        cleanup.check_expired_ads(bot)

    except Exception:

        logger.exception(
            "Automatic advertising cleanup error"
        )


# =====================================
# اجرای ربات
# =====================================

def main():

    logger.info("Starting GostardeChi...")

    init_db()

    # ساخت جدول‌های سیستم مسدودسازی کاربران
    ban_manager.ensure_tables()

    # ساخت جدول‌های موردنیاز پنل صاحب کانال
    owner_panel.ensure_tables()

    # ساخت جدول‌های سیستم ریپلای تبلیغات
    replies.ensure_tables()

    # دریافت اولیه آمار شبکه
    try:

        network_statistics.refresh_statistics(
            force=True
        )

        logger.info(
            "Network statistics initialized."
        )

    except Exception:

        logger.exception(
            "Initial network statistics refresh failed."
        )

    offset = None

    next_cleanup_time = 0

    logger.info("Bot is running.")

    while True:

        try:

            current_time = time.monotonic()

            # =================================
            # بروزرسانی دوره‌ای آمار شبکه
            # =================================

            try:

                network_statistics.refresh_if_needed()

            except Exception:

                logger.exception(
                    "Network statistics refresh error."
                )

            # =================================
            # پاک‌سازی تبلیغات منقضی‌شده
            # =================================

            if current_time >= next_cleanup_time:

                run_cleanup()

                next_cleanup_time = (
                    time.monotonic() + CLEANUP_INTERVAL
                )

            updates = bot.get_updates(
                offset=offset,
                timeout=20
            )

            if updates is None:

                time.sleep(2)

                continue

            for update in updates:

                try:

                    handle_update(update)

                except Exception:

                    logger.exception(
                        "Update processing error"
                    )

                finally:

                    update_id = update.get("update_id")

                    if update_id is not None:

                        offset = update_id + 1

        except KeyboardInterrupt:

            logger.info("Bot stopped.")

            break

        except Exception:

            logger.exception(
                "Main loop error"
            )

            time.sleep(3)


# =====================================
# شروع برنامه
# =====================================

if __name__ == "__main__":

    main()
 