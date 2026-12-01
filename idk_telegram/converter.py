"""لایه‌ی ترجمه‌ی Telegram → مدل‌های داخلی IDKRubika.

هدف این ماژول اینه که یک Update خام تلگرام رو به همون دیکشنری‌ای تبدیل کنه
که مدل‌های ``Update`` / ``Message`` / ``Event`` انتظار دارن. با این کار هر باتی
که روی IDKRubika نوشته شده، فقط با تغییر نام ایمپورت روی تلگرام اجرا میشه.

قاعده‌ی کلی ذخیره‌سازی (طبق خواسته‌ی پروژه):
    - دیتای چت‌ها به صورت دائمی در ``chats_data.db`` ذخیره میشه (ChatDataSaver).
    - بقیه‌ی دیتا (پیام‌ها) به صورت temp در ``messages.db`` / ``temp_messages.db``.
"""

import re
import html as _html


# ---------------------------------------------------------------------------
# کمکی‌های عمومی
# ---------------------------------------------------------------------------

def _to_int(value):
    """رشته‌ی عددی رو به int تبدیل می‌کنه؛ در غیر این صورت خود مقدار رو برمی‌گردونه."""
    if isinstance(value, bool):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


_TELEGRAM_CHAT_TYPE_MAP = {
    "private": "User",
    "group": "Group",
    "supergroup": "Group",
    "channel": "Channel",
}


def rubika_chat_type_from_telegram(tg_type):
    return _TELEGRAM_CHAT_TYPE_MAP.get(tg_type, "Unknown")


# ---------------------------------------------------------------------------
# چت
# ---------------------------------------------------------------------------

def chat_dict_from_telegram(chat):
    """دیکشنری سازگار با مدل ``Chat`` از یک chat تلگرام می‌سازه."""
    if not isinstance(chat, dict):
        return {}
    chat_id = chat.get("id")
    return {
        "chat_id": str(chat_id) if chat_id is not None else "",
        "chat_type": rubika_chat_type_from_telegram(chat.get("type")),
        "user_id": str(chat_id) if chat.get("type") == "private" and chat_id is not None else "",
        "first_name": chat.get("first_name", ""),
        "last_name": chat.get("last_name", ""),
        "title": chat.get("title", ""),
        "username": chat.get("username", ""),
    }


# ---------------------------------------------------------------------------
# اجزای پیام
# ---------------------------------------------------------------------------

def file_dict_from_telegram(media):
    if not media:
        return None
    # آلبوم/عکس تلگرام آرایه‌ای از سایزهاست؛ بزرگ‌ترین رو برمی‌داریم.
    if isinstance(media, list):
        media = media[-1]
    if not isinstance(media, dict):
        return None
    file_id = media.get("file_id")
    if not file_id:
        return None
    return {
        "file_id": file_id,
        "file_name": media.get("file_name", ""),
        "size": str(media.get("file_size", "") or ""),
    }


def _location_dict(location):
    return {
        "longitude": str(location.get("longitude", "")),
        "latitude": str(location.get("latitude", "")),
    }


def _contact_dict(contact):
    return {
        "phone_number": contact.get("phone_number", ""),
        "first_name": contact.get("first_name", ""),
        "last_name": contact.get("last_name", ""),
    }


def _forwarded_from_dict(message):
    forward_from = message.get("forward_from")
    forward_from_chat = message.get("forward_from_chat")
    if not forward_from and not forward_from_chat:
        return None

    type_from = "User"
    from_chat_id = ""
    from_sender_id = ""

    if forward_from_chat:
        raw_type = forward_from_chat.get("type")
        if raw_type == "channel":
            type_from = "Channel"
        elif raw_type in ("group", "supergroup"):
            type_from = "Group"
        else:
            type_from = "User"
        from_chat_id = str(forward_from_chat.get("id", ""))

    if forward_from:
        type_from = "Bot" if forward_from.get("is_bot") else "User"
        from_sender_id = str(forward_from.get("id", ""))

    return {
        "type_from": type_from,
        "message_id": str(message.get("forward_from_message_id", "") or ""),
        "from_chat_id": from_chat_id,
        "from_sender_id": from_sender_id,
    }


