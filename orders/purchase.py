# ==========================================
# خرید تبلیغات و پنل مدیریت - گسترده‌چی
# ==========================================

import json
import re

from database.database import (
    connect,
    get_setting,
    set_setting,
    get_prices
)

from config import ADMIN_IDS, MAIN_CHANNEL_ID

from discounts import handler as discount_handler


# ==========================================
# تنظیمات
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

DISTRIBUTION_NAMES = {
    "all": "تمام کانال‌های انتخاب‌شده توسط مدیریت",
    "top": "یک کانال با بالاترین بازدید"
}

PRICE_NAMES = {
    "member_10_price": "قیمت هر ۱۰ ممبر",
    "member_15_price": "قیمت هر ۱۵ ممبر",
    "member_20_price": "قیمت هر ۲۰ ممبر",
    "member_25_price": "قیمت هر ۲۵ ممبر",
    "member_50_price": "قیمت هر ۵۰ ممبر",
    "member_100_price": "قیمت هر ۱۰۰ ممبر",
    "hourly_last_price": "قیمت هر ساعت پست آخر",
    "hourly_free_price": "قیمت هر ساعت پست آزاد",
    "views_last_per_1000": "قیمت هر ۱۰۰۰ سین پست آخر",
    "views_free_per_1000": "قیمت هر ۱۰۰۰ سین پست آزاد",

    # تعرفه تبلیغات جدید
    "counting_5_price": "قیمت تبلیغات شمارشی ۵ دقیقه",
    "counting_10_price": "قیمت تبلیغات شمارشی ۱۰ دقیقه",
    "night_price": "قیمت تبلیغات شبانه",

    # دستمزد صاحبان کانال
    "channel_view_price_per_1000": "دستمزد هر ۱۰۰۰ سین صاحبان کانال"
}


# ==========================================
# اطلاعات پرداخت
# ==========================================

try:
    import config

    PAYMENT_CARD = getattr(config, "PAYMENT_CARD", "")
    PAYMENT_CARD_NAME = getattr(config, "PAYMENT_CARD_NAME", "")

except Exception:

    config = None
    PAYMENT_CARD = ""
    PAYMENT_CARD_NAME = ""


# ==========================================
# ابزارهای عمومی
# ==========================================

def is_admin(user_id):

    try:
        return int(user_id) in [
            int(item) for item in ADMIN_IDS
        ]

    except (TypeError, ValueError):
        return False


PURCHASE_ENABLED_KEY = "purchase_enabled"

PURCHASE_CLOSED_MESSAGE = (
    "⏳ فعلاً امکان ثبت سفارش تبلیغات وجود نداره!\n\n"
    "ظرفیت‌های فعلی تکمیل شدن و باید کمی صبر کنی.\n\n"
    "چند دقیقه دیگه دوباره سر بزن، \n"
    "و تبلیغتو رزرو کن! ❤️"
)


def is_purchase_enabled():
    value = get_setting(
        PURCHASE_ENABLED_KEY,
        "1"
    )

    return str(value).strip().lower() not in (
        "0",
        "false",
        "off",
        "no"
    )


def send_purchase_closed_message(bot, chat_id):
    bot.send_message(
        chat_id,
        PURCHASE_CLOSED_MESSAGE
    )


def keyboard(rows):

    return {
        "inline_keyboard": rows
    }


def button(text, callback_data):

    return {
        "text": text,
        "callback_data": callback_data
    }


def money(amount):

    return f"{int(amount):,} تومان"


def price_suffix(price):

    try:
        amount = int(price or 0)
    except (TypeError, ValueError):
        amount = 0

    if amount <= 0:
        return ""

    return f" | {money(amount)}"


def answer_callback(bot, callback, text=None, alert=False):

    callback_id = callback.get("id")

    if not callback_id:
        return

    try:

        bot.answer_callback_query(
            callback_id,
            text,
            alert
        )

    except Exception as error:

        print("Callback error:", error)


# ==========================================
# مدیریت وضعیت کاربران
# ==========================================

def get_state(user_id):

    conn = connect()

    try:

        row = conn.execute(
            """
            SELECT step, data_json
            FROM user_states
            WHERE user_id = ?
            """,
            (user_id,)
        ).fetchone()

        if not row:
            return None, {}

        try:

            data = json.loads(
                row["data_json"] or "{}"
            )

        except Exception:

            data = {}

        return row["step"], data

    finally:

        conn.close()


def set_state(user_id, step, data=None):

    conn = connect()

    try:

        conn.execute(
            """
            INSERT INTO user_states (
                user_id,
                step,
                data_json
            )
            VALUES (?, ?, ?)

            ON CONFLICT(user_id)
            DO UPDATE SET
                step = excluded.step,
                data_json = excluded.data_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                user_id,
                step,
                json.dumps(
                    data or {},
                    ensure_ascii=False
                )
            )
        )

        conn.commit()

    finally:

        conn.close()


def clear_state(user_id):

    conn = connect()

    try:

        conn.execute(
            """
            DELETE FROM user_states
            WHERE user_id = ?
            """,
            (user_id,)
        )

        conn.commit()

    finally:

        conn.close()


# ==========================================
# ثبت یا بروزرسانی کاربر
# ==========================================

def ensure_user(user):

    user_id = user.get("id")

    if user_id is None:
        return

    conn = connect()

    try:

        conn.execute(
            """
            INSERT INTO users (
                user_id,
                first_name,
                username
            )
            VALUES (?, ?, ?)

            ON CONFLICT(user_id)
            DO UPDATE SET
                first_name = excluded.first_name,
                username = excluded.username
            """,
            (
                user_id,
                user.get("first_name", ""),
                user.get("username", "")
            )
        )

        conn.commit()

    finally:

        conn.close()

# ==========================================
# اطمینان از ثبت کاربر با شناسه
# ==========================================

def ensure_user_id(user_id):

    if user_id is None:
        return

    conn = connect()

    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO users (
                user_id,
                first_name,
                username
            )
            VALUES (?, ?, ?)
            """,
            (user_id, "", "")
        )

        conn.commit()

    finally:
        conn.close()

# ==========================================
# اطلاعات سفارش
# ==========================================

