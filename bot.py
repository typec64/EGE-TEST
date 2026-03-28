"""
Телеграм-бот для подготовки к ЕГЭ по русскому языку.
Функции:
- Загрузка заданий из банка ФИПИ (JSON)
- Блиц-режим: быстрые задания в чате
- Статистика по решённым заданиям
- Разбивка по номерам заданий (1–27)
"""

import json
import os
import random
import logging
from pathlib import Path
from datetime import datetime

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ConversationHandler, filters, ContextTypes
)

# ══════════════════════════════════════════════════════════════════════════════
# ▼▼▼  ВСТАВЬ СВОЙ ТОКЕН СЮДА (между кавычками)  ▼▼▼
# Токен получаешь у @BotFather в Telegram: напиши ему /newbot
# Он выдаст что-то вроде: 7123456789:AAH1234567890abcdefghijklmnop
# ══════════════════════════════════════════════════════════════════════════════

BOT_TOKEN = "ВСТАВЬ_СЮДА_СВОЙ_ТОКЕН"

# Пример (НЕ рабочий, просто для понимания формата):
# BOT_TOKEN = "7123456789:AAH1234567890abcdefghijklmnop"
#
# ══════════════════════════════════════════════════════════════════════════════
DATA_DIR = Path("data")
TASKS_FILE = DATA_DIR / "tasks.json"
STATS_FILE = DATA_DIR / "stats.json"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ─── Хранилище данных ────────────────────────────────────────────────────────

def ensure_data_dir():
    DATA_DIR.mkdir(exist_ok=True)
    if not TASKS_FILE.exists():
        TASKS_FILE.write_text("[]", encoding="utf-8")
    if not STATS_FILE.exists():
        STATS_FILE.write_text("{}", encoding="utf-8")


def load_tasks() -> list[dict]:
    return json.loads(TASKS_FILE.read_text(encoding="utf-8"))


def save_tasks(tasks: list[dict]):
    TASKS_FILE.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")


def load_stats() -> dict:
    return json.loads(STATS_FILE.read_text(encoding="utf-8"))


def save_stats(stats: dict):
    STATS_FILE.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")


def get_user_stats(user_id: int) -> dict:
    stats = load_stats()
    uid = str(user_id)
    if uid not in stats:
        stats[uid] = {
            "total": 0,
            "correct": 0,
            "by_task": {},  # {"1": {"total": 0, "correct": 0}, ...}
            "history": []   # последние 50 ответов
        }
        save_stats(stats)
    return stats[uid]


def update_user_stats(user_id: int, task_number: str, is_correct: bool):
    stats = load_stats()
    uid = str(user_id)
    if uid not in stats:
        stats[uid] = {"total": 0, "correct": 0, "by_task": {}, "history": []}

    s = stats[uid]
    s["total"] += 1
    if is_correct:
        s["correct"] += 1

    if task_number not in s["by_task"]:
        s["by_task"][task_number] = {"total": 0, "correct": 0}
    s["by_task"][task_number]["total"] += 1
    if is_correct:
        s["by_task"][task_number]["correct"] += 1

    s["history"].append({
        "task_number": task_number,
        "correct": is_correct,
        "date": datetime.now().isoformat()
    })
    s["history"] = s["history"][-50:]  # храним последние 50

    save_stats(stats)


# ─── Состояния для ConversationHandler ───────────────────────────────────────

(
    STATE_IDLE,
    STATE_UPLOAD_AWAITING,
    STATE_BLITZ_ANSWERING,
    STATE_BLITZ_PICK_TASK,
) = range(4)

# ─── Главное меню ────────────────────────────────────────────────────────────

MAIN_MENU_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🎯 Блиц", "📊 Статистика"],
        ["📥 Загрузить задания", "📋 Список заданий"],
        ["❓ Помощь"]
    ],
    resize_keyboard=True
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Привет! Я бот для подготовки к ЕГЭ по русскому языку.\n\n"
        "📥 *Загрузить задания* — добавь задания из банка ФИПИ\n"
        "🎯 *Блиц* — быстро решай задания в чате\n"
        "📊 *Статистика* — следи за прогрессом\n\n"
        "Начни с загрузки заданий или попробуй блиц!",
        parse_mode="Markdown",
        reply_markup=MAIN_MENU_KEYBOARD
    )
    return STATE_IDLE


# ─── Загрузка заданий ────────────────────────────────────────────────────────

