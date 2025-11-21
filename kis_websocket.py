import websocket
import threading
import json
import time

class KISWebSocketClient:
    """
    한국투자증권 WebSocket (실시간 시세 수신기)
    (실전투자 시 해외주식 호가 구독 로직 포함)
    """
    def __init__(self, broker, bot, approval_key, hts_id):
        self.broker = broker
        self.bot = bot # TradingBot 객체
        self.approval_key = approval_key
        self.hts_id = hts_id
        self.ws = None
        self.thread = None
        
        if self.broker.IS_PAPER_TRADING:
            self.ws_domain = "ws://ops.koreainvestment.com:31000" # 모의 (source: 25)
        else:
            self.ws_domain = "ws://ops.koreainvestment.com:21000" # 실전 (source: 25)
        print(f"=== {'모의' if self.broker.IS_PAPER_TRADING else '실전'}투자 환경(WebSocket)으로 실행됩니다. ===")

    def _on_message(self, ws, message):
        """ 웹소켓 메시지 수신 시 호출되는 콜백 함수 """
        try:
            if message.startswith("{") and "PINGPONG" in message:
                print("[WS] PINGPONG 수신 (세션 유지)", end='\r')
                self.ws.send(message)
                return
            if message.startswith("{"):
                data = json.loads(message)
                if data.get("body", {}).get("rt_cd") == "0":
                    self.bot.log(f"[WS] 구독 성공: {data['body']['msg1']}")
                else:
                    self.bot.log(f"[WS] 구독 실패: {data['body'].get('msg1', message)}")
                return
                
            # (1) 국내주식 실시간 체결가 (H0STCNT0) (source: 26)
            if message.startswith("0|H0STCNT0"): 
                parts = message.split('|')
                data_str = parts[3]
                fields = data_str.split('^')
                code = fields[0] # "005930"
                current_price = int(fields[2]) # [2] 현재가 (source: 32)
                
                if code in self.bot.strategies:
                    self.bot.run_strategy(code, current_price)
            
            # (2) 해외주식 실시간 1호가 (HDFSASP0) (source: 37)
            # (실전투자일 때만 수신됨)
            elif message.startswith("0|HDFSASP0"):
                parts = message.split('|')
                data_str = parts[3]
                fields = data_str.split('^')
                
                rsym = fields[0] # 예: NASDAAPL (source: 37)
                code = rsym[4:]  # "AAPL" (NASD + AAPL)
                if code not in self.bot.strategies: # 예외 처리 (e.g. "NAS")
                    code = rsym[3:] # "AAPL" (NAS + AAPL)

                ask_price = float(fields[9]) # [9] 'pask1' (매도호가1) (source: 37)
                bid_price = float(fields[8]) # [8] 'pbid1' (매수호가1) (source: 37)
                
                if code in self.bot.strategies and (ask_price > 0 or bid_price > 0):
                    current_state = self.bot.positions[code]["state"]
                    # 매도 신호를 찾을 때(POSITION)는 매수 호가(bid_price)를 기준
                    if current_state == "POSITION":
                        if bid_price > 0:
                            self.bot.log(f"  [해외 시세] {self.bot.positions[code]['name']} 매수호가 {bid_price} (WS)", end='\r')
                            self.bot.run_strategy(code, bid_price)
                    # 매수 신호를 찾을 때(IDLE)는 매도 호가(ask_price)를 기준
                    else:
                        if ask_price > 0:
                            self.bot.log(f"  [해외 시세] {self.bot.positions[code]['name']} 매도호가 {ask_price} (WS)", end='\r')
                            self.bot.run_strategy(code, ask_price)

            # (3) 국내주식 실시간 주문/체결 통보 (H0STCNI9/H0STCNI0) (source: 28)
            elif message.startswith("1|H0STCNI0") or message.startswith("1|H0STCNI9"):
                 self.bot.log(f"[WS] 국내 실시간 주문/체결 통보 수신 (암호화됨)")
                 pass
            
            # (4) 해외주식 실시간 주문/체결 통보 (H0GSCNI9/H0GSCNI0) (source: 34)
            elif message.startswith("1|H0GSCNI0") or message.startswith("1|H0GSCNI9"):
                 self.bot.log(f"[WS] 해외 실시간 주문/체결 통보 수신 (암호화됨)")
                 pass
                
        except Exception as e:
            self.bot.log(f"[WS] 메시지 처리 오류: {e} | Raw: {message}")

    def _on_error(self, ws, error): self.bot.log(f"[WS] 에러 발생: {error}")
    def _on_close(self, ws, close_status_code, close_msg): self.bot.log(f"[WS] 연결 종료")

    def _on_open(self, ws):
        """ 웹소켓 연결 성공 시 (구독 요청 전송) """
        self.bot.log("[WS] 연결 성공. 실시간 데이터 구독을 요청합니다.")
        
        # --- 시세 구독 ---
        for code, strat in self.bot.strategies.items():
            if strat["type"] == "domestic":
                self.subscribe("H0STCNT0", code) # 국내 체결가 (source: 26)
            
            elif strat["type"] == "overseas" and not self.broker.IS_PAPER_TRADING:
                # HDFSASP0(호가)는 미국 1호가 무료 (source: 37)
                tr_key = f"{strat['market']}{code}" # 예: NASDAAPL
                self.subscribe("HDFSASP0", tr_key) # (source: 37)

        # --- 주문/체결 통보 구독 ---
        tr_id_order_kor = "H0STCNI9" if self.broker.IS_PAPER_TRADING else "H0STCNI0"
        self.subscribe(tr_id_order_kor, self.hts_id) # (source: 28)
        
        tr_id_order_ovrs = "H0GSCNI9" if self.broker.IS_PAPER_TRADING else "H0GSCNI0"
        self.subscribe(tr_id_order_ovrs, self.hts_id) # (source: 34)

    def subscribe(self, tr_id, tr_key):
        """ 데이터 구독 요청 전송 (source: 29) """
        request_data = {
            "header": {"approval_key": self.approval_key, "custtype": "P", "tr_type": "1", "content-type": "utf-8"},
            "body": {"input": {"tr_id": tr_id, "tr_key": tr_key}}
        }
        self.ws.send(json.dumps(request_data))
        self.bot.log(f"[WS] 구독 요청 전송: tr_id={tr_id}, tr_key={tr_key}")

    def connect(self):
        print("\n > [WS] 웹소켓 연결 시도...")
        self.ws = websocket.WebSocketApp(self.ws_domain,
                                          on_open=self._on_open, on_message=self._on_message,
                                          on_error=self._on_error, on_close=self._on_close)
        self.thread = threading.Thread(target=self.ws.run_forever, daemon=True)
        self.thread.start()
        self.bot.log("   [성공] 웹소켓 스레드 시작.")