def get_order(order_id):

    if not order_id:
        return None

    conn = connect()

    try:

        return conn.execute(
            """
            SELECT
                orders.*,
                orders.payment_reference AS receipt_photo,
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

        conn.close()


# ==========================================
# بروزرسانی سفارش
# ==========================================

def update_order(order_id, values):

    allowed = {
        "status",
        "payment_status",
        "payment_reference",
        "admin_note",
        "main_channel_message_id",
        "main_channel_banner_message_id",
        "reviewed_by",
        "reviewed_at"
    }

    fields = []
    params = []

    for key, value in values.items():

        if key not in allowed:
            continue

        fields.append(f"{key} = ?")
        params.append(value)

    if not fields:
        return False

    fields.append("updated_at = CURRENT_TIMESTAMP")
    params.append(order_id)

    conn = connect()

    try:

        cursor = conn.execute(
            f"""
            UPDATE orders
            SET {", ".join(fields)}
            WHERE id = ?
            """,
            params
        )

        conn.commit()

        return cursor.rowcount > 0

    finally:

        conn.close()


# ==========================================
# دریافت شناسه پیام منتشرشده
# ==========================================

def get_sent_message_id(result):

    if not isinstance(result, dict):
        return None

    if isinstance(result.get("result"), dict):

        return result["result"].get("message_id")

    return result.get("message_id")


# ==========================================
# حذف پیام از کانال اصلی
# ==========================================

def delete_main_channel_message(bot, message_id):

    if not message_id:
        return False

    try:

        result = bot.delete_message(
            chat_id=MAIN_CHANNEL_ID,
            message_id=message_id
        )

        return bool(result)

    except Exception as error:

        print(
            "Main Channel Delete Error:",
            error
        )

        return False


# ==========================================
# انتشار بنر و اطلاعات سفارش در کانال اصلی
# ==========================================

def publish_ad_to_main_channel(bot, order):

    if not MAIN_CHANNEL_ID:

        print("Main Channel Error: MAIN_CHANNEL_ID is empty")
        return None

    if not order:

        print("Main Channel Error: order not found")
        return None

    order_id = order["id"]

    ad_type = order["ad_type"]

    ad_photo = order["ad_photo"]
    ad_text = (order["ad_text"] or "").strip()
    ad_caption = (order["ad_caption"] or "").strip()

    # ----------------------------------
    # مرحله اول: ارسال بنر یا لینک
    # ----------------------------------

    banner_result = None

    # تبلیغات شمارشی بنر ندارد.
    # لینک عضویت مشتری به عنوان پیام اولیه منتشر می‌شود.

    if ad_type == "counting":

        join_link = (
            order["join_link"] or ""
        ).strip()

        if not join_link:

            print(
                f"Main Channel Error: counting join link missing ({order_id})"
            )

            return None

        try:

            banner_result = bot.send_message(
                MAIN_CHANNEL_ID,
                join_link
            )

        except Exception as error:

            print(
                f"Main Channel Counting Link Error ({order_id}): {error}"
            )

            return None

    elif ad_photo:

        banner_result = send_photo(
            bot,
            MAIN_CHANNEL_ID,
            ad_photo,
            caption=ad_caption or None
        )

    elif ad_text:

        try:

            banner_result = bot.send_message(
                MAIN_CHANNEL_ID,
                ad_text
            )

        except Exception as error:

            print(
                f"Main Channel Text Error ({order_id}): {error}"
            )

            return None

    else:

        print(
            f"Main Channel Error: banner is empty for order {order_id}"
        )

        return None

    if not banner_result:

        print(
            f"Main Channel Error: banner publication failed for order {order_id}"
        )

        return None

    banner_message_id = get_sent_message_id(
        banner_result
    )

    if banner_message_id is None:

        print(
            f"Main Channel Error: banner message ID missing for order {order_id}"
        )

        return None

    # ----------------------------------
    # مرحله دوم: تعیین نوع تبلیغ
    # ----------------------------------

    if ad_type == "members":

        ad_type_text = (
            f"{order['target_members']} ممبر تضمینی"
        )

    elif ad_type == "hourly":

        post_name = POST_NAMES.get(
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

        ad_type_text = (
            f"تبلیغات شمارشی "
            f"{order['counting_duration_minutes']} دقیقه‌ای"
        )

    elif ad_type == "night":

        ad_type_text = "تبلیغات شبانه"

    else:

        ad_type_text = "نامشخص"

    # ----------------------------------
    # مرحله سوم: ساخت پیام اطلاعات سفارش
    # ----------------------------------

    bot_username = "gostardechi_bot"

    if config:

        bot_username = getattr(
            config,
            "BOT_USERNAME",
            bot_username
        )

    bot_username = bot_username.lstrip("@")

    info_text = (
        f"سفارش شماره: #{order_id}\n"
        f"نوع: {ad_type_text}\n"
        "وضعیت: #درحال‌انجام\n\n"
        "جهت ثبت سفارش 👇\n"
        f"@{bot_username}"
    )

    # ----------------------------------
    # مرحله چهارم: ارسال پیام اطلاعات
    # ----------------------------------

    try:

        info_result = bot.send_message(
            MAIN_CHANNEL_ID,
            info_text
        )

    except Exception as error:

        print(
            f"Main Channel Info Error ({order_id}): {error}"
        )

        info_result = None

    if not info_result:

        print(
            f"Main Channel Error: info publication failed for order {order_id}"
        )

        delete_main_channel_message(
            bot,
            banner_message_id
        )

        return None

    # ----------------------------------
    # مرحله پنجم: دریافت شناسه پیام اطلاعات
    # ----------------------------------

    info_message_id = get_sent_message_id(
        info_result
    )

    if info_message_id is None:

        print(
            f"Main Channel Error: info message ID missing for order {order_id}"
        )

        delete_main_channel_message(
            bot,
            banner_message_id
        )

        return None

    # ----------------------------------
    # مرحله ششم: خروجی نهایی
    # ----------------------------------

    return {
        "banner": banner_result,
        "info": info_result,
        "banner_message_id": banner_message_id,
        "info_message_id": info_message_id
    }


# ==========================================
# بررسی لینک عضویت بله
# ==========================================

def valid_join_link(link):

    link = link.strip()

    # لینک عضویت بله
    join_pattern = (
        r"^(?:https?://)?"
        r"ble\.ir/join/"
        r"[A-Za-z0-9_-]+/?$"
    )

    # آیدی کانال
    username_pattern = (
        r"^@[A-Za-z0-9_]{5,}$"
    )

    return bool(
        re.fullmatch(join_pattern, link, re.IGNORECASE)
        or re.fullmatch(username_pattern, link)
    )


# ==========================================
# محاسبه قیمت
# ==========================================

def calculate_price(data):

    prices = get_prices()

    ad_type = data.get("ad_type")

    if ad_type == "members":

        count = int(
            data.get("target_members", 0)
        )

        member_price_keys = {
            10: "member_10_price",
            15: "member_15_price",
            20: "member_20_price",
            25: "member_25_price",
            50: "member_50_price",
            100: "member_100_price"
        }

        price_key = member_price_keys.get(count)

        if price_key is None:
            return None

        price = prices.get(price_key, 0)

        if price <= 0:
            return None

        return price

    if ad_type == "hourly":

        duration = int(
            data.get("duration_hours", 0)
        )

        post_type = data.get("post_type")

        if duration not in [1, 2, 3]:
            return None

        if post_type == "last":

            price = prices.get(
                "hourly_last_price", 0
            )

        elif post_type == "free":

            price = prices.get(
                "hourly_free_price", 0
            )

        else:

            return None

        if price <= 0:
            return None

        return price * duration

    if ad_type == "views":

        views = int(
            data.get("target_views", 0)
        )

        post_type = data.get("post_type")

        if views not in range(1000, 7000, 1000):
            return None

        if post_type == "last":

            price = prices.get(
                "views_last_per_1000", 0
            )

        elif post_type == "free":

            price = prices.get(
                "views_free_per_1000", 0
            )

        else:

            return None

        if price <= 0:
            return None

        return price * (views // 1000)

    # تبلیغات شمارشی

    if ad_type == "counting":

        duration = int(
            data.get("counting_duration_minutes", 0)
        )

        if duration == 5:

            price = prices.get(
                "counting_5_price", 0
            )

        elif duration == 10:

            price = prices.get(
                "counting_10_price", 0
            )

        else:

            return None

        if price <= 0:
            return None

        return price

    # تبلیغات شبانه

    if ad_type == "night":

        price = prices.get(
            "night_price", 0
        )

        if price <= 0:
            return None

        return price

    return None


# ==========================================
# شروع خرید
# ==========================================

def start_purchase(bot, user_id, chat_id):

    if not is_purchase_enabled():
        send_purchase_closed_message(
            bot,
            chat_id
        )
        return

    ensure_user_id(user_id)

    set_state(
        user_id,
        "buy_type",
        {}
    )

    bot.send_message(
        chat_id,
        "🛍 خرید تبلیغات گسترده‌چی\n\n"
        "نوع تبلیغ موردنظرت رو انتخاب کن:",
        reply_markup=keyboard([
            [button("👥 ممبر تضمینی", "buy:type:members")],
            [button("⏰ تبلیغات ساعتی", "buy:type:hourly")],
            [button("👁 تبلیغات بازدیدی", "buy:type:views")],
            [button("🎯 تبلیغات شمارشی", "buy:type:counting")],
            [button("🌙 تبلیغات شبانه", "buy:type:night")],
            [button("❌ لغو خرید", "buy:cancel")]
        ])
    )


# ==========================================
# منوهای انتخاب
# ==========================================

def show_members(bot, chat_id):

    prices = get_prices()

    bot.send_message(
        chat_id,
        "تعداد ممبر تضمینی رو انتخاب کن:",
        reply_markup=keyboard([
            [button(f"۱۰ ممبر تضمینی{price_suffix(prices.get('member_10_price'))}", "buy:members:10")],
            [button(f"۱۵ ممبر تضمینی{price_suffix(prices.get('member_15_price'))}", "buy:members:15")],
            [button(f"۲۰ ممبر تضمینی{price_suffix(prices.get('member_20_price'))}", "buy:members:20")],
            [button(f"۲۵ ممبر تضمینی{price_suffix(prices.get('member_25_price'))}", "buy:members:25")],
            [button(f"۵۰ ممبر تضمینی{price_suffix(prices.get('member_50_price'))}", "buy:members:50")],
            [button(f"۱۰۰ ممبر تضمینی{price_suffix(prices.get('member_100_price'))}", "buy:members:100")],
            [button("❌ لغو خرید", "buy:cancel")]
        ])
    )

def show_post_type(bot, chat_id, ad_type=None):

    prices = get_prices()

    if ad_type == "hourly":
        last_price = prices.get("hourly_last_price", 0)
        free_price = prices.get("hourly_free_price", 0)
    elif ad_type == "views":
        last_price = prices.get("views_last_per_1000", 0)
        free_price = prices.get("views_free_per_1000", 0)
    else:
        last_price = 0
        free_price = 0

    bot.send_message(
        chat_id,
        "نوع انتشار تبلیغ رو انتخاب کن:",
        reply_markup=keyboard([
            [button(f"📌 پست آخر{price_suffix(last_price)}", "buy:post:last")],
            [button(f"📝 پست آزاد{price_suffix(free_price)}", "buy:post:free")],
            [button("❌ لغو خرید", "buy:cancel")]
        ])
    )


def show_distribution(bot, chat_id, ad_type=None):

    night_price_suffix = ""

    if ad_type == "night":
        prices = get_prices()
        night_price_suffix = price_suffix(
            prices.get("night_price", 0)
        )

    bot.send_message(
        chat_id,
        "تبلیغت در چه محدوده‌ای منتشر بشه؟",
        reply_markup=keyboard([
            [
                button(
                    f"تمام کانال‌های انتخاب‌شده{night_price_suffix}",
                    "buy:distribution:all"
                )
            ],
            [
                button(
                    f"یک کانال با بالاترین بازدید{night_price_suffix}",
                    "buy:distribution:top"
                )
            ],
            [button("❌ لغو خرید", "buy:cancel")]
        ])
    )


def show_duration(bot, chat_id):

    bot.send_message(
        chat_id,
        "مدت تبلیغ رو انتخاب کن:",
        reply_markup=keyboard([
            [
                button("۱ ساعت", "buy:duration:1"),
                button("۲ ساعت", "buy:duration:2"),
                button("۳ ساعت", "buy:duration:3")
            ],
            [button("❌ لغو خرید", "buy:cancel")]
        ])
    )


def show_counting_duration(bot, chat_id):

    prices = get_prices()

    bot.send_message(
        chat_id,
        "⏱ مدت تبلیغات شمارشی رو انتخاب کن:",
        reply_markup=keyboard([
            [
                button(
                    f"۵ دقیقه{price_suffix(prices.get('counting_5_price'))}",
                    "buy:counting_duration:5"
                )
            ],
            [
                button(
                    f"۱۰ دقیقه{price_suffix(prices.get('counting_10_price'))}",
                    "buy:counting_duration:10"
                )
            ],
            [
                button(
                    "❌ لغو خرید",
                    "buy:cancel"
                )
            ]
        ])
    )


def show_views(bot, chat_id):

    rows = []

    for number in range(1, 7):

        rows.append([
            button(
                f"{number} کا سین",
                f"buy:views:{number * 1000}"
            )
        ])

    rows.append([
        button("❌ لغو خرید", "buy:cancel")
    ])

    bot.send_message(
        chat_id,
        "تعداد بازدید موردنظرت رو انتخاب کن:",
        reply_markup=keyboard(rows)
    )


# ==========================================
# درخواست لینک عضویت
# ==========================================

def ask_join_link(bot, chat_id):

    bot.send_message(
        chat_id,
        "🔗 لینک عضویت کانالت رو ارسال کن.\n\n"
        "نمونه:\n"
        "ble.ir/join/DhrtHYiCN5",
        reply_markup=keyboard([
            [button("❌ لغو خرید", "buy:cancel")]
        ])
    )


# ==========================================
# درخواست بنر
# ==========================================

def ask_banner(bot, chat_id):

    bot.send_message(
        chat_id,
        "🖼 حالا بنر تبلیغاتی رو ارسال کن.\n\n"
        "می‌تونی عکس یا متن تبلیغاتی بفرستی.",
        reply_markup=keyboard([
            [button("❌ لغو خرید", "buy:cancel")]
        ])
    )


# ==========================================
# ذخیره سفارش
# ==========================================

def save_order(user_id, data, price):

    conn = connect()

    try:

        cursor = conn.cursor()

        cursor.execute(
            """
            INSERT INTO orders (
                customer_id,
                ad_text,
                service_type,
                target_views,
                total_price,
                status,
                ad_type,
                post_type,
                distribution_type,
                join_link,
                target_members,
                duration_hours,
                ad_photo,
                ad_caption,
                payment_status,
                counting_duration_minutes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                data.get("banner_text", ""),
                data.get("ad_type"),
                data.get("target_views", 0),
                price,
                "awaiting_price_confirmation",
                data.get("ad_type"),
                data.get("post_type"),
                data.get("distribution_type"),
                data.get("join_link"),
                data.get("target_members", 0),
                data.get("duration_hours", 0),
                data.get("ad_photo"),
                data.get("banner_caption", ""),
                "unpaid",
                data.get("counting_duration_minutes", 0)
            )
        )

        order_id = cursor.lastrowid

        conn.commit()

        return order_id

    finally:

        conn.close()


