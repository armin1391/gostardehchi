
# ==============================================
# مدیریت کامل کدهای تخفیف
# گسترده‌چی
# ==============================================

import secrets
import string

from datetime import datetime, timedelta, timezone

from database.database import connect


# ==============================================
# تنظیمات
# ==============================================

ALLOWED_DISCOUNTS = (5, 10, 15, 20, 25)

CODE_PREFIX = "GOST"

CODE_LENGTH = 5

CODE_CHARACTERS = (
    string.ascii_uppercase + string.digits
).replace("0", "").replace("O", "").replace("1", "").replace("I", "")


# ==============================================
# زمان فعلی UTC
# ==============================================

def now_utc():

    return datetime.now(timezone.utc)


# ==============================================
# تبدیل زمان به متن دیتابیس
# ==============================================

def datetime_to_text(value):

    if value is None:
        return None

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc).isoformat()


# ==============================================
# بررسی انقضای کد
# ==============================================

def is_expired(expires_at):

    if not expires_at:
        return False

    try:

        expiry = datetime.fromisoformat(expires_at)

        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)

        return now_utc() >= expiry

    except (ValueError, TypeError):

        # تاریخ نامعتبر را منقضی در نظر می‌گیریم
        return True


# ==============================================
# ساخت کد تصادفی
# ==============================================

def generate_code():

    random_part = "".join(
        secrets.choice(CODE_CHARACTERS)
        for _ in range(CODE_LENGTH)
    )

    return f"{CODE_PREFIX}-{random_part}"


# ==============================================
# نرمال‌سازی کد
# ==============================================

def normalize_code(code):

    if not code:
        return ""

    return str(code).strip().upper()


# ==============================================
# ساخت کد تخفیف جدید
# ==============================================

def create_discount_code(
    discount_percent,
    max_uses=0,
    expires_hours=None,
    created_by=None
):

    try:

        discount_percent = int(discount_percent)
        max_uses = int(max_uses)

    except (ValueError, TypeError):

        return {
            "success": False,
            "error": "invalid_input"
        }

    if discount_percent not in ALLOWED_DISCOUNTS:

        return {
            "success": False,
            "error": "invalid_percent"
        }

    if max_uses < 0:

        return {
            "success": False,
            "error": "invalid_limit"
        }

    # =================================
    # محاسبه تاریخ انقضا
    # =================================

    expires_at = None

    if expires_hours is not None:

        try:

            expires_hours = int(expires_hours)

        except (ValueError, TypeError):

            return {
                "success": False,
                "error": "invalid_expiry"
            }

        if expires_hours <= 0:

            return {
                "success": False,
                "error": "invalid_expiry"
            }

        expires_at = datetime_to_text(
            now_utc() + timedelta(hours=expires_hours)
        )

    db = connect()

    try:

        db.execute("BEGIN IMMEDIATE")

        # =================================
        # بررسی سازنده کد
        # =================================

        if created_by is not None:

            try:

                created_by = int(created_by)

                creator = db.execute(
                    """
                    SELECT user_id
                    FROM users
                    WHERE user_id = ?
                    """,
                    (created_by,)
                ).fetchone()

                if creator is None:
                    created_by = None

            except (ValueError, TypeError):

                created_by = None

        # =================================
        # تولید کد یکتا
        # =================================

        code = None

        for _ in range(20):

            candidate = generate_code()

            exists = db.execute(
                """
                SELECT id
                FROM discount_codes
                WHERE code = ?
                """,
                (candidate,)
            ).fetchone()

            if exists is None:

                code = candidate
                break

        if code is None:

            db.rollback()

            return {
                "success": False,
                "error": "code_generation_failed"
            }

        # =================================
        # ثبت کد در دیتابیس
        # =================================

        cursor = db.execute(
            """
            INSERT INTO discount_codes (

                code,
                discount_percent,
                max_uses,
                used_count,
                expires_at,
                is_active,
                created_by

            )

            VALUES (?, ?, ?, 0, ?, 1, ?)
            """,
            (
                code,
                discount_percent,
                max_uses,
                expires_at,
                created_by
            )
        )

        discount_id = cursor.lastrowid

        db.commit()

        return {
            "success": True,
            "id": discount_id,
            "code": code,
            "discount_percent": discount_percent,
            "max_uses": max_uses,
            "used_count": 0,
            "expires_at": expires_at
        }

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()


