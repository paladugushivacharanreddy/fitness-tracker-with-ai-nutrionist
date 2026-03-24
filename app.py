import os
import json
os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'

from flask import Flask, render_template, request, redirect, session
import mysql.connector
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from datetime import datetime
from datetime import datetime, timedelta

app = Flask(__name__)
app.secret_key = "fitness_ai_super_secret_2026"

# ---------------- DB CONNECTION ----------------
def get_db():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="charan123",
        database="fitness_ai",
        autocommit=True
    )

# ---------------- GOOGLE SCOPES ----------------
SCOPES = [
    'https://www.googleapis.com/auth/fitness.activity.read',
    'https://www.googleapis.com/auth/fitness.heart_rate.read',
    'https://www.googleapis.com/auth/fitness.body.read'
]

# ---------------- HOME ----------------
@app.route("/")
def home():
    return redirect("/login")

# ---------------- REGISTER ----------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        db = get_db()
        cur = db.cursor()

        cur.execute("""
        INSERT INTO users(name,email,password,height,weight,goal,food_type,activity_level)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
        """,(
            request.form["name"],
            request.form["email"],
            request.form["password"],
            request.form["height"],
            request.form["weight"],
            request.form["goal"],
            request.form["food_type"],
            request.form["activity_level"]
        ))

        cur.close()
        db.close()
        return redirect("/login")

    return render_template("register.html")

# ---------------- LOGIN ----------------
@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        db = get_db()
        cur = db.cursor(dictionary=True)

        cur.execute(
            "SELECT * FROM users WHERE email=%s AND password=%s",
            (request.form["email"], request.form["password"])
        )

        user = cur.fetchone()
        cur.close()
        db.close()

        if user:
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            return redirect("/dashboard")

        return "Invalid Login"

    return render_template("login.html")

# ---------------- PROFILE ----------------
@app.route("/profile")
def profile():
    if "user_id" not in session:
        return redirect("/login")

    db = get_db()
    cur = db.cursor(dictionary=True)
    cur.execute("SELECT * FROM users WHERE id=%s",(session["user_id"],))
    user = cur.fetchone()

    cur.close()
    db.close()

    return render_template("profile.html", user=user)

# ---------------- GOOGLE LOGIN ----------------
@app.route("/google_login")
def google_login():

    if "user_id" not in session:
        return redirect("/login")

    db = get_db()
    cur = db.cursor(dictionary=True)
    cur.execute("SELECT google_token FROM users WHERE id=%s",
                (session["user_id"],))
    user = cur.fetchone()
    cur.close()
    db.close()

    # ✅ If token already exists, skip login
    if user["google_token"]:
        return redirect("/dashboard")

    flow = Flow.from_client_secrets_file(
        "client_secret.json",
        scopes=SCOPES,
        redirect_uri="http://127.0.0.1:5000/oauth2callback"
    )

    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true"
    )

    session["state"] = state
    return redirect(auth_url)

# ---------------- OAUTH CALLBACK ----------------
@app.route("/oauth2callback")
def oauth2callback():

    flow = Flow.from_client_secrets_file(
        "client_secret.json",
        scopes=SCOPES,
        state=session["state"],
        redirect_uri="http://127.0.0.1:5000/oauth2callback"
    )

    flow.fetch_token(authorization_response=request.url)
    credentials = flow.credentials

    # ✅ Save token in DB
    token_data = {
        "token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "token_uri": credentials.token_uri,
        "client_id": credentials.client_id,
        "client_secret": credentials.client_secret,
        "scopes": credentials.scopes
    }

    db = get_db()
    cur = db.cursor()
    cur.execute("UPDATE users SET google_token=%s WHERE id=%s",
                (json.dumps(token_data), session["user_id"]))
    cur.close()
    db.close()

    return redirect("/dashboard")

