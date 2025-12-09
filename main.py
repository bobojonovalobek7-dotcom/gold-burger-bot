import asyncio
import logging
import sqlite3
import gspread
import re
from oauth2client.service_account import ServiceAccountCredentials
from aiogram import Bot, Dispatcher, types, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.utils.keyboard import InlineKeyboardBuilder  # Bu qator qo'shildi
from aiogram.types import (
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    CallbackQuery
)
from datetime import datetime

# ---------------------------------------------------------
# 1. SOZLAMALAR
# ---------------------------------------------------------
BOT_TOKEN = "8311165046:AAGhlBc1PKO5LSZcJGSGFtFxtQ8xt_2dAMg"
OWNER_ID = 5341602920

# Google Sheet ID (YANGILANDI)
SPREADSHEET_ID = "1cPhh1mB15RbuwTdma6qTkxuGcggj8St9RsCpj-ZXn6c"
GOOGLE_KEY_FILE = "google_key.json"
DB_FILE = "hr_data_final.db"

# Standart savollar (Kalit, O'zbekcha, Ruscha)
DEFAULT_QUESTIONS = [
    ("q1", "1. To‘liq ism-familiyangiz:\n✍️ (Masalan:Alobek Bobojonov)",
     "1. Ваше Ф.И.О:\n✍️ (Например: Alobek Bobojonov)"),
    ("q2", "2. Tug‘ilgan sana:\n📅 (Masalan: 2001-yil 14-mart)", "2. Дата рождения:\n📅 (Например: 14 марта 2001)"),
    ("q3", "3. Yoshi:\n👤 (Masalan: 24 yosh)", "3. Возраст:\n👤 (Например: 24 года)"),
    ("q4", "4. Jinsi:", "4. Пол:"),
    ("q5", "5. Yashash manzilingiz:\n🏠 (Masalan: Urganch shahri...)", "5. Адрес проживания:\n🏠"),
    ("q6", "6. Lokatsiya (joylashuvingizni yuboring):", "6. Локация (отправьте местоположение):"),
    ("q7", "7. Telefon raqamingiz:\n📞", "7. Ваш номер телефона:\n📞"),
    ("q8", "8. Oldin qayerda ishlagansiz?\n🏢 (Masalan: Supermarket “Xon”)", "8. Где вы работали раньше?\n🏢"),
    ("q9", "9. Ish tajribangiz (yil/oy):\n⌛️ (Masalan: 1 yil 6 oy)", "9. Опыт работы:\n⌛️"),
    ("q10", "10. Qaysi lavozimga ariza bermoqchisiz?\n💼", "10. На какую должность претендуете?\n💼"),
    ("q11", "11. Rasmingizni yuboring (3x4 yoki selfi):\n📷", "11. Отправьте ваше фото (3x4 или селфи):\n📷"),
    ("q12", "12. Qiziqishlaringiz (hobbi):\n🎯", "12. Ваши интересы (хобби):\n🎯"),
    ("q13", "13. Ko‘nikmalaringiz:\n💪", "13. Навыки:\n💪"),
    ("q14", "14. Maqsadingiz yoki ishga kirishdan kutganingiz:\n💬", "14. Ваша цель:\n💬"),
    ("q15", "15. Kafillik (agar bo‘lsa):\n👤", "15. Поручитель (если есть):\n👤")
]


