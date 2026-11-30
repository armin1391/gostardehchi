
# ==========================================
# آمار کلی ربات گسترده‌چی
# نمایش آمار اختصاصی مدیران
# ==========================================

import logging

from database.database import connect
import network_statistics


logger = logging.getLogger("GostardeChi.AdminStatistics")


# ==========================================
# دریافت آمار کاربران و مشتریان
# ==========================================

def get_user_statistics():

    db = connect()

    try:

        # تعداد کل کاربران ثبت‌شده در ربات
        users = db.execute("""
            SELECT COUNT(*) AS total_users
            FROM users
        """).fetchone()

        # تعداد مشتریان یکتا با حداقل یک سفارش
        # که توسط مدیر تأیید شده باشد
        customers = db.execute("""
            SELECT COUNT(DISTINCT customer_id) AS total_customers
            FROM orders
            WHERE
                status = 'approved'
                AND payment_status = 'verified'
                AND reviewed_by IS NOT NULL
        """).fetchone()

        return {
            "total_users": int(
                users["total_users"] or 0
            ),

            "total_customers": int(
                customers["total_customers"] or 0
            )
        }

    finally:

        db.close()


# ==========================================
# دریافت آمار کامل ربات
# ==========================================

def get_all_statistics(force_network_refresh=False):

    # آمار کاربران و مشتریان
    user_stats = get_user_statistics()

    # استفاده از همان سیستم آمار شبکه
    # که کاربران عادی نیز مشاهده می‌کنند
    network_stats = network_statistics.refresh_statistics(
        force=force_network_refresh
    )

    if network_stats is None:
        raise RuntimeError(
            "دریافت آمار شبکه با مشکل مواجه شد."
        )

    return {
        "total_users": user_stats["total_users"],

        "total_customers": user_stats["total_customers"],

        "total_channels": int(
            network_stats["total_channels"] or 0
        ),

        "total_members": int(
            network_stats["total_members"] or 0
        ),

        "last_updated": network_stats.get(
            "last_updated",
            "نامشخص"
        )
    }


# ==========================================
# ساخت متن آمار
# ==========================================

def build_statistics_text(statistics):

    return (
        "📊 آمار کلی ربات گسترده‌چی\n"
        "━━━━━━━━━━━━━━━━━━\n\n"

        "👥 بخش کاربران\n"
        f"👤 کل کاربران ربات: "
        f"{statistics['total_users']:,}\n\n"

        "🛒 بخش مشتریان\n"
        f"💳 مشتریان تأییدشده: "
        f"{statistics['total_customers']:,}\n\n"

        "🌐 بخش شبکه گسترده‌چی\n"
        f"📢 کانال‌های فعال: "
        f"{statistics['total_channels']:,}\n"

        f"👥 مجموع اعضای کانال‌ها: "
        f"{statistics['total_members']:,}\n\n"

        "━━━━━━━━━━━━━━━━━━\n"
        f"🕒 آخرین بروزرسانی آمار شبکه:\n"
        f"{statistics['last_updated']}\n\n"

        "📌 مشتری تأییدشده یعنی کاربری که "
        "حداقل یک سفارش تبلیغاتی او توسط مدیریت تأیید شده باشد."
    )


# ==========================================
# صفحه نمایش آمار
# ==========================================

def show_statistics(
    bot,
    chat_id,
    force_network_refresh=False
):

    try:

        statistics = get_all_statistics(
            force_network_refresh=force_network_refresh
        )

        message_text = build_statistics_text(
            statistics
        )

        keyboard = {
            "inline_keyboard": [
                [
                    {
                        "text": "🔄 بروزرسانی آمار",
                        "callback_data": "admin:statistics:refresh"
                    }
                ],
                [
                    {
                        "text": "🔙 بازگشت به پنل مدیریت",
                        "callback_data": "admin:panel"
                    }
                ]
            ]
        }

        return bot.send_message(
            chat_id,
            message_text,
            reply_markup=keyboard
        )

    except Exception:

        logger.exception(
            "Admin statistics display failed."
        )

        return bot.send_message(
            chat_id,
            "❌ دریافت آمار کلی ربات با مشکل مواجه شد.\n\n"
            "لطفاً دوباره تلاش کنید."
        )
