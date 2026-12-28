import asyncio
import json
import logging
import sqlite3
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder

# ================= НАСТРОЙКИ =================
BOT_TOKEN = "ВСТАВЬ_СЮДА_ТОКЕН_ОТ_BOTFATHER"
ADMIN_ID = 123456789  # Твой числовой Telegram ID
WEBAPP_URL = "https://gokueveryday2-beep.github.io/store-miniapp/"
API_PORT = 8080
# =============================================

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

conn = sqlite3.connect("shop.db")
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    price INTEGER NOT NULL,
    content TEXT NOT NULL,
    is_sold INTEGER DEFAULT 0
)
""")
conn.commit()

DEFAULT_CATEGORIES = ["Goski", "Gu Bank", "Bilki 1 k 1", "Другое"]

class AddProduct(StatesGroup):
    category = State()
    name = State()
    description = State()
    price = State()
    content = State()

class EditPrice(StatesGroup):
    item_id = State()
    new_price = State()

async def api_products(request: web.Request):
    cursor.execute(
        "SELECT id, category, name, description, price FROM products WHERE is_sold = 0 ORDER BY id DESC"
    )
    rows = cursor.fetchall()
    data = [
        {"id": r[0], "category": r[1], "name": r[2], "desc": r[3] or "", "price": r[4]}
        for r in rows
    ]
    return web.json_response(
        data,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, OPTIONS",
        },
    )

async def start_api():
    app = web.Application()
    app.router.add_get("/api/products", api_products)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", API_PORT)
    await site.start()
    logging.info(f"API запущен на порту {API_PORT}")

def main_menu_kb(user_id: int):
    kb = InlineKeyboardBuilder()
    kb.button(text="🛍 Открыть магазин", web_app=types.WebAppInfo(url=WEBAPP_URL))
    if user_id == ADMIN_ID:
        kb.button(text="⚙️ Админ-панель", callback_data="admin_panel")
    kb.adjust(1)
    return kb.as_markup()

def admin_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить товар", callback_data="admin_add")
    kb.button(text="✏️ Изменить цену / Удалить", callback_data="admin_manage")
    kb.button(text="🔙 Назад", callback_data="back_main")
    kb.adjust(1)
    return kb.as_markup()

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    await message.answer(
        f"👋 Привет, {message.from_user.first_name}!\n"
        "Нажми кнопку ниже, чтобы открыть каталог.",
        reply_markup=main_menu_kb(message.from_user.id),
    )

@dp.callback_query(F.data == "back_main")
async def back_main(call: types.CallbackQuery):
    await call.message.edit_text("Главное меню:", reply_markup=main_menu_kb(call.from_user.id))

@dp.message(F.web_app_data)
async def handle_webapp_order(message: types.Message):
    data = json.loads(message.web_app_data.data)
    item_ids = data.get("items", [])
    total = data.get("total", 0)
    await message.answer(
        f"🧾 Заказ принят! Позиций: {len(item_ids)}\nК оплате: <b>{total} ₽</b>",
        parse_mode="HTML",
    )
    await bot.send_message(
        ADMIN_ID,
        f"🔔 <b>Новый заказ из Mini App</b>\n"
        f"От: @{message.from_user.username} (<code>{message.from_user.id}</code>)\n"
        f"ID товаров: {item_ids}\nСумма: <b>{total} ₽</b>",
        parse_mode="HTML",
    )

@dp.callback_query(F.data == "admin_panel")
async def admin_panel(call: types.CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    await call.message.edit_text("⚙️ <b>Админ-панель</b>", parse_mode="HTML", reply_markup=admin_kb())

@dp.callback_query(F.data == "admin_manage")
async def admin_manage(call: types.CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    cursor.execute("SELECT id, category, name, price FROM products WHERE is_sold = 0 ORDER BY id DESC")
    items = cursor.fetchall()
    kb = InlineKeyboardBuilder()
    for item_id, cat, name, price in items:
        kb.button(text=f"✏️ {name} ({price} ₽)", callback_data=f"edit_price:{item_id}")
        kb.button(text="🗑", callback_data=f"del_item:{item_id}")
    kb.button(text="🔙 Назад", callback_data="admin_panel")
    kb.adjust(*([2] * len(items)), 1)
    text = "Выбери товар для изменения цены или удаления:" if items else "В базе пока нет товаров."
    await call.message.edit_text(text, reply_markup=kb.as_markup())

@dp.callback_query(F.data.startswith("del_item:"))
async def del_item(call: types.CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    item_id = int(call.data.split(":")[1])
    cursor.execute("DELETE FROM products WHERE id = ?", (item_id,))
    conn.commit()
    await call.answer("Товар удалён!")
    await admin_manage(call)

@dp.callback_query(F.data.startswith("edit_price:"))
async def edit_price_start(call: types.CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID:
        return
    item_id = int(call.data.split(":")[1])
    await state.update_data(item_id=item_id)
    await call.message.edit_text("Введи <b>новую цену</b> (только число, в рублях):", parse_mode="HTML")
    await state.set_state(EditPrice.new_price)

@dp.message(EditPrice.new_price)
async def edit_price_save(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Ошибка! Введи только число.")
        return
    data = await state.get_data()
    cursor.execute("UPDATE products SET price = ? WHERE id = ?", (int(message.text), data["item_id"]))
    conn.commit()
    await state.clear()
    await message.answer(f"✅ Цена обновлена на <b>{message.text} ₽</b>!", parse_mode="HTML", reply_markup=admin_kb())

@dp.callback_query(F.data == "admin_add")
async def admin_add_start(call: types.CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID:
        return
    kb = InlineKeyboardBuilder()
    for cat in DEFAULT_CATEGORIES:
        kb.button(text=cat, callback_data=f"set_cat:{cat}")
    kb.adjust(1)
    await call.message.edit_text("Выбери категорию:", reply_markup=kb.as_markup())
    await state.set_state(AddProduct.category)

@dp.callback_query(AddProduct.category, F.data.startswith("set_cat:"))
async def process_cat_btn(call: types.CallbackQuery, state: FSMContext):
    await state.update_data(category=call.data.split("set_cat:", 1)[1])
    await call.message.edit_text("Введи <b>название</b> товара:", parse_mode="HTML")
    await state.set_state(AddProduct.name)

@dp.message(AddProduct.name)
async def process_name(message: types.Message, state: FSMContext):
    await state.update_data(name=message.text.strip())
    await message.answer("Введи <b>описание</b> (или `-` чтобы пропустить):", parse_mode="HTML")
    await state.set_state(AddProduct.description)

@dp.message(AddProduct.description)
async def process_desc(message: types.Message, state: FSMContext):
    await state.update_data(description="" if message.text.strip() == "-" else message.text.strip())
    await message.answer("Введи <b>цену</b> (число, в рублях):", parse_mode="HTML")
    await state.set_state(AddProduct.price)

@dp.message(AddProduct.price)
async def process_price(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Введи только число!")
        return
    await state.update_data(price=int(message.text))
    await message.answer("Отправь <b>сам товар</b> (текст / ссылку для выдачи):", parse_mode="HTML")
    await state.set_state(AddProduct.content)

@dp.message(AddProduct.content)
async def process_content(message: types.Message, state: FSMContext):
    d = await state.get_data()
    cursor.execute(
        "INSERT INTO products (category, name, description, price, content) VALUES (?, ?, ?, ?, ?)",
        (d["category"], d["name"], d["description"], d["price"], message.text),
    )
    conn.commit()
    await state.clear()
    await message.answer(f"✅ Товар <b>{d['name']}</b> добавлен!", parse_mode="HTML", reply_markup=admin_kb())

async def main():
    await start_api()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
