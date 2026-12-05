"""Курстық жоба тақырыптарын бөлу және брондау жүйесі.
Іске қосу: streamlit run app.py
"""
import hashlib
import sqlite3
from datetime import datetime
from io import BytesIO

import pandas as pd
import streamlit as st

# ---------------------------------------------------------------
# Тұрақтылар
# ---------------------------------------------------------------
DB_PATH = "coursework.db"
ST_FREE = "Бос"
ST_BOOKED = "Брондалған"
ST_APPROVED = "Бекітілді"
BK_PENDING = "Қаралуда"
BK_APPROVED = "Бекітілді"
BK_REJECTED = "Бас тартылды"
DIFFICULTIES = ["Жеңіл", "Орташа", "Күрделі"]

st.set_page_config(page_title="Курстық жоба тақырыптары", page_icon="🎓", layout="wide")


# ---------------------------------------------------------------
# Дерекқормен жұмыс
# ---------------------------------------------------------------
def get_conn():
    """Жаңа қосылым ашады (транзакцияны өзіміз басқарамыз)."""
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def hash_pw(pw: str) -> str:
    """Құпиясөзді SHA-256 арқылы хэштейді."""
    return hashlib.sha256(pw.encode("utf-8")).hexdigest()


def init_db():
    """Кестелерді құрады және бастапқы деректерді қосады."""
    conn = get_conn()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS topics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            direction TEXT NOT NULL,
            difficulty TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Бос'
        );
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            topic_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            student_group TEXT NOT NULL,
            student_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Қаралуда',
            created_at TEXT NOT NULL,
            FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS teacher (
            login TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL
        );
        -- Бір студент тек 1 белсенді брон жасай алады (база деңгейінде)
        CREATE UNIQUE INDEX IF NOT EXISTS ux_active_student
            ON bookings(student_id) WHERE status IN ('Қаралуда', 'Бекітілді');
        -- Бір тақырыпқа тек 1 белсенді брон болады (база деңгейінде)
        CREATE UNIQUE INDEX IF NOT EXISTS ux_active_topic
            ON bookings(topic_id) WHERE status IN ('Қаралуда', 'Бекітілді');
        """
    )
    # Оқытушы логинін қосу
    if conn.execute("SELECT COUNT(*) FROM teacher").fetchone()[0] == 0:
        conn.execute(
            "INSERT INTO teacher (login, password_hash) VALUES (?, ?)",
            ("admin", hash_pw("admin123")),
        )
    # Дайын тақырыптар
    if conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0] == 0:
        seed = [
            ("Оқу орнына арналған электронды журнал", "Студенттердің үлгерімін есептейтін веб-жүйе.", "Веб-әзірлеу", "Орташа"),
            ("Мәтін таңбасын тану (OCR) қосымшасы", "Суреттегі мәтінді танитын Python қосымшасы.", "Жасанды интеллект", "Күрделі"),
            ("Қазақ тіліндегі чат-бот", "Университет туралы сұрақтарға жауап беретін бот.", "Жасанды интеллект", "Күрделі"),
            ("Тапсырмаларды басқару (To-Do) қосымшасы", "Қарапайым тапсырма жоспарлаушысы.", "Мобильді/Desktop", "Жеңіл"),
            ("Кітапхана қорын есепке алу жүйесі", "Кітаптарды беру және қайтаруды бақылау.", "Дерекқор", "Орташа"),
            ("Ақпараттық қауіпсіздік: құпиясөз тексергіші", "Құпиясөз беріктігін бағалайтын құрал.", "Киберқауіпсіздік", "Жеңіл"),
            ("Деректерді талдау және визуализациялау панелі", "Pandas арқылы статистикалық дашборд.", "Деректер талдауы", "Орташа"),
        ]
        conn.executemany(
            "INSERT INTO topics (title, description, direction, difficulty) VALUES (?, ?, ?, ?)",
            seed,
        )
    conn.close()


def query_df(sql, params=()):
    """SELECT нәтижесін DataFrame етіп қайтарады."""
    conn = get_conn()
    try:
        return pd.read_sql_query(sql, conn, params=params)
    finally:
        conn.close()


# ---------------------------------------------------------------
# Студент әрекеттері
# ---------------------------------------------------------------
def book_topic(topic_id, name, group, sid):
    """Тақырыпты брондайды. Бәрі бір транзакцияда (BEGIN IMMEDIATE)."""
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")  # басқа жазуларды күттіреді
        topic = conn.execute("SELECT status FROM topics WHERE id=?", (topic_id,)).fetchone()
        if topic is None:
            conn.execute("ROLLBACK")
            return False, "Тақырып табылмады."
        if topic["status"] != ST_FREE:
            conn.execute("ROLLBACK")
            return False, "Бұл тақырыпты басқа студент бұрын брондап қойған."
        has = conn.execute(
            "SELECT 1 FROM bookings WHERE student_id=? AND status IN (?, ?)",
            (sid, BK_PENDING, BK_APPROVED),
        ).fetchone()
        if has:
            conn.execute("ROLLBACK")
            return False, "Сіз бұрын тақырып брондағансыз. Бір студентке тек 1 тақырып рұқсат."
        conn.execute(
            "INSERT INTO bookings (topic_id, student_name, student_group, student_id, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (topic_id, name, group, sid, BK_PENDING, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        cur = conn.execute(
            "UPDATE topics SET status=? WHERE id=? AND status=?", (ST_BOOKED, topic_id, ST_FREE)
        )
        if cur.rowcount != 1:
            conn.execute("ROLLBACK")
            return False, "Тақырыпты брондау мүмкін болмады."
        conn.execute("COMMIT")
        return True, "Тақырып сәтті брондалды! Оқытушының бекітуін күтіңіз."
    except sqlite3.IntegrityError:
        # Екі студент бір мезгілде басса, бірегей индекс екіншісін тоқтатады
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        return False, "Бұл тақырыпты басқа студент сәл бұрын брондап үлгерді."
    except sqlite3.Error as e:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        return False, f"Дерекқор қатесі: {e}"
    finally:
        conn.close()


def cancel_booking(booking_id, sid):
    """Студент әлі бекітілмеген броньнан бас тартады."""
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        b = conn.execute(
            "SELECT topic_id FROM bookings WHERE id=? AND student_id=? AND status=?",
            (booking_id, sid, BK_PENDING),
        ).fetchone()
        if b is None:
            conn.execute("ROLLBACK")
            return False, "Брондан бас тарту мүмкін емес (бекітілген немесе табылмады)."
        conn.execute("DELETE FROM bookings WHERE id=?", (booking_id,))
        conn.execute("UPDATE topics SET status=? WHERE id=?", (ST_FREE, b["topic_id"]))
        conn.execute("COMMIT")
        return True, "Брон бас тартылды, тақырып қайтадан бос."
    except sqlite3.Error as e:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        return False, f"Дерекқор қатесі: {e}"
    finally:
        conn.close()


# ---------------------------------------------------------------
# Оқытушы әрекеттері
# ---------------------------------------------------------------
def add_topic(title, desc, direction, difficulty):
    conn = get_conn()
    conn.execute(
        "INSERT INTO topics (title, description, direction, difficulty) VALUES (?, ?, ?, ?)",
        (title, desc, direction, difficulty),
    )
    conn.close()


def delete_topic(topic_id):
    conn = get_conn()
    conn.execute("DELETE FROM topics WHERE id=?", (topic_id,))  # брондар CASCADE арқылы өшеді
    conn.close()


def approve_booking(booking_id):
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        b = conn.execute(
            "SELECT topic_id FROM bookings WHERE id=? AND status=?", (booking_id, BK_PENDING)
        ).fetchone()
        if b:
            conn.execute("UPDATE bookings SET status=? WHERE id=?", (BK_APPROVED, booking_id))
            conn.execute("UPDATE topics SET status=? WHERE id=?", (ST_APPROVED, b["topic_id"]))
        conn.execute("COMMIT")
    except sqlite3.Error:
        conn.execute("ROLLBACK")
    finally:
        conn.close()


def reject_booking(booking_id):
    """Бас тартса, тақырып қайтадан 'Бос' болады."""
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        b = conn.execute(
            "SELECT topic_id FROM bookings WHERE id=? AND status=?", (booking_id, BK_PENDING)
        ).fetchone()
        if b:
            conn.execute("UPDATE bookings SET status=? WHERE id=?", (BK_REJECTED, booking_id))
            conn.execute("UPDATE topics SET status=? WHERE id=?", (ST_FREE, b["topic_id"]))
        conn.execute("COMMIT")
    except sqlite3.Error:
        conn.execute("ROLLBACK")
    finally:
        conn.close()


def check_teacher(password):
    conn = get_conn()
    row = conn.execute("SELECT password_hash FROM teacher WHERE login='admin'").fetchone()
    conn.close()
    return row is not None and row["password_hash"] == hash_pw(password)


def build_excel():
    """Бөлінген тақырыптарды Excel файлына жазады."""
    approved = query_df(
        "SELECT t.title AS 'Тақырып', t.direction AS 'Бағыты', t.difficulty AS 'Күрделілігі', "
        "b.student_name AS 'Студент', b.student_group AS 'Тобы', b.student_id AS 'ID/ИИН', "
        "b.status AS 'Статус', b.created_at AS 'Брондалған уақыты' "
        "FROM bookings b JOIN topics t ON t.id=b.topic_id WHERE b.status=? ORDER BY b.student_group, b.student_name",
        (BK_APPROVED,),
    )
    everything = query_df(
        "SELECT t.title AS 'Тақырып', b.student_name AS 'Студент', b.student_group AS 'Тобы', "
        "b.student_id AS 'ID/ИИН', b.status AS 'Статус', b.created_at AS 'Уақыты' "
        "FROM bookings b JOIN topics t ON t.id=b.topic_id ORDER BY b.id DESC"
    )
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        approved.to_excel(writer, index=False, sheet_name="Бекітілген")
        everything.to_excel(writer, index=False, sheet_name="Барлық өтінімдер")
    return buf.getvalue()


# ---------------------------------------------------------------
# Студент беті
# ---------------------------------------------------------------
def student_page(user):
    st.title("🎓 Студент панелі")
    st.caption(f"{user['name']} | Топ: {user['group']} | ID: {user['sid']}")

    tab1, tab2 = st.tabs(["📚 Тақырыптар тізімі", "📌 Менің брондарым"])

    # --- Тақырыптар тізімі ---
    with tab1:
        topics = query_df("SELECT * FROM topics ORDER BY id")
        c1, c2 = st.columns(2)
        directions = ["Барлығы"] + sorted(topics["direction"].unique().tolist()) if not topics.empty else ["Барлығы"]
        f_dir = c1.selectbox("Бағыты бойынша сүзгі", directions)
        f_diff = c2.selectbox("Күрделілігі бойынша сүзгі", ["Барлығы"] + DIFFICULTIES)

        filtered = topics.copy()
        if f_dir != "Барлығы":
            filtered = filtered[filtered["direction"] == f_dir]
        if f_diff != "Барлығы":
            filtered = filtered[filtered["difficulty"] == f_diff]

        if filtered.empty:
            st.info("Таңдалған сүзгі бойынша тақырып табылмады.")
        for _, t in filtered.iterrows():
            with st.container(border=True):
                left, right = st.columns([4, 1])
                left.subheader(t["title"])
                left.write(t["description"] or "")
                left.caption(f"Бағыты: {t['direction']} | Күрделілігі: {t['difficulty']} | Күйі: **{t['status']}**")
                is_free = t["status"] == ST_FREE
                if right.button("Брондау", key=f"book_{t['id']}", disabled=not is_free, type="primary"):
                    ok, msg = book_topic(int(t["id"]), user["name"], user["group"], user["sid"])
                    if ok:
                        st.session_state["flash"] = ("success", msg)
                    else:
                        st.session_state["flash"] = ("warning", msg)
                    st.rerun()

    # --- Менің брондарым ---
    with tab2:
        mine = query_df(
            "SELECT b.id AS bid, t.title, b.status, b.created_at FROM bookings b "
            "JOIN topics t ON t.id=b.topic_id WHERE b.student_id=? ORDER BY b.id DESC",
            (user["sid"],),
        )
        if mine.empty:
            st.info("Сіз әлі тақырып брондаған жоқсыз.")
        for _, b in mine.iterrows():
            with st.container(border=True):
                icon = {BK_PENDING: "🕓", BK_APPROVED: "✅", BK_REJECTED: "❌"}.get(b["status"], "")
                st.markdown(f"**{b['title']}**")
                st.write(f"{icon} Статус: **{b['status']}** ({b['created_at']})")
                if b["status"] == BK_PENDING:
                    if st.button("Броньнан бас тарту", key=f"cancel_{b['bid']}"):
                        ok, msg = cancel_booking(int(b["bid"]), user["sid"])
                        st.session_state["flash"] = ("success" if ok else "warning", msg)
                        st.rerun()


# ---------------------------------------------------------------
# Оқытушы беті
# ---------------------------------------------------------------
def admin_page():
    st.title("👨‍🏫 Оқытушы (Админ) панелі")

    # Статистика
    total = query_df("SELECT COUNT(*) AS n FROM topics")["n"][0]
    free = query_df("SELECT COUNT(*) AS n FROM topics WHERE status=?", (ST_FREE,))["n"][0]
    booked = query_df("SELECT COUNT(*) AS n FROM topics WHERE status=?", (ST_BOOKED,))["n"][0]
    appr = query_df("SELECT COUNT(*) AS n FROM topics WHERE status=?", (ST_APPROVED,))["n"][0]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Барлық тақырып", int(total))
    m2.metric("Бос тақырыптар", int(free))
    m3.metric("Қаралуда", int(booked))
    m4.metric("Бекітілгендер", int(appr))

    st.download_button(
        "📥 Бөлінген тақырыптарды Excel-ге жүктеу",
        data=build_excel(),
        file_name="bolingen_takyryptar.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    tab1, tab2, tab3 = st.tabs(["📝 Өтінімдер", "➕ Тақырып қосу", "🗂 Тақырыптарды басқару"])

    # --- Өтінімдер ---
    with tab1:
        pending = query_df(
            "SELECT b.id AS bid, t.title, b.student_name, b.student_group, b.student_id, b.created_at "
            "FROM bookings b JOIN topics t ON t.id=b.topic_id WHERE b.status=? ORDER BY b.id",
            (BK_PENDING,),
        )
        st.subheader("Қаралуды күтіп тұрған өтінімдер")
        if pending.empty:
            st.info("Жаңа өтінімдер жоқ.")
        for _, p in pending.iterrows():
            with st.container(border=True):
                c1, c2, c3 = st.columns([4, 1, 1])
                c1.markdown(f"**{p['title']}**")
                c1.caption(f"{p['student_name']} | {p['student_group']} | ID: {p['student_id']} | {p['created_at']}")
                if c2.button("✅ Бекіту", key=f"ap_{p['bid']}"):
                    approve_booking(int(p["bid"]))
                    st.rerun()
                if c3.button("❌ Бас тарту", key=f"rj_{p['bid']}"):
                    reject_booking(int(p["bid"]))
                    st.rerun()
        st.subheader("Барлық өтінімдер тарихы")
        hist = query_df(
            "SELECT t.title AS 'Тақырып', b.student_name AS 'Студент', b.student_group AS 'Тобы', "
            "b.student_id AS 'ID/ИИН', b.status AS 'Статус', b.created_at AS 'Уақыты' "
            "FROM bookings b JOIN topics t ON t.id=b.topic_id ORDER BY b.id DESC"
        )
        st.dataframe(hist, use_container_width=True, hide_index=True)

    # --- Тақырып қосу ---
    with tab2:
        with st.form("add_topic_form", clear_on_submit=True):
            title = st.text_input("Тақырып атауы")
            desc = st.text_area("Қысқаша сипаттамасы")
            direction = st.text_input("Бағыты (мысалы: Веб-әзірлеу)")
            difficulty = st.selectbox("Күрделілік деңгейі", DIFFICULTIES)
            if st.form_submit_button("Қосу", type="primary"):
                if not title.strip() or not direction.strip():
                    st.warning("Тақырып атауы мен бағытын толтырыңыз.")
                else:
                    add_topic(title.strip(), desc.strip(), direction.strip(), difficulty)
                    st.session_state["flash"] = ("success", "Тақырып қосылды.")
                    st.rerun()

    # --- Тақырыптарды басқару ---
    with tab3:
        topics = query_df("SELECT * FROM topics ORDER BY id")
        for _, t in topics.iterrows():
            with st.container(border=True):
                c1, c2 = st.columns([5, 1])
                c1.markdown(f"**{t['title']}**")
                c1.caption(f"{t['direction']} | {t['difficulty']} | Күйі: {t['status']}")
                if c2.button("🗑 Өшіру", key=f"del_{t['id']}"):
                    delete_topic(int(t["id"]))
                    st.session_state["flash"] = ("success", "Тақырып өшірілді.")
                    st.rerun()


# ---------------------------------------------------------------
# Кіру жүйесі (Sidebar)
# ---------------------------------------------------------------
def main():
    init_db()
    st.session_state.setdefault("user", None)

    st.sidebar.title("🔐 Кіру")
    role = st.sidebar.radio("Рөлді таңдаңыз", ["Студент", "Оқытушы (Админ)"])
    user = st.session_state["user"]

    # Рөл ауысса, ескі сессияны тазалау
    if user and ((role == "Студент") != (user["role"] == "student")):
        st.session_state["user"] = None
        user = None

    if user is None:
        if role == "Студент":
            with st.sidebar.form("student_login"):
                name = st.text_input("Аты-жөні")
                group = st.text_input("Тобы")
                sid = st.text_input("ИИН / студенттік ID")
                if st.form_submit_button("Кіру"):
                    if not name.strip() or not group.strip() or not sid.strip():
                        st.sidebar.warning("Барлық өрісті толтырыңыз.")
                    elif len(sid.strip()) < 4:
                        st.sidebar.warning("ИИН/ID кемінде 4 символ болуы керек.")
                    else:
                        st.session_state["user"] = {
                            "role": "student",
                            "name": name.strip(),
                            "group": group.strip(),
                            "sid": sid.strip().upper(),
                        }
                        st.rerun()
        else:
            with st.sidebar.form("admin_login"):
                pw = st.text_input("Құпиясөз", type="password")
                if st.form_submit_button("Кіру"):
                    if check_teacher(pw):
                        st.session_state["user"] = {"role": "admin"}
                        st.rerun()
                    else:
                        st.sidebar.error("Құпиясөз қате.")
        st.title("🎓 Курстық жоба тақырыптарын бөлу және брондау жүйесі")
        st.info("Жүйені пайдалану үшін сол жақ панельден кіріңіз.")
        return

    if st.sidebar.button("Шығу"):
        st.session_state["user"] = None
        st.rerun()

    # Хабарламаны көрсету (rerun-нан кейін)
    flash = st.session_state.pop("flash", None)
    if flash:
        getattr(st, flash[0])(flash[1])

    if user["role"] == "student":
        student_page(user)
    else:
        admin_page()


main()
