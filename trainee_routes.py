from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from auth_routes import roles_required
from db import get_connection

trainee_bp = Blueprint("trainee", __name__, url_prefix="/trainee")


@trainee_bp.route("/dashboard")
@roles_required("trainee")
def dashboard():
    trainee_id = session["user_id"]
    conn = get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT u.id_number, u.full_name, u.email, t.health_declaration, t.is_approved
            FROM users u
            JOIN trainees t ON t.id_number = u.id_number
            WHERE u.id_number = %s
            """,
            (trainee_id,),
        )
        user = cur.fetchone()

        cur.execute(
            """
            SELECT purchase_id, plan_name, purchase_date, amount_paid, start_date, end_date
            FROM subscription_purchases
            WHERE trainee_id = %s
            ORDER BY end_date DESC
            """,
            (trainee_id,),
        )
        purchases = cur.fetchall()

        cur.execute(
            """
            SELECT plan_name, duration_months, current_price
            FROM subscription_plans
            ORDER BY duration_months
            """
        )
        plans = cur.fetchall()
    finally:
        cur.close()
        conn.close()

    return render_template("trainee_dashboard.html", user=user, purchases=purchases, plans=plans)


@trainee_bp.route("/subscribe", methods=["POST"])
@roles_required("trainee")
def subscribe():
    trainee_id = session["user_id"]
    plan_name = request.form.get("plan_name", "").strip()

    conn = get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT plan_name, duration_months, current_price FROM subscription_plans WHERE plan_name = %s",
            (plan_name,),
        )
        plan = cur.fetchone()
        if not plan:
            flash("מסלול מנוי לא תקין.", "danger")
            return redirect(url_for("trainee.dashboard"))

        cur.execute(
            """
            INSERT INTO subscription_purchases
                (trainee_id, plan_name, purchase_date, amount_paid, start_date, end_date)
            VALUES (%s, %s, NOW(), %s, CURDATE(), DATE_ADD(CURDATE(), INTERVAL %s MONTH))
            """,
            (trainee_id, plan["plan_name"], plan["current_price"], plan["duration_months"]),
        )
        conn.commit()
        flash("המנוי נרכש והופעל בהצלחה.", "success")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("trainee.dashboard"))


@trainee_bp.route("/schedule")
@roles_required("trainee")
def schedule():
    trainee_id = session["user_id"]
    conn = get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT w.workout_id, w.workout_date, fs.day_of_week, fs.start_time, fs.slot_category,
                   tr.full_name AS trainer_name,
                   sw.type_name AS special_type,
                   COALESCE(swt.price, 0) AS special_price,
                   CASE WHEN sw.workout_id IS NOT NULL THEN swt.max_participants ELSE 20 END AS capacity,
                   (SELECT COUNT(*) FROM workout_registrations wr2
                    WHERE wr2.workout_id = w.workout_id AND wr2.status = 'Active') AS active_count,
                   wr.status AS reg_status
            FROM workouts w
            JOIN fixed_slots fs ON fs.slot_id = w.slot_id
            JOIN trainers tr ON tr.id_number = w.trainer_id
            LEFT JOIN special_workouts sw ON sw.workout_id = w.workout_id
            LEFT JOIN special_workout_types swt ON swt.type_name = sw.type_name
            LEFT JOIN workout_registrations wr ON wr.workout_id = w.workout_id AND wr.trainee_id = %s
            WHERE w.workout_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 14 DAY)
            ORDER BY w.workout_date, fs.start_time
            """,
            (trainee_id,),
        )
        workouts = cur.fetchall()
    finally:
        cur.close()
        conn.close()

    return render_template("trainee_schedule.html", workouts=workouts)


