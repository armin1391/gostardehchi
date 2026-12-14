# ==========================================
# مدیریت مسدودسازی کاربران گسترده‌چی
# ==========================================

import re

from config import ADMIN_IDS
from database.database import connect


PAGE_SIZE = 5


def _admin_ids():
    result = set()
    for value in ADMIN_IDS:
        try:
            result.add(int(value))
        except (TypeError, ValueError):
            pass
    return result


def ensure_tables():
    db = connect()
    try:
        db.execute("""
            CREATE TABLE IF NOT EXISTS banned_users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                reason TEXT NOT NULL,
                banned_at TEXT DEFAULT CURRENT_TIMESTAMP,
                banned_by INTEGER NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS ban_admin_states (
                admin_id INTEGER PRIMARY KEY,
                step TEXT NOT NULL,
                data_json TEXT DEFAULT '{}',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.commit()
    finally:
        db.close()


def is_banned(user_id):
    try:
        if user_id is None:
            return False
        if int(user_id) in _admin_ids():
            return False
        db = connect()
        try:
            return db.execute(
                "SELECT 1 FROM banned_users WHERE user_id = ?",
                (int(user_id),)
            ).fetchone() is not None
        finally:
            db.close()
    except Exception:
        return False


def _get_state(admin_id):
    import json
    db = connect()
    try:
        row = db.execute(
            "SELECT step, data_json FROM ban_admin_states WHERE admin_id = ?",
            (int(admin_id),)
        ).fetchone()
        if not row:
            return None, {}
        try:
            data = json.loads(row["data_json"] or "{}")
        except Exception:
            data = {}
        return row["step"], data
    finally:
        db.close()


def _set_state(admin_id, step, data=None):
    import json
    db = connect()
    try:
        db.execute("""
            INSERT INTO ban_admin_states (admin_id, step, data_json)
            VALUES (?, ?, ?)
            ON CONFLICT(admin_id) DO UPDATE SET
                step = excluded.step,
                data_json = excluded.data_json,
                updated_at = CURRENT_TIMESTAMP
        """, (
            int(admin_id),
            step,
            json.dumps(data or {}, ensure_ascii=False)
        ))
        db.commit()
    finally:
        db.close()


def _clear_state(admin_id):
    db = connect()
    try:
        db.execute(
            "DELETE FROM ban_admin_states WHERE admin_id = ?",
            (int(admin_id),)
        )
        db.commit()
    finally:
        db.close()


def _keyboard(rows):
    return {"inline_keyboard": rows}


def _button(text, callback_data=None, url=None):
    item = {"text": text}
    if callback_data is not None:
        item["callback_data"] = callback_data
    if url is not None:
        item["url"] = url
    return item


def _answer(bot, callback, text=None):
    callback_id = callback.get("id")
    if callback_id:
        try:
            bot.answer_callback_query(callback_id, text)
        except Exception:
            pass


def _edit_or_send(bot, callback, chat_id, text, markup):
    message = callback.get("message") or {}
    message_id = message.get("message_id")
    if message_id is not None:
        try:
            result = bot.edit_message_text(
                chat_id, message_id, text, reply_markup=markup
            )
            if result is not None:
                return
        except Exception:
            pass
    bot.send_message(chat_id, text, reply_markup=markup)


def show_menu(bot, chat_id, callback=None):
    text = "🚫 مدیریت کاربران\n\nیکی از بخش‌های زیر را انتخاب کنید:"
    markup = _keyboard([
        [_button("📋 کاربران بن‌شده", "ban:list:0")],
        [_button("🚫 بن کاربر", "ban:start")],
        [_button("🔙 بازگشت به پنل مدیریت", "admin:panel")]
    ])
    if callback:
        _edit_or_send(bot, callback, chat_id, text, markup)
    else:
        bot.send_message(chat_id, text, reply_markup=markup)


def _show_list(bot, chat_id, page, callback=None):
    page = max(0, int(page))
    db = connect()
    try:
        total = db.execute(
            "SELECT COUNT(*) AS count FROM banned_users"
        ).fetchone()["count"]
        rows = db.execute("""
            SELECT user_id, first_name, username, reason, banned_at
            FROM banned_users
            ORDER BY banned_at DESC, user_id DESC
            LIMIT ? OFFSET ?
        """, (PAGE_SIZE, page * PAGE_SIZE)).fetchall()
    finally:
        db.close()

    text = f"📋 کاربران بن‌شده\n\nتعداد کل: {total}\nصفحه: {page + 1}"
    buttons = []
    for row in rows:
        label = ("@" + row["username"].lstrip("@")) if row["username"] else str(row["user_id"])
        buttons.append([_button(
            f"👤 {label}",
            f"ban:user:{row['user_id']}:{page}"
        )])

    nav = []
    if page > 0:
        nav.append(_button("⬅️ صفحه قبل", f"ban:list:{page - 1}"))
    if (page + 1) * PAGE_SIZE < total:
        nav.append(_button("صفحه بعد ➡️", f"ban:list:{page + 1}"))
    if nav:
        buttons.append(nav)
    buttons.append([_button("🔙 بازگشت", "ban:open")])

    if not rows:
        text += "\n\nهیچ کاربری بن نشده است."

    markup = _keyboard(buttons)
    if callback:
        _edit_or_send(bot, callback, chat_id, text, markup)
    else:
        bot.send_message(chat_id, text, reply_markup=markup)


def _show_user(bot, chat_id, user_id, page, callback):
    db = connect()
    try:
        row = db.execute("""
            SELECT user_id, first_name, username, reason, banned_at
            FROM banned_users
            WHERE user_id = ?
        """, (int(user_id),)).fetchone()
    finally:
        db.close()

    if not row:
        _answer(bot, callback, "این کاربر دیگر در فهرست بن‌شده‌ها نیست.")
        _show_list(bot, chat_id, page, callback)
        return

    username = ("@" + row["username"].lstrip("@")) if row["username"] else "ثبت نشده"
    name = row["first_name"] or "ثبت نشده"
    text = (
        "🚫 اطلاعات کاربر بن‌شده\n\n"
        f"👤 نام: {name}\n"
        f"🆔 آیدی عددی: {row['user_id']}\n"
        f"🔗 یوزرنیم: {username}\n"
        f"📝 دلیل بن: {row['reason']}\n"
        f"🕒 زمان بن: {row['banned_at'] or 'نامشخص'}"
    )
    buttons = [
        [_button("🔓 آنبن کاربر", f"ban:unban:{row['user_id']}:{page}")],
    ]
    if row["username"]:
        buttons.append([_button(
            "🔗 مشاهده پروفایل کاربر",
            url=f"https://ble.ir/{row['username'].lstrip('@')}"
        )])
    buttons.append([_button("🔙 بازگشت به فهرست", f"ban:list:{page}")])
    buttons.append([_button("🏠 بازگشت به مدیریت کاربران", "ban:open")])
    _edit_or_send(bot, callback, chat_id, text, _keyboard(buttons))


def _normalize_digits(value):
    return str(value).translate(str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
        "01234567890123456789"
    ))


def _find_user(target):
    db = connect()
    try:
        if target.isdigit():
            user_id = int(target)
            row = db.execute(
                "SELECT user_id, first_name, username FROM users WHERE user_id = ?",
                (user_id,)
            ).fetchone()
            if row:
                return dict(row)
            return {"user_id": user_id, "first_name": None, "username": None}

        username = target.lstrip("@").strip().lower()
        row = db.execute("""
            SELECT user_id, first_name, username
            FROM users
            WHERE lower(replace(username, '@', '')) = ?
            LIMIT 1
        """, (username,)).fetchone()
        return dict(row) if row else None
    finally:
        db.close()


def handle_message(bot, message):
    user = message.get("from") or {}
    admin_id = user.get("id")
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    if admin_id is None or chat_id is None or int(admin_id) not in _admin_ids():
        return False

    step, data = _get_state(admin_id)
    if not step:
        return False

    text = (message.get("text") or "").strip()

    if step == "await_target":
        target = _normalize_digits(text).strip()
        if not (re.fullmatch(r"[0-9]{1,20}", target) or
                re.fullmatch(r"@?[A-Za-z0-9_]{5,32}", target)):
            bot.send_message(
                chat_id,
                "❌ شناسه معتبر نیست. آیدی عددی یا یوزرنیم با @ را بفرستید."
            )
            return True

        user_record = _find_user(target)
        if not user_record:
            bot.send_message(
                chat_id,
                "❌ این یوزرنیم در کاربران ثبت‌شده ربات پیدا نشد.\n"
                "لطفاً آیدی عددی کاربر را ارسال کنید."
            )
            return True

        target_id = int(user_record["user_id"])
        if target_id in _admin_ids():
            bot.send_message(chat_id, "⛔ امکان بن کردن مدیر ربات وجود ندارد.")
            return True

        db = connect()
        try:
            exists = db.execute(
                "SELECT 1 FROM banned_users WHERE user_id = ?",
                (target_id,)
            ).fetchone()
        finally:
            db.close()
        if exists:
            _clear_state(admin_id)
            bot.send_message(chat_id, "⚠️ این کاربر از قبل بن شده است.")
            return True

        data = {
            "user_id": target_id,
            "first_name": user_record.get("first_name"),
            "username": user_record.get("username")
        }
        _set_state(admin_id, "await_reason", data)
        bot.send_message(
            chat_id,
            "📝 حالا دلیل بن کاربر را ارسال کنید.\n"
            "مثال: ارسال پیام تبلیغاتی نامرتبط"
        )
        return True

    if step == "await_reason":
        reason = text.strip()
        if not reason:
            bot.send_message(chat_id, "❌ دلیل بن نمی‌تواند خالی باشد.")
            return True
        if len(reason) > 500:
            bot.send_message(chat_id, "❌ دلیل بن حداکثر ۵۰۰ کاراکتر باشد.")
            return True

        target_id = int(data.get("user_id"))
        if target_id in _admin_ids():
            _clear_state(admin_id)
            bot.send_message(chat_id, "⛔ امکان بن کردن مدیر ربات وجود ندارد.")
            return True

        db = connect()
        try:
            db.execute("""
                INSERT INTO banned_users (
                    user_id, first_name, username, reason, banned_by
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                target_id,
                data.get("first_name"),
                data.get("username"),
                reason,
                int(admin_id)
            ))
            db.commit()
        finally:
            db.close()

        _clear_state(admin_id)

        # حذف کیبورد اصلی کاربر؛ هیچ پیام متنی برای او ارسال نمی‌شود.
        try:
            result = bot.send_message(
                target_id,
                "\u2063",
                reply_markup={"remove_keyboard": True}
            )
            if isinstance(result, dict) and result.get("message_id"):
                bot.delete_message(target_id, result["message_id"])
        except Exception:
            pass

        bot.send_message(
            chat_id,
            "✅ کاربر با موفقیت بن شد.\n\n"
            f"🆔 آیدی عددی: {target_id}\n"
            f"🔗 یوزرنیم: {('@' + data['username'].lstrip('@')) if data.get('username') else 'ثبت نشده'}\n"
            f"📝 دلیل: {reason}"
        )
        return True

    return False


