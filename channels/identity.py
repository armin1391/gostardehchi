# ==========================================
# مدیریت شناسه واقعی کانال‌های بله
# ==========================================

from database.database import connect


def get_value(value, key, default=None):
    if isinstance(value, dict):
        return value.get(key, default)
    try:
        return value[key]
    except (TypeError, KeyError, IndexError):
        return getattr(value, key, default)


def resolve_channel_target(bot, channel):
    """
    شناسه مقصد را فقط از API بله تأیید می‌کند.
    شناسه‌های قدیمی تا زمان تأیید، دست‌نخورده می‌مانند.
    """
    if not channel:
        return None

    target_snapshot = get_value(channel, "target_chat_id")
    if target_snapshot:
        return target_snapshot

    saved_target = get_value(channel, "telegram_chat_id")

    # شناسه ذخیره‌شده را در حالت عادی حفظ می‌کنیم؛ فقط خطای قطعی
    # نبودن چت اجازه می‌دهد لینک فعلی دوباره بررسی شود.
    stale_saved_target = None
    if saved_target:
        try:
            checked, check_error = bot.get_chat_with_error(saved_target)
        except Exception:
            return saved_target

        if isinstance(checked, dict) and checked.get("id"):
            return str(checked["id"])

        description = str(
            check_error.get("description", "")
            if isinstance(check_error, dict)
            else ""
        ).lower()

        not_found = any(
            phrase in description
            for phrase in (
                "chat not found",
                "channel not found",
                "not found",
                "chat_id_invalid",
                "invalid chat"
            )
        )

        if not not_found:
            return saved_target

        stale_saved_target = str(saved_target)

    channel_row_id = (
        get_value(channel, "partner_channel_id")
        or get_value(channel, "id")
    )

    candidates = []
    candidate_keys = [
        "channel_link",
        "legacy_channel_id",
        "username"
    ]

    # در رکوردهای انتشار، channel_id شناسه داخلی دیتابیس است؛
    # هرگز آن را به‌عنوان مقصد API امتحان نمی‌کنیم.
    if not get_value(channel, "partner_channel_id"):
        candidate_keys.append("channel_id")

    for key in candidate_keys:
        candidate = get_value(channel, key)
        if candidate and str(candidate) not in candidates:
            candidates.append(str(candidate))

    for candidate in candidates:
        try:
            result, error = bot.get_chat_with_error(candidate)
        except Exception:
            continue

        if not isinstance(result, dict):
            continue

        chat_type = result.get("type")
        real_chat_id = result.get("id")

        if not real_chat_id or (chat_type and chat_type != "channel"):
            continue

        if channel_row_id:
            db = connect()
            try:
                db.execute(
                    """
                    UPDATE channels
                    SET telegram_chat_id = ?
                    WHERE id = ?
                      AND (
                          telegram_chat_id IS NULL
                          OR telegram_chat_id = ''
                          OR telegram_chat_id = ?
                      )
                    """,
                    (
                        str(real_chat_id),
                        channel_row_id,
                        stale_saved_target
                    )
                )
                db.commit()

                saved = db.execute(
                    "SELECT telegram_chat_id FROM channels WHERE id = ?",
                    (channel_row_id,)
                ).fetchone()

                if saved and saved["telegram_chat_id"]:
                    return saved["telegram_chat_id"]
            except Exception:
                db.rollback()
                # شناسه از API تأیید شده؛ خطای ذخیره‌سازی نباید
                # جلوی انتشار در مقصد صحیح را بگیرد.
                return str(real_chat_id)
            finally:
                db.close()

        return str(real_chat_id)

    # اگر API موقتاً در دسترس نبود، رفتار قبلی برای کانال‌های قدیمی حفظ می‌شود.
    return (
        get_value(channel, "legacy_channel_id")
        or (
            None
            if get_value(channel, "partner_channel_id")
            else get_value(channel, "channel_id")
        )
        or get_value(channel, "username")
    )