async def upload_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📥 *Загрузка заданий*\n\n"
        "Отправь мне JSON-файл или JSON-текст с заданиями.\n\n"
        "Формат каждого задания:\n"
        "```json\n"
        "[\n"
        "  {\n"
        '    "number": "4",\n'
        '    "text": "В каком слове допущена ошибка в постановке ударения?\\n'
        '1) бАнты\\n2) начАть\\n3) тОрты\\n4) слИвовый",\n'
        '    "answer": "2",\n'
        '    "explanation": "Правильно: начАть → начАть (ударение на второй слог)",\n'
        '    "options": ["1", "2", "3", "4"],\n'
        '    "source": "ФИПИ 2025"\n'
        "  }\n"
        "]\n"
        "```\n\n"
        "Поле `options` — необязательное (для заданий с выбором ответа).\n"
        "Поле `explanation` — необязательное (разбор задания).\n\n"
        "Отправь /cancel для отмены.",
        parse_mode="Markdown"
    )
    return STATE_UPLOAD_AWAITING


async def upload_receive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Принимает JSON-файл или текст с заданиями."""
    text = None

    # Если прислали документ (файл)
    if update.message.document:
        file = await update.message.document.get_file()
        file_bytes = await file.download_as_bytearray()
        text = file_bytes.decode("utf-8")
    elif update.message.text:
        text = update.message.text

    if not text:
        await update.message.reply_text("❌ Не могу прочитать данные. Отправь JSON-текст или файл.")
        return STATE_UPLOAD_AWAITING

    try:
        new_tasks = json.loads(text)
        if isinstance(new_tasks, dict):
            new_tasks = [new_tasks]
        if not isinstance(new_tasks, list):
            raise ValueError("Ожидается массив заданий")
    except (json.JSONDecodeError, ValueError) as e:
        await update.message.reply_text(
            f"❌ Ошибка парсинга JSON:\n`{e}`\n\nПроверь формат и попробуй снова.",
            parse_mode="Markdown"
        )
        return STATE_UPLOAD_AWAITING

    # Валидация
    valid = []
    errors = []
    for i, task in enumerate(new_tasks):
        if not isinstance(task, dict):
            errors.append(f"#{i+1}: не объект")
            continue
        if "number" not in task or "text" not in task or "answer" not in task:
            errors.append(f"#{i+1}: отсутствует number/text/answer")
            continue
        valid.append({
            "number": str(task["number"]),
            "text": str(task["text"]),
            "answer": str(task["answer"]).strip(),
            "explanation": task.get("explanation", ""),
            "options": task.get("options", []),
            "source": task.get("source", ""),
            "id": f"{task['number']}_{len(load_tasks()) + len(valid) + 1}"
        })

    if not valid:
        await update.message.reply_text(
            "❌ Ни одного валидного задания.\n"
            f"Ошибки:\n" + "\n".join(errors)
        )
        return STATE_UPLOAD_AWAITING

    tasks = load_tasks()
    tasks.extend(valid)
    save_tasks(tasks)

    msg = f"✅ Загружено заданий: *{len(valid)}*\n"
    if errors:
        msg += f"⚠️ Пропущено с ошибками: {len(errors)}\n"

    # Сводка по номерам заданий
    numbers = {}
    for t in valid:
        numbers[t["number"]] = numbers.get(t["number"], 0) + 1
    summary = ", ".join(f"№{n}: {c}" for n, c in sorted(numbers.items(), key=lambda x: int(x[0]) if x[0].isdigit() else 99))
    msg += f"\n📋 По заданиям: {summary}\n"
    msg += f"\n📦 Всего в базе: *{len(tasks)}* заданий"

    await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=MAIN_MENU_KEYBOARD)
    return STATE_IDLE


# ─── Блиц-режим ─────────────────────────────────────────────────────────────

async def blitz_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tasks = load_tasks()
    if not tasks:
        await update.message.reply_text(
            "📭 В базе пока нет заданий.\n"
            "Сначала загрузи задания через «📥 Загрузить задания»."
        )
        return STATE_IDLE

    # Собрать уникальные номера заданий
    numbers = sorted(set(t["number"] for t in tasks), key=lambda x: int(x) if x.isdigit() else 99)

    buttons = []
    row = []
    for n in numbers:
        count = sum(1 for t in tasks if t["number"] == n)
        row.append(InlineKeyboardButton(f"№{n} ({count})", callback_data=f"blitz_task_{n}"))
        if len(row) == 4:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("🔀 Случайное", callback_data="blitz_task_random")])

    await update.message.reply_text(
        "🎯 *Блиц-режим*\n\nВыбери номер задания или нажми «Случайное»:",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(buttons)
    )
    return STATE_BLITZ_PICK_TASK


async def blitz_pick_task(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    data = query.data  # blitz_task_4 или blitz_task_random
    task_number = data.replace("blitz_task_", "")

    tasks = load_tasks()

    if task_number == "random":
        task = random.choice(tasks)
    else:
        filtered = [t for t in tasks if t["number"] == task_number]
        if not filtered:
            await query.edit_message_text("❌ Нет заданий с таким номером.")
            return STATE_IDLE
        task = random.choice(filtered)

    context.user_data["current_task"] = task

    # Формируем текст задания
    msg = f"📝 *Задание №{task['number']}*"
    if task.get("source"):
        msg += f" ({task['source']})"
    msg += f"\n\n{task['text']}"

    # Если есть опции — показываем кнопки
    if task.get("options"):
        buttons = []
        row = []
        for opt in task["options"]:
            row.append(InlineKeyboardButton(str(opt), callback_data=f"answer_{opt}"))
            if len(row) == 4:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
        buttons.append([InlineKeyboardButton("⏭ Пропустить", callback_data="answer_skip")])

        await query.edit_message_text(
            msg, parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(buttons)
        )
    else:
        msg += "\n\n✏️ Напиши ответ в чат (или /skip чтобы пропустить):"
        await query.edit_message_text(msg, parse_mode="Markdown")

    return STATE_BLITZ_ANSWERING


async def blitz_answer_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ответ через inline-кнопку."""
    query = update.callback_query
    await query.answer()

    task = context.user_data.get("current_task")
    if not task:
        await query.edit_message_text("❌ Задание не найдено. Начни блиц заново.")
        return STATE_IDLE

    user_answer = query.data.replace("answer_", "")

    if user_answer == "skip":
        msg = f"⏭ Пропущено.\n\n✅ Правильный ответ: *{task['answer']}*"
        if task.get("explanation"):
            msg += f"\n\n💡 {task['explanation']}"
        await query.edit_message_text(msg, parse_mode="Markdown")
        return await _blitz_next_prompt(query.message, context)

    is_correct = _check_answer(user_answer, task["answer"])
    update_user_stats(query.from_user.id, task["number"], is_correct)

    if is_correct:
        msg = "✅ *Правильно!*"
    else:
        msg = f"❌ *Неправильно.* Правильный ответ: *{task['answer']}*"

    if task.get("explanation"):
        msg += f"\n\n💡 {task['explanation']}"

    await query.edit_message_text(msg, parse_mode="Markdown")
    return await _blitz_next_prompt(query.message, context)


