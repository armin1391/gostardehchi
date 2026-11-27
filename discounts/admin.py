
# ==============================================
# پنل مدیریت کدهای تخفیف
# گسترده‌چی
# ==============================================

import logging
import re

from datetime import datetime, timezone

from config import ADMIN_IDS

from discounts import handler as discount_handler


# ==============================================
# تنظیم گزارش‌ها
# ==============================================

logger = logging.getLogger("GostardeChi.Discounts")


# ==============================================
# وضعیت مراحل ساخت کد تخفیف
# ==============================================

ADMIN_STATES = {}


# ==============================================
# تنظیمات
# ==============================================

DISCOUNT_PREFIX = "discount_admin:"

ALLOWED_DISCOUNTS = (5, 10, 15, 20, 25)

EXPIRY_OPTIONS = {
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "6": 6,
    "24": 24
}

PAGE_SIZE = 8


# ==============================================
# بررسی مدیر بودن
# ==============================================

def is_admin(user_id):

    try:

        return int(user_id) in [
            int(admin_id)
            for admin_id in ADMIN_IDS
        ]

    except (TypeError, ValueError):

        return False


# ==============================================
# تبدیل اعداد فارسی و عربی
# ==============================================

def normalize_digits(value):

    translation = str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
        "01234567890123456789"
    )

    return str(value).translate(translation)


# ==============================================
# ساخت کیبورد
# ==============================================

def make_keyboard(rows):

    return {
        "inline_keyboard": rows
    }


# ==============================================
# ساخت دکمه
# ==============================================

def make_button(text, callback_data):

    return {
        "text": text,
        "callback_data": callback_data
    }


# ==============================================
# ارسال پیام
# ==============================================

def send_message(
    bot,
    chat_id,
    text,
    keyboard=None
):

    try:

        if keyboard is None:

            bot.send_message(
                chat_id,
                text
            )

        else:

            bot.send_message(
                chat_id,
                text,
                reply_markup=keyboard
            )

        return True

    except Exception:

        logger.exception(
            "Sending discount admin message failed."
        )

        return False


# ==============================================
# پاسخ به callback
# ==============================================

def answer_callback(
    bot,
    callback_id,
    text=None,
    show_alert=False
):

    if not callback_id:
        return

    try:

        bot.answer_callback_query(
            callback_id,
            text or "",
            show_alert
        )

    except Exception:

        logger.exception(
            "Discount callback answer failed."
        )


# ==============================================
# دریافت اطلاعات callback
# ==============================================

def get_callback_info(callback):

    sender = callback.get("from") or {}

    message = callback.get("message") or {}

    chat = message.get("chat") or {}

    return {
        "admin_id": sender.get("id"),
        "chat_id": chat.get("id"),
        "callback_id": callback.get("id"),
        "data": callback.get("data", "")
    }


# ==============================================
# ذخیره وضعیت مدیر
# ==============================================

def set_state(admin_id, state, data=None):

    ADMIN_STATES[int(admin_id)] = {
        "state": state,
        "data": data or {}
    }


# ==============================================
# دریافت وضعیت مدیر
# ==============================================

def get_state(admin_id):

    try:

        return ADMIN_STATES.get(
            int(admin_id)
        )

    except (TypeError, ValueError):

        return None


# ==============================================
# حذف وضعیت مدیر
# ==============================================

def clear_state(admin_id):

    try:

        ADMIN_STATES.pop(
            int(admin_id),
            None
        )

    except (TypeError, ValueError):

        pass


# ==============================================
# فرمت مبلغ
# ==============================================

def format_money(value):

    try:

        return f"{int(value):,}"

    except (ValueError, TypeError):

        return "0"


# ==============================================
# نمایش تاریخ
# ==============================================

def format_datetime(value):

    if not value:
        return "بدون انقضا"

    try:

        date = datetime.fromisoformat(
            str(value)
        )

        if date.tzinfo is None:

            date = date.replace(
                tzinfo=timezone.utc
            )

        return date.strftime(
            "%Y-%m-%d  %H:%M UTC"
        )

    except (ValueError, TypeError):

        return str(value)


