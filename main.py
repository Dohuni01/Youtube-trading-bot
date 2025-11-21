import uvicorn
from fastapi import FastAPI,Request
from starlette.responses import FileResponse
import asyncio
import threading
import datetime
import time
import pandas as pd 

import config
from stock_master import StockMaster
from kis_broker import KISBroker
from trading_bot import TradingBot
from fastapi.staticfiles import StaticFiles

# 필수 환경변수 검증
if not config.validate_keys(): exit() 

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
loop = None

print("--- [시스템 초기화] 마크 미너비니 봇 시작 ---")

# 1. 브로커(API) 및 종목 마스터 초기화
broker = KISBroker(config.MY_APP_KEY, config.MY_APP_SECRET, config.MY_ACCOUNT_PREFIX, config.MY_ACCOUNT_SUFFIX, config.IS_PAPER_TRADING)
stock_master = StockMaster(base_dir=".") 
stock_master.start_loading() 

# 2. 봇 초기화 (스캐너 및 DB 기능 포함)
# TradingBot 내부에서 DatabaseManager를 생성합니다.
bot = TradingBot(broker, config.MY_HTS_ID, stock_master)

@app.on_event("startup")
async def startup_event():
    global loop
    loop = asyncio.get_event_loop()
    
    # [옵션] 서버 켜자마자 자동 스캔 스케줄러를 시작하려면 아래 주석 해제
    # bot.start_periodic_scan(interval_hours=24)

@app.get("/")
async def index(): return FileResponse('templates/index.html')

# === 봇 상태 및 제어 ===
@app.get("/status")
async def status(): return bot.get_status()

@app.post("/start")
async def start():
    """ 매매 봇 시작 (주문 실행) """
    if not bot.running: threading.Thread(target=bot.start, daemon=True).start()
    return {"msg": "매매 엔진 시작됨"}

@app.post("/stop")
async def stop():
    """ 매매 봇 정지 """
    if bot.running: threading.Thread(target=bot.stop, daemon=True).start()
    return {"msg": "매매 엔진 정지됨"}

# === 스캐너(종목 발굴) 제어 ===
@app.post("/scan/start")
async def start_scan():
    """ 즉시 스캔 시작 (수동) """
    return bot.start_scan()

@app.post("/scan/stop")
async def stop_scan():
    return bot.stop_scan()

@app.get("/scan/status")
async def scan_status():
    return bot.get_scan_status()

# === 스케줄러(자동 스캔) 제어 ===
@app.post("/scheduler/start")
async def start_scheduler(hours: int = 24):
    """ 주기적 자동 스캔 활성화 (기본 24시간) """
    return bot.start_periodic_scan(interval_hours=hours)

@app.post("/scheduler/stop")
async def stop_scheduler():
    return bot.stop_periodic_scan()

# === 정보 조회 (잔고, 내역) ===
@app.get("/get_all_balance")
async def get_balance():
    def fetch():
        return {"domestic": broker.get_balance(), "overseas": broker.get_overseas_balance()}
    return await loop.run_in_executor(None, fetch)

@app.get("/get_all_history")
async def get_history():
    today = datetime.date.today().strftime("%Y%m%d")
    def fetch():
        return {"domestic": broker.get_order_history(today, today), "overseas": broker.get_overseas_order_history(today, today)}
    return await loop.run_in_executor(None, fetch)

@app.get("/read_csv")
async def read_csv():
    import pandas as pd
    try:
        df = pd.read_csv("backtesting_results.csv")
        return {
            "columns": list(df.columns),
            "sample": df.head(20).to_dict(orient="records")
        }
    except Exception as e:
        return {"error": str(e)}

@app.post("/preview_csv_signals")
async def preview_csv_signals(request: Request):
    data = await request.json()
    file_path = data.get("path")

    try:
        df = pd.read_csv(file_path)

        preview = []
        for _, row in df.iterrows():
            preview.append({
                "video_id": row["video_id"],
                "ticker": row["ticker"],
                "signal": row["signal"],
                "combined_score": row["combined_score"],
                "confidence": row["confidence"],
                "surge_score": row["surge_score"]
            })

        return {"status": "ok", "data": preview}

    except Exception as e:
        return {"status": "error", "message": str(e)}