@trainee_bp.route("/book/<int:workout_id>", methods=["POST"])
@roles_required("trainee")
def book_workout(workout_id):
    trainee_id = session["user_id"]
    confirm_paid = request.form.get("confirm_paid") == "1"

    conn = get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT health_declaration, is_approved FROM trainees WHERE id_number = %s",
            (trainee_id,),
        )
        trainee = cur.fetchone()
        if not trainee or not trainee["is_approved"] or not trainee["health_declaration"]:
            flash("נדרשים חשבון מאושר והצהרת בריאות חתומה לפני הרשמה.", "warning")
            return redirect(url_for("trainee.schedule"))

        cur.execute(
            """
            SELECT purchase_id FROM subscription_purchases
            WHERE trainee_id = %s AND CURDATE() BETWEEN start_date AND end_date
            LIMIT 1
            """,
            (trainee_id,),
        )
        if not cur.fetchone():
            flash("אין לך מנוי פעיל בתוקף.", "warning")
            return redirect(url_for("trainee.schedule"))

        cur.execute(
            """
            SELECT w.workout_id, w.workout_date, fs.slot_category,
                   sw.type_name AS special_type,
                   COALESCE(swt.price, 0) AS special_price,
                   CASE WHEN sw.workout_id IS NOT NULL THEN swt.max_participants ELSE 20 END AS capacity
            FROM workouts w
            JOIN fixed_slots fs ON fs.slot_id = w.slot_id
            LEFT JOIN special_workouts sw ON sw.workout_id = w.workout_id
            LEFT JOIN special_workout_types swt ON swt.type_name = sw.type_name
            WHERE w.workout_id = %s
            """,
            (workout_id,),
        )
        workout = cur.fetchone()
        if not workout:
            flash("האימון לא נמצא.", "danger")
            return redirect(url_for("trainee.schedule"))

        cur.execute(
            "SELECT status FROM workout_registrations WHERE trainee_id = %s AND workout_id = %s",
            (trainee_id, workout_id),
        )
        if cur.fetchone():
            flash("לא ניתן להירשם מחדש לאימון שכבר נרשמת אליו או בוטל.", "warning")
            return redirect(url_for("trainee.schedule"))

        cur.execute(
            "SELECT COUNT(*) AS cnt FROM workout_registrations WHERE workout_id = %s AND status = 'Active'",
            (workout_id,),
        )
        if cur.fetchone()["cnt"] >= workout["capacity"]:
            flash("האימון מלא.", "warning")
            return redirect(url_for("trainee.schedule"))

        workout_dt = datetime.strptime(str(workout["workout_date"]), "%Y-%m-%d").date()

        if workout["slot_category"] == "Regular":
            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM workout_registrations wr
                JOIN workouts w ON w.workout_id = wr.workout_id
                JOIN fixed_slots fs ON fs.slot_id = w.slot_id
                WHERE wr.trainee_id = %s AND wr.status = 'Active' AND fs.slot_category = 'Regular'
                  AND YEARWEEK(w.workout_date, 1) = YEARWEEK(%s, 1)
                """,
                (trainee_id, workout_dt),
            )
            if cur.fetchone()["cnt"] >= 3:
                flash("הגעת למכסת 3 אימונים רגילים באותו שבוע.", "warning")
                return redirect(url_for("trainee.schedule"))
            amount_paid = 0.0
        else:
            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM workout_registrations wr
                JOIN workouts w ON w.workout_id = wr.workout_id
                JOIN fixed_slots fs ON fs.slot_id = w.slot_id
                WHERE wr.trainee_id = %s AND wr.status = 'Active' AND fs.slot_category = 'Special'
                  AND YEAR(w.workout_date) = YEAR(%s) AND MONTH(w.workout_date) = MONTH(%s)
                """,
                (trainee_id, workout_dt, workout_dt),
            )
            active_specials = cur.fetchone()["cnt"]
            if active_specials < 2:
                amount_paid = 0.0
            else:
                if not confirm_paid:
                    flash("ניצלת 2 אימונים מיוחדים חינמיים החודש. יש לאשר תשלום עבור האימון השלישי ומעלה.", "info")
                    return redirect(url_for("trainee.schedule"))
                amount_paid = float(workout["special_price"])

        cur.execute(
            """
            INSERT INTO workout_registrations (trainee_id, workout_id, registration_time, status, amount_paid)
            VALUES (%s, %s, NOW(), 'Active', %s)
            """,
            (trainee_id, workout_id, amount_paid),
        )
        conn.commit()
        flash("ההרשמה לאימון בוצעה בהצלחה.", "success")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("trainee.schedule"))


@trainee_bp.route("/cancel/<int:workout_id>", methods=["POST"])
@roles_required("trainee")
def cancel_workout(workout_id):
    trainee_id = session["user_id"]
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE workout_registrations
            SET status = 'Cancelled'
            WHERE trainee_id = %s AND workout_id = %s AND status = 'Active'
            """,
            (trainee_id, workout_id),
        )
        conn.commit()
        flash("ההרשמה בוטלה.", "info")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("trainee.schedule"))
