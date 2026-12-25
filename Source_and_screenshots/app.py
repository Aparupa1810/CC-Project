import os, re, secrets, sqlite3, smtplib, time
from email.message import EmailMessage
from functools import wraps
from flask import Flask, g, request, session, redirect, url_for, flash, abort, render_template
from jinja2 import DictLoader
from werkzeug.security import generate_password_hash as hashpw, check_password_hash as checkpw
from templates import PAGES

app = Flask(__name__)
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("HTTPS") == "1", PERMANENT_SESSION_LIFETIME=1800)
app.jinja_loader = DictLoader(PAGES)
DB = os.getenv("DB_PATH", "users.db")

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close(_):
    if "db" in g: g.db.close()

with sqlite3.connect(DB) as c:
    c.execute("""CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL,
      email TEXT UNIQUE NOT NULL, password TEXT NOT NULL, verified INTEGER DEFAULT 0,
      otp TEXT, otp_expires REAL, otp_sent REAL, attempts INTEGER DEFAULT 0,
      version INTEGER DEFAULT 0, last_login TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)""")

def run(sql, *args):
    cur = db().execute(sql, args); db().commit(); return cur

def find(email):
    return run("SELECT * FROM users WHERE email=?", email).fetchone()

def send_otp(user):
    if user["otp_sent"] and time.time() - user["otp_sent"] < 60:
        return  # one code per minute
    code = f"{secrets.randbelow(10**6):06d}"
    run("UPDATE users SET otp=?, otp_expires=?, otp_sent=?, attempts=0 WHERE id=?",
        hashpw(code), time.time() + 600, time.time(), user["id"])
    text = f"Your code is {code}. It expires in 10 minutes."
    if not os.getenv("SMTP_HOST"):  # demo mode
        with open("outbox.log", "a") as f: f.write(f"{user['email']} {code}\n")
        print(f"[demo email] to {user['email']}: {text}")
        return
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = "Your code", os.environ["SMTP_USER"], user["email"]
    m.set_content(text)
    with smtplib.SMTP(os.environ["SMTP_HOST"], 587, timeout=10) as s:
        s.starttls(); s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"]); s.send_message(m)

def check_otp(user, code):
    if not user or not user["otp"] or time.time() > user["otp_expires"] or user["attempts"] >= 5:
        return False
    run("UPDATE users SET attempts=attempts+1 WHERE id=?", user["id"])
    return checkpw(user["otp"], code)

def weak(pw, confirm):
    if len(pw) < 8 or not re.search("[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Use at least 8 characters with a letter and a number."
    if pw != confirm: return "The passwords do not match."

@app.before_request
def csrf():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and not secrets.compare_digest(
            request.form.get("csrf", "").encode(), session["csrf"].encode()):
        abort(400)

def login_required(view):
    @wraps(view)
    def inner(*a, **k):
        u = run("SELECT * FROM users WHERE id=?", session.get("uid")).fetchone()
        if not u or u["version"] != session.get("v"):
            session.clear(); flash("Log in to continue."); return redirect(url_for("login"))
        g.user = u
        return view(*a, **k)
    return inner

@app.route("/")
def home():
    return redirect(url_for("dashboard" if "uid" in session else "login"))

@app.route("/register", methods=["GET", "POST"])
def register():
    f = request.form
    if request.method == "POST":
        name, email, pw = f["name"].strip(), f["email"].strip().lower(), f["password"]
        error = weak(pw, f["confirm"])
        if not 2 <= len(name) <= 60: error = "Enter a name of 2 to 60 characters."
        elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email): error = "Enter a valid email address."
        elif find(email): error = "That email is already registered. Log in or reset your password."
        if not error:
            try:
                run("INSERT INTO users(name,email,password) VALUES(?,?,?)", name, email, hashpw(pw))
            except sqlite3.IntegrityError:
                error = "That email is already registered."
            else:
                send_otp(find(email)); session["pending"] = email
                flash("We sent a 6-digit code to your email.")
                return redirect(url_for("verify"))
        flash(error)
    return render_template("register", f=f)

@app.route("/verify", methods=["GET", "POST"])
def verify():
    email = session.get("pending")
    if not email: return redirect(url_for("login"))
    if request.method == "POST":
        u = find(email)
        if check_otp(u, request.form["code"].strip()):
            run("UPDATE users SET verified=1, otp=NULL WHERE id=?", u["id"])
            session.pop("pending"); flash("Email verified. You can now log in.")
            return redirect(url_for("login"))
        flash("That code is wrong or expired. Log in again to request a new one.")
    return render_template("verify")

@app.route("/login", methods=["GET", "POST"])
def login():
    f = request.form
    if request.method == "POST":
        u = find(f["email"].strip().lower())
        if not u or not checkpw(u["password"], f["password"]):
            flash("Email or password is incorrect.")
        elif not u["verified"]:
            send_otp(u); session["pending"] = u["email"]; flash("Verify your email first.")
            return redirect(url_for("verify"))
        else:
            session.clear(); session.permanent = True
            session.update(uid=u["id"], v=u["version"], previous=u["last_login"])
            run("UPDATE users SET last_login=datetime('now') WHERE id=?", u["id"])
            return redirect(url_for("dashboard"))
    return render_template("login", f=f)

@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        u = find(email)
        if u: send_otp(u)
        session["reset"] = email
        flash("If that account exists, a code has been sent.")
        return redirect(url_for("reset"))
    return render_template("forgot")

@app.route("/reset", methods=["GET", "POST"])
def reset():
    if "reset" not in session: return redirect(url_for("forgot"))
    f = request.form
    if request.method == "POST":
        error = weak(f["password"], f["confirm"])
        u = find(session["reset"])
        if not error and check_otp(u, f["code"].strip()):
            run("UPDATE users SET password=?, verified=1, otp=NULL, version=version+1 WHERE id=?",
                hashpw(f["password"]), u["id"])
            session.pop("reset"); flash("Password changed. Log in with your new password.")
            return redirect(url_for("login"))
        flash(error or "That code is wrong or expired.")
    return render_template("reset")

@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard", u=g.user, previous=session.get("previous"))

@app.post("/logout")
def logout():
    session.clear(); flash("You have logged out.")
    return redirect(url_for("login"))

if __name__ == "__main__":
    app.run(port=5000)
