/****************************************************
 *  App.js - 전체 JS 통합 파일
 *  - 차트 로딩
 *  - 스캐너 제어
 *  - CSV 미리보기
 *  - Bot 상태 조회
 ****************************************************/

let chart = null, candleSeries = null, volumeSeries = null;
let scanTimer = null;

/****************************************************
 * 초기 실행
 ****************************************************/
document.addEventListener('DOMContentLoaded', () => {
    if (typeof LightweightCharts !== 'undefined') initChart();
    updateStatus();
    updateBalance();
    setInterval(updateStatus, 2000);
    setInterval(updateBalance, 5000);
});

/****************************************************
 * 차트 초기화
 ****************************************************/
function initChart() {
    const container = document.getElementById('chart-container');
    container.innerHTML = '';

    chart = LightweightCharts.createChart(container, {
        width: container.clientWidth,
        height: 500,
        layout: { background: { color: '#ffffff' }, textColor: '#333' },
        grid: { vertLines: { color: '#f0f3fa' }, horzLines: { color: '#f0f3fa' } },
        rightPriceScale: { scaleMargins: { top: 0.1, bottom: 0.3 }, borderColor: '#D1D4DC' },
    });

    candleSeries = chart.addCandlestickSeries({
        upColor: '#ef5350', downColor: '#2962ff',
        borderUpColor: '#ef5350', borderDownColor: '#2962ff',
        wickUpColor: '#ef5350', wickDownColor: '#2962ff'
    });

    volumeSeries = chart.addHistogramSeries({
        priceFormat: { type: 'volume' },
        priceScaleId: ''
    });

    volumeSeries.priceScale().applyOptions({
        scaleMargins: { top: 0.8, bottom: 0 }
    });

    window.addEventListener('resize', () =>
        chart.resize(container.clientWidth, 500)
    );
}

/****************************************************
 * 차트 데이터 로딩
 ****************************************************/
async function loadChart() {
    const code = document.getElementById('stock-code').value;
    if (!code) return alert('종목을 입력하세요');

    try {
        const res = await fetch(`/get_chart_data?query=${encodeURIComponent(code)}`);
        const json = await res.json();
        if (json.error) return alert(json.error);
        if (!json.chart) return alert('데이터 없음');

        const candles = json.chart.map(d => ({
            time: d.time, open: d.open, high: d.high, low: d.low, close: d.close
        }));

        const volumes = json.chart.map(d => ({
            time: d.time, value: d.volume,
            color: d.close >= d.open ? 'rgba(239, 83, 80, 0.5)' : 'rgba(41, 98, 255, 0.5)'
        }));

        candleSeries.setData(candles);
        volumeSeries.setData(volumes);
        chart.timeScale().fitContent();

    } catch (e) {
        alert("로딩 실패");
    }
}

/****************************************************
 * 봇 제어
 ****************************************************/
async function controlBot(action) {
    await fetch(`/${action}`, { method: 'POST' });
}

/****************************************************
 * 봇 상태 업데이트
 ****************************************************/
async function updateStatus() {
    try {
        const res = await fetch('/status');
        const data = await res.json();

        document.getElementById('bot-status').className =
            data.running ? "badge bg-success me-2" : "badge bg-secondary me-2";

        document.getElementById('bot-status').innerText =
            data.running ? "실행 중" : "정지됨";

        if (data.last_log)
            document.getElementById('log-view').innerText = data.last_log;

    } catch (e) { }
}

/****************************************************
 * 잔고 업데이트
 ****************************************************/
async function updateBalance() {
    try {
        const res = await fetch('/get_all_balance');
        const data = await res.json();
        const list = document.getElementById('balance-list');
        list.innerHTML = "";

        const addItem = (name, qty, avg, type) => {
            const li = document.createElement('li');
            li.className = "list-group-item";
            li.innerHTML =
                `<b>${name}</b> <span class='badge bg-light text-dark border'>${type}</span><br>` +
                `<small>${qty}주 | 평단 ${parseInt(avg).toLocaleString()}</small>`;
            list.appendChild(li);
        };

        if (data.domestic?.output1)
            data.domestic.output1.forEach(i =>
                addItem(i.prdt_name, i.hldg_qty, i.pchs_avg_pric, '국내'));

        if (data.overseas?.output1)
            data.overseas.output1.forEach(i =>
                addItem(i.ovrs_item_name, i.ovrs_cblc_qty, i.pchs_avg_pric, '해외'));

    } catch (e) {}
}

