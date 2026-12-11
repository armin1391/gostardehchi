
# ==============================================
# پنل حرفه‌ای صاحب کانال
# گسترده‌چی
# ==============================================

import logging

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from database.database import (
    connect,
    permanently_delete_channel,
    get_channel_republication_view_records
)

from config import ADMIN_IDS
from channels.identity import channel_display_name


# ==============================================
# تنظیمات
# ==============================================

logger = logging.getLogger("GostardeChi.OwnerPanel")

TEHRAN = ZoneInfo("Asia/Tehran")

CHANNELS_PER_PAGE = 5


# ==============================================
# ابزارهای عمومی
# ==============================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def get_user_id(obj):

    user = get_value(obj, "from_user")

    if user is None:
        user = get_value(obj, "user")

    # پشتیبانی از ساختار خام Callback بله
    if user is None:
        user = get_value(obj, "from")

    if user is not None:

        if isinstance(user, (int, str)):
            return user

        return get_value(user, "id")

    return get_value(obj, "user_id")


def get_chat_id(obj):

    message = get_value(obj, "message")

    if message is None:
        message = obj

    chat = get_value(message, "chat")

    if chat is not None:
        return get_value(chat, "id")

    return get_value(message, "chat_id")


def get_message_id(obj):

    message = get_value(obj, "message")

    if message is None:
        message = obj

    return get_value(message, "message_id")


def get_callback_data(callback):

    return get_value(callback, "data", "") or ""


def is_admin(user_id):

    return str(user_id) in [str(x) for x in ADMIN_IDS]


def money(value):

    try:
        return f"{int(value or 0):,}"
    except (ValueError, TypeError):
        return "0"


def keyboard(rows):

    return {
        "inline_keyboard": rows
    }


def button(text, callback_data):

    return {
        "text": text,
        "callback_data": callback_data
    }


def safe_int(value, default=0):

    try:
        return int(value)
    except (ValueError, TypeError):
        return default


# ==============================================
# ساخت و اصلاح جدول‌های اختصاصی پنل
# ==============================================

