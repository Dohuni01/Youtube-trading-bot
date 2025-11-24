import threading
import time
import datetime
import pandas as pd
import os
from copy import deepcopy
from kis_websocket import KISWebSocketClient
import config
from youtube_strategy import YouTubeStrategy

class TradingBot:
    """
    [백테스트 & 유튜브 하이브리드 봇]
    - 스캐너/DB 제거 (가볍게 유지)
    - 'backtesting_results.csv' 데이터와 '실시간 유튜브' 신호로 매매
    - 기술적 지표(RSI, MACD, BB) 앙상블 조건 추가
    """
    def __init__(self, broker, hts_id, stock_master=None):
        self.broker = broker
        self.hts_id = hts_id
        self.stock_master = stock_master
        
        self.ws_client = None
        self.monitor_thread = None
        self.running = False
        self.lock = threading.Lock() 
        
        # 1. 전략 초기화 (백테스트 CSV 기반)
        self.strategies = {} 
        self.backtest_df = self._load_backtesting_csv()
        self._init_strategies_from_backtest()
        
        self.positions = {}
        self.last_log = "하이브리드 봇 준비 완료."
        self._init_positions()
        
        # 2. 유튜브 전략 초기화
        self.youtube_bot = YouTubeStrategy(
            config.YOUTUBE_API_KEY, config.GEMINI_API_KEYS, 
            config.MODEL_FILE_PATH, config.YOUTUBE_CHANNEL_ID
        )
        self.youtube_thread = None

    def log(self, message):
        timestamp = datetime.datetime.now().strftime('%H:%M:%S')
        full_msg = f"[{timestamp}] {message}"
        print(full_msg)
        self.last_log = full_msg

    def _load_backtesting_csv(self):
        """ backtesting_results.csv 파일 로딩 """
        try:
            file_paths = ["backtesting_results.csv", "auto_stock/backtesting_results.csv"]
            for fp in file_paths:
                if os.path.exists(fp):
                    df = pd.read_csv(fp)
                    df['ticker'] = df['ticker'].astype(str).str.upper()
                    self.log(f"[시스템] 백테스트 파일 로드 완료: {fp}")
                    return df
            self.log("[경고] 백테스트 CSV 파일을 찾을 수 없습니다.")
            return pd.DataFrame()
        except Exception as e:
            self.log(f"[오류] 백테스트 로드 실패: {e}")
            return pd.DataFrame()

    def _init_strategies_from_backtest(self):
        """ CSV 종목들을 감시 리스트에 등록 """
        if self.backtest_df.empty: return

        count = 0
        for _, row in self.backtest_df.iterrows():
            code = row['ticker']
            # 기본 전략 설정 (해외 주식 가정)
            self.strategies[code] = {
                "type": "overseas", "market": "NASD", "name": code,
                "buy_price": 0, "sell_price": 0, "stop_loss_pct": 0.05, "order_qty": 1,
                # 백테스트 지표 저장
                "signal": row.get("signal", "NEUTRAL"),
                "combined_score": float(row.get("combined_score", 0)),
                "confidence": float(row.get("confidence", 0)),
                "surge_score": float(row.get("surge_score", 0)),
                "ticker_edge": float(row.get("return_pct", 0)) / 100.0
            }
            count += 1
            
        self.log(f"[시스템] {count}개 종목을 감시 리스트에 등록했습니다.")

    # =========================================================
    #  메인 봇 실행/정지
    # =========================================================
    def start(self):
        if self.running: return
        self.running = True
        self.log("[봇] 자동매매 엔진 시작")
        
        approval_key = self.broker.get_approval_key()
        if not approval_key: return self.stop()
        
        self._sync_balance()
        
        # 1. 웹소켓 (체결 수신용)
        self.ws_client = KISWebSocketClient(self.broker, self, approval_key, self.hts_id)
        self.ws_client.connect()
        
        # 2. 메인 감시 루프 (시세 & 기술적 지표)
        self.monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self.monitor_thread.start()

        # 3. 유튜브 감시 스레드
        self.youtube_thread = threading.Thread(target=self._youtube_loop, daemon=True)
        self.youtube_thread.start()
        self.log("[봇] 유튜브 실시간 감시 시작")

    def stop(self):
        if not self.running: return
        self.running = False
        if self.ws_client: self.ws_client.ws.close()
        if self.monitor_thread: self.monitor_thread.join(timeout=3)
        if self.youtube_thread: self.youtube_thread.join(timeout=1)
        self.log("[봇] 엔진 정지")

    # =========================================================
    #  시세 감시 및 매매 실행
    # =========================================================
    def _monitor_loop(self):
        """ 등록된 종목들의 시세를 주기적으로 확인하고 전략 실행 """
        while self.running:
            try:
                targets = list(self.strategies.items())
                
                for code, strat in targets:
                    current_price = 0.0
                    
                    # (A) 해외 주식 시세 조회
                    if strat["type"] == "overseas":
                        res = self.broker.get_overseas_price(code, strat["market"])
                        if res and res.get('output'):
                            current_price = float(res['output']['last'])
                    
                    # (B) 국내 주식 시세 조회
                    else:
                        res = self.broker.get_daily_price_chart(code) 
                        if res and res.get('output2'): 
                            current_price = float(res['output2'][0]['stck_clpr'])

                    if current_price > 0:
                        self.positions[code]["last_known_price"] = current_price
                        self.run_strategy(code, current_price)
                    
                    time.sleep(0.2) # API 과부하 방지

                self._check_orders() 
                time.sleep(1)
                
            except Exception as e:
                self.log(f"[감시 루프 에러] {e}")
                time.sleep(5)

    def run_strategy(self, code, price):
        """
        [전략] 
        1. 백테스트 조건 만족 시 매수 
        2. 기술적 지표(RSI+MACD+BB) 앙상블 만족 시 매수
        3. 목표 수익률 도달 시 매도
        """
        strat = self.strategies.get(code)
        if not strat: return
        pos = self.positions.get(code)
        if not pos: return

        # 1. 보유 중 (매도 관리)
        if pos["state"] == "POSITION":
            avg_price = pos["avg_price"] if pos["avg_price"] > 0 else price
            profit_rate = (price - avg_price) / avg_price
            
            # 손절 (-5%)
            if profit_rate <= -strat["stop_loss_pct"]:
                self.log(f"[손절] {code} {profit_rate*100:.2f}%")
                self._execute_sell(code, pos, strat)
            # 익절 (+10%)
            elif profit_rate >= 0.10:
                self.log(f"[익절] {code} {profit_rate*100:.2f}%")
                self._execute_sell(code, pos, strat)
            return

        # 2. 미보유 (매수 진입)
        if pos["state"] == "IDLE":
            is_buy = False
            reason = ""

            # (A) 백테스트 데이터 조건
            signal = strat.get("signal")
            if (signal == "LONG" and 
                strat.get("combined_score", 0) >= 0.30 and 
                strat.get("confidence", 0) >= 0.55 and
                strat.get("surge_score", 0) >= 3.0 and
                strat.get("ticker_edge", 0) >= 0.01):
                
                is_buy = True
                reason = "백테스트"

            # (B) 기술적 지표 앙상블 조건 (백테스트 조건 아닐 때 확인)
            if not is_buy:
                is_ok, indicators = self._check_technical_ensemble(code, price)
                if is_ok:
                    is_buy = True
                    reason = f"기술적지표(RSI:{indicators.get('rsi',0):.1f})"

            # 매수 실행
            if is_buy:
                qty = strat.get("order_qty", 1)
                self.log(f"[매수 진입] {code} ({reason}) 현재가 ${price}")
                
                if strat["type"] == "overseas":
                    res = self.broker.order_overseas_buy(code, qty, price * 1.01, strat["market"])
                else:
                    res = self.broker.order_cash_buy(code, qty, price)
                
                if res and res.get("rt_cd") == "0":
                    pos["state"] = "ORDERED_BUY"
                    try: pos["current_order_id"] = res["output"]["ODNO"]
                    except: pass

    def _check_technical_ensemble(self, code, current_price):
        """
        실시간 기술적 지표 분석 (RSI, MACD, BB)
        반환: (성공여부, 지표dict)
        """
        try:
            # 100일치 일봉 데이터 확보
            chart_data = self._fetch_daily_data_for_analysis(code)
            if len(chart_data) < 30: return False, {}

            df = pd.DataFrame(chart_data)
            close = df['close']
            
            # 지표 계산
            # 1. RSI (14)
            delta = close.diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
            rs = gain / loss
            rsi = 100 - (100 / (1 + rs)).iloc[-1]
            
            # 2. MACD (12, 26, 9)
            k = close.ewm(span=12, adjust=False).mean()
            d = close.ewm(span=26, adjust=False).mean()
            macd = k - d
            signal = macd.ewm(span=9, adjust=False).mean()
            macd_val = macd.iloc[-1]
            signal_val = signal.iloc[-1]
            
            # 3. BB (20, 2)
            ma20 = close.rolling(window=20).mean()
            std = close.rolling(window=20).std()
            lower_band = (ma20 - 2 * std).iloc[-1]
            
            # 조건 체크 (2개 이상 만족)
            score = 0
            if rsi < 40: score += 1
            if current_price <= lower_band * 1.05: score += 1
            if macd_val > signal_val: score += 1
            
            if score >= 2:
                return True, {"rsi": rsi, "macd": macd_val}
            return False, {}
            
        except: return False, {}

    def _fetch_daily_data_for_analysis(self, code):
        """ 기술적 분석용 일봉 데이터 조회 """
        end_dt = datetime.date.today().strftime("%Y%m%d")
        start_dt = (datetime.date.today() - datetime.timedelta(days=150)).strftime("%Y%m%d")
        
        # 해외 주식은 get_overseas_daily_price_chart 사용
        # (주의: 국내/해외 구분이 필요하지만, 여기선 해외 위주로 작성됨)
        res = self.broker.get_overseas_daily_price_chart(code, "NASD") 
        data = []
        if res and res.get("output2"):
            for p in res["output2"]:
                if p.get("clos"):
                    data.append({"close": float(p["clos"])})
        return list(reversed(data))

    def _execute_sell(self, code, pos, strat):
        if strat["type"] == "domestic":
            self.broker.order_cash_sell(code, pos["position_qty"], 0, div="03") 
        else:
            price = pos.get("last_known_price", 0) * 0.99
            self.broker.order_overseas_sell(code, pos["position_qty"], price, strat["market"])
        pos["state"] = "ORDERED_SELL"

    # =========================================================
    #  유튜브 감시 루프
    # =========================================================
    def _youtube_loop(self):
        while self.running:
            try:
                signals = self.youtube_bot.check_signals()
                for s in signals:
                    ticker, score = s['ticker'], s['score']
                    self.log(f"🚀 [유튜브 포착] {ticker} (점수: {score:.2f}) -> 매수 시도")
                    
                    res = self.broker.get_overseas_price(ticker, "NASD")
                    if res and res.get('rt_cd') == '0':
                        curr = float(res['output']['last'])
                        if curr > 0:
                            self.broker.order_overseas_buy(ticker, 1, curr * 1.01, "NASD")
                            
                for _ in range(900): # 15분 대기
                    if not self.running: break
                    time.sleep(1)
            except Exception as e:
                self.log(f"[유튜브 오류] {e}")
                time.sleep(60)

    # =========================================================
    #  기본 유틸리티
    # =========================================================
    def _init_positions(self):
        self.positions = {}
        for code, strat in self.strategies.items():
            self.positions[code] = {
                "state": "IDLE", "position_qty": 0, "avg_price": 0, 
                "current_order_id": None, "name": strat["name"]
            }

    def _sync_balance(self):
        with self.lock:
            try:
                bal = self.broker.get_overseas_balance()
                if bal and bal.get("output1"):
                    for s in bal["output1"]:
                        c = s["ovrs_pdno"]
                        if c not in self.strategies:
                            self.strategies[c] = {
                                "type": "overseas", "market": "NASD", "name": s["ovrs_item_name"],
                                "buy_price": 0, "sell_price": 0, "stop_loss_pct": 0.05, "order_qty": 1
                            }
                            self.positions[c] = {"state": "POSITION", "position_qty": 0, "avg_price": 0, "name": s["ovrs_item_name"]}
                        
                        if c in self.positions:
                            self.positions[c]["state"] = "POSITION"
                            self.positions[c]["position_qty"] = int(s["ovrs_cblc_qty"])
                            self.positions[c]["avg_price"] = float(s["pchs_avg_pric"])
            except: pass

    def _check_orders(self): pass 

    def get_status(self):
        with self.lock:
            return {
                "running": self.running, 
                "positions": deepcopy(self.positions), 
                "strategies": self.strategies, 
                "last_log": self.last_log
            }
    
    # 불필요한 스캐너 함수들 (인터페이스 유지를 위해 빈 함수로 둠)
    def start_periodic_scan(self, interval_hours=24): pass
    def stop_periodic_scan(self): pass
    def start_scan(self): pass
    def stop_scan(self): pass
    def get_scan_status(self): return self.scan_status