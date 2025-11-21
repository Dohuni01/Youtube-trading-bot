import threading
import time
import datetime
import pandas as pd
from copy import deepcopy
from kis_websocket import KISWebSocketClient
from database import DatabaseManager

class TradingBot:
    """
    [마크 미너비니 전략 봇]
    - Trend Template (기술적 추세) 기반 전 종목 스캐닝
    - DB 저장 및 주기적 업데이트 지원
    """
    def __init__(self, broker, hts_id, stock_master=None):
        self.broker = broker
        self.hts_id = hts_id
        self.stock_master = stock_master
        
        self.db = DatabaseManager() # DB 매니저
        
        self.ws_client = None
        self.monitor_thread = None
        self.running = False
        self.lock = threading.Lock() 
        
        # 초기 전략: DB에서 미너비니 조건 만족했던 종목 로드
        self.strategies = {} 
        self._load_strategies_from_db()
        
        self.positions = {}
        self.last_log = "미너비니 전략 봇 준비 완료."
        self._init_positions()
        
        # 스캐너 상태
        self.scanning = False
        self.scan_thread = None
        self.scan_status = {"total": 0, "current": 0, "found_count": 0, "results": [], "current_stock": ""}
        
        # 스케줄러 상태
        self.scheduler_thread = None
        self.scheduler_running = False

        #Backtest읽기 (기능추가)
        self.backtest = self._load_backtesting_csv()
        self._attach_backtest_to_strategies()


    def log(self, message):
        timestamp = datetime.datetime.now().strftime('%H:%M:%S')
        full_msg = f"[{timestamp}] {message}"
        print(full_msg)
        self.last_log = full_msg

    def _load_strategies_from_db(self):
        """ DB에 저장된 종목 불러오기 """
        candidates = self.db.get_recent_candidates()
        for cand in candidates:
            # DB에 저장된 종목은 이미 조건을 통과한 것임
            self.strategies[cand['code']] = {
                "type": "domestic", "market": "KRX", "name": cand['name'],
                "buy_price": 0, "sell_price": 0, "stop_loss_pct": 0.05, "order_qty": 1
            }
        print(f"[시스템] DB에서 {len(self.strategies)}개 관심 종목 로드 완료.")

    # =========================================================
    #  주기적 자동 스캔 (Scheduler)
    # =========================================================
    def start_periodic_scan(self, interval_hours=24):
        if self.scheduler_running: return {"msg": "스케줄러가 이미 실행 중입니다."}
        self.scheduler_running = True
        self.scheduler_thread = threading.Thread(target=self._scheduler_loop, args=(interval_hours,), daemon=True)
        self.scheduler_thread.start()
        self.log(f"[스케줄러] {interval_hours}시간마다 미너비니 스캔이 실행됩니다.")
        return {"msg": "자동 스캔 시작됨."}

    def stop_periodic_scan(self):
        self.scheduler_running = False
        return {"msg": "자동 스캔 종료 요청."}

    def _scheduler_loop(self, interval_hours):
        while self.scheduler_running:
            if not self.scanning:
                self.log("[스케줄러] 정기 스캔 시작.")
                self.start_scan()
            
            # 대기 (1분 단위 체크)
            for _ in range(interval_hours * 60):
                if not self.scheduler_running: break
                time.sleep(60)

    # =========================================================
    #  [핵심] 마크 미너비니 스캐너
    # =========================================================
    def start_scan(self):
        if self.scanning: return {"msg": "이미 스캔 중입니다."}
        if not self.stock_master or not self.stock_master.is_loaded:
            return {"msg": "종목 DB 로딩 중..."}

        self.scanning = True
        self.scan_status = {"total": 0, "current": 0, "found_count": 0, "results": [], "current_stock": "준비 중..."}
        
        self.scan_thread = threading.Thread(target=self._minervini_scan_loop, daemon=True)
        self.scan_thread.start()
        return {"msg": "미너비니 전략 스캔 시작."}

    def stop_scan(self):
        self.scanning = False
        return {"msg": "스캔 중지 요청."}

    def get_scan_status(self):
        return self.scan_status

    def _minervini_scan_loop(self):
        self.log("[Scanner] 마크 미너비니 Trend Template 스캔 시작")
        all_stocks = self.stock_master.get_all_domestic_codes()
        self.scan_status["total"] = len(all_stocks)
        
        found_stocks = []
        
        for idx, stock in enumerate(all_stocks):
            if not self.scanning: break
            
            self.scan_status["current"] = idx + 1
            self.scan_status["current_stock"] = f"{stock['name']}"
            
            try:
                # 1. 미너비니 조건 검사
                is_ok, price_info = self._check_trend_template(stock["code"])
                
                if is_ok:
                    self.log(f"[발견] {stock['name']} : 추세 조건 만족! ({price_info['current']}원)")
                    
                    # 2. DB 저장을 위한 데이터 구성
                    # (f_score -> SMA50, m_score -> SMA200 으로 매핑하여 저장)
                    stock_data = {
                        "code": stock["code"],
                        "name": stock["name"],
                        "f_score": price_info['sma50'],   # DB 필드 재활용
                        "m_score": price_info['sma200'],  # DB 필드 재활용
                        "llm_score": 1,                   # 1 = 통과 표시
                        "news_summary": "Minervini Trend Template Passed"
                    }
                    
                    # 3. DB 저장 및 상태 업데이트
                    self.db.save_scan_result(stock_data)
                    
                    found_stocks.append(stock)
                    self.scan_status["results"].append(stock_data)
                    self.scan_status["found_count"] += 1
                    
            except Exception as e:
                # 개별 종목 에러는 넘어가고 계속 진행
                pass

            time.sleep(0.2) # API 호출 제한 (TPS 방지)

        self.scanning = False
        self.scan_status["current_stock"] = "완료"
        self.log(f"[Scanner] 스캔 완료. 총 {len(found_stocks)}개 종목 발굴 및 DB 저장됨.")
        
        # 4. 봇 전략 리스트에 즉시 반영
        self._register_strategies(found_stocks)

    def _check_trend_template(self, code):
        """
        [미너비니 Trend Template 조건]
        1. 현주가 > 150일, 200일 이평선
        2. 150일 > 200일 이평선
        3. 200일 이평선 상승 추세 (1달 전 대비)
        4. 50일 > 150일, 200일 이평선
        5. 현주가 > 50일 이평선
        6. 현주가 > 52주 신저가 + 25%
        7. 현주가 > 52주 신고가 - 25% (신고가 근접)
        """
        # 약 300일치 데이터 확보
        chart_data = self._fetch_daily_data(code)
        if len(chart_data) < 200: return False, {}

        df = pd.DataFrame(chart_data)
        
        # 주요 지표 계산
        current_close = df.iloc[-1]['close']
        sma_50 = df['close'].rolling(window=50).mean().iloc[-1]
        sma_150 = df['close'].rolling(window=150).mean().iloc[-1]
        sma_200 = df['close'].rolling(window=200).mean().iloc[-1]
        sma_200_20ago = df['close'].rolling(window=200).mean().iloc[-20]
        
        # 52주(약 250거래일) 신고가/신저가
        # 데이터가 부족하면 있는 만큼만 계산
        lookback = min(len(df), 250)
        high_52w = df['close'].rolling(window=lookback).max().iloc[-1]
        low_52w = df['close'].rolling(window=lookback).min().iloc[-1]

        # 조건 검증
        conditions = [
            current_close > sma_150,
            current_close > sma_200,
            sma_150 > sma_200,
            sma_200 > sma_200_20ago,
            sma_50 > sma_150,
            sma_50 > sma_200,
            current_close > sma_50,
            current_close >= (low_52w * 1.25), # 바닥 대비 25% 상승
            current_close >= (high_52w * 0.75) # 신고가 대비 25% 이내 (75% 이상 지점)
        ]

        if all(conditions):
            return True, {"current": current_close, "sma50": sma_50, "sma200": sma_200}
        else:
            return False, {}

    def _fetch_daily_data(self, code):
        """ API로 일봉 데이터 가져오기 (약 1.5년치) """
        data = []
        end_dt = datetime.date.today().strftime("%Y%m%d")
        start_dt = (datetime.date.today() - datetime.timedelta(days=400)).strftime("%Y%m%d")
        
        res = self.broker.get_daily_price_chart(code, start_date=start_dt, end_date=end_dt)
        if res and res.get("output2"):
            for p in res["output2"]:
                data.append({"close": float(p["stck_clpr"])})
        
        return list(reversed(data)) # 과거 -> 최신 정렬

    def _register_strategies(self, stocks):
        for s in stocks:
            self.strategies[s["code"]] = {
                "type": "domestic", "market": "KRX", "name": s["name"],
                "buy_price": 0, "sell_price": 0, "stop_loss_pct": 0.05, "order_qty": 1
            }
        self._init_positions()

    # =========================================================
    #  기본 봇 기능
    # =========================================================
    def _init_positions(self):
        self.positions = {}
        for code, strat in self.strategies.items():
            self.positions[code] = {
                "state": "IDLE", "position_qty": 0, "avg_price": 0,
                "current_order_id": None, "last_known_price": 0, "name": strat["name"]
            }

    def start(self):
        if self.running: return
        self.running = True
        self.log("[봇] 자동매매 엔진 시작")
        
        approval_key = self.broker.get_approval_key()
        if not approval_key: return self.stop()
        
        self._load_strategies_from_db() # DB 재확인
        self._sync_balance()
        
        self.ws_client = KISWebSocketClient(self.broker, self, approval_key, self.hts_id)
        self.ws_client.connect()
        self.monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self.monitor_thread.start()

    def stop(self):
        if not self.running: return
        self.running = False
        if self.ws_client: self.ws_client.ws.close()
        if self.monitor_thread: self.monitor_thread.join(timeout=3)
        self.log("[봇] 엔진 정지")

    def _sync_balance(self):
        with self.lock:
            try:
                bal = self.broker.get_balance()
                if bal and bal.get("output1"):
                    for s in bal["output1"]:
                        c = s["pdno"]
                        if c in self.positions:
                            self.positions[c]["state"] = "POSITION"
                            self.positions[c]["position_qty"] = int(s["hldg_qty"])
            except: pass

    def get_status(self):
        with self.lock:
            return {
                "running": self.running, 
                "positions": deepcopy(self.positions), 
                "strategies": self.strategies, 
                "last_log": self.last_log,
                "scheduler": self.scheduler_running
            }

    #기능추가
    def _load_backtesting_csv(self):
        """
        backtesting_results.csv 파일 로딩
        """
        try:
            df = pd.read_csv("backtesting_results.csv")
            # 티커 이름을 Uppercase로 통일
            df['ticker'] = df['ticker'].astype(str).str.upper()
            return df
        except Exception as e:
            print("[백테스트 로드 오류]", e)
            return pd.DataFrame()
    #기능추가
    def _attach_backtest_to_strategies(self):
        """
        각 전략(strategies)에 backtesting 결과값을 연결
        """
        if self.backtest.empty:
            return

        for code, strat in self.strategies.items():
            row = None

            # code(종목코드) 또는 name(종목명)으로 찾기
            # 예: AAPL, TSLA 같은 미국 티커는 이쪽
            row = self.backtest[self.backtest['ticker'] == code]

            if row is None or len(row) == 0:
                continue

            row = row.iloc[-1]  # 최신 1개

            strat["signal"] = row.get("signal", "NEUTRAL")
            strat["combined_score"] = float(row.get("combined_score", 0))
            strat["confidence"] = float(row.get("confidence", 0))
            strat["surge_score"] = float(row.get("surge_score", 0))
            
            # 과거 백테스트 평균 edge = return_pct / 100
            strat["ticker_edge"] = float(row.get("return_pct", 0)) / 100.0

    def run_strategy(self, code, price):
        """
        백테스팅 기반 매수 전략 (단순 버전)
        CSV(backtesting_results.csv) 기반으로만 판단.
        """

        strat = self.strategies.get(code)
        if not strat:
            return

        pos = self.positions[code]

        # 0) 이미 보유 중이면 아무것도 하지 않음
        if pos["state"] == "POSITION":
            return

        # ============================================
        # 1) 백테스팅 기반 조건 (CSV 기반)
        # ============================================
        signal = strat.get("signal")            # LONG / SHORT / NEUTRAL
        combined_score = strat.get("combined_score", 0)
        confidence = strat.get("confidence", 0)
        surge_score = strat.get("surge_score", 0)
        ticker_edge = strat.get("ticker_edge", 0)  # 과거 백테스트 평균 수익률

        # 조건 완전 축소 버전 (CSV만 사용)
        if signal != "LONG":
            return
        if combined_score < 0.30:
            return
        if confidence < 0.55:
            return
        if surge_score < 3.0:
            return
        if ticker_edge < 0.01:  # +1% 미만이면 edge 없음
            return

        # ============================================
        # 2) 최종 매수 (백테스트 조건만 충족 시 즉시 매수)
        # ============================================
        qty = strat.get("order_qty", 1)
        order = self.broker.order_cash_buy(code, qty, price)

        if order and order.get("order_id"):
            pos["state"] = "POSITION"
            pos["position_qty"] = qty
            pos["avg_price"] = price
            pos["current_order_id"] = order["order_id"]

            self.log(
                f"[매수] {code} | (백테스트 기반)"
                f" score={combined_score:.2f}, conf={confidence:.2f}, "
                f"surge={surge_score:.2f}, edge={ticker_edge:.2f}, price={price}"
            )

    def _monitor_loop(self):
        while self.running: time.sleep(1)