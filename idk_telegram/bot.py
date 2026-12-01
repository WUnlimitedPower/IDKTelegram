import asyncio
import json
import logging
import os
from typing import List, Optional

import requests

from .models import (
    Bot, Chat, BotCommand, Message, Update,
    File, Keypad, DeleteResult,
)
from .enums import (
    FileTypeEnum, UpdateEndpointTypeEnum, ChatKeypadTypeEnum,
)

from .database import Database
from .chat_data_saver import ChatDataSaver
from .converter import (
    _to_int,
    message_dict_from_telegram,
    update_dict_from_telegram,
    chat_dict_from_telegram,
    inline_keyboard_from_keypad,
    reply_keyboard_from_keypad,
    rubika_markdown_to_telegram,
    normalize_rubika_html,
)


class RubikaBot:
    """همون API ماژول IDKRubika، ولی پشت صحنه با Telegram Bot API حرف می‌زنه."""

    _FILE_METHODS = {
        FileTypeEnum.Image: ("sendPhoto", "photo"),
        FileTypeEnum.Video: ("sendVideo", "video"),
        FileTypeEnum.Voice: ("sendVoice", "voice"),
        FileTypeEnum.Music: ("sendAudio", "audio"),
        FileTypeEnum.Gif: ("sendAnimation", "animation"),
        FileTypeEnum.File: ("sendDocument", "document"),
    }

    def __init__(
        self,
        token: str,
        temp_messages_database: bool = False,
        timeout: int = 30,
        base_url: str = "https://api.telegram.org/bot",
    ):
        self.token = token
        self.base_url = base_url.rstrip("/") + "/"
        self.timeout = timeout

        if temp_messages_database:
            self.database_name: str = "temp_messages"
        else:
            self.database_name: str = "messages"

        self.message_database: Database = Database(f"{self.database_name}.db")
        self.message_database.create_table(
            "message",
            {"id": "TEXT", "chat_id": "TEXT", "data": "TEXT"},
        )
        self.chat_data_saver: ChatDataSaver = ChatDataSaver()
        # مپ متن دکمه‌ی reply keyboard → button_id (برای بازیابی aux_data)
        self._reply_button_map: dict = {}

    # =====================================================================
    # لایه‌ی پایین‌سطح (HTTP)
    # =====================================================================

    def _request(self, method: str, *, json_data=None, data=None, files=None, timeout: int = -1) -> dict:
        if timeout < 0:
            timeout = self.timeout
        url = f"{self.base_url}{self.token}/{method}"
        response = requests.post(
            url,
            json=json_data if files is None else None,
            data=data if files is not None else None,
            files=files,
            timeout=timeout,
        )
        try:
            result = response.json()
        except ValueError:
            response.raise_for_status()
            raise ValueError(
                f"Invalid response from Telegram API for {method}: expected a JSON object"
            )
        if not isinstance(result, dict):
            raise ValueError(
                f"Invalid response from Telegram API for {method}: expected a JSON object"
            )
        if not result.get("ok", False):
            raise RuntimeError(
                f"Telegram API error for {method}: {result.get('description')}"
            )
        return result

    def _post(self, method: str, data: Optional[dict] = None, timeout: int = -1) -> dict:
        return self._request(method, json_data=data if data is not None else {}, timeout=timeout)

    def _post_files(self, method: str, data: dict, files: dict, timeout: int = -1) -> dict:
        return self._request(method, data=data, files=files, timeout=timeout)

    # =====================================================================
    # متن / مارک‌داون
    # =====================================================================

    def _prepare_text(self, text: str, parse_mode: str = "MARKDOWN"):
        """متن روبیکایی رو به فرمت تلگرام تبدیل می‌کنه و parse_mode نهایی رو برمی‌گردونه."""
        mode = (parse_mode or "MARKDOWN").upper()
        if mode == "HTML":
            return normalize_rubika_html(text), "HTML"
        if mode in ("MARKDOWNV2", "MARKDOWN_V2", "MDV2"):
            return text, "MarkdownV2"
        return rubika_markdown_to_telegram(text, "MarkdownV2"), "MarkdownV2"

    # =====================================================================
    # کیپد / reply_markup
    # =====================================================================

    def _apply_reply_markup(self, data: dict, kwargs: dict) -> None:
        inline_keypad = kwargs.pop("inline_keypad", None)
        chat_keypad = kwargs.pop("chat_keypad", None)
        chat_keypad_type = kwargs.pop("chat_keypad_type", None)
        keypad_type = getattr(chat_keypad_type, "value", chat_keypad_type)

        if inline_keypad is not None:
            data["reply_markup"] = inline_keyboard_from_keypad(inline_keypad)
        elif keypad_type == "Remove":
            data["reply_markup"] = {"remove_keyboard": True}
        elif chat_keypad is not None:
            data["reply_markup"] = reply_keyboard_from_keypad(chat_keypad)
            self._register_reply_buttons(chat_keypad)

    def _apply_reply_to(self, data: dict, kwargs: dict) -> None:
        message_id = kwargs.pop("reply_to_message_id", None)
        if message_id not in (None, ""):
            data["reply_parameters"] = {"message_id": _to_int(message_id)}

    def _register_reply_buttons(self, keypad: Keypad) -> None:
        try:
            for row in keypad.rows:
                for button in row.buttons:
                    if button.button_text:
                        self._reply_button_map[button.button_text] = button.id
        except Exception:
            logging.debug("Could not register reply buttons", exc_info=True)

    def lookup_reply_button(self, text: str) -> Optional[str]:
        if not text:
            return None
        return self._reply_button_map.get(text.strip())

    # =====================================================================
    # ذخیره‌سازی
    # =====================================================================

    def _store_message(self, message_data: dict) -> None:
        if not message_data or not message_data.get("message_id"):
            return
        self.message_database.set(
            "message",
            {
                "id": message_data.get("message_id", ""),
                "chat_id": message_data.get("chat_id", ""),
                "data": json.dumps(message_data, ensure_ascii=False),
            },
        )

    def _translate_result_message(self, chat_id, result: dict) -> Optional[Message]:
        raw = result.get("result") if isinstance(result, dict) else None
        if not isinstance(raw, dict):
            return None
        message_data = message_dict_from_telegram(raw, self)
        if message_data is None:
            return None
        if not message_data.get("chat_id"):
            message_data["chat_id"] = str(chat_id)
        self._store_message(message_data)
        return Message(message_data, message_data["chat_id"], self)

    def _cache_update_chat(self, raw: dict) -> None:
        """دیتای چت رو از آپدیت تلگرام بیرون می‌کشه و به صورت دائمی ذخیره می‌کنه."""
        chat = None
        for key in ("message", "channel_post", "edited_message", "edited_channel_post"):
            candidate = raw.get(key)
            if isinstance(candidate, dict) and isinstance(candidate.get("chat"), dict):
                chat = candidate["chat"]
                break
        if chat is None:
            callback = raw.get("callback_query")
            if isinstance(callback, dict):
                candidate = callback.get("message")
                if isinstance(candidate, dict) and isinstance(candidate.get("chat"), dict):
                    chat = candidate["chat"]
        if chat is None:
            for key in ("my_chat_member", "chat_member"):
                event = raw.get(key)
                if isinstance(event, dict) and isinstance(event.get("chat"), dict):
                    chat = event["chat"]
                    break
        if chat:
            chat_data = chat_dict_from_telegram(chat)
            if chat_data.get("chat_id"):
                self.chat_data_saver.set(chat_data)

    def get_message(self, chat_id: str, message_id: str) -> Optional[Message]:
        record = self.message_database.get(
            "message", {"chat_id": chat_id, "id": message_id}
        )
        if not record or not record.get("data"):
            return None
        try:
            data: dict = json.loads(record["data"])
        except (ValueError, TypeError):
            return None
        return Message(data, data.get("chat_id", chat_id), self)

    # =====================================================================
    # getMe / getUpdates
    # =====================================================================

    def get_me(self) -> Bot:
        result = self._post("getMe").get("result", {})
        return Bot(
            {
                "bot_id": str(result.get("id", "")),
                "bot_title": result.get("first_name", ""),
                "username": result.get("username", ""),
            }
        )

    async def get_updates(self, offset_id: str = "", limit: int = 100) -> tuple[List[Update], str]:
        params: dict = {"limit": limit}
        if offset_id not in (None, ""):
            params["offset"] = _to_int(offset_id)

        result = await asyncio.to_thread(self._post, "getUpdates", params)
        raw_updates = result.get("result", [])
        if not isinstance(raw_updates, list):
            raw_updates = []

        updates: List[Update] = []
        next_offset = ""
        for raw in raw_updates:
            if not isinstance(raw, dict):
                continue
            if raw.get("callback_query"):
                callback_id = (raw.get("callback_query") or {}).get("id")
                if callback_id:
                    asyncio.create_task(self._answer_callback_query(callback_id))
            self._cache_update_chat(raw)
            updates.append(Update(update_dict_from_telegram(raw, self), self))
            update_id = raw.get("update_id")
            if update_id is not None:
                next_offset = str(_to_int(update_id) + 1)

        return updates, next_offset

    async def _answer_callback_query(self, callback_query_id) -> None:
        try:
            await asyncio.to_thread(
                self._post, "answerCallbackQuery", {"callback_query_id": callback_query_id}
            )
        except Exception as error:
            logging.error("answerCallbackQuery failed: %s", error, exc_info=True)

    # =====================================================================
    # ارسال‌های ساده
    # =====================================================================

    async def send_message(
        self, chat_id: str, text: str, parse_mode: str = "MARKDOWN", **kwargs
    ) -> Optional[Message]:
        prepared_text, tg_parse_mode = self._prepare_text(text, parse_mode=parse_mode)
        data: dict = {"chat_id": chat_id, "text": prepared_text}
        if tg_parse_mode:
            data["parse_mode"] = tg_parse_mode
        self._apply_reply_markup(data, kwargs)
        self._apply_reply_to(data, kwargs)
        data.update(kwargs)
        result = await asyncio.to_thread(self._post, "sendMessage", data)
        return self._translate_result_message(chat_id, result)

    async def send_poll(
        self, chat_id: str, question: str, options: List[str], **kwargs
    ) -> Optional[Message]:
        data = {
            "chat_id": chat_id,
            "question": question,
            "options": [str(option) for option in options],
        }
        self._apply_reply_to(data, kwargs)
        data.update(kwargs)
        result = await asyncio.to_thread(self._post, "sendPoll", data)
        return self._translate_result_message(chat_id, result)

    async def send_location(
        self, chat_id: str, latitude: str, longitude: str, **kwargs
    ) -> Optional[Message]:
        data = {"chat_id": chat_id, "latitude": latitude, "longitude": longitude}
        self._apply_reply_to(data, kwargs)
        data.update(kwargs)
        result = await asyncio.to_thread(self._post, "sendLocation", data)
        return self._translate_result_message(chat_id, result)

    async def send_contact(
        self, chat_id: str, first_name: str, last_name: str, phone_number: str, **kwargs
    ) -> Optional[Message]:
        data = {
            "chat_id": chat_id,
            "first_name": first_name or "",
            "last_name": last_name or "",
            "phone_number": phone_number,
        }
        self._apply_reply_to(data, kwargs)
        data.update(kwargs)
        result = await asyncio.to_thread(self._post, "sendContact", data)
        return self._translate_result_message(chat_id, result)

    # =====================================================================
    # چت / فوروارد / ویرایش / حذف
    # =====================================================================

    async def get_chat(self, chat_id: str) -> Chat:
        cached = self.chat_data_saver.get(chat_id)
        if cached:
            return Chat(cached)

        result = await asyncio.to_thread(self._post, "getChat", {"chat_id": chat_id})
        chat_data = chat_dict_from_telegram(result.get("result", {}))
        if chat_data:
            self.chat_data_saver.set(chat_data)
        return Chat(chat_data or {})

    async def forward_message(
        self, from_chat_id: str, message_id: str, to_chat_id: str, **kwargs
    ) -> Optional[Message]:
        data = {
            "chat_id": to_chat_id,
            "from_chat_id": from_chat_id,
            "message_id": _to_int(message_id),
            **kwargs,
        }
        result = await asyncio.to_thread(self._post, "forwardMessage", data)
        return self._translate_result_message(to_chat_id, result)

    async def edit_message_text(
        self, chat_id: str, message_id: str, text: str, parse_mode: str = "MARKDOWN", **kwargs
    ) -> Optional[Message]:
        prepared_text, tg_parse_mode = self._prepare_text(text, parse_mode=parse_mode)
        data: dict = {"chat_id": chat_id, "message_id": _to_int(message_id), "text": prepared_text}
        if tg_parse_mode:
            data["parse_mode"] = tg_parse_mode
        data.update(kwargs)
        result = await asyncio.to_thread(self._post, "editMessageText", data)
        return self._translate_result_message(chat_id, result)

    async def edit_message_keypad(
        self, chat_id: str, message_id: str, inline_keypad: Keypad, **kwargs
    ):
        data = {
            "chat_id": chat_id,
            "message_id": _to_int(message_id),
            "reply_markup": inline_keyboard_from_keypad(inline_keypad),
            **kwargs,
        }
        return await asyncio.to_thread(self._post, "editMessageReplyMarkup", data)

    async def delete_message(self, chat_id: str, message_id: str) -> DeleteResult:
        data = {"chat_id": chat_id, "message_id": _to_int(message_id)}
        try:
            await asyncio.to_thread(self._post, "deleteMessage", data)
            return DeleteResult({"status": "SUCCESS"})
        except Exception:
            return DeleteResult({"status": "INVALID_ACCESS"})

    # =====================================================================
    # مدیریت بات
    # =====================================================================

    async def set_commands(self, bot_commands: List[BotCommand]):
        data = {
            "commands": [
                {"command": c.command, "description": c.description}
                for c in bot_commands
            ]
        }
        return await asyncio.to_thread(self._post, "setMyCommands", data)

    async def update_bot_endpoints(
        self, url: str, type: UpdateEndpointTypeEnum = UpdateEndpointTypeEnum.ReceiveUpdate
    ):
        if not url:
            return await asyncio.to_thread(self._post, "deleteWebhook", {})
        return await asyncio.to_thread(self._post, "setWebhook", {"url": url})

    async def edit_chat_keypad(
        self,
        chat_id: str,
        chat_keypad_type: ChatKeypadTypeEnum = ChatKeypadTypeEnum.Remove,
        chat_keypad: Optional[Keypad] = None,
    ):
        keypad_type = getattr(chat_keypad_type, "value", chat_keypad_type)
        # تلگرام برای تغییر reply keyboard نیاز به ارسال پیام داره؛ متن نامرئی میفرستیم.
        data: dict = {"chat_id": chat_id, "text": "\u2063"}
        if keypad_type == "Remove":
            data["reply_markup"] = {"remove_keyboard": True}
        elif chat_keypad is not None:
            data["reply_markup"] = reply_keyboard_from_keypad(chat_keypad)
            self._register_reply_buttons(chat_keypad)
        else:
            return None
        return await asyncio.to_thread(self._post, "sendMessage", data)

    # =====================================================================
    # فایل
    # =====================================================================

    async def get_file(self, file_id: str) -> Optional[File]:
        result = await asyncio.to_thread(self._post, "getFile", {"file_id": file_id})
        data = result.get("result", {})
        if "file_id" in data:
            return File(
                {
                    "file_id": data.get("file_id", ""),
                    "file_name": os.path.basename(data.get("file_path", "") or ""),
                    "size": str(data.get("file_size", "") or ""),
                }
            )
        return None

    async def request_send_file(self, type: FileTypeEnum = FileTypeEnum.File) -> dict:
        # تلگرام معادلِ دو مرحله‌ای روبیکا رو نداره؛ مستقیم آپلود می‌کنیم.
        return {"ok": True, "result": {}}

    async def ban_chat_member(self, chat_id: str, user_id: str):
        data = {"chat_id": chat_id, "user_id": _to_int(user_id)}
        return await asyncio.to_thread(self._post, "banChatMember", data)

    async def unban_chat_member(self, chat_id: str, user_id: str):
        data = {"chat_id": chat_id, "user_id": _to_int(user_id)}
        return await asyncio.to_thread(self._post, "unbanChatMember", data)

    async def _send_file_common(
        self, chat_id: str, file_path: str, file_type: FileTypeEnum,
        caption: str = "", parse_mode: str = "MARKDOWN", **kwargs
    ) -> Optional[Message]:
        if not isinstance(file_type, FileTypeEnum):
            file_type = FileTypeEnum(file_type)
        method, field = self._FILE_METHODS[file_type]

        data: dict = {"chat_id": chat_id}
        if caption:
            prepared_caption, tg_parse_mode = self._prepare_text(caption, parse_mode=parse_mode)
            data["caption"] = prepared_caption
            if tg_parse_mode:
                data["parse_mode"] = tg_parse_mode
        self._apply_reply_markup(data, kwargs)
        self._apply_reply_to(data, kwargs)
        data.update(kwargs)

        try:
            with open(file_path, "rb") as file_handle:
                files = {field: file_handle}
                result = await asyncio.to_thread(self._post_files, method, data, files)
        except OSError as error:
            logging.error("Could not open file %s: %s", file_path, error)
            return None

        return self._translate_result_message(chat_id, result)

    async def send_photo(self, chat_id: str, photo_path: str, caption: str = "", parse_mode: str = "MARKDOWN", **kwargs) -> Optional[Message]:
        return await self._send_file_common(chat_id, photo_path, FileTypeEnum.Image, caption, parse_mode=parse_mode, **kwargs)

    async def send_video(self, chat_id: str, video_path: str, caption: str = "", parse_mode: str = "MARKDOWN", **kwargs) -> Optional[Message]:
        return await self._send_file_common(chat_id, video_path, FileTypeEnum.Video, caption, parse_mode=parse_mode, **kwargs)

    async def send_voice(self, chat_id: str, voice_path: str, caption: str = "", parse_mode: str = "MARKDOWN", **kwargs) -> Optional[Message]:
        return await self._send_file_common(chat_id, voice_path, FileTypeEnum.Voice, caption, parse_mode=parse_mode, **kwargs)

    async def send_music(self, chat_id: str, music_path: str, caption: str = "", parse_mode: str = "MARKDOWN", **kwargs) -> Optional[Message]:
        return await self._send_file_common(chat_id, music_path, FileTypeEnum.Music, caption, parse_mode=parse_mode, **kwargs)

    async def send_gif(self, chat_id: str, gif_path: str, caption: str = "", parse_mode: str = "MARKDOWN", **kwargs) -> Optional[Message]:
        return await self._send_file_common(chat_id, gif_path, FileTypeEnum.Gif, caption, parse_mode=parse_mode, **kwargs)

    async def send_document(self, chat_id: str, file_path: str, caption: str = "", parse_mode: str = "MARKDOWN", **kwargs) -> Optional[Message]:
        return await self._send_file_common(chat_id, file_path, FileTypeEnum.File, caption, parse_mode=parse_mode, **kwargs)
