"""
Calorie Tracker - a simple Streamlit app for adults tracking daily food,
with common Pakistani meals in household portions.

Run locally:   streamlit run app.py
Data is saved in a small SQLite file (calorie_tracker.db) next to this script.
"""

import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------
DB_FILE = "calorie_tracker.db"
TIMEZONE = ZoneInfo("Asia/Karachi")
# Free Gemini models, tried in order. If Google retires one, the next is used.
GEMINI_MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]

MEALS = ["Breakfast", "Lunch", "Dinner", "Snack"]
ACTIVITY_LEVELS = {
    "Sedentary (little or no exercise)": 1.2,
    "Light (exercise 1-3 days/week)": 1.375,
    "Moderate (exercise 3-5 days/week)": 1.55,
    "Very active (hard exercise 6-7 days/week)": 1.725,
}
GOALS = {"Lose weight": -500, "Maintain weight": 0, "Gain weight": 300}
PROTEIN_PER_KG = {"Lose weight": 1.6, "Maintain weight": 1.2, "Gain weight": 1.6}
SPECIAL_STATUS = ["None", "Pregnant", "Breastfeeding"]

# ----------------------------------------------------------------------------
# Built-in foods: (name, household serving, kcal, protein g, carbs g, fat g)
# Values are typical home-cooked estimates per serving.
# ----------------------------------------------------------------------------
BUILT_IN_FOODS = [
    # Breads and rice
    ("Roti / Chapati", "1 medium", 120, 4, 22, 2),
    ("Paratha (plain)", "1 medium", 260, 5, 32, 12),
    ("Naan", "1 piece", 300, 9, 50, 7),
    ("Puri", "1 piece", 100, 2, 12, 5),
    ("Plain boiled rice", "1 cup cooked", 205, 4, 45, 0.5),
    ("Chicken biryani", "1 plate", 500, 25, 60, 18),
    ("Chicken pulao", "1 plate", 450, 22, 58, 14),
    ("Daal chawal", "1 plate", 400, 14, 68, 8),
    ("Khichdi", "1 cup", 250, 9, 40, 6),
    ("Sooji halwa", "1/2 cup", 300, 4, 40, 14),
    # Daal and vegetables
    ("Masoor / Mash daal", "1 katori", 180, 10, 24, 5),
    ("Chana daal", "1 katori", 200, 11, 28, 5),
    ("Sarson ka saag", "1 katori", 180, 5, 12, 13),
    ("Bhindi masala", "1 katori", 150, 3, 12, 10),
    ("Aloo matar", "1 katori", 200, 5, 25, 9),
    ("Mixed sabzi", "1 katori", 150, 4, 15, 8),
    ("Chana chaat", "1 cup", 220, 10, 32, 6),
    # Meat, chicken, fish, eggs
    ("Chicken karahi", "1 katori", 350, 28, 8, 23),
    ("Chicken salan", "1 katori", 280, 24, 8, 17),
    ("Mutton karahi", "1 katori", 420, 26, 6, 33),
    ("Beef qorma", "1 katori", 400, 25, 10, 29),
    ("Nihari", "1 katori", 450, 26, 12, 33),
    ("Haleem", "1 katori", 320, 20, 30, 13),
    ("Aloo gosht", "1 katori", 330, 18, 18, 21),
    ("Keema", "1 katori", 350, 22, 8, 26),
    ("Chicken tikka", "1 leg piece", 260, 32, 4, 13),
    ("Seekh kebab", "1 piece", 150, 10, 2, 11),
    ("Chapli kebab", "1 piece", 300, 16, 8, 23),
    ("Shami kebab", "1 piece", 150, 9, 8, 9),
    ("Fried fish", "1 piece (100 g)", 250, 20, 8, 15),
    ("Boiled egg", "1 egg", 75, 6, 1, 5),
    ("Fried egg / Omelette", "1 egg", 120, 6, 1, 10),
    # Snacks
    ("Samosa (aloo)", "1 piece", 250, 4, 26, 15),
    ("Pakora", "5 pieces", 200, 5, 18, 12),
    ("Dahi bhalla", "1 plate", 250, 8, 35, 8),
    ("Fruit chaat", "1 cup", 120, 1, 28, 0.5),
    ("Gol gappay", "6 pieces", 200, 4, 30, 7),
    # Dairy and drinks
    ("Doodh patti chai (with sugar)", "1 cup", 110, 3, 14, 4),
    ("Milk (full cream)", "1 glass", 155, 8, 12, 8),
    ("Plain dahi (yogurt)", "1 katori", 95, 5, 7, 5),
    ("Raita", "1 katori", 80, 4, 6, 4),
    ("Lassi (sweet)", "1 glass", 250, 8, 38, 7),
    ("Lassi (salty)", "1 glass", 120, 7, 10, 6),
    # Sweets
    ("Kheer", "1 katori", 280, 7, 42, 9),
    ("Gulab jamun", "1 piece", 150, 2, 22, 6),
    ("Jalebi", "2 pieces", 300, 2, 50, 11),
    # Fruit
    ("Banana", "1 medium", 105, 1.3, 27, 0.4),
    ("Apple", "1 medium", 95, 0.5, 25, 0.3),
    ("Mango", "1 medium", 200, 2.8, 50, 1.3),
    ("Dates (khajoor)", "3 pieces", 70, 0.6, 18, 0.1),
]


