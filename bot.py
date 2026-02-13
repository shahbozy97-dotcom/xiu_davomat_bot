import sqlite3
import io
import csv
from datetime import datetime, timedelta, timezone, date

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    CallbackQueryHandler,
)

# ========= SOZLAMALAR =========
BOT_TOKEN = "8215624098:AAGwtyXl84Tcdao8CKlhamYVYTdZxniWYJU"

# Faqat shu 2 admin ishlata oladi
ADMIN_IDS = {8268152623, 8246705150}

DB = "davomat.db"
UZ_TZ = timezone(timedelta(hours=5))

# ========= TALABALAR (ALIFBO TARTIBIDA) =========
STUDENTS = [
    ("001", "Abdimuratov Abbos"),
    ("002", "Baxtiyorov Firdavs"),
    ("003", "G‘ulomova Sabina"),
    ("004", "Jumanova Ruxshona"),
    ("005", "Jurayev Og‘abek"),
    ("006", "Kamolova Ruxshona"),
    ("007", "Murodqobilova Shahrizoda"),
    ("008", "Muroddinov Abbos"),
    ("009", "Murodova Bahor"),
    ("010", "Nishonboyev Oybek"),
    ("011", "Normurodov Nurislom"),
    ("012", "Qahramonova Sevinch"),
    ("013", "Qalandarov Asadbek"),
    ("014", "Shavkatov Bahrom"),
    ("015", "Urolov Doniyor"),
    ("016", "Usmonova Madina"),
    ("017", "Xayitova Fayoza"),
    ("018", "Yusupov Shahboz"),
    ("019", "Yusupova Iroda"),
    ("020", "Yusupova Sabrina"),
]

# ========= YORDAMCHI =========
def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS

def now_dt():
    return datetime.now(UZ_TZ)

def today_str():
    return now_dt().strftime("%Y-%m-%d")

def time_str():
    return now_dt().strftime("%H:%M:%S")

def parse_day(s: str) -> date | None:
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None

def db_exec(query, params=(), fetchone=False, fetchall=False):
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute(query, params)
    con.commit()
    res = None
    if fetchone:
        res = cur.fetchone()
    if fetchall:
        res = cur.fetchall()
    con.close()
    return res

def init_db():
    db_exec("""
    CREATE TABLE IF NOT EXISTS students (
        student_id TEXT PRIMARY KEY,
        full_name TEXT NOT NULL
    )
    """)
    db_exec("""
    CREATE TABLE IF NOT EXISTS attendance (
        day TEXT NOT NULL,
        student_id TEXT NOT NULL,
        status TEXT NOT NULL,       -- present/absent/none
        check_in TEXT,
        check_out TEXT,
        UNIQUE(day, student_id)
    )
    """)
    db_exec("""
    CREATE TABLE IF NOT EXISTS day_lock (
        day TEXT PRIMARY KEY,
        locked INTEGER NOT NULL DEFAULT 0
    )
    """)

def seed_students():
    # ✅ oldin xato kirib qolgan "1","2",... kabi IDlarni tozalab tashlaymiz
    db_exec("""
    DELETE FROM students
    WHERE student_id IN ('1','2','3','4','5','6','7','8','9','10','11','12','13','14','15','16','17','18','19','20')
    """)

    for sid, name in STUDENTS:
        db_exec("""
        INSERT INTO students (student_id, full_name)
        VALUES (?, ?)
        ON CONFLICT(student_id) DO UPDATE SET full_name=excluded.full_name
        """, (sid, name))

def ensure_day_row(day: str):
    db_exec("""
    INSERT INTO day_lock (day, locked)
    VALUES (?, 0)
    ON CONFLICT(day) DO NOTHING
    """, (day,))

def is_day_locked(day: str) -> bool:
    ensure_day_row(day)
    row = db_exec("SELECT locked FROM day_lock WHERE day=?", (day,), fetchone=True)
    return bool(row and row[0] == 1)

def lock_day(day: str):
    ensure_day_row(day)
    db_exec("UPDATE day_lock SET locked=1 WHERE day=?", (day,))

def set_present(day: str, sid: str):
    db_exec("""
    INSERT INTO attendance (day, student_id, status, check_in, check_out)
    VALUES (?, ?, 'present', ?, NULL)
    ON CONFLICT(day, student_id) DO UPDATE SET
        status='present',
        check_in=excluded.check_in
    """, (day, sid, time_str()))

def set_absent(day: str, sid: str):
    db_exec("""
    INSERT INTO attendance (day, student_id, status, check_in, check_out)
    VALUES (?, ?, 'absent', NULL, NULL)
    ON CONFLICT(day, student_id) DO UPDATE SET
        status='absent',
        check_in=NULL,
        check_out=NULL
    """, (day, sid))


