# app.py
# Kingdom of Inquiniso — a fantasy, Solo-Leveling–style study tracker
# ✨ UI overhaul with ranks (G→SSS), healer titles, animated effects, delete tasks, no auto-created tasks.

import random
from datetime import datetime
from zoneinfo import ZoneInfo
import sqlite3
from typing import Optional, Tuple

import streamlit as st
import pandas as pd

# =============================
# CONFIG
# =============================
APP_TZ = ZoneInfo("Asia/Kolkata")
DATABASE_PATH = "solo_leveling.db"

ALL_ATTRIBUTES = [
    "Combat", "Strength", "Spirituality", "Physics", "Chemistry", "Biology",
    "Informatics Practices", "English", "Music", "Mental Ability"
]

ATTRIBUTE_ICONS = {
    "Combat": "🗡️", "Strength": "🏋️", "Spirituality": "🔮", "Physics": "🧲",
    "Chemistry": "⚗️", "Biology": "🧬", "Informatics Practices": "💻",
    "English": "📖", "Music": "🎵", "Mental Ability": "🧠"
}

DIFFICULTY_WEIGHTS = {
    "Trivial": 0.6,
    "Easy": 1.0,
    "Medium": 1.75,
    "Hard": 3.0,
}

ATTRIBUTE_MULTIPLIER = {
    "Combat": 1.0,
    "Strength": 1.0,
    "Spirituality": 1.1,
    "Physics": 1.2,
    "Chemistry": 1.15,
    "Biology": 1.15,
    "Informatics Practices": 1.2,
    "English": 1.0,
    "Music": 1.0,
    "Mental Ability": 1.1,
}

REWARDS = [
    "Take a 15-minute guilt-free break—music time!",
    "You may swap one Medium task for an Easy one tomorrow.",
    "Brew your favorite drink while you study.",
    "Pick a fun English/Music mini-quest as a wild card.",
]

BASE_XP = 12
JITTER_RANGE = (-2, 3)

# =============================
# RANKS & TITLES
# =============================
RANKS = ["G", "F", "E", "D", "C", "B", "A", "S", "SS", "SSS"]
# min level required for each rank in order (tweak as you like)
RANK_BREAKS = [1, 4, 8, 12, 18, 25, 35, 48, 62, 80]

HEALER_TITLES = [
    (1,  "Novice Acolyte"),
    (5,  "Herbal Disciple"),
    (10, "Apprentice Healer"),
    (20, "Temple Medic"),
    (30, "Battlefield Cleric"),
    (40, "High Priest of Inquiniso"),
    (50, "Saint of Restoration"),
]

# =============================
# XP / Level math
# =============================
def level_from_xp(total_xp: int) -> int:
    level = 1
    threshold = 0
    while True:
        next_req = int(100 * (level ** 1.5))
        threshold += next_req
        if total_xp < threshold:
            return level
        level += 1

def xp_bounds_for_level(level: int) -> Tuple[int, int]:
    before = 0
    for l in range(1, level):
        before += int(100 * (l ** 1.5))
    current_level_req = int(100 * (level ** 1.5))
    return before, current_level_req

def get_rank(level: int) -> str:
    rank = RANKS[0]
    for min_lv, r in zip(RANK_BREAKS, RANKS):
        if level >= min_lv:
            rank = r
    return rank

def get_title(level: int) -> str:
    title = HEALER_TITLES[0][1]
    for min_lv, t in HEALER_TITLES:
        if level >= min_lv:
            title = t
    return title

# =============================
# DB LAYER
# =============================
def get_conn():
    return sqlite3.connect(DATABASE_PATH, check_same_thread=False)

def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS attributes (
            name TEXT PRIMARY KEY,
            xp INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            attribute TEXT NOT NULL,
            difficulty TEXT NOT NULL,
            mandatory INTEGER NOT NULL DEFAULT 0,
            deadline TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            xp_awarded INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            completed_at TEXT,
            notes TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS rewards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            level INTEGER NOT NULL,
            text TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )

    for name in ALL_ATTRIBUTES:
        cur.execute("INSERT OR IGNORE INTO attributes(name, xp) VALUES(?, 0)", (name,))

    conn.commit()
    conn.close()

