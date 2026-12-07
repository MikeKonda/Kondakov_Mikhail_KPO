import os
import json
import uuid
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse

app = FastAPI(title="File Storing Service")

STORAGE_DIR = "/app/storage"
DB_FILE = "/app/storage/db.json"

os.makedirs(STORAGE_DIR, exist_ok=True)
if not os.path.exists(DB_FILE):
    with open(DB_FILE, "w") as f:
        json.dump({}, f)

def load_db():
    with open(DB_FILE, "r") as f:
        return json.load(f)

def save_db(data):
    with open(DB_FILE, "w") as f:
        json.dump(data, f)

@app.post("/files")
async def upload_file(file: UploadFile = File(...)):
    file_id = str(uuid.uuid4())
    file_path = os.path.join(STORAGE_DIR, file_id)
    
    with open(file_path, "wb") as f:
        f.write(await file.read())
        
    db = load_db()
    db[file_id] = {"filename": file.filename, "path": file_path}
    save_db(db)
    
    return {"file_id": file_id, "filename": file.filename}

@app.get("/files/{file_id}")
async def get_file(file_id: str):
    db = load_db()
    if file_id not in db:
        raise HTTPException(status_code=404, detail="File not found")
    
    file_path = db[file_id]["path"]
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File missing on disk")
        
    return FileResponse(file_path, filename=db[file_id]["filename"])