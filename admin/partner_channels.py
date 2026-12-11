# ==========================================
# مدیریت کانال‌های همکار توسط ادمین
# گسترده‌چی
# ==========================================

import logging
from database.database import connect, permanently_delete_channel
from advertising import panel as advertising_panel
from channels import owner_panel


logger = logging.getLogger("GostardeChi.AdminPartnerChannels")

CHANNELS_PER_PAGE = 5


# ==========================================
# ابزارهای عمومی
# ==========================================

def keyboard(rows):
    return {"inline_keyboard": rows}


def button(text, callback_data):
    return {
        "text": str(text),
        "callback_data": str(callback_data)
    }


def persian_number(value):
    return str(value).translate(
        str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    )


def display(value, default="ثبت نشده"):
    if value is None or value == "":
        return default
    return str(value)


def get_callback_parts(callback):
    data = callback.get("data", "") or ""
    message = callback.get("message") or {}
    chat = message.get("chat") or {}
    sender = callback.get("from") or {}
    return (
        sender.get("id"),
        chat.get("id"),
        message.get("message_id"),
        data
    )


def answer(bot, callback, text=None):
    callback_id = callback.get("id")
    if not callback_id:
        return
    try:
        if text:
            bot.answer_callback_query(callback_id, text)
        else:
            bot.answer_callback_query(callback_id)
    except Exception:
        logger.exception("Partner-channel callback answer failed.")


def edit_or_send(bot, chat_id, message_id, text, markup):
    if chat_id and message_id:
        try:
            result = bot.edit_message_text(
                chat_id,
                message_id,
                text,
                reply_markup=markup
            )
            if result is not None:
                return result
        except Exception:
            logger.exception("Partner-channel message edit failed.")
    return bot.send_message(
        chat_id,
        text,
        reply_markup=markup
    )


def get_channel(channel_id):
    db = connect()
    try:
        return db.execute("""
            SELECT
                c.*,
                u.username AS owner_username,
                u.first_name AS owner_first_name
            FROM channels c
            LEFT JOIN users u ON u.user_id = c.owner_id
            WHERE c.id = ?
        """, (channel_id,)).fetchone()
    finally:
        db.close()


def get_active_partner_channels():
    db = connect()
    try:
        return db.execute("""
            SELECT
                c.*,
                u.username AS owner_username,
                u.first_name AS owner_first_name
            FROM channels c
            LEFT JOIN users u ON u.user_id = c.owner_id
            WHERE c.status = 'active'
            ORDER BY c.average_views DESC, c.id DESC
        """).fetchall()
    finally:
        db.close()


# ==========================================
# فهرست کانال‌ها با صفحه‌بندی
# ==========================================