async def blitz_answer_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ответ текстом в чате."""
    task = context.user_data.get("current_task")
    if not task:
        await update.message.reply_text("❌ Задание не найдено. Начни блиц заново.")
        return STATE_IDLE

    user_answer = update.message.text.strip()

    is_correct = _check_answer(user_answer, task["answer"])
    update_user_stats(update.message.from_user.id, task["number"], is_correct)

    if is_correct:
        msg = "✅ *Правильно!*"
    else:
        msg = f"❌ *Неправильно.* Правильный ответ: *{task['answer']}*"

    if task.get("explanation"):
        msg += f"\n\n💡 {task['explanation']}"

    await update.message.reply_text(msg, parse_mode="Markdown")
    return await _blitz_next_prompt(update.message, context)


def _check_answer(user_answer: str, correct_answer: str) -> bool:
    """Гибкая проверка ответа: игнорирует регистр, пробелы, порядок цифр."""
    ua = user_answer.lower().strip().replace(" ", "")
    ca = correct_answer.lower().strip().replace(" ", "")

    if ua == ca:
        return True

    # Для ответов вида "24" и "42" — проверяем набор символов
    if set(ua) == set(ca) and ua.isdigit() and ca.isdigit() and len(ua) == len(ca):
        return True

    return False


async def _blitz_next_prompt(message, context: ContextTypes.DEFAULT_TYPE):
    """Предлагает следующее задание или выход."""
    buttons = [
        [
            InlineKeyboardButton("▶️ Ещё задание", callback_data="blitz_next"),
            InlineKeyboardButton("🔚 Закончить", callback_data="blitz_stop")
        ]
    ]
    await message.reply_text(
        "Продолжить?",
        reply_markup=InlineKeyboardMarkup(buttons)
    )
    return STATE_BLITZ_ANSWERING


async def blitz_next_or_stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "blitz_stop":
        await query.edit_message_text("👍 Отличная тренировка! Возвращайся в любое время.")
        return STATE_IDLE

    # blitz_next — даём задание из того же номера или случайное
    task = context.user_data.get("current_task")
    tasks = load_tasks()

    if task:
        filtered = [t for t in tasks if t["number"] == task["number"]]
        next_task = random.choice(filtered) if filtered else random.choice(tasks)
    else:
        next_task = random.choice(tasks)

    context.user_data["current_task"] = next_task

    msg = f"📝 *Задание №{next_task['number']}*"
    if next_task.get("source"):
        msg += f" ({next_task['source']})"
    msg += f"\n\n{next_task['text']}"

    if next_task.get("options"):
        buttons = []
        row = []
        for opt in next_task["options"]:
            row.append(InlineKeyboardButton(str(opt), callback_data=f"answer_{opt}"))
            if len(row) == 4:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
        buttons.append([InlineKeyboardButton("⏭ Пропустить", callback_data="answer_skip")])
        await query.edit_message_text(
            msg, parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(buttons)
        )
    else:
        msg += "\n\n✏️ Напиши ответ:"
        await query.edit_message_text(msg, parse_mode="Markdown")

    return STATE_BLITZ_ANSWERING


async def skip_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /skip — пропустить текущее задание."""
    task = context.user_data.get("current_task")
    if task:
        msg = f"⏭ Пропущено.\n✅ Правильный ответ: *{task['answer']}*"
        if task.get("explanation"):
            msg += f"\n\n💡 {task['explanation']}"
        await update.message.reply_text(msg, parse_mode="Markdown")
        return await _blitz_next_prompt(update.message, context)
    else:
        await update.message.reply_text("Нечего пропускать.")
        return STATE_IDLE


