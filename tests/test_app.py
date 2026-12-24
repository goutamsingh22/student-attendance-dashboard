import gc
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import app as app_module


class AttendanceDashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        app_module.app.config["TESTING"] = True
        app_module.app.config["SECRET_KEY"] = "test-secret"
        app_module.DATABASE_PATH = Path(self.tmp.name) / "test-attendance.db"
        app_module.init_db()
        self.client = app_module.app.test_client()

    def tearDown(self):
        try:
            with app_module.app.app_context():
                db = app_module.g.pop("db", None)
                if db is not None:
                    db.close()
        except Exception:
            pass
        self.client = None
        gc.collect()
        self.tmp.cleanup()

    def test_index_loads(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Student Attendance", response.data)

    def test_add_student_and_duplicate_roll_no(self):
        response = self.client.post(
            "/students",
            data={"name": "Aanya Patel", "roll_no": "CS-021", "course": "Computer Science"},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Aanya Patel", response.data)
        self.assertIn(b"CS-021", response.data)

        dup = self.client.post(
            "/students",
            data={"name": "Another", "roll_no": "cs-021", "course": "Math"},
            follow_redirects=True,
        )
        self.assertIn(b"already exists", dup.data)

        with closing(sqlite3.connect(app_module.DATABASE_PATH)) as db:
            count = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
        self.assertEqual(count, 1)

    def test_mark_attendance_and_percentage(self):
        with closing(sqlite3.connect(app_module.DATABASE_PATH)) as db:
            db.execute(
                "INSERT INTO students (name, roll_no, course, created_at) VALUES (?, ?, ?, ?)",
                ("Ravi Kumar", "CS-001", "Physics", "2026-01-01T00:00:00+00:00"),
            )
            db.commit()
            student_id = db.execute("SELECT id FROM students").fetchone()[0]

        for day, status in [("2026-04-01", "Present"), ("2026-04-02", "Present"), ("2026-04-03", "Absent")]:
            r = self.client.post(
                "/attendance",
                data={"student_id": student_id, "date": day, "status": status, "note": ""},
                follow_redirects=True,
            )
            self.assertEqual(r.status_code, 200)

        page = self.client.get("/")
        self.assertIn(b"66.7%", page.data)
        self.assertIn(b"Ravi Kumar", page.data)

    def test_attendance_upsert_for_same_date(self):
        with closing(sqlite3.connect(app_module.DATABASE_PATH)) as db:
            db.execute(
                "INSERT INTO students (name, roll_no, course, created_at) VALUES (?, ?, ?, ?)",
                ("Mina", "CS-002", "Chemistry", "2026-01-01T00:00:00+00:00"),
            )
            db.commit()
            student_id = db.execute("SELECT id FROM students").fetchone()[0]

        self.client.post("/attendance", data={"student_id": student_id, "date": "2026-04-10", "status": "Absent"})
        self.client.post("/attendance", data={"student_id": student_id, "date": "2026-04-10", "status": "Present"})

        with closing(sqlite3.connect(app_module.DATABASE_PATH)) as db:
            rows = db.execute("SELECT status FROM attendance WHERE student_id = ?", (student_id,)).fetchall()
        self.assertEqual(rows, [("Present",)])

    def test_student_detail_and_delete_record(self):
        with closing(sqlite3.connect(app_module.DATABASE_PATH)) as db:
            db.execute(
                "INSERT INTO students (name, roll_no, course, created_at) VALUES (?, ?, ?, ?)",
                ("Lee", "CS-003", "Biology", "2026-01-01T00:00:00+00:00"),
            )
            db.commit()
            student_id = db.execute("SELECT id FROM students").fetchone()[0]

        self.client.post("/attendance", data={"student_id": student_id, "date": "2026-05-01", "status": "Present", "note": "On time"})
        with closing(sqlite3.connect(app_module.DATABASE_PATH)) as db:
            record_id = db.execute("SELECT id FROM attendance").fetchone()[0]

        detail = self.client.get(f"/students/{student_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"Lee", detail.data)
        self.assertIn(b"On time", detail.data)

        delete = self.client.post(f"/attendance/{record_id}/delete", follow_redirects=True)
        self.assertEqual(delete.status_code, 200)
        with closing(sqlite3.connect(app_module.DATABASE_PATH)) as db:
            count = db.execute("SELECT COUNT(*) FROM attendance").fetchone()[0]
        self.assertEqual(count, 0)

    def test_delete_student_cascades_attendance(self):
        with closing(sqlite3.connect(app_module.DATABASE_PATH)) as db:
            db.execute(
                "INSERT INTO students (name, roll_no, course, created_at) VALUES (?, ?, ?, ?)",
                ("Zoe", "CS-004", "Math", "2026-01-01T00:00:00+00:00"),
            )
            db.commit()
            student_id = db.execute("SELECT id FROM students").fetchone()[0]
        self.client.post("/attendance", data={"student_id": student_id, "date": "2026-05-02", "status": "Absent"})

        self.client.post(f"/students/{student_id}/delete", follow_redirects=True)
        with closing(sqlite3.connect(app_module.DATABASE_PATH)) as db:
            students = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
            attendance = db.execute("SELECT COUNT(*) FROM attendance").fetchone()[0]
        self.assertEqual((students, attendance), (0, 0))

    def test_health_endpoint(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()