# ==========================================
# ثبت سفارش و نمایش قیمت
# ==========================================

def finish_purchase(bot, user_id, chat_id, data):

    # اگر مدیریت هنگام تکمیل فرم، خرید را خاموش کرده باشد،
    # سفارش جدید ساخته نمی‌شود؛ سفارش‌های قبلی دست‌نخورده می‌مانند.
    if not is_purchase_enabled():
        clear_state(user_id)
        send_purchase_closed_message(
            bot,
            chat_id
        )
        return

    price = calculate_price(data)

    if price is None or price <= 0:

        bot.send_message(
            chat_id,
            "⚠️ تعرفه این نوع تبلیغ هنوز توسط مدیریت تنظیم نشده.\n\n"
            "لطفاً با مدیریت تماس بگیر."
        )

        clear_state(user_id)

        return

    order_id = save_order(
        user_id,
        data,
        price
    )

    clear_state(user_id)

    show_order_price(
        bot,
        chat_id,
        order_id,
        data,
        price
    )


# ==========================================
# نمایش خلاصه سفارش و قیمت
# ==========================================

def order_summary(data):

    text = (
        f"نوع: "
        f"{AD_NAMES.get(data.get('ad_type'), 'نامشخص')}\n"
    )

    if data.get("target_members"):

        text += (
            f"تعداد: {data['target_members']} ممبر تضمینی\n"
        )

    if data.get("target_views"):

        text += (
            f"تعداد: {data['target_views']:,} سین\n"
        )

    if data.get("duration_hours"):

        text += (
            f"مدت: {data['duration_hours']} ساعت\n"
        )

    if data.get("counting_duration_minutes"):

        text += (
            f"مدت تبلیغ: "
            f"{data['counting_duration_minutes']} دقیقه\n"
        )

    if data.get("post_type"):

        text += (
            f"نوع پست: "
            f"{POST_NAMES.get(data['post_type'])}\n"
        )

    if data.get("distribution_type"):

        text += (
            "محدوده انتشار: "
            f"{DISTRIBUTION_NAMES.get(data['distribution_type'])}\n"
        )

    return text


# ==========================================
# نمایش خلاصه سفارش و قیمت
# ==========================================

def show_order_price(bot, chat_id, order_id, data, price):

    order = get_order(order_id)

    if not order:
        bot.send_message(
            chat_id,
            "❌ سفارش پیدا نشد."
        )
        return

    original_price = order["original_price"] or price
    discount_code = order["discount_code"]
    discount_percent = order["discount_percent"] or 0
    discount_amount = order["discount_amount"] or 0
    final_price = order["total_price"]

    text = (
        "✅ سفارش شما آماده شد.\n\n"
        f"شماره سفارش: {order_id}\n"
        f"{order_summary(data)}\n"
    )

    if discount_code:

        text += (
            f"💰 مبلغ اصلی: {money(original_price)}\n"
            f"🎁 کد تخفیف: {discount_code}\n"
            f"📉 درصد تخفیف: {discount_percent}٪\n"
            f"💵 مبلغ تخفیف: {money(discount_amount)}\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"✅ مبلغ نهایی: {money(final_price)}\n\n"
        )

    else:

        text += (
            f"💰 مبلغ نهایی: {money(final_price)}\n\n"
        )

    text += "آیا مبلغ سفارش رو تأیید می‌کنی؟"

    rows = []

    if not discount_code:

        rows.append([
            button(
                "🎁 وارد کردن کد تخفیف",
                f"buy:discount:{order_id}"
            )
        ])

    rows.extend([
        [
            button(
                "✅ تأیید مبلغ",
                f"buy:confirm:{order_id}"
            )
        ],
        [
            button(
                "❌ رد مبلغ",
                f"buy:reject:{order_id}"
            )
        ],
        [
            button("لغو خرید", "buy:cancel")
        ]
    ])

    bot.send_message(
        chat_id,
        text,
        reply_markup=keyboard(rows)
    )


# ==========================================
# نمایش اطلاعات پرداخت
# ==========================================

def show_payment_info(bot, chat_id, order_id):

    order = get_order(order_id)

    if not order:

        bot.send_message(
            chat_id,
            "سفارش پیدا نشد."
        )

        return

    if not PAYMENT_CARD:

        bot.send_message(
            chat_id,
            "⚠️ اطلاعات پرداخت هنوز توسط مدیریت تنظیم نشده.\n\n"
            "لطفاً کمی بعد دوباره تلاش کن یا با مدیریت تماس بگیر.",
            reply_markup=keyboard([
                [button("❌ لغو خرید", "buy:cancel")]
            ])
        )

        return

    text = "💳 اطلاعات پرداخت سفارش\n\n"

    if order["discount_code"]:

        text += (
            f"مبلغ اصلی: {money(order['original_price'])}\n"
            f"کد تخفیف: {order['discount_code']}\n"
            f"درصد تخفیف: {order['discount_percent']}٪\n"
            f"مبلغ تخفیف: {money(order['discount_amount'])}\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"💰 مبلغ قابل پرداخت: {money(order['total_price'])}\n"
        )

    else:

        text += (
            f"💰 مبلغ: {money(order['total_price'])}\n"
        )

    if order["ad_type"] == "members":

        text += (
            "نوع: ممبر تضمینی\n"
            f"تعداد: {order['target_members']} ممبر\n"
        )

    elif order["ad_type"] == "hourly":

        text += (
            "نوع: تبلیغات ساعتی\n"
            f"مدت: {order['duration_hours']} ساعت\n"
            f"نوع پست: "
            f"{POST_NAMES.get(order['post_type'], 'نامشخص')}\n"
        )

    elif order["ad_type"] == "views":

        text += (
            "نوع: تبلیغات بازدیدی\n"
            f"تعداد: {order['target_views']:,} سین\n"
            f"نوع پست: "
            f"{POST_NAMES.get(order['post_type'], 'نامشخص')}\n"
        )

    elif order["ad_type"] == "counting":

        text += (
            "نوع: تبلیغات شمارشی\n"
            f"مدت: {order['counting_duration_minutes']} دقیقه\n"
        )

    elif order["ad_type"] == "night":

        text += (
            "نوع: تبلیغات شبانه\n"
            "زمان انتشار: ۲۲ تا ۹ صبح\n"
        )

    text += (
        "\n💳 مبلغ رو به شماره کارت زیر واریز کن:\n\n"
        f"{PAYMENT_CARD}\n"
    )

    if PAYMENT_CARD_NAME:

        text += (
            f"\nبه نام: {PAYMENT_CARD_NAME}\n"
        )

    text += (
        "\n📸 بعد از واریز، حتماً از رسید پرداخت "
        "اسکرین‌شات بگیر.\n\n"
        "سپس روی دکمه «واریز کردم» بزن و تصویر رسید رو ارسال کن."
    )

    bot.send_message(
        chat_id,
        text,
        reply_markup=keyboard([
            [
                button(
                    "✅ واریز کردم",
                    f"buy:paid:{order_id}"
                )
            ],
            [button("❌ لغو خرید", "buy:cancel")]
        ])
    )


