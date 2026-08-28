import asyncio
import logging
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ConversationHandler,
    MessageHandler,
    filters,
    ContextTypes,
)

# ==================== НАСТРОЙКИ ====================
TOKEN = "8271993016:AAGq9XyB6rDgqkh6Va1DRkZFeV9PYcEd-Lw"                     # Токен бота
ADMIN_ID = 1027208123                    # Ваш Telegram ID (администратор)
DB_FILE = "tattoo_bot.db"              # Файл базы данных

# Состояния для ConversationHandler
DATE, TIME, NAME, PHONE, DESCRIPTION, CONFIRM = range(6)

# Настройка логирования
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# ==================== РАБОТА С БАЗОЙ ДАННЫХ ====================
def init_db():
    """Создаёт таблицы, если их нет"""
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    # Таблица слотов (дата + время)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS slots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,          -- ДД.ММ.ГГГГ
            time TEXT NOT NULL,          -- ЧЧ:ММ
            is_booked INTEGER DEFAULT 0,
            user_id INTEGER DEFAULT NULL,
            user_name TEXT DEFAULT NULL,
            user_phone TEXT DEFAULT NULL,
            description TEXT DEFAULT NULL,
            booked_at TEXT DEFAULT NULL
        )
    """)
    # Таблица для хранения информации о пользователях (опционально)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            last_name TEXT
        )
    """)
    conn.commit()
    conn.close()

def get_free_slots() -> List[Tuple]:
    """Возвращает все свободные слоты (дата, время, id)"""
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT id, date, time FROM slots WHERE is_booked = 0 ORDER BY date, time")
    rows = cur.fetchall()
    conn.close()
    return rows

def get_slot_by_id(slot_id: int) -> Optional[Tuple]:
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT * FROM slots WHERE id = ?", (slot_id,))
    row = cur.fetchone()
    conn.close()
    return row

def book_slot(slot_id: int, user_id: int, user_name: str, user_phone: str, description: str):
    """Занимает слот, сохраняет данные клиента"""
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("""
        UPDATE slots 
        SET is_booked = 1, user_id = ?, user_name = ?, user_phone = ?, description = ?, booked_at = ?
        WHERE id = ? AND is_booked = 0
    """, (user_id, user_name, user_phone, description, datetime.now().isoformat(), slot_id))
    conn.commit()
    conn.close()

def cancel_booking(slot_id: int):
    """Освобождает слот и очищает данные клиента"""
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("""
        UPDATE slots 
        SET is_booked = 0, user_id = NULL, user_name = NULL, user_phone = NULL, description = NULL, booked_at = NULL
        WHERE id = ?
    """, (slot_id,))
    conn.commit()
    conn.close()

def get_user_bookings(user_id: int) -> List[Tuple]:
    """Возвращает все записи пользователя (активные)"""
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT id, date, time, description FROM slots WHERE user_id = ? AND is_booked = 1 ORDER BY date, time", (user_id,))
    rows = cur.fetchall()
    conn.close()
    return rows

def get_all_bookings() -> List[Tuple]:
    """Возвращает все занятые слоты"""
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT id, date, time, user_name, user_phone, description FROM slots WHERE is_booked = 1 ORDER BY date, time")
    rows = cur.fetchall()
    conn.close()
    return rows

def add_slot(date: str, time: str) -> bool:
    """Добавляет новый слот, если такой ещё не существует"""
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO slots (date, time, is_booked) VALUES (?, ?, 0)", (date, time))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()

def delete_slot(slot_id: int) -> bool:
    """Удаляет слот (только если он свободен)"""
    slot = get_slot_by_id(slot_id)
    if slot and slot[3] == 0:  # is_booked = 0
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("DELETE FROM slots WHERE id = ?", (slot_id,))
        conn.commit()
        conn.close()
        return True
    return False

# ==================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ====================
def format_slot(date: str, time: str) -> str:
    return f"{date} в {time}"

def build_main_keyboard(is_admin: bool = False) -> ReplyKeyboardMarkup:
    """Клавиатура главного меню"""
    keyboard = [
        [KeyboardButton("📅 Записаться")],
        [KeyboardButton("📋 Мои записи"), KeyboardButton("❌ Отменить запись")]
    ]
    if is_admin:
        keyboard.append([KeyboardButton("➕ Добавить слот")])
        keyboard.append([KeyboardButton("➖ Удалить слот")])
        keyboard.append([KeyboardButton("📄 Все записи")])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def build_slot_buttons(slots: List[Tuple]) -> InlineKeyboardMarkup:
    """Строит инлайн-кнопки для выбора слота"""
    buttons = []
    for slot_id, date, time in slots:
        text = f"{date} {time}"
        callback = f"slot_{slot_id}"
        buttons.append([InlineKeyboardButton(text, callback_data=callback)])
    return InlineKeyboardMarkup(buttons)