# ==============================================
# دریافت اطلاعات یک کد
# ==============================================

def get_discount(code):

    code = normalize_code(code)

    if not code:
        return None

    db = connect()

    try:

        return db.execute(
            """
            SELECT *
            FROM discount_codes
            WHERE code = ?
            """,
            (code,)
        ).fetchone()

    finally:

        db.close()


# ==============================================
# بررسی ظرفیت باقی‌مانده کد
# ==============================================

def get_remaining_uses(
    discount_id,
    max_uses,
    used_count
):

    try:

        max_uses = int(max_uses)
        used_count = int(used_count)
        discount_id = int(discount_id)

    except (ValueError, TypeError):

        return 0

    # صفر یعنی نامحدود
    if max_uses == 0:
        return None

    db = connect()

    try:

        reserved = db.execute(
            """
            SELECT COUNT(*) AS total

            FROM discount_usages

            WHERE
                discount_id = ?
                AND status = 'reserved'
            """,
            (discount_id,)
        ).fetchone()["total"]

        remaining = (
            max_uses
            - used_count
            - int(reserved)
        )

        return max(0, remaining)

    finally:

        db.close()


# ==============================================
# بررسی اعتبار کد
# ==============================================

def check_discount_code(code):

    code = normalize_code(code)

    if not code:

        return {
            "success": False,
            "error": "empty_code"
        }

    db = connect()

    try:

        row = db.execute(
            """
            SELECT *
            FROM discount_codes
            WHERE code = ?
            """,
            (code,)
        ).fetchone()

        if row is None:

            return {
                "success": False,
                "error": "invalid_code"
            }

        if not row["is_active"]:

            return {
                "success": False,
                "error": "inactive_code"
            }

        if is_expired(row["expires_at"]):

            return {
                "success": False,
                "error": "expired_code"
            }

        remaining = get_remaining_uses(
            row["id"],
            row["max_uses"],
            row["used_count"]
        )

        if remaining == 0:

            return {
                "success": False,
                "error": "limit_reached"
            }

        return {
            "success": True,
            "id": row["id"],
            "code": row["code"],
            "discount_percent": row["discount_percent"],
            "max_uses": row["max_uses"],
            "used_count": row["used_count"],
            "remaining_uses": remaining,
            "expires_at": row["expires_at"]
        }

    finally:

        db.close()


# ==============================================
# محاسبه مبلغ تخفیف
# ==============================================

def calculate_discount(
    original_price,
    discount_percent
):

    original_price = int(original_price)
    discount_percent = int(discount_percent)

    if original_price < 0:

        raise ValueError(
            "Original price cannot be negative."
        )

    if discount_percent not in ALLOWED_DISCOUNTS:

        raise ValueError(
            "Invalid discount percentage."
        )

    discount_amount = (
        original_price * discount_percent
    ) // 100

    final_price = (
        original_price - discount_amount
    )

    return {
        "original_price": original_price,
        "discount_percent": discount_percent,
        "discount_amount": discount_amount,
        "total_price": final_price
    }


# ==============================================
# اعمال تخفیف و رزرو ظرفیت برای سفارش
# ==============================================