# ==========================================
# ارسال عکس از طریق API بله
# ==========================================

def send_photo(
    bot,
    chat_id,
    photo,
    caption=None,
    reply_markup=None
):

    if not photo:

        print(
            "Photo Error: empty photo file_id"
        )

        return None

    try:

        result = bot.send_photo(
            chat_id=chat_id,
            photo=photo,
            caption=caption,
            reply_markup=reply_markup
        )

        if not result:

            print(
                f"Photo API failed for chat {chat_id}"
            )

        return result

    except Exception as error:

        print(
            f"Photo Sending Exception ({chat_id}): {error}"
        )

        return None


# ==========================================
# گزارش سفارش برای ادمین
# ==========================================

def order_report(order):

    text = (
        "🧾 رسید پرداخت سفارش گسترده‌چی\n\n"
        f"شماره سفارش: {order['id']}\n"
        f"شناسه مشتری: {order['customer_id']}\n"
        f"نام مشتری: {order['first_name'] or 'نامشخص'}\n"
        f"آیدی مشتری: @{order['username'] or 'ندارد'}\n\n"
        f"نوع تبلیغ: "
        f"{AD_NAMES.get(order['ad_type'], 'نامشخص')}\n"
    )

    if order["target_members"]:

        text += (
            f"تعداد ممبر: {order['target_members']}\n"
        )

    if order["target_views"]:

        text += (
            f"تعداد سین: {order['target_views']:,}\n"
        )

    if order["duration_hours"]:

        text += (
            f"مدت: {order['duration_hours']} ساعت\n"
        )

    if order["counting_duration_minutes"]:

        text += (
            f"مدت شمارشی: "
            f"{order['counting_duration_minutes']} دقیقه\n"
        )

    if order["post_type"]:

        text += (
            f"نوع پست: "
            f"{POST_NAMES.get(order['post_type'], 'نامشخص')}\n"
        )

    if order["distribution_type"]:

        text += (
            "محدوده انتشار: "
            f"{DISTRIBUTION_NAMES.get(order['distribution_type'], 'نامشخص')}\n"
        )

    if order["join_link"]:

        text += (
            f"لینک عضویت: {order['join_link']}\n"
        )

        text += "\n"

    if order["discount_code"]:

        text += (
            f"💰 مبلغ اصلی: {money(order['original_price'])}\n"
            f"🎁 کد تخفیف: {order['discount_code']}\n"
            f"📉 درصد تخفیف: {order['discount_percent']}٪\n"
            f"💵 مبلغ تخفیف: {money(order['discount_amount'])}\n"
            f"✅ مبلغ نهایی: {money(order['total_price'])}\n"
        )

    else:

        text += (
            f"💰 مبلغ سفارش: {money(order['total_price'])}\n"
        )

    text += (
        f"وضعیت پرداخت: {order['payment_status']}\n"
        f"وضعیت سفارش: {order['status']}\n"
    )

    if order["ad_text"]:

        text += (
            f"\nمتن تبلیغ:\n{order['ad_text'][:500]}\n"
        )

    if order["ad_caption"]:

        text += (
            f"\nتوضیحات عکس تبلیغ:\n"
            f"{order['ad_caption'][:500]}\n"
        )

    return text


# ==========================================
# ارسال رسید و گزارش سفارش به ادمین‌ها
# ==========================================

def notify_admins_receipt(bot, order):

    if not order:

        print(
            "Admin Notification Error: order not found"
        )

        return

    report = order_report(order)

    order_id = order["id"]

    markup = keyboard([
        [
            button(
                "✅ تأیید تبلیغ",
                f"admin:order:approve:{order_id}"
            )
        ],
        [
            button(
                "✉️ ارسال پیام به کاربر",
                f"admin:order:reply:{order_id}"
            )
        ],
        [
            button(
                "❌ رد تبلیغ",
                f"admin:order:reject:{order_id}"
            )
        ]
    ])

    receipt_id = (
        order["receipt_photo"]
        or order["payment_reference"]
    )

    if not ADMIN_IDS:

        print(
            "Admin Notification Error: ADMIN_IDS is empty"
        )

        return

    for admin_id in ADMIN_IDS:

        try:
            admin_id = int(admin_id)
        except (TypeError, ValueError):
            print("Invalid admin ID:", admin_id)
            continue

        print(
            f"Sending order {order_id} to admin {admin_id}"
        )

        photo_sent = False

        if receipt_id:

            photo_result = send_photo(
                bot,
                admin_id,
                receipt_id,
                caption="🧾 تصویر رسید پرداخت سفارش "
                        f"شماره {order_id}"
            )

            if photo_result:
                photo_sent = True

        else:

            print(
                f"Receipt file_id missing for order {order_id}"
            )

        if not photo_sent:

            report_text = (
                "⚠️ تصویر رسید ارسال نشد.\n\n"
                + report
            )

        else:

            report_text = report

        try:

            report_result = bot.send_message(
                admin_id,
                report_text,
                reply_markup=markup
            )

            if not report_result:

                print(
                    f"Order report failed for admin {admin_id}"
                )

        except Exception as error:

            print(
                f"Order report error ({admin_id}): {error}"
            )

        ad_photo = order["ad_photo"]

        if ad_photo:

            try:

                send_photo(
                    bot,
                    admin_id,
                    ad_photo,
                    caption="🖼 بنر تبلیغاتی سفارش "
                            f"شماره {order_id}"
                )

            except Exception as error:

                print(
                    f"Ad photo error ({admin_id}): {error}"
                )

        print(
            f"Admin notification finished: {admin_id}"
        )


# ==========================================
# لغو خرید
# ==========================================

def cancel_purchase(user_id):

    step, data = get_state(user_id)

    order_id = data.get("order_id")

    if order_id:

        order = get_order(order_id)

        if (
            order
            and order["customer_id"] == user_id
        ):

            if order["status"] in [
                "awaiting_payment",
                "awaiting_price_confirmation"
            ]:

                update_order(
                    order_id,
                    {
                        "status": "cancelled"
                    }
                )

                discount_handler.release_discount_usage(
                    order_id
                )

    clear_state(user_id)


# ==========================================
# مدیریت دکمه‌های خرید
# ==========================================