def show_channels(bot, chat_id, message_id=None, page=0):
    channels = get_active_partner_channels()
    total = len(channels)
    total_pages = max(1, (total + CHANNELS_PER_PAGE - 1) // CHANNELS_PER_PAGE)
    page = max(0, min(int(page), total_pages - 1))

    start = page * CHANNELS_PER_PAGE
    selected = channels[start:start + CHANNELS_PER_PAGE]

    text = (
        "📡 کانال‌های همکار گسترده‌چی\n"
        f"کانال فعال: {persian_number(total)}"
    )

    rows = []

    if not selected:
        text += "\n\nهنوز کانال فعالی ثبت نشده است."
    else:
        text += f"  |  صفحه {persian_number(page + 1)} از {persian_number(total_pages)}"
        for channel in selected:
            channel_name = (
                channel["username"]
                or channel["channel_id"]
                or channel["channel_link"]
                or f"کانال {channel['id']}"
            )
            text += (
                f"\n\n📢 {display(channel['title'], channel_name)}"
                f"\n👥 {persian_number(channel['members'] or 0)}"
                f"  •  👁 {persian_number(channel['average_views'] or 0)}"
            )
            rows.append([
                button(
                    str(channel_name)[:60],
                    f"admin:partner_channels:detail:{channel['id']}"
                )
            ])

    navigation = []
    if page > 0:
        navigation.append(
            button("⬅️ صفحه قبل", f"admin:partner_channels:page:{page - 1}")
        )
    if start + CHANNELS_PER_PAGE < total:
        navigation.append(
            button("صفحه بعد ➡️", f"admin:partner_channels:page:{page + 1}")
        )
    if navigation:
        rows.append(navigation)

    rows.append([
        button("🔙 بازگشت به پنل مدیریت", "admin:panel")
    ])

    return edit_or_send(
        bot,
        chat_id,
        message_id,
        text,
        keyboard(rows)
    )


# ==========================================
# محاسبه سین و درآمد هفته جاری
# ==========================================

def get_weekly_totals(channel_id):
    week_dates = set(owner_panel.get_week_dates())
    rows = owner_panel.get_weekly_channel_data(channel_id)

    total_views = 0
    total_income = 0

    for row in rows:
        recorded_at = owner_panel.parse_database_datetime(
            row["views_recorded_at"]
        )
        if recorded_at is None or recorded_at.date() not in week_dates:
            continue

        total_views += owner_panel.safe_int(row["views_count"])
        total_income += owner_panel.safe_int(row["payment_amount"])

    return total_views, total_income


# ==========================================
# جزئیات یک کانال
# ==========================================

def show_channel_detail(bot, chat_id, message_id, channel_id):
    channel = get_channel(channel_id)

    if not channel or channel["status"] != "active":
        return edit_or_send(
            bot,
            chat_id,
            message_id,
            "❌ این کانال دیگر فعال نیست یا پیدا نشد.",
            keyboard([[
                button("🔙 بازگشت به کانال‌های همکار", "admin:partner_channels")
            ]])
        )

    stats = advertising_panel.get_channel_stats(channel_id)
    weekly_views, weekly_income = get_weekly_totals(channel_id)

    owner_username = channel["owner_username"]
    owner_text = (
        f"@{owner_username.lstrip('@')}"
        if owner_username
        else str(channel["owner_id"])
    )

    channel_username = (
        channel["username"]
        or channel["channel_id"]
        or channel["channel_link"]
        or "ثبت نشده"
    )

    created_at = advertising_panel.format_tehran_datetime(
        channel["created_at"]
    )

    daily_limit = int(channel["daily_capacity"] or 0)
    weekly_limit = int(channel["weekly_capacity"] or 0)

    text = (
        "📡 جزئیات کانال همکار\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📢 کانال: {display(channel['title'], channel_username)}\n"
        f"🔗 شناسه: {display(channel_username)}\n"
        f"👤 صاحب کانال: {owner_text}\n"
        f"🆔 شناسه عددی: {channel['owner_id']}\n"
        f"📅 تاریخ عضویت: {created_at}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👥 اعضا: {persian_number(channel['members'] or 0)}\n"
        f"👁 میانگین بازدید: {persian_number(channel['average_views'] or 0)}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"💰 درآمد این هفته: {persian_number(weekly_income)} تومان\n"
        f"📊 سین این هفته: {persian_number(weekly_views)}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📦 ظرفیت روزانه: {persian_number(daily_limit)}\n"
        f"📅 ظرفیت هفتگی: {persian_number(weekly_limit)}\n"
        f"📍 مصرف ظرفیت امروز: {persian_number(stats['daily'])}"
        + (f" از {persian_number(daily_limit)}" if daily_limit else "")
        + f"\n📍 مصرف ظرفیت این هفته: {persian_number(stats['weekly'])}"
        + (f" از {persian_number(weekly_limit)}" if weekly_limit else "")
    )

    rows = [
        [
            button(
                "🗑 حذف کانال از گسترده",
                f"admin:partner_channels:delete:{channel_id}"
            ),
            button(
                "✉️ پیام به صاحب کانال",
                f"admin:partner_channels:message:{channel_id}"
            )
        ],
        [
            button(
                "🔙 بازگشت به فهرست کانال‌ها",
                "admin:partner_channels"
            )
        ]
    ]

    return edit_or_send(
        bot,
        chat_id,
        message_id,
        text,
        keyboard(rows)
    )


# ==========================================
# تأیید حذف کامل کانال
# ==========================================

def show_delete_confirmation(bot, chat_id, message_id, channel_id):
    channel = get_channel(channel_id)

    if not channel or channel["status"] != "active":
        return edit_or_send(
            bot,
            chat_id,
            message_id,
            "❌ کانال فعال پیدا نشد.",
            keyboard([[
                button("🔙 فهرست کانال‌ها", "admin:partner_channels")
            ]])
        )

    text = (
        "⚠️ تأیید حذف کانال\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📢 {display(channel['channel_link'], channel['channel_id'])}\n\n"
        "با تأیید، کانال به‌طور کامل از گسترده‌چی حذف می‌شود؛ "
        "از فهرست‌ها و آمار فعال خارج خواهد شد و اطلاعات اختصاصی "
        "و ارتباط‌های تبلیغاتی آن طبق روال حذف دائمی صاحب کانال "
        "حذف می‌شوند.\n\n"
        "آیا مطمئن هستید؟"
    )

    return edit_or_send(
        bot,
        chat_id,
        message_id,
        text,
        keyboard([
            [
                button(
                    "✅ بله، حذف کامل شود",
                    f"admin:partner_channels:delete_confirm:{channel_id}"
                ),
                button(
                    "❌ خیر",
                    f"admin:partner_channels:detail:{channel_id}"
                )
            ]
        ])
    )


# ==========================================
# اجرای حذف با همان مسیر حذف دائمی صاحب کانال
# ==========================================

def delete_channel_as_admin(bot, chat_id, message_id, channel_id):
    channel = get_channel(channel_id)

    if not channel or channel["status"] != "active":
        result_text = "❌ کانال فعال پیدا نشد یا قبلاً حذف شده است."
    elif owner_panel.channel_has_active_ads(channel_id):
        result_text = (
            "⛔ حذف انجام نشد؛ این کانال هنوز تبلیغ فعال دارد.\n"
            "پس از پایان تبلیغات دوباره اقدام کنید."
        )
    else:
        owner_id = channel["owner_id"]
        db = connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("""
                SELECT status
                FROM channels
                WHERE id = ? AND owner_id = ?
            """, (channel_id, owner_id)).fetchone()

            if not current or current["status"] != "active":
                db.rollback()
                result = "not_found"
            else:
                db.execute("""
                    UPDATE channels
                    SET status = 'inactive'
                    WHERE id = ? AND owner_id = ?
                """, (channel_id, owner_id))
                db.commit()
                result = permanently_delete_channel(channel_id, owner_id)

                # به‌روزرسانی فوری آمار عمومی پس از خروج کانال از وضعیت فعال
                try:
                    import network_statistics
                    network_statistics.refresh_statistics(force=True)
                except Exception:
                    logger.exception(
                        "Could not refresh network statistics after channel removal."
                    )
        except Exception:
            db.rollback()
            logger.exception(
                "Admin partner-channel deletion failed | channel_id=%s",
                channel_id
            )
            result = "delete_failed"
        finally:
            db.close()

        if result is True:
            result_text = "✅ کانال به‌طور کامل از گسترده‌چی حذف شد."
            try:
                bot.send_message(
                    owner_id,
                    "📢 کانال شما از گسترده حذف شد!\n\n"
                    "می‌توانید دوباره کانالتون رو ثبت کنید. ❤️"
                )
            except Exception:
                logger.exception(
                    "Could not notify channel owner after deletion | owner_id=%s",
                    owner_id
                )
                result_text += (
                    "\n⚠️ حذف انجام شد، اما ارسال پیام اطلاع‌رسانی به صاحب کانال ناموفق بود."
                )
        elif result == "active_ads":
            result_text = (
                "⛔ حذف کامل انجام نشد؛ هنوز انتشار فعال یا انتشار مجدد فعال برای این کانال وجود دارد. "
                "کانال غیرفعال شده و تا تعیین تکلیف تبلیغات در فهرست فعال نمایش داده نمی‌شود."
            )
        elif result == "pending_withdrawal":
            result_text = (
                "⏳ حذف کامل فعلاً ممکن نیست؛ درآمد این کانال داخل درخواست برداشت در انتظار بررسی است. "
                "کانال غیرفعال شده و پس از تعیین تکلیف برداشت می‌توان حذف دائمی را انجام داد."
            )
        else:
            result_text = (
                "❌ حذف کامل انجام نشد. اطلاعات کانال و سوابق مالیِ حذف‌نشده حفظ شده‌اند. "
                "وضعیت کانال را بررسی کنید."
            )

    return edit_or_send(
        bot,
        chat_id,
        message_id,
        result_text,
        keyboard([
            [
                button("📡 فهرست کانال‌های همکار", "admin:partner_channels")
            ],
            [
                button("⚙️ پنل مدیریت", "admin:panel")
            ]
        ])
    )


# ==========================================
# شروع ارسال پیام مستقیم به صاحب کانال
# ==========================================

def start_owner_message(bot, chat_id, channel_id, admin_id, set_state):
    channel = get_channel(channel_id)

    if not channel or channel["status"] != "active":
        bot.send_message(chat_id, "❌ کانال فعال پیدا نشد.")
        return

    set_state(
        admin_id,
        "admin_partner_message",
        {
            "channel_id": channel_id,
            "owner_id": channel["owner_id"]
        }
    )

    bot.send_message(
        chat_id,
        "✉️ متن پیامت رو برای صاحب کانال ارسال کن.\n\n"
        "پیام مستقیماً برای صاحب همین کانال فرستاده می‌شه.\n"
        "برای لغو، /cancel رو ارسال کن."
    )


def handle_owner_message(bot, message, user_id, chat_id, data, clear_state):
    text = (message.get("text") or "").strip()

    if not text:
        bot.send_message(chat_id, "❌ لطفاً متن پیام رو ارسال کن.")
        return True

    if text == "/cancel":
        clear_state(user_id)
        bot.send_message(chat_id, "ارسال پیام لغو شد.")
        return True

    owner_id = data.get("owner_id")
    channel_id = data.get("channel_id")

    channel = get_channel(channel_id) if channel_id else None

    if not channel or channel["owner_id"] != owner_id:
        clear_state(user_id)
        bot.send_message(chat_id, "❌ اطلاعات کانال پیدا نشد؛ ارسال پیام لغو شد.")
        return True

    try:
        bot.send_message(
            owner_id,
            "📩 پیام مدیریت گسترده‌چی:\n\n" + text
        )
    except Exception:
        logger.exception(
            "Admin message to channel owner failed | owner_id=%s",
            owner_id
        )
        bot.send_message(
            chat_id,
            "❌ ارسال پیام برای صاحب کانال ناموفق بود."
        )
        clear_state(user_id)
        return True

    clear_state(user_id)
    bot.send_message(
        chat_id,
        "✅ پیام با موفقیت برای صاحب کانال ارسال شد."
    )
    return True


# ==========================================
# مدیریت Callbackهای این بخش
# ==========================================

def handle_callback(bot, callback, set_state):
    admin_id, chat_id, message_id, data = get_callback_parts(callback)

    if not admin_id or not chat_id:
        return

    if data == "admin:partner_channels":
        show_channels(bot, chat_id, message_id, 0)
        return

    parts = data.split(":")

    if len(parts) == 4 and parts[:3] == ["admin", "partner_channels", "page"]:
        try:
            page = int(parts[3])
        except ValueError:
            return
        show_channels(bot, chat_id, message_id, page)
        return

    if len(parts) == 4 and parts[:3] == ["admin", "partner_channels", "detail"]:
        try:
            channel_id = int(parts[3])
        except ValueError:
            return
        show_channel_detail(bot, chat_id, message_id, channel_id)
        return

    if len(parts) == 4 and parts[:3] == ["admin", "partner_channels", "delete"]:
        try:
            channel_id = int(parts[3])
        except ValueError:
            return
        show_delete_confirmation(bot, chat_id, message_id, channel_id)
        return

    if len(parts) == 4 and parts[:3] == ["admin", "partner_channels", "delete_confirm"]:
        try:
            channel_id = int(parts[3])
        except ValueError:
            return
        delete_channel_as_admin(bot, chat_id, message_id, channel_id)
        return

    if len(parts) == 4 and parts[:3] == ["admin", "partner_channels", "message"]:
        try:
            channel_id = int(parts[3])
        except ValueError:
            return
        start_owner_message(bot, chat_id, channel_id, admin_id, set_state)
        return
