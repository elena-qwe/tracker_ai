import asyncio
import os

from dotenv import load_dotenv
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)

load_dotenv()  # читает переменные из файла .env рядом с bot.py

BOT_TOKEN = os.environ["BOT_TOKEN"]      # токен от @BotFather
WEBAPP_URL = os.environ["WEBAPP_URL"]    # https-адрес вашего мини-аппа

dp = Dispatcher()


@dp.message(CommandStart())
async def start(message: Message):
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Открыть трекер", web_app=WebAppInfo(url=WEBAPP_URL))]
        ]
    )
    await message.answer("Привет! Жми кнопку, чтобы открыть трекер.", reply_markup=kb)


async def main():
    bot = Bot(BOT_TOKEN)
    # Кнопка меню рядом с полем ввода
    await bot.set_chat_menu_button(
        menu_button=MenuButtonWebApp(text="Трекер", web_app=WebAppInfo(url=WEBAPP_URL))
    )
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