# ==============================================
# دریافت نام وضعیت کد
# ==============================================

def get_status_text(stats):

    if not stats["is_active"]:

        return "🔴 غیرفعال"

    if stats["expired"]:

        return "⌛ منقضی‌شده"

    if (
        stats["max_uses"] > 0
        and stats["remaining_uses"] == 0
    ):

        return "⛔ ظرفیت تکمیل‌شده"

    return "🟢 فعال"


# ==============================================
# دکمه ورود به پنل تخفیف
# ==============================================

def get_panel_button():

    return make_button(
        "🎁 مدیریت کدهای تخفیف",
        "admin:discounts"
    )


# ==============================================
# نمایش پنل اصلی تخفیف
# ==============================================

def show_discount_panel(
    bot,
    chat_id,
    admin_id
):

    if not is_admin(admin_id):

        send_message(
            bot,
            chat_id,
            "⛔ شما اجازه دسترسی به این بخش را ندارید."
        )

        return

    clear_state(admin_id)

    keyboard = make_keyboard([

        [
            make_button(
                "🎁 ساخت کد تخفیف",
                DISCOUNT_PREFIX + "create"
            )
        ],

        [
            make_button(
                "📋 مشاهده کدهای تخفیف",
                DISCOUNT_PREFIX + "list:0"
            )
        ],

        [
            make_button(
                "🔄 بروزرسانی فهرست",
                DISCOUNT_PREFIX + "list:0"
            )
        ]

    ])

    send_message(
        bot,
        chat_id,
        "🎁 پنل مدیریت کدهای تخفیف\n\n"
        "از این بخش می‌توانید کد تخفیف جدید بسازید "
        "یا کدهای قبلی را مدیریت کنید.\n\n"
        "📌 کدهای ساخته‌شده به‌صورت خودکار در کانال منتشر نمی‌شوند.",
        keyboard
    )


# ==============================================
# شروع ساخت کد تخفیف
# ==============================================

def start_create_discount(
    bot,
    chat_id,
    admin_id
):

    if not is_admin(admin_id):
        return

    set_state(
        admin_id,
        "discount_percent"
    )

    rows = []

    for percent in ALLOWED_DISCOUNTS:

        rows.append([
            make_button(
                f"{percent}٪ تخفیف",
                DISCOUNT_PREFIX + f"percent:{percent}"
            )
        ])

    rows.append([
        make_button(
            "❌ انصراف",
            DISCOUNT_PREFIX + "cancel"
        )
    ])

    send_message(
        bot,
        chat_id,
        "🎁 ساخت کد تخفیف\n\n"
        "مرحله ۱ از ۳\n\n"
        "درصد تخفیف موردنظر را انتخاب کنید:",
        make_keyboard(rows)
    )


# ==============================================
# انتخاب درصد تخفیف
# ==============================================

def select_discount_percent(
    bot,
    chat_id,
    admin_id,
    percent
):

    if not is_admin(admin_id):
        return

    try:

        percent = int(percent)

    except (TypeError, ValueError):

        answer_callback(
            bot,
            None,
            "درصد نامعتبر است.",
            True
        )

        return

    if percent not in ALLOWED_DISCOUNTS:

        send_message(
            bot,
            chat_id,
            "درصد تخفیف انتخاب‌شده معتبر نیست."
        )

        return

    set_state(
        admin_id,
        "discount_uses",
        {
            "discount_percent": percent
        }
    )

    keyboard = make_keyboard([

        [
            make_button(
                "♾ نامحدود",
                DISCOUNT_PREFIX + "uses:unlimited"
            )
        ],

        [
            make_button(
                "🔢 تعداد دلخواه",
                DISCOUNT_PREFIX + "uses:custom"
            )
        ],

        [
            make_button(
                "🔙 بازگشت",
                DISCOUNT_PREFIX + "create"
            )
        ],

        [
            make_button(
                "❌ انصراف",
                DISCOUNT_PREFIX + "cancel"
            )
        ]

    ])

    send_message(
        bot,
        chat_id,
        "🎁 درصد تخفیف: "
        f"{percent}٪\n\n"
        "مرحله ۲ از ۳\n\n"
        "سقف استفاده از این کد را انتخاب کنید:",
        keyboard
    )


