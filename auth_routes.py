from functools import wraps
from datetime import date
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from db import get_connection

auth_bp = Blueprint("auth", __name__)


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("יש להתחבר למערכת כדי להמשיך.", "warning")
            return redirect(url_for("auth.login"))
        return view_func(*args, **kwargs)
    return wrapped


def roles_required(*allowed_roles):
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(*args, **kwargs):
            if session.get("role") not in allowed_roles:
                flash("אין לך הרשאה לצפות בעמוד זה.", "danger")
                return redirect(url_for("auth.login"))
            return view_func(*args, **kwargs)
        return wrapped
    return decorator


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_connection()
        try:
            cur = conn.cursor(dictionary=True)
            cur.execute(
                """
                SELECT u.id_number, u.full_name, u.password,
                       CASE WHEN m.id_number IS NOT NULL THEN 1 ELSE 0 END AS is_manager,
                       t.id_number AS trainee_id, t.is_approved
                FROM users u
                LEFT JOIN managers m ON m.id_number = u.id_number
                LEFT JOIN trainees t ON t.id_number = u.id_number
                WHERE u.email = %s
                """,
                (email,),
            )
            user = cur.fetchone()
        finally:
            cur.close()
            conn.close()

        if not user or not check_password_hash(user["password"], password):
            flash("אימייל או סיסמה שגויים.", "danger")
            return render_template("login.html")

        if user["is_manager"]:
            role = "manager"
        elif user["trainee_id"] is not None:
            if not user["is_approved"]:
                flash("החשבון שלך ממתין לאישור מנהל לפני כניסה למערכת.", "info")
                return render_template("login.html")
            role = "trainee"
        else:
            flash("למשתמש לא מוגדר תפקיד במערכת.", "danger")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id_number"]
        session["full_name"] = user["full_name"]
        session["role"] = role

        if role == "manager":
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("trainee.dashboard"))

    return render_template("login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        id_number = request.form.get("id_number", "").strip()
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip()
        birth_date = request.form.get("birth_date", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        city = request.form.get("city", "").strip()
        street = request.form.get("street", "").strip()
        house_number = request.form.get("house_number", "").strip()
        health_decl = 1 if request.form.get("health_declaration") == "on" else 0

        if not all([id_number, full_name, phone, birth_date, email, city, street, house_number]) or len(password) < 6:
            flash("יש למלא את כל השדות וסיסמה באורך 6 תווים לפחות.", "danger")
            return render_template("register.html")

        password_hash = generate_password_hash(password)
        conn = get_connection()
        try:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO users (id_number, full_name, phone, birth_date, email, password)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (id_number, full_name, phone, birth_date, email, password_hash),
            )
            cur.execute(
                """
                INSERT INTO trainees (id_number, city, street, house_number, registration_date, health_declaration, is_approved)
                VALUES (%s, %s, %s, %s, %s, %s, FALSE)
                """,
                (id_number, city, street, house_number, date.today(), health_decl),
            )
            conn.commit()
            flash("ההרשמה נקלטה. החשבון יופעל לאחר אישור מנהל.", "success")
            return redirect(url_for("auth.login"))
        except Exception:
            conn.rollback()
            flash("תעודת הזהות או האימייל כבר קיימים במערכת.", "danger")
        finally:
            cur.close()
            conn.close()

    return render_template("register.html")


@auth_bp.route("/logout")
def logout():
    session.clear()
    flash("התנתקת בהצלחה.", "info")
    return redirect(url_for("auth.login"))