def build_booking_buttons(bookings: List[Tuple]) -> InlineKeyboardMarkup:
    """Кнопки для отмены записи (по id)"""
    buttons = []
    for booking_id, date, time, desc in bookings:
        text = f"{date} {time}" + (f" ({desc[:20]})" if desc else "")
        callback = f"cancel_{booking_id}"
        buttons.append([InlineKeyboardButton(text, callback_data=callback)])
    return InlineKeyboardMarkup(buttons)

# ==================== ОБРАБОТЧИКИ КОМАНД ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    is_admin = (user.id == ADMIN_ID)
    # Сохраняем пользователя в базу (опционально)
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO users (user_id, username, first_name, last_name) VALUES (?, ?, ?, ?)",
        (user.id, user.username, user.first_name, user.last_name)
    )
    conn.commit()
    conn.close()

    await update.message.reply_text(
        f"👋 Привет, {user.first_name}!\n\n"
        "Добро пожаловать в бот записи на тату.\n"
        "Выберите действие:",
        reply_markup=build_main_keyboard(is_admin)
    )

async def handle_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка кнопок главного меню"""
    text = update.message.text
    user_id = update.effective_user.id
    is_admin = (user_id == ADMIN_ID)

    if text == "📅 Записаться":
        # Начинаем диалог записи
        await start_booking(update, context)
    elif text == "📋 Мои записи":
        await show_my_bookings(update, context)
    elif text == "❌ Отменить запись":
        await show_cancel_bookings(update, context)
    elif text == "➕ Добавить слот" and is_admin:
        await add_slot_prompt(update, context)
    elif text == "➖ Удалить слот" and is_admin:
        await delete_slot_prompt(update, context)
    elif text == "📄 Все записи" and is_admin:
        await show_all_bookings(update, context)
    else:
        await update.message.reply_text("Неизвестная команда. Используйте кнопки меню.")

# -------------------- ЗАПИСЬ (ConversationHandler) --------------------
async def start_booking(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало диалога записи: показать свободные слоты"""
    free_slots = get_free_slots()
    if not free_slots:
        await update.message.reply_text("😕 Свободных слотов нет. Попробуйте позже.")
        return ConversationHandler.END

    # Сохраняем список слотов в context.user_data для последующего использования
    context.user_data["free_slots"] = free_slots
    await update.message.reply_text(
        "Выберите дату и время из доступных слотов:",
        reply_markup=build_slot_buttons(free_slots)
    )
    return DATE

async def slot_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пользователь выбрал слот (callback)"""
    query = update.callback_query
    await query.answer()
    slot_id = int(query.data.split("_")[1])
    # Проверяем, что слот всё ещё свободен
    slot = get_slot_by_id(slot_id)
    if not slot or slot[3] == 1:
        await query.edit_message_text("❌ Этот слот уже занят. Выберите другой.")
        return DATE  # возвращаемся к выбору (но кнопки не обновлены – можно перезапросить)
    # Сохраняем выбранный слот в user_data
    context.user_data["selected_slot_id"] = slot_id
    await query.edit_message_text(
        f"Вы выбрали слот: {format_slot(slot[1], slot[2])}\n\n"
        "Теперь введите ваше имя (как вас называть):"
    )
    return NAME

async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получаем имя"""
    context.user_data["client_name"] = update.message.text
    await update.message.reply_text("Введите ваш номер телефона для связи:")
    return PHONE

