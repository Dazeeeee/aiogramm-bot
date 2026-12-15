import asyncio
import os
import sqlite3
from datetime import datetime, timedelta
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB = "studybot.db"
DATE_FORMAT = "%d.%m.%Y %H:%M"

dp = Dispatcher()
menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📅 Расписание"), KeyboardButton(text="📝 Мои задания")],
        [KeyboardButton(text="➕ Добавить задание"), KeyboardButton(text="❓ Помощь")]
    ],
    resize_keyboard=True
)

class TaskForm(StatesGroup):
    title = State()
    deadline = State()

def connect():
    return sqlite3.connect(DB)

def init_db():
    with connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT)""")
        con.execute("""CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            title TEXT NOT NULL, deadline TEXT NOT NULL,
            done INTEGER DEFAULT 0, reminder_sent INTEGER DEFAULT 0)""")
        con.execute("""CREATE TABLE IF NOT EXISTS lessons(
            id INTEGER PRIMARY KEY AUTOINCREMENT, lesson_time TEXT NOT NULL,
            subject TEXT NOT NULL, room TEXT NOT NULL, created_by INTEGER NOT NULL)""")

def parse_dt(s):
    return datetime.strptime(s.strip(), DATE_FORMAT)

def is_admin(uid):
    return ADMIN_ID != 0 and uid == ADMIN_ID

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    u = message.from_user
    with connect() as con:
        con.execute("""INSERT INTO users VALUES(?,?,?)
            ON CONFLICT(user_id) DO UPDATE SET
            username=excluded.username, first_name=excluded.first_name""",
            (u.id, u.username, u.first_name))
    await message.answer(
        f"Привет, {u.first_name}! 👋\nЯ StudyBot — помощник для организации учёбы.\n\n"
        "Здесь можно смотреть расписание, добавлять задания и следить за сроками.",
        reply_markup=menu
    )

@dp.message(Command("help"))
@dp.message(F.text == "❓ Помощь")
async def help_cmd(message: Message):
    await message.answer(
        "📚 STUDYBOT — команды\n"
        "/start — главное меню\n"
        "/schedule — расписание на сегодня\n"
        "/schedule 08.12.2026 — расписание на дату\n"
        "/addtask — добавить задание\n"
        "/tasks — мои задания\n"
        "/done ID — отметить выполненным\n"
        "/deletetask ID — удалить задание\n"
        "/myid — узнать Telegram ID\n\n"
        "Команды администратора:\n"
        "/addlesson ДД.ММ.ГГГГ ЧЧ:ММ Предмет Аудитория\n"
        "/dellesson ID"
    )

@dp.message(Command("myid"))
async def myid(message: Message):
    await message.answer(f"Твой Telegram ID: {message.from_user.id}")

async def send_schedule(message: Message, date_arg=None):
    try:
        day = datetime.strptime(date_arg, "%d.%m.%Y").date() if date_arg else datetime.now().date()
    except ValueError:
        await message.answer("Дата должна быть в формате ДД.ММ.ГГГГ.")
        return
    start = datetime.combine(day, datetime.min.time()).isoformat(sep=" ")
    end = datetime.combine(day + timedelta(days=1), datetime.min.time()).isoformat(sep=" ")
    with connect() as con:
        rows = con.execute(
            "SELECT id, lesson_time, subject, room FROM lessons "
            "WHERE lesson_time >= ? AND lesson_time < ? ORDER BY lesson_time",
            (start, end)).fetchall()
    if not rows:
        await message.answer(f"📅 На {day:%d.%m.%Y} занятий в базе пока нет.")
        return
    result = [f"📅 РАСПИСАНИЕ НА {day:%d.%m.%Y}\n"]
    for lid, when, subject, room in rows:
        result.append(f"{datetime.fromisoformat(when):%H:%M} — {subject}\nАудитория: {room} (ID: {lid})")
    await message.answer("\n\n".join(result))

@dp.message(Command("schedule"))
async def schedule_cmd(message: Message):
    parts = (message.text or "").split(maxsplit=1)
    await send_schedule(message, parts[1] if len(parts) > 1 else None)

@dp.message(F.text == "📅 Расписание")
async def schedule_button(message: Message):
    await send_schedule(message)

async def send_tasks(message: Message):
    with connect() as con:
        rows = con.execute(
            "SELECT id,title,deadline,done FROM tasks WHERE user_id=? ORDER BY deadline",
            (message.from_user.id,)).fetchall()
    if not rows:
        await message.answer("У тебя пока нет заданий. Нажми «➕ Добавить задание».")
        return
    out = ["📝 ТВОИ ЗАДАНИЯ\n"]
    for tid, title, deadline, done in rows:
        out.append(f"#{tid} — {title}\nСрок: {datetime.fromisoformat(deadline):%d.%m.%Y %H:%M}\n"
                   f"Статус: {'✅ Выполнено' if done else '⏳ В процессе'}")
    out.append("Отметить выполненным: /done ID\nУдалить: /deletetask ID")
    await message.answer("\n\n".join(out))

@dp.message(Command("tasks"))
@dp.message(F.text == "📝 Мои задания")
async def tasks_cmd(message: Message):
    await send_tasks(message)

@dp.message(Command("addtask"))
@dp.message(F.text == "➕ Добавить задание")
async def addtask(message: Message, state: FSMContext):
    await state.set_state(TaskForm.title)
    await message.answer("Напиши название задания:")

@dp.message(TaskForm.title)
async def task_title(message: Message, state: FSMContext):
    title = (message.text or "").strip()
    if not title or len(title) > 200:
        await message.answer("Название должно быть от 1 до 200 символов. Попробуй ещё раз.")
        return
    await state.update_data(title=title)
    await state.set_state(TaskForm.deadline)
    await message.answer("Укажи срок: ДД.ММ.ГГГГ ЧЧ:ММ\nНапример: 10.12.2026 18:00")

@dp.message(TaskForm.deadline)
async def task_deadline(message: Message, state: FSMContext):
    try:
        deadline = parse_dt(message.text or "")
    except ValueError:
        await message.answer("Неверный формат. Пример: 10.12.2026 18:00")
        return
    if deadline < datetime.now():
        await message.answer("Этот срок уже прошёл. Введи будущую дату.")
        return
    data = await state.get_data()
    with connect() as con: 
        cur = con.execute("INSERT INTO tasks(user_id,title,deadline) VALUES(?,?,?)",
                          (message.from_user.id, data["title"], deadline.isoformat(sep=" ")))
        task_id = cur.lastrowid
    await state.clear()
    await message.answer(
        f"✅ Задание добавлено!\nID: {task_id}\nНазвание: {data['title']}\n"
        f"Срок: {deadline:%d.%m.%Y %H:%M}\nНапоминание придёт за 24 часа до срока.",
        reply_markup=menu)

@dp.message(Command("done"))
async def done(message: Message):
    p = (message.text or "").split()
    if len(p) != 2 or not p[1].isdigit():
        await message.answer("Формат: /done ID")
        return
    with connect() as con:
        cur = con.execute("UPDATE tasks SET done=1 WHERE id=? AND user_id=?",
                          (int(p[1]), message.from_user.id))
    await message.answer("✅ Готово!" if cur.rowcount else "Задание не найдено.")

@dp.message(Command("deletetask"))
async def delete_task(message: Message):
    p = (message.text or "").split()
    if len(p) != 2 or not p[1].isdigit():
        await message.answer("Формат: /deletetask ID")
        return
    with connect() as con:
        cur = con.execute("DELETE FROM tasks WHERE id=? AND user_id=?",
                          (int(p[1]), message.from_user.id))
    await message.answer("🗑 Задание удалено." if cur.rowcount else "Задание не найдено.")

@dp.message(Command("addlesson"))
async def add_lesson(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Команда доступна только администратору.")
        return
    p = (message.text or "").split(maxsplit=3)
    if len(p) != 4:
        await message.answer("Пример:\n/addlesson 08.12.2026 09:00 Математика 204")
        return
    try:
        when = parse_dt(p[1] + " " + p[2])
    except ValueError:
        await message.answer("Неверная дата/время. Пример: 08.12.2026 09:00")
        return
    subject_room = p[3].rsplit(maxsplit=1)
    if len(subject_room) != 2:
        await message.answer("В конце укажи аудиторию. Например: Математика 204")
        return
    subject, room = subject_room
    with connect() as con:
        cur = con.execute("INSERT INTO lessons(lesson_time,subject,room,created_by) VALUES(?,?,?,?)",
                          (when.isoformat(sep=" "), subject, room, message.from_user.id))
    await message.answer(f"✅ Добавлено: {when:%d.%m.%Y %H:%M} — {subject}, ауд. {room}. ID: {cur.lastrowid}")

@dp.message(Command("dellesson"))
async def delete_lesson(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Команда доступна только администратору.")
        return
    p = (message.text or "").split()
    if len(p) != 2 or not p[1].isdigit():
        await message.answer("Формат: /dellesson ID")
        return
    with connect() as con:
        cur = con.execute("DELETE FROM lessons WHERE id=?", (int(p[1]),))
    await message.answer("🗑 Занятие удалено." if cur.rowcount else "Занятие не найдено.")

async def reminders(bot: Bot):
    while True:
        now = datetime.now()
        limit = (now + timedelta(hours=24)).isoformat(sep=" ")
        with connect() as con:
            rows = con.execute(
                "SELECT id,user_id,title,deadline FROM tasks "
                "WHERE done=0 AND reminder_sent=0 AND deadline<=? ORDER BY deadline",
                (limit,)).fetchall()
            for tid, uid, title, deadline_text in rows:
                con.execute("UPDATE tasks SET reminder_sent=1 WHERE id=?", (tid,))
                try:
                    deadline = datetime.fromisoformat(deadline_text)
                    note = "Срок уже прошёл." if deadline < now else "До срока осталось не больше 24 часов."
                    await bot.send_message(uid, f"🔔 Напоминание о задании #{tid}\n{title}\n"
                                                f"Срок: {deadline:%d.%m.%Y %H:%M}\n{note}")
                except Exception:
                    pass
        await asyncio.sleep(60)

async def main():
    if BOT_TOKEN == "ВСТАВЬ_ТОКЕН_ОТ_BOTFATHER" or not BOT_TOKEN:
        raise RuntimeError("Открой studybot.py и вставь токен от @BotFather в BOT_TOKEN.")
    init_db()
    bot = Bot(BOT_TOKEN)
    reminder_job = asyncio.create_task(reminders(bot))
    print("StudyBot запущен. Для остановки нажми Ctrl+C.")
    try:
        await dp.start_polling(bot)
    finally:
        reminder_job.cancel()
        try:
            await reminder_job
        except asyncio.CancelledError:
            pass
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