# ==============================================
# انتخاب سقف استفاده
# ==============================================

def select_discount_uses(
    bot,
    chat_id,
    admin_id,
    max_uses
):

    if not is_admin(admin_id):
        return

    state = get_state(admin_id)

    if (
        not state
        or state["state"] != "discount_uses"
    ):

        send_message(
            bot,
            chat_id,
            "⚠️ مرحله ساخت کد منقضی شده است. دوباره شروع کنید."
        )

        return

    if max_uses == "custom":

        set_state(
            admin_id,
            "discount_custom_uses",
            state["data"]
        )

        send_message(
            bot,
            chat_id,
            "🔢 تعیین سقف استفاده\n\n"
            "تعداد دفعات مجاز استفاده از کد را ارسال کنید.\n\n"
            "مثال: 50"
        )

        return

    if max_uses == "unlimited":

        max_uses = 0

    else:

        try:

            max_uses = int(max_uses)

        except (TypeError, ValueError):

            send_message(
                bot,
                chat_id,
                "تعداد استفاده نامعتبر است."
            )

            return

    if max_uses < 0:

        send_message(
            bot,
            chat_id,
            "تعداد استفاده نمی‌تواند منفی باشد."
        )

        return

    data = dict(state["data"])

    data["max_uses"] = max_uses

    set_state(
        admin_id,
        "discount_expiry",
        data
    )

    show_expiry_options(
        bot,
        chat_id,
        admin_id
    )


# ==============================================
# نمایش گزینه‌های اعتبار
# ==============================================

def show_expiry_options(
    bot,
    chat_id,
    admin_id
):

    state = get_state(admin_id)

    if (
        not state
        or state["state"] != "discount_expiry"
    ):

        return

    data = state["data"]

    percent = data["discount_percent"]

    max_uses = data["max_uses"]

    uses_text = (
        "نامحدود"
        if max_uses == 0
        else f"{max_uses:,} بار"
    )

    rows = []

    for hours in (1, 2, 3, 4, 5, 6, 24):

        label = (
            "۲۴ ساعت"
            if hours == 24
            else f"{hours} ساعت"
        )

        rows.append([
            make_button(
                label,
                DISCOUNT_PREFIX + f"expiry:{hours}"
            )
        ])

    rows.append([
        make_button(
            "♾ بدون انقضا",
            DISCOUNT_PREFIX + "expiry:none"
        )
    ])

    rows.append([
        make_button(
            "🔙 بازگشت",
            DISCOUNT_PREFIX + "back:uses"
        )
    ])

    rows.append([
        make_button(
            "❌ انصراف",
            DISCOUNT_PREFIX + "cancel"
        )
    ])

    send_message(
        bot,
        chat_id,
        "🎁 تنظیمات کد تخفیف\n\n"
        f"📊 درصد تخفیف: {percent}٪\n"
        f"🔢 سقف استفاده: {uses_text}\n\n"
        "مرحله ۳ از ۳\n\n"
        "مدت اعتبار کد را انتخاب کنید.\n"
        "اعتبار از لحظه ساخت کد محاسبه می‌شود:",
        make_keyboard(rows)
    )


# ==============================================
# دریافت تعداد دلخواه استفاده
# ==============================================

def handle_custom_uses_message(
    bot,
    message,
    admin_id,
    chat_id,
    text
):

    state = get_state(admin_id)

    if (
        not state
        or state["state"] != "discount_custom_uses"
    ):

        return False

    normalized = normalize_digits(
        text.strip()
        .replace(",", "")
        .replace("٬", "")
        .replace("،", "")
        .replace(" ", "")
    )

    if not re.fullmatch(
        r"[0-9]+",
        normalized
    ):

        send_message(
            bot,
            chat_id,
            "⚠️ تعداد واردشده معتبر نیست.\n\n"
            "لطفاً فقط یک عدد صحیح مثبت ارسال کنید."
        )

        return True

    max_uses = int(normalized)

    if max_uses <= 0:

        send_message(
            bot,
            chat_id,
            "⚠️ تعداد استفاده باید بیشتر از صفر باشد."
        )

        return True

    data = dict(state["data"])

    data["max_uses"] = max_uses

    set_state(
        admin_id,
        "discount_expiry",
        data
    )

    show_expiry_options(
        bot,
        chat_id,
        admin_id
    )

    return True


