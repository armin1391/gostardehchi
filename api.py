
# =====================================
# ارتباط با API بله
# =====================================

import requests

from config import (
    ACCESS_TOKEN,
    BALE_API_URL,
    REQUEST_TIMEOUT
)


class BaleAPI:

    def __init__(self):

        self.url = f"{BALE_API_URL}{ACCESS_TOKEN}/"
        self.session = requests.Session()

    # =================================
    # ارسال درخواست با جزئیات خطا
    # =================================

    def request_with_error(self, method, data=None):

        try:

            response = self.session.post(
                self.url + method,
                json=data or {},
                timeout=REQUEST_TIMEOUT
            )

            # -----------------------------
            # بررسی وضعیت HTTP
            # -----------------------------

            if response.status_code != 200:

                print(
                    "BALE ERROR STATUS:",
                    response.status_code
                )

                print(
                    "BALE ERROR RESPONSE:",
                    response.text
                )

                try:
                    error_data = response.json()
                except ValueError:
                    error_data = {}

                return None, {
                    "type": "http",
                    "status_code": response.status_code,
                    "description": error_data.get(
                        "description",
                        response.text
                    ),
                    "error_code": error_data.get("error_code")
                }

            # -----------------------------
            # دریافت پاسخ JSON
            # -----------------------------

            try:

                result = response.json()

            except ValueError:

                print(
                    f"Invalid API Response ({method})"
                )

                return None, {
                    "type": "invalid_response",
                    "description": "Invalid JSON response"
                }

            # -----------------------------
            # بررسی موفقیت درخواست
            # -----------------------------

            if not isinstance(result, dict):

                return None, {
                    "type": "invalid_response",
                    "description": "Unexpected API response"
                }

            if not result.get("ok"):

                print(
                    f"Bale API Error ({method}):",
                    result
                )

                return None, {
                    "type": "api",
                    "error_code": result.get("error_code"),
                    "description": result.get(
                        "description",
                        "Unknown API error"
                    )
                }

            return result.get("result"), None

        except requests.RequestException as error:

            print(
                f"Connection Error ({method}):",
                error
            )

            return None, {
                "type": "connection",
                "description": str(error)
            }

        except Exception as error:

            print(
                f"Unexpected Error ({method}):",
                error
            )

            return None, {
                "type": "unexpected",
                "description": str(error)
            }

    # =================================
    # ارسال درخواست معمولی
    # حفظ رفتار قبلی
    # =================================

    def request(self, method, data=None):

        result, error = self.request_with_error(
            method,
            data
        )

        return result

    # =================================
    # دریافت اطلاعات خود ربات
    # getMe
    # =================================

    def get_me(self):

        return self.request(
            "getMe"
        )

    # =================================
    # دریافت اطلاعات کانال
    # getChat
    # =================================

    def get_chat(self, chat_id):

        return self.request(
            "getChat",
            {
                "chat_id": chat_id
            }
        )

    # =================================
    # دریافت اطلاعات کانال همراه خطا
    # =================================

    def get_chat_with_error(self, chat_id):

        return self.request_with_error(
            "getChat",
            {
                "chat_id": chat_id
            }
        )

    # =================================
    # بررسی وضعیت عضو در کانال
    # getChatMember
    # =================================

    def get_chat_member(self, chat_id, user_id):

        return self.request(
            "getChatMember",
            {
                "chat_id": chat_id,
                "user_id": user_id
            }
        )

    # =================================
    # بررسی وضعیت عضو همراه جزئیات خطا
    # =================================

    def get_chat_member_with_error(
        self,
        chat_id,
        user_id
    ):

        return self.request_with_error(
            "getChatMember",
            {
                "chat_id": chat_id,
                "user_id": user_id
            }
        )

    
    # =================================
    # دریافت پیام‌ها
    # =================================

    def get_updates(self, offset=None, timeout=20):

        data = {
            "timeout": timeout,

            "allowed_updates": [
                "message",
                "channel_post",
                "callback_query"
            ]
        }

        if offset is not None:
            data["offset"] = offset

        return self.request(
            "getUpdates",
            data
        )


    # =================================
    # ارسال پیام
    # =================================

    def send_message(
        self,
        chat_id,
        text,
        reply_markup=None
    ):

        data = {
            "chat_id": chat_id,
            "text": text
        }

        if reply_markup:
            data["reply_markup"] = reply_markup

        return self.request(
            "sendMessage",
            data
        )

    # =================================
    # ارسال عکس
    # =================================

    def send_photo(
        self,
        chat_id,
        photo,
        caption=None,
        reply_markup=None
    ):

        data = {
            "chat_id": chat_id,
            "photo": photo
        }

        if caption:
            data["caption"] = caption

        if reply_markup:
            data["reply_markup"] = reply_markup

        return self.request(
            "sendPhoto",
            data
        )

    # =================================
    # انتقال مستقیم پیام (Forward)
    # =================================

    def forward_message(
        self,
        chat_id,
        from_chat_id,
        message_id
    ):

        # تبدیل شناسه پیام به عدد صحیح

        try:

            message_id = int(message_id)

        except (TypeError, ValueError):

            print(
                "Forward Error: Invalid message_id:",
                message_id
            )

            return None

        # بررسی پارامترهای ضروری

        if not chat_id or not from_chat_id:

            print(
                "Forward Error: Missing chat_id or from_chat_id."
            )

            return None

        # آماده‌سازی اطلاعات درخواست

        data = {
            "chat_id": str(chat_id),
            "from_chat_id": str(from_chat_id),
            "message_id": message_id
        }

        # نمایش اطلاعات درخواست

        print(
            "FORWARD DATA:",
            data
        )

        return self.request(
            "forwardMessage",
            data
        )

    # =================================
    # پاسخ به کلیک دکمه
    # =================================

    def answer_callback_query(
        self,
        callback_query_id,
        text=None,
        show_alert=False
    ):

        data = {
            "callback_query_id": callback_query_id,
            "show_alert": show_alert
        }

        if text:
            data["text"] = text

        return self.request(
            "answerCallbackQuery",
            data
        )

    # =================================
    # ویرایش متن پیام
    # =================================

    def edit_message_text(
        self,
        chat_id,
        message_id,
        text,
        reply_markup=None
    ):

        data = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text
        }

        if reply_markup:
            data["reply_markup"] = reply_markup

        return self.request(
            "editMessageText",
            data
        )

    # =================================
    # ویرایش دکمه‌های پیام
    # =================================

    def edit_message_reply_markup(
        self,
        chat_id,
        message_id,
        reply_markup
    ):

        return self.request(
            "editMessageReplyMarkup",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "reply_markup": reply_markup
            }
        )

    # =================================
    # حذف پیام
    # =================================

    def delete_message(
        self,
        chat_id,
        message_id
    ):

        return self.request(
            "deleteMessage",
            {
                "chat_id": chat_id,
                "message_id": message_id
            }
        )