# ---------------------------------------------------------
# 2. BAZA BILAN ISHLASH
# ---------------------------------------------------------
def setup_db():
    with sqlite3.connect(DB_FILE) as conn:
        cur = conn.cursor()
        cur.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, lang TEXT)")
        cur.execute("CREATE TABLE IF NOT EXISTS admins (user_id INTEGER PRIMARY KEY)")
        cur.execute("""CREATE TABLE IF NOT EXISTS questions
                       (
                           key
                           TEXT
                           PRIMARY
                           KEY,
                           text_uz
                           TEXT,
                           text_ru
                           TEXT,
                           is_dynamic
                           INTEGER
                           DEFAULT
                           0
                       )""")
        conn.commit()

        for key, uz, ru in DEFAULT_QUESTIONS:
            res = cur.execute("SELECT key FROM questions WHERE key=?", (key,)).fetchone()
            if not res:
                cur.execute("INSERT INTO questions (key, text_uz, text_ru, is_dynamic) VALUES (?, ?, ?, 0)",
                            (key, uz, ru))
        cur.execute("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (OWNER_ID,))
        conn.commit()


def get_all_admins():
    with sqlite3.connect(DB_FILE) as conn:
        res = conn.cursor().execute("SELECT user_id FROM admins").fetchall()
        return [r[0] for r in res]


def add_new_admin(user_id):
    with sqlite3.connect(DB_FILE) as conn:
        conn.cursor().execute("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (user_id,))
        conn.commit()


def remove_admin(user_id):
    if user_id == OWNER_ID: return False
    with sqlite3.connect(DB_FILE) as conn:
        conn.cursor().execute("DELETE FROM admins WHERE user_id=?", (user_id,))
        conn.commit()
    return True


def get_text(key, lang='uz'):
    col = 'text_uz' if lang == 'uz' else 'text_ru'
    with sqlite3.connect(DB_FILE) as conn:
        res = conn.cursor().execute(f"SELECT {col} FROM questions WHERE key=?", (key,)).fetchone()
        return res[0] if res else "..."


def get_all_questions_list():
    with sqlite3.connect(DB_FILE) as conn:
        return conn.cursor().execute("SELECT key, text_uz, is_dynamic FROM questions").fetchall()


def update_question_text(key, lang, new_text):
    col = 'text_uz' if lang == 'uz' else 'text_ru'
    with sqlite3.connect(DB_FILE) as conn:
        conn.cursor().execute(f"UPDATE questions SET {col}=? WHERE key=?", (new_text, key))
        conn.commit()


def add_dynamic_question(text_uz, text_ru):
    with sqlite3.connect(DB_FILE) as conn:
        count = conn.cursor().execute("SELECT COUNT(*) FROM questions WHERE is_dynamic=1").fetchone()[0]
        key = f"dyn_{count + 1}"
        conn.cursor().execute("INSERT INTO questions (key, text_uz, text_ru, is_dynamic) VALUES (?, ?, ?, 1)",
                              (key, text_uz, text_ru))
        conn.commit()


def get_dynamic_questions():
    with sqlite3.connect(DB_FILE) as conn:
        return conn.cursor().execute("SELECT key, text_uz, text_ru FROM questions WHERE is_dynamic=1").fetchall()


def get_user_lang(user_id):
    with sqlite3.connect(DB_FILE) as conn:
        res = conn.cursor().execute("SELECT lang FROM users WHERE user_id=?", (user_id,)).fetchone()
        return res[0] if res else 'uz'


def set_user_lang(user_id, lang):
    with sqlite3.connect(DB_FILE) as conn:
        conn.cursor().execute("INSERT OR REPLACE INTO users (user_id, lang) VALUES (?, ?)", (user_id, lang))
        conn.commit()


# ---------------------------------------------------------
# 3. GOOGLE SHEETS
# ---------------------------------------------------------
def add_to_google_sheet(data, extra_answers):
    try:
        scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
        creds = ServiceAccountCredentials.from_json_keyfile_name(GOOGLE_KEY_FILE, scope)
        client = gspread.authorize(creds)

        # ID orqali ochish
        sheet = client.open_by_key(SPREADSHEET_ID).sheet1

        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        loc_link = "-"
        if data.get('location'):
            lat = data['location'].latitude
            lon = data['location'].longitude
            loc_link = f"https://maps.google.com/?q={lat},{lon}"

        extra_text = "\n".join([f"{q}: {a}" for q, a in extra_answers.items()])

        row = [
            data.get('full_name', '-'),
            data.get('birth_date', '-'),
            data.get('age', '-'),
            data.get('gender', '-'),
            data.get('address', '-'),
            loc_link,
            str(data.get('phone_number', '-')),
            data.get('previous_job', '-'),
            data.get('experience', '-'),
            data.get('position', '-'),
            data.get('photo_id', '-'),
            data.get('hobby', '-'),
            data.get('skills', '-'),
            data.get('purpose', '-'),
            data.get('guarantor', '-'),
            extra_text,
            now
        ]
        sheet.append_row(row)
        return True
    except Exception as e:
        logging.error(f"Google Sheets Error: {e}")
        return False


# ---------------------------------------------------------
# 4. BOT STATES
# ---------------------------------------------------------
storage = MemoryStorage()
dp = Dispatcher(storage=storage)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))


