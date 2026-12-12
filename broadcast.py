# ==========================================
# سیستم همگانی گسترده‌چی
# تمام منطق همگانی در همین فایل قرار دارد.
# ==========================================

import logging
import threading

from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED

from config import ADMIN_IDS
from database.database import connect


logger = logging.getLogger("GostardeChi.Broadcast")

# تعداد ارسال‌های هم‌زمان
# برای جلوگیری از فشار بیش از حد به API، فعلاً ۸ درخواست هم‌زمان
MAX_WORKERS = 8

# وضعیت مراحل همگانی هر مدیر
_STATES = {}

# همگانی‌های در حال اجرا
_JOBS = {}

_LOCK = threading.RLock()


# ==========================================
# ابزارهای عمومی
# ==========================================

def _is_admin(user_id):
    try:
        return int(user_id) in [int(item) for item in ADMIN_IDS]
    except (TypeError, ValueError):
        return False


def _keyboard(rows):
    return {
        "inline_keyboard": rows
    }


def _button(text, callback_data):
    return {
        "text": text,
        "callback_data": callback_data
    }


def _answer(bot, callback, text=None, show_alert=False):
    callback_id = callback.get("id")

    if not callback_id:
        return

    try:
        bot.answer_callback_query(
            callback_id,
            text,
            show_alert
        )
    except Exception:
        logger.exception("Broadcast callback answer failed.")


def _edit(bot, chat_id, message_id, text, buttons=None):
    if not chat_id or not message_id:
        return

    markup = _keyboard(buttons or [])

    try:
        bot.edit_message_text(
            chat_id,
            message_id,
            text,
            reply_markup=markup
        )
    except Exception:
        logger.exception("Broadcast message edit failed.")


def _cancel_keyboard():
    return [[
        _button("❌ لغو", "broadcast:cancel")
    ]]


def _send_message_prompt(bot, chat_id, admin_id, state):
    with _LOCK:
        _STATES[admin_id] = state

    bot.send_message(
        chat_id,
        "📨 پیام موردنظر برای همگانی را همین‌جا ارسال یا فوروارد کن.\n\n"
        "اگر پیام متن باشد، متن آن برای گیرنده‌ها ارسال می‌شود.\n"
        "اگر پیام رسانه‌ای یا فورواردی باشد، همان پیام فوروارد می‌شود.\n\n"
        "بعد از دریافت پیام، پیش‌نمایش و دکمه تأیید نمایش داده می‌شود.",
        reply_markup=_keyboard(_cancel_keyboard())
    )


# ==========================================
# نمایش منوی همگانی
# ==========================================

def show_menu(bot, chat_id, admin_id):
    if not _is_admin(admin_id):
        return

    with _LOCK:
        if admin_id in _JOBS:
            bot.send_message(
                chat_id,
                "⚠️ همگانی قبلی هنوز در حال اجراست. ابتدا آن را تمام یا لغو کن."
            )
            return

        _STATES[admin_id] = {
            "step": "select_type",
            "chat_id": chat_id
        }

    bot.send_message(
        chat_id,
        "📢 **همگانی گسترده‌چی**\n\n"
        "نوع همگانی را انتخاب کن:",
        reply_markup=_keyboard([
            [
                _button("👤 همگانی در پیوی", "broadcast:type:private")
            ],
            [
                _button("📨 همگانی به صاحبان کانال", "broadcast:type:owners")
            ],
            [
                _button("📢 همگانی در کانال‌ها", "broadcast:type:channels")
            ],
            [
                _button("❌ لغو", "broadcast:cancel")
            ]
        ])
    )


# ==========================================
# دریافت فهرست گیرندگان
# ==========================================

def _get_recipients(audience):
    """
    audience:
        admins  = فقط ادمین‌های فعلی config.py
        all     = تمام کاربران ثبت‌شده + تمام ادمین‌ها
        channels = تمام کانال‌هایی که status آن‌ها active است
    """

    if audience == "admins":
        recipients = []

        for admin_id in ADMIN_IDS:
            try:
                recipients.append(str(int(admin_id)))
            except (TypeError, ValueError):
                continue

        return list(dict.fromkeys(recipients))

    db = connect()

    try:
        if audience == "all":
            rows = db.execute(
                """
                SELECT user_id
                FROM users
                WHERE user_id IS NOT NULL
                """
            ).fetchall()

            recipients = [
                str(row["user_id"])
                for row in rows
                if row["user_id"] is not None
            ]

            # مطمئن می‌شویم تمام ادمین‌ها، حتی اگر قبلاً در users
            # ثبت نشده باشند، در همگانی همه کاربران قرار بگیرند.
            for admin_id in ADMIN_IDS:
                try:
                    recipients.append(str(int(admin_id)))
                except (TypeError, ValueError):
                    continue

            return list(dict.fromkeys(recipients))

        if audience == "channels":
            rows = db.execute(
                """
                SELECT channel_id
                FROM channels
                WHERE status = 'active'
                  AND channel_id IS NOT NULL
                """
            ).fetchall()

            recipients = [
                str(row["channel_id"])
                for row in rows
                if row["channel_id"]
            ]

            return list(dict.fromkeys(recipients))

        if audience == "owners":
            rows = db.execute(
                """
                SELECT DISTINCT owner_id
                FROM channels
                WHERE status = 'active'
                  AND owner_id IS NOT NULL
                """
            ).fetchall()

            return list(dict.fromkeys(
                str(row["owner_id"])
                for row in rows
                if row["owner_id"] is not None
            ))

        return []

    finally:
        db.close()