def ensure_tables():

    db = connect()

    try:

        cursor = db.cursor()

        # اطلاعات پرداخت صاحب کانال
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS owner_payment_details (

                user_id INTEGER PRIMARY KEY,

                payment_details TEXT NOT NULL,

                updated_at TEXT DEFAULT CURRENT_TIMESTAMP

            )
        """)

        # وضعیت‌های موقت پنل
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS owner_panel_states (

                user_id INTEGER PRIMARY KEY,

                state TEXT NOT NULL,

                updated_at TEXT DEFAULT CURRENT_TIMESTAMP

            )
        """)

        # درخواست‌های برداشت
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS withdrawal_requests (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                owner_id INTEGER NOT NULL,

                amount INTEGER NOT NULL,

                payment_details TEXT NOT NULL,

                status TEXT NOT NULL DEFAULT 'pending',

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                processed_at TEXT,

                admin_id INTEGER,

                admin_note TEXT

            )
        """)

        # اتصال درآمدهای رزروشده به درخواست برداشت
        #
        # نکته:
        # دیگر روی order_channel_id محدودیت UNIQUE نداریم.
        # چون یک درآمد ممکن است پس از رد درخواست،
        # دوباره وارد درخواست برداشت جدید شود.
        #
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS withdrawal_items (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                withdrawal_id INTEGER NOT NULL,

                order_channel_id INTEGER NOT NULL,

                FOREIGN KEY(withdrawal_id)
                    REFERENCES withdrawal_requests(id),

                FOREIGN KEY(order_channel_id)
                    REFERENCES order_channels(id)

            )
        """)

        db.commit()

        # ==================================
        # بررسی محدودیت UNIQUE قدیمی
        # ==================================

        indexes = db.execute("""
            PRAGMA index_list('withdrawal_items')
        """).fetchall()

        has_old_unique = False

        for index in indexes:

            try:

                is_unique = index[2]

                if not is_unique:
                    continue

                index_name = index[1]

                columns = db.execute(
                    f'PRAGMA index_info("{index_name}")'
                ).fetchall()

                column_names = [
                    item[2]
                    for item in columns
                ]

                if column_names == ["order_channel_id"]:

                    has_old_unique = True

                    break

            except Exception:

                logger.exception(
                    "خطا در بررسی ایندکس withdrawal_items"
                )

        # ==================================
        # حذف محدودیت UNIQUE با حفظ سوابق
        # ==================================

        if has_old_unique:

            logger.warning(
                "محدودیت UNIQUE قدیمی withdrawal_items در حال اصلاح است."
            )

            db.execute("BEGIN IMMEDIATE")

            db.execute("""
                DROP TABLE IF EXISTS withdrawal_items_new
            """)

            db.execute("""
                CREATE TABLE withdrawal_items_new (

                    id INTEGER PRIMARY KEY AUTOINCREMENT,

                    withdrawal_id INTEGER NOT NULL,

                    order_channel_id INTEGER NOT NULL,

                    FOREIGN KEY(withdrawal_id)
                        REFERENCES withdrawal_requests(id),

                    FOREIGN KEY(order_channel_id)
                        REFERENCES order_channels(id)

                )
            """)

            db.execute("""
                INSERT INTO withdrawal_items_new (

                    id,

                    withdrawal_id,

                    order_channel_id

                )

                SELECT

                    id,

                    withdrawal_id,

                    order_channel_id

                FROM withdrawal_items
            """)

            db.execute("""
                DROP TABLE withdrawal_items
            """)

            db.execute("""
                ALTER TABLE withdrawal_items_new

                RENAME TO withdrawal_items
            """)

            db.commit()

            logger.info(
                "محدودیت UNIQUE با موفقیت اصلاح شد."
            )

        # ایندکس‌های معمولی برای سرعت جست‌وجو
        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_withdrawal_items_withdrawal

            ON withdrawal_items(withdrawal_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_withdrawal_items_order_channel

            ON withdrawal_items(order_channel_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_withdrawal_owner_status

            ON withdrawal_requests(owner_id, status)
        """)

        db.commit()

    except Exception:

        db.rollback()

        logger.exception(
            "خطا در ساخت یا اصلاح جدول‌های پنل صاحب کانال"
        )

        raise

    finally:
        db.close()


# ==============================================
# مدیریت وضعیت‌های پنل
# ==============================================

def save_state(user_id, state):

    ensure_tables()

    db = connect()

    try:

        db.execute("""
            INSERT INTO owner_panel_states
                (user_id, state, updated_at)

            VALUES (?, ?, CURRENT_TIMESTAMP)

            ON CONFLICT(user_id)

            DO UPDATE SET
                state = excluded.state,
                updated_at = CURRENT_TIMESTAMP
        """, (user_id, state))

        db.commit()

    finally:
        db.close()


def get_state(user_id):

    ensure_tables()

    db = connect()

    try:

        row = db.execute("""
            SELECT state
            FROM owner_panel_states
            WHERE user_id = ?
        """, (user_id,)).fetchone()

        return row["state"] if row else None

    finally:
        db.close()


def delete_state(user_id):

    ensure_tables()

    db = connect()

    try:

        db.execute("""
            DELETE FROM owner_panel_states
            WHERE user_id = ?
        """, (user_id,))

        db.commit()

    finally:
        db.close()


# ==============================================
# ابزارهای پیام
# ==============================================

def send(bot, chat_id, text, markup=None):

    try:

        return bot.send_message(
            chat_id,
            text,
            reply_markup=markup
        )

    except Exception:

        logger.exception("خطا در ارسال پیام")

        return None


def edit(bot, chat_id, message_id, text, markup=None):

    try:

        return bot.edit_message_text(
            chat_id,
            message_id,
            text,
            reply_markup=markup
        )

    except Exception:

        logger.exception("خطا در ویرایش پیام")

        return None


def answer(bot, callback, text=""):

    try:

        callback_id = get_value(callback, "id")

        if callback_id:

            bot.answer_callback_query(
                callback_id,
                text
            )

    except Exception:

        logger.exception("خطا در پاسخ به callback")


def show_screen(
    bot,
    callback,
    text,
    markup=None
):

    chat_id = get_chat_id(callback)
    message_id = get_message_id(callback)

    if chat_id and message_id:

        result = edit(
            bot,
            chat_id,
            message_id,
            text,
            markup
        )

        if result is not None:
            return

    if chat_id:

        send(
            bot,
            chat_id,
            text,
            markup
        )


# ==============================================
# اطلاعات کانال‌های صاحب کانال
# ==============================================

def get_owner_channels(user_id):

    db = connect()

    try:

        return db.execute("""
            SELECT *
            FROM channels

            WHERE owner_id = ?

            ORDER BY id DESC
        """, (user_id,)).fetchall()

    finally:
        db.close()


def get_channel(channel_id, owner_id):

    db = connect()

    try:

        return db.execute("""
            SELECT *
            FROM channels

            WHERE id = ?
            AND owner_id = ?
        """, (channel_id, owner_id)).fetchone()

    finally:
        db.close()


def channel_has_active_ads(channel_id):

    db = connect()

    try:

        row = db.execute("""
            SELECT COUNT(*) AS total

            FROM order_channels

            WHERE channel_id = ?

            AND published_at IS NOT NULL

            AND deleted_at IS NULL

            AND status NOT IN ('deleted', 'cancelled')

        """, (channel_id,)).fetchone()

        return row["total"] > 0

    finally:
        db.close()


def get_channel_ad_count(channel_id):

    db = connect()

    try:

        row = db.execute("""
            SELECT COUNT(*) AS total

            FROM order_channels

            WHERE channel_id = ?

            AND published_at IS NOT NULL

        """, (channel_id,)).fetchone()

        return row["total"] or 0

    finally:
        db.close()


# ==============================================
# اطلاعات درآمد یک کانال
# ==============================================

def get_channel_income(channel_id):

    db = connect()

    try:

        row = db.execute("""
            SELECT

                COALESCE(SUM(
                    CASE
                        WHEN views_count IS NOT NULL
                        THEN payment_amount
                        ELSE 0
                    END
                ), 0) AS total_income,

                COALESCE(SUM(
                    CASE
                        WHEN payout_status = 'unpaid'
                        AND views_count IS NOT NULL
                        THEN payment_amount
                        ELSE 0
                    END
                ), 0) AS unpaid_income,

                COALESCE(SUM(
                    CASE
                        WHEN payout_status = 'requested'
                        AND views_count IS NOT NULL
                        THEN payment_amount
                        ELSE 0
                    END
                ), 0) AS requested_income,

                COALESCE(SUM(
                    CASE
                        WHEN payout_status = 'paid'
                        AND views_count IS NOT NULL
                        THEN payment_amount
                        ELSE 0
                    END
                ), 0) AS paid_income

            FROM order_channels

            WHERE channel_id = ?

        """, (channel_id,)).fetchone()

        return row

    finally:
        db.close()


# ==============================================
# اطلاعات کلی درآمد صاحب کانال
# ==============================================

def get_owner_income(user_id):

    db = connect()

    try:

        row = db.execute("""
            SELECT

                COALESCE(SUM(
                    CASE
                        WHEN oc.views_count IS NOT NULL
                        THEN oc.payment_amount
                        ELSE 0
                    END
                ), 0) AS total_income,

                COALESCE(SUM(
                    CASE
                        WHEN oc.payout_status = 'unpaid'
                        AND oc.views_count IS NOT NULL
                        THEN oc.payment_amount
                        ELSE 0
                    END
                ), 0) AS available_income,

                COALESCE(SUM(
                    CASE
                        WHEN oc.payout_status = 'requested'
                        AND oc.views_count IS NOT NULL
                        THEN oc.payment_amount
                        ELSE 0
                    END
                ), 0) AS requested_income,

                COALESCE(SUM(
                    CASE
                        WHEN oc.payout_status = 'paid'
                        AND oc.views_count IS NOT NULL
                        THEN oc.payment_amount
                        ELSE 0
                    END
                ), 0) AS paid_income

            FROM order_channels oc

            INNER JOIN channels c
                ON c.id = oc.channel_id

            WHERE c.owner_id = ?

        """, (user_id,)).fetchone()

        return row

    finally:
        db.close()


# ==============================================
# منوی اصلی پنل صاحب کانال
# ==============================================

def show_owner_panel(
    bot,
    user_id,
    chat_id,
    message_id=None
):

    ensure_tables()

    channels = get_owner_channels(user_id)

    active_channels = [
        c for c in channels
        if c["status"] == "active"
    ]

    income = get_owner_income(user_id)

    text = (
        "👤 پنل صاحب کانال\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        f"📢 تعداد کل کانال‌ها: {len(channels)}\n"
        f"🟢 کانال‌های فعال: {len(active_channels)}\n\n"

        "💰 خلاصه درآمد شما\n"
        "━━━━━━━━━━━━━━━━━━\n"

        f"💵 درآمد خالص: {money(income['total_income'])} تومان\n"
        f"💳 قابل برداشت: {money(income['available_income'])} تومان\n"
        f"⏳ در انتظار تسویه: {money(income['requested_income'])} تومان\n"
        f"✅ پرداخت‌شده: {money(income['paid_income'])} تومان\n\n"

        "از منوی زیر بخش موردنظر را انتخاب کنید."
    )

    markup = keyboard([

        [
            button("📢 کانال‌های من", "ownerpanel:channels:0")
        ],

        [
            button("➕ افزودن کانال جدید", "ownerpanel:add")
        ],

        [
            button("💰 درآمد خالص", "ownerpanel:income")
        ],

        [
            button("📊 گزارش هفتگی", "ownerpanel:weekly")
        ],

        [
            button("💸 درخواست برداشت", "ownerpanel:withdraw")
        ],

        [
            button("📜 تاریخچه درآمد و برداشت", "ownerpanel:history")
        ],

        [
            button("💳 ثبت اطلاعات پرداخت", "ownerpanel:settings")
        ]

    ])

    if message_id:

        edit(
            bot,
            chat_id,
            message_id,
            text,
            markup
        )

    else:

        send(
            bot,
            chat_id,
            text,
            markup
        )


# ==============================================
# فهرست کانال‌ها
# ==============================================

def show_channels(
    bot,
    user_id,
    chat_id,
    message_id,
    page=0
):

    channels = get_owner_channels(user_id)

    start = page * CHANNELS_PER_PAGE

    selected = channels[
        start:start + CHANNELS_PER_PAGE
    ]

    rows = []

    text = (
        "📢 کانال‌های من\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
    )

    if not channels:

        text += "هنوز کانالی ثبت نکرده‌اید.\n"

    else:

        for channel in selected:

            channel_id = channel["id"]

            status = channel["status"]

            if status == "active":
                status_text = "🟢 فعال"

            elif status == "pending":
                status_text = "🟡 در انتظار تأیید"

            elif status == "rejected":
                status_text = "🔴 رد شده"

            else:
                status_text = "⚫ غیرفعال"

            income = get_channel_income(channel_id)

            ads = get_channel_ad_count(channel_id)

            channel_name = channel_display_name(channel)

            text += (
                f"📢 {channel_name}\n"
                f"وضعیت: {status_text}\n"
                f"👁 میانگین بازدید: {money(channel['average_views'])}\n"
                f"📦 ظرفیت روزانه: {channel['daily_capacity']}\n"
                f"📣 تعداد تبلیغات: {ads}\n"
                f"💰 درآمد: {money(income['total_income'])} تومان\n"
                "━━━━━━━━━━━━━━━━━━\n"
            )

            rows.append([
                button(
                    f"⚙️ مدیریت {channel_name}",
                    f"ownerpanel:detail:{channel_id}"
                )
            ])

    navigation = []

    if page > 0:

        navigation.append(
            button(
                "⬅️ قبلی",
                f"ownerpanel:channels:{page - 1}"
            )
        )

    if start + CHANNELS_PER_PAGE < len(channels):

        navigation.append(
            button(
                "بعدی ➡️",
                f"ownerpanel:channels:{page + 1}"
            )
        )

    if navigation:
        rows.append(navigation)

    rows.append([
        button("➕ افزودن کانال", "ownerpanel:add")
    ])

    rows.append([
        button("🔙 بازگشت", "ownerpanel:home")
    ])

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard(rows)
    )


# ==============================================
# جزئیات یک کانال
# ==============================================

def show_channel_detail(
    bot,
    user_id,
    chat_id,
    message_id,
    channel_id
):

    channel = get_channel(channel_id, user_id)

    if not channel:

        show_screen(
            bot,
            {
                "message": {
                    "chat": {"id": chat_id},
                    "message_id": message_id
                }
            },
            "❌ کانال موردنظر پیدا نشد.",
            keyboard([
                [button("🔙 بازگشت", "ownerpanel:channels:0")]
            ])
        )

        return

    income = get_channel_income(channel_id)

    ads = get_channel_ad_count(channel_id)

    if channel["status"] == "active":
        status = "🟢 فعال"

    elif channel["status"] == "pending":
        status = "🟡 در انتظار تأیید"

    elif channel["status"] == "rejected":
        status = "🔴 رد شده"

    else:
        status = "⚫ غیرفعال"

    text = (
        "📢 جزئیات کانال\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        f"🔗 شناسه کانال: {channel_display_name(channel)}\n"
        f"📊 وضعیت: {status}\n"
        f"👥 اعضا: {money(channel['members'])}\n"
        f"👁 میانگین بازدید: {money(channel['average_views'])}\n"
        f"📦 ظرفیت روزانه: {channel['daily_capacity']}\n"
        f"📅 ظرفیت هفتگی: {channel['weekly_capacity']}\n\n"

        "📣 عملکرد تبلیغاتی\n"
        "━━━━━━━━━━━━━━━━━━\n"

        f"تعداد تبلیغات: {ads}\n\n"

        "💰 وضعیت درآمد\n"
        "━━━━━━━━━━━━━━━━━━\n"

        f"درآمد خالص: {money(income['total_income'])} تومان\n"
        f"قابل برداشت: {money(income['unpaid_income'])} تومان\n"
        f"در انتظار تسویه: {money(income['requested_income'])} تومان\n"
        f"پرداخت‌شده: {money(income['paid_income'])} تومان"
    )

    rows = [

        [
            button(
                "🔄 بروزرسانی شناسه و یوزرنیم کانال",
                f"ownerpanel:refresh_identity:{channel_id}"
            )
        ],

        [
            button(
                "📊 گزارش هفتگی این کانال",
                f"ownerpanel:weekly:{channel_id}"
            )
        ]

    ]

    if channel["status"] == "inactive":

        rows.append([
            button(
                "🗑️ حذف کلی کانال از این لیست",
                f"ownerpanel:permanent_delete:{channel_id}"
            )
        ])

        rows.append([
            button(
                "🟢 فعال کردن کانال",
                f"ownerpanel:activate:{channel_id}"
            )
        ])

    else:

        rows.append([
            button(
                "🗑 حذف کانال از گسترده‌چی",
                f"ownerpanel:delete:{channel_id}"
            )
        ])

    rows.append([
        button("🔙 بازگشت", "ownerpanel:channels:0")
    ])

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard(rows)
    )


# ==============================================
# غیرفعال‌کردن کانال
# ==============================================

def show_delete_confirmation(
    bot,
    user_id,
    chat_id,
    message_id,
    channel_id
):

    channel = get_channel(channel_id, user_id)

    if not channel:

        answer(bot, {}, "کانال پیدا نشد.")

        return

    if channel_has_active_ads(channel_id):

        text = (
            "⚠️ امکان حذف این کانال وجود ندارد.\n\n"

            "این کانال هنوز تبلیغ فعال دارد.\n"
            "پس از پایان تبلیغات می‌توانید آن را حذف کنید."
        )

        show_screen(
            bot,
            {
                "message": {
                    "chat": {"id": chat_id},
                    "message_id": message_id
                }
            },
            text,
            keyboard([
                [
                    button(
                        "🔙 بازگشت",
                        f"ownerpanel:detail:{channel_id}"
                    )
                ]
            ])
        )

        return

    text = (
        "🗑 حذف کانال\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        f"کانال:\n{channel['channel_link']}\n\n"

        "با تأیید این عملیات:\n\n"

        "• کانال از فهرست کانال‌های فعال خارج می‌شود.\n"
        "• برای تبلیغات جدید انتخاب نخواهد شد.\n"
        "• سابقه تبلیغات و درآمد شما حفظ می‌شود.\n\n"

        "آیا از غیرفعال‌کردن این کانال مطمئن هستید؟"
    )

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard([

            [
                button(
                    "🗑 بله، حذف شود",
                    f"ownerpanel:delete_confirm:{channel_id}"
                )
            ],

            [
                button(
                    "❌ انصراف",
                    f"ownerpanel:detail:{channel_id}"
                )
            ]

        ])
    )


def delete_channel(
    bot,
    user_id,
    chat_id,
    message_id,
    channel_id
):

    db = connect()

    try:

        db.execute("BEGIN IMMEDIATE")

        channel = db.execute("""
            SELECT id

            FROM channels

            WHERE id = ?
            AND owner_id = ?

        """, (channel_id, user_id)).fetchone()

        if not channel:

            db.rollback()

            text = "❌ کانال موردنظر پیدا نشد."

        else:

            active = db.execute("""
                SELECT COUNT(*) AS total

                FROM order_channels

                WHERE channel_id = ?

                AND published_at IS NOT NULL

                AND deleted_at IS NULL

                AND status NOT IN ('deleted', 'cancelled')

            """, (channel_id,)).fetchone()

            if active["total"] > 0:

                db.rollback()

                text = (
                    "❌ این کانال هنوز تبلیغ فعال دارد.\n"
                    "بعد از پایان تبلیغات دوباره تلاش کنید."
                )

            else:

                db.execute("""
                    UPDATE channels

                    SET status = 'inactive'

                    WHERE id = ?
                    AND owner_id = ?
                """, (channel_id, user_id))

                db.commit()

                text = (
                    "✅ کانال با موفقیت از گسترده‌چی حذف شد.\n\n"
                    "سوابق تبلیغات و درآمد آن محفوظ مانده است."
                )

    except Exception:

        db.rollback()

        logger.exception("خطا در حذف کانال")

        text = "❌ هنگام حذف کانال خطایی رخ داد."

    finally:
        db.close()

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard([
            [button("📢 کانال‌های من", "ownerpanel:channels:0")],
            [button("🔙 پنل اصلی", "ownerpanel:home")]
        ])
    )


# ==============================================
# تأیید اولیه حذف دائمی کانال
# ==============================================

def show_permanent_delete_confirmation(
    bot,
    user_id,
    chat_id,
    message_id,
    channel_id
):

    channel = get_channel(channel_id, user_id)

    if not channel:

        show_screen(
            bot,
            {
                "message": {
                    "chat": {"id": chat_id},
                    "message_id": message_id
                }
            },
            "❌ کانال موردنظر پیدا نشد.",
            keyboard([
                [
                    button(
                        "🔙 بازگشت",
                        "ownerpanel:channels:0"
                    )
                ]
            ])
        )

        return

    if channel["status"] != "inactive":

        show_screen(
            bot,
            {
                "message": {
                    "chat": {"id": chat_id},
                    "message_id": message_id
                }
            },
            "⚠️ برای حذف کلی، ابتدا باید کانال را غیرفعال کنید.",
            keyboard([
                [
                    button(
                        "🔙 بازگشت",
                        f"ownerpanel:detail:{channel_id}"
                    )
                ]
            ])
        )

        return

    text = (
        "⚠️ حذف دائمی کانال\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        f"📢 کانال:\n{channel['channel_link']}\n\n"

        "با تأیید این عملیات، اطلاعات ثبت کانال و "
        "اطلاعات تبلیغاتی وابسته به آن حذف می‌شوند.\n\n"

        "سوابق کلی درخواست‌های برداشت و اطلاعات مالی "
        "صاحب کانال حفظ خواهند شد.\n\n"

        "اگر درآمد این کانال داخل درخواست برداشت "
        "در انتظار بررسی باشد، حذف انجام نخواهد شد.\n\n"

        "این عملیات قابل بازگشت نیست.\n\n"

        "آیا از حذف دائمی این کانال مطمئن هستید؟"
    )

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard([

            [
                button(
                    "🗑️ بله، حذف دائمی شود",
                    f"ownerpanel:permanent_delete_confirm:{channel_id}"
                )
            ],

            [
                button(
                    "❌ انصراف",
                    f"ownerpanel:detail:{channel_id}"
                )
            ]

        ])
    )


# ==============================================
# اجرای حذف دائمی کانال
# ==============================================

def permanently_delete_channel_action(
    bot,
    user_id,
    chat_id,
    message_id,
    channel_id
):

    try:

        result = permanently_delete_channel(
            channel_id,
            user_id
        )

    except Exception:

        logger.exception(
            "خطا در حذف دائمی کانال شماره %s",
            channel_id
        )

        result = "delete_failed"

    if result is True:

        text = (
            "✅ کانال با موفقیت به‌صورت کامل حذف شد.\n\n"
            "اطلاعات ثبت کانال و ارتباطات وابسته حذف شدند.\n"
            "سوابق کلی مالی و درخواست‌های برداشت شما حفظ شده‌اند."
        )

    elif result == "not_found":

        text = "❌ کانال موردنظر پیدا نشد."

    elif result == "not_inactive":

        text = (
            "⚠️ این کانال هنوز غیرفعال نشده است.\n\n"
            "ابتدا کانال را غیرفعال کنید و سپس برای حذف دائمی اقدام کنید."
        )

    elif result == "active_ads":

        text = (
            "❌ امکان حذف دائمی وجود ندارد.\n\n"
            "این کانال هنوز تبلیغ فعال دارد.\n"
            "پس از پایان تبلیغات دوباره تلاش کنید."
        )

    elif result == "pending_withdrawal":

        text = (
            "⏳ حذف دائمی کانال فعلاً امکان‌پذیر نیست.\n\n"

            "درآمد این کانال داخل یک درخواست برداشت "
            "در انتظار بررسی قرار دارد.\n\n"

            "مدیریت باید درخواست برداشت را طبق روال عادی "
            "پرداخت یا رد کند.\n\n"

            "پس از تعیین تکلیف درخواست، دوباره برای حذف کانال اقدام کنید."
        )

    else:

        text = (
            "❌ حذف دائمی کانال انجام نشد.\n\n"
            "اطلاعات مالی و سوابق موجود بدون تغییر باقی ماندند."
        )

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard([
            [
                button(
                    "📢 کانال‌های من",
                    "ownerpanel:channels:0"
                )
            ],
            [
                button(
                    "🔙 پنل اصلی",
                    "ownerpanel:home"
                )
            ]
        ])
    )


# ==============================================
# فعال‌سازی مجدد کانال غیرفعال
# ==============================================

def activate_channel(
    bot,
    user_id,
    chat_id,
    message_id,
    channel_id
):

    db = connect()

    try:

        db.execute("BEGIN IMMEDIATE")

        channel = db.execute("""
            SELECT id, status

            FROM channels

            WHERE id = ?
            AND owner_id = ?

        """, (channel_id, user_id)).fetchone()

        if not channel:

            db.rollback()

            text = "❌ کانال موردنظر پیدا نشد."

        elif channel["status"] != "inactive":

            db.rollback()

            text = (
                "⚠️ این کانال در وضعیت غیرفعال قرار ندارد.\n"
                "وضعیت کانال تغییری نکرد."
            )

        else:

            updated = db.execute("""
                UPDATE channels

                SET status = 'active'

                WHERE id = ?
                AND owner_id = ?
                AND status = 'inactive'

            """, (channel_id, user_id))

            if updated.rowcount != 1:

                db.rollback()

                text = (
                    "❌ فعال‌سازی کانال انجام نشد.\n"
                    "لطفاً دوباره وضعیت کانال را بررسی کنید."
                )

            else:

                db.commit()

                text = (
                    "✅ کانال با موفقیت دوباره فعال شد.\n\n"
                    "تمام تنظیمات قبلی کانال حفظ شده‌اند."
                )

    except Exception:

        db.rollback()

        logger.exception(
            "خطا در فعال‌سازی کانال شماره %s",
            channel_id
        )

        text = "❌ هنگام فعال‌سازی کانال خطایی رخ داد."

    finally:
        db.close()

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard([
            [
                button(
                    "📢 کانال‌های من",
                    "ownerpanel:channels:0"
                )
            ],
            [
                button(
                    "🔙 پنل اصلی",
                    "ownerpanel:home"
                )
            ]
        ])
    )


# ==============================================
# درآمد صاحب کانال
# ==============================================

def show_income(
    bot,
    user_id,
    chat_id,
    message_id
):

    income = get_owner_income(user_id)

    text = (
        "💰 درآمد خالص شما\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        f"💵 مجموع درآمد ثبت‌شده:\n"
        f"{money(income['total_income'])} تومان\n\n"

        f"💳 درآمد قابل برداشت:\n"
        f"{money(income['available_income'])} تومان\n\n"

        f"⏳ در انتظار پرداخت:\n"
        f"{money(income['requested_income'])} تومان\n\n"

        f"✅ مجموع پرداخت‌شده:\n"
        f"{money(income['paid_income'])} تومان\n\n"

        "━━━━━━━━━━━━━━━━━━\n"

        "درآمد شما بر اساس سین‌هایی محاسبه می‌شود "
        "که توسط مدیریت ثبت شده‌اند."
    )

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard([
            [
                button(
                    "💸 درخواست برداشت",
                    "ownerpanel:withdraw"
                )
            ],
            [
                button(
                    "📜 تاریخچه",
                    "ownerpanel:history"
                )
            ],
            [
                button(
                    "🔙 بازگشت",
                    "ownerpanel:home"
                )
            ]
        ])
    )


# ==============================================
# تبدیل زمان دیتابیس به وقت تهران
# ==============================================

def parse_database_datetime(value):

    if not value:
        return None

    try:

        result = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if result.tzinfo is None:

            result = result.replace(
                tzinfo=timezone.utc
            )

        return result.astimezone(TEHRAN)

    except (ValueError, TypeError):

        return None


def get_week_dates():

    now = datetime.now(TEHRAN)

    # شنبه = ابتدای هفته
    days_since_saturday = (
        now.weekday() - 5
    ) % 7

    saturday = (
        now - timedelta(days=days_since_saturday)
    ).date()

    return [
        saturday + timedelta(days=i)
        for i in range(7)
    ]


# ==============================================
# گزارش هفتگی یک کانال
# ==============================================

def get_weekly_channel_data(channel_id):

    db = connect()

    try:

        rows = db.execute("""
            SELECT

                views_count,
                payment_amount,
                views_recorded_at

            FROM order_channels

            WHERE channel_id = ?

            AND views_count IS NOT NULL

            AND views_recorded_at IS NOT NULL

        """, (channel_id,)).fetchall()

        # سین خالص انتشارهای مجدد نیز در گزارش هفتگی
        # نمایش داده می‌شود؛ برای آن درآمد جداگانه نداریم.
        republication_rows = get_channel_republication_view_records(
            channel_id
        )

        return list(rows) + list(republication_rows)

    finally:
        db.close()


def show_weekly_report(
    bot,
    user_id,
    chat_id,
    message_id,
    channel_id=None
):

    if channel_id is not None:

        channel = get_channel(channel_id, user_id)

        if not channel:
            return

        channels = [channel]

    else:

        channels = [
            c for c in get_owner_channels(user_id)
            if c["status"] != "inactive"
        ]

    week_dates = get_week_dates()

    day_names = [
        "شنبه",
        "یکشنبه",
        "دوشنبه",
        "سه‌شنبه",
        "چهارشنبه",
        "پنجشنبه",
        "جمعه"
    ]

    text = (
        "📊 گزارش هفتگی عملکرد کانال‌ها\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
    )

    if not channels:

        text += "کانالی برای نمایش گزارش وجود ندارد."

    for channel in channels:

        text += (
            f"📢 {channel['channel_link']}\n"
            "━━━━━━━━━━━━━━━━━━\n"
        )

        rows = get_weekly_channel_data(
            channel["id"]
        )

        daily = {}

        for date in week_dates:

            daily[date] = {
                "views": 0,
                "income": 0,
                "count": 0
            }

        for row in rows:

            recorded_at = parse_database_datetime(
                row["views_recorded_at"]
            )

            if recorded_at is None:
                continue

            recorded_date = recorded_at.date()

            if recorded_date not in daily:
                continue

            daily[recorded_date]["views"] += safe_int(
                row["views_count"]
            )

            daily[recorded_date]["income"] += safe_int(
                row["payment_amount"]
            )

            daily[recorded_date]["count"] += 1

        total_views = 0
        total_income = 0

        today = datetime.now(TEHRAN).date()

        for index, date in enumerate(week_dates):

            name = day_names[index]

            data = daily[date]

            if data["count"] > 0:

                text += (
                    f"📅 {name}\n"
                    f"👁 سین ثبت‌شده: {money(data['views'])}\n"
                    f"💰 درآمد: {money(data['income'])} تومان\n\n"
                )

                total_views += data["views"]
                total_income += data["income"]

            elif date > today:

                text += (
                    f"📅 {name}\n"
                    "⏳ هنوز نرسیده\n\n"
                )

            else:

                text += (
                    f"📅 {name}\n"
                    "❌ انجام نشده\n\n"
                )

        text += (
            "━━━━━━━━━━━━━━━━━━\n"
            f"👁 مجموع سین این هفته: {money(total_views)}\n"
            f"💰 درآمد این هفته: {money(total_income)} تومان\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
        )

    rows = []

    if channel_id is not None:

        rows.append([
            button(
                "🔙 بازگشت به کانال",
                f"ownerpanel:detail:{channel_id}"
            )
        ])

    rows.append([
        button("🔙 بازگشت به پنل", "ownerpanel:home")
    ])

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard(rows)
    )


# ==============================================
# تنظیمات حساب و اطلاعات پرداخت
# ==============================================

def get_payment_details(user_id):

    ensure_tables()

    db = connect()

    try:

        row = db.execute("""
            SELECT payment_details

            FROM owner_payment_details

            WHERE user_id = ?

        """, (user_id,)).fetchone()

        return row["payment_details"] if row else None

    finally:
        db.close()


def save_payment_details(user_id, details):

    ensure_tables()

    db = connect()

    try:

        db.execute("""
            INSERT INTO owner_payment_details
                (user_id, payment_details, updated_at)

            VALUES (?, ?, CURRENT_TIMESTAMP)

            ON CONFLICT(user_id)

            DO UPDATE SET

                payment_details = excluded.payment_details,

                updated_at = CURRENT_TIMESTAMP

        """, (user_id, details))

        db.commit()

    finally:
        db.close()


def show_settings(
    bot,
    user_id,
    chat_id,
    message_id
):

    details = get_payment_details(user_id)

    if details:

        payment_text = (
            "✅ اطلاعات پرداخت ثبت شده است.\n"
            "برای حفظ امنیت، اطلاعات کامل نمایش داده نمی‌شود."
        )

    else:

        payment_text = (
            "⚠️ هنوز اطلاعات پرداخت ثبت نکرده‌اید."
        )

    text = (
        "⚙️ تنظیمات حساب\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        f"{payment_text}\n\n"

        "برای دریافت درآمد، اطلاعات پرداخت معتبر "
        "خود را ثبت کنید."
    )

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard([

            [
                button(
                    "💳 ثبت / تغییر اطلاعات پرداخت",
                    "ownerpanel:payment_edit"
                )
            ],

            [
                button(
                    "🔙 بازگشت",
                    "ownerpanel:home"
                )
            ]

        ])
    )


# ==============================================
# درخواست ثبت اطلاعات پرداخت
# ==============================================

def start_payment_edit(
    bot,
    user_id,
    chat_id,
    message_id
):

    save_state(
        user_id,
        "payment_details"
    )

    text = (
        "💳 ثبت اطلاعات پرداخت\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        "اطلاعات پرداخت خود را در یک پیام ارسال کنید.\n\n"

        "مثال:\n"
        "شماره کارت: 0000-0000-0000-0000\n"
        "نام صاحب کارت: نام و نام خانوادگی\n\n"

        "⚠️ اطلاعات را با دقت وارد کنید.\n"
        "این اطلاعات فقط برای تسویه درآمد شما استفاده می‌شود."
    )

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard([
            [
                button(
                    "❌ انصراف",
                    "ownerpanel:settings"
                )
            ]
        ])
    )


# ==============================================
# ثبت اطلاعات پرداخت دریافتی
# ==============================================

def handle_payment_message(
    bot,
    user_id,
    chat_id,
    message
):

    details = get_value(message, "text", "")

    if not details or not details.strip():

        send(
            bot,
            chat_id,
            "❌ اطلاعات پرداخت معتبر نیست."
        )

        return True

    details = details.strip()

    if len(details) < 8 or len(details) > 500:

        send(
            bot,
            chat_id,
            "❌ اطلاعات ارسالی معتبر نیست."
        )

        return True

    save_payment_details(
        user_id,
        details
    )

    delete_state(user_id)

    send(
        bot,
        chat_id,
        "✅ اطلاعات پرداخت شما با موفقیت ذخیره شد."
    )

    show_owner_panel(
        bot,
        user_id,
        chat_id
    )

    return True


# ==============================================
# بررسی درخواست برداشت تکراری
# ==============================================

def has_pending_withdrawal(user_id):

    db = connect()

    try:

        row = db.execute("""
            SELECT COUNT(*) AS total

            FROM withdrawal_requests

            WHERE owner_id = ?

            AND status = 'pending'

        """, (user_id,)).fetchone()

        return row["total"] > 0

    finally:
        db.close()


# ==============================================
# ثبت درخواست برداشت
# ==============================================

def create_withdrawal(user_id):

    ensure_tables()

    db = connect()

    try:

        db.execute("BEGIN IMMEDIATE")

        # اطلاعات پرداخت داخل تراکنش خوانده می‌شود
        payment_row = db.execute("""
            SELECT payment_details

            FROM owner_payment_details

            WHERE user_id = ?

        """, (user_id,)).fetchone()

        if not payment_row:

            db.rollback()

            return False, (
                "ابتدا اطلاعات پرداخت خود را ثبت کنید."
            )

        payment_details = payment_row["payment_details"]

        pending = db.execute("""
            SELECT id

            FROM withdrawal_requests

            WHERE owner_id = ?

            AND status = 'pending'

            LIMIT 1

        """, (user_id,)).fetchone()

        if pending:

            db.rollback()

            return False, (
                "شما یک درخواست برداشت در انتظار بررسی دارید."
            )

        available = db.execute("""
            SELECT

                oc.id,

                oc.payment_amount

            FROM order_channels oc

            INNER JOIN channels c
                ON c.id = oc.channel_id

            WHERE c.owner_id = ?

            AND oc.views_count IS NOT NULL

            AND oc.payout_status = 'unpaid'

            ORDER BY oc.id ASC

        """, (user_id,)).fetchall()

        if not available:

            db.rollback()

            return False, (
                "در حال حاضر درآمد قابل برداشتی ندارید."
            )

        total_amount = sum(
            safe_int(row["payment_amount"])
            for row in available
        )

        if total_amount <= 0:

            db.rollback()

            return False, (
                "مبلغ قابل برداشت معتبر نیست."
            )

        cursor = db.execute("""
            INSERT INTO withdrawal_requests (

                owner_id,

                amount,

                payment_details,

                status

            )

            VALUES (?, ?, ?, 'pending')

        """, (
            user_id,
            total_amount,
            payment_details
        ))

        withdrawal_id = cursor.lastrowid

        for row in available:

            db.execute("""
                INSERT INTO withdrawal_items (

                    withdrawal_id,

                    order_channel_id

                )

                VALUES (?, ?)

            """, (
                withdrawal_id,
                row["id"]
            ))

            updated = db.execute("""
                UPDATE order_channels

                SET payout_status = 'requested'

                WHERE id = ?

                AND payout_status = 'unpaid'

                AND views_count IS NOT NULL

            """, (row["id"],))

            if updated.rowcount != 1:

                raise RuntimeError(
                    "رزرو درآمد به‌درستی انجام نشد."
                )

        db.commit()

        return True, {
            "id": withdrawal_id,
            "amount": total_amount
        }

    except Exception:

        db.rollback()

        logger.exception(
            "خطا در ایجاد درخواست برداشت"
        )

        return False, (
            "هنگام ثبت درخواست برداشت خطایی رخ داد."
        )

    finally:
        db.close()


# ==============================================
# اطلاع‌رسانی درخواست برداشت به مدیران
# ==============================================

def notify_admins_withdrawal(
    bot,
    user_id,
    withdrawal_id,
    amount
):

    text = (
        "💸 درخواست جدید برداشت درآمد\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        f"👤 شناسه مالک: {user_id}\n"
        f"🧾 شماره درخواست: {withdrawal_id}\n"
        f"💰 مبلغ: {money(amount)} تومان\n\n"

        "برای بررسی درخواست از دکمه‌های زیر استفاده کنید."
    )

    markup = keyboard([

        [
            button(
                "💳 مشاهده اطلاعات پرداخت",
                f"ownerpanel:admin_payment:{withdrawal_id}"
            )
        ],

        [
            button(
                "✅ پرداخت شد",
                f"ownerpanel:admin_paid:{withdrawal_id}"
            ),

            button(
                "❌ رد درخواست",
                f"ownerpanel:admin_reject:{withdrawal_id}"
            )
        ]

    ])

    for admin_id in ADMIN_IDS:

        send(
            bot,
            admin_id,
            text,
            markup
        )


# ==============================================
# دریافت درخواست برداشت
# ==============================================

def get_withdrawal(withdrawal_id):

    db = connect()

    try:

        return db.execute("""
            SELECT *

            FROM withdrawal_requests

            WHERE id = ?

        """, (withdrawal_id,)).fetchone()

    finally:
        db.close()


# ==============================================
# پیام وضعیت درخواست پردازش‌شده
# ==============================================

def get_processed_warning(withdrawal):

    if not withdrawal:
        return "❌ درخواست برداشت پیدا نشد."

    status = withdrawal["status"]

    withdrawal_id = withdrawal["id"]

    if status == "paid":

        return (
            "⚠️ این برداشت قبلاً پرداخت شده است.\n"
            "━━━━━━━━━━━━━━━━━━\n\n"

            f"🧾 شماره درخواست: {withdrawal_id}\n"
            f"💰 مبلغ: {money(withdrawal['amount'])} تومان\n\n"

            "این درخواست قبلاً توسط یکی از مدیران پرداخت شده است.\n\n"

            "⛔ از واریز مجدد این مبلغ خودداری کنید."
        )

    if status == "rejected":

        return (
            "⚠️ این درخواست قبلاً رد شده است.\n"
            "━━━━━━━━━━━━━━━━━━\n\n"

            f"🧾 شماره درخواست: {withdrawal_id}\n"
            f"💰 مبلغ: {money(withdrawal['amount'])} تومان\n\n"

            "این درخواست دیگر قابل پردازش نیست."
        )

    return None


# ==============================================
# نمایش هشدار درخواست پردازش‌شده
# ==============================================

def show_processed_warning(
    bot,
    callback,
    withdrawal
):

    text = get_processed_warning(withdrawal)

    if not text:
        return False

    # هشدار فوری روی Callback
    answer(
        bot,
        callback,
        "این درخواست قبلاً پردازش شده است."
    )

    # جایگزینی پیام قبلی با هشدار
    show_screen(
        bot,
        callback,
        text,
        keyboard([
            [
                button(
                    "🔙 پنل مدیریت",
                    "admin:panel"
                )
            ]
        ])
    )

    return True


# ==============================================
# نمایش اطلاعات پرداخت به مدیر
# ==============================================

def show_admin_payment(
    bot,
    callback,
    withdrawal_id
):

    withdrawal = get_withdrawal(
        withdrawal_id
    )

    if not withdrawal:

        answer(
            bot,
            callback,
            "درخواست پیدا نشد."
        )

        return

    # اگر قبلاً پرداخت یا رد شده باشد،
    # اطلاعات پرداخت دیگر نمایش داده نمی‌شود.
    if show_processed_warning(
        bot,
        callback,
        withdrawal
    ):

        return

    text = (
        "💳 اطلاعات پرداخت صاحب کانال\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        f"👤 شناسه مالک: {withdrawal['owner_id']}\n"
        f"🧾 شماره درخواست: {withdrawal['id']}\n"
        f"💰 مبلغ: {money(withdrawal['amount'])} تومان\n\n"

        "اطلاعات پرداخت:\n"
        f"{withdrawal['payment_details']}\n\n"

        "📌 وضعیت: در انتظار پرداخت"
    )

    show_screen(
        bot,
        callback,
        text,
        keyboard([
            [
                button(
                    "🔙 بازگشت",
                    f"ownerpanel:admin_back:{withdrawal_id}"
                )
            ]
        ])
    )


# ==============================================
# پردازش اتمیک درخواست برداشت توسط مدیر
# ==============================================

def process_withdrawal(
    withdrawal_id,
    admin_id,
    action
):

    if action not in ("paid", "rejected"):
        return False

    db = connect()

    try:

        # قفل نوشتن دیتابیس از ابتدای عملیات
        # تا دو مدیر نتوانند هم‌زمان پردازش کنند.
        db.execute("BEGIN IMMEDIATE")

        withdrawal = db.execute("""
            SELECT *

            FROM withdrawal_requests

            WHERE id = ?

        """, (withdrawal_id,)).fetchone()

        if not withdrawal:

            db.rollback()

            return False

        # جلوگیری از پردازش مجدد
        if withdrawal["status"] != "pending":

            db.rollback()

            return False

        items = db.execute("""
            SELECT order_channel_id

            FROM withdrawal_items

            WHERE withdrawal_id = ?

        """, (withdrawal_id,)).fetchall()

        # درخواست بدون درآمد متصل قابل پرداخت نیست.
        if not items:

            raise RuntimeError(
                "هیچ درآمدی به این درخواست متصل نیست."
            )

        # بررسی مجموع درآمدهای متصل
        actual_amount = db.execute("""
            SELECT

                COALESCE(SUM(oc.payment_amount), 0) AS total

            FROM withdrawal_items wi

            INNER JOIN order_channels oc
                ON oc.id = wi.order_channel_id

            WHERE wi.withdrawal_id = ?

        """, (withdrawal_id,)).fetchone()

        if safe_int(actual_amount["total"]) != safe_int(
            withdrawal["amount"]
        ):

            raise RuntimeError(
                "مبلغ درخواست با درآمدهای متصل هماهنگ نیست."
            )

        for item in items:

            if action == "paid":

                result = db.execute("""
                    UPDATE order_channels

                    SET payout_status = 'paid'

                    WHERE id = ?

                    AND payout_status = 'requested'

                """, (item["order_channel_id"],))

            else:

                result = db.execute("""
                    UPDATE order_channels

                    SET payout_status = 'unpaid'

                    WHERE id = ?

                    AND payout_status = 'requested'

                """, (item["order_channel_id"],))

            if result.rowcount != 1:

                raise RuntimeError(
                    "وضعیت درآمد با درخواست برداشت هماهنگ نیست."
                )

        # تغییر وضعیت فقط در صورتی انجام می‌شود
        # که درخواست هنوز pending باشد.
        updated = db.execute("""
            UPDATE withdrawal_requests

            SET

                status = ?,

                processed_at = CURRENT_TIMESTAMP,

                admin_id = ?

            WHERE id = ?

            AND status = 'pending'

        """, (
            action,
            admin_id,
            withdrawal_id
        ))

        if updated.rowcount != 1:

            raise RuntimeError(
                "درخواست توسط مدیر دیگری پردازش شده است."
            )

        db.commit()

        return True

    except Exception:

        db.rollback()

        logger.exception(
            "خطا در پردازش برداشت شماره %s",
            withdrawal_id
        )

        return False

    finally:
        db.close()


# ==============================================
# تاریخچه درآمد و برداشت
# ==============================================

def show_history(
    bot,
    user_id,
    chat_id,
    message_id
):

    db = connect()

    try:

        withdrawals = db.execute("""
            SELECT *

            FROM withdrawal_requests

            WHERE owner_id = ?

            ORDER BY id DESC

            LIMIT 15

        """, (user_id,)).fetchall()

        channels = db.execute("""
            SELECT

                oc.views_count,

                oc.payment_amount,

                oc.views_recorded_at,

                c.channel_link

            FROM order_channels oc

            INNER JOIN channels c
                ON c.id = oc.channel_id

            WHERE c.owner_id = ?

            AND oc.views_count IS NOT NULL

            ORDER BY oc.id DESC

            LIMIT 15

        """, (user_id,)).fetchall()

    finally:
        db.close()

    text = (
        "📜 تاریخچه درآمد و برداشت\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        "💰 آخرین درآمدهای ثبت‌شده\n"
        "━━━━━━━━━━━━━━━━━━\n"
    )

    if not channels:

        text += "هنوز درآمدی ثبت نشده است.\n\n"

    else:

        for item in channels:

            text += (
                f"📢 {item['channel_link']}\n"
                f"👁 سین: {money(item['views_count'])}\n"
                f"💰 مبلغ: {money(item['payment_amount'])} تومان\n"
                f"📅 تاریخ ثبت: {item['views_recorded_at']}\n"
                "──────────────\n"
            )

    text += (
        "\n💸 آخرین درخواست‌های برداشت\n"
        "━━━━━━━━━━━━━━━━━━\n"
    )

    if not withdrawals:

        text += "هنوز درخواستی ثبت نکرده‌اید.\n"

    else:

        status_names = {
            "pending": "⏳ در انتظار بررسی",
            "paid": "✅ پرداخت‌شده",
            "rejected": "❌ رد شده"
        }

        for item in withdrawals:

            status = status_names.get(
                item["status"],
                item["status"]
            )

            text += (
                f"🧾 درخواست شماره {item['id']}\n"
                f"💰 مبلغ: {money(item['amount'])} تومان\n"
                f"📌 وضعیت: {status}\n"
                f"📅 تاریخ: {item['created_at']}\n"
                "──────────────\n"
            )

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard([
            [
                button(
                    "🔙 بازگشت",
                    "ownerpanel:home"
                )
            ]
        ])
    )


# ==============================================
# شروع درخواست برداشت
# ==============================================

def show_withdraw(
    bot,
    user_id,
    chat_id,
    message_id
):

    income = get_owner_income(user_id)

    available = safe_int(
        income["available_income"]
    )

    details = get_payment_details(user_id)

    if not details:

        text = (
            "💸 درخواست برداشت\n"
            "━━━━━━━━━━━━━━━━━━\n\n"

            "⚠️ ابتدا باید اطلاعات پرداخت خود را ثبت کنید."
        )

        markup = keyboard([

            [
                button(
                    "💳 ثبت اطلاعات پرداخت",
                    "ownerpanel:payment_edit"
                )
            ],

            [
                button(
                    "🔙 بازگشت",
                    "ownerpanel:home"
                )
            ]

        ])

    elif available <= 0:

        text = (
            "💸 درخواست برداشت\n"
            "━━━━━━━━━━━━━━━━━━\n\n"

            "در حال حاضر درآمد قابل برداشتی ندارید.\n\n"

            f"⏳ در انتظار تسویه: "
            f"{money(income['requested_income'])} تومان\n\n"

            "درآمد جدید پس از ثبت سین توسط مدیریت "
            "در این قسمت نمایش داده می‌شود."
        )

        markup = keyboard([
            [
                button(
                    "🔙 بازگشت",
                    "ownerpanel:home"
                )
            ]
        ])

    elif has_pending_withdrawal(user_id):

        text = (
            "⏳ درخواست برداشت قبلی شما هنوز بررسی نشده است.\n\n"

            "تا مشخص‌شدن نتیجه درخواست قبلی، "
            "امکان ثبت درخواست جدید وجود ندارد."
        )

        markup = keyboard([
            [
                button(
                    "📜 تاریخچه",
                    "ownerpanel:history"
                )
            ],

            [
                button(
                    "🔙 بازگشت",
                    "ownerpanel:home"
                )
            ]
        ])

    else:

        text = (
            "💸 ثبت درخواست برداشت\n"
            "━━━━━━━━━━━━━━━━━━\n\n"

            f"💰 مبلغ قابل برداشت:\n"
            f"{money(available)} تومان\n\n"

            "با تأیید، تمام درآمد قابل برداشت شما "
            "برای این درخواست رزرو می‌شود.\n\n"

            "پس از بررسی مدیریت، مبلغ پرداخت یا درخواست رد می‌شود."
        )

        markup = keyboard([

            [
                button(
                    "✅ تأیید و ثبت درخواست",
                    "ownerpanel:withdraw_confirm"
                )
            ],

            [
                button(
                    "🔙 بازگشت",
                    "ownerpanel:home"
                )
            ]

        ])

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        markup
    )


# ==============================================
# تأیید نهایی برداشت
# ==============================================

def confirm_withdrawal(
    bot,
    user_id,
    chat_id,
    message_id
):

    success, result = create_withdrawal(
        user_id
    )

    if not success:

        text = f"❌ {result}"

        show_screen(
            bot,
            {
                "message": {
                    "chat": {"id": chat_id},
                    "message_id": message_id
                }
            },
            text,
            keyboard([
                [
                    button(
                        "🔙 بازگشت",
                        "ownerpanel:home"
                    )
                ]
            ])
        )

        return

    withdrawal_id = result["id"]

    amount = result["amount"]

    notify_admins_withdrawal(
        bot,
        user_id,
        withdrawal_id,
        amount
    )

    text = (
        "✅ درخواست برداشت شما ثبت شد.\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        f"🧾 شماره درخواست: {withdrawal_id}\n"
        f"💰 مبلغ: {money(amount)} تومان\n\n"

        "درخواست برای مدیریت ارسال شد.\n"
        "پس از بررسی، نتیجه به شما اطلاع داده می‌شود."
    )

    show_screen(
        bot,
        {
            "message": {
                "chat": {"id": chat_id},
                "message_id": message_id
            }
        },
        text,
        keyboard([
            [
                button(
                    "📜 تاریخچه درخواست‌ها",
                    "ownerpanel:history"
                )
            ],

            [
                button(
                    "🔙 پنل اصلی",
                    "ownerpanel:home"
                )
            ]
        ])
    )


def handle_channel_identity_message(
    bot,
    user_id,
    chat_id,
    channel_id,
    message
):
    text = (message.get("text") or "").strip()

    if text == "/cancel":
        delete_state(user_id)
        bot.send_message(chat_id, "عملیات بروزرسانی شناسه کانال لغو شد.")
        return True

    from channels.register import (
        verify_channel,
        check_bot_channel_permissions
    )

    found, info, error_type = verify_channel(bot, text)
    if not found:
        bot.send_message(
            chat_id,
            "❌ لینک یا یوزرنیم معتبر نیست یا کانال پیدا نشد.\n"
            "لینک فعلی کانال را بفرست؛ برای لغو /cancel را ارسال کن."
        )
        return True

    allowed, permission_status = check_bot_channel_permissions(
        bot,
        info["channel_api_id"]
    )
    if not allowed:
        messages = {
            "not_admin": "❌ ربات در کانال جدید ادمین نیست.",
            "permissions_missing": "❌ ربات باید اجازه انتشار و حذف پیام‌ها را داشته باشد.",
            "permissions_unknown": "⚠️ وضعیت دسترسی‌های ربات قابل بررسی نیست.",
            "channel_error": "❌ دسترسی به کانال جدید ممکن نیست."
        }
        bot.send_message(
            chat_id,
            messages.get(
                permission_status,
                "⚠️ بررسی ادمین بودن ربات ناموفق بود؛ دوباره تلاش کن."
            )
        )
        return True

    username = str(info.get("channel_api_username") or "").lstrip("@")
    title = info.get("channel_api_title") or None
    chat_id_value = str(info["channel_api_id"])
    channel_link = "@" + username if username else text

    db = connect()
    try:
        duplicate = db.execute(
            """
            SELECT id
            FROM channels
            WHERE id != ?
              AND (
                    telegram_chat_id = ?
                    OR (
                        ? != ''
                        AND lower(username) = lower(?)
                    )
              )
            LIMIT 1
            """,
            (
                channel_id,
                chat_id_value,
                username,
                username
            )
        ).fetchone()

        if duplicate:
            bot.send_message(
                chat_id,
                "❌ این کانال با یک رکورد دیگر در گسترده‌چی ثبت شده است."
            )
            return True

        updated = db.execute(
            """
            UPDATE channels
            SET
                telegram_chat_id = ?,
                username = ?,
                title = ?,
                channel_link = ?
            WHERE id = ?
              AND owner_id = ?
            """,
            (
                chat_id_value,
                username or None,
                title,
                channel_link,
                channel_id,
                user_id
            )
        )
        db.commit()

        if updated.rowcount != 1:
            bot.send_message(
                chat_id,
                "❌ کانال متعلق به حساب شما نیست یا دیگر وجود ندارد."
            )
            return True

    except Exception:
        db.rollback()
        logger.exception(
            "Channel identity update failed | channel=%s owner=%s",
            channel_id,
            user_id
        )
        bot.send_message(
            chat_id,
            "❌ ذخیره شناسه جدید کانال ناموفق بود؛ اطلاعات قبلی حفظ شد."
        )
        return True
    finally:
        db.close()

    delete_state(user_id)
    bot.send_message(
        chat_id,
        "✅ اطلاعات کانال با موفقیت بروزرسانی شد.\n\n"
        f"📢 کانال: {channel_link}\n"
        "انتشارهای جدید از شناسه فعلی استفاده می‌کنند و سوابق انتشارهای قبلی "
        "برای حذف امن، مقصد قبلی خودشان را حفظ می‌کنند."
    )
    return True


# ==============================================
# مدیریت پیام‌های متنی پنل
# ==============================================

def handle_message(bot, message):

    user_id = get_user_id(message)

    chat_id = get_chat_id(message)

    if not user_id or not chat_id:
        return False

    state = get_state(user_id)

    if isinstance(state, str) and state.startswith("channel_identity:"):
        try:
            channel_id = int(state.split(":", 1)[1])
        except (TypeError, ValueError):
            delete_state(user_id)
            return True

        return handle_channel_identity_message(
            bot,
            user_id,
            chat_id,
            channel_id,
            message
        )

    if state == "payment_details":

        return handle_payment_message(
            bot,
            user_id,
            chat_id,
            message
        )

    return False


# ==============================================
# مدیریت Callbackهای پنل
# ==============================================

def handle_callback(bot, callback):

    ensure_tables()

    user_id = get_user_id(callback)

    if not user_id:
        return

    data = get_callback_data(callback)

    if not data.startswith("ownerpanel:"):
        return

    parts = data.split(":")

    action = parts[1] if len(parts) > 1 else ""

    chat_id = get_chat_id(callback)

    message_id = get_message_id(callback)

    # ==================================
    # صفحه اصلی
    # ==================================

    if action == "home":

        delete_state(user_id)

        answer(bot, callback)

        show_owner_panel(
            bot,
            user_id,
            chat_id,
            message_id
        )

        return

    # ==================================
    # افزودن کانال جدید
    # ==================================

    if action == "add":

        answer(bot, callback)

        delete_state(user_id)

        from channels import register

        register.start_registration(
            bot,
            user_id,
            chat_id
        )

        return

    # ==================================
    # فهرست کانال‌ها
    # ==================================

    if action == "channels":

        page = 0

        if len(parts) > 2:
            page = max(0, safe_int(parts[2]))

        answer(bot, callback)

        show_channels(
            bot,
            user_id,
            chat_id,
            message_id,
            page
        )

        return

    # ==================================
    # جزئیات کانال
    # ==================================

    if action == "detail" and len(parts) > 2:

        channel_id = safe_int(parts[2])

        if channel_id <= 0:

            answer(
                bot,
                callback,
                "شناسه کانال معتبر نیست."
            )

            return

        answer(bot, callback)

        show_channel_detail(
            bot,
            user_id,
            chat_id,
            message_id,
            channel_id
        )

        return

    # ==================================
    # بروزرسانی شناسه و یوزرنیم کانال
    # ==================================

    if action == "refresh_identity" and len(parts) > 2:
        channel_id = safe_int(parts[2])
        channel = get_channel(channel_id, user_id) if channel_id > 0 else None

        if not channel:
            answer(bot, callback, "کانال پیدا نشد یا متعلق به شما نیست.")
            return

        save_state(user_id, f"channel_identity:{channel_id}")
        answer(bot, callback)
        show_screen(
            bot,
            callback,
            "🔄 بروزرسانی اطلاعات کانال\n\n"
            "لینک یا یوزرنیم فعلی کانال را ارسال کن.\n"
            "ربات اطلاعات را مستقیماً از بله بررسی می‌کند و ادمین بودنش را هم می‌سنجد.\n\n"
            "برای لغو، /cancel را بفرست.",
            keyboard([[
                button("🔙 بازگشت به جزئیات کانال", f"ownerpanel:detail:{channel_id}")
            ]])
        )
        return

    # ==================================
    # درخواست حذف کانال
    # ==================================

    if action == "delete" and len(parts) > 2:

        channel_id = safe_int(parts[2])

        if channel_id <= 0:

            answer(
                bot,
                callback,
                "شناسه کانال معتبر نیست."
            )

            return

        answer(bot, callback)

        show_delete_confirmation(
            bot,
            user_id,
            chat_id,
            message_id,
            channel_id
        )

        return

    # ==================================
    # تأیید حذف کانال
    # ==================================

    if action == "delete_confirm" and len(parts) > 2:

        channel_id = safe_int(parts[2])

        if channel_id <= 0:

            answer(
                bot,
                callback,
                "شناسه کانال معتبر نیست."
            )

            return

        answer(bot, callback)

        delete_channel(
            bot,
            user_id,
            chat_id,
            message_id,
            channel_id
        )

        return

    # ==================================
    # درخواست حذف دائمی کانال
    # ==================================

    if action == "permanent_delete" and len(parts) > 2:

        channel_id = safe_int(parts[2])

        if channel_id <= 0:

            answer(
                bot,
                callback,
                "شناسه کانال معتبر نیست."
            )

            return

        answer(bot, callback)

        show_permanent_delete_confirmation(
            bot,
            user_id,
            chat_id,
            message_id,
            channel_id
        )

        return

    # ==================================
    # تأیید حذف دائمی کانال
    # ==================================

    if action == "permanent_delete_confirm" and len(parts) > 2:

        channel_id = safe_int(parts[2])

        if channel_id <= 0:

            answer(
                bot,
                callback,
                "شناسه کانال معتبر نیست."
            )

            return

        answer(bot, callback)

        permanently_delete_channel_action(
            bot,
            user_id,
            chat_id,
            message_id,
            channel_id
        )

        return

    # ==================================
    # فعال‌سازی مجدد کانال
    # ==================================

    if action == "activate" and len(parts) > 2:

        channel_id = safe_int(parts[2])

        if channel_id <= 0:

            answer(
                bot,
                callback,
                "شناسه کانال معتبر نیست."
            )

            return

        answer(bot, callback)

        activate_channel(
            bot,
            user_id,
            chat_id,
            message_id,
            channel_id
        )

        return

    # ==================================
    # درآمد
    # ==================================

    if action == "income":

        answer(bot, callback)

        show_income(
            bot,
            user_id,
            chat_id,
            message_id
        )

        return

    # ==================================
    # گزارش هفتگی همه کانال‌ها
    # ==================================

    if action == "weekly" and len(parts) == 2:

        answer(bot, callback)

        show_weekly_report(
            bot,
            user_id,
            chat_id,
            message_id
        )

        return

    # ==================================
    # گزارش هفتگی یک کانال
    # ==================================

    if action == "weekly" and len(parts) > 2:

        channel_id = safe_int(parts[2])

        answer(bot, callback)

        show_weekly_report(
            bot,
            user_id,
            chat_id,
            message_id,
            channel_id
        )

        return

    # ==================================
    # تنظیمات حساب
    # ==================================

    if action == "settings":

        delete_state(user_id)

        answer(bot, callback)

        show_settings(
            bot,
            user_id,
            chat_id,
            message_id
        )

        return

    # ==================================
    # ویرایش اطلاعات پرداخت
    # ==================================

    if action == "payment_edit":

        answer(bot, callback)

        start_payment_edit(
            bot,
            user_id,
            chat_id,
            message_id
        )

        return

    # ==================================
    # درخواست برداشت
    # ==================================

    if action == "withdraw":

        answer(bot, callback)

        show_withdraw(
            bot,
            user_id,
            chat_id,
            message_id
        )

        return

    # ==================================
    # تأیید برداشت
    # ==================================

    if action == "withdraw_confirm":

        answer(bot, callback)

        confirm_withdrawal(
            bot,
            user_id,
            chat_id,
            message_id
        )

        return

    # ==================================
    # تاریخچه
    # ==================================

    if action == "history":

        answer(bot, callback)

        show_history(
            bot,
            user_id,
            chat_id,
            message_id
        )

        return

    # ==================================
    # دسترسی‌های مدیریتی برداشت
    # ==================================

    if action.startswith("admin_"):

        # فقط مدیران مجازند
        if not is_admin(user_id):

            answer(
                bot,
                callback,
                "⛔ دسترسی ندارید."
            )

            return

        if len(parts) < 3:

            answer(bot, callback)

            return

        withdrawal_id = safe_int(parts[2])

        if withdrawal_id <= 0:

            answer(
                bot,
                callback,
                "شماره درخواست معتبر نیست."
            )

            return

        withdrawal = get_withdrawal(
            withdrawal_id
        )

        if not withdrawal:

            answer(
                bot,
                callback,
                "درخواست پیدا نشد."
            )

            return

        # ==================================
        # مشاهده اطلاعات پرداخت
        # ==================================

        if action == "admin_payment":

            show_admin_payment(
                bot,
                callback,
                withdrawal_id
            )

            return

        # ==================================
        # بازگشت به جزئیات درخواست
        # ==================================

        if action == "admin_back":

            # جلوگیری از نمایش دکمه‌های عملیاتی
            # برای درخواست پردازش‌شده
            if show_processed_warning(
                bot,
                callback,
                withdrawal
            ):

                return

            answer(bot, callback)

            text = (
                "💸 درخواست برداشت\n"
                "━━━━━━━━━━━━━━━━━━\n\n"

                f"👤 شناسه مالک: {withdrawal['owner_id']}\n"
                f"🧾 شماره درخواست: {withdrawal_id}\n"
                f"💰 مبلغ: {money(withdrawal['amount'])} تومان\n"
                f"📌 وضعیت: در انتظار بررسی"
            )

            show_screen(
                bot,
                callback,
                text,
                keyboard([

                    [
                        button(
                            "💳 مشاهده اطلاعات پرداخت",
                            f"ownerpanel:admin_payment:{withdrawal_id}"
                        )
                    ],

                    [
                        button(
                            "✅ پرداخت شد",
                            f"ownerpanel:admin_paid:{withdrawal_id}"
                        ),

                        button(
                            "❌ رد درخواست",
                            f"ownerpanel:admin_reject:{withdrawal_id}"
                        )
                    ]

                ])
            )

            return

        # ==================================
        # پرداخت یا رد درخواست
        # ==================================

        if action in ("admin_paid", "admin_reject"):

            # بررسی مجدد وضعیت قبل از هر عملیات
            # اطلاعات ممکن است از زمان نمایش پیام تغییر کرده باشد.
            withdrawal = get_withdrawal(
                withdrawal_id
            )

            if not withdrawal:

                answer(
                    bot,
                    callback,
                    "درخواست پیدا نشد."
                )

                return

            if withdrawal["status"] != "pending":

                show_processed_warning(
                    bot,
                    callback,
                    withdrawal
                )

                return

            if action == "admin_paid":

                result_action = "paid"

            else:

                result_action = "rejected"

            success = process_withdrawal(
                withdrawal_id,
                user_id,
                result_action
            )

            if not success:

                # ممکن است مدیر دیگری هم‌زمان پردازش کرده باشد.
                latest = get_withdrawal(
                    withdrawal_id
                )

                if latest and latest["status"] != "pending":

                    show_processed_warning(
                        bot,
                        callback,
                        latest
                    )

                else:

                    answer(
                        bot,
                        callback,
                        "عملیات انجام نشد؛ دوباره بررسی کنید."
                    )

                return

            answer(
                bot,
                callback,
                "عملیات با موفقیت انجام شد."
            )

            if result_action == "paid":

                owner_text = (
                    "✅ درآمد شما پرداخت شد.\n\n"
                    f"💰 مبلغ: {money(withdrawal['amount'])} تومان\n"
                    f"🧾 شماره درخواست: {withdrawal_id}"
                )

                admin_text = (
                    "✅ درخواست برداشت با موفقیت پرداخت شد.\n\n"
                    f"🧾 شماره درخواست: {withdrawal_id}\n"
                    f"💰 مبلغ: {money(withdrawal['amount'])} تومان\n\n"
                    "این درخواست دیگر قابل پرداخت مجدد نیست."
                )

            else:

                owner_text = (
                    "❌ درخواست برداشت شما رد شد.\n\n"
                    f"🧾 شماره درخواست: {withdrawal_id}\n\n"
                    "مبلغ درخواست به درآمد قابل برداشت شما برگشت داده شد."
                )

                admin_text = (
                    "❌ درخواست برداشت رد شد.\n\n"
                    f"🧾 شماره درخواست: {withdrawal_id}\n\n"
                    "درآمدهای رزروشده دوباره قابل برداشت شدند."
                )

            send(
                bot,
                withdrawal["owner_id"],
                owner_text
            )

            show_screen(
                bot,
                callback,
                admin_text,
                keyboard([
                    [
                        button(
                            "🔙 پنل اصلی",
                            "admin:panel"
                        )
                    ]
                ])
            )

            return

    answer(
        bot,
        callback,
        "گزینه نامعتبر است."
    )