class Form(StatesGroup):
    full_name = State()
    birth_date = State()
    age = State()
    gender = State()
    address = State()
    location = State()
    phone_number = State()
    previous_job = State()
    experience = State()
    position = State()
    photo = State()
    hobby = State()
    skills = State()
    purpose = State()
    guarantor = State()
    extra_questions = State()


class AdminEdit(StatesGroup):
    select_lang = State()
    new_text = State()
    add_new_uz = State()
    add_new_ru = State()


class AdminManage(StatesGroup):
    add_id = State()
    delete_id = State()


# --- YARDAMCHI MENYULAR ---
def main_menu(lang='uz'):
    btn_start = "📝 Ariza topshirish" if lang == 'uz' else "📝 Подать заявку"
    # End tugmasi
    btn_cancel = "❌ Bekor qilish (End)" if lang == 'uz' else "❌ Отмена (End)"
    kb = ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text=btn_start)],
        [KeyboardButton(text=btn_cancel)]
    ], resize_keyboard=True)
    return kb


def cancel_menu(lang='uz'):
    btn_cancel = "❌ Bekor qilish (End)" if lang == 'uz' else "❌ Отмена (End)"
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=btn_cancel)]], resize_keyboard=True)


# ---------------------------------------------------------
# 5. HANDLERLAR
# ---------------------------------------------------------

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    admins = get_all_admins()

    if user_id in admins:
        kb = ReplyKeyboardMarkup(keyboard=[
            [KeyboardButton(text="✏️ Savollarni tahrirlash"), KeyboardButton(text="➕ Yangi savol qo'shish")],
            [KeyboardButton(text="👤 Adminlar menejeri")]
        ], resize_keyboard=True)
        await message.answer(f"👨‍💻 Admin paneliga xush kelibsiz!\nID: <code>{user_id}</code>", reply_markup=kb)
        return

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="lang_uz")],
        [InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru")]
    ])
    await message.answer("Assalomu alaykum! Tilni tanlang / Выберите язык:", reply_markup=kb)


@dp.callback_query(F.data.startswith("lang_"))
async def set_language(callback: CallbackQuery):
    lang = callback.data.split("_")[1]
    set_user_lang(callback.from_user.id, lang)
    msg = "Xush kelibsiz! Quyidagi menyudan foydalaning:" if lang == 'uz' else "Добро пожаловать! Используйте меню ниже:"
    await callback.message.delete()
    await callback.message.answer(msg, reply_markup=main_menu(lang))


# --- BEKOR QILISH (END) ---
@dp.message(F.text.in_(["❌ Bekor qilish (End)", "❌ Отмена (End)"]))
async def cancel_process(message: Message, state: FSMContext):
    await state.clear()
    l = get_user_lang(message.from_user.id)
    await message.answer("🚫 Jarayon bekor qilindi.", reply_markup=main_menu(l))


# --- ARIZA BOSHLASH ---
@dp.message(F.text.in_(["📝 Ariza topshirish", "📝 Подать заявку"]))
async def form_start(message: Message, state: FSMContext):
    await state.set_state(Form.full_name)
    l = get_user_lang(message.from_user.id)
    await message.answer(get_text('q1', l), reply_markup=cancel_menu(l))


# 1. ISM (VALIDATSIYA: Raqam bo'lmasin)
@dp.message(Form.full_name)
async def s1(message: Message, state: FSMContext):
    if re.search(r'\d', message.text):
        l = get_user_lang(message.from_user.id)
        err = "⚠️ Ismda raqam bo'lmasligi kerak! Iltimos, qayta yozing,masalan (Bobojonov Alobek)" if l == 'uz' else "⚠️ В имени не должно быть цифр! Пожалуйста, напишите заново."
        await message.answer(err)
        return
    await state.update_data(full_name=message.text)
    await state.set_state(Form.birth_date)
    await message.answer(get_text('q2', get_user_lang(message.from_user.id)))