# ----------------------------------------------------------------------------
# Database (SQLite keeps data after the app is closed)
# ----------------------------------------------------------------------------
@st.cache_resource
def get_db():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            age INTEGER, gender TEXT, height_cm REAL, weight_kg REAL,
            activity TEXT, goal TEXT
        );
        CREATE TABLE IF NOT EXISTS custom_foods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL,
            name TEXT NOT NULL, serving TEXT,
            kcal REAL, protein REAL, carbs REAL, fat REAL
        );
        CREATE TABLE IF NOT EXISTS food_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL,
            day TEXT NOT NULL, meal TEXT, food TEXT, serving TEXT,
            qty REAL, kcal REAL, protein REAL, carbs REAL, fat REAL
        );
        """
    )
    return conn


def run(sql, params=()):
    """Run an INSERT / UPDATE / DELETE and save it."""
    conn = get_db()
    conn.execute(sql, params)
    conn.commit()


def fetch(sql, params=()):
    """Run a SELECT and return a list of rows."""
    return get_db().execute(sql, params).fetchall()


# ----------------------------------------------------------------------------
# Calculations
# ----------------------------------------------------------------------------
def safety_message(age, gender, status):
    """Return a message if this person should see a dietitian instead."""
    if age < 18:
        return (
            "This app is designed for adults. Children and teenagers are still "
            "growing and have special nutrition needs, so please see a registered "
            "dietitian or your doctor for advice instead."
        )
    if gender == "Female" and status in ("Pregnant", "Breastfeeding"):
        return (
            f"While you are {status.lower()}, your body needs extra energy and "
            "nutrients, and calorie targets from a general app could be wrong for "
            "you. Please see a registered dietitian or your doctor for a plan "
            "made for you."
        )
    return None


def daily_targets(p):
    """Mifflin-St Jeor BMR x activity, adjusted for goal."""
    bmr = 10 * p["weight_kg"] + 6.25 * p["height_cm"] - 5 * p["age"]
    bmr += 5 if p["gender"] == "Male" else -161
    calories = bmr * ACTIVITY_LEVELS[p["activity"]] + GOALS[p["goal"]]
    minimum = 1500 if p["gender"] == "Male" else 1200  # never go below a safe floor
    calories = max(round(calories / 10) * 10, minimum)

    protein = round(p["weight_kg"] * PROTEIN_PER_KG[p["goal"]])
    fat = round(calories * 0.30 / 9)  # 30% of calories from fat
    carbs = round((calories - protein * 4 - fat * 9) / 4)
    return {"kcal": calories, "protein": protein, "carbs": carbs, "fat": fat}


def today():
    return datetime.now(TIMEZONE).date()


# ----------------------------------------------------------------------------
# Gemini AI: estimate nutrition for a food the user describes
# ----------------------------------------------------------------------------
def gemini_key():
    try:
        return st.secrets["GEMINI_API_KEY"]
    except Exception:
        return None


def ai_estimate(description):
    """Ask Gemini for calories and macros. Returns a dict or raises an error."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=gemini_key())
    prompt = (
        "You are a nutrition assistant for Pakistani home cooking. Estimate the "
        f"nutrition for: {description}\n"
        "Reply with ONLY a JSON object, no other text, like this:\n"
        '{"name": "short food name", "serving": "household portion", '
        '"kcal": 0, "protein": 0, "carbs": 0, "fat": 0}'
    )
    config = types.GenerateContentConfig(
        temperature=0.2, response_mime_type="application/json"
    )
    last_error = None
    for model in GEMINI_MODELS:
        try:
            reply = client.models.generate_content(
                model=model, contents=prompt, config=config
            )
            text = reply.text
            break
        except Exception as error:  # model retired or busy: try the next one
            last_error = error
    else:
        raise last_error

    match = re.search(r"\{.*\}", text, re.DOTALL)  # pull out the JSON part
    data = json.loads(match.group(0))
    return {
        "name": str(data["name"]),
        "serving": str(data.get("serving", "1 serving")),
        "kcal": float(data["kcal"]),
        "protein": float(data["protein"]),
        "carbs": float(data["carbs"]),
        "fat": float(data["fat"]),
    }


