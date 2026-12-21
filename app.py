import os
from flask import Flask
from db import get_db_connection

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-in-azure")


@app.route("/")
def home():
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT workout_id, workout_date, slot_id, trainer_id "
            "FROM workouts ORDER BY workout_id LIMIT 1"
        )
        row = cursor.fetchone()
        if row is None:
            return "החיבור הצליח, אך הטבלה workouts ריקה."
        return (
            f"החיבור ל-MySQL הצליח! שורה לדוגמה מ-workouts: "
            f"workout_id={row[0]}, workout_date={row[1]}, "
            f"slot_id={row[2]}, trainer_id={row[3]}"
        )
    except Exception:
        app.logger.exception("Database connection failed")
        return "שגיאה בחיבור למסד הנתונים. בדקי את הלוגים ואת משתני הסביבה.", 500
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None and conn.is_connected():
            conn.close()


if __name__ == "__main__":
    app.run(debug=True)