def get_total_xp(conn) -> int:
    cur = conn.cursor()
    cur.execute("SELECT SUM(xp) FROM attributes")
    val = cur.fetchone()[0]
    return int(val or 0)

# =============================
# GAME LOGIC
# =============================
def now_local() -> datetime:
    return datetime.now(APP_TZ)

def xp_for_task(attribute: str, difficulty: str) -> int:
    base = BASE_XP + random.randint(*JITTER_RANGE)
    w = DIFFICULTY_WEIGHTS.get(difficulty, 1.0)
    mult = ATTRIBUTE_MULTIPLIER.get(attribute, 1.0)
    return max(1, int(round(base * w * mult)))

def award_xp(conn, attribute: str, xp: int):
    cur = conn.cursor()
    cur.execute("UPDATE attributes SET xp = xp + ? WHERE name=?", (xp, attribute))
    conn.commit()

def record_reward_if_level_up(conn, prev_total_xp: int, new_total_xp: int):
    prev_level = level_from_xp(prev_total_xp)
    new_level = level_from_xp(new_total_xp)
    if new_level > prev_level:
        for lvl in range(prev_level + 1, new_level + 1):
            txt = random.choice(REWARDS)
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO rewards(level, text, created_at) VALUES(?, ?, ?)",
                (lvl, txt, now_local().isoformat()),
            )
        conn.commit()
    return prev_level, new_level

def create_task(title: str, attribute: str, difficulty: str, deadline: datetime, mandatory: bool, notes: str = ""):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tasks(title, attribute, difficulty, mandatory, deadline, status, created_at, notes)
        VALUES(?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (
            title.strip(), attribute, difficulty, 1 if mandatory else 0,
            deadline.isoformat(), now_local().isoformat(), notes.strip(),
        ),
    )
    conn.commit()
    conn.close()