# ==========================================
# دریافت پیام مدیر و ساخت پیش‌نمایش
# ==========================================

def handle_message(bot, message):
    sender = message.get("from") or {}
    admin_id = sender.get("id")

    if not _is_admin(admin_id):
        return False

    with _LOCK:
        state = _STATES.get(admin_id)

        if not state or state.get("step") != "awaiting_message":
            return False

    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    message_id = message.get("message_id")

    if chat_id is None or message_id is None:
        bot.send_message(
            chat_id,
            "❌ اطلاعات پیام دریافت نشد. دوباره پیام را ارسال کن."
        )
        return True

    text = message.get("text")

    is_forwarded = any(
        message.get(key)
        for key in (
            "forward_from",
            "forward_from_chat",
            "forward_from_message_id",
            "forward_date",
            "forward_origin",
            "forward_sender_name"
        )
    )

    is_text = (
        isinstance(text, str)
        and bool(text)
        and not is_forwarded
    )

    # پیش‌فرض برای پیام‌های معمولی و رسانه‌های ارسال‌شده توسط مدیر
    source_chat_id = chat_id
    source_message_id = message_id

    # دریافت مبدأ اصلی پیام فورواردشده از کانال
    if is_forwarded:
        forward_from_chat = message.get("forward_from_chat") or {}

        if isinstance(forward_from_chat, dict):
            source_chat_id = forward_from_chat.get("id")
        else:
            source_chat_id = None

        source_message_id = message.get("forward_from_message_id")

        if source_chat_id is None or source_message_id is None:
            bot.send_message(
                chat_id,
                "❌ اطلاعات کانال مبدأ پیام فورواردشده دریافت نشد.\n\n"
                "لطفاً پیام را مستقیماً از کانال اصلی فوروارد کن."
            )
            return True

    # متن دقیقاً به شکل متن ارسال می‌شود.
    # هر نوع محتوای غیرمتنی از پیام اصلی فوروارد خواهد شد.
    if is_text:
        preview_text = (
            "👁 پیش‌نمایش همگانی\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            + text[:3000]
            + ("\n\n... (ادامه متن در ارسال اصلی)" if len(text) > 3000 else "")
            + "\n\n━━━━━━━━━━━━━━━━━━\n"
            "آیا ارسال این پیام تأیید می‌شود؟"
        )

        preview_result = bot.send_message(
            chat_id,
            preview_text,
            reply_markup=_keyboard([
                [
                    _button("✅ ارسال همگانی", "broadcast:confirm")
                ],
                [
                    _button("❌ لغو", "broadcast:cancel")
                ]
            ])
        )

    else:
        # پیش‌نمایش از همان کانال و پیام اصلی ساخته می‌شود.
        preview_result = bot.forward_message(
            chat_id,
            source_chat_id,
            source_message_id
        )

        if preview_result:
            preview_result = bot.send_message(
                chat_id,
                "👁 پیش‌نمایش پیام همگانی\n\n"
                "اگر پیام درست است، ارسال را تأیید کن.",
                reply_markup=_keyboard([
                    [
                        _button("✅ ارسال همگانی", "broadcast:confirm")
                    ],
                    [
                        _button("❌ لغو", "broadcast:cancel")
                    ]
                ])
            )

    if not preview_result:
        bot.send_message(
            chat_id,
            "❌ ساخت پیش‌نمایش ناموفق بود. پیام را دوباره ارسال کن."
        )
        return True

    preview_message_id = (
        preview_result.get("message_id")
        if isinstance(preview_result, dict)
        else None
    )

    if preview_message_id is None:
        bot.send_message(
            chat_id,
            "❌ شناسه پیش‌نمایش دریافت نشد. دوباره تلاش کن."
        )
        return True

    with _LOCK:
        current = _STATES.get(admin_id)

        if not current or current.get("step") != "awaiting_message":
            return True

        current.update({
            "step": "preview",
            "source_chat_id": source_chat_id,
            "source_message_id": source_message_id,
            "is_text": is_text,
            "text": text if is_text else None,
            "preview_message_id": preview_message_id
        })

    return True



