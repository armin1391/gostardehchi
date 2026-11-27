
# =====================================
# دیتابیس اصلی گسترده‌چی
# =====================================

import sqlite3
import os

from config import DATABASE_PATH


# =====================================
# مسیر دیتابیس
# =====================================

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

DB_PATH = os.path.join(
    BASE_DIR,
    DATABASE_PATH
)


# =====================================
# تعرفه پرداخت سین کانال‌ها
# =====================================

CHANNEL_VIEW_PRICE_PER_1000 = 20000

CHANNEL_VIEW_PRICE_PER_VIEW = (
    CHANNEL_VIEW_PRICE_PER_1000 // 1000
)


# =====================================
# اتصال به دیتابیس
# =====================================

def connect():

    db = sqlite3.connect(
        DB_PATH,
        timeout=30
    )

    db.row_factory = sqlite3.Row

    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 30000")
    db.execute("PRAGMA synchronous = NORMAL")

    return db


# =====================================
# بررسی و اضافه کردن ستون‌ها
# =====================================

def add_columns(db, table, columns):

    existing = {
        row["name"]
        for row in db.execute(
            f"PRAGMA table_info({table})"
        ).fetchall()
    }

    for column_name, column_type in columns.items():

        if column_name not in existing:

            db.execute(
                f"ALTER TABLE {table} "
                f"ADD COLUMN {column_name} {column_type}"
            )


# =====================================
# ساخت و بروزرسانی دیتابیس
# =====================================