def apply_discount(
    code,
    order_id,
    user_id
):

    code = normalize_code(code)

    if not code:

        return {
            "success": False,
            "error": "empty_code"
        }

    try:

        order_id = int(order_id)
        user_id = int(user_id)

    except (ValueError, TypeError):

        return {
            "success": False,
            "error": "invalid_order"
        }

    if order_id <= 0 or user_id <= 0:

        return {
            "success": False,
            "error": "invalid_order"
        }

    db = connect()

    try:

        # =================================
        # شروع تراکنش انحصاری
        # =================================

        db.execute("BEGIN IMMEDIATE")

        # =================================
        # دریافت سفارش
        # =================================

        order = db.execute(
            """
            SELECT
                id,
                customer_id,
                total_price,
                original_price,
                discount_code,
                discount_percent,
                discount_amount,
                status,
                payment_status

            FROM orders

            WHERE id = ?
            """,
            (order_id,)
        ).fetchone()

        if order is None:

            db.rollback()

            return {
                "success": False,
                "error": "order_not_found"
            }

        if order["customer_id"] is None:

            db.rollback()

            return {
                "success": False,
                "error": "order_not_owned"
            }

        if int(order["customer_id"]) != user_id:

            db.rollback()

            return {
                "success": False,
                "error": "order_not_owned"
            }

        if order["status"] != "awaiting_price_confirmation":

            db.rollback()

            return {
                "success": False,
                "error": "order_not_available"
            }

        if order["payment_status"] != "unpaid":

            db.rollback()

            return {
                "success": False,
                "error": "order_already_paid"
            }

        # =================================
        # بررسی رزرو قبلی همین سفارش
        # =================================

        old_usage = db.execute(
            """
            SELECT *
            FROM discount_usages
            WHERE order_id = ?
            """,
            (order_id,)
        ).fetchone()

        if old_usage is not None:

            if old_usage["status"] == "used":

                db.rollback()

                return {
                    "success": False,
                    "error": "discount_already_used"
                }

            if old_usage["status"] not in (
                "reserved",
                "released"
            ):

                db.rollback()

                return {
                    "success": False,
                    "error": "reservation_not_active"
                }

        # =================================
        # دریافت کد تخفیف
        # =================================

        discount = db.execute(
            """
            SELECT *
            FROM discount_codes
            WHERE code = ?
            """,
            (code,)
        ).fetchone()

        if discount is None:

            db.rollback()

            return {
                "success": False,
                "error": "invalid_code"
            }

        if not discount["is_active"]:

            db.rollback()

            return {
                "success": False,
                "error": "inactive_code"
            }

        if is_expired(discount["expires_at"]):

            db.rollback()

            return {
                "success": False,
                "error": "expired_code"
            }

        # =================================
        # بررسی ظرفیت با احتساب رزروها
        # =================================

        if int(discount["max_uses"]) > 0:

            reserved_count = db.execute(
                """
                SELECT COUNT(*) AS total

                FROM discount_usages

                WHERE
                    discount_id = ?
                    AND status = 'reserved'
                    AND order_id != ?
                """,
                (
                    discount["id"],
                    order_id
                )
            ).fetchone()["total"]

            total_used = (
                int(discount["used_count"])
                + int(reserved_count)
            )

            if total_used >= int(discount["max_uses"]):

                db.rollback()

                return {
                    "success": False,
                    "error": "limit_reached"
                }

        # =================================
        # تعیین قیمت اصلی سفارش
        # =================================

        original_price = order["original_price"]

        if original_price is None:

            original_price = order["total_price"]

        else:

            original_price = int(original_price)

            if original_price <= 0:
                original_price = order["total_price"]

        try:

            original_price = int(original_price)

        except (ValueError, TypeError):

            db.rollback()

            return {
                "success": False,
                "error": "invalid_order_price"
            }

        if original_price <= 0:

            db.rollback()

            return {
                "success": False,
                "error": "invalid_order_price"
            }

        # =================================
        # محاسبه تخفیف
        # =================================

        result = calculate_discount(
            original_price,
            discount["discount_percent"]
        )

        # =================================
        # ذخیره تخفیف روی سفارش
        # =================================

        db.execute(
            """
            UPDATE orders

            SET
                original_price = ?,
                discount_code = ?,
                discount_percent = ?,
                discount_amount = ?,
                total_price = ?,
                updated_at = CURRENT_TIMESTAMP

            WHERE id = ?
            """,
            (
                result["original_price"],
                discount["code"],
                result["discount_percent"],
                result["discount_amount"],
                result["total_price"],
                order_id
            )
        )

        # =================================
        # ثبت یا جایگزینی رزرو
        # =================================

        if old_usage is None:

            db.execute(
                """
                INSERT INTO discount_usages (
                    discount_id,
                    order_id,
                    user_id,
                    discount_amount,
                    status
                )

                VALUES (?, ?, ?, ?, 'reserved')
                """,
                (
                    discount["id"],
                    order_id,
                    user_id,
                    result["discount_amount"]
                )
            )

        else:

            db.execute(
                """
                UPDATE discount_usages

                SET
                    discount_id = ?,
                    user_id = ?,
                    discount_amount = ?,
                    status = 'reserved',
                    reserved_at = CURRENT_TIMESTAMP,
                    used_at = NULL

                WHERE order_id = ?
                """,
                (
                    discount["id"],
                    user_id,
                    result["discount_amount"],
                    order_id
                )
            )

        db.commit()

        return {
            "success": True,
            "code": discount["code"],
            "discount_id": discount["id"],
            "original_price": result["original_price"],
            "discount_percent": result["discount_percent"],
            "discount_amount": result["discount_amount"],
            "total_price": result["total_price"]
        }

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()