@dp.message(Form.birth_date)
async def s2(message: Message, state: FSMContext):
    await state.update_data(birth_date=message.text)
    await state.set_state(Form.age)
    await message.answer(get_text('q3', get_user_lang(message.from_user.id)))


# 3. YOSH (VALIDATSIYA: Faqat raqam)
@dp.message(Form.age)
async def s3(message: Message, state: FSMContext):
    if not message.text.isdigit():
        l = get_user_lang(message.from_user.id)
        err = "⚠️ Iltimos, yoshingizni faqat raqamda yozing (Masalan: 24)" if l == 'uz' else "⚠️ Пожалуйста, напишите возраст только цифрами (Например: 24)"
        await message.answer(err)
        return
    await state.update_data(age=message.text)
    await state.set_state(Form.gender)
    l = get_user_lang(message.from_user.id)
    kb = ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="🧑‍💼 Yigit"), KeyboardButton(text="👩‍💼 Qiz")],
        [KeyboardButton(text="❌ Bekor qilish (End)" if l == 'uz' else "❌ Отмена (End)")]
    ], resize_keyboard=True)
    await message.answer(get_text('q4', l), reply_markup=kb)


@dp.message(Form.gender)
async def s4(message: Message, state: FSMContext):
    await state.update_data(gender=message.text)
    await state.set_state(Form.address)
    l = get_user_lang(message.from_user.id)
    await message.answer(get_text('q5', l), reply_markup=cancel_menu(l))


@dp.message(Form.address)
async def s5(message: Message, state: FSMContext):
    await state.update_data(address=message.text)
    await state.set_state(Form.location)
    l = get_user_lang(message.from_user.id)
    kb = ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📎 Lokatsiya" if l == 'uz' else "📎 Локация", request_location=True)],
        [KeyboardButton(text="❌ Bekor qilish (End)" if l == 'uz' else "❌ Отмена (End)")]
    ], resize_keyboard=True)
    await message.answer(get_text('q6', l), reply_markup=kb)


@dp.message(Form.location, F.location)
async def s6(message: Message, state: FSMContext):
    await state.update_data(location=message.location)
    await state.set_state(Form.phone_number)
    l = get_user_lang(message.from_user.id)
    kb = ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📱 Raqam" if l == 'uz' else "📱 Номер", request_contact=True)],
        [KeyboardButton(text="❌ Bekor qilish (End)" if l == 'uz' else "❌ Отмена (End)")]
    ], resize_keyboard=True)
    await message.answer(get_text('q7', l), reply_markup=kb)


@dp.message(Form.phone_number)
async def s7(message: Message, state: FSMContext):
    ph = message.contact.phone_number if message.contact else message.text
    if not re.search(r'\d', ph):
        l = get_user_lang(message.from_user.id)
        await message.answer(
            "⚠️ Iltimos, to'g'ri telefon raqam kiriting!" if l == 'uz' else "⚠️ Введите корректный номер телефона!")
        return
    await state.update_data(phone_number=ph)
    await state.set_state(Form.previous_job)
    l = get_user_lang(message.from_user.id)
    await message.answer(get_text('q8', l), reply_markup=cancel_menu(l))


@dp.message(Form.previous_job)
async def s8(message: Message, state: FSMContext):
    await state.update_data(previous_job=message.text)
    await state.set_state(Form.experience)
    await message.answer(get_text('q9', get_user_lang(message.from_user.id)))


@dp.message(Form.experience)
async def s9(message: Message, state: FSMContext):
    await state.update_data(experience=message.text)
    await state.set_state(Form.position)
    l = get_user_lang(message.from_user.id)
    kb = ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="💼 Kassir"), KeyboardButton(text="🍳 Oshpaz")],
        [KeyboardButton(text="🧹 Tozalovchi")],
        [KeyboardButton(text="❌ Bekor qilish (End)" if l == 'uz' else "❌ Отмена (End)")]
    ], resize_keyboard=True)
    await message.answer(get_text('q10', l), reply_markup=kb)


@dp.message(Form.position)
async def s10(message: Message, state: FSMContext):
    await state.update_data(position=message.text)
    await state.set_state(Form.photo)
    l = get_user_lang(message.from_user.id)
    await message.answer(get_text('q11', l), reply_markup=cancel_menu(l))