/****************************************************
 * 스캔 시작 / 중지
 ****************************************************/
async function startScan() {
    if (!confirm("전체 종목 스캔을 시작하시겠습니까?")) return;

    await fetch('/scan/start', { method: 'POST' });

    if (scanTimer) clearInterval(scanTimer);
    scanTimer = setInterval(updateScanStatus, 1000);
}

async function stopScan() {
    await fetch('/scan/stop', { method: 'POST' });
    if (scanTimer) clearInterval(scanTimer);
    document.getElementById('scan-progress-text').innerText = "중지됨";
}

/****************************************************
 * 스캔 상태 업데이트
 ****************************************************/
async function updateScanStatus() {
    try {
        const res = await fetch('/scan/status');
        const data = await res.json();

        const percent = data.total > 0
            ? Math.round((data.current / data.total) * 100)
            : 0;

        document.getElementById('scan-progress-bar').style.width = percent + "%";
        document.getElementById('scan-progress-text').innerText =
            `${percent}% (${data.current}/${data.total})`;

        document.getElementById('current-scan-stock').innerText =
            data.current_stock || "-";

        // 결과 테이블 업데이트
        if (data.results.length > 0) {
            let html = "";
            data.results.forEach(item => {
                html += `
                    <tr>
                        <td>${item.code}</td>
                        <td class="fw-bold">${item.name}</td>
                        <td>${item.price.toLocaleString()}</td>
                        <td>${item.sma50} / ${item.sma200}</td>
                        <td><button class="btn btn-xs btn-outline-primary py-0"
                            onclick="document.getElementById('stock-code').value='${item.code}'; loadChart();">보기</button></td>
                    </tr>
                `;
            });
            document.getElementById('scan-result-body').innerHTML = html;
        }

        if (data.current >= data.total && data.total > 0) {
            clearInterval(scanTimer);
            document.getElementById('scan-progress-text').innerText = "완료";
            document.getElementById('scan-progress-bar').classList.remove('progress-bar-animated');
        }

    } catch (e) {}
}

/****************************************************
 * CSV — 텍스트 + 시그널 한 번에 처리
 ****************************************************/
async function readCSVAndPreview() {
    await loadCSV();
    await loadCSVPreview();
}

/****************************************************
 * CSV 텍스트 미리보기
 ****************************************************/
async function loadCSV() {
    try {
        const res = await fetch('/read_csv');
        const data = await res.json();

        const box = document.getElementById('csv-view');

        if (data.error) {
            box.textContent = "❌ 오류: " + data.error;
            return;
        }

        box.textContent =
            "📌 Sample Rows (Top 20):\n" + JSON.stringify(data.sample, null, 2);

    } catch (e) {
        document.getElementById('csv-view').textContent = "오류: " + e;
    }
}

/****************************************************
 * CSV → 신호 로딩
 ****************************************************/
async function loadCSVPreview() {
    const res = await fetch("/preview_csv_signals", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            // 원하는 CSV 파일 이름
            path: "backtesting_results.csv"
        })
    });

    const data = await res.json();

    if (data.status !== "ok") {
        alert("CSV 읽기 실패: " + data.message);
        return;
    }

    renderCSVPreview(data.data);
}

/****************************************************
 * CSV UI 시각적 렌더링
 ****************************************************/
function renderCSVPreview(items) {
    const container = document.getElementById("csvPreview");
    container.innerHTML = "";  // 초기화

    items.forEach(item => {
        const row = document.createElement("div");
        row.className = "csv-signal-item";

        let signalClass = "csv-neutral";
        if (item.signal === "LONG")  signalClass = "csv-long";
        if (item.signal === "SHORT") signalClass = "csv-short";

        row.innerHTML = `
            <span class="csv-video-badge">📺 ${item.video_id}</span>
            <span class="csv-ticker-badge">${item.ticker}</span>
            <span class="csv-signal-badge ${signalClass}">
                ${item.signal}
            </span>
        `;

        container.appendChild(row);
    });
}