# ==============================================
# ثبت قطعی استفاده از کد
# ==============================================

def commit_discount_usage(order_id):

    try:

        order_id = int(order_id)

    except (ValueError, TypeError):

        return {
            "success": False,
            "error": "invalid_order"
        }

    if order_id <= 0:

        return {
            "success": False,
            "error": "invalid_order"
        }

    db = connect()

    try:

        db.execute("BEGIN IMMEDIATE")

        # =================================
        # بررسی وضعیت سفارش
        # =================================

        order = db.execute(
            """
            SELECT id, status
            FROM orders
            WHERE id = ?
            """,
            (order_id,)
        ).fetchone()

        if order is None:

            db.rollback()

            return {
                "success": False,
                "error": "order_not_found"
            }

        # مصرف قطعی فقط برای سفارش تأییدشده
        if order["status"] != "approved":

            db.rollback()

            return {
                "success": False,
                "error": "order_not_approved"
            }

        # =================================
        # دریافت رزرو سفارش
        # =================================

        usage = db.execute(
            """
            SELECT *
            FROM discount_usages
            WHERE order_id = ?
            """,
            (order_id,)
        ).fetchone()

        if usage is None:

            db.rollback()

            return {
                "success": False,
                "error": "reservation_not_found"
            }

        # =================================
        # جلوگیری از ثبت مصرف تکراری
        # =================================

        if usage["status"] == "used":

            db.rollback()

            return {
                "success": True,
                "already_used": True
            }

        if usage["status"] != "reserved":

            db.rollback()

            return {
                "success": False,
                "error": "reservation_not_active"
            }

        # =================================
        # بررسی وجود کد
        # =================================

        discount = db.execute(
            """
            SELECT *
            FROM discount_codes
            WHERE id = ?
            """,
            (usage["discount_id"],)
        ).fetchone()

        if discount is None:

            db.rollback()

            return {
                "success": False,
                "error": "discount_not_found"
            }

        # =================================
        # افزایش تعداد مصرف قطعی
        # =================================

        if int(discount["max_uses"]) > 0:

            cursor = db.execute(
                """
                UPDATE discount_codes

                SET used_count = used_count + 1

                WHERE
                    id = ?
                    AND used_count < max_uses
                """,
                (discount["id"],)
            )

            if cursor.rowcount != 1:

                db.rollback()

                return {
                    "success": False,
                    "error": "limit_reached"
                }

        else:

            db.execute(
                """
                UPDATE discount_codes

                SET used_count = used_count + 1

                WHERE id = ?
                """,
                (discount["id"],)
            )

        # =================================
        # قطعی کردن سابقه استفاده
        # =================================

        cursor = db.execute(
            """
            UPDATE discount_usages

            SET
                status = 'used',
                used_at = CURRENT_TIMESTAMP

            WHERE
                order_id = ?
                AND status = 'reserved'
            """,
            (order_id,)
        )

        if cursor.rowcount != 1:

            db.rollback()

            return {
                "success": False,
                "error": "reservation_update_failed"
            }

        db.commit()

        return {
            "success": True,
            "code": discount["code"],
            "discount_amount": usage["discount_amount"]
        }

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()


# ==============================================
# آزاد کردن رزرو تخفیف
# ==============================================

