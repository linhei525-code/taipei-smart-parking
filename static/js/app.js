let allParkingLots = [];
let userCoords = null;
let districtInitialized = false;

// 紀錄目前複選的篩選狀態
const filterState = {
    vehicleType: "ALL",
    onlyAvailable: false,
    onlyCharging: false,
    gpsSorted: false
};

// 輔助函式：建立 Phosphor 粗線條向量圖示元素
function createIcon(iconClass) {
    const icon = document.createElement("i");
    icon.className = iconClass;
    icon.style.marginRight = "4px";
    return icon;
}

async function loadParkingData() {
    try {
        const response = await fetch("/api/parking");
        if (!response.ok) throw new Error("API 回應異常");
        const data = await response.json();

        allParkingLots = data.lots;
        document.querySelector("#lastUpdated").textContent = `最後同步：${data.updated_at}`;

        if (!districtInitialized) {
            populateDistrictSelect(allParkingLots);
            districtInitialized = true;
        }

        applyAllFilters();
    } catch (error) {
        console.error("載入資料失敗:", error);
        document.querySelector("#summary").textContent = "無法連線至後端伺服器，請確認 Flask 已啟動。";
    }
}

function populateDistrictSelect(lots) {
    const select = document.querySelector("#districtSelect");
    if (!select) return;

    const districts = [...new Set(lots.map(lot => lot.district))].filter(d => d !== "").sort();

    select.replaceChildren();
    const defaultOpt = document.createElement("option");
    defaultOpt.value = "ALL";
    defaultOpt.textContent = `全台北市（共 ${lots.length} 處）`;
    select.appendChild(defaultOpt);

    for (const dist of districts) {
        const opt = document.createElement("option");
        opt.value = dist;
        opt.textContent = dist;
        select.appendChild(opt);
    }
}

function calculateDistance(lat1, lon1, lat2, lon2) {
    const R = 6371;
    const dLat = (lat2 - lat1) * Math.PI / 180;
    const dLon = (lon2 - lon1) * Math.PI / 180;
    const a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
              Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
              Math.sin(dLon / 2) * Math.sin(dLon / 2);
    const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
    return (R * c).toFixed(1);
}

function updateButtonStyles() {
    const isAllDefault =
        filterState.vehicleType === "ALL" &&
        !filterState.onlyAvailable &&
        !filterState.onlyCharging &&
        !filterState.gpsSorted;

    document.querySelector("#btnAll").classList.toggle("is-active", isAllDefault);
    document.querySelector("#btnCar").classList.toggle("is-active", filterState.vehicleType === "汽車");
    document.querySelector("#btnMotor").classList.toggle("is-active", filterState.vehicleType === "機車");
    document.querySelector("#btnMixed").classList.toggle("is-active", filterState.vehicleType === "混合");
    document.querySelector("#btnAvailable").classList.toggle("is-active", filterState.onlyAvailable);
    document.querySelector("#btnCharging").classList.toggle("is-active", filterState.onlyCharging);
    document.querySelector("#btnGpsSort").classList.toggle("is-active", filterState.gpsSorted);
}

function applyAllFilters() {
    updateButtonStyles();

    const selectedDistrict = document.querySelector("#districtSelect").value;
    const keyword = document.querySelector("#keywordInput").value.trim();
    const maxRateText = document.querySelector("#maxRateInput").value.trim();

    let filtered = [...allParkingLots];

    if (filterState.vehicleType !== "ALL") {
        filtered = filtered.filter(lot => lot.vehicleType === filterState.vehicleType);
    }

    if (filterState.onlyAvailable) {
        filtered = filtered.filter(lot => {
            if (filterState.vehicleType === "汽車") return lot.availCar > 0;
            if (filterState.vehicleType === "機車") return lot.availMotor > 0;
            return lot.available > 0;
        });
    }

    if (filterState.onlyCharging) {
        filtered = filtered.filter(lot => lot.hasCharging === true);
    }

    if (selectedDistrict !== "ALL") {
        filtered = filtered.filter(lot => lot.district === selectedDistrict);
    }

    if (keyword !== "") {
        filtered = filtered.filter(lot =>
            lot.name.includes(keyword) || (lot.address && lot.address.includes(keyword))
        );
    }

    if (maxRateText !== "") {
        const maxRate = Number(maxRateText);
        if (Number.isFinite(maxRate) && maxRate > 0) {
            filtered = filtered.filter(lot => lot.rate <= maxRate);
        }
    }

    if (filterState.gpsSorted && userCoords !== null) {
        for (const lot of filtered) {
            lot.distance = Number(calculateDistance(userCoords.latitude, userCoords.longitude, lot.lat, lot.lng));
        }
        filtered.sort((a, b) => a.distance - b.distance);
    } else {
        for (const lot of filtered) {
            delete lot.distance;
        }
    }

    renderParking(filtered);
}