# ─── Статистика ──────────────────────────────────────────────────────────────

async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_stats = get_user_stats(update.message.from_user.id)

    if user_stats["total"] == 0:
        await update.message.reply_text(
            "📊 У тебя пока нет статистики.\nНачни решать задания в блиц-режиме!",
            reply_markup=MAIN_MENU_KEYBOARD
        )
        return STATE_IDLE

    total = user_stats["total"]
    correct = user_stats["correct"]
    pct = round(correct / total * 100) if total else 0

    msg = (
        f"📊 *Твоя статистика*\n\n"
        f"📝 Всего решено: *{total}*\n"
        f"✅ Правильных: *{correct}* ({pct}%)\n"
        f"❌ Ошибок: *{total - correct}*\n\n"
    )

    # По заданиям
    if user_stats["by_task"]:
        msg += "📋 *По номерам заданий:*\n"
        for num in sorted(user_stats["by_task"].keys(), key=lambda x: int(x) if x.isdigit() else 99):
            bt = user_stats["by_task"][num]
            bt_pct = round(bt["correct"] / bt["total"] * 100) if bt["total"] else 0
            bar = _progress_bar(bt_pct)
            msg += f"  №{num}: {bt['correct']}/{bt['total']} ({bt_pct}%) {bar}\n"

    # Последние ответы
    history = user_stats.get("history", [])[-10:]
    if history:
        msg += "\n📅 *Последние ответы:*\n"
        for h in reversed(history):
            icon = "✅" if h["correct"] else "❌"
            msg += f"  {icon} №{h['task_number']}\n"

    await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=MAIN_MENU_KEYBOARD)
    return STATE_IDLE


def _progress_bar(pct: int, length: int = 8) -> str:
    filled = round(pct / 100 * length)
    return "▓" * filled + "░" * (length - filled)


# ─── Список заданий ──────────────────────────────────────────────────────────

async def list_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tasks = load_tasks()
    if not tasks:
        await update.message.reply_text(
            "📭 База заданий пуста.\nЗагрузи задания через «📥 Загрузить задания».",
            reply_markup=MAIN_MENU_KEYBOARD
        )
        return STATE_IDLE

    numbers = {}
    for t in tasks:
        numbers[t["number"]] = numbers.get(t["number"], 0) + 1

    msg = f"📋 *В базе {len(tasks)} заданий:*\n\n"
    for num in sorted(numbers.keys(), key=lambda x: int(x) if x.isdigit() else 99):
        msg += f"  №{num} — {numbers[num]} шт.\n"

    msg += f"\nИспользуй «🎯 Блиц» для тренировки!"

    await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=MAIN_MENU_KEYBOARD)
    return STATE_IDLE