# ==============================================
# انتخاب مدت اعتبار و ساخت کد
# ==============================================

def create_discount_from_state(
    bot,
    chat_id,
    admin_id,
    expires_hours
):

    if not is_admin(admin_id):
        return

    state = get_state(admin_id)

    if (
        not state
        or state["state"] != "discount_expiry"
    ):

        send_message(
            bot,
            chat_id,
            "⚠️ مرحله ساخت کد معتبر نیست. دوباره شروع کنید."
        )

        return

    data = state["data"]

    discount_percent = data.get(
        "discount_percent"
    )

    max_uses = data.get(
        "max_uses"
    )

    try:

        result = discount_handler.create_discount_code(
            discount_percent=discount_percent,
            max_uses=max_uses,
            expires_hours=expires_hours,
            created_by=admin_id
        )

        if not result.get("success"):

            send_message(
                bot,
                chat_id,
                "❌ ساخت کد تخفیف انجام نشد.\n\n"
                f"خطا: {result.get('error', 'unknown')}"
            )

            return

        clear_state(admin_id)

        show_created_discount(
            bot,
            chat_id,
            result
        )

    except Exception:

        logger.exception(
            "Creating discount code failed."
        )

        send_message(
            bot,
            chat_id,
            "❌ هنگام ساخت کد تخفیف خطایی رخ داد.\n"
            "لطفاً گزارش خطای ربات را بررسی کنید."
        )


# ==============================================
# نمایش کد ساخته‌شده
# ==============================================

def show_created_discount(
    bot,
    chat_id,
    result
):

    max_uses = int(
        result["max_uses"]
    )

    uses_text = (
        "نامحدود"
        if max_uses == 0
        else f"{max_uses:,} بار"
    )

    expiry_text = format_datetime(
        result["expires_at"]
    )

    code = result["code"]

    text = (
        "✅ کد تخفیف با موفقیت ساخته شد.\n\n"
        "━━━━━━━━━━━━━━\n"
        f"🎁 کد تخفیف: {code}\n"
        f"📊 درصد تخفیف: {result['discount_percent']}٪\n"
        f"🔢 سقف استفاده: {uses_text}\n"
        f"⌛ اعتبار تا: {expiry_text}\n"
        "📌 تعداد مصرف‌شده: ۰\n"
        "━━━━━━━━━━━━━━\n\n"
        "کد بالا آماده انتشار است.\n"
        "می‌توانید آن را به‌صورت دستی در کانال منتشر کنید."
    )

    keyboard = make_keyboard([

        [
            make_button(
                "📋 مشاهده همه کدها",
                DISCOUNT_PREFIX + "list:0"
            )
        ],

        [
            make_button(
                "🎁 ساخت کد جدید",
                DISCOUNT_PREFIX + "create"
            )
        ],

        [
            make_button(
                "🔙 پنل مدیریت تخفیف",
                DISCOUNT_PREFIX + "open"
            )
        ]

    ])

    send_message(
        bot,
        chat_id,
        text,
        keyboard
    )


# ==============================================
# نمایش فهرست کدهای تخفیف
# ==============================================