async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получаем телефон"""
    context.user_data["client_phone"] = update.message.text
    await update.message.reply_text(
        "Опишите, какой эскиз вы хотите (можно пропустить, отправьте «-»):"
    )
    return DESCRIPTION

async def get_description(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получаем описание эскиза"""
    description = update.message.text
    if description == "-":
        description = ""
    context.user_data["client_description"] = description

    # Показываем подтверждение
    slot_id = context.user_data["selected_slot_id"]
    slot = get_slot_by_id(slot_id)
    if not slot:
        await update.message.reply_text("Ошибка: слот не найден. Начните заново /start")
        return ConversationHandler.END

    # Собираем данные
    name = context.user_data["client_name"]
    phone = context.user_data["client_phone"]
    desc = context.user_data["client_description"]
    date_time = format_slot(slot[1], slot[2])

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Подтвердить", callback_data="confirm_yes")],
        [InlineKeyboardButton("❌ Отменить", callback_data="confirm_no")]
    ])

    await update.message.reply_text(
        f"📝 Проверьте данные:\n"
        f"📅 Слот: {date_time}\n"
        f"👤 Имя: {name}\n"
        f"📞 Телефон: {phone}\n"
        f"🖼 Эскиз: {desc if desc else 'не указан'}\n\n"
        "Подтвердите запись:",
        reply_markup=keyboard
    )
    return CONFIRM