# ----------------------------------------------------------------------------
# Look and feel: large buttons and cards that suit light and dark themes
# ----------------------------------------------------------------------------
st.set_page_config(page_title="Calorie Tracker", page_icon="🥗", layout="wide")
st.markdown(
    """
    <style>
    .stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {
        min-height: 3rem; font-size: 1.05rem; font-weight: 600;
        border-radius: 12px; padding: 0.4rem 1.2rem;
    }
    div[data-testid="stMetric"] {
        background: rgba(127, 127, 127, 0.08);
        border: 1px solid rgba(127, 127, 127, 0.25);
        border-radius: 14px; padding: 0.8rem 1rem;
    }
    div[data-testid="stMetricValue"] { font-size: 2rem; }
    .stRadio label, .stSelectbox label, .stNumberInput label { font-size: 1.05rem; }
    </style>
    """,
    unsafe_allow_html=True,
)


# ----------------------------------------------------------------------------
# Sidebar: choose a profile and a page
# ----------------------------------------------------------------------------
st.sidebar.title("🥗 Calorie Tracker")

profiles = fetch("SELECT * FROM profiles ORDER BY name")
names = [p["name"] for p in profiles]
choice = st.sidebar.selectbox("Profile", names + ["➕ New profile"])
profile = next((dict(p) for p in profiles if p["name"] == choice), None)

if profile:
    page = st.sidebar.radio("Go to", ["Dashboard", "Food log", "My foods", "Profile"])
else:
    page = "Profile"

st.sidebar.caption(
    "🌗 Light / dark mode: open the ⋮ menu at the top right → Settings → "
    "choose Light, Dark or System."
)


# ----------------------------------------------------------------------------
# Page: Profile (create or edit)
# ----------------------------------------------------------------------------
def profile_page(p):
    st.header("Your profile" if p else "Create a profile")
    p = p or {}
    with st.form("profile_form"):
        name = st.text_input("Name", value=p.get("name", ""))
        c1, c2 = st.columns(2)
        age = c1.number_input("Age (years)", 10, 100, int(p.get("age") or 30))
        gender = c2.radio(
            "Gender", ["Male", "Female"], horizontal=True,
            index=["Male", "Female"].index(p.get("gender") or "Male"),
        )
        height = c1.number_input(
            "Height (cm)", 120.0, 220.0, float(p.get("height_cm") or 165.0), step=1.0
        )
        weight = c2.number_input(
            "Weight (kg)", 30.0, 250.0, float(p.get("weight_kg") or 70.0), step=0.5
        )
        activity_options = list(ACTIVITY_LEVELS)
        activity = st.selectbox(
            "Activity level", activity_options,
            index=activity_options.index(p.get("activity") or activity_options[0]),
        )
        goal_options = list(GOALS)
        goal = st.radio(
            "Goal", goal_options, horizontal=True,
            index=goal_options.index(p.get("goal") or "Maintain weight"),
        )
        status = st.radio(
            "Women only: are you pregnant or breastfeeding?", SPECIAL_STATUS,
            horizontal=True,
        )
        saved = st.form_submit_button("💾 Save profile", type="primary")

    if not saved:
        return

    name = name.strip()
    if not name:
        st.error("Please enter a name.")
        return

    warning = safety_message(age, gender, status)
    if warning:
        st.warning("🩺 **Please see a dietitian**\n\n" + warning)
        st.info("This profile was not saved.")
        return

    values = (name, age, gender, height, weight, activity, goal)
    try:
        if p.get("id"):
            run(
                "UPDATE profiles SET name=?, age=?, gender=?, height_cm=?, "
                "weight_kg=?, activity=?, goal=? WHERE id=?",
                values + (p["id"],),
            )
        else:
            run(
                "INSERT INTO profiles (name, age, gender, height_cm, weight_kg, "
                "activity, goal) VALUES (?, ?, ?, ?, ?, ?, ?)",
                values,
            )
    except sqlite3.IntegrityError:
        st.error("That name is already taken. Please choose another.")
        return
    st.success("Profile saved. Pick it from the Profile list in the sidebar.")
    st.rerun()