# === 차트 데이터 (일봉 전용) ===
@app.get("/get_chart_data")
async def get_chart(query: str):
    """
    종목의 일봉(Daily) 데이터를 반환 (최근 1년치)
    """
    stock_info = stock_master.find_stock(query)
    if not stock_info:
        return {"error": f"'{query}' 종목을 찾을 수 없습니다."}

    def fetch_and_format():
        chart_data = []
        
        # 최근 1년치 데이터 조회
        target_years = 1 
        chunk_days = 90 
        
        target_start_dt = datetime.date.today() - datetime.timedelta(days=365 * target_years)
        target_start_str = target_start_dt.strftime("%Y%m%d")

        # (1) 국내 주식 일봉
        if stock_info["type"] == "domestic":
            end_dt = datetime.date.today()
            current_start = end_dt
            
            while True:
                start_dt = current_start - datetime.timedelta(days=chunk_days)
                if start_dt < target_start_dt: start_dt = target_start_dt

                res = broker.get_daily_price_chart(
                    stock_info["code"], 
                    start_date=start_dt.strftime("%Y%m%d"), 
                    end_date=current_start.strftime("%Y%m%d")
                )
                
                if not res or res.get("rt_cd") != "0": break
                items = res.get("output2", [])
                if not items: break
                
                for p in items:
                    dt = p.get("stck_bsop_date")
                    if dt:
                        chart_data.append({
                            "time": f"{dt[:4]}-{dt[4:6]}-{dt[6:]}",
                            "open": int(p.get("stck_oprc")),
                            "high": int(p.get("stck_hgpr")),
                            "low": int(p.get("stck_lwpr")),
                            "close": int(p.get("stck_clpr")),
                            "volume": int(p.get("acml_vol"))
                        })
                
                if start_dt <= target_start_dt: break
                current_start = start_dt - datetime.timedelta(days=1)
                if current_start < target_start_dt: break
                time.sleep(0.2)

        # (2) 해외 주식 일봉
        elif stock_info["type"] == "overseas":
            next_key = ""
            # 해외는 1년치 확보를 위해 약 12페이지 조회
            for _ in range(12): 
                res = broker.get_overseas_daily_price_chart(stock_info["code"], stock_info["market"], next_key=next_key)
                if not res or res.get("rt_cd") != "0": break
                items = res.get("output2", [])
                if not items: break
                
                for p in items:
                    dt = p.get("xymd")
                    if dt:
                        chart_data.append({
                            "time": f"{dt[:4]}-{dt[4:6]}-{dt[6:]}",
                            "open": float(p.get("open")),
                            "high": float(p.get("high")),
                            "low": float(p.get("low")),
                            "close": float(p.get("clos")),
                            "volume": int(p.get("tvol"))
                        })
                        if dt < target_start_str: next_key = None; break
                
                if not next_key: break
                next_key = items[-1].get("xymd") 
                if not next_key: break
                time.sleep(0.2)

        # 정렬 및 중복 제거
        chart_data.sort(key=lambda x: x["time"])
        unique_data = []
        seen = set()
        for d in chart_data:
            if d["time"] not in seen:
                unique_data.append(d)
                seen.add(d["time"])

        return unique_data

    try:
        result_data = await loop.run_in_executor(None, fetch_and_format)
        if not result_data: return {"error": "데이터 조회 실패"}
        return {"info": stock_info, "chart": result_data}
    except Exception as e:
        return {"error": str(e)}

if __name__ == "__main__":
    print(">>> [시스템] 마스터 DB 로딩 대기 중...")
    stock_master.wait_for_load()
    print(">>> [서버 시작] http://localhost:5000")
    uvicorn.run(app, host='0.0.0.0', port=5000, reload=False)