def _poll_dict(poll):
    return {
        "question": poll.get("question", ""),
        "options": [option.get("text", "") for option in poll.get("options", [])],
        "poll_status": {
            "state": "Closed" if poll.get("is_closed") else "Open",
            "selection_index": -1,
            "percent_vote_options": [],
            "total_vote": poll.get("total_voter_count", 0),
            "show_total_votes": True,
        },
    }


def _sticker_dict(sticker):
    return {
        "sticker_id": sticker.get("file_unique_id", ""),
        "file": file_dict_from_telegram(sticker),
        "emoji_character": sticker.get("emoji", ""),
    }


_MEDIA_KEYS = ("photo", "video", "voice", "audio", "document", "animation")


def message_dict_from_telegram(message, bot=None, is_edited=False):
    """یک Message خام تلگرام رو به دیکشنری سازگار با مدل ``Message`` تبدیل می‌کنه."""
    if not isinstance(message, dict):
        return None

    chat = message.get("chat") or {}
    chat_id = str(chat.get("id", "")) if chat.get("id") is not None else ""
    sender = message.get("from") or {}
    reply = message.get("reply_to_message")

    text = message.get("text")
    if text is None:
        text = message.get("caption") or ""

    data = {
        "message_id": str(message.get("message_id", "")),
        "text": text,
        "time": message.get("date", 0),
        "chat_id": chat_id,
        "chat_type": rubika_chat_type_from_telegram(chat.get("type")),
        "is_edited": bool(is_edited or message.get("edit_date")),
        "sender_type": ("Bot" if sender.get("is_bot") else "User") if sender else "",
        "sender_id": str(sender.get("id", "")) if sender else "",
        "reply_to_message_id": str(reply.get("message_id", "")) if isinstance(reply, dict) else "",
    }

    if message.get("location"):
        data["location"] = _location_dict(message["location"])
    if message.get("contact"):
        data["contact_message"] = _contact_dict(message["contact"])

    forwarded_from = _forwarded_from_dict(message)
    if forwarded_from:
        data["forwarded_from"] = forwarded_from

    for key in _MEDIA_KEYS:
        if message.get(key):
            file_data = file_dict_from_telegram(message[key])
            if file_data:
                data["file"] = file_data
            break

    if message.get("sticker"):
        data["sticker"] = _sticker_dict(message["sticker"])
    if message.get("poll"):
        data["poll"] = _poll_dict(message["poll"])

    # دکمه‌های reply keyboard در تلگرام فقط متنِ دکمه رو برمی‌گردونن.
    # چون button_text → button_id رو موقع ارسال مپ کرده‌ایم، اینجا بازیابی می‌کنیم
    # تا aux_data.button_id مثل روبیکا در دسترس هندلر باشه.
    if bot is not None and text:
        button_id = bot.lookup_reply_button(text)
        if button_id:
            data["aux_data"] = {"start_id": "", "button_id": button_id}

    return data


# ---------------------------------------------------------------------------
# رویدادها (Event) و آپدیت‌ها (Update)
# ---------------------------------------------------------------------------

def _event_dict_from_telegram(raw):
    event = raw.get("my_chat_member") or raw.get("chat_member") or {}
    chat = event.get("chat") or {}
    old_member = event.get("old_chat_member") or {}
    new_member = event.get("new_chat_member") or {}

    old_status = old_member.get("status")
    new_status = new_member.get("status")

    event_type = None
    if new_status in ("member", "administrator", "creator") and old_status in (
        None,
        "left",
        "kicked",
    ):
        event_type = "BotJoined"
    elif new_status in ("left", "kicked"):
        event_type = "BotRemoved"
    elif old_status == "administrator" and new_status == "administrator":
        event_type = "BotPermissionsChanged"

    join_type = "Admin" if new_status in ("administrator", "creator") else "Member"

    return {
        "type": "EventData",
        "chat_id": str(chat.get("id", "")) if chat.get("id") is not None else "",
        "event_data": {
            "type": event_type,
            "join_type": join_type,
        },
    }