# ==========================================
# ارسال یک پیام به یک گیرنده
# ==========================================

def _send_to_one(bot, job, target_id):
    try:
        if job["is_text"]:
            result = bot.send_message(
                target_id,
                job["text"]
            )
        else:
            result = bot.forward_message(
                target_id,
                job["source_chat_id"],
                job["source_message_id"]
            )

        return result is not None

    except Exception:
        logger.exception(
            "Broadcast send failed | target=%s",
            target_id
        )
        return False


# ==========================================
# اجرای همگانی در پس‌زمینه
# ==========================================

def _run_broadcast(bot, admin_id, job):
    success = 0
    failed = 0
    recipients = []

    try:
        recipients = _get_recipients(job["audience"])
        total = len(recipients)

        if not total:
            final_text = (
                "⚠️ همگانی انجام نشد.\n\n"
                "هیچ گیرنده‌ای برای این دسته پیدا نشد.\n\n"
                "✅ ارسال موفق: ۰\n"
                "❌ ارسال ناموفق: ۰"
            )
            _edit(
                bot,
                job["chat_id"],
                job["preview_message_id"],
                final_text
            )
            return

        iterator = iter(recipients)
        pending = set()

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:

            # فقط به تعداد کارگرها درخواست در صف قرار می‌دهیم
            for _ in range(MAX_WORKERS):
                if job["cancel_event"].is_set():
                    break

                target = next(iterator, None)

                if target is None:
                    break

                pending.add(
                    executor.submit(
                        _send_to_one,
                        bot,
                        job,
                        target
                    )
                )

            while pending:
                done, pending = wait(
                    pending,
                    return_when=FIRST_COMPLETED
                )

                for future in done:
                    try:
                        if future.result():
                            success += 1
                        else:
                            failed += 1
                    except Exception:
                        failed += 1
                        logger.exception("Broadcast worker error.")

                # بعد از لغو، گیرنده جدیدی به صف اضافه نمی‌شود.
                if job["cancel_event"].is_set():
                    continue

                # جایگزینی کارهای تمام‌شده برای حفظ سرعت
                while len(pending) < MAX_WORKERS:
                    target = next(iterator, None)

                    if target is None:
                        break

                    pending.add(
                        executor.submit(
                            _send_to_one,
                            bot,
                            job,
                            target
                        )
                    )

        attempted = success + failed
        not_sent = max(0, total - attempted)

        if job["cancel_event"].is_set():
            title = "⛔ همگانی لغو شد."
        else:
            title = "✅ همگانی به پایان رسید."

        final_text = (
            f"{title}\n\n"
            f"👥 تعداد گیرندگان: {total:,}\n"
            f"✅ ارسال موفق: {success:,}\n"
            f"❌ ارسال ناموفق: {failed:,}"
        )

        if not_sent:
            final_text += (
                f"\n⏸ ارسال‌نشده به‌دلیل لغو: {not_sent:,}"
            )

        _edit(
            bot,
            job["chat_id"],
            job["preview_message_id"],
            final_text
        )

        logger.info(
            "Broadcast finished | admin=%s | audience=%s | total=%s | success=%s | failed=%s | not_sent=%s",
            admin_id,
            job["audience"],
            total,
            success,
            failed,
            not_sent
        )

    except Exception:
        logger.exception("Broadcast process failed.")

        _edit(
            bot,
            job["chat_id"],
            job["preview_message_id"],
            "❌ هنگام اجرای همگانی خطایی رخ داد.\n\n"
            f"✅ ارسال موفق: {success:,}\n"
            f"❌ ارسال ناموفق: {failed:,}"
        )

    finally:
        with _LOCK:
            _JOBS.pop(admin_id, None)
            _STATES.pop(admin_id, None)


# ==========================================
# مدیریت دکمه‌های همگانی
# ==========================================

