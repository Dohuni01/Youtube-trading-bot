import os
import pandas as pd
import urllib.request
import ssl
import zipfile
import threading
import datetime
import shutil

class StockMaster:
    """
    종목 마스터 파일 로드 및 관리 (미국 나스닥/뉴욕/아메리카 자동 다운로드 지원)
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

    def download_overseas_master(self, market_code, file_name):
        """ 
        해외 주식 마스터 파일 다운로드 및 압축 해제 
        market_code: nasmst, nysmst, amsmst
        file_name: NASMST.txt (저장할 이름)
        """
        target_path = os.path.join(self.base_dir, file_name)
        
        # 이미 오늘 날짜로 다운로드된 파일이 있으면 스킵
        if os.path.exists(target_path):
            try:
                mtime = datetime.date.fromtimestamp(os.path.getmtime(target_path))
                if mtime == datetime.date.today():
                    self.log(f"   [마스터] {file_name} (최신) 유지.")
                    return True
            except: pass

        # URL 패턴 시도 (cod.zip 또는 zip)
        # KIS API 예제 등에서 사용하는 URL 패턴 확인 필요
        # 보통 https://new.real.download.dws.co.kr/common/master/{market_code}.cod.zip 형태일 수 있음
        
        urls_to_try = [
            f"https://new.real.download.dws.co.kr/common/master/{market_code}.cod.zip",
            f"https://new.real.download.dws.co.kr/common/master/{market_code}.zip"
        ]
        
        zip_path = os.path.join(self.base_dir, f"{market_code}.zip")
        
        success = False
        ssl._create_default_https_context = ssl._create_unverified_context

        for url in urls_to_try:
            try:
                self.log(f"   [다운로드 시도] {url} ...")
                urllib.request.urlretrieve(url, zip_path)
                
                with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                    zip_ref.extractall(self.base_dir)
                    
                    # 압축 풀린 파일명 찾기
                    extracted_files = zip_ref.namelist()
                    if extracted_files:
                        extracted_file = extracted_files[0]
                        extracted_path = os.path.join(self.base_dir, extracted_file)
                        
                        if os.path.exists(extracted_path):
                            # 기존 파일이 있으면 삭제 후 이동 (덮어쓰기 에러 방지)
                            if os.path.exists(target_path):
                                os.remove(target_path)
                            shutil.move(extracted_path, target_path)
                            self.log(f"   [완료] {file_name} 생성됨.")
                            success = True
                            break 
            except Exception as e:
                self.log(f"   [실패] {url}: {e}")
                continue
        
        if os.path.exists(zip_path): os.remove(zip_path)
        return success

    def load_all_masters(self):
        """ 해외 주식 마스터 파일 로드 """
        try:
            # 1. 해외 주식 파일 다운로드 및 로드
            # (시장코드, 다운로드명, 저장파일명)
            markets = [
                ("NASD", "nasmst", "NASMST.txt"),
                ("NYSE", "nysmst", "NYSMST.txt"),
                ("AMEX", "amsmst", "AMSMST.txt")
            ]
            
            for market, download_name, filename in markets:
                # 파일 다운로드 시도
                if not self.download_overseas_master(download_name, filename):
                     self.log(f"   [경고] {market} 마스터 파일 다운로드 실패. 기존 파일이 있다면 사용합니다.")

                self.log(f"[마스터] {market} 종목 로드 중...")
                filepath = os.path.join(self.base_dir, filename)
                
                if not os.path.exists(filepath):
                    self.log(f"   [경고] {filename} 파일이 없습니다. (해당 시장 검색 불가)")
                    continue

                try:
                    # 인코딩은 파일 상태에 따라 다를 수 있음 (보통 EUC-KR)
                    with open(filepath, 'r', encoding='EUC-KR', errors='ignore') as f:
                        count = 0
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
                                count += 1
                        self.log(f"   -> {count}개 종목 로드됨.")
                                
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

    # (국내 주식 다운로드가 필요할 경우를 위한 더미 함수들)
    def load_domestic_master(self, *args): return None 
    def download_master_file(self, *args): return False