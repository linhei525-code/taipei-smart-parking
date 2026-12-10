import json
from datetime import datetime
from pathlib import Path
from flask import Flask, render_template, jsonify, request
from werkzeug.utils import secure_filename
from crawler import fetch_and_save_parking_data

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
REPORTS_FILE = DATA_DIR / "reports.json"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# 啟動時初始化一次最新雙格式資料 (JSON & XML)
fetch_and_save_parking_data()

@app.get("/")
def index():
    return render_template("index.html")

@app.get("/guide")
def guide():
    return render_template("guide.html")

# RESTful API 1：取得全部停車場清單 (200 OK)
@app.get("/api/parking")
def get_all_parking():
    payload = fetch_and_save_parking_data()
    return jsonify({
        "count": len(payload["lots"]),
        "updated_at": payload["updated_at"],
        "source": payload["source"],
        "lots": payload["lots"]
    }), 200

# RESTful API 2：依場站 ID 查詢單筆停車場（找不到回傳 404 Not Found）
@app.get("/api/parking/<lot_id>")
def get_single_parking(lot_id):
    json_path = DATA_DIR / "parking.json"
    if not json_path.exists():
        fetch_and_save_parking_data()

    with json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    for lot in data.get("lots", []):
        if lot["id"] == lot_id:
            return jsonify(lot), 200

    return jsonify({"error": f"找不到編號為 {lot_id} 的停車場"}), 404

# RESTful API 3：接收異常通報與照片上傳（成功新增回傳 201 Created）
@app.post("/api/report")
def submit_report():
    plate = request.form.get("plate", "").strip()
    phone = request.form.get("phone", "").strip()
    lot_name = request.form.get("lot_name", "").strip()
    issue = request.form.get("issue", "").strip()

    if not plate or not phone or not lot_name:
        return jsonify({"error": "車牌、手機與停車場名稱皆為必填欄位"}), 400

    photo_filename = ""
    if "photo" in request.files:
        photo = request.files["photo"]
        if photo and photo.filename:
            safe_name = secure_filename(photo.filename)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            photo_filename = f"{timestamp}_{safe_name}"
            photo.save(UPLOAD_DIR / photo_filename)

    reports = []
    if REPORTS_FILE.exists():
        with REPORTS_FILE.open("r", encoding="utf-8") as f:
            try:
                reports = json.load(f)
            except json.JSONDecodeError:
                reports = []

    new_id = len(reports) + 1
    new_record = {
        "id": new_id,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "plate": plate,
        "phone": phone,
        "lot_name": lot_name,
        "issue": issue,
        "photo": photo_filename
    }
    reports.append(new_record)

    with REPORTS_FILE.open("w", encoding="utf-8") as f:
        json.dump(reports, f, ensure_ascii=False, indent=4)

    return jsonify({
        "message": "感謝通報！管理中心已收到您的現場回報。",
        "report_id": new_id,
        "photo_saved": photo_filename
    }), 201

# RESTful API 4：取得所有異常通報清單 (200 OK)
@app.get("/api/reports")
def get_all_reports():
    reports = []
    if REPORTS_FILE.exists():
        with REPORTS_FILE.open("r", encoding="utf-8") as f:
            try:
                reports = json.load(f)
            except json.JSONDecodeError:
                reports = []
    return jsonify({
        "count": len(reports),
        "reports": reports
    }), 200


if __name__ == "__main__":
    app.run(debug=True)