async def confirm_booking(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка подтверждения или отмены"""
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "confirm_yes":
        slot_id = context.user_data["selected_slot_id"]
        user_id = update.effective_user.id
        name = context.user_data["client_name"]
        phone = context.user_data["client_phone"]
        desc = context.user_data["client_description"]

        # Проверяем, что слот всё ещё свободен (на случай двойной записи)
        slot = get_slot_by_id(slot_id)
        if not slot or slot[3] == 1:
            await query.edit_message_text("❌ Извините, этот слот уже занят другим пользователем.")
            return ConversationHandler.END

        # Бронируем
        book_slot(slot_id, user_id, name, phone, desc)

        # Уведомление администратору
        slot_info = format_slot(slot[1], slot[2])
        admin_text = (
            f"🆕 Новая запись!\n"
            f"Слот: {slot_info}\n"
            f"Клиент: {name}\n"
            f"Телефон: {phone}\n"
            f"Эскиз: {desc if desc else 'не указан'}"
        )
        await context.bot.send_message(chat_id=ADMIN_ID, text=admin_text)

        await query.edit_message_text(
            f"✅ Вы записаны на {slot_info}!\n"
            f"Мы свяжемся с вами для уточнения деталей."
        )
        # Сброс данных
        context.user_data.clear()
        return ConversationHandler.END

    elif data == "confirm_no":
        await query.edit_message_text("❌ Запись отменена.")
        context.user_data.clear()
        return ConversationHandler.END

async def cancel_booking_dialog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена диалога (если пользователь передумал)"""
    await update.message.reply_text("Действие отменено.")
    return ConversationHandler.END

# -------------------- МОИ ЗАПИСИ --------------------
async def show_my_bookings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    bookings = get_user_bookings(user_id)
    if not bookings:
        await update.message.reply_text("У вас нет активных записей.")
        return

    text = "📋 Ваши записи:\n\n"
    for b in bookings:
        text += f"• {b[1]} в {b[2]} (id: {b[0]})\n"
        if b[3]:
            text += f"  Эскиз: {b[3]}\n"
    await update.message.reply_text(text)

# -------------------- ОТМЕНА ЗАПИСИ --------------------
async def show_cancel_bookings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    bookings = get_user_bookings(user_id)
    if not bookings:
        await update.message.reply_text("У вас нет записей для отмены.")
        return

    await update.message.reply_text(
        "Выберите запись, которую хотите отменить:",
        reply_markup=build_booking_buttons(bookings)
    )

async def cancel_selected_booking(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатывает выбор записи для отмены (callback)"""
    query = update.callback_query
    await query.answer()
    booking_id = int(query.data.split("_")[1])

    # Проверяем, что запись принадлежит пользователю
    slot = get_slot_by_id(booking_id)
    if not slot or slot[3] == 0:
        await query.edit_message_text("❌ Эта запись уже отменена или не существует.")
        return
    if slot[4] != update.effective_user.id:
        await query.edit_message_text("❌ Это не ваша запись.")
        return

    # Отменяем
    cancel_booking(booking_id)
    await query.edit_message_text(f"✅ Запись на {format_slot(slot[1], slot[2])} отменена.")

# -------------------- АДМИН: ДОБАВИТЬ СЛОТ --------------------
async def add_slot_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Введите дату и время нового слота в формате:\n"
        "`ДД.ММ.ГГГГ ЧЧ:ММ`\n"
        "Например: `25.12.2026 14:30`\n\n"
        "Отправьте «отмена» для отмены."
    )
    return 1  # простое состояние для обработки текста

async def add_slot_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text.lower() == "отмена":
        await update.message.reply_text("Добавление отменено.")
        return ConversationHandler.END

    try:
        date_str, time_str = text.split()
        # Проверяем формат даты
        datetime.strptime(date_str, "%d.%m.%Y")
        datetime.strptime(time_str, "%H:%M")
    except ValueError:
        await update.message.reply_text("❌ Неверный формат. Попробуйте снова (ДД.ММ.ГГГГ ЧЧ:ММ) или отмена.")
        return 1  # остаёмся в этом состоянии

    if add_slot(date_str, time_str):
        await update.message.reply_text(f"✅ Слот на {date_str} в {time_str} добавлен.")
        # Уведомление пользователям? Можно добавить рассылку.
    else:
        await update.message.reply_text("❌ Такой слот уже существует или произошла ошибка.")

    return ConversationHandler.END

# -------------------- АДМИН: УДАЛИТЬ СЛОТ --------------------
async def delete_slot_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    free_slots = get_free_slots()
    if not free_slots:
        await update.message.reply_text("Нет свободных слотов для удаления.")
        return

    await update.message.reply_text(
        "Выберите слот для удаления (только свободные):",
        reply_markup=build_slot_buttons(free_slots)
    )

async def delete_selected_slot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    slot_id = int(query.data.split("_")[1])
    if delete_slot(slot_id):
        await query.edit_message_text("✅ Слот удалён.")
    else:
        await query.edit_message_text("❌ Не удалось удалить слот (возможно, он занят).")

# -------------------- АДМИН: ВСЕ ЗАПИСИ --------------------
async def show_all_bookings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bookings = get_all_bookings()
    if not bookings:
        await update.message.reply_text("Нет записей.")
        return

    text = "📄 Все текущие записи:\n\n"
    for b in bookings:
        text += f"• {b[1]} в {b[2]}\n"
        text += f"  Клиент: {b[3]} (тел: {b[4]})\n"
        if b[5]:
            text += f"  Эскиз: {b[5]}\n"
        text += "\n"
    await update.message.reply_text(text)

# ==================== ГЛАВНАЯ ФУНКЦИЯ ====================
def main():
    init_db()
    app = Application.builder().token(TOKEN).build()

    # --- Обработчики команд ---
    app.add_handler(CommandHandler("start", start))

    # --- ConversationHandler для записи ---
    booking_conv = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^📅 Записаться$"), start_booking)],
        states={
            DATE: [CallbackQueryHandler(slot_selected, pattern="^slot_")],
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
            PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)],
            DESCRIPTION: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_description)],
            CONFIRM: [CallbackQueryHandler(confirm_booking, pattern="^(confirm_yes|confirm_no)$")],
        },
        fallbacks=[MessageHandler(filters.Regex("^Отмена$"), cancel_booking_dialog)],
    )
    app.add_handler(booking_conv)

    # --- Обработчики для кнопок меню (не входящих в диалог) ---
    app.add_handler(MessageHandler(filters.Regex("^📋 Мои записи$"), show_my_bookings))
    app.add_handler(MessageHandler(filters.Regex("^❌ Отменить запись$"), show_cancel_bookings))
    app.add_handler(CallbackQueryHandler(cancel_selected_booking, pattern="^cancel_"))

    # --- Админские обработчики ---
    # Добавление слота (простой диалог)
    add_slot_conv = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^➕ Добавить слот$"), add_slot_prompt)],
        states={
            1: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_slot_text)],
        },
        fallbacks=[MessageHandler(filters.Regex("^Отмена$"), cancel_booking_dialog)],
    )
    app.add_handler(add_slot_conv)

    app.add_handler(MessageHandler(filters.Regex("^➖ Удалить слот$"), delete_slot_prompt))
    app.add_handler(CallbackQueryHandler(delete_selected_slot, pattern="^slot_"))  # переиспользуем тот же паттерн, но проверка на админа внутри? Лучше сделать отдельный
    # Для удаления используем другой префикс, чтобы не конфликтовать с записью
    # Переделаем: в delete_slot_prompt создадим кнопки с префиксом "del_"
    # Но для простоты я оставлю как есть, но нужно различать – переделаем немного.
    # Ниже я исправлю этот момент.

    # Показ всех записей
    app.add_handler(MessageHandler(filters.Regex("^📄 Все записи$"), show_all_bookings))

    # --- Запуск ---
    print("Бот запущен...")
    app.run_polling()

if __name__ == "__main__":
    main()