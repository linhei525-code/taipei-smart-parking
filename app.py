import os
import json
from datetime import datetime
from flask import Flask, render_template, jsonify, request
from werkzeug.utils import secure_filename
from groq import Groq

app = Flask(__name__)

# 資料與上傳資料夾路徑設定
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
PARKING_FILE = os.path.join(DATA_DIR, "parking.json")
REPORTS_FILE = os.path.join(DATA_DIR, "reports.json")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)


def load_parking_raw():
    """讀取 parking.json 原始結構（供 /api/parking 直接回傳）"""
    try:
        with open(PARKING_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print("讀取 parking.json 失敗:", e)
        return {"updated_at": "無法讀取", "lots": []}


def load_parking_list():
    """取出停車場陣列（供搜尋與 AI 推薦使用）"""
    raw = load_parking_raw()
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        if isinstance(raw.get("lots"), list):
            return raw["lots"]
        return next((v for v in raw.values() if isinstance(v, list)), [])
    return []


def load_reports():
    """讀取 reports.json"""
    try:
        if not os.path.exists(REPORTS_FILE):
            return []
        with open(REPORTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as e:
        print("讀取 reports.json 失敗:", e)
        return []


def save_reports(reports):
    """寫入 reports.json"""
    with open(REPORTS_FILE, "w", encoding="utf-8") as f:
        json.dump(reports, f, ensure_ascii=False, indent=2)


# ===== 頁面路由 =====
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/guide")
def guide():
    return render_template("guide.html")


# ===== 停車場 API（原封不動回傳 lots 與 updated_at）=====
@app.get("/api/parking")
def get_all_parking():
    raw = load_parking_raw()
    return jsonify(raw), 200


@app.get("/api/parking/<lot_id>")
def get_single_parking(lot_id):
    lots = load_parking_list()
    for lot in lots:
        if str(lot.get("id")) == str(lot_id):
            return jsonify(lot), 200
    return jsonify({"error": "找不到指定的停車場"}), 404


# ===== 異常通報 API（完全對齊 app.js 欄位）=====
@app.get("/api/reports")
def get_all_reports():
    reports = load_reports()
    return jsonify({
        "count": len(reports),
        "reports": reports
    }), 200


@app.post("/api/report")
def create_report():
    try:
        plate = (request.form.get("plate") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        lot_name = (request.form.get("lot_name") or request.form.get("lotName") or request.form.get("parkingName") or "").strip()
        issue = (request.form.get("issue") or request.form.get("issueType") or "現場異常").strip()
        description = (request.form.get("description") or "").strip()

        photo_saved = None
        if "photo" in request.files:
            file = request.files["photo"]
            if file and file.filename:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                safe_name = secure_filename(file.filename)
                photo_saved = f"{timestamp}_{safe_name}"
                file.save(os.path.join(UPLOAD_DIR, photo_saved))

        new_report = {
            "id": int(datetime.now().timestamp() * 1000),
            "plate": plate,
            "phone": phone,
            "lot_name": lot_name,
            "issue": issue,
            "description": description,
            "photo": photo_saved,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        reports = load_reports()
        reports.append(new_report)
        save_reports(reports)

        return jsonify({
            "message": "異常通報已成功送出！",
            "photo_saved": photo_saved,
            "report": new_report
        }), 201
    except Exception as e:
        print("通報寫入失敗:", e)
        return jsonify({"error": "通報處理失敗，請稍後再試"}), 500


# ===== 語音 AI 智慧推薦 API（Groq LLM 自動模型偵測 + 規則備援）=====
@app.post("/api/ai-recommend")
def ai_recommend():
    data = request.get_json(silent=True) or {}
    query = (data.get("query") or "").strip()
    if not query:
        return jsonify({"error": "請輸入或說出您的停車需求"}), 400

    lots = load_parking_list()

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

            # 自動取得這組 API Key 目前有權限使用的第一個對話模型
            available_models = [
                m.id for m in client.models.list().data
                if "whisper" not in m.id.lower() and "guard" not in m.id.lower()
            ]
            selected_model = available_models[0] if available_models else "llama-3.3-70b-versatile"
            print("目前使用的 Groq 模型:", selected_model)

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
                model=selected_model,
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

    # === 備援：如果沒設 Key 或 Groq 呼叫失敗，自動用關鍵字解析 ===
    if not ai_reply:
        districts = ["中正區", "大同區", "中山區", "松山區", "大安區", "萬華區", "信義區", "士林區", "北投區", "內湖區", "南港區", "文山區"]
        target_district = next((d for d in districts if d[:2] in query), None)
        want_car = any(k in query for k in ["汽車", "開車", "休旅車", "轎車"])
        want_motor = any(k in query for k in ["機車", "騎車", "摩托車", "重機"])
        want_charging = any(k in query for k in ["充電", "電動車", "特斯拉", "充電樁"])
        want_cheap = any(k in query for k in ["便宜", "省錢", "免費", "低價", "划算"])

    # === 第二關：依條件從 parking.json 真實資料中篩選計分 ===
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
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