def handle_callback(bot, callback):
    data = callback.get("data", "")

    sender = callback.get("from") or {}
    admin_id = sender.get("id")

    message = callback.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")

    if not _is_admin(admin_id):
        _answer(
            bot,
            callback,
            "⛔ فقط مدیران اجازه استفاده از همگانی را دارند.",
            True
        )
        return

    if chat_id is None:
        _answer(bot, callback)
        return

    # --------------------------------------
    # شروع همگانی
    # --------------------------------------

    if data == "broadcast:open":
        _answer(bot, callback)
        show_menu(bot, chat_id, admin_id)
        return

    # --------------------------------------
    # انتخاب همگانی صاحبان کانال‌های فعال
    # --------------------------------------

    if data == "broadcast:type:owners":
        _answer(bot, callback)

        _send_message_prompt(
            bot,
            chat_id,
            admin_id,
            {
                "step": "awaiting_message",
                "chat_id": chat_id,
                "audience": "owners",
                "audience_title": "صاحبان کانال‌های فعال"
            }
        )
        return

    # --------------------------------------
    # انتخاب همگانی کانال‌ها
    # --------------------------------------

    if data == "broadcast:type:channels":
        _answer(bot, callback)

        _send_message_prompt(
            bot,
            chat_id,
            admin_id,
            {
                "step": "awaiting_message",
                "chat_id": chat_id,
                "audience": "channels",
                "audience_title": "کانال‌های فعال"
            }
        )
        return

    # --------------------------------------
    # انتخاب همگانی پیوی
    # --------------------------------------

    if data == "broadcast:type:private":
        _answer(bot, callback)

        with _LOCK:
            _STATES[admin_id] = {
                "step": "select_audience",
                "chat_id": chat_id
            }

        bot.send_message(
            chat_id,
            "👤 همگانی پیوی برای چه کسانی ارسال شود؟",
            reply_markup=_keyboard([
                [
                    _button("🛡 فقط ادمین‌ها", "broadcast:audience:admins")
                ],
                [
                    _button("👥 همه کاربران", "broadcast:audience:all")
                ],
                [
                    _button("❌ لغو", "broadcast:cancel")
                ]
            ])
        )
        return

    # --------------------------------------
    # انتخاب دسته مخاطبان پیوی
    # --------------------------------------

    if data in (
        "broadcast:audience:admins",
        "broadcast:audience:all"
    ):
        _answer(bot, callback)

        audience = (
            "admins"
            if data.endswith(":admins")
            else "all"
        )

        audience_title = (
            "ادمین‌های فعلی"
            if audience == "admins"
            else "تمام کاربران"
        )

        _send_message_prompt(
            bot,
            chat_id,
            admin_id,
            {
                "step": "awaiting_message",
                "chat_id": chat_id,
                "audience": audience,
                "audience_title": audience_title
            }
        )
        return

    # --------------------------------------
    # لغو همگانی یا مرحله جاری
    # --------------------------------------

    if data == "broadcast:cancel":
        _answer(
            bot,
            callback,
            "درخواست لغو شد."
        )

        with _LOCK:
            job = _JOBS.get(admin_id)

            if job:
                job["cancel_event"].set()
                return

            state = _STATES.pop(admin_id, None)

        if state and state.get("preview_message_id"):
            _edit(
                bot,
                chat_id,
                state["preview_message_id"],
                "❌ همگانی لغو شد."
            )
        else:
            bot.send_message(
                chat_id,
                "❌ عملیات همگانی لغو شد."
            )

        return

    # --------------------------------------
    # تأیید نهایی ارسال
    # --------------------------------------

    if data == "broadcast:confirm":
        _answer(bot, callback)

        with _LOCK:
            state = _STATES.get(admin_id)

            if not state or state.get("step") != "preview":
                bot.send_message(
                    chat_id,
                    "⚠️ پیش‌نمایش معتبر نیست. دوباره همگانی را شروع کن."
                )
                return

            if admin_id in _JOBS:
                bot.send_message(
                    chat_id,
                    "⚠️ این همگانی قبلاً شروع شده است."
                )
                return

            import threading

            job = {
                "chat_id": chat_id,
                "preview_message_id": state["preview_message_id"],
                "source_chat_id": state["source_chat_id"],
                "source_message_id": state["source_message_id"],
                "is_text": state["is_text"],
                "text": state.get("text"),
                "audience": state["audience"],
                "cancel_event": threading.Event()
            }

            _JOBS[admin_id] = job
            state["step"] = "sending"

        _edit(
            bot,
            chat_id,
            job["preview_message_id"],
            "⏳ همگانی شروع شد...\n\n"
            "ارسال‌ها در حال انجام هستند.\n"
            "برای توقف ارسال‌های باقی‌مانده، دکمه لغو را بزن.",
            [
                [
                    _button("⛔ لغو همگانی", "broadcast:cancel")
                ]
            ]
        )

        thread = threading.Thread(
            target=_run_broadcast,
            args=(bot, admin_id, job),
            daemon=True
        )
        thread.start()
        return

    _answer(
        bot,
        callback,
        "دستور همگانی ناشناخته است.",
        True
    )