def show_discount_list(
    bot,
    chat_id,
    admin_id,
    page=0
):

    if not is_admin(admin_id):
        return

    try:

        page = max(
            0,
            int(page)
        )

    except (ValueError, TypeError):

        page = 0

    offset = page * PAGE_SIZE

    try:

        codes = discount_handler.get_all_discount_codes(
            limit=PAGE_SIZE + 1,
            offset=offset
        )

        has_next = len(codes) > PAGE_SIZE

        codes = codes[:PAGE_SIZE]

        if not codes and page > 0:

            show_discount_list(
                bot,
                chat_id,
                admin_id,
                page - 1
            )

            return

        if not codes:

            keyboard = make_keyboard([

                [
                    make_button(
                        "🎁 ساخت اولین کد تخفیف",
                        DISCOUNT_PREFIX + "create"
                    )
                ],

                [
                    make_button(
                        "🔙 بازگشت",
                        DISCOUNT_PREFIX + "open"
                    )
                ]

            ])

            send_message(
                bot,
                chat_id,
                "📋 هنوز هیچ کد تخفیفی ساخته نشده است.",
                keyboard
            )

            return

        text = (
            "📋 فهرست کدهای تخفیف\n\n"
            "برای مشاهده جزئیات و مدیریت هر کد، "
            "روی دکمه مربوط به آن بزنید.\n\n"
            "━━━━━━━━━━━━━━\n"
        )

        rows = []

        for item in codes:

            stats = discount_handler.get_discount_stats(
                item["id"]
            )

            if not stats:
                continue

            status = get_status_text(stats)

            if stats["max_uses"] == 0:

                usage_text = (
                    f"{stats['used_count']} مصرف "
                    "/ نامحدود"
                )

            else:

                usage_text = (
                    f"{stats['used_count']} مصرف "
                    f"/ {stats['max_uses']} ظرفیت"
                )

            text += (
                f"\n🎁 {stats['code']}\n"
                f"📊 تخفیف: {stats['discount_percent']}٪\n"
                f"📌 وضعیت: {status}\n"
                f"🔢 مصرف: {usage_text}\n"
                "──────────────\n"
            )

            rows.append([
                make_button(
                    stats["code"],
                    DISCOUNT_PREFIX + f"detail:{stats['id']}"
                )
            ])

        navigation = []

        if page > 0:

            navigation.append(
                make_button(
                    "⬅️ صفحه قبل",
                    DISCOUNT_PREFIX + f"list:{page - 1}"
                )
            )

        if has_next:

            navigation.append(
                make_button(
                    "صفحه بعد ➡️",
                    DISCOUNT_PREFIX + f"list:{page + 1}"
                )
            )

        if navigation:
            rows.append(navigation)

        rows.append([
            make_button(
                "🎁 ساخت کد جدید",
                DISCOUNT_PREFIX + "create"
            )
        ])

        rows.append([
            make_button(
                "🔙 پنل مدیریت تخفیف",
                DISCOUNT_PREFIX + "open"
            )
        ])

        send_message(
            bot,
            chat_id,
            text,
            make_keyboard(rows)
        )

    except Exception:

        logger.exception(
            "Showing discount list failed."
        )

        send_message(
            bot,
            chat_id,
            "❌ دریافت فهرست کدهای تخفیف با خطا مواجه شد."
        )


# ==============================================
# نمایش جزئیات یک کد
# ==============================================