def update_dict_from_telegram(raw, bot=None):
    """یک Update خام تلگرام رو به دیکشنری سازگار با مدل ``Update`` تبدیل می‌کنه."""
    if not isinstance(raw, dict):
        return {"type": None, "chat_id": ""}

    # پیام جدید (چت خصوصی/گروه) یا پست کانال
    for key in ("message", "channel_post"):
        if raw.get(key):
            message_data = message_dict_from_telegram(raw[key], bot)
            if message_data is None:
                return {"type": None, "chat_id": ""}
            return {
                "type": "NewMessage",
                "chat_id": message_data.get("chat_id", ""),
                "new_message": message_data,
            }

    # پیام ویرایش‌شده
    for key in ("edited_message", "edited_channel_post"):
        if raw.get(key):
            message_data = message_dict_from_telegram(raw[key], bot, is_edited=True)
            if message_data is None:
                return {"type": None, "chat_id": ""}
            return {
                "type": "UpdatedMessage",
                "chat_id": message_data.get("chat_id", ""),
                "updated_message": message_data,
            }

    # کلیک روی دکمه‌ی inline keyboard → به شکل پیام با aux_data.button_id
    if raw.get("callback_query"):
        callback = raw["callback_query"]
        callback_message = callback.get("message") or {}
        message_data = message_dict_from_telegram(callback_message, bot) or {}
        callback_id = callback.get("data", "")
        if not message_data.get("text"):
            message_data["text"] = callback_id
        message_data["aux_data"] = {"start_id": "", "button_id": callback_id}
        sender = callback.get("from") or {}
        message_data["sender_id"] = str(sender.get("id", "")) if sender else message_data.get(
            "sender_id", ""
        )
        if not message_data.get("chat_id"):
            chat = callback_message.get("chat") or {}
            message_data["chat_id"] = str(chat.get("id", "")) if chat.get("id") is not None else ""
        return {
            "type": "NewMessage",
            "chat_id": message_data.get("chat_id", ""),
            "new_message": message_data,
        }

    # رویدادهای عضویت بات
    if raw.get("my_chat_member") or raw.get("chat_member"):
        return _event_dict_from_telegram(raw)

    return {"type": None, "chat_id": ""}


# ---------------------------------------------------------------------------
# کیپد / دکمه‌ها
# ---------------------------------------------------------------------------

def inline_keyboard_from_keypad(keypad):
    """Keypad داخلی رو به InlineKeyboardMarkup تلگرام تبدیل می‌کنه."""
    rows = []
    for row in getattr(keypad, "rows", []) or []:
        buttons = []
        for button in getattr(row, "buttons", []) or []:
            callback_data = button.id or button.button_text or "btn"
            buttons.append(
                {
                    "text": button.button_text or "",
                    "callback_data": callback_data[:64],
                }
            )
        if buttons:
            rows.append(buttons)
    return {"inline_keyboard": rows}


def reply_keyboard_from_keypad(keypad):
    """Keypad داخلی رو به ReplyKeyboardMarkup تلگرام تبدیل می‌کنه."""
    rows = []
    for row in getattr(keypad, "rows", []) or []:
        buttons = [{"text": button.button_text or ""} for button in getattr(row, "buttons", []) or []]
        if buttons:
            rows.append(buttons)
    return {
        "keyboard": rows,
        "resize_keyboard": bool(getattr(keypad, "resize_keyboard", False)),
        "one_time_keyboard": bool(getattr(keypad, "one_time_keyboard", False)),
    }


# ---------------------------------------------------------------------------
# متن: مارک‌داون روبیکا → MarkdownV2 تلگرام، HTML روبیکا → HTML تلگرام
# ---------------------------------------------------------------------------

_MDV2_SPECIALS = set("_*[]()~`>#+-=|{}.!\\")


def _escape_mdv2(text):
    return "".join(("\\" + ch) if ch in _MDV2_SPECIALS else ch for ch in text)


def _escape_code(text):
    return text.replace("\\", "\\\\").replace("`", "\\`")


