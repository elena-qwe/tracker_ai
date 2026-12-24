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
            [InlineKeyboardButton(text="Составить меню", web_app=WebAppInfo(url=WEBAPP_URL))]
        ]
    )
    await message.answer(
        "Привет! Я помогу тратить меньше на продукты, экономить время "
        "и готовить разнообразные ужины.\n\n"
        "Как это работает 🍿\n\n"
        "~ вы выбираете, сколько ужинов хотите приготовить на неделе\n"
        "~ указываете, на сколько человек\n"
        "~ бот предлагает подборку блюд и рецепты к ним "
        "(при желании их можно заменить)\n"
        "~ после этого вы получаете готовый список продуктов для покупки",
        reply_markup=kb,
    )


async def main():
    bot = Bot(BOT_TOKEN)
    # Кнопка меню рядом с полем ввода
    await bot.set_chat_menu_button(
        menu_button=MenuButtonWebApp(text="Меню", web_app=WebAppInfo(url=WEBAPP_URL))
    )
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
