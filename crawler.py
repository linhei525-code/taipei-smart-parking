import gzip
import json
import math
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
import requests

DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

TPE_INFO_URL = "https://tcgbusfs.blob.core.windows.net/blobtcmsv/TCMSV_alldesc.gz"
TPE_AVAIL_URL = "https://tcgbusfs.blob.core.windows.net/blobtcmsv/TCMSV_allavailable.gz"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
}

def twd97_to_wgs84(x, y):
    """將 TWD97 二度分帶座標轉換為標準 WGS84 經緯度 (lat, lng)"""
    try:
        x = float(x)
        y = float(y)
        a = 6378137.0
        b = 6356752.314245
        lon0 = 121.0 * math.pi / 180.0
        k0 = 0.9999
        dx = 250000.0
        dy = 0.0
        e = math.sqrt(1 - (b ** 2) / (a ** 2))

        x -= dx
        y -= dy
        M = y / k0
        mu = M / (a * (1.0 - e ** 2 / 4.0 - 3 * e ** 4 / 64.0 - 5 * e ** 6 / 256.0))
        e1 = (1.0 - math.sqrt(1.0 - e ** 2)) / (1.0 + math.sqrt(1.0 - e ** 2))

        J1 = (3 * e1 / 2 - 27 * e1 ** 3 / 32.0)
        J2 = (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32.0)
        J3 = (151 * e1 ** 3 / 96.0)
        J4 = (1097 * e1 ** 4 / 512.0)

        fp = mu + J1 * math.sin(2 * mu) + J2 * math.sin(4 * mu) + J3 * math.sin(6 * mu) + J4 * math.sin(8 * mu)

        e2 = (e * a / b) ** 2
        C1 = e2 * (math.cos(fp) ** 2)
        T1 = math.tan(fp) ** 2
        R1 = a * (1 - e ** 2) / ((1 - (e ** 2) * (math.sin(fp) ** 2)) ** 1.5)
        N1 = a / math.sqrt(1 - (e ** 2) * (math.sin(fp) ** 2))
        D = x / (N1 * k0)

        Q1 = N1 * math.tan(fp) / R1
        Q2 = (D ** 2) / 2.0
        Q3 = (5 + 3 * T1 + 10 * C1 - 4 * C1 ** 2 - 9 * e2) * (D ** 4) / 24.0
        Q4 = (61 + 90 * T1 + 298 * C1 + 45 * T1 ** 2 - 3 * C1 ** 2 - 252 * e2) * (D ** 6) / 720.0
        lat = (fp - Q1 * (Q2 - Q3 + Q4)) * 180.0 / math.pi

        Q5 = D
        Q6 = (1 + 2 * T1 + C1) * (D ** 3) / 6.0
        Q7 = (5 - 2 * C1 + 28 * T1 - 3 * C1 ** 2 + 8 * e2 + 24 * T1 ** 2) * (D ** 5) / 120.0
        lng = (lon0 + (Q5 - Q6 + Q7) / math.cos(fp)) * 180.0 / math.pi

        if 24.8 <= lat <= 25.3 and 121.3 <= lng <= 121.8:
            return round(lat, 6), round(lng, 6)
    except (ValueError, TypeError, ZeroDivisionError):
        pass
    return 25.0330, 121.5654

def extract_hourly_rate(payex_text, vehicle_type):
    """解析費率說明中的每小時金額（純機車預設 20 元，汽車/混合預設 30 元）"""
    default_rate = 20 if vehicle_type == "機車" else 30
    if not payex_text:
        return default_rate
    match = re.search(r'(\d+)\s*元', payex_text)
    if match:
        val = int(match.group(1))
        if 10 <= val <= 150:
            return val
    return default_rate