_MD_TOKEN = re.compile(
    r"(?P<pre>```(?P<pre_c>[\s\S]*?)```)"
    r"|(?P<code>`(?P<code_c>[^`\n]*)`)"
    r"|(?P<bold>\*\*(?P<bold_c>[\s\S]*?)\*\*)"
    r"|(?P<italic>__(?P<italic_c>[\s\S]*?)__)"
    r"|(?P<underline>--(?P<underline_c>[\s\S]*?)--)"
    r"|(?P<strike>~~(?P<strike_c>[\s\S]*?)~~)"
    r"|(?P<spoiler>\|\|(?P<spoiler_c>[\s\S]*?)\|\|)"
    r"|(?P<link>\[(?P<link_text>[\s\S]*?)\]\((?P<link_url>[^\s)]+)\))"
    r"|(?P<quote>\$(?P<quote_c>[\s\S]*?)\$)",
    re.DOTALL,
)


def _format_mdv2(text):
    out = []
    last = 0
    for match in _MD_TOKEN.finditer(text):
        out.append(_escape_mdv2(text[last:match.start()]))
        name = match.lastgroup
        if name == "pre":
            out.append("```" + _escape_code(match.group("pre_c")) + "```")
        elif name == "code":
            out.append("`" + _escape_code(match.group("code_c")) + "`")
        elif name == "bold":
            out.append("*" + _format_mdv2(match.group("bold_c")) + "*")
        elif name == "italic":
            out.append("_" + _format_mdv2(match.group("italic_c")) + "_")
        elif name == "underline":
            out.append("__" + _format_mdv2(match.group("underline_c")) + "__")
        elif name == "strike":
            out.append("~" + _format_mdv2(match.group("strike_c")) + "~")
        elif name == "spoiler":
            out.append("||" + _format_mdv2(match.group("spoiler_c")) + "||")
        elif name == "link":
            url = match.group("link_url").replace("\\", "\\\\").replace(")", "\\)")
            out.append("[" + _format_mdv2(match.group("link_text")) + "](" + url + ")")
        elif name == "quote":
            inner = _format_mdv2(match.group("quote_c"))
            out.append(">" + inner.replace("\n", "\n>"))
        last = match.end()
    out.append(_escape_mdv2(text[last:]))
    return "".join(out)


def normalize_rubika_html(text):
    """HTML روبیکا رو با HTML تلگرام سازگار می‌کنه (spaoler → tg-spoiler)."""
    if not text:
        return text
    text = re.sub(
        r'<span[^>]*class="[^"]*spoiler[^"]*"[^>]*>(.*?)</span>',
        r"<tg-spoiler>\1</tg-spoiler>",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    return text


def rubika_markdown_to_telegram(text, target="MarkdownV2"):
    if not text:
        return ""
    if str(target).upper() == "HTML":
        return _format_html(text)
    return _format_mdv2(text)


# --- تبدیل مارک‌داون روبیکا به HTML (برای وقتی parse_mode=HTML لازم باشه) ---

def _esc_html(text):
    return _html.escape(text, quote=False)


def _format_html(text):
    out = []
    last = 0
    for match in _MD_TOKEN.finditer(text):
        out.append(_esc_html(text[last:match.start()]))
        name = match.lastgroup
        if name == "pre":
            out.append("<pre>" + _esc_html(match.group("pre_c")) + "</pre>")
        elif name == "code":
            out.append("<code>" + _esc_html(match.group("code_c")) + "</code>")
        elif name == "bold":
            out.append("<b>" + _format_html(match.group("bold_c")) + "</b>")
        elif name == "italic":
            out.append("<i>" + _format_html(match.group("italic_c")) + "</i>")
        elif name == "underline":
            out.append("<u>" + _format_html(match.group("underline_c")) + "</u>")
        elif name == "strike":
            out.append("<s>" + _format_html(match.group("strike_c")) + "</s>")
        elif name == "spoiler":
            out.append("<tg-spoiler>" + _format_html(match.group("spoiler_c")) + "</tg-spoiler>")
        elif name == "link":
            url = match.group("link_url").replace('"', "&quot;")
            out.append(
                '<a href="' + url + '">' + _format_html(match.group("link_text")) + "</a>"
            )
        elif name == "quote":
            out.append("<blockquote>" + _format_html(match.group("quote_c")) + "</blockquote>")
        last = match.end()
    out.append(_esc_html(text[last:]))
    return "".join(out)
