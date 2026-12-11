# ==========================================
# سیستم انتشار تبلیغات شمارشی
# گسترده‌چی
# ==========================================

import logging

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from database.database import connect
from channels.identity import resolve_channel_identity, channel_display_name

from config import ADMIN_IDS


# ==========================================
# تنظیمات
# ==========================================

TEHRAN = ZoneInfo("Asia/Tehran")

COUNTING_STEPS = {
    1: "بریم پاکت",
    2: "111",
    3: "222",
    4: "333",
    5: "پرتاب",
    6: "لینک عضویت",
    7: "مبارکتون👆👆"
}

STEP_NAMES = {
    1: "انتشار بریم پاکت",
    2: "انتشار 111",
    3: "انتشار 222",
    4: "انتشار 333",
    5: "انتشار پرتاب",
    6: "انتشار لینک عضویت",
    7: "انتشار پیام مبارکتون"
}

# نقطه یگانه هر کانال
COUNTING_DOT_SORT_ORDER = 0

logger = logging.getLogger(__name__)


# ==========================================
# ابزارهای عمومی
# ==========================================

def now_text():

    return datetime.now(
        TEHRAN
    ).isoformat()


def parse_datetime(value):

    if not value:
        return None

    try:

        result = datetime.fromisoformat(value)

        if result.tzinfo is None:

            result = result.replace(
                tzinfo=TEHRAN
            )

        return result

    except Exception:

        return None


def get_value(obj, key, default=None):

    try:

        if isinstance(obj, dict):

            return obj.get(
                key,
                default
            )

        return getattr(
            obj,
            key,
            default
        )

    except Exception:

        return default


def get_message_id(result):

    if result is None:
        return None

    if isinstance(result, (int, str)):

        return str(result)

    message_id = get_value(
        result,
        "message_id"
    )

    if message_id is None:

        nested_result = get_value(
            result,
            "result"
        )

        if nested_result:

            message_id = get_value(
                nested_result,
                "message_id"
            )

    if message_id is None:

        message = get_value(
            result,
            "message"
        )

        if message:

            message_id = get_value(
                message,
                "message_id"
            )

    if message_id is None:

        message_id = get_value(
            result,
            "id"
        )

    return (
        str(message_id)
        if message_id is not None
        else None
    )


def get_callback_data(callback):

    data = get_value(
        callback,
        "data"
    )

    if data:
        return str(data)

    query = get_value(
        callback,
        "query"
    )

    if query:

        data = get_value(
            query,
            "data"
        )

        if data:
            return str(data)

    return ""


def get_callback_user_id(callback):

    sender = get_value(
        callback,
        "from"
    )

    if sender:

        user_id = get_value(
            sender,
            "id"
        )

        if user_id is not None:
            return str(user_id)

    user_id = get_value(
        callback,
        "user_id"
    )

    if user_id is not None:
        return str(user_id)

    sender = get_value(
        callback,
        "from_user"
    )

    if sender:

        user_id = get_value(
            sender,
            "id"
        )

        if user_id is not None:
            return str(user_id)

    query = get_value(
        callback,
        "query"
    )

    if query:

        sender = get_value(
            query,
            "from"
        )

        if sender:

            user_id = get_value(
                sender,
                "id"
            )

            if user_id is not None:
                return str(user_id)

    return None


def is_admin(user_id):

    if user_id is None:
        return False

    return str(user_id) in [
        str(admin_id)
        for admin_id in ADMIN_IDS
    ]


def answer_callback(
    bot,
    callback,
    text=None
):

    try:

        callback_id = get_value(
            callback,
            "id"
        )

        if callback_id is None:

            query = get_value(
                callback,
                "query"
            )

            if query:

                callback_id = get_value(
                    query,
                    "id"
                )

        if callback_id is not None:

            bot.answer_callback_query(
                callback_id,
                text=text or ""
            )

    except Exception:

        logger.exception(
            "Counting callback answer error"
        )


def make_keyboard(rows):

    return {
        "inline_keyboard": rows
    }


def make_button(text, callback_data):

    return {
        "text": text,
        "callback_data": callback_data
    }


# ==========================================
# دیتابیس
# ==========================================

def get_order(order_id):

    with connect() as conn:

        return conn.execute(
            """
            SELECT *
            FROM orders
            WHERE id = ?
            """,
            (order_id,)
        ).fetchone()


def get_channel(channel_id):

    with connect() as conn:

        return conn.execute(
            """
            SELECT *
            FROM channels
            WHERE id = ?
            """,
            (channel_id,)
        ).fetchone()


def get_order_channel(
    order_id,
    channel_id
):

    with connect() as conn:

        return conn.execute(
            """
            SELECT *
            FROM order_channels
            WHERE order_id = ?
              AND channel_id = ?
            """,
            (
                order_id,
                channel_id
            )
        ).fetchone()