def init_db():

    os.makedirs(
        os.path.dirname(DB_PATH),
        exist_ok=True
    )

    db = sqlite3.connect(
        DB_PATH,
        timeout=30
    )

    db.row_factory = sqlite3.Row

    try:

        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 30000")
        db.execute("PRAGMA synchronous = NORMAL")

        # =================================
        # کاربران
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS users (

                user_id INTEGER PRIMARY KEY,

                first_name TEXT,
                username TEXT,

                role TEXT DEFAULT 'user',

                created_at TEXT DEFAULT CURRENT_TIMESTAMP

            )
        """)

        # =================================
        # کانال‌ها
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS channels (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                owner_id INTEGER NOT NULL,

                channel_id TEXT NOT NULL UNIQUE,

                channel_link TEXT,
                title TEXT,
                username TEXT,

                members INTEGER DEFAULT 0,
                average_views INTEGER DEFAULT 0,

                daily_capacity INTEGER DEFAULT 0,
                weekly_capacity INTEGER DEFAULT 0,

                holidays TEXT DEFAULT '[]',

                agreed_weekly_price INTEGER DEFAULT 0,

                status TEXT DEFAULT 'pending',

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                submitted_at TEXT,
                approved_at TEXT,

                FOREIGN KEY (owner_id)
                    REFERENCES users(user_id)

            )
        """)

        # =================================
        # وضعیت مراحل کاربران
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS user_states (

                user_id INTEGER PRIMARY KEY,

                step TEXT NOT NULL,

                data_json TEXT DEFAULT '{}',

                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(user_id)
                    ON DELETE CASCADE

            )
        """)

        # =================================
        # پیشنهادهای قیمت کانال
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS price_offers (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                channel_id INTEGER NOT NULL,

                offered_by INTEGER NOT NULL,

                weekly_price INTEGER NOT NULL,

                offer_type TEXT NOT NULL,

                status TEXT DEFAULT 'pending',

                note TEXT,

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (channel_id)
                    REFERENCES channels(id),

                FOREIGN KEY (offered_by)
                    REFERENCES users(user_id)

            )
        """)

        # =================================
        # قراردادهای کانال
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS contracts (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                channel_id INTEGER NOT NULL,

                weekly_price INTEGER NOT NULL,

                weekly_capacity INTEGER NOT NULL,

                start_date TEXT,
                end_date TEXT,

                successful_ads INTEGER DEFAULT 0,

                price_per_ad REAL DEFAULT 0,

                owner_earnings INTEGER DEFAULT 0,

                paid_amount INTEGER DEFAULT 0,

                payment_status TEXT DEFAULT 'unpaid',

                status TEXT DEFAULT 'pending',

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT,

                FOREIGN KEY (channel_id)
                    REFERENCES channels(id)

            )
        """)

        # =================================
        # سفارش‌های تبلیغاتی
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS orders (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                customer_id INTEGER NOT NULL,

                ad_text TEXT,

                service_type TEXT,

                target_views INTEGER DEFAULT 0,

                total_price INTEGER DEFAULT 0,

                scheduled_at TEXT,

                status TEXT DEFAULT 'pending',

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (customer_id)
                    REFERENCES users(user_id)

            )
        """)

        # =================================
        # تکمیل اطلاعات سفارش‌ها
        # =================================

        add_columns(
            db,
            "orders",
            {

                "ad_type": "TEXT",

                "post_type": "TEXT",

                "distribution_type": "TEXT",

                "join_link": "TEXT",

                "target_members": "INTEGER DEFAULT 0",

                "target_views": "INTEGER DEFAULT 0",

                "duration_hours": "INTEGER DEFAULT 0",

                "ad_photo": "TEXT",

                "ad_caption": "TEXT",

                "payment_status": "TEXT DEFAULT 'unpaid'",

                "payment_reference": "TEXT",

                "receipt_photo": "TEXT",

                "receipt_submitted_at": "TEXT",

                "reviewed_by": "INTEGER",

                "reviewed_at": "TEXT",

                "main_channel_message_id": "TEXT",

                "main_channel_banner_message_id": "TEXT",

                "completed_at": "TEXT",

                "updated_at": "TEXT",

                "admin_note": "TEXT",

                # مدت تبلیغات شمارشی به دقیقه
                "counting_duration_minutes": "INTEGER DEFAULT 0",

                # =================================
                # اطلاعات تخفیف سفارش
                # =================================

                "original_price": "INTEGER DEFAULT 0",

                "discount_code": "TEXT",

                "discount_percent": "INTEGER DEFAULT 0",

                "discount_amount": "INTEGER DEFAULT 0"

            }
        )

        # =================================
        # کانال‌های مقصد هر سفارش
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS order_channels (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                order_id INTEGER NOT NULL,

                channel_id INTEGER NOT NULL,

                status TEXT DEFAULT 'pending',

                message_id TEXT,

                published_at TEXT,

                deleted_at TEXT,

                payment_amount INTEGER DEFAULT 0,

                completed_at TEXT,

                error_message TEXT,

                FOREIGN KEY (order_id)
                    REFERENCES orders(id),

                FOREIGN KEY (channel_id)
                    REFERENCES channels(id),

                UNIQUE(order_id, channel_id)

            )
        """)

        # =================================
        # تکمیل اطلاعات کانال‌ها
        # =================================

        add_columns(
            db,
            "channels",
            {

                "username": "TEXT",

                "weekly_capacity": "INTEGER DEFAULT 0",

                "agreed_weekly_price": "INTEGER DEFAULT 0",

                "submitted_at": "TEXT",

                "approved_at": "TEXT"

            }
        )

        # =================================
        # تکمیل اطلاعات قراردادها
        # =================================

        add_columns(
            db,
            "contracts",
            {

                "successful_ads": "INTEGER DEFAULT 0",

                "price_per_ad": "REAL DEFAULT 0",

                "owner_earnings": "INTEGER DEFAULT 0",

                "paid_amount": "INTEGER DEFAULT 0",

                "payment_status": "TEXT DEFAULT 'unpaid'",

                "updated_at": "TEXT"

            }
        )

        # =================================
        # تکمیل اطلاعات انتشار سفارش‌ها
        # =================================

        add_columns(
            db,
            "order_channels",
            {

                # زمان تکمیل تبلیغ در کانال
                "completed_at": "TEXT",

                # دلیل خطای انتشار
                "error_message": "TEXT",

                # شناسه پیام نقطه در کانال مقصد
                "point_message_id": "TEXT",

                # شناسه پیام نقطه فورواردشده برای مدیر
                "admin_point_message_id": "TEXT",

                # شناسه چت مدیری که پیام برایش ارسال شده
                "admin_chat_id": "INTEGER",

                # زمان فوروارد نقطه برای مدیر
                "point_forwarded_at": "TEXT",

                # زمان حذف نقطه از کانال مقصد
                "point_deleted_at": "TEXT",

                # زمان حذف بنر از کانال مقصد
                "banner_deleted_at": "TEXT",

                # تعداد سین ثبت‌شده
                "views_count": "INTEGER",

                # زمان ثبت سین
                "views_recorded_at": "TEXT",

                # شناسه مدیر ثبت‌کننده سین
                "views_recorded_by": "INTEGER",

                # وضعیت پرداخت صاحب کانال
                "payout_status": "TEXT DEFAULT 'pending'",

                # زمان ارسال درخواست ثبت سین
                "view_request_sent_at": "TEXT",

                # زمان شروع واقعی تبلیغ شمارشی در این کانال
                "counting_started_at": "TEXT",

                # زمان پایان تبلیغ شمارشی در این کانال
                "counting_delete_at": "TEXT",

                # زمان واقعی انتشار تبلیغ شبانه
                "night_published_at": "TEXT",

                # زمان برنامه‌ریزی‌شده حذف تبلیغ شبانه
                "night_delete_at": "TEXT"

            }
        )

        # =================================
        # جدول پیام‌های تبلیغاتی هر کانال
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS order_channel_messages (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                order_channel_id INTEGER NOT NULL,

                message_type TEXT NOT NULL,

                message_id TEXT NOT NULL,

                sort_order INTEGER DEFAULT 0,

                status TEXT DEFAULT 'published',

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                deleted_at TEXT,

                error_message TEXT,

                FOREIGN KEY (order_channel_id)
                    REFERENCES order_channels(id)
                    ON DELETE CASCADE,

                UNIQUE(order_channel_id, sort_order)

            )
        """)

        # =================================
        # وضعیت درخواست ثبت سین مدیران
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS view_registration_states (

                admin_id INTEGER PRIMARY KEY,

                order_channel_id INTEGER NOT NULL,

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (order_channel_id)
                    REFERENCES order_channels(id)
                    ON DELETE CASCADE

            )
        """)

        # =================================
        # جدول کدهای تخفیف
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS discount_codes (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                code TEXT NOT NULL UNIQUE,

                discount_percent INTEGER NOT NULL,

                max_uses INTEGER DEFAULT 0,

                used_count INTEGER DEFAULT 0,

                expires_at TEXT,

                is_active INTEGER DEFAULT 1,

                created_by INTEGER,

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (created_by)
                    REFERENCES users(user_id)

            )
        """)

        # =================================
        # سوابق و رزرو استفاده از تخفیف
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS discount_usages (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                discount_id INTEGER NOT NULL,

                order_id INTEGER NOT NULL UNIQUE,

                user_id INTEGER NOT NULL,

                discount_amount INTEGER NOT NULL,

                status TEXT DEFAULT 'reserved',

                reserved_at TEXT DEFAULT CURRENT_TIMESTAMP,

                used_at TEXT,

                FOREIGN KEY (discount_id)
                    REFERENCES discount_codes(id),

                FOREIGN KEY (order_id)
                    REFERENCES orders(id),

                FOREIGN KEY (user_id)
                    REFERENCES users(user_id)

            )
        """)

        # =================================
        # تکمیل ستون‌های کدهای تخفیف
        # =================================

        add_columns(
            db,
            "discount_codes",
            {
                "max_uses": "INTEGER DEFAULT 0",
                "used_count": "INTEGER DEFAULT 0",
                "expires_at": "TEXT",
                "is_active": "INTEGER DEFAULT 1",
                "created_by": "INTEGER",
                "created_at": "TEXT"
            }
        )

        # =================================
        # تکمیل ستون‌های سوابق تخفیف
        # =================================

        add_columns(
            db,
            "discount_usages",
            {
                "discount_amount": "INTEGER DEFAULT 0",
                "status": "TEXT DEFAULT 'reserved'",
                "reserved_at": "TEXT",
                "used_at": "TEXT"
            }
        )

        # =================================
        # تنظیمات و تعرفه‌های ربات
        # =================================

        db.execute("""
            CREATE TABLE IF NOT EXISTS settings (

                setting_key TEXT PRIMARY KEY,

                setting_value TEXT NOT NULL,

                updated_at TEXT DEFAULT CURRENT_TIMESTAMP

            )
        """)

        # =================================
        # تعرفه‌های اولیه
        # =================================

        default_prices = {

            "member_10_price": "0",

            "member_15_price": "0",

            "member_20_price": "0",

            "member_25_price": "0",

            "member_50_price": "0",

            "hourly_last_price": "0",

            "hourly_free_price": "0",

            "views_last_per_1000": "0",

            "views_free_per_1000": "0",

            # تعرفه تبلیغات شمارشی
            "counting_5_price": "0",

            "counting_10_price": "0",

            # تعرفه تبلیغات شبانه
            "night_price": "0",

            # تعرفه پرداخت به صاحب کانال
            "channel_view_price_per_1000": "20000"

        }

        for key, value in default_prices.items():

            db.execute(
                """
                INSERT OR IGNORE INTO settings (
                    setting_key,
                    setting_value
                )
                VALUES (?, ?)
                """,
                (key, value)
            )

        # حفظ قیمت قبلی ۱۰۰ ممبر برای دیتابیس‌های قدیمی
        db.execute(
            """
            INSERT OR IGNORE INTO settings (
                setting_key,
                setting_value
            )
            SELECT
                'member_100_price',
                CAST(setting_value AS INTEGER) * 2
            FROM settings
            WHERE setting_key = 'member_50_price'
            """
        )

        # =================================
        # تنظیمات پرداخت
        # =================================

        db.execute(
            """
            INSERT OR IGNORE INTO settings (
                setting_key,
                setting_value
            )
            VALUES (?, ?)
            """,
            ("payment_card", "")
        )

        db.execute(
            """
            INSERT OR IGNORE INTO settings (
                setting_key,
                setting_value
            )
            VALUES (?, ?)
            """,
            ("payment_card_name", "")
        )

        # =================================
        # ایندکس‌های کانال‌ها
        # =================================

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_channels_status
            ON channels(status)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_channels_owner
            ON channels(owner_id)
        """)

        # =================================
        # ایندکس‌های سفارش‌ها
        # =================================

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_orders_status
            ON orders(status)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_orders_customer
            ON orders(customer_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_orders_ad_type
            ON orders(ad_type)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_orders_payment
            ON orders(payment_status)
        """)

        # =================================
        # ایندکس‌های قراردادها
        # =================================

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_contracts_channel
            ON contracts(channel_id)
        """)

        # =================================
        # ایندکس‌های پیشنهاد قیمت
        # =================================

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_price_offers_channel
            ON price_offers(channel_id)
        """)

        # =================================
        # ایندکس‌های انتشار سفارش‌ها
        # =================================

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_order_channels_order
            ON order_channels(order_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_order_channels_channel
            ON order_channels(channel_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_order_channels_status
            ON order_channels(status)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_order_channels_views
            ON order_channels(views_count)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_order_channels_payout
            ON order_channels(payout_status)
        """)

        # =================================
        # ایندکس‌های پیام‌های تبلیغاتی
        # =================================

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_order_channel_messages_order
            ON order_channel_messages(order_channel_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_order_channel_messages_status
            ON order_channel_messages(status)
        """)

        # =================================
        # ایندکس‌های زمان‌بندی شمارشی
        # =================================

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_order_channels_counting
            ON order_channels(counting_delete_at)
        """)

        # =================================
        # ایندکس‌های زمان‌بندی شبانه
        # =================================

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_order_channels_night
            ON order_channels(night_delete_at)
        """)

        # =================================
        # ایندکس‌های کدهای تخفیف
        # =================================

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_discount_codes_active
            ON discount_codes(is_active)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_discount_codes_expiry
            ON discount_codes(expires_at)
        """)

        # =================================
        # ایندکس‌های سوابق تخفیف
        # =================================

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_discount_usages_code
            ON discount_usages(discount_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_discount_usages_user
            ON discount_usages(user_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_discount_usages_status
            ON discount_usages(status)
        """)

        # =================================
        # ذخیره تغییرات
        # =================================

        db.commit()

        print(
            "GostardeChi database initialized successfully."
        )

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()


# =====================================
# دریافت یک تنظیم
# =====================================

def get_setting(key, default=None):

    db = connect()

    try:

        row = db.execute(
            """
            SELECT setting_value
            FROM settings
            WHERE setting_key = ?
            """,
            (key,)
        ).fetchone()

        if row is None:
            return default

        return row["setting_value"]

    finally:

        db.close()


# =====================================
# ذخیره یک تنظیم
# =====================================

def set_setting(key, value):

    db = connect()

    try:

        db.execute(
            """
            INSERT INTO settings (
                setting_key,
                setting_value,
                updated_at
            )
            VALUES (?, ?, CURRENT_TIMESTAMP)

            ON CONFLICT(setting_key)
            DO UPDATE SET
                setting_value = excluded.setting_value,
                updated_at = CURRENT_TIMESTAMP
            """,
            (key, str(value))
        )

        db.commit()

    finally:

        db.close()


# =====================================
# دریافت تمام تعرفه‌ها
# =====================================

def get_prices():

    keys = [

        "member_10_price",

        "member_15_price",

        "member_20_price",

        "member_25_price",

        "member_50_price",

        "member_100_price",

        "hourly_last_price",

        "hourly_free_price",

        "views_last_per_1000",

        "views_free_per_1000",

        # تعرفه‌های جدید
        "counting_5_price",

        "counting_10_price",

        "night_price"

    ]

    db = connect()

    try:

        placeholders = ",".join(
            "?" for _ in keys
        )

        rows = db.execute(
            f"""
            SELECT setting_key, setting_value
            FROM settings
            WHERE setting_key IN ({placeholders})
            """,
            keys
        ).fetchall()

        result = {
            key: 0
            for key in keys
        }

        for row in rows:

            try:

                result[row["setting_key"]] = int(
                    row["setting_value"]
                )

            except (ValueError, TypeError):

                result[row["setting_key"]] = 0

        return result

    finally:

        db.close()


# =====================================
# ذخیره تعرفه‌ها
# =====================================

def save_prices(prices):

    allowed_keys = {

        "member_10_price",

        "member_15_price",

        "member_20_price",

        "member_25_price",

        "member_50_price",

        "member_100_price",

        "hourly_last_price",

        "hourly_free_price",

        "views_last_per_1000",

        "views_free_per_1000",

        # تعرفه‌های جدید
        "counting_5_price",

        "counting_10_price",

        "night_price"

    }

    db = connect()

    try:

        for key, value in prices.items():

            if key not in allowed_keys:
                continue

            amount = int(value)

            if amount <= 0:

                raise ValueError(
                    "Price must be greater than zero."
                )

            db.execute(
                """
                INSERT INTO settings (
                    setting_key,
                    setting_value,
                    updated_at
                )
                VALUES (?, ?, CURRENT_TIMESTAMP)

                ON CONFLICT(setting_key)
                DO UPDATE SET
                    setting_value = excluded.setting_value,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (key, str(amount))
            )

        db.commit()

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()


# =====================================
# محاسبه مبلغ پرداختی سین
# =====================================

def calculate_channel_payment(views_count):

    views_count = int(views_count)

    if views_count < 0:

        raise ValueError(
            "Views count cannot be negative."
        )

    # دریافت تعرفه فعلی از دیتابیس
    try:

        price_per_1000 = int(
            get_setting(
                "channel_view_price_per_1000",
                "20000"
            )
        )

    except (ValueError, TypeError):

        price_per_1000 = 20000

    if price_per_1000 <= 0:

        raise ValueError(
            "Channel view price must be greater than zero."
        )

    # حفظ فرمول محاسبه قبلی
    price_per_view = price_per_1000 // 1000

    return (
        views_count * price_per_view
    )


# =====================================
# ثبت تعداد سین و مبلغ پرداختی
# =====================================

def register_channel_views(
    order_channel_id,
    views_count,
    admin_id
):

    views_count = int(views_count)

    if views_count < 0:
        return False

    payment_amount = calculate_channel_payment(
        views_count
    )

    db = connect()

    try:

        db.execute("BEGIN IMMEDIATE")

        cursor = db.execute(
            """
            UPDATE order_channels

            SET
                views_count = ?,

                payment_amount = ?,

                views_recorded_at = CURRENT_TIMESTAMP,

                views_recorded_by = ?,

                payout_status = 'unpaid'

            WHERE
                id = ?

                AND views_count IS NULL

            """,
            (
                views_count,
                payment_amount,
                admin_id,
                order_channel_id
            )
        )

        db.commit()

        return cursor.rowcount == 1

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()


# =====================================
# دریافت اطلاعات ثبت سین
# =====================================

def get_channel_view_record(order_channel_id):

    db = connect()

    try:

        return db.execute(
            """
            SELECT

                oc.id,

                oc.order_id,

                oc.channel_id,

                oc.views_count,

                oc.payment_amount,

                oc.views_recorded_at,

                oc.views_recorded_by,

                oc.payout_status,

                c.title,

                c.username,

                c.owner_id

            FROM order_channels oc

            JOIN channels c
                ON c.id = oc.channel_id

            WHERE oc.id = ?

            """,
            (order_channel_id,)
        ).fetchone()

    finally:

        db.close()


# =============================================
# حذف دائمی کانال و اطلاعات اختصاصی آن
# =============================================

def permanently_delete_channel(channel_id, owner_id):

    db = connect()

    try:

        db.execute("BEGIN IMMEDIATE")

        # =================================
        # بررسی وجود کانال و مالکیت
        # =================================

        channel = db.execute(
            """
            SELECT id, status
            FROM channels
            WHERE id = ?
              AND owner_id = ?
            """,
            (
                channel_id,
                owner_id
            )
        ).fetchone()

        if not channel:

            db.rollback()
            return "not_found"

        # =================================
        # فقط کانال غیرفعال قابل حذف است
        # =================================

        if channel["status"] != "inactive":

            db.rollback()
            return "not_inactive"

        # =================================
        # بررسی تبلیغات فعال کانال
        # =================================

        active_ad = db.execute(
            """
            SELECT id
            FROM order_channels
            WHERE channel_id = ?
              AND published_at IS NOT NULL
              AND deleted_at IS NULL
              AND status NOT IN ('deleted', 'cancelled')
            LIMIT 1
            """,
            (channel_id,)
        ).fetchone()

        if active_ad:

            db.rollback()
            return "active_ads"

        # =================================
        # دریافت تمام انتشارهای این کانال
        # =================================

        order_channel_rows = db.execute(
            """
            SELECT id
            FROM order_channels
            WHERE channel_id = ?
            """,
            (channel_id,)
        ).fetchall()

        order_channel_ids = [
            row["id"]
            for row in order_channel_rows
        ]

        # =================================
        # بررسی جدول درخواست‌های برداشت
        # =================================

        tables = {
            row["name"]
            for row in db.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()
        }

        if (
            "withdrawal_items" in tables
            and "withdrawal_requests" in tables
            and order_channel_ids
        ):

            placeholders = ",".join(
                "?" for _ in order_channel_ids
            )

            # =================================
            # درخواست برداشت در انتظار بررسی
            # =================================

            pending_withdrawal = db.execute(
                f"""
                SELECT wi.id

                FROM withdrawal_items wi

                JOIN withdrawal_requests wr
                    ON wr.id = wi.withdrawal_id

                WHERE wi.order_channel_id IN ({placeholders})
                  AND wr.status = 'pending'

                LIMIT 1
                """,
                order_channel_ids
            ).fetchone()

            if pending_withdrawal:

                db.rollback()
                return "pending_withdrawal"

            # =================================
            # حذف ارتباط‌های برداشت تعیین تکلیف‌شده
            #
            # خود درخواست‌های برداشت حذف نمی‌شوند.
            # سوابق مالی کلی صاحب کانال حفظ می‌شود.
            # =================================

            db.execute(
                f"""
                DELETE FROM withdrawal_items

                WHERE order_channel_id IN ({placeholders})
                """,
                order_channel_ids
            )

        # =================================
        # حذف پیشنهادهای قیمت کانال
        # =================================

        db.execute(
            """
            DELETE FROM price_offers
            WHERE channel_id = ?
            """,
            (channel_id,)
        )

        # =================================
        # حذف قراردادهای اختصاصی کانال
        # =================================

        db.execute(
            """
            DELETE FROM contracts
            WHERE channel_id = ?
            """,
            (channel_id,)
        )

        # =================================
        # حذف انتشارهای تبلیغاتی کانال
        #
        # پیام‌ها و وضعیت‌های ثبت سین وابسته
        # با ON DELETE CASCADE حذف می‌شوند.
        #
        # سفارش اصلی مشتری حذف نمی‌شود.
        # =================================

        db.execute(
            """
            DELETE FROM order_channels
            WHERE channel_id = ?
            """,
            (channel_id,)
        )

        # =================================
        # حذف خود کانال
        # =================================

        cursor = db.execute(
            """
            DELETE FROM channels
            WHERE id = ?
              AND owner_id = ?
              AND status = 'inactive'
            """,
            (
                channel_id,
                owner_id
            )
        )

        if cursor.rowcount != 1:

            db.rollback()
            return "delete_failed"

        # =================================
        # ثبت نهایی
        # =================================

        db.commit()

        return True

    except Exception:

        db.rollback()

        raise

    finally:

        db.close()


# =====================================
# تست مستقیم دیتابیس
# =====================================

if __name__ == "__main__":

    init_db()

    print("Database test completed.")

    print(
        "Current prices:",
        get_prices()
    )

    print(
        "Payment for 300 views:",
        calculate_channel_payment(300)
    )