# ----------------------------------------------------------------------------
# Page: Food log (add, edit, delete)
# ----------------------------------------------------------------------------
def all_foods(profile_id):
    """Built-in foods plus this profile's custom foods, keyed by display name."""
    foods = {}
    for name, serving, kcal, protein, carbs, fat in BUILT_IN_FOODS:
        foods[f"{name} — {serving}"] = (name, serving, kcal, protein, carbs, fat)
    for f in fetch("SELECT * FROM custom_foods WHERE profile_id=? ORDER BY name", (profile_id,)):
        foods[f"⭐ {f['name']} — {f['serving']}"] = (
            f["name"], f["serving"], f["kcal"], f["protein"], f["carbs"], f["fat"],
        )
    return dict(sorted(foods.items()))


def food_log_page(p):
    st.header("Food log")
    day = st.date_input("Date", value=today(), max_value=today())

    # --- Add an entry ---
    foods = all_foods(p["id"])
    with st.form("add_food", clear_on_submit=True):
        st.subheader("Add food")
        food_key = st.selectbox("Food (type to search)", list(foods))
        c1, c2 = st.columns(2)
        qty = c1.number_input("Number of servings", 0.25, 20.0, 1.0, step=0.25)
        meal = c2.selectbox("Meal", MEALS)
        if st.form_submit_button("➕ Add to log", type="primary"):
            name, serving, kcal, protein, carbs, fat = foods[food_key]
            run(
                "INSERT INTO food_log (profile_id, day, meal, food, serving, qty, "
                "kcal, protein, carbs, fat) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (p["id"], day.isoformat(), meal, name, serving, qty,
                 kcal, protein, carbs, fat),
            )
            st.toast(f"Added {name}")
            st.rerun()

    # --- List, edit and delete entries ---
    entries = fetch(
        "SELECT * FROM food_log WHERE profile_id=? AND day=? ORDER BY id",
        (p["id"], day.isoformat()),
    )
    st.subheader(f"Entries for {day.strftime('%d %b %Y')}")
    if not entries:
        st.info("Nothing logged for this day yet.")
        return

    total = sum(e["kcal"] * e["qty"] for e in entries)
    st.write(f"**Total: {total:.0f} kcal**")

    for meal in MEALS:
        meal_entries = [e for e in entries if e["meal"] == meal]
        if not meal_entries:
            continue
        st.markdown(f"#### {meal}")
        for e in meal_entries:
            label = (
                f"{e['food']} × {e['qty']:g} ({e['serving']}) — "
                f"{e['kcal'] * e['qty']:.0f} kcal, {e['protein'] * e['qty']:.0f} g protein"
            )
            with st.expander(label):
                with st.form(f"edit_{e['id']}"):
                    c1, c2 = st.columns(2)
                    new_qty = c1.number_input(
                        "Servings", 0.25, 20.0, float(e["qty"]), step=0.25
                    )
                    new_meal = c2.selectbox("Meal", MEALS, index=MEALS.index(e["meal"]))
                    b1, b2 = st.columns(2)
                    if b1.form_submit_button("✏️ Save changes"):
                        run(
                            "UPDATE food_log SET qty=?, meal=? WHERE id=?",
                            (new_qty, new_meal, e["id"]),
                        )
                        st.rerun()
                    if b2.form_submit_button("🗑️ Delete"):
                        run("DELETE FROM food_log WHERE id=?", (e["id"],))
                        st.rerun()