def release_discount_usage(order_id):

    try:

        order_id = int(order_id)

    except (ValueError, TypeError):

        return False

    if order_id <= 0:
        return False

    db = connect()

    try:

        db.execute("BEGIN IMMEDIATE")

        # =================================
        # دریافت رزرو سفارش
        # =================================

        usage = db.execute(
            """
            SELECT status
            FROM discount_usages
            WHERE order_id = ?
            """,
            (order_id,)
        ).fetchone()

        if usage is None:

            db.rollback()
            return False

        if usage["status"] != "reserved":

            db.rollback()
            return False

        # =================================
        # آزاد کردن رزرو
        # =================================

        cursor = db.execute(
            """
            UPDATE discount_usages

            SET status = 'released'

            WHERE
                order_id = ?
                AND status = 'reserved'
            """,
            (order_id,)
        )

        if cursor.rowcount != 1:

            db.rollback()
            return False

        # =================================
        # بازگرداندن قیمت اصلی سفارش
        # =================================

        db.execute(
            """
            UPDATE orders

            SET
                total_price = CASE
                    WHEN original_price IS NOT NULL
                         AND original_price > 0
                    THEN original_price
                    ELSE total_price
                END,

                discount_code = NULL,
                discount_percent = 0,
                discount_amount = 0,
                updated_at = CURRENT_TIMESTAMP

            WHERE id = ?
            """,
            (order_id,)
        )

        db.commit()

        return True

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()


# ==============================================
# دریافت تخفیف ثبت‌شده روی سفارش
# ==============================================

def get_order_discount(order_id):

    try:

        order_id = int(order_id)

    except (ValueError, TypeError):

        return None

    db = connect()

    try:

        return db.execute(
            """
            SELECT
                id,
                customer_id,
                original_price,
                total_price,
                discount_code,
                discount_percent,
                discount_amount

            FROM orders

            WHERE id = ?
            """,
            (order_id,)
        ).fetchone()

    finally:

        db.close()


# ==============================================
# فعال یا غیرفعال کردن کد
# ==============================================

def set_discount_active(
    discount_id,
    active
):

    try:

        discount_id = int(discount_id)

    except (ValueError, TypeError):

        return False

    if discount_id <= 0:
        return False

    active = 1 if active else 0

    db = connect()

    try:

        cursor = db.execute(
            """
            UPDATE discount_codes

            SET is_active = ?

            WHERE id = ?
            """,
            (
                active,
                discount_id
            )
        )

        db.commit()

        return cursor.rowcount == 1

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()


# ==============================================
# دریافت آمار یک کد تخفیف
# ==============================================

def get_discount_stats(discount_id):

    try:

        discount_id = int(discount_id)

    except (ValueError, TypeError):

        return None

    db = connect()

    try:

        discount = db.execute(
            """
            SELECT *
            FROM discount_codes
            WHERE id = ?
            """,
            (discount_id,)
        ).fetchone()

        if discount is None:
            return None

        usage_stats = db.execute(
            """
            SELECT

                COUNT(
                    CASE
                        WHEN status = 'used'
                        THEN 1
                    END
                ) AS used,

                COUNT(
                    CASE
                        WHEN status = 'reserved'
                        THEN 1
                    END
                ) AS reserved,

                COUNT(
                    CASE
                        WHEN status = 'released'
                        THEN 1
                    END
                ) AS released

            FROM discount_usages

            WHERE discount_id = ?
            """,
            (discount_id,)
        ).fetchone()

        max_uses = int(discount["max_uses"])
        used = int(discount["used_count"])
        reserved = int(usage_stats["reserved"])

        if max_uses == 0:

            remaining = None

        else:

            remaining = max(
                0,
                max_uses - used - reserved
            )

        return {
            "id": discount["id"],
            "code": discount["code"],
            "discount_percent": discount["discount_percent"],
            "max_uses": max_uses,
            "used_count": used,
            "reserved_count": reserved,
            "released_count": usage_stats["released"],
            "remaining_uses": remaining,
            "is_active": bool(discount["is_active"]),
            "expires_at": discount["expires_at"],
            "expired": is_expired(discount["expires_at"]),
            "created_at": discount["created_at"]
        }

    finally:

        db.close()


# ==============================================
# دریافت فهرست کدهای تخفیف
# ==============================================

def get_all_discount_codes(
    limit=50,
    offset=0
):

    try:

        limit = max(
            1,
            min(int(limit), 200)
        )

        offset = max(
            0,
            int(offset)
        )

    except (ValueError, TypeError):

        limit = 50
        offset = 0

    db = connect()

    try:

        return db.execute(
            """
            SELECT *

            FROM discount_codes

            ORDER BY id DESC

            LIMIT ?

            OFFSET ?
            """,
            (
                limit,
                offset
            )
        ).fetchall()

    finally:

        db.close()


# ==============================================
# تست مستقیم فایل
# ==============================================

if __name__ == "__main__":

    print(
        "GostardeChi discount handler loaded successfully."
    )