# ─── Помощь ──────────────────────────────────────────────────────────────────

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "❓ *Как пользоваться ботом*\n\n"
        "*1. Загрузи задания*\n"
        "Нажми «📥 Загрузить задания» и отправь JSON-файл или текст.\n\n"
        "*2. Формат заданий (JSON)*\n"
        "```json\n"
        "[\n"
        "  {\n"
        '    "number": "4",\n'
        '    "text": "Текст задания...",\n'
        '    "answer": "2",\n'
        '    "options": ["1","2","3","4"],\n'
        '    "explanation": "Разбор...",\n'
        '    "source": "ФИПИ 2025"\n'
        "  }\n"
        "]\n"
        "```\n\n"
        "*3. Блиц-режим*\n"
        "Нажми «🎯 Блиц», выбери номер задания → решай.\n"
        "Ответы проверяются автоматически.\n\n"
        "*4. Статистика*\n"
        "Нажми «📊 Статистика» — увидишь свой прогресс.\n\n"
        "*Команды:*\n"
        "/start — главное меню\n"
        "/skip — пропустить задание\n"
        "/cancel — отменить действие\n"
        "/reset — сбросить статистику",
        parse_mode="Markdown",
        reply_markup=MAIN_MENU_KEYBOARD
    )
    return STATE_IDLE


# ─── Сброс статистики ────────────────────────────────────────────────────────

async def reset_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    buttons = [
        [
            InlineKeyboardButton("✅ Да, сбросить", callback_data="reset_confirm"),
            InlineKeyboardButton("❌ Отмена", callback_data="reset_cancel")
        ]
    ]
    await update.message.reply_text(
        "⚠️ Ты уверен? Вся статистика будет удалена.",
        reply_markup=InlineKeyboardMarkup(buttons)
    )
    return STATE_IDLE


async def reset_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "reset_confirm":
        stats = load_stats()
        uid = str(query.from_user.id)
        if uid in stats:
            del stats[uid]
            save_stats(stats)
        await query.edit_message_text("🗑 Статистика сброшена.")
    else:
        await query.edit_message_text("👌 Отменено.")

    return STATE_IDLE


# ─── Отмена ──────────────────────────────────────────────────────────────────

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("↩️ Отменено.", reply_markup=MAIN_MENU_KEYBOARD)
    return STATE_IDLE


# ─── Запуск ──────────────────────────────────────────────────────────────────

def main():
    ensure_data_dir()

    app = Application.builder().token(BOT_TOKEN).build()

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            MessageHandler(filters.Regex("^🎯 Блиц$"), blitz_start),
            MessageHandler(filters.Regex("^📥 Загрузить задания$"), upload_start),
            MessageHandler(filters.Regex("^📊 Статистика$"), stats_command),
            MessageHandler(filters.Regex("^📋 Список заданий$"), list_tasks),
            MessageHandler(filters.Regex("^❓ Помощь$"), help_command),
            CommandHandler("help", help_command),
        ],
        states={
            STATE_IDLE: [
                MessageHandler(filters.Regex("^🎯 Блиц$"), blitz_start),
                MessageHandler(filters.Regex("^📥 Загрузить задания$"), upload_start),
                MessageHandler(filters.Regex("^📊 Статистика$"), stats_command),
                MessageHandler(filters.Regex("^📋 Список заданий$"), list_tasks),
                MessageHandler(filters.Regex("^❓ Помощь$"), help_command),
                CallbackQueryHandler(reset_confirm, pattern="^reset_"),
            ],
            STATE_UPLOAD_AWAITING: [
                MessageHandler(filters.Document.ALL, upload_receive),
                MessageHandler(filters.TEXT & ~filters.COMMAND, upload_receive),
                CommandHandler("cancel", cancel),
            ],
            STATE_BLITZ_PICK_TASK: [
                CallbackQueryHandler(blitz_pick_task, pattern="^blitz_task_"),
            ],
            STATE_BLITZ_ANSWERING: [
                CallbackQueryHandler(blitz_answer_button, pattern="^answer_"),
                CallbackQueryHandler(blitz_next_or_stop, pattern="^blitz_(next|stop)$"),
                CommandHandler("skip", skip_command),
                MessageHandler(filters.TEXT & ~filters.COMMAND, blitz_answer_text),
            ],
        },
        fallbacks=[
            CommandHandler("start", start),
            CommandHandler("cancel", cancel),
            CommandHandler("reset", reset_stats),
        ],
        allow_reentry=True,
    )

    app.add_handler(conv)

    logger.info("🚀 Бот запущен!")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