def handle_callback(bot, callback):
    user = callback.get("from") or {}
    admin_id = user.get("id")
    message = callback.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    data = callback.get("data") or ""

    if admin_id is None or chat_id is None or int(admin_id) not in _admin_ids():
        return

    _answer(bot, callback)

    if data == "ban:open":
        show_menu(bot, chat_id, callback)
        return

    if data == "ban:start":
        _set_state(admin_id, "await_target", {})
        bot.send_message(
            chat_id,
            "🚫 آیدی عددی کاربر یا یوزرنیم او را با @ ارسال کنید.\n\n"
            "مثال: 123456789 یا @username"
        )
        return

    if data.startswith("ban:list:"):
        try:
            page = int(data.split(":")[2])
        except (IndexError, ValueError):
            page = 0
        _show_list(bot, chat_id, page, callback)
        return

    if data.startswith("ban:user:"):
        try:
            _, _, user_id, page = data.split(":")
            _show_user(bot, chat_id, int(user_id), int(page), callback)
        except (ValueError, IndexError):
            _answer(bot, callback, "شناسه کاربر نامعتبر است.")
        return

    if data.startswith("ban:unban:"):
        try:
            _, _, user_id, page = data.split(":")
            user_id = int(user_id)
            page = int(page)
        except (ValueError, IndexError):
            _answer(bot, callback, "شناسه کاربر نامعتبر است.")
            return

        db = connect()
        try:
            cursor = db.execute(
                "DELETE FROM banned_users WHERE user_id = ?",
                (user_id,)
            )
            db.commit()
            removed = cursor.rowcount > 0
        finally:
            db.close()

        if removed:
            _answer(bot, callback, "کاربر از بن خارج شد.")
            bot.send_message(
                chat_id,
                f"✅ کاربر {user_id} آنبن شد و محدودیت بن برای او برداشته شد."
            )
        else:
            _answer(bot, callback, "این کاربر در فهرست بن‌شده‌ها نبود.")
        _show_list(bot, chat_id, page)
        return
