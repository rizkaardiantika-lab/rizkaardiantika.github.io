from flask import Flask, render_template, request, redirect, url_for, session, flash, g
import sqlite3
import os
import random
import requests
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(__file__)
DATABASE = os.path.join(BASE_DIR, "quiz.db")
WEATHER_API_KEY = "e9d4db2c5e1282a27d02ef4d3e7f17af" # <-- replace with your OpenWeatherMap API key

app = Flask(__name__)
app.secret_key = "replace_this_with_a_secret_key"

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_db(exc):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()
    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        nickname TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        score INTEGER DEFAULT 0
    );
    """)
    c.execute("""
    CREATE TABLE IF NOT EXISTS questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT NOT NULL,
        choice_a TEXT NOT NULL,
        choice_b TEXT NOT NULL,
        choice_c TEXT NOT NULL,
        choice_d TEXT NOT NULL,
        answer TEXT NOT NULL
    );
    """)
    conn.commit()
    conn.close()

init_db()

def load_sample_questions_if_empty():
    db = sqlite3.connect(DATABASE)
    c = db.cursor()
    c.execute("SELECT COUNT(*) FROM questions")
    count = c.fetchone()[0]
    if count == 0:
        try:
            with open(os.path.join(BASE_DIR, "data", "questions.json"), "r", encoding="utf-8") as f:
                sample = json.load(f)
        except Exception:
            sample = []
        for q in sample:
            c.execute(
                "INSERT INTO questions (question, choice_a, choice_b, choice_c, choice_d, answer) VALUES (?, ?, ?, ?, ?, ?)",
                (q["q"], q["choices"][0], q["choices"][1], q["choices"][2], q["choices"][3], q["answer"])
            )
    db.commit()
    db.close()

# small import required by the loader
import json
load_sample_questions_if_empty()

from datetime import datetime, timedelta
import calendar
import requests

def get_weather(city):
    """Mengambil 3 hari perkiraan cuaca dari OpenWeatherMap API"""
    if not city:
        return None, "City name is required."

    url = "https://api.openweathermap.org/data/2.5/forecast"
    params = {
        "q": city,
        "appid": WEATHER_API_KEY,
        "units": "metric",
        "cnt": 40
    }

    try:
        resp = requests.get(url, params=params, timeout=5)
        data = resp.json()

        if resp.status_code != 200:
            msg = data.get("message", "Failed to get weather data.")
            return None, f"Error: {msg}"

        # Ambil data 3 hari
        days = {}
        for item in data.get("list", []):
            dt = datetime.strptime(item["dt_txt"], "%Y-%m-%d %H:%M:%S")
            date_str = dt.strftime("%Y-%m-%d")
            if date_str not in days:
                days[date_str] = {
                    "date": date_str,
                    "temp_day": None,
                    "temp_night": None,
                    "desc": item["weather"][0]["description"].title()
                }

            temp = item["main"]["temp"]
            hour = dt.hour
            if 6 <= hour <= 18:  # siang
                if days[date_str]["temp_day"] is None or temp > days[date_str]["temp_day"]:
                    days[date_str]["temp_day"] = temp
            else:  # malam
                if days[date_str]["temp_night"] is None or temp < days[date_str]["temp_night"]:
                    days[date_str]["temp_night"] = temp

            if len(days) >= 3:
                break

        return list(days.values()), None

    except requests.exceptions.RequestException as e:
        return None, f"Error connecting to weather service: {str(e)}"


@app.route("/", methods=["GET"])
def home():
    city = request.args.get("city", "").strip()
    weather = None

    if city:
        url = "https://api.openweathermap.org/data/2.5/forecast"
        params = {
            "q": city,
            "appid": WEATHER_API_KEY,
            "units": "metric",
            "cnt": 40
        }
        resp = requests.get(url, params=params)
        if resp.status_code != 200:
            flash("Failed to get weather data. Please check the city name or try again later.", "danger")
            weather = None
        else:
            data = resp.json()
            days = {}
            for item in data.get("list", []):
                dt = datetime.strptime(item["dt_txt"], "%Y-%m-%d %H:%M:%S")
                date_str = dt.strftime("%Y-%m-%d")
                hour = dt.hour

                if date_str not in days:
                    days[date_str] = {
                        "date": date_str,
                        "day_name": calendar.day_name[dt.weekday()],
                        "temp_day": None,
                        "temp_night": None
                    }

                temp = item["main"]["temp"]
                if 6 <= hour <= 18:
                    if days[date_str]["temp_day"] is None or temp > days[date_str]["temp_day"]:
                        days[date_str]["temp_day"] = temp
                else:
                    if days[date_str]["temp_night"] is None or temp < days[date_str]["temp_night"]:
                        days[date_str]["temp_night"] = temp

                if len(days) >= 3:
                    break
            weather = list(days.values())

    return render_template("home.html", city=city, weather=weather)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        nickname = request.form.get("nickname", "").strip()
        password = request.form.get("password")
        confirm = request.form.get("confirm_password")

        # Cek field kosong
        if not username or not nickname or not password or not confirm:
            flash("Please fill all fields", "danger")
            return redirect(url_for("register"))

        # Cek password dan konfirmasi
        if password != confirm:
            flash("Password and confirmation do not match", "danger")
            return redirect(url_for("register"))

        db = get_db()

        # Cek apakah username sudah ada
        existing_user = db.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()

        if existing_user:
            flash("Username is already taken.", "danger")
            return redirect(url_for("register"))

        # Cek apakah nickname sudah ada
        existing_nick = db.execute(
            "SELECT * FROM users WHERE nickname = ?", (nickname,)
        ).fetchone()

        if existing_nick:
            flash("Nickname is already taken.", "danger")
            return redirect(url_for("register"))

        # Jika aman → simpan user baru
        hashed = generate_password_hash(password)
        db.execute(
            "INSERT INTO users (username, nickname, password) VALUES (?, ?, ?)",
            (username, nickname, hashed)
        )
        db.commit()

        flash("Registration successful. Please login.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")



@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        db = get_db()
        cur = db.execute("SELECT * FROM users WHERE username = ?", (username,))
        user = cur.fetchone()
        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["nickname"] = user["nickname"]
            session["score"] = user["score"]
            flash("Logged in successfully", "success")
            return redirect(url_for("home"))
        else:
            flash("Invalid credentials", "danger")
            return redirect(url_for("login"))
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out", "info")
    return redirect(url_for("home"))

@app.route("/quiz", methods=["GET","POST"])
def quiz():
    db = get_db()
    if request.method == "POST":
        qid = int(request.form["qid"])
        choice = request.form.get("choice")
        cur = db.execute("SELECT * FROM questions WHERE id = ?", (qid,))
        question = cur.fetchone()
        correct = (choice == question["answer"])
        if "user_id" in session:
            if correct:
                db.execute("UPDATE users SET score = score + 10 WHERE id = ?", (session["user_id"],))
                db.commit()
                cur2 = db.execute("SELECT score FROM users WHERE id = ?", (session["user_id"],))
                session["score"] = cur2.fetchone()["score"]
        return render_template("result.html", correct=correct, correct_answer=question["answer"])
    else:
        cur = db.execute("SELECT id FROM questions")
        ids = [row["id"] for row in cur.fetchall()]
        if not ids:
            flash("No questions available", "warning")
            return redirect(url_for("home"))
        qid = random.choice(ids)
        cur = db.execute("SELECT * FROM questions WHERE id = ?", (qid,))
        q = cur.fetchone()
        question = {
            "id": q["id"],
            "question": q["question"],
            "choices": [q["choice_a"], q["choice_b"], q["choice_c"], q["choice_d"]]
        }
        return render_template("quiz.html", question=question)

@app.route("/leaderboard")
def leaderboard():
    db = get_db()
    cur = db.execute("SELECT nickname, score FROM users ORDER BY score DESC LIMIT 20")
    rows = cur.fetchall()
    return render_template("leaderboard.html", rows=rows)

def get_3day_weather(city):
    url = f"https://api.openweathermap.org/data/2.5/forecast"
    params = {"q": city, "appid": WEATHER_API_KEY, "units": "metric", "cnt": 24}
    try:
        resp = requests.get(url, params=params, timeout=5)
        data = resp.json()
        days = {}
        for item in data.get("list", []):
            date = item["dt_txt"].split(" ")[0]
            if date not in days:
                days[date] = {
                    "date": date,
                    "temp": item["main"]["temp"],
                    "desc": item["weather"][0]["description"]
                }
            if len(days) >= 3:
                break
        return list(days.values())
    except Exception:
        return None

if __name__ == "__main__":
    app.run(debug=True)
