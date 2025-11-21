import requests
import json
import threading
import time
import datetime

class KISBroker:
    """
    한국투자증권 REST API 래퍼 (일봉 전용 최적화)
    """
    def __init__(self, appkey, appsecret, account_prefix, account_suffix, is_paper=True):
        self.appkey = appkey
        self.appsecret = appsecret
        self.account_prefix = account_prefix
        self.account_suffix = account_suffix
        self.IS_PAPER_TRADING = is_paper
        
        self.api_lock = threading.Lock() 
        
        if self.IS_PAPER_TRADING:
            self.base_domain = "https://openapivts.koreainvestment.com:29443"
        else:
            self.base_domain = "https://openapi.koreainvestment.com:9443"
        print(f"=== {'모의' if self.IS_PAPER_TRADING else '실전'}투자 환경(REST)으로 실행됩니다. ===")
        self.access_token = self.get_access_token()

    def _send_request(self, method, url, headers, data=None, params=None):
        with self.api_lock:
            headers["authorization"] = f"Bearer {self.access_token}"
            try:
                if method == "POST":
                    response = requests.post(url, headers=headers, data=data)
                else:
                    response = requests.get(url, headers=headers, params=params)
                
                if response.status_code >= 500 or response.status_code == 429:
                    time.sleep(1.0)
                    return None

                response.raise_for_status()
                res_data = response.json()
                
                if res_data.get("msg_cd") == "HKSJ0001":
                    new_token = self._internal_get_token()
                    if new_token:
                        self.access_token = new_token
                        headers["authorization"] = f"Bearer {self.access_token}"
                        if method == "POST":
                            response = requests.post(url, headers=headers, data=data)
                        else:
                            response = requests.get(url, headers=headers, params=params)
                        return response.json()
                
                return res_data

            except Exception as e:
                print(f"   [통신 오류] {e}")
                return None

    def _internal_get_token(self):
        url = f"{self.base_domain}/oauth2/tokenP"
        headers = {"content-type": "application/json"}
        body = {"grant_type": "client_credentials", "appkey": self.appkey, "appsecret": self.appsecret}
        try:
            response = requests.post(url, headers=headers, data=json.dumps(body))
            return response.json().get("access_token")
        except:
            return None

    def get_access_token(self):
        with self.api_lock:
            return self._internal_get_token()

    def get_approval_key(self):
        url = f"{self.base_domain}/oauth2/Approval"
        headers = {"content-type": "application/json; utf-8"}
        body = {"grant_type": "client_credentials", "appkey": self.appkey, "secretkey": self.appsecret}
        with self.api_lock:
            try:
                response = requests.post(url, headers=headers, data=json.dumps(body))
                return response.json().get("approval_key")
            except:
                return None

    # --- 국내 ---
    def order_cash_buy(self, code, qty, price, div="00"):
        tr = "VTTC0012U" if self.IS_PAPER_TRADING else "TTTC0012U"
        return self._order_cash("BUY", tr, code, qty, price, div)
    def order_cash_sell(self, code, qty, price, div="00"):
        tr = "VTTC0011U" if self.IS_PAPER_TRADING else "TTTC0011U"
        return self._order_cash("SELL", tr, code, qty, price, div)
    def _order_cash(self, type, tr, code, qty, price, div):
        url = f"{self.base_domain}/uapi/domestic-stock/v1/trading/order-cash"
        headers = {"appkey": self.appkey, "appsecret": self.appsecret, "tr_id": tr, "custtype": "P"}
        body = {"CANO": self.account_prefix, "ACNT_PRDT_CD": self.account_suffix, "PDNO": code, "ORD_DVSN": div, "ORD_QTY": str(qty), "ORD_UNPR": str(price)}
        return self._send_request("POST", url, headers=headers, data=json.dumps(body))
    def order_cancel(self, org_no, code, qty, all=False):
        return self._order_rvse(code, org_no, "02", "0" if all else str(qty), "0", "01", "Y" if all else "N")
    def _order_rvse(self, code, org_no, type, qty, price, ord_type, all_yn):
        url = f"{self.base_domain}/uapi/domestic-stock/v1/trading/order-rvsecncl"
        headers = {"appkey": self.appkey, "appsecret": self.appsecret, "tr_id": "VTTC0013U" if self.IS_PAPER_TRADING else "TTTC0013U", "custtype": "P"}
        body = {"CANO": self.account_prefix, "ACNT_PRDT_CD": self.account_suffix, "PDNO": code, "ORGN_ODNO": org_no, "RVSE_CNCL_DVSN_CD": type, "ORD_DVSN_CD": ord_type, "ORD_QTY": qty, "ORD_UNPR": price, "QTY_ALL_ORD_YN": all_yn}
        return self._send_request("POST", url, headers=headers, data=json.dumps(body))
    
    def get_balance(self):
        url = f"{self.base_domain}/uapi/domestic-stock/v1/trading/inquire-balance"
        headers = {"appkey": self.appkey, "appsecret": self.appsecret, "tr_id": "VTTC8434R" if self.IS_PAPER_TRADING else "TTTC8434R"}
        params = {
            "CANO": self.account_prefix, 
            "ACNT_PRDT_CD": self.account_suffix, 
            "AFHR_FLPR_YN": "N", "OFL_YN": "N", "INQR_DVSN": "02", "UNPR_DVSN": "01", 
            "FUND_STTL_ICLD_YN": "N", "FNCG_AMT_AUTO_RDPT_YN": "N", "PRCS_DVSN": "01", 
            "CTX_AREA_FK100": "", "CTX_AREA_NK100": ""
        }
        return self._send_request("GET", url, headers=headers, params=params)
        
    def get_order_history(self, s_dt, e_dt, unsettled="00"):
        url = f"{self.base_domain}/uapi/domestic-stock/v1/trading/inquire-daily-ccld"
        headers = {"appkey": self.appkey, "appsecret": self.appsecret, "tr_id": "VTTC0081R" if self.IS_PAPER_TRADING else "TTTC0081R", "custtype": "P"}
        params = {"CANO": self.account_prefix, "ACNT_PRDT_CD": self.account_suffix, "INQR_STRT_DT": s_dt, "INQR_END_DT": e_dt, "SLL_BUY_DVSN_CD": "00", "CCLD_NCCS_DVSN": unsettled, "INQR_DVSN": "00", "PDNO": "", "ODNO": "", "INQR_DVSN_1": "", "CTX_AREA_FK100": "", "CTX_AREA_NK100": ""}
        return self._send_request("GET", url, headers=headers, params=params)
    
    def get_daily_price_chart(self, code, start_date=None, end_date=None):
        """ 일봉 조회 전용 """
        url = f"{self.base_domain}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"
        if not end_date: end_date = datetime.date.today().strftime("%Y%m%d")
        if not start_date: start_date = (datetime.date.today() - datetime.timedelta(days=100)).strftime("%Y%m%d")
        
        headers = {
            "content-type": "application/json; charset=utf-8",
            "appkey": self.appkey, 
            "appsecret": self.appsecret, 
            "tr_id": "FHKST03010100", 
            "custtype": "P"
        }
        params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_PERIOD_DIV_CODE": "D", "FID_INPUT_DATE_1": start_date, "FID_INPUT_DATE_2": end_date, "FID_ORG_ADJ_PRC": "1"}
        return self._send_request("GET", url, headers=headers, params=params)

    # --- 해외 ---
    def get_overseas_price(self, code, market):
        url = f"{self.base_domain}/uapi/overseas-price/v1/quotations/price"
        headers = {"appkey": self.appkey, "appsecret": self.appsecret, "tr_id": "HHDFS00000300"}
        return self._send_request("GET", url, headers=headers, params={"AUTH": "", "EXCD": market, "SYMB": code})
    def order_overseas_buy(self, code, qty, price, market, div="00"):
        tr = "VTTT1002U" if self.IS_PAPER_TRADING else "TTTT1002U"
        return self._order_ovrs("BUY", tr, code, qty, price, market, div)
    def order_overseas_sell(self, code, qty, price, market, div="00"):
        tr = "VTTT1001U" if self.IS_PAPER_TRADING else "TTTT1006U"
        return self._order_ovrs("SELL", tr, code, qty, price, market, div)
    def _order_ovrs(self, type, tr, code, qty, price, market, div):
        url = f"{self.base_domain}/uapi/overseas-stock/v1/trading/order"
        headers = {"appkey": self.appkey, "appsecret": self.appsecret, "tr_id": tr, "custtype": "P"}
        body = {"CANO": self.account_prefix, "ACNT_PRDT_CD": self.account_suffix, "OVRS_EXCG_CD": market, "PDNO": code, "ORD_QTY": str(qty), "OVRS_ORD_UNPR": str(price), "ORD_SVR_DVSN_CD": "0", "ORD_DVSN": div}
        return self._send_request("POST", url, headers=headers, data=json.dumps(body))
    def order_overseas_cancel(self, org_no, code, market, qty, all=False):
        return self._order_ovrs_rvse(code, market, org_no, "02", str(qty), "0")
    def _order_ovrs_rvse(self, code, market, org_no, type, qty, price):
        url = f"{self.base_domain}/uapi/overseas-stock/v1/trading/order-rvsecncl"
        headers = {"appkey": self.appkey, "appsecret": self.appsecret, "tr_id": "VTTT1004U" if self.IS_PAPER_TRADING else "TTTT1004U", "custtype": "P"}
        body = {"CANO": self.account_prefix, "ACNT_PRDT_CD": self.account_suffix, "OVRS_EXCG_CD": market, "PDNO": code, "ORGN_ODNO": org_no, "RVSE_CNCL_DVSN_CD": type, "ORD_QTY": qty, "OVRS_ORD_UNPR": price, "ORD_SVR_DVSN_CD": "0"}
        return self._send_request("POST", url, headers=headers, data=json.dumps(body))
    def get_overseas_balance(self):
        url = f"{self.base_domain}/uapi/overseas-stock/v1/trading/inquire-balance"
        headers = {"appkey": self.appkey, "appsecret": self.appsecret, "tr_id": "VTTS3012R" if self.IS_PAPER_TRADING else "TTTS3012R"}
        params = {"CANO": self.account_prefix, "ACNT_PRDT_CD": self.account_suffix, "OVRS_EXCG_CD": "NASD", "TR_CRCY_CD": "USD", "CTX_AREA_FK200": "", "CTX_AREA_NK200": ""}
        return self._send_request("GET", url, headers=headers, params=params)
    def get_overseas_order_history(self, s_dt, e_dt, market="NASD", unsettled="0"):
        url = f"{self.base_domain}/uapi/overseas-stock/v1/trading/inquire-ccnl"
        headers = {"appkey": self.appkey, "appsecret": self.appsecret, "tr_id": "VTTS3035R" if self.IS_PAPER_TRADING else "TTTS3035R", "custtype": "P"}
        params = {"CANO": self.account_prefix, "ACNT_PRDT_CD": self.account_suffix, "OVRS_EXCG_CD": market, "STRT_DT": s_dt, "END_DT": e_dt, "CCLD_YN": "0" if unsettled == "00" else "1" if unsettled == "01" else "2", "SLL_BUY_DVSN_CD": "00", "CTX_AREA_FK200": "", "CTX_AREA_NK200": ""}
        return self._send_request("GET", url, headers=headers, params=params)
    def get_overseas_daily_price_chart(self, code, market, next_key=""):
        url = f"{self.base_domain}/uapi/overseas-price/v1/quotations/dailyprice"
        headers = {"appkey": self.appkey, "appsecret": self.appsecret, "tr_id": "HHDFS76240000", "custtype": "P"}
        params = {"AUTH": "", "EXCD": market, "SYMB": code, "GUBN": "0", "BYMD": next_key, "MODP": "1"}
        return self._send_request("GET", url, headers=headers, params=params)