@dp.message(Form.photo, F.photo)
async def s11(message: Message, state: FSMContext):
    await state.update_data(photo_id=message.photo[-1].file_id)
    await state.set_state(Form.hobby)
    await message.answer(get_text('q12', get_user_lang(message.from_user.id)))


@dp.message(Form.hobby)
async def s12(message: Message, state: FSMContext):
    await state.update_data(hobby=message.text)
    await state.set_state(Form.skills)
    await message.answer(get_text('q13', get_user_lang(message.from_user.id)))


@dp.message(Form.skills)
async def s13(message: Message, state: FSMContext):
    await state.update_data(skills=message.text)
    await state.set_state(Form.purpose)
    await message.answer(get_text('q14', get_user_lang(message.from_user.id)))


@dp.message(Form.purpose)
async def s14(message: Message, state: FSMContext):
    await state.update_data(purpose=message.text)
    await state.set_state(Form.guarantor)
    await message.answer(get_text('q15', get_user_lang(message.from_user.id)))


@dp.message(Form.guarantor)
async def s15(message: Message, state: FSMContext):
    await state.update_data(guarantor=message.text)
    extra_qs = get_dynamic_questions()
    if extra_qs:
        await state.update_data(extra_qs=extra_qs, extra_answers={}, q_idx=0)
        await state.set_state(Form.extra_questions)
        l = get_user_lang(message.from_user.id)
        await message.answer(f"➕ {extra_qs[0][1] if l == 'uz' else extra_qs[0][2]}")
    else:
        await confirm_step(message, state)


@dp.message(Form.extra_questions)
async def extra_handler(message: Message, state: FSMContext):
    data = await state.get_data()
    qs = data['extra_qs']
    idx = data['q_idx']
    ans = data['extra_answers']
    l = get_user_lang(message.from_user.id)
    ans[qs[idx][1] if l == 'uz' else qs[idx][2]] = message.text
    if idx + 1 < len(qs):
        await state.update_data(extra_answers=ans, q_idx=idx + 1)
        await message.answer(f"➕ {qs[idx + 1][1] if l == 'uz' else qs[idx + 1][2]}")
    else:
        await state.update_data(extra_answers=ans)
        await confirm_step(message, state)


async def confirm_step(message: Message, state: FSMContext):
    data = await state.get_data()
    l = get_user_lang(message.from_user.id)
    text = f"📋 {data['full_name']}\n📞 {data['phone_number']}"
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ OK", callback_data="confirm_ok"),
                                                InlineKeyboardButton(text="❌ NO", callback_data="confirm_no")]])
    await message.answer_photo(photo=data['photo_id'], caption=text, reply_markup=kb)


@dp.callback_query(F.data == "confirm_ok")
async def final_submit(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    l = get_user_lang(callback.from_user.id)
    await callback.message.delete()
    await callback.message.answer("🎉 Arizangiz qabul qilindi!" if l == 'uz' else "🎉 Заявка принята!",
                                  reply_markup=main_menu(l))

    add_to_google_sheet(data, data.get('extra_answers', {}))

    all_admins = get_all_admins()
    for adm in all_admins:
        try:
            await bot.send_photo(adm, photo=data['photo_id'], caption=f"🆕 Nomzod:\n{data['full_name']}")
        except:
            pass
    await state.clear()


@dp.callback_query(F.data == "confirm_no")
async def cancel_submit(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    l = get_user_lang(callback.from_user.id)
    await callback.message.delete()
    await callback.message.answer("🚫 Bekor qilindi", reply_markup=main_menu(l))


# --- ADMIN QISMI ---
@dp.message(F.text == "👤 Adminlar menejeri")
async def admin_manage_menu(message: Message):
    if message.from_user.id not in get_all_admins(): return
    admins = get_all_admins()
    text = "📋 <b>Mavjud Adminlar:</b>\n\n"
    for adm in admins:
        role = " (Xo'jayin)" if adm == OWNER_ID else ""
        text += f"👤 <code>{adm}</code>{role}\n"
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="➕ Admin qo'shish"), KeyboardButton(text="➖ Admin o'chirish")],
                  [KeyboardButton(text="⬅️ Bosh menyu")]], resize_keyboard=True)
    await message.answer(text, reply_markup=kb)