def handle_callback(bot, callback):

    callback_data = callback.get("data", "")

    user = callback.get("from") or {}
    user_id = user.get("id")

    message = callback.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")

    if user_id is None or chat_id is None:
        return
        
    ensure_user(user)

    answer_callback(bot, callback)

    if callback_data == "buy:cancel":

        cancel_purchase(user_id)

        bot.send_message(
            chat_id,
            "❌ فرایند خرید لغو شد."
        )

        return

    step, data = get_state(user_id)

    # ----------------------------------
    # انتخاب نوع تبلیغ
    # ----------------------------------

    if callback_data.startswith("buy:type:"):

        ad_type = callback_data.split(":")[-1]

        if ad_type not in AD_NAMES:
            return

        data = {
            "ad_type": ad_type
        }

        if ad_type == "members":

            set_state(
                user_id,
                "buy_members",
                data
            )

            show_members(bot, chat_id)

        elif ad_type == "counting":

            set_state(
                user_id,
                "buy_counting_duration",
                data
            )

            show_counting_duration(
                bot,
                chat_id
            )

        elif ad_type == "night":

            set_state(
                user_id,
                "buy_distribution",
                data
            )

            show_distribution(
                bot,
                chat_id,
                "night"
            )

        else:

            set_state(
                user_id,
                "buy_post_type",
                data
            )

            show_post_type(bot, chat_id, ad_type)

        return

    # ----------------------------------
    # انتخاب مدت تبلیغ شمارشی
    # ----------------------------------

    if callback_data.startswith("buy:counting_duration:"):

        if step != "buy_counting_duration":
            return

        try:

            duration = int(
                callback_data.split(":")[-1]
            )

        except ValueError:

            return

        if duration not in [5, 10]:
            return

        data["counting_duration_minutes"] = duration

        set_state(
            user_id,
            "buy_distribution",
            data
        )

        show_distribution(
            bot,
            chat_id
        )

        return

    # ----------------------------------
    # انتخاب تعداد ممبر
    # ----------------------------------

    if callback_data.startswith("buy:members:"):

        if step != "buy_members":
            return

        try:

            count = int(
                callback_data.split(":")[-1]
            )

        except ValueError:

            return

        if count not in [10, 15, 20, 25, 50, 100]:
            return

        data["target_members"] = count

        set_state(
            user_id,
            "buy_join_link",
            data
        )

        ask_join_link(bot, chat_id)

        return

    # ----------------------------------
    # انتخاب نوع پست
    # ----------------------------------

    if callback_data.startswith("buy:post:"):

        if step != "buy_post_type":
            return

        post_type = callback_data.split(":")[-1]

        if post_type not in POST_NAMES:
            return

        data["post_type"] = post_type

        set_state(
            user_id,
            "buy_distribution",
            data
        )

        show_distribution(bot, chat_id)

        return

    # ----------------------------------
    # انتخاب محدوده انتشار
    # ----------------------------------

    if callback_data.startswith("buy:distribution:"):

        if step != "buy_distribution":
            return

        distribution = callback_data.split(":")[-1]

        if distribution not in DISTRIBUTION_NAMES:
            return

        data["distribution_type"] = distribution

        if data["ad_type"] == "hourly":

            set_state(
                user_id,
                "buy_duration",
                data
            )

            show_duration(bot, chat_id)

        elif data["ad_type"] == "views":

            set_state(
                user_id,
                "buy_views",
                data
            )

            show_views(bot, chat_id)

        elif data["ad_type"] == "counting":

            set_state(
                user_id,
                "buy_join_link",
                data
            )

            ask_join_link(
                bot,
                chat_id
            )

        elif data["ad_type"] == "night":

            set_state(
                user_id,
                "buy_banner",
                data
            )

            ask_banner(
                bot,
                chat_id
            )

        return

    # ----------------------------------
    # انتخاب مدت تبلیغ ساعتی
    # ----------------------------------

    if callback_data.startswith("buy:duration:"):

        if step != "buy_duration":
            return

        try:

            duration = int(
                callback_data.split(":")[-1]
            )

        except ValueError:

            return

        if duration not in [1, 2, 3]:
            return

        data["duration_hours"] = duration

        set_state(
            user_id,
            "buy_banner",
            data
        )

        ask_banner(bot, chat_id)

        return

    # ----------------------------------
    # انتخاب تعداد بازدید
    # ----------------------------------

    if callback_data.startswith("buy:views:"):

        if step != "buy_views":
            return

        try:

            views = int(
                callback_data.split(":")[-1]
            )

        except ValueError:

            return

        if views not in range(1000, 7000, 1000):
            return

        data["target_views"] = views

        set_state(
            user_id,
            "buy_banner",
            data
        )

        ask_banner(bot, chat_id)

        return
        
    # ==================================
    # ورود کد تخفیف
    # ==================================

    if callback_data.startswith("buy:discount:"):

        try:
            order_id = int(
                callback_data.split(":")[-1]
            )
        except ValueError:
            return

        order = get_order(order_id)

        if (
            not order
            or int(order["customer_id"]) != int(user_id)
            or order["status"] != "awaiting_price_confirmation"
            or order["payment_status"] != "unpaid"
        ):
            bot.send_message(
                chat_id,
                "❌ این سفارش در حال حاضر قابل استفاده نیست."
            )
            return

        if order["discount_code"]:
            bot.send_message(
                chat_id,
                "🎁 قبلاً برای این سفارش کد تخفیف ثبت شده است."
            )
            return

        set_state(
            user_id,
            "buy_discount_code",
            {
                "order_id": order_id
            }
        )

        bot.send_message(
            chat_id,
            "🎁 کد تخفیفت رو ارسال کن.\n\n"
            "مثال:\n"
            "GOST-7K9P2\n\n"
            "برای لغو، دکمه زیر رو بزن.",
            reply_markup=keyboard([
                [
                    button(
                        "❌ انصراف",
                        "buy:cancel"
                    )
                ]
            ])
        )

        return

    # ==================================
    # تأیید مبلغ
    # ==================================

    if callback_data.startswith("buy:confirm:"):

        try:

            order_id = int(
                callback_data.split(":")[-1]
            )

        except ValueError:

            return

        order = get_order(order_id)

        if (
            not order
            or order["customer_id"] != user_id
            or order["status"] != "awaiting_price_confirmation"
        ):

            bot.send_message(
                chat_id,
                "این سفارش قابل تأیید نیست."
            )

            return

        update_order(
            order_id,
            {
                "status": "awaiting_payment"
            }
        )

        set_state(
            user_id,
            "buy_payment",
            {
                "order_id": order_id
            }
        )

        show_payment_info(
            bot,
            chat_id,
            order_id
        )

        return

    # ==================================
    # رد مبلغ
    # ==================================

    if callback_data.startswith("buy:reject:"):

        try:

            order_id = int(
                callback_data.split(":")[-1]
            )

        except ValueError:

            return

        order = get_order(order_id)

        if (
            not order
            or order["customer_id"] != user_id
            or order["status"] != "awaiting_price_confirmation"
        ):

            return

        update_order(
            order_id,
            {
                "status": "cancelled"
            }
        )

        discount_handler.release_discount_usage(
            order_id
        )

        clear_state(user_id)

        bot.send_message(
            chat_id,
            "❌ مبلغ سفارش رد شد و خرید لغو گردید."
        )

        return

    # ==================================
    # اعلام واریز
    # ==================================

    if callback_data.startswith("buy:paid:"):

        try:

            order_id = int(
                callback_data.split(":")[-1]
            )

        except ValueError:

            return

        order = get_order(order_id)

        if (
            not order
            or order["customer_id"] != user_id
            or order["status"] != "awaiting_payment"
        ):

            bot.send_message(
                chat_id,
                "این سفارش در انتظار پرداخت نیست."
            )

            return

        set_state(
            user_id,
            "buy_receipt",
            {
                "order_id": order_id
            }
        )

        bot.send_message(
            chat_id,
            "📸 لطفاً اسکرین‌شات واریز مبلغ رو همینجا ارسال کن.\n\n"
            "عکس رسید برای مدیریت ارسال می‌شه.",
            reply_markup=keyboard([
                [button("❌ لغو خرید", "buy:cancel")]
            ])
        )

        return


# ==========================================
# مدیریت پیام‌های خرید
# ==========================================

def handle_message(bot, message):

    user = message.get("from") or {}
    user_id = user.get("id")

    chat = message.get("chat") or {}
    chat_id = chat.get("id")

    if user_id is None or chat_id is None:
        return False

    ensure_user(user)

    step, data = get_state(user_id)

    if not step or not step.startswith("buy_"):
        return False

    text = (
        message.get("text") or ""
    ).strip()

    caption = message.get("caption") or ""
    
    # ----------------------------------
    # دریافت کد تخفیف
    # ----------------------------------

    if step == "buy_discount_code":

        order_id = data.get("order_id")

        order = get_order(order_id)

        if (
            not order
            or int(order["customer_id"]) != int(user_id)
            or order["status"] != "awaiting_price_confirmation"
            or order["payment_status"] != "unpaid"
        ):

            clear_state(user_id)

            bot.send_message(
                chat_id,
                "❌ این سفارش دیگر قابل استفاده نیست."
            )

            return True

        if not text:

            bot.send_message(
                chat_id,
                "❌ لطفاً کد تخفیف رو به صورت متنی ارسال کن."
            )

            return True

        result = discount_handler.apply_discount(
            text,
            order_id,
            user_id
        )

        if not result.get("success"):

            bot.send_message(
                chat_id,
                "❌ کد تخفیف قابل استفاده نیست.\n\n"
                f"دلیل: {result.get('error', 'کد نامعتبر است')}\n\n"
                "می‌تونی دوباره کد رو ارسال کنی."
            )

            return True

        clear_state(user_id)

        order = get_order(order_id)

        if not order:

            bot.send_message(
                chat_id,
                "❌ دریافت اطلاعات سفارش ناموفق بود. با مدیریت تماس بگیر."
            )

            return True

        order_data = {
            "ad_type": order["ad_type"],
            "target_members": order["target_members"],
            "target_views": order["target_views"],
            "duration_hours": order["duration_hours"],
            "counting_duration_minutes": order["counting_duration_minutes"],
            "post_type": order["post_type"],
            "distribution_type": order["distribution_type"]
        }

        show_order_price(
            bot,
            chat_id,
            order_id,
            order_data,
            order["total_price"]
        )

        return True

    # ----------------------------------
    # دریافت لینک عضویت
    # ----------------------------------

    if step == "buy_join_link":

        if not valid_join_link(text):

            bot.send_message(
                chat_id,
                "❌ لینک معتبر نیست.\n\n"
                "نمونه صحیح:\n"
                "ble.ir/join/DhrtHYiCN5"
            )

            return True

        data["join_link"] = text

        # شمارشی بنر ندارد.
        # بعد از دریافت لینک، سفارش ثبت می‌شود.

        if data.get("ad_type") == "counting":

            finish_purchase(
                bot,
                user_id,
                chat_id,
                data
            )

            return True

        # ممبر تضمینی مثل قبل بنر دریافت می‌کند.

        set_state(
            user_id,
            "buy_banner",
            data
        )

        ask_banner(bot, chat_id)

        return True

    # ----------------------------------
    # دریافت بنر تبلیغاتی
    # ----------------------------------

    if step == "buy_banner":

        photos = message.get("photo") or []

        if photos:

            data["ad_photo"] = photos[-1].get("file_id")
            data["banner_caption"] = caption

        elif text:

            data["banner_text"] = text

        else:

            bot.send_message(
                chat_id,
                "لطفاً عکس یا متن تبلیغ رو ارسال کن."
            )

            return True

        finish_purchase(
            bot,
            user_id,
            chat_id,
            data
        )

        return True

    # ----------------------------------
    # دریافت رسید پرداخت
    # ----------------------------------

    if step == "buy_receipt":

        photos = message.get("photo") or []

        if not photos:

            bot.send_message(
                chat_id,
                "❌ لطفاً اسکرین‌شات رسید رو به صورت عکس ارسال کن."
            )

            return True

        order_id = data.get("order_id")

        order = get_order(order_id)

        if (
            not order
            or order["customer_id"] != user_id
            or order["status"] != "awaiting_payment"
        ):

            clear_state(user_id)

            bot.send_message(
                chat_id,
                "این سفارش قابل ثبت رسید نیست."
            )

            return True

        receipt_id = photos[-1].get("file_id")

        if not receipt_id:

            bot.send_message(
                chat_id,
                "❌ دریافت شناسه تصویر ناموفق بود. لطفاً دوباره ارسال کن."
            )

            return True

        update_order(
            order_id,
            {
                "payment_reference": receipt_id,
                "payment_status": "submitted",
                "status": "payment_submitted"
            }
        )

        order = get_order(order_id)

        if not order:

            bot.send_message(
                chat_id,
                "⚠️ رسید دریافت شد اما دریافت اطلاعات سفارش ناموفق بود. "
                "لطفاً با مدیریت تماس بگیر."
            )

            clear_state(user_id)

            return True

        notify_admins_receipt(
            bot,
            order
        )

        clear_state(user_id)

        bot.send_message(
            chat_id,
            "✅ رسید پرداخت شما ثبت شد.\n\n"
            f"شماره سفارش: {order_id}\n\n"
            "رسید و اطلاعات سفارش برای مدیریت ارسال شد. "
            "پس از بررسی، نتیجه به شما اطلاع داده می‌شه."
        )

        return True

    return False