def get_status_map(day: str) -> dict:
    rows = db_exec("SELECT student_id, status FROM attendance WHERE day=?", (day,), fetchall=True) or []
    return {sid: st for sid, st in rows}

# ✅ 2-QATORLI UI: ism-familiya alohida, tugmalar alohida
def build_roster_text_and_keyboard(day: str):
    ensure_day_row(day)
    locked = is_day_locked(day)
    status_map = get_status_map(day)
    rows = db_exec("SELECT student_id, full_name FROM students ORDER BY full_name", fetchall=True) or []

    header = f"📋 Davomat: {day}\n( ➕ = KELDI, ➖ = KELMADI )\n"
    header += "🔒 Yakunlangan\n" if locked else "🟢 Ochiq\n"
    header += "\nTalabani tanlang:"

    keyboard = []

    for sid, name in rows:
        st = status_map.get(sid)
        icon = "✅" if st == "present" else ("❌" if st == "absent" else "⬜️")
        label = f"{icon} {sid} — {name}"

        # 1-qator: ism-familiya
        keyboard.append([InlineKeyboardButton(label, callback_data="NOP")])

        # 2-qator: keldi/kelmadi
        if locked:
            keyboard.append([
                InlineKeyboardButton("🔒 Yakunlangan", callback_data="LOCKED"),
                InlineKeyboardButton("🔒 Yakunlangan", callback_data="LOCKED"),
            ])
        else:
            keyboard.append([
                InlineKeyboardButton("➕ Keldi", callback_data=f"P|{sid}"),
                InlineKeyboardButton("➖ Kelmadi", callback_data=f"A|{sid}"),
            ])

    keyboard.append([
        InlineKeyboardButton("📊 7 kun hisobot", callback_data="WEEK"),
        InlineKeyboardButton("📄 CSV (bugun)", callback_data="CSV|TODAY"),
        InlineKeyboardButton("📅 Sana CSV", callback_data="CSV_PICK"),
        InlineKeyboardButton("🔄 Yangilash", callback_data="REFRESH"),
    ])

    if not locked:
        keyboard.append([InlineKeyboardButton("✅ Bugunni yakunlash", callback_data="CLOSE_DAY")])
    else:
        keyboard.append([InlineKeyboardButton("🔒 Bugun yakunlangan", callback_data="LOCKED")])

    return header, InlineKeyboardMarkup(keyboard)

def make_csv_bytes_for_day(day: str) -> bytes:
    rows = db_exec("""
    SELECT s.student_id, s.full_name,
           COALESCE(a.status, 'none') as status,
           COALESCE(a.check_in, '') as check_in,
           COALESCE(a.check_out, '') as check_out
    FROM students s
    LEFT JOIN attendance a
      ON a.student_id = s.student_id AND a.day = ?
    ORDER BY s.full_name
    """, (day,), fetchall=True) or []

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["day", "student_id", "full_name", "status", "check_in", "check_out"])
    for sid, name, status, cin, cout in rows:
        writer.writerow([day, sid, name, status, cin, cout])

    return output.getvalue().encode("utf-8-sig")

def build_csv_pick_menu():
    base = now_dt().date()
    quick = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]
    btns, row = [], []
    for i, d in enumerate(quick):
        day = (base - timedelta(days=d)).strftime("%Y-%m-%d")
        row.append(InlineKeyboardButton(day, callback_data=f"CSV|{day}"))
        if (i + 1) % 2 == 0:
            btns.append(row)
            row = []
    if row:
        btns.append(row)
    btns.append([
        InlineKeyboardButton("⬅️ Oldingi 10 kun", callback_data="CSV_PAGE|10"),
        InlineKeyboardButton("❌ Yopish", callback_data="CSV_CLOSE"),
    ])
    return InlineKeyboardMarkup(btns)


