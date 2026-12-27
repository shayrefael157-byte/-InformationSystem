from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from auth_routes import roles_required
from db import get_connection

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@roles_required("manager")
def dashboard():
    conn = get_connection()
    try:
        cur = conn.cursor(dictionary=True)

        cur.execute(
            """
            SELECT u.id_number, u.full_name, u.email, t.registration_date, t.health_declaration
            FROM trainees t
            JOIN users u ON u.id_number = t.id_number
            WHERE t.is_approved = FALSE
            ORDER BY t.registration_date DESC, u.full_name
            """
        )
        pending_trainees = cur.fetchall()

        cur.execute(
            """
            SELECT u.id_number, u.full_name, u.email, t.is_approved, t.health_declaration,
                   sp.plan_name, sp.start_date, sp.end_date,
                   CASE
                       WHEN sp.purchase_id IS NOT NULL AND sp.end_date >= CURDATE() THEN 'פעיל'
                       WHEN sp.purchase_id IS NOT NULL THEN 'פג תוקף'
                       ELSE 'ללא מנוי'
                   END AS subscription_status
            FROM trainees t
            JOIN users u ON u.id_number = t.id_number
            LEFT JOIN subscription_purchases sp ON sp.purchase_id = (
                SELECT sp2.purchase_id
                FROM subscription_purchases sp2
                WHERE sp2.trainee_id = t.id_number
                ORDER BY sp2.end_date DESC, sp2.purchase_id DESC
                LIMIT 1
            )
            ORDER BY t.is_approved DESC, u.full_name
            """
        )
        subscribers = cur.fetchall()

        cur.execute("SELECT plan_name, duration_months, current_price FROM subscription_plans ORDER BY duration_months")
        plans = cur.fetchall()

        cur.execute("SELECT id_number, full_name, phone, removal_date FROM trainers ORDER BY removal_date IS NOT NULL, full_name")
        trainers = cur.fetchall()

        cur.execute(
            """
            SELECT type_name, difficulty_level, max_participants, price
            FROM special_workout_types
            ORDER BY type_name
            """
        )
        special_types = cur.fetchall()

        cur.execute("SELECT slot_id, day_of_week, start_time, slot_category FROM fixed_slots ORDER BY slot_id")
        slots = cur.fetchall()

        cur.execute(
            """
            SELECT w.workout_id, w.workout_date, fs.day_of_week, fs.start_time, fs.slot_category,
                   tr.full_name AS trainer_name, sw.type_name AS special_type_name
            FROM workouts w
            JOIN fixed_slots fs ON fs.slot_id = w.slot_id
            JOIN trainers tr ON tr.id_number = w.trainer_id
            LEFT JOIN special_workouts sw ON sw.workout_id = w.workout_id
            ORDER BY w.workout_date DESC, fs.start_time DESC
            LIMIT 100
            """
        )
        scheduled_workouts = cur.fetchall()
    finally:
        cur.close()
        conn.close()

    return render_template(
        "admin_dashboard.html",
        pending_trainees=pending_trainees,
        subscribers=subscribers,
        plans=plans,
        trainers=trainers,
        special_types=special_types,
        slots=slots,
        scheduled_workouts=scheduled_workouts,
    )