# ==========================================
# فهرست درخواست‌های برداشت برای مدیریت
# ==========================================

def show_withdrawal_requests(bot, chat_id, status):

    if status not in ("pending", "paid"):
        return

    # جدول‌های برداشت در پنل صاحب کانال ساخته می‌شوند.
    try:
        from channels import owner_panel
        owner_panel.ensure_tables()
    except Exception as error:
        print("Withdrawal Tables Error:", error)
        bot.send_message(
            chat_id,
            "❌ دسترسی به اطلاعات درخواست‌های برداشت ممکن نشد."
        )
        return

    conn = connect()

    try:

        if status == "pending":

            rows = conn.execute(
                """
                SELECT
                    id,
                    owner_id,
                    amount,
                    created_at
                FROM withdrawal_requests
                WHERE status = 'pending'
                ORDER BY id ASC
                """
            ).fetchall()

            title = "⏳ پرداخت‌های انجام‌نشده"
            empty_text = "در حال حاضر درخواست برداشتِ در انتظار پرداخت وجود ندارد."

        else:

            rows = conn.execute(
                """
                SELECT
                    id,
                    owner_id,
                    amount,
                    created_at,
                    processed_at
                FROM withdrawal_requests
                WHERE status = 'paid'
                  AND processed_at >= datetime('now', '-30 days')
                ORDER BY processed_at DESC, id DESC
                """
            ).fetchall()

            title = "✅ پرداخت‌های انجام‌شده"
            empty_text = "در ۳۰ روز اخیر پرداختی ثبت نشده است."

    except Exception as error:

        print("Withdrawal List Error:", error)

        bot.send_message(
            chat_id,
            "❌ دریافت فهرست پرداخت‌ها با خطا مواجه شد."
        )

        return

    finally:

        conn.close()

    text = (
        f"{title}\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
    )

    rows_markup = []

    if not rows:

        text += empty_text

    elif status == "pending":

        text += (
            f"تعداد درخواست‌های در انتظار: {len(rows)}\n\n"
            "برای بررسی هر درخواست، دکمه مربوط به آن را انتخاب کن."
        )

        for item in rows:

            text += (
                f"\n\n🧾 درخواست #{item['id']}\n"
                f"👤 مالک: {item['owner_id']}\n"
                f"💰 مبلغ: {money(item['amount'])}\n"
                f"📅 ثبت: {item['created_at'] or 'نامشخص'}"
            )

            rows_markup.append([
                button(
                    f"بررسی درخواست #{item['id']}",
                    f"ownerpanel:admin_back:{item['id']}"
                )
            ])

    else:

        text += (
            f"تعداد پرداخت‌های انجام‌شده: {len(rows)}\n"
            "نمایش پرداخت‌های ثبت‌شده در ۳۰ روز اخیر:\n"
        )

        for item in rows:

            text += (
                f"\n\n🧾 درخواست #{item['id']}\n"
                f"👤 مالک: {item['owner_id']}\n"
                f"💰 مبلغ: {money(item['amount'])}\n"
                f"📅 زمان ثبت درخواست: {item['created_at'] or 'نامشخص'}\n"
                f"✅ زمان پرداخت: {item['processed_at'] or 'نامشخص'}"
            )

    rows_markup.append([
        button("🔙 بازگشت به پنل مدیریت", "admin:panel")
    ])

    bot.send_message(
        chat_id,
        text,
        reply_markup=keyboard(rows_markup)
    )



# ==========================================
# پنل مدیریت
# ==========================================

def show_admin_panel(bot, chat_id):

    purchase_status = (
        "🟢 وضعیت خرید تبلیغات: روشن"
        if is_purchase_enabled()
        else "🔴 وضعیت خرید تبلیغات: خاموش"
    )

    bot.send_message(
        chat_id,
        f"⚙️ پنل مدیریت گسترده‌چی\n\n{purchase_status}",
        reply_markup=keyboard([

            [
                button(
                    "📢 پنل مدیریت انتشار تبلیغات",
                    "admin:ads"
                ),
                button(
                    "💳 سفارش‌های در انتظار تأیید",
                    "admin:orders:pending"
                )
            ],

            [
                button(
                    "📊 ثبت سین کانال‌ها",
                    "admin:views:pending"
                ),
                button(
                    "📢 ثبت کانال‌های در انتظار تأیید",
                    "admin:channels:pending"
                )
            ],

            [
                button(
                    "📡 کانال‌های همکار",
                    "admin:partner_channels"
                )
            ],

            [
                button(
                    "💰 تعیین قیمت تبلیغات",
                    "admin:prices"
                ),
                button(
                    "📋 مشاهده تعرفه‌ها",
                    "admin:prices:show"
                )
            ],

            [
                button(
                    "🎁 مدیریت کدهای تخفیف",
                    "admin:discounts"
                ),
                button(
                    "📢 همگانی",
                    "broadcast:open"
                )
            ],

            [
                button(
                    "➕ افزودن جوین اجباری",
                    "force_join:open"
                )
            ],

            [
                button(
                    "🚫 مدیریت کاربران",
                    "ban:open"
                )
            ],

            [
                button(
                    "🔴 خاموش کردن خرید تبلیغات"
                    if is_purchase_enabled()
                    else "🟢 روشن کردن خرید تبلیغات",
                    "admin:purchase:toggle"
                )
            ],

            [
                button(
                    "⏳ پرداخت‌های انجام‌نشده",
                    "admin:withdrawals:pending"
                ),
                button(
                    "✅ پرداخت‌های انجام‌شده",
                    "admin:withdrawals:paid"
                )
            ],

            [
                button(
                    "📊 آمار کلی ربات",
                    "admin:statistics"
                )
            ]

        ])
    )



# ==========================================
# نمایش تعرفه‌ها
# ==========================================

def show_prices(bot, chat_id):

    prices = get_prices()

    # دریافت دستمزد فعلی صاحبان کانال از دیتابیس
    try:

        prices["channel_view_price_per_1000"] = int(
            get_setting(
                "channel_view_price_per_1000",
                "20000"
            )
        )

    except (TypeError, ValueError):

        prices["channel_view_price_per_1000"] = 20000

    text = "💰 تعرفه‌های فعلی تبلیغات\n\n"

    for key, name in PRICE_NAMES.items():

        amount = prices.get(key, 0)

        value = (
            money(amount)
            if amount > 0
            else "تنظیم نشده"
        )

        text += (
            f"{name}:\n"
            f"{value}\n\n"
        )

    bot.send_message(
        chat_id,
        text
    )


# ==========================================
# انتخاب تعرفه
# ==========================================

def show_price_menu(bot, chat_id):

    bot.send_message(
        chat_id,
        "💰 تعیین قیمت تبلیغات\n\n"
        "تعرفه موردنظرت رو انتخاب کن:",
        reply_markup=keyboard([
            [
                button(
                    "👥 قیمت هر ۱۰ ممبر",
                    "admin:setprice:member_10_price"
                )
            ],
            [
                button(
                    "👥 قیمت هر ۱۵ ممبر",
                    "admin:setprice:member_15_price"
                )
            ],
            [
                button(
                    "👥 قیمت هر ۲۰ ممبر",
                    "admin:setprice:member_20_price"
                )
            ],
            [
                button(
                    "👥 قیمت هر ۲۵ ممبر",
                    "admin:setprice:member_25_price"
                )
            ],
            [
                button(
                    "👥 قیمت هر ۵۰ ممبر",
                    "admin:setprice:member_50_price"
                )
            ],
            [
                button(
                    "👥 قیمت هر ۱۰۰ ممبر",
                    "admin:setprice:member_100_price"
                )
            ],
            [
                button(
                    "⏰ ساعتی - پست آخر",
                    "admin:setprice:hourly_last_price"
                )
            ],
            [
                button(
                    "⏰ ساعتی - پست آزاد",
                    "admin:setprice:hourly_free_price"
                )
            ],
            [
                button(
                    "👁 بازدیدی - پست آخر",
                    "admin:setprice:views_last_per_1000"
                )
            ],
            [
                button(
                    "👁 بازدیدی - پست آزاد",
                    "admin:setprice:views_free_per_1000"
                )
            ],
            [
                button(
                    "🎯 شمارشی - ۵ دقیقه",
                    "admin:setprice:counting_5_price"
                )
            ],
            [
                button(
                    "🎯 شمارشی - ۱۰ دقیقه",
                    "admin:setprice:counting_10_price"
                )
            ],
            [
                button(
                    "🌙 تبلیغات شبانه",
                    "admin:setprice:night_price"
                )
            ],

            # تعرفه دستمزد صاحبان کانال
            [
                button(
                    "💵 دستمزد هر ۱۰۰۰ سین صاحبان کانال",
                    "admin:setprice:channel_view_price_per_1000"
                )
            ],

            [
                button(
                    "📋 مشاهده قیمت‌ها",
                    "admin:prices:show"
                )
            ],
            [
                button(
                    "↩️ بازگشت",
                    "admin:panel"
                )
            ]
        ])
    )


