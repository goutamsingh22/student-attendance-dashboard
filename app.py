import os
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

from flask import Flask, flash, g, redirect, render_template, request, url_for

BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.environ.get("DATABASE_PATH", BASE_DIR / "attendance.db"))

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-attendance-key")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 5000")
    return g.db


def init_db():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE_PATH)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 5000")
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                roll_no TEXT NOT NULL COLLATE NOCASE UNIQUE,
                course TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('Present', 'Absent')),
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE(student_id, date),
                FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE
            )
            """
        )
        db.execute("CREATE INDEX IF NOT EXISTS idx_attendance_date ON attendance(date)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_attendance_student ON attendance(student_id)")
        db.commit()


@app.teardown_appcontext
def close_db(_exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def normalize_text(value, limit):
    return " ".join((value or "").split())[:limit]


def parse_date(value):
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed.isoformat()


def student_stats(rows):
    stats = []
    for row in rows:
        total = row["total_classes"] or 0
        present = row["present_count"] or 0
        absent = row["absent_count"] or 0
        percentage = round((present / total) * 100, 1) if total else 0.0
        stats.append(
            {
                "id": row["id"],
                "name": row["name"],
                "roll_no": row["roll_no"],
                "course": row["course"],
                "present_count": present,
                "absent_count": absent,
                "total_classes": total,
                "percentage": percentage,
            }
        )
    return stats


@app.get("/")
def index():
    db = get_db()
    rows = db.execute(
        """
        SELECT
            s.id,
            s.name,
            s.roll_no,
            s.course,
            SUM(CASE WHEN a.status = 'Present' THEN 1 ELSE 0 END) AS present_count,
            SUM(CASE WHEN a.status = 'Absent' THEN 1 ELSE 0 END) AS absent_count,
            COUNT(a.id) AS total_classes
        FROM students s
        LEFT JOIN attendance a ON a.student_id = s.id
        GROUP BY s.id
        ORDER BY s.name COLLATE NOCASE ASC, s.id ASC
        """
    ).fetchall()
    students = student_stats(rows)
    recent = db.execute(
        """
        SELECT a.id, a.date, a.status, a.note, s.name, s.roll_no, s.course
        FROM attendance a
        JOIN students s ON s.id = a.student_id
        ORDER BY a.date DESC, a.id DESC
        LIMIT 12
        """
    ).fetchall()
    summary = {
        "students": len(students),
        "records": sum(item["total_classes"] for item in students),
        "present": sum(item["present_count"] for item in students),
        "absent": sum(item["absent_count"] for item in students),
    }
    summary["average"] = (
        round(sum(item["percentage"] for item in students) / len(students), 1)
        if students
        else 0.0
    )
    return render_template(
        "index.html",
        students=students,
        recent=recent,
        summary=summary,
        today=date.today().isoformat(),
    )


@app.post("/students")
def add_student():
    name = normalize_text(request.form.get("name"), 80)
    roll_no = normalize_text(request.form.get("roll_no"), 30)
    course = normalize_text(request.form.get("course"), 60)

    if not name or not roll_no or not course:
        flash("Name, roll number, and course are required.", "error")
        return redirect(url_for("index"))

    db = get_db()
    existing = db.execute(
        "SELECT id FROM students WHERE roll_no = ? COLLATE NOCASE",
        (roll_no,),
    ).fetchone()
    if existing:
        flash("A student with that roll number already exists.", "error")
        return redirect(url_for("index"))

    db.execute(
        """
        INSERT INTO students (name, roll_no, course, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (name, roll_no, course, datetime.now(UTC).isoformat(timespec="seconds")),
    )
    db.commit()
    flash("Student added.", "success")
    return redirect(url_for("index"))


@app.post("/students/<int:student_id>/delete")
def delete_student(student_id):
    db = get_db()
    deleted = db.execute("DELETE FROM students WHERE id = ?", (student_id,)).rowcount
    db.commit()
    if deleted:
        flash("Student removed.", "success")
    else:
        flash("Student not found.", "error")
    return redirect(url_for("index"))


@app.post("/attendance")
def mark_attendance():
    student_id = request.form.get("student_id", type=int)
    attendance_date = parse_date(request.form.get("date", ""))
    status = request.form.get("status", "")
    note = normalize_text(request.form.get("note"), 120)

    if not student_id or not attendance_date:
        flash("Select a student and a valid date.", "error")
        return redirect(url_for("index"))
    if status not in {"Present", "Absent"}:
        flash("Attendance status must be Present or Absent.", "error")
        return redirect(url_for("index"))

    db = get_db()
    student = db.execute("SELECT id FROM students WHERE id = ?", (student_id,)).fetchone()
    if student is None:
        flash("Selected student was not found.", "error")
        return redirect(url_for("index"))

    db.execute(
        """
        INSERT INTO attendance (student_id, date, status, note, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(student_id, date) DO UPDATE SET
            status = excluded.status,
            note = excluded.note
        """,
        (
            student_id,
            attendance_date,
            status,
            note,
            datetime.now(UTC).isoformat(timespec="seconds"),
        ),
    )
    db.commit()
    flash("Attendance saved.", "success")
    return redirect(url_for("index", date=attendance_date))


@app.get("/students/<int:student_id>")
def student_detail(student_id):
    db = get_db()
    row = db.execute(
        """
        SELECT
            s.id,
            s.name,
            s.roll_no,
            s.course,
            SUM(CASE WHEN a.status = 'Present' THEN 1 ELSE 0 END) AS present_count,
            SUM(CASE WHEN a.status = 'Absent' THEN 1 ELSE 0 END) AS absent_count,
            COUNT(a.id) AS total_classes
        FROM students s
        LEFT JOIN attendance a ON a.student_id = s.id
        WHERE s.id = ?
        GROUP BY s.id
        """,
        (student_id,),
    ).fetchone()
    if row is None:
        flash("Student not found.", "error")
        return redirect(url_for("index"))

    student = student_stats([row])[0]
    records = db.execute(
        """
        SELECT id, date, status, note
        FROM attendance
        WHERE student_id = ?
        ORDER BY date DESC, id DESC
        """,
        (student_id,),
    ).fetchall()
    return render_template("student.html", student=student, records=records)


@app.post("/attendance/<int:record_id>/delete")
def delete_attendance(record_id):
    db = get_db()
    record = db.execute(
        "SELECT student_id FROM attendance WHERE id = ?",
        (record_id,),
    ).fetchone()
    if record is None:
        flash("Attendance record not found.", "error")
        return redirect(url_for("index"))

    db.execute("DELETE FROM attendance WHERE id = ?", (record_id,))
    db.commit()
    flash("Attendance record deleted.", "success")
    return redirect(url_for("student_detail", student_id=record["student_id"]))


@app.get("/health")
def health():
    get_db().execute("SELECT 1").fetchone()
    return {"status": "ok"}


init_db()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), debug=True)