def complete_task(task_id: int, notes: str = "") -> Tuple[int, int, int]:
    """Return (gained_xp, prev_level, new_level)."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT attribute, difficulty FROM tasks WHERE id=?", (task_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return 0, 0, 0
    attribute, difficulty = row
    prev_total = get_total_xp(conn)
    xp = xp_for_task(attribute, difficulty)
    award_xp(conn, attribute, xp)
    cur.execute(
        "UPDATE tasks SET status='completed', xp_awarded=?, completed_at=?, notes=COALESCE(notes, '') || ? WHERE id=?",
        (xp, now_local().isoformat(), ("\n" + notes.strip()) if notes else "", task_id),
    )
    conn.commit()
    new_total = get_total_xp(conn)
    prev_level, new_level = record_reward_if_level_up(conn, prev_total, new_total)
    conn.close()
    return xp, prev_level, new_level

def delete_task(task_id: int):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM tasks WHERE id=?", (task_id,))
    conn.commit()
    conn.close()

# =============================
# UI THEME & HELPERS
# =============================
def inject_css():
    st.markdown(
        """
        <style>
        /* Global dark fantasy vibe */
        .block-container {padding-top: 1.5rem;}
        body {background: radial-gradient(1200px 600px at 10% 0%, #0b1220 0%, #0a0f1a 40%, #060a12 100%) !important;}
        h1, h2, h3, h4 { color: #e5e7eb; }
        .king-banner {text-align:center; padding: 18px; border-radius: 18px; background: linear-gradient(135deg, rgba(18,29,53,.9), rgba(27,42,78,.8)); box-shadow: 0 20px 50px rgba(0,0,0,.35);}
        .king-title {font-size: 40px; font-weight: 800; letter-spacing: .5px; background: linear-gradient(90deg,#d1d5db,#a78bfa,#60a5fa,#34d399); -webkit-background-clip: text; background-clip: text; color: transparent;}
        .divider {height:2px; background: linear-gradient(90deg, transparent, #60a5fa66, transparent); margin: 10px 0 0}
        .card {background: rgba(15,23,42,.85); border: 1px solid rgba(148,163,184,.2); border-radius: 16px; padding: 14px; box-shadow: 0 10px 30px rgba(0,0,0,.25)}
        .glow {animation: glow 1.2s ease-in-out 1}
        @keyframes glow {0%{box-shadow:0 0 0 rgba(99,102,241,0)} 50%{box-shadow:0 0 40px rgba(99,102,241,.35)} 100%{box-shadow:0 0 0 rgba(99,102,241,0)}}
        .pulse {animation: pulse 1s ease-in-out 2}
        @keyframes pulse {0% {transform: scale(1)} 50% {transform: scale(1.02)} 100% {transform: scale(1)}}
        .shake {animation: shake .45s cubic-bezier(.36,.07,.19,.97) both}
        @keyframes shake {10%, 90% {transform: translateX(-1px);} 20%, 80% {transform: translateX(2px);} 30%, 50%, 70% {transform: translateX(-4px);} 40%, 60% {transform: translateX(4px);} }
        .rank-badge {display:inline-block; padding:6px 12px; border-radius:999px; background:#1f2937; border:1px solid #374151; color:#93c5fd; font-weight:700}
        .title-badge {display:inline-block; padding:6px 12px; border-radius:999px; background:#0f766e22; border:1px solid #0ea5a5; color:#99f6e4; font-weight:700}
        .attr-pill {display:inline-block; padding:4px 10px; border-radius: 10px; background:#111827; border:1px solid #374151; color:#e5e7eb; margin: 2px 6px 2px 0}
        </style>
        """,
        unsafe_allow_html=True,
    )

def banner():
    st.markdown(
        """
        <div class="king-banner glow">
            <div class="king-title">🌑⚔️ Kingdom of Inquiniso ⚔️🌑</div>
            <div class="divider"></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

# =============================
# STREAMLIT APP
# =============================
st.set_page_config(page_title="Kingdom of Inquiniso", page_icon="⚔️", layout="wide")

inject_css()
banner()

# Sidebar (Guild Menu)
st.sidebar.title("🏰 Guild Menu")
page = st.sidebar.radio("Go to", ["Character", "Quest Board", "Add Quest", "Rewards"], index=0)

init_db()

# Character Page
if page == "Character":
    st.subheader("Character Sheet")
    conn = get_conn()
    total_xp = get_total_xp(conn)
    lvl = level_from_xp(total_xp)
    before, req = xp_bounds_for_level(lvl)
    into = total_xp - before
    progress = min(1.0, into / max(1, req))
    rank = get_rank(lvl)
    title = get_title(lvl)

    c1, c2, c3, c4 = st.columns([1.2,1.2,1,2])
    with c1:
        st.metric("Level", lvl)
    with c2:
        st.metric("Total XP", total_xp)
    with c3:
        st.markdown(f"<span class='rank-badge'>Rank {rank}</span>", unsafe_allow_html=True)
        st.markdown(f"<span class='title-badge'>{title}</span>", unsafe_allow_html=True)
    with c4:
        st.progress(progress, text=f"To Level {lvl+1}: {int((1-progress)*req)} XP left")

    # Attribute cards
    st.markdown("<br>", unsafe_allow_html=True)
    st.subheader("Attributes")
    df_attr = pd.read_sql_query("SELECT name as Attribute, xp as XP FROM attributes ORDER BY XP DESC", conn)
    conn.close()

    cards_per_row = 5
    for i in range(0, len(df_attr), cards_per_row):
        cols = st.columns(cards_per_row)
        for j in range(cards_per_row):
            if i + j < len(df_attr):
                row = df_attr.iloc[i + j]
                icon = ATTRIBUTE_ICONS.get(row['Attribute'], '✨')
                with cols[j]:
                    st.markdown(
                        f"<div class='card pulse'><div style='font-weight:800;font-size:18px'>{icon} {row['Attribute']}</div>"
                        f"<div style='margin-top:6px'>XP: <b>{int(row['XP'])}</b></div></div>",
                        unsafe_allow_html=True,
                    )

# Add Quest Page
elif page == "Add Quest":
    st.subheader("Forge a New Quest")
    with st.form("add_task_form"):
        title = st.text_input("Quest Title", placeholder="e.g., HC Verma: Rotational Dynamics — 20 pages")
        attribute = st.selectbox("Attribute", ALL_ATTRIBUTES, index=ALL_ATTRIBUTES.index("Physics"))
        difficulty = st.select_slider("Difficulty", options=["Trivial", "Easy", "Medium", "Hard"], value="Medium")
        is_mand = st.checkbox("Mandatory", value=False)
        col1, col2 = st.columns(2)
        with col1:
            date = st.date_input("Deadline date", value=now_local().date())
        with col2:
            time = st.time_input("Deadline time", value=now_local().replace(hour=21, minute=0).time())
        notes = st.text_area("Notes (optional)")
        submitted = st.form_submit_button("Add Quest")
        if submitted:
            if not title.strip():
                st.error("Give your quest a name.")
            else:
                deadline_dt = datetime.combine(date, time, tzinfo=APP_TZ)
                create_task(title, attribute, difficulty, deadline_dt, is_mand, notes)
                st.success("Quest added to the board!")

# Quest Board Page
elif page == "Quest Board":
    st.subheader("Quest Board")
    conn = get_conn()
    df = pd.read_sql_query(
        """
        SELECT id, title, attribute, difficulty, mandatory, deadline, status, xp_awarded
        FROM tasks
        ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'failed' THEN 1 ELSE 2 END, datetime(deadline) ASC
        """,
        conn,
    )

    if df.empty:
        st.info("No quests yet. Visit **Add Quest** to create your first one.")
    else:
        for _, row in df.iterrows():
            icon = ATTRIBUTE_ICONS.get(row['attribute'], '✨')
            due = datetime.fromisoformat(row['deadline']).astimezone(APP_TZ).strftime('%d %b • %I:%M %p')
            with st.container():
                st.markdown(
                    f"<div class='card' id='card-{row['id']}'>"
                    f"<div style='display:flex;justify-content:space-between;align-items:center'>"
                    f"<div style='font-size:18px;font-weight:800'>{icon} {row['title']}</div>"
                    f"<div><span class='attr-pill'>{row['attribute']}</span>"
                    f"<span class='attr-pill'>{row['difficulty']}</span>"
                    f"<span class='attr-pill'>Due {due}</span>"
                    f"<span class='attr-pill'>{'Mandatory' if row['mandatory'] else 'Optional'}</span></div>"
                    f"</div>"
                    f"<div style='margin-top:10px'>Status: <b>{row['status'].capitalize()}</b></div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                cA, cB, cC = st.columns([1,1,6])
                if row['status'] == 'pending':
                    if cA.button("Complete", key=f"done_{row['id']}"):
                        gained, prev_lv, new_lv = complete_task(int(row['id']))
                        try:
                            st.toast(f"+{gained} XP! Quest completed.")
                        except Exception:
                            st.success(f"+{gained} XP! Quest completed.")
                        if new_lv > prev_lv:
                            st.balloons()
                            try:
                                st.toast(f"LEVEL UP! {prev_lv} → {new_lv}. New Rank: {get_rank(new_lv)} • Title: {get_title(new_lv)}")
                            except Exception:
                                st.success(f"LEVEL UP! {prev_lv} → {new_lv}. New Rank: {get_rank(new_lv)} • Title: {get_title(new_lv)}")
                        st.rerun()
                if cB.button("Delete", key=f"del_{row['id']}"):
                    delete_task(int(row['id']))
                    try:
                        st.toast("Quest deleted.")
                    except Exception:
                        st.warning("Quest deleted.")
                    st.rerun()
                cC.empty()
    conn.close()

# Rewards Page
elif page == "Rewards":
    st.subheader("Unlocked Perks")
    conn = get_conn()
    dfr = pd.read_sql_query("SELECT level, text, created_at FROM rewards ORDER BY id DESC LIMIT 15", conn)
    conn.close()
    if dfr.empty:
        st.info("Level up to earn perks from the Kingdom of Inquiniso ✨")
    else:
        for _, r in dfr.iterrows():
            st.markdown(
                f"<div class='card glow'><b>Level {int(r['level'])}</b> — {r['text']}<br>"
                f"<span style='font-size:12px;opacity:.7'>{r['created_at']}</span></div>",
                unsafe_allow_html=True,
            )

# End of file