# ==========================================
# شروع ثبت قیمت
# ==========================================

def start_price_input(
    bot,
    user_id,
    chat_id,
    key
):

    if key not in PRICE_NAMES:
        return

    set_state(
        user_id,
        "admin_price_input",
        {
            "price_key": key
        }
    )

    bot.send_message(
        chat_id,
        f"💰 {PRICE_NAMES[key]}\n\n"
        "مبلغ رو فقط به تومان و به صورت عدد ارسال کن.\n\n"
        "مثال:\n50000",
        reply_markup=keyboard([
            [
                button(
                    "❌ انصراف",
                    "admin:cancel"
                )
            ]
        ])
    )


# ==========================================
# ورود به پنل تبلیغات
# ==========================================

def open_advertising_panel(bot, chat_id):

    try:

        from advertising import panel

        panel.show_panel(
            bot,
            chat_id
        )

    except Exception as error:

        print(
            "Advertising Panel Error:",
            error
        )

        bot.send_message(
            chat_id,
            "❌ باز کردن پنل تبلیغات ناموفق بود.\n"
            "فایل advertising/panel.py رو بررسی کن."
        )


# ==========================================
# مدیریت دکمه‌های ادمین
# ==========================================

def handle_admin_callback(bot, callback):

    user = callback.get("from") or {}
    user_id = user.get("id")

    message = callback.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")

    callback_data = callback.get("data", "")

    if (
        user_id is None
        or chat_id is None
        or not is_admin(user_id)
    ):
        return

    # ثبت ادمین در دیتابیس قبل از ساخت وضعیت
    ensure_user(user)

    answer_callback(
        bot,
        callback
    )
    
    # ==================================
    # آمار کلی ربات
    # ==================================

    if callback_data in (
        "admin:statistics",
        "admin:statistics:refresh"
    ):

        from admin.statistics import show_statistics

        show_statistics(
            bot,
            chat_id,
            force_network_refresh=(
                callback_data == "admin:statistics:refresh"
            )
        )

        return

    # پنل مدیریت

    if callback_data == "admin:panel":

        show_admin_panel(
            bot,
            chat_id
        )

        return

    # مدیریت کانال‌های همکار

    if callback_data == "admin:partner_channels" or callback_data.startswith(
        "admin:partner_channels:"
    ):

        from admin import partner_channels

        partner_channels.handle_callback(
            bot,
            callback,
            set_state
        )

        return

    # روشن و خاموش کردن پذیرش سفارش‌های تبلیغات

    if callback_data == "admin:purchase:toggle":

        purchase_enabled = is_purchase_enabled()

        set_setting(
            PURCHASE_ENABLED_KEY,
            "0" if purchase_enabled else "1"
        )

        if purchase_enabled:
            bot.send_message(
                chat_id,
                "🔴 ثبت سفارش تبلیغات خاموش شد."
            )
        else:
            bot.send_message(
                chat_id,
                "🟢 ثبت سفارش تبلیغات دوباره فعال شد."
            )

        show_admin_panel(
            bot,
            chat_id
        )

        return

    # فهرست درخواست‌های برداشتِ در انتظار پرداخت

    if callback_data == "admin:withdrawals:pending":

        show_withdrawal_requests(
            bot,
            chat_id,
            "pending"
        )

        return

    # فهرست پرداخت‌های انجام‌شده در ۳۰ روز اخیر

    if callback_data == "admin:withdrawals:paid":

        show_withdrawal_requests(
            bot,
            chat_id,
            "paid"
        )

        return

    # پنل انتشار تبلیغات

    if callback_data == "admin:ads":

        open_advertising_panel(
            bot,
            chat_id
        )

        return

    # ==================================
    # ثبت مجدد نقطه‌های ثبت‌نشده
    # ==================================

    if callback_data == "admin:views:pending":

        try:

            from advertising.cleanup import (
                resend_all_pending_points
            )

            bot.send_message(
                chat_id,
                "⏳ در حال بررسی نقطه‌های ثبت‌نشده..."
            )

            result = resend_all_pending_points(
                bot,
                user_id
            )

            if not result["total"]:

                bot.send_message(
                    chat_id,
                    "✅ هیچ نقطه‌ای برای ثبت سین باقی نمانده است."
                )

                return

            bot.send_message(
                chat_id,
                "📊 نتیجه ارسال مجدد نقطه‌ها\n\n"
                f"📦 تعداد کل: {result['total']}\n"
                f"✅ ارسال موفق: {result['sent']}\n"
                f"❌ ارسال ناموفق: {result['failed']}"
            )

        except Exception as error:

            print(
                "Pending Views Error:",
                error
            )

            bot.send_message(
                chat_id,
                "❌ هنگام دریافت نقطه‌های ثبت‌نشده خطایی رخ داد."
            )

        return
        
    # ==================================
    # ارسال مجدد درخواست‌های ثبت کانال
    # ==================================

    if callback_data == "admin:channels:pending":

        try:

            from channels.register import (
                resend_all_pending_channel_requests
            )

            bot.send_message(
                chat_id,
                "⏳ در حال دریافت درخواست‌های ثبت کانال..."
            )

            resend_all_pending_channel_requests(
                bot,
                user_id
            )

        except Exception as error:

            print(
                "Pending Channel Requests Error:",
                error
            )

            bot.send_message(
                chat_id,
                "❌ دریافت درخواست‌های ثبت کانال با خطا مواجه شد."
            )

        return

    # ==================================
    # ارسال مجدد سفارش‌های در انتظار تأیید
    # ==================================

    if callback_data == "admin:orders:pending":

        try:

            result = resend_all_pending_orders(
                bot,
                user_id
            )

            bot.send_message(
                chat_id,
                "📊 نتیجه ارسال مجدد سفارش‌ها\n\n"
                f"📦 تعداد سفارش‌های در انتظار: {result['total']}\n"
                f"✅ ارسال موفق: {result['sent']}\n"
                f"❌ ارسال ناموفق: {result['failed']}"
            )

        except Exception as error:

            print(
                "Pending Orders Error:",
                error
            )

            bot.send_message(
                chat_id,
                "❌ دریافت سفارش‌های در انتظار با خطا مواجه شد."
            )

        return

    # منوی قیمت‌ها

    if callback_data == "admin:prices":

        show_price_menu(
            bot,
            chat_id
        )

        return

    if callback_data == "admin:prices:show":

        show_prices(
            bot,
            chat_id
        )

        return

    # انتخاب تعرفه

    if callback_data.startswith("admin:setprice:"):

        key = callback_data.split(":")[-1]

        start_price_input(
            bot,
            user_id,
            chat_id,
            key
        )

        return

    # لغو عملیات ادمین

    if callback_data == "admin:cancel":

        clear_state(user_id)

        bot.send_message(
            chat_id,
            "عملیات لغو شد."
        )

        return

    # ==================================
    # تأیید تبلیغ و انتشار در کانال اصلی
    # ==================================

    if callback_data.startswith("admin:order:approve:"):

        try:

            order_id = int(
                callback_data.split(":")[-1]
            )

        except ValueError:

            return

        order = get_order(order_id)

        if (
            not order
            or order["status"] != "payment_submitted"
        ):

            bot.send_message(
                chat_id,
                "این سفارش قبلاً بررسی شده یا وضعیت مناسبی ندارد."
            )

            return

        # ----------------------------------
        # انتشار بنر یا لینک و پیام اطلاعات
        # در کانال اصلی
        # ----------------------------------

        publish_result = publish_ad_to_main_channel(
            bot,
            order
        )

        if not publish_result:

            bot.send_message(
                chat_id,
                "❌ انتشار بنر یا اطلاعات سفارش در کانال اصلی ناموفق بود.\n\n"
                "سفارش تأیید نشد و همچنان در انتظار بررسی باقی ماند.\n"
                "دسترسی ربات به کانال و تنظیم MAIN_CHANNEL_ID رو بررسی کن."
            )

            return

        # ----------------------------------
        # دریافت شناسه جداگانه هر پیام
        # ----------------------------------

        banner_message_id = publish_result.get(
            "banner_message_id"
        )

        info_message_id = publish_result.get(
            "info_message_id"
        )

        if (
            banner_message_id is None
            or info_message_id is None
        ):

            delete_main_channel_message(
                bot,
                banner_message_id
            )

            delete_main_channel_message(
                bot,
                info_message_id
            )

            bot.send_message(
                chat_id,
                "❌ شناسه پیام‌های کانال اصلی کامل دریافت نشد.\n"
                "سفارش تأیید نشد."
            )

            return

        # ----------------------------------
        # ثبت تأیید و شناسه‌های پیام
        # ----------------------------------

        updated = update_order(
            order_id,
            {
                "status": "approved",
                "payment_status": "verified",

                # شناسه پیام اطلاعات سفارش
                "main_channel_message_id": str(
                    info_message_id
                ),

                # شناسه پیام اولیه تبلیغ
                "main_channel_banner_message_id": str(
                    banner_message_id
                ),

                "reviewed_by": int(user_id)
            }
        )

        if not updated:

            delete_main_channel_message(
                bot,
                banner_message_id
            )

            delete_main_channel_message(
                bot,
                info_message_id
            )

            bot.send_message(
                chat_id,
                "❌ ذخیره اطلاعات تأیید سفارش در دیتابیس ناموفق بود.\n"
                "پیام‌های منتشرشده در کانال اصلی حذف شدند."
            )

            return
            
        # ----------------------------------
        # قطعی‌کردن مصرف کد تخفیف
        # ----------------------------------

        if order["discount_code"]:

            discount_result = discount_handler.commit_discount_usage(
                order_id
            )

            if not discount_result.get("success"):

                print(
                    f"Discount Commit Error ({order_id}):",
                    discount_result.get("error")
                )

        # ----------------------------------
        # اطلاع به ادمین
        # ----------------------------------

        bot.send_message(
            chat_id,
            f"✅ سفارش {order_id} تأیید شد.\n\n"
            "🖼 پیام تبلیغ و اطلاعات سفارش در کانال اصلی منتشر شدند.\n"
            "🆔 شناسه پیام‌ها ذخیره شد.\n\n"
            "📢 سفارش اکنون در بخش تبلیغات انجام‌نشده پنل قرار دارد."
        )

                # ----------------------------------
        # اطلاع به مشتری
        # ----------------------------------

        try:

            bot.send_message(
                order["customer_id"],
                "✅ سفارش تبلیغاتی شما تأیید و در کانال اصلی گسترده‌چی ثبت شد.\n"
                f"🆔 شماره سفارش: #{order_id}\n\n"
                "🔎 برای مشاهده وضعیت تبلیغ، وارد کانال "
                "@Gostardehchi شوید و شماره سفارش خود را "
                f"(#{order_id}) در قسمت جست‌وجوی کانال وارد کنید."
            )

        except Exception as error:

            print(
                f"Customer Notification Error ({order_id}): {error}"
            )

        return

    # ==================================
    # رد تبلیغ
    # ==================================

    if callback_data.startswith("admin:order:reject:"):

        try:

            order_id = int(
                callback_data.split(":")[-1]
            )

        except ValueError:

            return

        order = get_order(order_id)

        if (
            not order
            or order["status"] != "payment_submitted"
        ):

            return

        update_order(
            order_id,
            {
                "status": "rejected",
                "payment_status": "rejected",
                "reviewed_by": int(user_id)
            }
        )
        
        discount_handler.release_discount_usage(
            order_id
        )

        bot.send_message(
            chat_id,
            f"❌ سفارش {order_id} رد شد."
        )

        bot.send_message(
            order["customer_id"],
            "❌ سفارش تبلیغاتی شما توسط مدیریت رد شد.\n\n"
            f"شماره سفارش: {order_id}\n\n"
            "برای پیگیری با مدیریت تماس بگیر."
        )

        return

    # ==================================
    # پاسخ مستقیم به مشتری
    # ==================================

    if callback_data.startswith("admin:order:reply:"):

        try:

            order_id = int(
                callback_data.split(":")[-1]
            )

        except ValueError:

            return

        order = get_order(order_id)

        if not order:
            return

        set_state(
            user_id,
            "admin_reply",
            {
                "order_id": order_id,
                "customer_id": order["customer_id"]
            }
        )

        bot.send_message(
            chat_id,
            "✉️ پیام موردنظرت رو بنویس.\n\n"
            "پیام مستقیماً برای مشتری ارسال می‌شه.",
            reply_markup=keyboard([
                [
                    button(
                        "❌ انصراف",
                        "admin:cancel"
                    )
                ]
            ])
        )

        return