# ----------------------------------------------------------------------------
# Page: My foods (custom foods, with optional AI estimate)
# ----------------------------------------------------------------------------
def my_foods_page(p):
    st.header("My foods")
    st.write("Add foods that aren't in the built-in list. They show up with a ⭐.")

    # Optional AI helper
    if gemini_key():
        with st.expander("🤖 Not sure of the numbers? Ask AI to estimate", expanded=True):
            text = st.text_input(
                "Describe the food and portion",
                placeholder="e.g. 1 plate of chicken haleem with naan",
            )
            if st.button("Estimate with AI") and text.strip():
                with st.spinner("Asking AI..."):
                    try:
                        st.session_state.ai_food = ai_estimate(text.strip())
                    except Exception:
                        st.error("Sorry, the AI estimate didn't work. Please try again or enter values yourself.")
            if "ai_food" in st.session_state:
                st.caption("AI values are estimates. Check them before saving.")
    else:
        st.caption("Tip: add a GEMINI_API_KEY secret to get free AI estimates here.")

    guess = st.session_state.get("ai_food", {})
    with st.form("custom_food", clear_on_submit=True):
        c1, c2 = st.columns(2)
        name = c1.text_input("Food name", value=guess.get("name", ""))
        serving = c2.text_input("Serving size", value=guess.get("serving", "1 serving"))
        c1, c2, c3, c4 = st.columns(4)
        kcal = c1.number_input("Calories", 0.0, 3000.0, float(guess.get("kcal", 0)))
        protein = c2.number_input("Protein (g)", 0.0, 300.0, float(guess.get("protein", 0)))
        carbs = c3.number_input("Carbs (g)", 0.0, 500.0, float(guess.get("carbs", 0)))
        fat = c4.number_input("Fat (g)", 0.0, 300.0, float(guess.get("fat", 0)))
        if st.form_submit_button("💾 Save food", type="primary"):
            if name.strip():
                run(
                    "INSERT INTO custom_foods (profile_id, name, serving, kcal, "
                    "protein, carbs, fat) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (p["id"], name.strip(), serving.strip(), kcal, protein, carbs, fat),
                )
                st.session_state.pop("ai_food", None)
                st.rerun()
            else:
                st.error("Please enter a food name.")

    st.subheader("Saved custom foods")
    foods = fetch("SELECT * FROM custom_foods WHERE profile_id=? ORDER BY name", (p["id"],))
    if not foods:
        st.info("No custom foods yet.")
    for f in foods:
        c1, c2 = st.columns([5, 1])
        c1.write(
            f"**{f['name']}** ({f['serving']}) — {f['kcal']:.0f} kcal · "
            f"P {f['protein']:.0f} g · C {f['carbs']:.0f} g · F {f['fat']:.0f} g"
        )
        if c2.button("🗑️ Delete", key=f"del_food_{f['id']}"):
            run("DELETE FROM custom_foods WHERE id=?", (f["id"],))
            st.rerun()


# ----------------------------------------------------------------------------
# Page: Dashboard
# ----------------------------------------------------------------------------
def day_totals(profile_id, day):
    row = fetch(
        "SELECT COALESCE(SUM(kcal*qty),0) AS kcal, COALESCE(SUM(protein*qty),0) AS protein, "
        "COALESCE(SUM(carbs*qty),0) AS carbs, COALESCE(SUM(fat*qty),0) AS fat "
        "FROM food_log WHERE profile_id=? AND day=?",
        (profile_id, day.isoformat()),
    )[0]
    return dict(row)


def dashboard_page(p):
    target = daily_targets(p)
    st.header(f"Hello, {p['name']} 👋")
    st.caption(f"Today is {today().strftime('%A, %d %B %Y')} · Goal: {p['goal'].lower()}")

    eaten = day_totals(p["id"], today())
    remaining = target["kcal"] - eaten["kcal"]

    c1, c2, c3 = st.columns(3)
    c1.metric("Calories eaten", f"{eaten['kcal']:.0f}")
    c2.metric(
        "Remaining" if remaining >= 0 else "Over target",
        f"{abs(remaining):.0f}",
    )
    c3.metric("Daily target", f"{target['kcal']}")
    st.progress(min(eaten["kcal"] / target["kcal"], 1.0))

    st.subheader("Macros today")
    m1, m2, m3 = st.columns(3)
    for col, key, label in [(m1, "protein", "Protein"), (m2, "carbs", "Carbs"), (m3, "fat", "Fat")]:
        col.metric(label, f"{eaten[key]:.0f} / {target[key]} g")
        col.progress(min(eaten[key] / target[key], 1.0) if target[key] else 0.0)

    st.subheader("Last 7 days")
    days = [today() - timedelta(days=i) for i in range(6, -1, -1)]
    trend = pd.DataFrame(
        {
            "Day": [d.strftime("%a %d") for d in days],
            "Eaten": [day_totals(p["id"], d)["kcal"] for d in days],
            "Target": [target["kcal"]] * 7,
        }
    ).set_index("Day")
    st.line_chart(trend, height=300)
    logged_days = [d for d, v in zip(days, trend["Eaten"]) if v > 0]
    if logged_days:
        avg = trend["Eaten"][trend["Eaten"] > 0].mean()
        st.caption(f"Average on days you logged: {avg:.0f} kcal")

    st.caption(
        "Targets are estimates for healthy adults (Mifflin-St Jeor formula). "
        "For medical conditions, talk to a doctor or dietitian."
    )


# ----------------------------------------------------------------------------
# Show the chosen page
# ----------------------------------------------------------------------------
if page == "Profile":
    profile_page(profile)
elif page == "Food log":
    food_log_page(profile)
elif page == "My foods":
    my_foods_page(profile)
else:
    dashboard_page(profile)