@dp.message(F.text == "➕ Admin qo'shish")
async def ask_new_admin_id(message: Message, state: FSMContext):
    if message.from_user.id not in get_all_admins(): return
    await state.set_state(AdminManage.add_id)
    await message.answer("Yangi Admin ID sini yuboring:")


@dp.message(AdminManage.add_id)
async def save_new_admin(message: Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("Faqat raqam!")
    new_id = int(message.text)
    add_new_admin(new_id)
    await message.answer(f"✅ Admin {new_id} qo'shildi!")
    await state.clear();
    await admin_manage_menu(message)


@dp.message(F.text == "➖ Admin o'chirish")
async def ask_del_admin_id(message: Message, state: FSMContext):
    if message.from_user.id not in get_all_admins(): return
    await state.set_state(AdminManage.delete_id)
    await message.answer("O'chirmoqchi bo'lgan ID ni yuboring:")


@dp.message(AdminManage.delete_id)
async def delete_admin_func(message: Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("Faqat raqam!")
    del_id = int(message.text)
    if del_id == OWNER_ID:
        await message.answer("❌ Xo'jayinni o'chirib bo'lmaydi!")
    else:
        remove_admin(del_id);
        await message.answer(f"🗑 Admin {del_id} o'chirildi.")
    await state.clear();
    await admin_manage_menu(message)


@dp.message(F.text == "⬅️ Bosh menyu")
async def back_to_main(message: Message, state: FSMContext):
    await cmd_start(message, state)


@dp.message(F.text == "✏️ Savollarni tahrirlash")
async def admin_list_questions(message: Message):
    if message.from_user.id not in get_all_admins(): return
    questions = get_all_questions_list()
    builder = InlineKeyboardBuilder()
    for key, text, is_dyn in questions:
        short = (text[:30] + '..') if len(text) > 30 else text
        builder.button(text=f"{key}: {short}", callback_data=f"edit_{key}")
    builder.adjust(1)
    await message.answer("Savolni tanlang:", reply_markup=builder.as_markup())


@dp.callback_query(F.data.startswith("edit_"))
async def admin_select_lang_edit(callback: CallbackQuery, state: FSMContext):
    key = callback.data.split("_")[1]
    await state.update_data(edit_key=key)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="edlang_uz")],
                                               [InlineKeyboardButton(text="🇷🇺 Ruscha", callback_data="edlang_ru")]])
    await callback.message.edit_text("Tilni tanlang:", reply_markup=kb)


@dp.callback_query(F.data.startswith("edlang_"))
async def admin_ask_text(callback: CallbackQuery, state: FSMContext):
    lang = callback.data.split("_")[1]
    await state.update_data(edit_lang=lang)
    await state.set_state(AdminEdit.new_text)
    data = await state.get_data()
    old_text = get_text(data['edit_key'], lang)
    await callback.message.edit_text(f"Eski:\n<i>{old_text}</i>\n\nYangi matnni yuboring:")


@dp.message(AdminEdit.new_text)
async def admin_save_text(message: Message, state: FSMContext):
    data = await state.get_data()
    update_question_text(data['edit_key'], data['edit_lang'], message.text)
    await message.answer("✅ O'zgartirildi!")
    await state.clear();
    await cmd_start(message, state)


@dp.message(F.text == "➕ Yangi savol qo'shish")
async def admin_add_new_start(message: Message, state: FSMContext):
    if message.from_user.id not in get_all_admins(): return
    await state.set_state(AdminEdit.add_new_uz)
    await message.answer("🇺🇿 O'zbekcha matn:")


@dp.message(AdminEdit.add_new_uz)
async def admin_add_new_ru(message: Message, state: FSMContext):
    await state.update_data(new_uz=message.text);
    await state.set_state(AdminEdit.add_new_ru)
    await message.answer("🇷🇺 Ruscha matn:")


@dp.message(AdminEdit.add_new_ru)
async def admin_add_save(message: Message, state: FSMContext):
    data = await state.get_data()
    add_dynamic_question(data['new_uz'], message.text)
    await message.answer("✅ Qo'shildi!")
    await state.clear()


async def main():
    setup_db()
    logging.basicConfig(level=logging.INFO)
    print("Bot ishga tushdi...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())