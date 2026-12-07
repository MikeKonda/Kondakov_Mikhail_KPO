from fastapi import FastAPI, UploadFile, File, Form, HTTPException
import requests

app = FastAPI(title="ВышBuild API Gateway")

STORE_URL = "http://store_service:8001"
ANALYZE_URL = "http://analyze_service:8000"

@app.post("/api/v1/submit")
async def submit_assignment(
    student_name: str = Form(...),
    assignment_id: str = Form(...),
    file: UploadFile = File(...)
):
    try:
        files = {"file": (file.filename, await file.read())}
        store_res = requests.post(f"{STORE_URL}/files", files=files, timeout=5)
        store_res.raise_for_status()
        file_id = store_res.json()["file_id"]
    except requests.exceptions.ConnectionError:
        raise HTTPException(status_code=503, detail="Ошибка: File Storing Service недоступен.")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка Store: {str(e)}")

    payload = {
        "student_name": student_name,
        "assignment_id": assignment_id,
        "file_id": file_id,
        "filename": file.filename
    }
    try:
        analyze_res = requests.post(f"{ANALYZE_URL}/analyze", json=payload, timeout=5)
        analyze_res.raise_for_status()
        report = analyze_res.json()
    except requests.exceptions.ConnectionError:
        raise HTTPException(status_code=503, detail="Ошибка: File Analysis Service недоступен.")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка Analyze: {str(e)}")

    return {"message": "Сдача успешно обработана", "report": report}

@app.get("/api/v1/assignments/{assignment_id}/reports")
async def get_reports(assignment_id: str):
    try:
        res = requests.get(f"{ANALYZE_URL}/assignments/{assignment_id}/reports", timeout=5)
        res.raise_for_status()
        return res.json()
    except requests.exceptions.ConnectionError:
        raise HTTPException(status_code=503, detail="Ошибка: File Analysis Service недоступен.")