# ==========================================
# دریافت پیام‌های ادمین
# ==========================================

def handle_admin_message(bot, message):

    user = message.get("from") or {}
    user_id = user.get("id")

    chat = message.get("chat") or {}
    chat_id = chat.get("id")

    if (
        user_id is None
        or chat_id is None
        or not is_admin(user_id)
    ):

        return False

    ensure_user(user)

    step, data = get_state(user_id)

    if not step or not step.startswith("admin_"):
        return False

    text = (
        message.get("text") or ""
    ).strip()

    # ----------------------------------
    # دریافت پیام مستقیم برای صاحب کانال
    # ----------------------------------

    if step == "admin_partner_message":

        from admin import partner_channels

        return partner_channels.handle_owner_message(
            bot,
            message,
            user_id,
            chat_id,
            data,
            clear_state
        )

    # ----------------------------------
    # دریافت قیمت
    # ----------------------------------

    if step == "admin_price_input":

        key = data.get("price_key")

        if key not in PRICE_NAMES:

            clear_state(user_id)

            return True

        try:

            amount = int(
                text.replace(",", "")
                    .replace("٬", "")
                    .replace(" ", "")
            )

        except ValueError:

            bot.send_message(
                chat_id,
                "❌ مبلغ معتبر نیست.\n\n"
                "فقط عدد وارد کن؛ مثال:\n50000"
            )

            return True

        if (
            amount <= 0
            or amount > 10_000_000_000
        ):

            bot.send_message(
                chat_id,
                "❌ مبلغ باید بیشتر از صفر و در محدوده مجاز باشه."
            )

            return True

        set_setting(
            key,
            amount
        )

        clear_state(user_id)

        bot.send_message(
            chat_id,
            "✅ تعرفه با موفقیت ذخیره شد.\n\n"
            f"{PRICE_NAMES[key]}:\n"
            f"{money(amount)}",
            reply_markup=keyboard([
                [
                    button(
                        "💰 ادامه تنظیم قیمت‌ها",
                        "admin:prices"
                    )
                ],
                [
                    button(
                        "⚙️ پنل مدیریت",
                        "admin:panel"
                    )
                ]
            ])
        )

        return True

    # ----------------------------------
    # پاسخ به مشتری
    # ----------------------------------

    if step == "admin_reply":

        if not text:

            bot.send_message(
                chat_id,
                "لطفاً پیام رو به صورت متنی ارسال کن."
            )

            return True

        customer_id = data.get("customer_id")
        order_id = data.get("order_id")

        if not customer_id:

            clear_state(user_id)

            return True

        result = bot.send_message(
            customer_id,
            "📩 پیام مدیریت گسترده‌چی\n\n" + text
        )

        if result:

            bot.send_message(
                chat_id,
                f"✅ پیام برای مشتری سفارش {order_id} ارسال شد."
            )

        else:

            bot.send_message(
                chat_id,
                "❌ ارسال پیام به مشتری ناموفق بود."
            )

        clear_state(user_id)

        return True

    return False
    
# ==========================================
# ارسال مجدد سفارش‌های در انتظار تأیید
# گسترده‌چی
# ==========================================

def get_pending_payment_orders():

    conn = connect()

    try:

        rows = conn.execute(
            """
            SELECT id
            FROM orders
            WHERE status = 'payment_submitted'
            ORDER BY id ASC
            """
        ).fetchall()

        return [
            row["id"]
            for row in rows
        ]

    finally:

        conn.close()


def resend_pending_order_to_admin(
    bot,
    admin_id,
    order
):

    if not order:
        return False

    order_id = order["id"]

    # فقط سفارش‌های در انتظار بررسی
    if order["status"] != "payment_submitted":
        return False

    markup = keyboard([
        [
            button(
                "✅ تأیید تبلیغ",
                f"admin:order:approve:{order_id}"
            )
        ],
        [
            button(
                "✉️ ارسال پیام به کاربر",
                f"admin:order:reply:{order_id}"
            )
        ],
        [
            button(
                "❌ رد تبلیغ",
                f"admin:order:reject:{order_id}"
            )
        ]
    ])

    report = order_report(order)

    receipt_id = (
        order["receipt_photo"]
        or order["payment_reference"]
    )

    # ارسال رسید
    photo_sent = False

    if receipt_id:

        photo_result = send_photo(
            bot,
            admin_id,
            receipt_id,
            caption=(
                "🧾 تصویر رسید پرداخت سفارش "
                f"شماره {order_id}"
            )
        )

        if photo_result:
            photo_sent = True

    # ارسال گزارش سفارش
    if not photo_sent:

        report = (
            "⚠️ تصویر رسید ارسال نشد.\n\n"
            + report
        )

    try:

        report_result = bot.send_message(
            admin_id,
            report,
            reply_markup=markup
        )

        if not report_result:
            return False

    except Exception as error:

        print(
            f"Pending Order Report Error ({order_id}): {error}"
        )

        return False

    # ارسال بنر تبلیغاتی
    ad_photo = order["ad_photo"]

    if ad_photo:

        send_photo(
            bot,
            admin_id,
            ad_photo,
            caption=(
                "🖼 بنر تبلیغاتی سفارش "
                f"شماره {order_id}"
            )
        )

    return True


def resend_all_pending_orders(
    bot,
    admin_id
):

    if not is_admin(admin_id):

        return {
            "total": 0,
            "sent": 0,
            "failed": 0
        }

    order_ids = get_pending_payment_orders()

    result = {
        "total": len(order_ids),
        "sent": 0,
        "failed": 0
    }

    for order_id in order_ids:

        try:

            # دریافت مجدد اطلاعات سفارش
            order = get_order(order_id)

            if (
                not order
                or order["status"] != "payment_submitted"
            ):
                continue

            sent = resend_pending_order_to_admin(
                bot,
                admin_id,
                order
            )

            if sent:
                result["sent"] += 1

            else:
                result["failed"] += 1

        except Exception as error:

            print(
                f"Pending Order Resend Error ({order_id}): {error}"
            )

            result["failed"] += 1

    return result