# ---------------- DASHBOARD ----------------
@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        return redirect("/login")

    db = get_db()
    cur = db.cursor(dictionary=True)
    cur.execute("SELECT * FROM users WHERE id=%s",(session["user_id"],))
    user = cur.fetchone()

    height_m = float(user["height"]) / 100
    weight = float(user["weight"])
    bmi = round(weight / (height_m*height_m),2)

    steps = 0
    heart_rate = 0

    weekly_steps = [0,0,0,0,0,0,0]
    weekly_heart = [0,0,0,0,0,0,0]

    if user["google_token"]:

        token_data = json.loads(user["google_token"])
        credentials = Credentials(**token_data)

        service = build('fitness','v1',credentials=credentials)

        now = datetime.now()
        week_ago = now - timedelta(days=7)

        body = {
            "aggregateBy":[
                {"dataTypeName":"com.google.step_count.delta"},
                {"dataTypeName":"com.google.heart_rate.bpm"}
            ],
            "bucketByTime":{"durationMillis":86400000},
            "startTimeMillis":int(week_ago.timestamp()*1000),
            "endTimeMillis":int(now.timestamp()*1000)
        }

        result = service.users().dataset().aggregate(
            userId="me",
            body=body
        ).execute()

        try:
            for i,bucket in enumerate(result["bucket"]):

                for dataset in bucket["dataset"]:

                    if dataset["point"]:

                        if "step_count" in dataset["dataSourceId"]:
                            weekly_steps[i] = dataset["point"][0]["value"][0]["intVal"]

                        if "heart_rate" in dataset["dataSourceId"]:
                            weekly_heart[i] = int(dataset["point"][0]["value"][0]["fpVal"])

            steps = weekly_steps[-1]
            heart_rate = weekly_heart[-1]

        except:
            pass

    cur.close()
    db.close()

    calories = int(steps * 0.04)
    protein = int(weight * 1.6)

    return render_template(
        "dashboard.html",
        name=session["name"],
        steps=steps,
        bmi=bmi,
        calories=calories,
        protein=protein,
        heart_rate=heart_rate,
        weekly_steps=weekly_steps,
        weekly_heart=weekly_heart
    )

    # ---------------- GOOGLE DATA ----------------
    if user["google_token"]:
        token_data = json.loads(user["google_token"])
        credentials = Credentials(**token_data)

        service = build('fitness', 'v1', credentials=credentials)

        now = datetime.now()
        midnight = datetime(now.year, now.month, now.day)

        body = {
            "aggregateBy": [
                {"dataTypeName": "com.google.step_count.delta"},
                {"dataTypeName": "com.google.heart_rate.bpm"}
            ],
            "bucketByTime": {"durationMillis": 86400000},
            "startTimeMillis": int(midnight.timestamp()*1000),
            "endTimeMillis": int(now.timestamp()*1000)
        }

        result = service.users().dataset().aggregate(
            userId="me",
            body=body
        ).execute()

        try:
            for dataset in result["bucket"][0]["dataset"]:
                if "step_count" in dataset["dataSourceId"] and dataset["point"]:
                    steps = dataset["point"][0]["value"][0]["intVal"]

                if "heart_rate" in dataset["dataSourceId"] and dataset["point"]:
                    heart_rate = int(dataset["point"][0]["value"][0]["fpVal"])
        except:
            pass

    cur.close()
    db.close()

    calories = int(steps * 0.04)
    protein = int(weight * 1.6)

    return render_template(
        "dashboard.html",
        name=session["name"],
        steps=steps,
        bmi=bmi,
        calories=calories,
        protein=protein,
        heart_rate=heart_rate
    )

# ---------------- AI NUTRITION ----------------
@app.route("/nutrition")
def nutrition():

    if "user_id" not in session:
        return redirect("/login")

    db = get_db()
    cur = db.cursor(dictionary=True)
    cur.execute("SELECT * FROM users WHERE id=%s",
                (session["user_id"],))
    user = cur.fetchone()

    weight = float(user["weight"])
    height = float(user["height"])
    goal = user["goal"]
    food_type = user["food_type"]
    activity = user["activity_level"]

    height_m = height / 100
    bmi = round(weight/(height_m*height_m),2)

    bmr = 10 * weight + 6.25 * height - 5 * 20 + 5

    activity_factor = {"Low":1.2,"Medium":1.5,"High":1.8}
    calories = bmr * activity_factor.get(activity,1.2)

    if goal == "Weight Loss":
        calories -= 400
    elif goal == "Weight Gain":
        calories += 400
    elif goal == "Muscle Gain":
        calories += 300

    protein = round(weight * 1.6)

    if food_type == "Vegetarian":
        breakfast = "Oats + Almonds + Milk"
        lunch = "Chapati + Dal + Veg"
        dinner = "Paneer + Salad"
        snacks = "Fruits + Nuts"
    else:
        breakfast = "Eggs + Toast"
        lunch = "Rice + Chicken"
        dinner = "Fish + Chapati"
        snacks = "Protein Shake"

    cur.close()
    db.close()

    return render_template(
        "nutrition.html",
        bmi=bmi,
        calories=int(calories),
        protein=protein,
        breakfast=breakfast,
        lunch=lunch,
        dinner=dinner,
        snacks=snacks
    )

# ---------------- LOGOUT ----------------
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

if __name__ == "__main__":
    app.run(debug=True)