def build_csv_page(offset: int):
    base = now_dt().date() - timedelta(days=offset)
    days = [(base - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(10)]
    btns = []
    for i in range(0, 10, 2):
        btns.append([
            InlineKeyboardButton(days[i], callback_data=f"CSV|{days[i]}"),
            InlineKeyboardButton(days[i + 1], callback_data=f"CSV|{days[i + 1]}"),
        ])
    prev_offset = offset + 10
    next_offset = max(0, offset - 10)
    nav = [InlineKeyboardButton("⬅️ Oldingi", callback_data=f"CSV_PAGE|{prev_offset}")]
    if offset > 0:
        nav.append(InlineKeyboardButton("➡️ Yaqinroq", callback_data=f"CSV_PAGE|{next_offset}"))
    nav.append(InlineKeyboardButton("❌ Yopish", callback_data="CSV_CLOSE"))
    btns.append(nav)
    return InlineKeyboardMarkup(btns)

async def send_csv(chat_id: int, day: str, context: ContextTypes.DEFAULT_TYPE):
    csv_bytes = make_csv_bytes_for_day(day)
    bio = io.BytesIO(csv_bytes)
    bio.name = f"davomat_{day}.csv"
    bio.seek(0)
    await context.bot.send_document(chat_id=chat_id, document=bio, caption=f"📄 Davomat CSV: {day}")

# ========= HANDLERLAR =========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔️ Bu bot faqat 2 ta admin uchun.")
        return
    day = today_str()
    text, markup = build_roster_text_and_keyboard(day)
    await update.message.reply_text(text, reply_markup=markup)

async def cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    if not q.message:
        return

    if not is_admin(q.from_user.id):
        await q.answer("Faqat admin!", show_alert=True)
        return

    day = today_str()
    data = q.data or ""

    if data == "NOP":
        return

    if data == "LOCKED":
        await q.answer("Bugungi davomat yakunlangan.", show_alert=True)
        return

    if data == "REFRESH":
        text, markup = build_roster_text_and_keyboard(day)
        await q.edit_message_text(text, reply_markup=markup)
        return

    if data == "CLOSE_DAY":
        if is_day_locked(day):
            await q.answer("Allaqachon yakunlangan.", show_alert=True)
            return
        lock_day(day)
        text, markup = build_roster_text_and_keyboard(day)
        await q.edit_message_text(text, reply_markup=markup)
        await q.message.reply_text(f"✅ Bugungi davomat yakunlandi: {day}")
        return

    if data == "WEEK":
        end_day = now_dt().date()
        start_day = end_day - timedelta(days=6)
        rows = db_exec("""
        SELECT s.full_name,
               SUM(CASE WHEN a.status='present' THEN 1 ELSE 0 END) as present_cnt,
               SUM(CASE WHEN a.status='absent' THEN 1 ELSE 0 END) as absent_cnt
        FROM students s
        LEFT JOIN attendance a
          ON s.student_id=a.student_id
          AND a.day BETWEEN ? AND ?
        GROUP BY s.full_name
        ORDER BY absent_cnt DESC, s.full_name
        """, (start_day.strftime("%Y-%m-%d"), end_day.strftime("%Y-%m-%d")), fetchall=True) or []

        msg = f"📊 7 kunlik hisobot ({start_day} → {end_day})\n\n"
        for name, p, a in rows:
            msg += f"• {name} — ✅ {p or 0} | ❌ {a or 0}\n"
        await q.message.reply_text(msg)
        return

    # ---- CSV ----
    if data == "CSV_PICK":
        await q.message.reply_text("📅 Qaysi sana uchun CSV kerak?", reply_markup=build_csv_pick_menu())
        return

    if data.startswith("CSV_PAGE|"):
        try:
            offset = int(data.split("|", 1)[1])
        except Exception:
            offset = 10
        await q.message.reply_text("📅 Sana tanla:", reply_markup=build_csv_page(offset))
        return

    if data == "CSV_CLOSE":
        await q.message.reply_text("✅ Sana tanlash yopildi.")
        return


    if data.startswith("CSV|"):
        arg = data.split("|", 1)[1]
        if arg == "TODAY":
            await send_csv(q.message.chat.id, today_str(), context)
            return
        d = parse_day(arg)
        if not d:
            await q.answer("Sana xato.", show_alert=True)
            return
        await send_csv(q.message.chat.id, d.strftime("%Y-%m-%d"), context)
        return

    # ---- + / - ----
    if is_day_locked(day):
        await q.answer("Bugungi davomat yakunlangan. O‘zgartirib bo‘lmaydi.", show_alert=True)
        return

    try:
        action, sid = data.split("|", 1)
    except ValueError:
        return

    exists = db_exec("SELECT 1 FROM students WHERE student_id=?", (sid,), fetchone=True)
    if not exists:
        await q.answer("Bunday ID yo‘q", show_alert=True)
        return

    if action == "P":
        set_present(day, sid)
    elif action == "A":
        set_absent(day, sid)

    text, markup = build_roster_text_and_keyboard(day)
    await q.edit_message_text(text, reply_markup=markup)

# ========= MAIN =========
def main():
    init_db()
    seed_students()

    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(30)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(cb))

    print("Bot ishga tushdi...")
    app.run_polling()

if __name__ == "__main__":
    main()