def show_discount_detail(
    bot,
    chat_id,
    admin_id,
    discount_id
):

    if not is_admin(admin_id):
        return

    try:

        stats = discount_handler.get_discount_stats(
            discount_id
        )

        if not stats:

            send_message(
                bot,
                chat_id,
                "❌ کد تخفیف موردنظر پیدا نشد."
            )

            return

        if stats["max_uses"] == 0:

            remaining_text = "نامحدود"

        else:

            remaining_text = (
                f"{stats['remaining_uses']:,} بار"
            )

        reserved_text = (
            f"{stats['reserved_count']:,} بار"
        )

        used_text = (
            f"{stats['used_count']:,} بار"
        )

        released_text = (
            f"{stats['released_count']:,} بار"
        )

        uses_limit = (
            "نامحدود"
            if stats["max_uses"] == 0
            else f"{stats['max_uses']:,} بار"
        )

        status = get_status_text(stats)

        text = (
            "🎁 جزئیات کد تخفیف\n\n"
            "━━━━━━━━━━━━━━\n"
            f"کد: {stats['code']}\n"
            f"درصد تخفیف: {stats['discount_percent']}٪\n"
            f"وضعیت: {status}\n"
            "━━━━━━━━━━━━━━\n\n"
            f"🔢 سقف استفاده: {uses_limit}\n"
            f"✅ مصرف قطعی: {used_text}\n"
            f"⏳ رزرو فعال: {reserved_text}\n"
            f"↩️ رزرو آزادشده: {released_text}\n"
            f"📌 ظرفیت باقی‌مانده: {remaining_text}\n\n"
            f"⌛ تاریخ انقضا: {format_datetime(stats['expires_at'])}\n"
            f"🕒 تاریخ ساخت: {format_datetime(stats['created_at'])}"
        )

        if stats["is_active"]:

            toggle_text = "🔴 غیرفعال کردن کد"

            toggle_action = "off"

        else:

            toggle_text = "🟢 فعال کردن کد"

            toggle_action = "on"

        keyboard = make_keyboard([

            [
                make_button(
                    toggle_text,
                    DISCOUNT_PREFIX
                    + f"toggle:{stats['id']}:{toggle_action}"
                )
            ],

            [
                make_button(
                    "🔄 بروزرسانی",
                    DISCOUNT_PREFIX + f"detail:{stats['id']}"
                )
            ],

            [
                make_button(
                    "📋 بازگشت به فهرست",
                    DISCOUNT_PREFIX + "list:0"
                )
            ],

            [
                make_button(
                    "🔙 پنل مدیریت تخفیف",
                    DISCOUNT_PREFIX + "open"
                )
            ]

        ])

        send_message(
            bot,
            chat_id,
            text,
            keyboard
        )

    except Exception:

        logger.exception(
            "Showing discount details failed."
        )

        send_message(
            bot,
            chat_id,
            "❌ دریافت جزئیات کد تخفیف ناموفق بود."
        )


# ==============================================
# فعال یا غیرفعال کردن کد
# ==============================================

def toggle_discount(
    bot,
    chat_id,
    admin_id,
    discount_id,
    action
):

    if not is_admin(admin_id):
        return

    if action not in ("on", "off"):
        return

    active = action == "on"

    try:

        success = discount_handler.set_discount_active(
            discount_id,
            active
        )

        if not success:

            send_message(
                bot,
                chat_id,
                "❌ تغییر وضعیت کد انجام نشد."
            )

            return

        message = (
            "🟢 کد تخفیف فعال شد."
            if active
            else "🔴 کد تخفیف غیرفعال شد."
        )

        send_message(
            bot,
            chat_id,
            message
        )

        show_discount_detail(
            bot,
            chat_id,
            admin_id,
            discount_id
        )

    except Exception:

        logger.exception(
            "Toggling discount code failed."
        )

        send_message(
            bot,
            chat_id,
            "❌ هنگام تغییر وضعیت کد خطایی رخ داد."
        )


# ==============================================
# انصراف از ساخت کد
# ==============================================

def cancel_discount_creation(
    bot,
    chat_id,
    admin_id
):

    clear_state(admin_id)

    send_message(
        bot,
        chat_id,
        "❌ عملیات ساخت کد تخفیف لغو شد.",
        make_keyboard([

            [
                make_button(
                    "🔙 پنل مدیریت تخفیف",
                    DISCOUNT_PREFIX + "open"
                )
            ]

        ])
    )


# ==============================================
# مدیریت callbackهای پنل تخفیف
# ==============================================