@admin_bp.route("/trainees/<trainee_id>/approve", methods=["POST"])
@roles_required("manager")
def approve_trainee(trainee_id):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE trainees SET is_approved = TRUE WHERE id_number = %s", (trainee_id,))
        conn.commit()
        flash("המתאמן אושר בהצלחה.", "success")
    finally:
        cur.close()
        conn.close()
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/plans/price", methods=["POST"])
@roles_required("manager")
def update_plan_price():
    plan_name = request.form.get("plan_name", "").strip()
    new_price = request.form.get("current_price", type=float)
    if not plan_name or new_price is None or new_price < 0:
        flash("מחיר מסלול לא תקין.", "danger")
        return redirect(url_for("admin.dashboard"))

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE subscription_plans SET current_price = %s WHERE plan_name = %s",
            (new_price, plan_name),
        )
        conn.commit()
        flash("מחיר המסלול עודכן.", "success")
    finally:
        cur.close()
        conn.close()
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/special-types/upsert", methods=["POST"])
@roles_required("manager")
def upsert_special_type():
    type_name = request.form.get("type_name", "").strip()
    difficulty_level = request.form.get("difficulty_level", type=int)
    max_participants = request.form.get("max_participants", type=int)
    price = request.form.get("price", type=float)

    if not type_name or difficulty_level is None or max_participants is None or price is None:
        flash("יש למלא את כל שדות סוג האימון המיוחד.", "danger")
        return redirect(url_for("admin.dashboard"))

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO special_workout_types (type_name, difficulty_level, max_participants, price)
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                difficulty_level = VALUES(difficulty_level),
                max_participants = VALUES(max_participants),
                price = VALUES(price)
            """,
            (type_name, difficulty_level, max_participants, price),
        )
        conn.commit()
        flash("סוג האימון המיוחד נשמר/עודכן.", "success")
    finally:
        cur.close()
        conn.close()
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/trainers/add", methods=["POST"])
@roles_required("manager")
def add_trainer():
    id_number = request.form.get("id_number", "").strip()
    full_name = request.form.get("full_name", "").strip()
    phone = request.form.get("phone", "").strip()
    birth_date = request.form.get("birth_date", "").strip()
    if not all([id_number, full_name, phone, birth_date]):
        flash("יש למלא את כל פרטי המאמן.", "danger")
        return redirect(url_for("admin.dashboard"))

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO trainers (id_number, full_name, phone, birth_date, removal_date) VALUES (%s, %s, %s, %s, NULL)",
            (id_number, full_name, phone, birth_date),
        )
        conn.commit()
        flash("מאמן נוסף למערכת.", "success")
    finally:
        cur.close()
        conn.close()
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/trainers/<trainer_id>/remove", methods=["POST"])
@roles_required("manager")
def remove_trainer(trainer_id):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE trainers SET removal_date = CURDATE() WHERE id_number = %s AND removal_date IS NULL", (trainer_id,))
        conn.commit()
        flash("המאמן סומן כמוסר מהרשימה הפעילה.", "info")
    finally:
        cur.close()
        conn.close()
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/certifications/add", methods=["POST"])
@roles_required("manager")
def add_certification():
    trainer_id = request.form.get("trainer_id", "").strip()
    type_name = request.form.get("type_name", "").strip()
    if not trainer_id or not type_name:
        flash("יש לבחור מאמן וסוג אימון מיוחד.", "danger")
        return redirect(url_for("admin.dashboard"))

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT IGNORE INTO trainer_certifications (trainer_id, type_name) VALUES (%s, %s)",
            (trainer_id, type_name),
        )
        conn.commit()
        flash("ההסמכה עודכנה.", "success")
    finally:
        cur.close()
        conn.close()
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/workouts/add", methods=["POST"])
@roles_required("manager")
def add_workout():
    workout_date = request.form.get("workout_date", "").strip()
    slot_id = request.form.get("slot_id", type=int)
    trainer_id = request.form.get("trainer_id", "").strip()
    manager_id = session["user_id"]
    type_name = request.form.get("type_name", "").strip()

    conn = get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT slot_category FROM fixed_slots WHERE slot_id = %s", (slot_id,))
        slot = cur.fetchone()
        if not slot:
            flash("מועד קבוע לא תקין.", "danger")
            return redirect(url_for("admin.dashboard"))

        if slot["slot_category"] == "Special":
            cur.execute(
                "SELECT 1 FROM trainer_certifications WHERE trainer_id = %s AND type_name = %s",
                (trainer_id, type_name),
            )
            if not cur.fetchone():
                flash("למאמן אין הסמכה לסוג האימון המיוחד שנבחר.", "warning")
                return redirect(url_for("admin.dashboard"))

        cur.execute(
            """
            INSERT INTO workouts (workout_date, slot_id, trainer_id, manager_id)
            VALUES (%s, %s, %s, %s)
            """,
            (workout_date, slot_id, trainer_id, manager_id),
        )
        workout_id = cur.lastrowid

        if slot["slot_category"] == "Regular":
            cur.execute("INSERT INTO regular_workouts (workout_id) VALUES (%s)", (workout_id,))
        else:
            cur.execute(
                "INSERT INTO special_workouts (workout_id, type_name) VALUES (%s, %s)",
                (workout_id, type_name),
            )
        conn.commit()
        flash("אימון חדש שובץ בהצלחה.", "success")
    finally:
        cur.close()
        conn.close()
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/reports")
@roles_required("manager")
def reports():
    conn = get_connection()
    try:
        cur = conn.cursor(dictionary=True)

        cur.execute(
            """
            SELECT fs.day_of_week, fs.start_time, fs.slot_category,
                   COUNT(DISTINCT w.workout_id) AS completed_workouts,
                   COALESCE(ROUND(COUNT(r.trainee_id) / NULLIF(COUNT(DISTINCT w.workout_id), 0), 2), 0) AS avg_participants_per_workout
            FROM fixed_slots fs
            LEFT JOIN workouts w
                ON fs.slot_id = w.slot_id
                AND ADDTIME(TIMESTAMP(w.workout_date, fs.start_time), '01:00:00') <= NOW()
            LEFT JOIN workout_registrations r
                ON w.workout_id = r.workout_id AND r.status = 'Active'
            GROUP BY fs.slot_id, fs.day_of_week, fs.start_time, fs.slot_category
            ORDER BY avg_participants_per_workout DESC, completed_workouts DESC
            """
        )
        report_1 = cur.fetchall()

        cur.execute(
            """
            SELECT
                CASE
                    WHEN TIMESTAMPDIFF(YEAR, u.birth_date, CURDATE()) <= 25 THEN 'Up to 25'
                    WHEN TIMESTAMPDIFF(YEAR, u.birth_date, CURDATE()) BETWEEN 26 AND 35 THEN '26-35'
                    WHEN TIMESTAMPDIFF(YEAR, u.birth_date, CURDATE()) BETWEEN 36 AND 45 THEN '36-45'
                    WHEN TIMESTAMPDIFF(YEAR, u.birth_date, CURDATE()) BETWEEN 46 AND 55 THEN '46-55'
                    ELSE '56 and above'
                END AS age_group,
                COUNT(DISTINCT r.trainee_id) AS unique_trainees,
                COUNT(*) AS total_active_registrations,
                COUNT(CASE WHEN sw.workout_id IS NOT NULL THEN 1 END) AS special_workout_registrations,
                COUNT(CASE WHEN fs.start_time < '12:00:00' THEN 1 END) AS morning_registrations,
                COUNT(CASE WHEN fs.start_time >= '12:00:00' AND fs.start_time < '17:00:00' THEN 1 END) AS afternoon_registrations,
                COUNT(CASE WHEN fs.start_time >= '17:00:00' THEN 1 END) AS evening_registrations,
                COALESCE(SUM(r.amount_paid), 0) AS total_additional_payments
            FROM workout_registrations r
            INNER JOIN users u ON r.trainee_id = u.id_number
            INNER JOIN workouts w ON r.workout_id = w.workout_id
            INNER JOIN fixed_slots fs ON w.slot_id = fs.slot_id
            LEFT JOIN special_workouts sw ON w.workout_id = sw.workout_id
            WHERE r.status = 'Active'
              AND ADDTIME(TIMESTAMP(w.workout_date, fs.start_time), '01:00:00') <= NOW()
            GROUP BY age_group
            ORDER BY MIN(TIMESTAMPDIFF(YEAR, u.birth_date, CURDATE()))
            """
        )
        report_2 = cur.fetchall()

        cur.execute(
            """
            SELECT t.id_number AS trainer_id, t.full_name AS trainer_name,
                   COUNT(DISTINCT rw.workout_id) AS regular_workouts_delivered,
                   COUNT(CASE WHEN rw.workout_id IS NOT NULL AND r.trainee_id IS NOT NULL THEN 1 END) AS active_registrations_regular,
                   COUNT(DISTINCT sw.workout_id) AS special_workouts_delivered,
                   COUNT(CASE WHEN sw.workout_id IS NOT NULL AND r.trainee_id IS NOT NULL THEN 1 END) AS active_registrations_special
            FROM trainers t
            INNER JOIN workouts w ON t.id_number = w.trainer_id
            INNER JOIN fixed_slots fs ON w.slot_id = fs.slot_id
            LEFT JOIN regular_workouts rw ON w.workout_id = rw.workout_id
            LEFT JOIN special_workouts sw ON w.workout_id = sw.workout_id
            LEFT JOIN workout_registrations r ON w.workout_id = r.workout_id AND r.status = 'Active'
            WHERE ADDTIME(TIMESTAMP(w.workout_date, fs.start_time), '01:00:00') <= NOW()
            GROUP BY t.id_number, t.full_name
            HAVING COUNT(DISTINCT w.workout_id) >= 1
            ORDER BY (COUNT(DISTINCT rw.workout_id) + COUNT(DISTINCT sw.workout_id)) DESC
            """
        )
        report_3 = cur.fetchall()

        cur.execute(
            """
            SELECT u.id_number AS trainee_id, u.full_name AS trainee_name,
                   DATE_FORMAT(w.workout_date, '%Y-%m') AS workout_month,
                   COUNT(CASE WHEN r.status = 'Active' THEN 1 END) AS active_special_registrations,
                   COUNT(CASE WHEN r.status = 'Active' AND r.amount_paid = 0 THEN 1 END) AS free_active_registrations,
                   COUNT(CASE WHEN r.amount_paid > 0 THEN 1 END) AS paid_registrations_including_cancelled,
                   COALESCE(SUM(r.amount_paid), 0) AS total_additional_payment
            FROM workout_registrations r
            INNER JOIN special_workouts sw ON r.workout_id = sw.workout_id
            INNER JOIN workouts w ON sw.workout_id = w.workout_id
            INNER JOIN fixed_slots fs ON w.slot_id = fs.slot_id
            INNER JOIN users u ON r.trainee_id = u.id_number
            WHERE ADDTIME(TIMESTAMP(w.workout_date, fs.start_time), '01:00:00') <= NOW()
            GROUP BY u.id_number, u.full_name, DATE_FORMAT(w.workout_date, '%Y-%m')
            ORDER BY workout_month DESC, total_additional_payment DESC, active_special_registrations DESC
            """
        )
        report_4 = cur.fetchall()

        cur.execute(
            """
            SELECT w.workout_date,
                   COUNT(DISTINCT w.workout_id) AS completed_workouts,
                   COUNT(CASE WHEN r.status = 'Active' THEN 1 END) AS active_registrations,
                   COUNT(CASE WHEN r.status = 'Cancelled' THEN 1 END) AS cancelled_registrations,
                   COALESCE(SUM(r.amount_paid), 0) AS total_additional_payments
            FROM workouts w
            INNER JOIN fixed_slots fs ON w.slot_id = fs.slot_id
            LEFT JOIN workout_registrations r ON w.workout_id = r.workout_id
            WHERE ADDTIME(TIMESTAMP(w.workout_date, fs.start_time), '01:00:00') <= NOW()
            GROUP BY w.workout_date
            ORDER BY w.workout_date DESC
            """
        )
        report_5 = cur.fetchall()
    finally:
        cur.close()
        conn.close()

    return render_template(
        "admin_reports.html",
        report_1=report_1,
        report_2=report_2,
        report_3=report_3,
        report_4=report_4,
        report_5=report_5,
    )
