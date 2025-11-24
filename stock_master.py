import os
import pandas as pd
import urllib.request
import ssl
import zipfile
import threading
import datetime

class StockMaster:
    """
    종목 마스터 파일 로드 및 관리 (미국 나스닥/뉴욕/아메리카 지원)
    """
    def __init__(self, base_dir="."):
        self.master_db = {} 
        self.base_dir = base_dir
        self.log("[마스터] 종목 마스터 DB 초기화...")
        
        self.load_thread = threading.Thread(target=self.load_all_masters, daemon=True)
        self.is_loaded = False 

    def start_loading(self):
        """ 마스터 파일 로딩 스레드 시작 """
        if not self.load_thread.is_alive():
            self.load_thread.start()

    def wait_for_load(self):
        """ 로딩 완료 대기 """
        if not self.is_loaded:
            self.log("[마스터] 종목 DB 로드 완료 대기 중...")
            self.load_thread.join()
            self.log("[마스터] 종목 DB 로드 완료.")

    def log(self, message):
        print(message)

    def load_all_masters(self):
        """ 해외 주식 마스터 파일 로드 """
        try:
            # 해외 주식 파일명 매핑
            overseas_files = {
                "NASD": "NASMST.txt",
                "NYSE": "NYSMST.txt",
                "AMEX": "AMSMST.txt"
            }
            
            for market, filename in overseas_files.items():
                self.log(f"[마스터] 해외 주식({market}) 로드 중...")
                filepath = os.path.join(self.base_dir, filename)
                
                # 파일이 없으면 패스 (경고 출력)
                if not os.path.exists(filepath):
                    self.log(f"   [경고] {filename} 파일이 없습니다. (해당 시장 검색 불가)")
                    continue

                try:
                    # 인코딩은 파일 상태에 따라 다를 수 있음 (보통 EUC-KR)
                    with open(filepath, 'r', encoding='EUC-KR', errors='ignore') as f:
                        for line in f:
                            parts = line.split('\t')
                            if len(parts) > 7:
                                stock_code = parts[4].strip() # 심볼 (예: AAPL)
                                kor_name = parts[6].strip()
                                eng_name = parts[7].strip()
                                
                                if not stock_code: continue
                                
                                info = {
                                    "code": stock_code, 
                                    "market": market, 
                                    "type": "overseas", 
                                    "name": kor_name if kor_name else eng_name
                                }
                                # 검색 편의를 위해 (종목코드, 한글명, 영문명) 모두 Key로 등록
                                self.master_db[stock_code.upper()] = info
                                if kor_name: self.master_db[kor_name.upper()] = info
                                if eng_name: self.master_db[eng_name.upper()] = info
                                
                except Exception as e:
                    self.log(f"   [오류] {filename} 파싱 중 에러: {e}")

            self.log(f"[마스터] 총 {len(self.master_db)}개 종목 로드 완료.")

        except Exception as e:
            self.log(f"[치명적 오류] 마스터 로드 실패: {e}")
        finally:
            self.is_loaded = True 

    def get_nasdaq_codes(self):
        """ 나스닥(NASD) 시장의 종목 리스트 반환 (스캐너용) """
        unique_stocks = {}
        for key, info in self.master_db.items():
            if info["market"] == "NASD":
                unique_stocks[info["code"]] = info
        return list(unique_stocks.values())

    def find_stock(self, query):
        """ 종목 검색 (코드/이름) """
        if not self.is_loaded: return None
        q = query.upper().strip()
        
        # 1. 정확히 일치하는 키 확인
        if q in self.master_db: 
            return self.master_db[q]
            
        # 2. 부분 일치 검색 (이름)
        for name, info in self.master_db.items():
            if q in name.upper(): 
                return info
        return None
        
    # (국내 주식 관련 함수는 필요 없으면 비워두거나 삭제해도 무방)
    def load_domestic_master(self, *args): return None 
    def download_master_file(self, *args): return False