def handle_callback(bot, callback):

    info = get_callback_info(callback)

    admin_id = info["admin_id"]

    chat_id = info["chat_id"]

    callback_id = info["callback_id"]

    data = info["data"]

    if not data.startswith(DISCOUNT_PREFIX):
        return False

    if not is_admin(admin_id):

        answer_callback(
            bot,
            callback_id,
            "⛔ فقط مدیران اجازه دسترسی دارند.",
            True
        )

        return True

    if chat_id is None:

        answer_callback(
            bot,
            callback_id,
            "شناسه گفتگو دریافت نشد.",
            True
        )

        return True

    action = data[len(DISCOUNT_PREFIX):]

    answer_callback(
        bot,
        callback_id
    )

    # =================================
    # باز کردن پنل
    # =================================

    if action == "open":

        show_discount_panel(
            bot,
            chat_id,
            admin_id
        )

        return True

    # =================================
    # شروع ساخت کد
    # =================================

    if action == "create":

        start_create_discount(
            bot,
            chat_id,
            admin_id
        )

        return True

    # =================================
    # انتخاب درصد
    # =================================

    if action.startswith("percent:"):

        try:

            percent = int(
                action.split(":")[1]
            )

        except (IndexError, ValueError):

            send_message(
                bot,
                chat_id,
                "درصد انتخاب‌شده نامعتبر است."
            )

            return True

        select_discount_percent(
            bot,
            chat_id,
            admin_id,
            percent
        )

        return True

    # =================================
    # انتخاب سقف استفاده
    # =================================

    if action.startswith("uses:"):

        value = action.split(":", 1)[1]

        if value not in ("unlimited", "custom"):

            return True

        select_discount_uses(
            bot,
            chat_id,
            admin_id,
            value
        )

        return True

    # =================================
    # انتخاب اعتبار
    # =================================

    if action.startswith("expiry:"):

        value = action.split(":", 1)[1]

        if value == "none":

            expires_hours = None

        else:

            try:

                expires_hours = int(value)

            except ValueError:

                return True

            if expires_hours not in EXPIRY_OPTIONS.values():

                return True

        create_discount_from_state(
            bot,
            chat_id,
            admin_id,
            expires_hours
        )

        return True

    # =================================
    # بازگشت به انتخاب سقف استفاده
    # =================================

    if action == "back:uses":

        state = get_state(admin_id)

        if not state:
            return True

        data = state["data"]

        set_state(
            admin_id,
            "discount_uses",
            {
                "discount_percent": data["discount_percent"]
            }
        )

        select_discount_uses(
            bot,
            chat_id,
            admin_id,
            "custom"
        )

        return True

    # =================================
    # مشاهده فهرست کدها
    # =================================

    if action.startswith("list:"):

        try:

            page = int(
                action.split(":")[1]
            )

        except (IndexError, ValueError):

            page = 0

        show_discount_list(
            bot,
            chat_id,
            admin_id,
            page
        )

        return True

    # =================================
    # مشاهده جزئیات کد
    # =================================

    if action.startswith("detail:"):

        try:

            discount_id = int(
                action.split(":")[1]
            )

        except (IndexError, ValueError):

            send_message(
                bot,
                chat_id,
                "شناسه کد تخفیف نامعتبر است."
            )

            return True

        show_discount_detail(
            bot,
            chat_id,
            admin_id,
            discount_id
        )

        return True

    # =================================
    # تغییر وضعیت کد
    # =================================

    if action.startswith("toggle:"):

        parts = action.split(":")

        if len(parts) != 3:
            return True

        try:

            discount_id = int(parts[1])

        except ValueError:

            return True

        toggle_discount(
            bot,
            chat_id,
            admin_id,
            discount_id,
            parts[2]
        )

        return True

    # =================================
    # لغو عملیات
    # =================================

    if action == "cancel":

        cancel_discount_creation(
            bot,
            chat_id,
            admin_id
        )

        return True

    return True


# ==============================================
# مدیریت پیام‌های مراحل ساخت کد
# ==============================================

def handle_message(bot, message):

    chat = message.get("chat") or {}

    sender = message.get("from") or {}

    chat_id = chat.get("id")

    admin_id = sender.get("id")

    if chat_id is None or admin_id is None:
        return False

    if not is_admin(admin_id):
        return False

    text = (
        message.get("text") or ""
    ).strip()

    state = get_state(admin_id)

    if not state:
        return False

    if state["state"] == "discount_custom_uses":

        return handle_custom_uses_message(
            bot,
            message,
            admin_id,
            chat_id,
            text
        )

    return False


# ==============================================
# تست مستقیم فایل
# ==============================================

if __name__ == "__main__":

    print(
        "GostardeChi discount admin loaded successfully."
    )
