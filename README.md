# IDKTelegram — کدهای آماده برای ساخت ربات تلگرام

### In Python
### فقط یسری کد برای کپی پیسته

همون ماژول `IDKRubika`، ولی این‌بار برای پیام‌رسان **تلگرام**. تمام متدهای پرکاربرد
[Telegram Bot API](https://core.telegram.org/bots/api) با همون **نام و ساختار** متدهای
روبیکا پوشش داده شده‌اند؛ خروجی متدها به‌جای `dict` خام، مدل‌های تایپ‌شده
(مثل `Message`، `Chat`، `Update`، `File`) هستند.

نکته‌ی اصلی: یک **لایه‌ی ترجمه** (`converter.py`) هر Update خام تلگرام رو به همون
دیکشنری‌ای تبدیل می‌کنه که مدل‌های داخلی انتظار دارن. پس **هر باتی که روی IDKRubika
نوشته شده، فقط با تغییر نام ایمپورت روی تلگرام اجرا میشه**:

```python
# قبل
from idk_rubika import Application, CommandHandler
# بعد
from idk_telegram import Application, CommandHandler
```

## ویژگی‌ها

- ✅ پوشش متدهای تلگرام با نام‌های آشنای روبیکا (`sendMessage`, `sendPoll`, `sendFile`, `getChat` و...)
- ✅ ترجمه‌ی خودکار Update تلگرام (`message`, `edited_message`, `callback_query`, `my_chat_member`) به مدل‌های داخلی
- ✅ مدل‌های تایپ‌شده برای همه‌ی موجودیت‌ها (`Update`, `Message`, `Chat`, `Bot`, `Keypad`, `Metadata` و...)
- ✅ سیستم Handler و Filter به سبک `python-telegram-bot` (`CommandHandler`, `MessageHandler`, `EventHandler`, `UpdateHandler`)
- ✅ Polling با ذخیره‌ی خودکار `offset` (بر اساس `update_id`)
- ✅ دیتای چت‌ها به‌صورت دائمی ذخیره میشه، پس `getChat` بدون درخواست شبکه هم جواب می‌ده
- ✅ پیام‌ها به‌صورت temp ذخیره میشن (برای ریپلای/بعدی و `get_message`)
- ✅ ارسال فایل با `send_photo`, `send_video`, `send_voice`, `send_music`, `send_gif`, `send_document`
- ✅ دکمه‌های روبیکا → `InlineKeyboardMarkup` / `ReplyKeyboardMarkup` تلگرام
- ✅ تبدیل مارک‌داون روبیکا (`**bold**`, `||spoiler||`, `--underline--`, `$quote$`, ...) به `MarkdownV2` تلگرام
- ✅ پشتیبانی از `asyncio`

## نصب

```bash
pip install requests
```

سپس سورس کد را در پروژه‌ی خود کپی کنید (پوشه‌ی `idk_telegram/`).

## ساختار پروژه

```
idk_telegram/
├── __init__.py
├── application.py    # Application (مدیریت polling و handlerها)
├── bot.py            # کلاس RubikaBot و متدها (پشت صحنه: Telegram Bot API)
├── context.py        # Context
├── converter.py      # لایه‌ی ترجمه‌ی Telegram ↔ مدل‌های داخلی
├── database.py       # دیتابیس SQLite ساده
├── enums.py          # همه‌ی Enumها (UpdateTypeEnum, ButtonTypeEnum, ...)
├── example_handlers.py # چند نمونه هندلر
├── filters.py        # فیلترها (text, command, update_type, ...)
├── handlers.py       # Handler, MessageHandler, CommandHandler, ...
├── metadata.py       # پارسر متادیتای مارک‌داون روبیکا
├── models.py         # مدل‌های داده (Update, Message, Chat, ...)
├── chat_data_saver.py# ذخیره‌ی دائمی دیتای چت‌ها
└── storage.py        # OffsetStore (ذخیره‌ی offset)
```

## شروع سریع

```python
from idk_telegram import Application, CommandHandler

async def start(update, context):
    await update.message.reply_text(
        "سلام! به بات خوش آمدید."
    )


def main():
    app = Application("YOUR_BOT_TOKEN")
    app.add_handler(CommandHandler("start", start))
    app.run_polling()

if __name__ == "__main__":
    main()
```

## نمونه‌ی تست همه‌ی متدها

پوشه‌ی `test_bot/` یک بات تستی داره که با `/start` یک منو نشان می‌ده و هر دکمه‌اش
یک متد را تست می‌کند. پوشه‌ی `assets/` را کنار `main.py` بسازید:

```
test_bot/
├── main.py
└── assets/
    ├── sample.jpg
    ├── sample.mp4
    ├── sample.mp3
    ├── sample.gif.mp4
    └── sample.pdf
```

### اجرا

```bash
export TELEGRAM_TOKEN="123456:ABC..."
cd test_bot
python main.py
```

بات ابتدا `getMe` می‌زند، `username` را می‌گیرد، `offsets/{username}.json` را
می‌سازد/می‌خواند، و از همان offset شروع به polling می‌کند.

## نکته‌ها

- **توکن ذخیره نمی‌شود.** فقط `offset` در `offsets/{username}.json` ذخیره می‌شود؛ بهتر است `offsets/` را در `.gitignore` بگذارید.
- **دیتای چت دائمی است** در `chats_data.db` (تفکیک‌شده بین private/group/channel/unknown).
- **پیام‌ها temp هستند** در `messages.db` یا `temp_messages.db` (اگر `Application(..., True)` بدهید).
- برای وبهوک، از `update_bot_endpoints` استفاده کنید (پشت صحنه `setWebhook`، نیازمند سرور HTTPS عمومی).
- برای مشاهده‌ی همه‌ی مدل‌ها و Enumها، به `idk_telegram/models.py` و `idk_telegram/enums.py` مراجعه کنید.