def fetch_and_save_parking_data():
    """抓取全台北市所有場站（不設數量上限），並分類為：汽車、機車、混合"""
    all_items = []
    counts = {"汽車": 0, "機車": 0, "混合": 0}

    try:
        res_info = requests.get(TPE_INFO_URL, headers=HEADERS, timeout=12)
        res_avail = requests.get(TPE_AVAIL_URL, headers=HEADERS, timeout=12)
        res_info.raise_for_status()
        res_avail.raise_for_status()

        info_list = json.loads(gzip.decompress(res_info.content).decode("utf-8")).get("data", {}).get("park", [])
        avail_list = json.loads(gzip.decompress(res_avail.content).decode("utf-8")).get("data", {}).get("park", [])

        avail_map = {}
        for item in avail_list:
            pid = str(item.get("id", "")).strip()
            try:
                car_av = max(0, int(item.get("availablecar", 0) or 0))
                motor_av = max(0, int(item.get("availablemotor", 0) or 0))
                avail_map[pid] = (car_av, motor_av)
            except (ValueError, TypeError):
                avail_map[pid] = (0, 0)

        for info in info_list:
            raw_id = str(info.get("id", "")).strip()
            total_car = max(0, int(info.get("totalcar", 0) or 0))
            total_motor = max(0, int(info.get("totalmotor", 0) or 0))

            # 若汽機車總格數皆為 0 則跳過
            if total_car <= 0 and total_motor <= 0:
                continue

            # 判斷車種分類：汽車、機車、混合
            if total_car > 0 and total_motor > 0:
                vehicle_type = "混合"
            elif total_car > 0:
                vehicle_type = "汽車"
            else:
                vehicle_type = "機車"

            counts[vehicle_type] += 1

            raw_car_av, raw_motor_av = avail_map.get(raw_id, (0, 0))
            avail_car = min(total_car, raw_car_av)
            avail_motor = min(total_motor, raw_motor_av)

            total = total_car + total_motor
            available = avail_car + avail_motor

            payex = info.get("payex", "")
            name = info.get("name", "未命名場站").strip()
            district = info.get("area", "台北市").strip()
            has_charging = bool(info.get("ChargingStation", "")) or ("充電" in payex) or ("電動" in name)
            lat, lng = twd97_to_wgs84(info.get("tw97x"), info.get("tw97y"))

            is_roadside = any(k in name for k in ["路邊", "路側", "路段", "車格", "智慧停車"])

            all_items.append({
                "id": "TPE_" + raw_id,
                "type": "路邊停車格" if is_roadside else "路外停車場",
                "vehicleType": vehicle_type,
                "city": "台北市",
                "district": district,
                "name": name,
                "address": info.get("address", ""),
                "available": available,
                "total": total,
                "availCar": avail_car,
                "totalCar": total_car,
                "availMotor": avail_motor,
                "totalMotor": total_motor,
                "rate": extract_hourly_rate(payex, vehicle_type),
                "hasCharging": has_charging,
                "lat": lat,
                "lng": lng
            })

        print(f"[成功] 全台北市同步完成！共 {len(all_items)} 處（汽車 {counts['汽車']}、機車 {counts['機車']}、混合 {counts['混合']}）")

    except Exception as e:
        print(f"[警告] 外部 API 連線異常，使用備援資料：{e}")
        all_items = [
            {"id": "TPE_01", "type": "路外停車場", "vehicleType": "混合", "city": "台北市", "district": "信義區", "name": "府前廣場地下停車場", "address": "松壽路1號地下", "available": 145, "total": 2500, "availCar": 85, "totalCar": 1998, "availMotor": 60, "totalMotor": 502, "rate": 30, "hasCharging": True, "lat": 25.0365, "lng": 121.5637}
        ]

    payload = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": "台北市停車管理工程處 (全區汽車/機車/混合即時整合)",
        "lots": all_items
    }

    with (DATA_DIR / "parking.json").open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=4)

    root = ET.Element("TaipeiSmartParking", updated_at=payload["updated_at"])
    for lot in all_items:
        lot_elem = ET.SubElement(root, "ParkingSpot", id=lot["id"], vehicle_type=lot["vehicleType"], district=lot["district"])
        ET.SubElement(lot_elem, "Name").text = lot["name"]
        ET.SubElement(lot_elem, "Available").text = str(lot["available"])
        ET.SubElement(lot_elem, "Total").text = str(lot["total"])
        ET.SubElement(lot_elem, "Rate").text = str(lot["rate"])

    tree = ET.ElementTree(root)
    ET.indent(tree, space="    ")
    tree.write(DATA_DIR / "parking.xml", encoding="utf-8", xml_declaration=True)

    return payload

if __name__ == "__main__":
    fetch_and_save_parking_data()