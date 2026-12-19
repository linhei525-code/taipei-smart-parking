import json
from groq import Groq 
import os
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
@app.post("/api/ai-recommend")
def ai_recommend():
    data = request.get_json(silent=True) or {}
    query = (data.get("query") or "").strip()
    if not query:
        return jsonify({"error": "請輸入或說出您的停車需求"}), 400

    # 讀取 parking.json（自動相容 list 或 dict 格式）
    parking_path = os.path.join("data", "parking.json")
    try:
        with open(parking_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
            if isinstance(raw, list):
                lots = raw
            elif isinstance(raw, dict):
                lots = next((v for v in raw.values() if isinstance(v, list)), [])
            else:
                lots = []
    except Exception:
        lots = []

    # === 第一關：呼叫 Groq AI 模型解析語意條件 ===
    api_key = os.environ.get("GROQ_API_KEY")
    target_district = None
    want_car = False
    want_motor = False
    want_charging = False
    want_cheap = False
    ai_reply = ""

    if api_key:
        try:
            client = Groq(api_key=api_key)
            prompt = f"""你是台北市智慧停車助理。請從使用者的這句話中解析停車需求，並只回傳純 JSON（不要加 markdown 標記）：
使用者需求：「{query}」

JSON 格式如下：
{{
  "district": "行政區名稱如信義區，沒提到就填 null",
  "want_car": true 或 false,
  "want_motor": true 或 false,
  "want_charging": true 或 false,
  "want_cheap": true 或 false,
  "reply": "用一句親切自然的繁體中文回覆使用者，說明你會怎麼幫他找"
}}"""
            chat = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                response_format={"type": "json_object"}
            )
            parsed = json.loads(chat.choices[0].message.content)
            target_district = parsed.get("district")
            if target_district == "null":
                target_district = None
            want_car = bool(parsed.get("want_car"))
            want_motor = bool(parsed.get("want_motor"))
            want_charging = bool(parsed.get("want_charging"))
            want_cheap = bool(parsed.get("want_cheap"))
            ai_reply = parsed.get("reply", "")
        except Exception as e:
            print("Groq 呼叫失敗，自動切換規則備援:", e)

    # === 備援：如果沒設 Key 或 Groq 失敗，自動用關鍵字解析 ===
    if not ai_reply:
        districts = ["中正區", "大同區", "中山區", "松山區", "大安區", "萬華區", "信義區", "士林區", "北投區", "內湖區", "南港區", "文山區"]
        target_district = next((d for d in districts if d[:2] in query), None)
        want_car = any(k in query for k in ["汽車", "開車", "休旅車", "轎車"])
        want_motor = any(k in query for k in ["機車", "騎車", "摩托車", "重機"])
        want_charging = any(k in query for k in ["充電", "電動車", "特斯拉", "充電樁"])
        want_cheap = any(k in query for k in ["便宜", "省錢", "免費", "低價", "划算"])

    # === 第二關：依條件從 1,749 筆真實資料中篩選計分 ===
    scored = []
    for lot in lots:
        score = 0
        reasons = []
        lot_dist = lot.get("district", "")
        if target_district:
            if target_district[:2] in lot_dist:
                score += 40
                reasons.append(f"位於您指定的{target_district}")
            else:
                continue

        avail_car = lot.get("availCar", 0) or 0
        avail_motor = lot.get("availMotor", 0) or 0
        v_type = lot.get("vehicleType", "")

        if want_car and not want_motor:
            if "機車專用" in v_type:
                continue
            if avail_car > 0:
                score += 30
                reasons.append(f"汽車剩 {avail_car} 格")
            else:
                score -= 20
        elif want_motor and not want_car:
            if "汽車專用" in v_type:
                continue
            if avail_motor > 0:
                score += 30
                reasons.append(f"機車剩 {avail_motor} 格")
            else:
                score -= 20
        else:
            if avail_car > 0 or avail_motor > 0:
                score += 20
                reasons.append("目前有空位")

        if want_charging:
            if lot.get("hasCharging"):
                score += 35
                reasons.append("附設充電樁")
            else:
                score -= 30

        rate = lot.get("rate", 30)
        if isinstance(rate, (int, float)) and want_cheap and rate <= 30:
            score += 20
            reasons.append(f"費率親民（約 {int(rate)} 元/時）")

        scored.append((score, lot, reasons))

    scored.sort(key=lambda x: x[0], reverse=True)
    top3 = []
    for score, lot, reasons in scored[:3]:
        top3.append({
            "id": lot.get("id"),
            "name": lot.get("name"),
            "district": lot.get("district"),
            "address": lot.get("address"),
            "availCar": lot.get("availCar", 0),
            "availMotor": lot.get("availMotor", 0),
            "vehicleType": lot.get("vehicleType"),
            "hasCharging": lot.get("hasCharging", False),
            "reason": "、".join(reasons) if reasons else "綜合條件最適合",
            "lat": lot.get("lat"),
            "lng": lot.get("lng")
        })

    summary = ai_reply if ai_reply else f"已根據「{query}」為您精選 {len(top3)} 處最適合的停車場！"
    return jsonify({"summary": summary, "recommendations": top3})


if __name__ == "__main__":
    app.run(debug=True)
