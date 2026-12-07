import os
import json
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import requests

app = FastAPI(title="File Analysis Service")

DB_FILE = "/app/db.json"
STORE_URL = "http://store_service:8001"

if not os.path.exists(DB_FILE):
    with open(DB_FILE, "w") as f:
        json.dump([], f)

def load_db():
    with open(DB_FILE, "r") as f:
        return json.load(f)

def save_db(data):
    with open(DB_FILE, "w") as f:
        json.dump(data, f, indent=2)

class AnalyzeRequest(BaseModel):
    student_name: str
    assignment_id: str
    file_id: str
    filename: str

@app.post("/analyze")
async def analyze_file(data: AnalyzeRequest):
    try:
        response = requests.get(f"{STORE_URL}/files/{data.file_id}")
        response.raise_for_status()
    except requests.exceptions.ConnectionError:
        raise HTTPException(status_code=503, detail="File Storing Service is unavailable")
    except requests.exceptions.HTTPError:
        raise HTTPException(status_code=404, detail="File not found in Store")

    content = response.content
    file_size = len(content)

    is_success = False
    reason = ""

    if file_size == 0:
        reason = "Файл пустой (0 КБ)"
    elif not (data.filename.endswith(".py") or data.filename.endswith(".zip")):
        reason = "Неверный формат файла (ожидается .py или .zip)"
    else:
        is_success = True
        reason = "Проверка пройдена: файл не пустой и имеет правильный формат"

    report = {
        "student_name": data.student_name,
        "assignment_id": data.assignment_id,
        "file_id": data.file_id,
        "filename": data.filename,
        "status": "GREEN" if is_success else "RED",
        "is_success": is_success,
        "details": reason
    }

    db = load_db()
    db.append(report)
    save_db(db)

    return report

@app.get("/assignments/{assignment_id}/reports")
async def get_reports(assignment_id: str):
    db = load_db()
    reports = [r for r in db if r["assignment_id"] == assignment_id]
    return {"assignment_id": assignment_id, "reports": reports}