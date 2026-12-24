# Student Attendance Dashboard

A lightweight Flask + SQLite web app for recording student attendance and calculating attendance percentages.

## Features

- Add students (name, roll number, course) with duplicate roll-number protection
- Mark daily attendance as Present/Absent (upserts by student + date)
- Dashboard with per-student totals and attendance percentage
- Student detail page with attendance history and record deletion
- Recent activity feed and summary stats
- SQLite persistence (auto-created on first run)
- `/health` endpoint for checks

## Tech Stack

- Python 3
- Flask
- SQLite (built-in `sqlite3`)

## Project Structure

```text
student-attendance-dashboard/
├── app.py               # Flask app, routes, DB schema/queries
├── requirements.txt
├── templates/
│   ├── index.html       # Dashboard UI
│   └── student.html     # Student detail/history
├── static/
│   └── style.css
├── tests/
│   └── test_app.py
└── README.md
```

## Setup

```powershell
cd student-attendance-dashboard
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run

```powershell
python app.py
```

Open `http://localhost:8000`.

### Configuration

- `DATABASE_PATH` — path to the SQLite file (default: `attendance.db` in the project folder)
- `SECRET_KEY` — Flask secret key for flash messages
- `PORT` — server port (default: `8000`)

Example:

```powershell
$env:DATABASE_PATH = "D:\data\attendance.db"
$env:SECRET_KEY = "change-me"
python app.py
```

## Run with Gunicorn (production-style)

```bash
gunicorn -b 0.0.0.0:8000 app:app
```

## Tests

```powershell
python -m unittest discover -s tests -v
```

## How percentage is calculated

`Attendance % = (Present days / Total recorded classes) * 100`, shown to one decimal place. Students with no records show `0.0%`.