def get_order_channel_by_id(record_id):

    with connect() as conn:

        return conn.execute(
            """
            SELECT *
            FROM order_channels
            WHERE id = ?
            """,
            (record_id,)
        ).fetchone()


def update_order_status(
    order_id,
    status
):

    with connect() as conn:

        conn.execute(
            """
            UPDATE orders
            SET
                status = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                status,
                now_text(),
                order_id
            )
        )


# ==========================================
# سفارش‌های شمارشی تأییدشده
# ==========================================

def get_pending_counting_orders():

    with connect() as conn:

        return conn.execute(
            """
            SELECT
                orders.*,
                users.first_name,
                users.username

            FROM orders

            LEFT JOIN users
                ON users.user_id = orders.customer_id

            WHERE orders.ad_type = 'counting'
              AND orders.status = 'approved'
              AND orders.payment_status IN (
                  'verified',
                  'paid'
              )

            ORDER BY orders.id ASC
            """
        ).fetchall()


def show_counting_orders(
    bot,
    chat_id
):

    orders = get_pending_counting_orders()

    if not orders:

        bot.send_message(
            chat_id,
            "📭 در حال حاضر سفارش شمارشی آماده انتشار نداریم."
        )

        return

    buttons = []

    for order in orders:

        order_id = order["id"]

        minutes = (
            order["counting_duration_minutes"]
            or 0
        )

        buttons.append([
            make_button(
                f"سفارش #{order_id} | {minutes} دقیقه",
                f"counting:order:{order_id}"
            )
        ])

    buttons.append([
        make_button(
            "🔙 بازگشت",
            "counting:back"
        )
    ])

    bot.send_message(
        chat_id,
        "📊 <b>سفارش‌های شمارشی آماده انتشار</b>\n\n"
        "یکی از سفارش‌ها را انتخاب کن:",
        reply_markup=make_keyboard(buttons)
    )


# ==========================================
# کانال‌های فعال
# ==========================================

def get_active_channels():

    with connect() as conn:

        return conn.execute(
            """
            SELECT *
            FROM channels
            WHERE status = 'active'
            ORDER BY average_views DESC
            """
        ).fetchall()


def get_available_channels(order=None):

    # نمایش تمام کانال‌های فعال
    # انتخاب کانال با ادمین است.

    return get_active_channels()


# ==========================================
# ثبت کانال سفارش
# ==========================================

def prepare_one_order_channel(
    order_id,
    channel_id
):

    with connect() as conn:

        existing = conn.execute(
            """
            SELECT *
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

            if existing["status"] in (
                "deleted",
                "delete_failed"
            ):

                return None

            return existing["id"]

        cursor = conn.execute(
            """
            INSERT INTO order_channels (
                order_id,
                channel_id,
                status
            )
            VALUES (?, ?, ?)
            """,
            (
                order_id,
                channel_id,
                "counting_pending"
            )
        )

        return cursor.lastrowid


def prepare_order_channels(
    order_id,
    channels
):

    prepared = []

    for channel in channels:

        record_id = prepare_one_order_channel(
            order_id,
            channel["id"]
        )

        if record_id:

            prepared.append(
                record_id
            )

    return prepared


# ==========================================
# نمایش اطلاعات سفارش
# ==========================================

def show_counting_order(
    bot,
    chat_id,
    order_id
):

    order = get_order(order_id)

    if not order:

        bot.send_message(
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    if order["ad_type"] != "counting":

        bot.send_message(
            chat_id,
            "❌ این سفارش از نوع شمارشی نیست."
        )

        return

    if order["status"] not in (
        "approved",
        "in_progress"
    ):

        bot.send_message(
            chat_id,
            "❌ این سفارش در وضعیت قابل انتشار نیست."
        )

        return

    minutes = (
        order["counting_duration_minutes"]
        or 0
    )

    join_link = (
        order["join_link"]
        or "ثبت نشده"
    )

    channels = get_available_channels(
        order
    )

    if not channels:

        bot.send_message(
            chat_id,
            "❌ هیچ کانال فعالی پیدا نشد."
        )

        return

    text = (
        f"📊 <b>سفارش شمارشی #{order_id}</b>\n\n"
        f"⏱ مدت تبلیغ: {minutes} دقیقه\n"
        f"🔗 لینک عضویت:\n{join_link}\n\n"
        f"📡 تعداد کانال‌های فعال: {len(channels)}\n\n"
        "برای شروع، کانال موردنظر را انتخاب می‌کنی."
    )

    buttons = [
        [
            make_button(
                "🚀 انتشار شمارشی",
                f"counting:start:{order_id}"
            )
        ],
        [
            make_button(
                "🔙 بازگشت",
                "counting:orders"
            )
        ]
    ]

    bot.send_message(
        chat_id,
        text,
        reply_markup=make_keyboard(buttons)
    )


# ==========================================
# انتخاب کانال برای انتشار
# ==========================================

def show_counting_channels(
    bot,
    chat_id,
    order_id
):

    order = get_order(order_id)

    if not order:

        bot.send_message(
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    if order["ad_type"] != "counting":

        bot.send_message(
            chat_id,
            "❌ این سفارش شمارشی نیست."
        )

        return

    channels = get_active_channels()

    if not channels:

        bot.send_message(
            chat_id,
            "❌ هیچ کانال فعالی وجود ندارد."
        )

        return

    buttons = []

    for channel in channels:

        channel_id = channel["id"]

        title = channel_display_name(
            channel,
            default="کانال بدون شناسه عمومی"
        )

        views = (
            channel["average_views"]
            or 0
        )

        buttons.append([
            make_button(
                f"📢 {title} | {views} بازدید",
                f"counting:select:{order_id}:{channel_id}"
            )
        ])

    buttons.append([
        make_button(
            "🌐 انتخاب همه کانال‌ها",
            f"counting:selectall:{order_id}"
        )
    ])

    buttons.append([
        make_button(
            "🔙 بازگشت",
            f"counting:order:{order_id}"
        )
    ])

    bot.send_message(
        chat_id,
        f"📡 <b>انتخاب کانال‌های انتشار</b>\n\n"
        f"سفارش #{order_id}\n\n"
        "یک کانال را انتخاب کن یا برای انتشار در تمام کانال‌ها، "
        "دکمه انتخاب همه را بزن:",
        reply_markup=make_keyboard(buttons)
    )


# ==========================================
# آماده‌سازی انتخاب کانال
# ==========================================

def select_counting_channel(
    bot,
    chat_id,
    order_id,
    channel_id
):

    order = get_order(order_id)

    if not order:

        bot.send_message(
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    if order["status"] not in (
        "approved",
        "in_progress"
    ):

        bot.send_message(
            chat_id,
            "❌ وضعیت سفارش اجازه انتشار نمی‌دهد."
        )

        return

    channel = get_channel(
        channel_id
    )

    if not channel or channel["status"] != "active":

        bot.send_message(
            chat_id,
            "❌ این کانال فعال نیست."
        )

        return

    record_id = prepare_one_order_channel(
        order_id,
        channel_id
    )

    if not record_id:

        bot.send_message(
            chat_id,
            "❌ این کانال قبلاً حذف شده یا قابل استفاده نیست."
        )

        return

    update_order_status(
        order_id,
        "in_progress"
    )

    show_counting_steps(
        bot,
        chat_id,
        order_id,
        str(channel_id)
    )


def select_all_counting_channels(
    bot,
    chat_id,
    order_id
):

    order = get_order(order_id)

    if not order:

        bot.send_message(
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    if order["status"] not in (
        "approved",
        "in_progress"
    ):

        bot.send_message(
            chat_id,
            "❌ وضعیت سفارش اجازه انتشار نمی‌دهد."
        )

        return

    channels = get_active_channels()

    if not channels:

        bot.send_message(
            chat_id,
            "❌ کانالی برای انتشار وجود ندارد."
        )

        return

    prepared = prepare_order_channels(
        order_id,
        channels
    )

    if not prepared:

        bot.send_message(
            chat_id,
            "❌ کانال قابل انتشار جدیدی باقی نمانده است."
        )

        return

    update_order_status(
        order_id,
        "in_progress"
    )

    show_counting_steps(
        bot,
        chat_id,
        order_id,
        "all"
    )


# ==========================================
# نمایش ۷ دکمه انتشار
# ==========================================

def show_counting_steps(
    bot,
    chat_id,
    order_id,
    target
):

    order = get_order(
        order_id
    )

    if not order:

        bot.send_message(
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    if target == "all":

        target_text = "تمام کانال‌های انتخاب‌شده"

    else:

        channel = get_channel(
            int(target)
        )

        if not channel:

            bot.send_message(
                chat_id,
                "❌ کانال پیدا نشد."
            )

            return

        target_text = channel_display_name(
            channel,
            default="کانال بدون شناسه عمومی"
        )

    buttons = []

    for step in range(1, 8):

        buttons.append([
            make_button(
                f"{step}️⃣ {STEP_NAMES[step]}",
                f"counting:step:{order_id}:{target}:{step}"
            )
        ])

    buttons.append([
        make_button(
            "📊 مشاهده وضعیت کانال‌ها",
            f"counting:status:{order_id}"
        )
    ])

    buttons.append([
        make_button(
            "🔙 بازگشت به انتخاب کانال",
            f"counting:channels:{order_id}"
        )
    ])

    bot.send_message(
        chat_id,
        f"✅ <b>منوی انتشار شمارشی</b>\n\n"
        f"📦 سفارش: #{order_id}\n"
        f"📢 مقصد انتشار: {target_text}\n\n"
        "هر مرحله را جداگانه و به ترتیب انتخاب کن.\n"
        "با زدن هر دکمه، فقط همان پیام ارسال می‌شود.",
        reply_markup=make_keyboard(buttons)
    )


# ==========================================
# دریافت کانال‌های آماده انتشار
# ==========================================

def get_counting_channels(
    order_id,
    target="all"
):

    with connect() as conn:

        query = """
            SELECT
                order_channels.*,
                COALESCE(
                    order_channels.target_chat_id,
                    channels.telegram_chat_id,
                    channels.channel_id
                ) AS target_channel,
                channels.id AS partner_channel_id,
                channels.channel_link,
                channels.username,
                channels.channel_id AS legacy_channel_id,
                channels.telegram_chat_id,
                channels.title AS channel_title

            FROM order_channels

            JOIN channels
                ON channels.id = order_channels.channel_id

            WHERE order_channels.order_id = ?
              AND order_channels.status IN (
                  'counting_pending',
                  'counting_preparing',
                  'counting_running'
              )
        """

        params = [order_id]

        if target != "all":

            query += """
                AND order_channels.channel_id = ?
            """

            params.append(
                int(target)
            )

        query += """
            ORDER BY channels.average_views DESC
        """

        return conn.execute(
            query,
            tuple(params)
        ).fetchall()


# ==========================================
# ثبت پیام‌های تبلیغ شمارشی
# ==========================================

def save_counting_message(
    order_channel_id,
    message_type,
    message_id,
    sort_order
):

    with connect() as conn:

        conn.execute(
            """
            INSERT OR REPLACE INTO order_channel_messages (
                order_channel_id,
                message_type,
                message_id,
                sort_order,
                status,
                created_at
            )
            VALUES (?, ?, ?, ?, 'published', ?)
            """,
            (
                order_channel_id,
                message_type,
                str(message_id),
                sort_order,
                now_text()
            )
        )


# ==========================================
# دریافت نقطه یگانه یک کانال
# ==========================================

def get_counting_dot(order_channel_id):

    with connect() as conn:

        return conn.execute(
            """
            SELECT *
            FROM order_channel_messages

            WHERE order_channel_id = ?
              AND sort_order = ?
              AND message_type = 'counting_dot'

            LIMIT 1
            """,
            (
                order_channel_id,
                COUNTING_DOT_SORT_ORDER
            )
        ).fetchone()


# ==========================================
# رزرو نقطه قبل از ارسال
# ==========================================

def reserve_counting_dot(order_channel_id):

    with connect() as conn:

        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO order_channel_messages (
                order_channel_id,
                message_type,
                message_id,
                sort_order,
                status,
                created_at
            )
            VALUES (?, 'counting_dot', '0', ?, 'sending', ?)
            """,
            (
                order_channel_id,
                COUNTING_DOT_SORT_ORDER,
                now_text()
            )
        )

        created = cursor.rowcount == 1

        record = conn.execute(
            """
            SELECT *
            FROM order_channel_messages

            WHERE order_channel_id = ?
              AND sort_order = ?

            LIMIT 1
            """,
            (
                order_channel_id,
                COUNTING_DOT_SORT_ORDER
            )
        ).fetchone()

        return created, record


# ==========================================
# تکمیل ثبت نقطه ارسال‌شده
# ==========================================

def complete_counting_dot(
    order_channel_id,
    message_id
):

    with connect() as conn:

        cursor = conn.execute(
            """
            UPDATE order_channel_messages

            SET
                message_id = ?,
                status = 'published',
                error_message = NULL

            WHERE order_channel_id = ?
              AND sort_order = ?
              AND message_type = 'counting_dot'
              AND status = 'sending'
            """,
            (
                str(message_id),
                order_channel_id,
                COUNTING_DOT_SORT_ORDER
            )
        )

        if cursor.rowcount == 1:
            return True

        record = conn.execute(
            """
            SELECT message_id, status

            FROM order_channel_messages

            WHERE order_channel_id = ?
              AND sort_order = ?
            """,
            (
                order_channel_id,
                COUNTING_DOT_SORT_ORDER
            )
        ).fetchone()

        return bool(
            record
            and record["status"] == "published"
            and str(record["message_id"]) == str(message_id)
        )


# ==========================================
# ثبت خطای ارسال نقطه
# ==========================================

def fail_counting_dot(
    order_channel_id,
    error_message
):

    with connect() as conn:

        conn.execute(
            """
            UPDATE order_channel_messages

            SET
                status = 'send_failed',
                error_message = ?

            WHERE order_channel_id = ?
              AND sort_order = ?
              AND message_type = 'counting_dot'
              AND status = 'sending'
            """,
            (
                str(error_message)[:500],
                order_channel_id,
                COUNTING_DOT_SORT_ORDER
            )
        )


def has_counting_step_messages(order_channel_id):
    with connect() as conn:
        row = conn.execute(
            """
            SELECT 1
            FROM order_channel_messages
            WHERE order_channel_id = ?
              AND message_type != 'counting_dot'
            LIMIT 1
            """,
            (order_channel_id,)
        ).fetchone()
        return bool(row)


# ==========================================
# اطمینان از وجود نقطه یگانه کانال
# ==========================================

def ensure_counting_dot(
    bot,
    order_channel
):

    order_channel_id = order_channel["id"]

    # بررسی نقطه قبلی قبل از انتخاب مقصد؛ برای رکوردهای قدیمی،
    # مقصد همان لینک قدیمی ثبت‌شده است تا پیام‌های یک تبلیغ جابه‌جا نشوند.
    existing = get_counting_dot(
        order_channel_id
    )

    if existing and not order_channel["target_chat_id"]:
        legacy_target = order_channel["legacy_channel_id"]
        if not legacy_target:
            return None

        try:
            verified, _ = bot.get_chat_with_error(
                legacy_target
            )
        except Exception:
            verified = None

        if (
            not isinstance(verified, dict)
            or not verified.get("id")
            or (
                verified.get("type")
                and verified.get("type") != "channel"
            )
        ):
            logger.error(
                "Legacy counting destination could not be verified | record=%s",
                order_channel_id
            )
            return None

        channel_id = str(verified["id"])
        target_snapshot = channel_id

    elif existing and order_channel["target_chat_id"]:
        # اگر نقطه قبلی وجود دارد، مقصد تاریخی آن تغییر نمی‌کند.
        channel_id = str(order_channel["target_chat_id"])
        target_snapshot = channel_id

    else:
        target_identity = resolve_channel_identity(
            bot,
            order_channel,
            use_snapshot=False
        )
        if not target_identity:
            logger.error(
                "Counting destination could not be resolved | record=%s",
                order_channel_id
            )
            return None

        previous_snapshot = order_channel["target_chat_id"]
        target_snapshot = target_identity["chat_id"]
        channel_id = target_identity["send_target"]

        if (
            previous_snapshot
            and str(previous_snapshot) != str(target_snapshot)
        ):
            previous_messages = has_counting_step_messages(
                order_channel_id
            )
            if previous_messages:
                logger.error(
                    "Counting destination changed after sequence messages exist | record=%s",
                    order_channel_id
                )
                return None

            with connect() as conn:
                updated = conn.execute(
                    """
                    UPDATE order_channels
                    SET target_chat_id = ?
                    WHERE id = ?
                      AND target_chat_id = ?
                      AND message_id IS NULL
                      AND published_at IS NULL
                    """,
                    (
                        str(target_snapshot),
                        order_channel_id,
                        str(previous_snapshot)
                    )
                )
                if updated.rowcount != 1:
                    logger.error(
                        "Could not refresh unused counting destination | record=%s",
                        order_channel_id
                    )
                    return None

    if not channel_id or not target_snapshot:
        logger.error(
            "Counting destination could not be resolved | record=%s",
            order_channel_id
        )
        return None

    with connect() as conn:
        conn.execute(
            """
            UPDATE order_channels
            SET target_chat_id = COALESCE(target_chat_id, ?)
            WHERE id = ?
            """,
            (str(target_snapshot), order_channel_id)
        )

    if existing:

        if existing["status"] == "published":

            return existing["message_id"]

        logger.error(
            "Counting dot already reserved or failed | record=%s | status=%s",
            order_channel_id,
            existing["status"]
        )

        return None

    # رزرو نقطه در دیتابیس
    # این کار مانع ارسال مجدد در صورت اجرای هم‌زمان می‌شود.

    created, record = reserve_counting_dot(
        order_channel_id
    )

    if not record:

        logger.error(
            "Counting dot reservation failed | record=%s",
            order_channel_id
        )

        return None

    if not created:

        if record["status"] == "published":

            return record["message_id"]

        logger.error(
            "Counting dot is not ready | record=%s | status=%s",
            order_channel_id,
            record["status"]
        )

        return None

    # ارسال نقطه

    try:

        result = bot.send_message(
            channel_id,
            "."
        )

        message_id = get_message_id(
            result
        )

        if not message_id:

            fail_counting_dot(
                order_channel_id,
                "شناسه پیام نقطه از API دریافت نشد."
            )

            logger.error(
                "Counting dot message ID missing | record=%s",
                order_channel_id
            )

            return None

        saved = complete_counting_dot(
            order_channel_id,
            message_id
        )

        if not saved:

            logger.error(
                "Counting dot database update failed | record=%s | message=%s",
                order_channel_id,
                message_id
            )

            return None

        return message_id

    except Exception as error:

        logger.exception(
            "Counting dot send failed | record=%s",
            order_channel_id
        )

        fail_counting_dot(
            order_channel_id,
            str(error)
        )

        return None


# ==========================================
# بررسی وجود پیام با ترتیب مشخص
# ==========================================

def is_counting_message_saved(
    order_channel_id,
    sort_order
):

    with connect() as conn:

        result = conn.execute(
            """
            SELECT id
            FROM order_channel_messages

            WHERE order_channel_id = ?
              AND sort_order = ?
              AND status = 'published'
            """,
            (
                order_channel_id,
                sort_order
            )
        ).fetchone()

    return result is not None


# ==========================================
# بررسی ارسال قبلی یک مرحله
# ==========================================

def is_step_sent(
    order_channel_id,
    step
):

    # پیام اصلی هر مرحله در sort_order زوج ذخیره می‌شود.

    return is_counting_message_saved(
        order_channel_id,
        step * 2
    )


# ==========================================
# بررسی مراحل قبلی
# ==========================================

def are_previous_steps_sent(
    order_channel_id,
    step
):

    for previous_step in range(1, step):

        if not is_step_sent(
            order_channel_id,
            previous_step
        ):

            return False

    return True


# ==========================================
# ارسال یک مرحله به یک کانال
# ==========================================

def send_step_to_channel(
    bot,
    order,
    order_channel,
    step
):

    order_channel_id = order_channel["id"]

    # تا پیش از اطمینان از نقطه قبلی، مقصد تاریخی را تغییر نمی‌دهیم.
    channel_id = (
        order_channel["target_chat_id"]
        or order_channel["legacy_channel_id"]
    )

    order_id = order["id"]

    # جلوگیری از ارسال تکراری مرحله

    if is_step_sent(
        order_channel_id,
        step
    ):

        return True

    # بررسی ترتیب مراحل

    if not are_previous_steps_sent(
        order_channel_id,
        step
    ):

        logger.warning(
            "Counting previous steps missing | order=%s | channel=%s | step=%s",
            order_id,
            channel_id,
            step
        )

        return False

    # ----------------------------------
    # اطمینان از ارسال نقطه یگانه
    # ----------------------------------

    dot_message_id = ensure_counting_dot(
        bot,
        order_channel
    )

    if not dot_message_id:

        logger.error(
            "Counting dot unavailable | order=%s | channel=%s | step=%s",
            order_id,
            channel_id,
            step
        )

        return False

    # مقصد قطعی نوبت انتشار از دیتابیس خوانده می‌شود؛
    # این کار ادامه مراحل را به همان کانال نقطه متصل می‌کند.
    with connect() as conn:
        target_row = conn.execute(
            "SELECT target_chat_id FROM order_channels WHERE id = ?",
            (order_channel_id,)
        ).fetchone()

    if target_row and target_row["target_chat_id"]:
        target_snapshot = str(target_row["target_chat_id"])

        live_identity = resolve_channel_identity(
            bot,
            order_channel,
            use_snapshot=False
        )
        if not live_identity:
            logger.error(
                "Counting channel identity could not be refreshed | order=%s | record=%s",
                order_id,
                order_channel_id
            )
            return False

        if str(live_identity["chat_id"]) != target_snapshot:
            logger.error(
                "Counting channel identity changed during active sequence | order=%s | record=%s | old=%s | new=%s",
                order_id,
                order_channel_id,
                target_snapshot,
                live_identity["chat_id"]
            )
            return False

        channel_id = live_identity["send_target"]

    if not channel_id:
        return False

    # ----------------------------------
    # ترتیب ذخیره‌سازی پیام مرحله
    # ----------------------------------

    main_sort_order = step * 2

    # ----------------------------------
    # پیام اصلی: متن یا لینک مرحله
    # ----------------------------------

    if step == 6:

        join_link = (
            order["join_link"]
            or ""
        ).strip()

        if not join_link:
            return False

        main_text = join_link

    else:

        main_text = COUNTING_STEPS[step]

    # ارسال پیام اصلی

    result = bot.send_message(
        channel_id,
        main_text
    )

    message_id = get_message_id(
        result
    )

    if not message_id:

        logger.error(
            "Counting main message ID missing | order=%s | channel=%s | step=%s",
            order_id,
            channel_id,
            step
        )

        return False

    # ثبت پیام اصلی با sort_order زوج

    save_counting_message(
        order_channel_id,
        f"counting_{step}",
        message_id,
        main_sort_order
    )

    # ----------------------------------
    # شروع تایمر فقط بعد از لینک عضویت
    # ----------------------------------

    if step == 6:

        started_at = datetime.now(
            TEHRAN
        )

        minutes = int(
            order["counting_duration_minutes"]
        )

        delete_at = started_at + timedelta(
            minutes=minutes
        )

        with connect() as conn:

            conn.execute(
                """
                UPDATE order_channels

                SET
                    message_id = ?,
                    published_at = ?,
                    counting_started_at = ?,
                    counting_delete_at = ?,
                    status = 'counting_running'

                WHERE id = ?
                """,
                (
                    message_id,
                    started_at.isoformat(),
                    started_at.isoformat(),
                    delete_at.isoformat(),
                    order_channel_id
                )
            )

    return True


# ==========================================
# انتشار یک مرحله
# ==========================================

def publish_counting_step(
    bot,
    chat_id,
    order_id,
    target,
    step
):

    if step not in COUNTING_STEPS:

        bot.send_message(
            chat_id,
            "❌ مرحله نامعتبر است."
        )

        return

    order = get_order(
        order_id
    )

    if not order:

        bot.send_message(
            chat_id,
            "❌ سفارش پیدا نشد."
        )

        return

    if order["ad_type"] != "counting":

        bot.send_message(
            chat_id,
            "❌ این سفارش شمارشی نیست."
        )

        return

    if order["status"] not in (
        "in_progress",
        "approved"
    ):

        bot.send_message(
            chat_id,
            "❌ وضعیت سفارش اجازه انتشار نمی‌دهد."
        )

        return

    channels = get_counting_channels(
        order_id,
        target
    )

    if not channels:

        bot.send_message(
            chat_id,
            "❌ کانال آماده انتشاری برای این انتخاب وجود ندارد."
        )

        return

    success_count = 0
    failed_count = 0

    for order_channel in channels:

        try:

            success = send_step_to_channel(
                bot,
                order,
                order_channel,
                step
            )

            if success:

                success_count += 1

            else:

                failed_count += 1

        except Exception:

            logger.exception(
                "Counting publish failed | order=%s | step=%s",
                order_id,
                step
            )

            failed_count += 1

    if target == "all":

        target_text = "تمام کانال‌های انتخاب‌شده"

    else:

        target_text = "کانال انتخاب‌شده"

    text = (
        f"📊 <b>نتیجه {STEP_NAMES[step]}</b>\n\n"
        f"📢 مقصد: {target_text}\n\n"
        f"✅ موفق: {success_count}\n"
        f"❌ ناموفق: {failed_count}"
    )

    if step == 6:

        text += (
            "\n\n⏱ تایمر هر کانال از لحظه انتشار لینک همان کانال شروع شد."
        )

    bot.send_message(
        chat_id,
        text
    )


# ==========================================
# وضعیت انتشار کانال‌ها
# ==========================================

def show_counting_status(
    bot,
    chat_id,
    order_id
):

    with connect() as conn:

        all_channels = conn.execute(
            """
            SELECT
                order_channels.*,
                channels.title AS channel_title,
                COALESCE(
                    order_channels.target_chat_id,
                    channels.telegram_chat_id,
                    channels.channel_id
                ) AS target_channel

            FROM order_channels

            JOIN channels
                ON channels.id = order_channels.channel_id

            WHERE order_channels.order_id = ?

            ORDER BY channels.average_views DESC
            """,
            (order_id,)
        ).fetchall()

    if not all_channels:

        bot.send_message(
            chat_id,
            "هنوز کانالی برای این سفارش ثبت نشده است."
        )

        return

    text = (
        f"📊 <b>وضعیت سفارش شمارشی #{order_id}</b>\n\n"
    )

    for channel in all_channels:

        title = (
            channel["channel_title"]
            or channel["target_channel"]
        )

        status = channel["status"]

        if status == "counting_pending":

            status_text = "در انتظار انتشار"

        elif status == "counting_preparing":

            status_text = "در حال آماده‌سازی"

        elif status == "counting_running":

            status_text = "⏱ در حال شمارش"

        elif status == "deleted":

            status_text = "حذف شده"

        elif status == "delete_failed":

            status_text = "خطا در حذف"

        elif status == "published":

            status_text = "منتشر شده"

        else:

            status_text = status

        text += (
            f"📢 {title}\n"
            f"وضعیت: {status_text}\n"
        )

        started = channel["counting_started_at"]

        delete_at = channel["counting_delete_at"]

        if started:

            text += (
                f"شروع تایمر: {started}\n"
            )

        if delete_at:

            text += (
                f"زمان حذف: {delete_at}\n"
            )

        text += "\n"

    bot.send_message(
        chat_id,
        text
    )


# ==========================================
# مدیریت دکمه‌های شمارشی
# ==========================================

def handle_callback(
    bot,
    callback
):

    user_id = get_callback_user_id(
        callback
    )

    if not is_admin(user_id):

        answer_callback(
            bot,
            callback,
            "⛔ فقط ادمین اجازه دسترسی دارد."
        )

        return

    data = get_callback_data(
        callback
    )

    if not data.startswith("counting:"):
        return

    parts = data.split(":")

    action = (
        parts[1]
        if len(parts) > 1
        else ""
    )

    # ------------------------------
    # سفارش‌های آماده
    # ------------------------------

    if action == "orders":

        answer_callback(
            bot,
            callback
        )

        show_counting_orders(
            bot,
            user_id
        )

        return

    # ------------------------------
    # بازگشت به پنل
    # ------------------------------

    if action == "back":

        answer_callback(
            bot,
            callback
        )

        try:

            from advertising.panel import show_panel

            show_panel(
                bot,
                user_id
            )

        except Exception:

            logger.exception(
                "Counting panel return error"
            )

            bot.send_message(
                user_id,
                "برای بازگشت از منوی اصلی استفاده کن."
            )

        return

    # ------------------------------
    # نمایش سفارش
    # ------------------------------

    if action == "order" and len(parts) >= 3:

        try:

            order_id = int(parts[2])

        except ValueError:

            return

        answer_callback(
            bot,
            callback
        )

        show_counting_order(
            bot,
            user_id,
            order_id
        )

        return

    # ------------------------------
    # شروع و نمایش کانال‌ها
    # ------------------------------

    if action == "start" and len(parts) >= 3:

        try:

            order_id = int(parts[2])

        except ValueError:

            return

        answer_callback(
            bot,
            callback
        )

        order = get_order(
            order_id
        )

        if not order:

            bot.send_message(
                user_id,
                "❌ سفارش پیدا نشد."
            )

            return

        if order["ad_type"] != "counting":

            bot.send_message(
                user_id,
                "❌ سفارش شمارشی نیست."
            )

            return

        minutes = (
            order["counting_duration_minutes"]
            or 0
        )

        if minutes not in (5, 10):

            bot.send_message(
                user_id,
                "❌ مدت سفارش معتبر نیست."
            )

            return

        join_link = (
            order["join_link"]
            or ""
        ).strip()

        if not (
            join_link.startswith("ble.ir/join/")
            or join_link.startswith("https://ble.ir/join/")
        ):

            bot.send_message(
                user_id,
                "❌ لینک عضویت سفارش معتبر نیست."
            )

            return

        if order["status"] not in (
            "approved",
            "in_progress"
        ):

            bot.send_message(
                user_id,
                "❌ وضعیت سفارش اجازه انتشار نمی‌دهد."
            )

            return

        show_counting_channels(
            bot,
            user_id,
            order_id
        )

        return

    # ------------------------------
    # انتخاب یک کانال
    # ------------------------------

    if action == "select" and len(parts) >= 4:

        try:

            order_id = int(parts[2])

            channel_id = int(parts[3])

        except ValueError:

            return

        answer_callback(
            bot,
            callback,
            "در حال آماده‌سازی..."
        )

        select_counting_channel(
            bot,
            user_id,
            order_id,
            channel_id
        )

        return

    # ------------------------------
    # انتخاب همه کانال‌ها
    # ------------------------------

    if action == "selectall" and len(parts) >= 3:

        try:

            order_id = int(parts[2])

        except ValueError:

            return

        answer_callback(
            bot,
            callback,
            "در حال آماده‌سازی همه کانال‌ها..."
        )

        select_all_counting_channels(
            bot,
            user_id,
            order_id
        )

        return

    # ------------------------------
    # بازگشت به انتخاب کانال‌ها
    # ------------------------------

    if action == "channels" and len(parts) >= 3:

        try:

            order_id = int(parts[2])

        except ValueError:

            return

        answer_callback(
            bot,
            callback
        )

        show_counting_channels(
            bot,
            user_id,
            order_id
        )

        return

    # ------------------------------
    # انتشار مرحله
    # ------------------------------

    if action == "step" and len(parts) >= 5:

        try:

            order_id = int(parts[2])

            target = parts[3]

            step = int(parts[4])

        except ValueError:

            return

        answer_callback(
            bot,
            callback,
            "در حال ارسال..."
        )

        publish_counting_step(
            bot,
            user_id,
            order_id,
            target,
            step
        )

        return

    # ------------------------------
    # وضعیت سفارش
    # ------------------------------

    if action == "status" and len(parts) >= 3:

        try:

            order_id = int(parts[2])

        except ValueError:

            return

        answer_callback(
            bot,
            callback
        )

        show_counting_status(
            bot,
            user_id,
            order_id
        )

        return

    answer_callback(
        bot,
        callback,
        "دستور نامعتبر است."
    )


# ==========================================
# پایان فایل
# ==========================================