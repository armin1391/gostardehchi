# ==========================================
# مدیریت هویت و مقصد کانال‌های بله
# ==========================================

import logging
import re

from database.database import connect


logger = logging.getLogger("GostardeChi.ChannelIdentity")


def get_value(value, key, default=None):
    if isinstance(value, dict):
        return value.get(key, default)
    try:
        return value[key]
    except (TypeError, KeyError, IndexError):
        return getattr(value, key, default)


def normalize_channel_identifier(value):
    if value is None:
        return None

    value = str(value).strip()
    if not value:
        return None

    if value.startswith("@") or value.lstrip("-").isdigit():
        return value

    match = re.fullmatch(
        r"(?:https?://)?ble\.ir/([A-Za-z0-9_]+)/?",
        value,
        re.IGNORECASE
    )
    if match:
        return "@" + match.group(1)

    if re.fullmatch(r"[A-Za-z0-9_]{3,64}", value):
        return "@" + value

    return value


def channel_display_name(channel, default="کانال خصوصی"):
    username = get_value(channel, "username")
    if username:
        return "@" + str(username).lstrip("@")

    link = get_value(channel, "channel_link")
    normalized = normalize_channel_identifier(link)
    if normalized and normalized.startswith("@"):
        return normalized

    title = get_value(channel, "title")
    if title:
        return str(title)

    return default


def _bot_is_channel_admin(bot, chat_id):
    try:
        bot_info = bot.get_me()
        if not isinstance(bot_info, dict) or not bot_info.get("id"):
            return False

        member, error = bot.get_chat_member_with_error(
            chat_id,
            bot_info["id"]
        )
    except Exception:
        logger.debug(
            "Could not verify bot channel membership | chat_id=%s",
            chat_id,
            exc_info=True
        )
        return False

    if not isinstance(member, dict):
        return False

    status = member.get("status")
    if status == "creator":
        return True

    if status != "administrator":
        return False

    return (
        member.get("can_post_messages") is True
        and member.get("can_delete_messages") is True
    )


def _save_channel_identity(channel_row_id, chat_id, username, title):
    if not channel_row_id:
        return

    db = connect()
    try:
        current_link = (
            "@" + str(username).lstrip("@")
            if username
            else None
        )
        db.execute(
            """
            UPDATE channels
            SET
                telegram_chat_id = ?,
                username = ?,
                title = ?,
                channel_link = COALESCE(?, channel_link)
            WHERE id = ?
            """,
            (
                str(chat_id),
                str(username).lstrip("@") if username else None,
                title,
                current_link,
                channel_row_id
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "Could not update channel identity cache | channel=%s",
            channel_row_id
        )
    finally:
        db.close()


def resolve_channel_identity(bot, channel, use_snapshot=True):
    """
    هویت فعلی کانال را از API بله تأیید می‌کند.

    برای انتشار تازه، ابتدا یوزرنیم/لینک فعلی بررسی می‌شود و شناسه عددی
    تأییدشده فقط برای سابقه امن انتشار و حذف‌های بعدی ذخیره می‌شود.
    """
    if not channel:
        return None

    snapshot = get_value(channel, "target_chat_id")
    if use_snapshot and snapshot:
        return {
            "chat_id": str(snapshot),
            "send_target": str(snapshot),
            "username": get_value(channel, "username"),
            "title": get_value(channel, "title")
        }

    row_id = (
        get_value(channel, "partner_channel_id")
        or get_value(channel, "id")
    )

    candidate_keys = [
        "username",
        "channel_link",
        "telegram_chat_id",
        "legacy_channel_id"
    ]

    # channel_id در رکوردهای order_channels شناسه داخلی دیتابیس است.
    if not get_value(channel, "partner_channel_id"):
        candidate_keys.append("channel_id")

    candidates = []
    for key in candidate_keys:
        candidate = normalize_channel_identifier(
            get_value(channel, key)
        )
        if candidate and candidate not in candidates:
            candidates.append(candidate)

    for candidate in candidates:
        try:
            result, error = bot.get_chat_with_error(candidate)
        except Exception:
            logger.debug(
                "Channel identity lookup raised an exception | candidate=%s",
                candidate,
                exc_info=True
            )
            continue

        if not isinstance(result, dict):
            continue

        chat_type = result.get("type")
        real_chat_id = result.get("id")

        if not real_chat_id:
            continue

        if chat_type and chat_type != "channel":
            continue

        if not _bot_is_channel_admin(bot, real_chat_id):
            logger.warning(
                "Bot is not an administrator with required access | channel=%s",
                row_id or candidate
            )
            continue

        username = result.get("username")
        title = result.get("title")

        _save_channel_identity(
            row_id,
            real_chat_id,
            username,
            title
        )

        send_target = (
            "@" + str(username).lstrip("@")
            if username
            else str(real_chat_id)
        )

        return {
            "chat_id": str(real_chat_id),
            "send_target": send_target,
            "username": username,
            "title": title
        }

    logger.warning(
        "Channel identity could not be verified | channel=%s",
        row_id or get_value(channel, "channel_link") or "unknown"
    )
    return None


def resolve_channel_target(bot, channel, use_snapshot=True):
    identity = resolve_channel_identity(
        bot,
        channel,
        use_snapshot=use_snapshot
    )
    return identity["send_target"] if identity else None


def get_verified_chat_id(bot, target):
    if not target:
        return None

    try:
        result, error = bot.get_chat_with_error(target)
    except Exception:
        return None

    if not isinstance(result, dict) or not result.get("id"):
        return None

    if result.get("type") and result.get("type") != "channel":
        return None

    return str(result["id"])


def sync_channel_metadata(bot, chat):
    """
    به‌روزرسانی خودکار هویت کانال از channel_post بله.

    تطبیق فقط با شناسه قبلی یا یوزرنیم/لینک عمومی یکتا انجام می‌شود؛
    از عنوان کانال برای تطبیق استفاده نمی‌کنیم تا کانال اشتباهی تغییر نکند.
    """
    if not isinstance(chat, dict):
        return False

    if chat.get("type") != "channel" or not chat.get("id"):
        return False

    chat_id = str(chat["id"])
    username = str(chat.get("username") or "").lstrip("@") or None
    title = chat.get("title")

    if not _bot_is_channel_admin(bot, chat_id):
        return False

    db = connect()
    try:
        row = db.execute(
            """
            SELECT id
            FROM channels
            WHERE telegram_chat_id = ?
            LIMIT 1
            """,
            (chat_id,)
        ).fetchone()

        if not row and username:
            links = (
                "@" + username,
                "https://ble.ir/" + username,
                "ble.ir/" + username
            )
            matches = db.execute(
                """
                SELECT id
                FROM channels
                WHERE lower(username) = lower(?)
                   OR lower(channel_link) IN (lower(?), lower(?), lower(?))
                   OR lower(channel_id) IN (lower(?), lower(?), lower(?))
                LIMIT 2
                """,
                (username, *links, *links)
            ).fetchall()

            if len(matches) == 1:
                row = matches[0]

        if not row:
            return False

        db.execute(
            """
            UPDATE channels
            SET
                telegram_chat_id = ?,
                username = ?,
                title = ?,
                channel_link = COALESCE(?, channel_link)
            WHERE id = ?
            """,
            (
                chat_id,
                username,
                title,
                "@" + username if username else None,
                row["id"]
            )
        )
        db.commit()
        return True

    except Exception:
        db.rollback()
        logger.exception(
            "Automatic channel identity synchronization failed | chat_id=%s",
            chat_id
        )
        return False
    finally:
        db.close()
