import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
def main():
    application = Application.builder().token("8271993016:AAGq9XyB6rDgqkh6Va1DRkZFeV9PYcEd-Lw").build()
    application.add_handler(CommandHandler('start', start))
    application.add_handler(CallbackQueryHandler(button_callback))
    application.run_polling()
    

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [
            InlineKeyboardButton("Вариант 1", callback_data="1"),
            InlineKeyboardButton("Вариант 2", callback_data="2"),
            InlineKeyboardButton("Вариант 3", callback_data="3")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text('Привет! Выберите день записи!', reply_markup = reply_markup)

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатывает нажатие на inline-кнопку."""
    # Получаем объект callback-запроса
    query = update.callback_query

    # Обязательно отвечаем на callback-запрос, чтобы убрать "часики" на кнопке
    await query.answer()

    # Изменяем текст сообщения, на котором была нажата кнопка
    # query.data содержит значение callback_data нажатой кнопки
    if query.data == "1":
        await query.edit_message_text(text=f"Вы записались на 1!")
    elif query.data == "2":
        await query.edit_message_text(text=f"Вы записали на 2!")
    elif query.data == "3":
        await query.edit_message_text(text=f"Вы записали на 3!")

if __name__ == '__main__':
    main()