function renderParking(items) {
    const listContainer = document.querySelector("#parkingList");
    const summaryText = document.querySelector("#summary");
    if (!listContainer || !summaryText) return;

    listContainer.replaceChildren();

    const activeTags = [];
    if (filterState.vehicleType !== "ALL") activeTags.push(`車種：${filterState.vehicleType}`);
    if (filterState.onlyAvailable) activeTags.push("僅看有空位");
    if (filterState.onlyCharging) activeTags.push("附設充電樁");
    if (filterState.gpsSorted) activeTags.push("依距離排序");
    const tagHint = activeTags.length > 0 ? `（已套用複選：${activeTags.join(" ＋ ")}）` : "";

    if (items.length === 0) {
        summaryText.textContent = `找不到同時符合條件的停車場${tagHint}，請取消部分選項再試。`;
        return;
    }

    summaryText.textContent = `目前共顯示 ${items.length} 處台北市公有停車場${tagHint}：`;

    for (const lot of items) {
        const card = document.createElement("article");
        card.className = "parking-card";

        let statusLabel = "車位充裕";
        if (lot.available === 0) {
            card.classList.add("status-full");
            statusLabel = "目前已滿位";
        } else if (lot.available <= 5) {
            card.classList.add("status-warn");
            statusLabel = "即將滿位";
        }

        // 1. 狀態徽章（搭配粗線條圖示）
        const badge = document.createElement("span");
        badge.className = "card-badge";
        if (lot.vehicleType === "機車") {
            badge.appendChild(createIcon("ph-bold ph-moped"));
            badge.append(`機車專用 ｜ ${lot.district} ｜ ${statusLabel}`);
        } else if (lot.vehicleType === "混合") {
            badge.appendChild(createIcon("ph-bold ph-intersect"));
            badge.append(`汽機車混合 ｜ ${lot.district} ｜ ${statusLabel}`);
        } else {
            badge.appendChild(createIcon("ph-bold ph-car"));
            badge.append(`汽車專用 ｜ ${lot.district} ｜ ${statusLabel}`);
        }

        // 2. 場站名稱
        const title = document.createElement("h3");
        title.className = "card-title";
        title.textContent = lot.name;

        // 3. 剩餘空位統計
        const spots = document.createElement("p");
        spots.className = "spots-count";
        if (lot.vehicleType === "混合") {
            spots.textContent = `汽車：${lot.availCar}/${lot.totalCar} 格 ｜ 機車：${lot.availMotor}/${lot.totalMotor} 格`;
        } else if (lot.vehicleType === "機車") {
            spots.textContent = `機車剩餘：${lot.availMotor} / ${lot.totalMotor} 格`;
        } else {
            spots.textContent = `汽車剩餘：${lot.availCar} / ${lot.totalCar} 格`;
        }

        // 4. 費率與充電資訊
        const info = document.createElement("p");
        info.className = "card-info";
        if (lot.hasCharging) {
            info.appendChild(createIcon("ph-bold ph-charging-station"));
            info.append(`預估費率 ${lot.rate} 元 ｜ 附設充電樁`);
        } else {
            info.appendChild(createIcon("ph-bold ph-currency-circle-dollar"));
            info.append(`預估費率 ${lot.rate} 元 ｜ 一般車位`);
        }

        // 5. 地址
        const addr = document.createElement("p");
        addr.className = "card-info";
        addr.appendChild(createIcon("ph-bold ph-map-pin"));
        addr.append(`地址：${lot.address || "台北市" + lot.district}`);

        card.appendChild(badge);
        card.appendChild(title);
        card.appendChild(spots);
        card.appendChild(info);
        card.appendChild(addr);

        // 6. 距離標籤（開啟 GPS 排序後顯示）
        if (lot.distance !== undefined) {
            const distTag = document.createElement("p");
            distTag.className = "distance-tag";
            distTag.appendChild(createIcon("ph-bold ph-crosshair"));
            distTag.append(`距離基準位置約 ${lot.distance} 公里`);
            card.appendChild(distTag);
        }

        // 7. Google 地圖導航按鈕
        const navLink = document.createElement("a");
        navLink.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent("台北市" + lot.district + lot.name)}`;
        navLink.target = "_blank";
        navLink.className = "btn btn-primary";
        navLink.style.marginTop = "12px";
        navLink.style.textAlign = "center";
        navLink.style.textDecoration = "none";
        navLink.appendChild(createIcon("ph-bold ph-navigation-arrow"));
        navLink.append("開啟 Google 地圖導航");

        card.appendChild(navLink);
        listContainer.appendChild(card);
    }
}

function toggleVehicleType(type) {
    filterState.vehicleType = (filterState.vehicleType === type) ? "ALL" : type;
    applyAllFilters();
}

document.querySelector("#btnAll").addEventListener("click", () => {
    filterState.vehicleType = "ALL";
    filterState.onlyAvailable = false;
    filterState.onlyCharging = false;
    filterState.gpsSorted = false;
    document.querySelector("#districtSelect").value = "ALL";
    document.querySelector("#keywordInput").value = "";
    document.querySelector("#maxRateInput").value = "";
    applyAllFilters();
});

document.querySelector("#btnCar").addEventListener("click", () => toggleVehicleType("汽車"));
document.querySelector("#btnMotor").addEventListener("click", () => toggleVehicleType("機車"));
document.querySelector("#btnMixed").addEventListener("click", () => toggleVehicleType("混合"));

document.querySelector("#btnAvailable").addEventListener("click", () => {
    filterState.onlyAvailable = !filterState.onlyAvailable;
    applyAllFilters();
});

document.querySelector("#btnCharging").addEventListener("click", () => {
    filterState.onlyCharging = !filterState.onlyCharging;
    applyAllFilters();
});

document.querySelector("#btnGpsSort").addEventListener("click", function () {
    if (filterState.gpsSorted) {
        filterState.gpsSorted = false;
        applyAllFilters();
        return;
    }

    const summaryText = document.querySelector("#summary");
    const applyFallbackLocation = () => {
        userCoords = { latitude: 25.0330, longitude: 121.5654 };
        filterState.gpsSorted = true;
        applyAllFilters();
    };

    if (!navigator.geolocation) {
        applyFallbackLocation();
        return;
    }

    summaryText.textContent = "正在取得您的 GPS 位置（最多等待 5 秒）...";

    navigator.geolocation.getCurrentPosition(
        (position) => {
            userCoords = position.coords;
            filterState.gpsSorted = true;
            applyAllFilters();
        },
        () => {
            applyFallbackLocation();
        },
        {
            enableHighAccuracy: false,
            timeout: 5000,
            maximumAge: 60000
        }
    );
});

document.querySelector("#btnSearch").addEventListener("click", applyAllFilters);
document.querySelector("#districtSelect").addEventListener("change", applyAllFilters);

// 停車費率試算器（使用 jQuery 4.1.0 語法實作）
$(function () {
    $("#btnCalc").on("click", function () {
        const rate = Number($("#calcRate").val());
        const hours = Number($("#calcHours").val());
        const $resultOutput = $("#calcResult");

        if (!Number.isFinite(rate) || rate < 0 || !Number.isInteger(hours) || hours < 1) {
            $resultOutput.text("請輸入正確的費率與正整數停放時數！");
            return;
        }
        $resultOutput.text(`預估停車總費用為：NT$ ${rate * hours} 元（停放 ${hours} 小時）`);
    });
});

// 異常通報表單
document.querySelector("#reportForm").addEventListener("submit", async function (event) {
    event.preventDefault();
    const formData = new FormData(this);
    const feedback = document.querySelector("#reportFeedback");
    feedback.textContent = "資料與照片上傳中...";

    try {
        const response = await fetch("/api/report", {
            method: "POST",
            body: formData
        });
        const result = await response.json();
        feedback.textContent = `✔ ${result.message}` + (result.photo_saved ? `（照片已存檔：${result.photo_saved}）` : "");
        this.reset();
    } catch (error) {
        feedback.textContent = "✖ 上傳失敗，請檢查 Flask 伺服器連線。";
    }
});

loadParkingData();
setInterval(loadParkingData, 30000);
// ===== 新增功能：即時顯示最新車友現場回報動態牆 =====
async function loadRecentReports() {
    const container = document.getElementById("recentReportsList");
    if (!container) return;

    try {
        const res = await fetch("/api/reports");
        const data = await res.json();
        const reports = data.reports || [];

        if (reports.length === 0) {
            container.innerHTML = `<p class="status-text">目前尚無異常回報紀錄，歡迎成為第一位回報車友！</p>`;
            return;
        }

        // 反轉陣列讓最新一筆排在最前面，最多顯示最新 6 筆
        const latestReports = [...reports].reverse().slice(0, 6);

        container.innerHTML = latestReports.map(item => {
            // 隱私保護：將車牌中間遮罩（例如 ABC-1234 -> ABC-****）
            const maskedPlate = item.plate ? item.plate.replace(/-.+$/, "-****") : "匿名車友";
            const timeText = item.timestamp || item.time || "剛剛";
            const photoHtml = item.photo
                ? `<div style="margin-top: 10px;">
                     <img src="/static/uploads/${item.photo}" alt="現場通報照片" 
                          style="width: 100%; max-height: 160px; object-fit: cover; border-radius: 6px; border: 1.5px solid #17317A;">
                   </div>`
                : "";

            return `
                <article class="parking-card" style="border-top: 5px solid #D97706;">
                    <div class="card-tags">
                        <span class="tag" style="background:#FEF3C7; color:#92400E; border-color:#D97706;">
                            <i class="ph-bold ph-warning"></i> ${item.issue || "現場異常"}
                        </span>
                        <span class="tag">${timeText}</span>
                    </div>
                    <h3 style="margin: 8px 0 4px;">${item.lot_name || "未指定停車場"}</h3>
                    <p style="font-size: 0.9rem; color: #4B5563;">
                        <i class="ph-bold ph-car"></i> 回報車主：<strong>${maskedPlate}</strong>
                    </p>
                    ${photoHtml}
                </article>
            `;
        }).join("");
    } catch (err) {
        container.innerHTML = `<p class="status-text">暫時無法載入回報動態。</p>`;
    }
}

document.addEventListener("DOMContentLoaded", loadRecentReports);

const reportFormEl = document.getElementById("reportForm");
if (reportFormEl) {
    reportFormEl.addEventListener("submit", () => {
        setTimeout(loadRecentReports, 800);
    });
}
// ===== 新增功能：瀏覽器免費語音輸入 + AI 智慧推薦（含穩定語音播報）=====
(function initVoiceAiRecommend() {
    const btnVoice = document.getElementById("btnVoiceAi");
    const btnRecommend = document.getElementById("btnAiRecommend");
    const input = document.getElementById("aiQueryInput");
    const summaryEl = document.getElementById("aiSummary");
    const resultList = document.getElementById("aiResultList");

    if (!btnVoice || !btnRecommend || !input) return;

    // 語音播報函式
    // 語音播報函式（優化台灣中文語音與自然度）
    // 語音播報函式（慢速清楚、加強斷句版）
    function speakText(text) {
        if (!("speechSynthesis" in window) || !text) return;
        window.speechSynthesis.cancel();

        // 把頓號、逗號換成句號，強制瀏覽器念完一句停頓一下
        const clearText = text
            .replace(/、/g, "， ")
            .replace(/（.*?）/g, "") // 濾掉括號內的文字（例如：約 30 元/時），避免念太雜
            .replace(/！|!/g, "。 ")
            .replace(/，/g, "。 ");

        const utterance = new SpeechSynthesisUtterance(clearText);
        utterance.lang = "zh-TW";
        utterance.rate = 0.85;  // 放慢到 0.85，咬字會清楚很多
        utterance.pitch = 1.0;

        const voices = window.speechSynthesis.getVoices();
        const preferredVoice =
            voices.find(v => v.name.includes("Google 國語")) ||
            voices.find(v => v.name.includes("Mei-Jia") || v.name.includes("Meijia") || v.name.includes("美佳")) ||
            voices.find(v => v.lang === "zh-TW" || v.lang === "zh_TW");

        if (preferredVoice) {
            utterance.voice = preferredVoice;
        }
        window.speechSynthesis.speak(utterance);
    }



    // 執行推薦請求
    async function runAiRecommend() {
        const query = input.value.trim();
        if (!query) {
            summaryEl.textContent = "請先點「語音說需求」或輸入您的停車條件！";
            return;
        }

        // 關鍵修復：在點擊按鈕的「當下」先觸發一次空語音，幫 Safari / Chrome 解鎖語音權限
        if ("speechSynthesis" in window) {
            window.speechSynthesis.cancel();
            const unlock = new SpeechSynthesisUtterance("正在分析");
            unlock.lang = "zh-TW";
            unlock.rate = 1.2;
            window.speechSynthesis.speak(unlock);
        }

        summaryEl.textContent = "AI 正在為您分析全台北市停車場...";
        resultList.innerHTML = "";

        try {
            const res = await fetch("/api/ai-recommend", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ query })
            });
            const data = await res.json();

            if (!res.ok) {
                summaryEl.textContent = data.error || "推薦失敗，請稍後再試。";
                return;
            }

            summaryEl.textContent = data.summary;

            const firstLot = data.recommendations?.[0];
            const textToRead = firstLot
                ? `推薦您 ${firstLot.name}。`
                : data.summary;



            // 自動播放 AI 推薦結果
            speakText(textToRead);

            // 在 summary 旁邊加一顆「🔊 重聽」按鈕（手動點一定會出聲，Demo 超保險）
            const replayBtn = document.createElement("button");
            replayBtn.type = "button";
            replayBtn.className = "btn";
            replayBtn.style.marginLeft = "10px";
            replayBtn.style.padding = "4px 10px";
            replayBtn.style.fontSize = "0.85rem";
            replayBtn.innerHTML = `<i class="ph-bold ph-speaker-high"></i> 再說一次`;
            replayBtn.addEventListener("click", () => speakText(textToRead));
            summaryEl.appendChild(replayBtn);

            if (!data.recommendations || data.recommendations.length === 0) {
                resultList.innerHTML = `<p class="status-text">找不到完全符合條件的場站，試著放寬條件看看！</p>`;
                return;
            }

            resultList.innerHTML = data.recommendations.map((lot, idx) => {
                const searchText = encodeURIComponent(`台北市${lot.district || ""}${lot.name} ${lot.address || ""}`);
                const mapUrl = `https://www.google.com/maps/search/?api=1&query=${searchText}`;

                return `
                    <article class="parking-card" style="border-top: 5px solid #17317A;">
                        <div class="card-tags">
                            <span class="tag" style="background:#DBEAFE; color:#1E3A8A; border-color:#17317A;">
                                <i class="ph-bold ph-sparkle"></i> 推薦第 ${idx + 1} 名
                            </span>
                            <span class="tag">${lot.district || ""}</span>
                        </div>
                        <h3 style="margin: 8px 0 4px;">${lot.name}</h3>
                        <p style="font-size: 0.9rem; color: #059669; font-weight: bold;">
                            <i class="ph-bold ph-check-circle"></i> 推薦理由：${lot.reason}
                        </p>
                        <p style="font-size: 0.85rem; color: #4B5563; margin-top: 4px;">
                            <i class="ph-bold ph-map-pin"></i> ${lot.address || ""}
                        </p>
                        <a href="${mapUrl}" target="_blank" class="btn btn-primary" style="display:inline-block; margin-top:10px; text-decoration:none;">
                            <i class="ph-bold ph-navigation-arrow"></i> 開啟 Google 地圖導航
                        </a>
                    </article>
                `;
            }).join("");
        } catch (err) {
            summaryEl.textContent = "連線後端失敗，請稍後再試。";
        }
    }

    btnRecommend.addEventListener("click", runAiRecommend);
    input.addEventListener("keypress", (e) => {
        if (e.key === "Enter") runAiRecommend();
    });

    // 瀏覽器內建語音辨識（Web Speech API）
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
        btnVoice.addEventListener("click", () => {
            summaryEl.textContent = "您的瀏覽器不支援語音輸入，請改用 Chrome / Edge 或直接打字！";
        });
        return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = "zh-TW";
    recognition.interimResults = false;

    btnVoice.addEventListener("click", () => {
        summaryEl.textContent = "正在聆聽中...請說出需求（例如：我要在信義區停汽車要有充電樁）";
        btnVoice.innerHTML = `<i class="ph-bold ph-waveform"></i> 聆聽中...`;
        recognition.start();
    });

    recognition.onresult = (event) => {
        const transcript = event.results[0][0].transcript;
        input.value = transcript;
        btnVoice.innerHTML = `<i class="ph-bold ph-microphone"></i> 語音說需求`;
        runAiRecommend();
    };

    recognition.onerror = () => {
        btnVoice.innerHTML = `<i class="ph-bold ph-microphone"></i> 語音說需求`;
        summaryEl.textContent = "沒有聽到聲音或麥克風未授權，請再試一次或直接打字。";
    };

    recognition.onend = () => {
        btnVoice.innerHTML = `<i class="ph-bold ph-microphone"></i> 語音說需求`;
    };
})();
