import os
import io
import pandas as pd
import urllib.request
import ssl
import zipfile
import threading
import datetime

class StockMaster:
    """
    종목 마스터 파일을 로드하여 종목명 <-> 종목코드 변환을 담당
    + [신규] 전체 종목 리스트 제공 기능
    """
    def __init__(self, base_dir="."):
        self.master_db = {} 
        self.base_dir = base_dir
        self.log("[마스터] 종목 마스터 DB 초기화...")
        
        self.load_thread = threading.Thread(target=self.load_all_masters, daemon=True)
        self.is_loaded = False 

    def start_loading(self):
        if not self.load_thread.is_alive():
            self.load_thread.start()

    def wait_for_load(self):
        if not self.is_loaded:
            self.log("[마스터] 종목 DB 로드 완료 대기 중...")
            self.load_thread.join()
            self.log("[마스터] 종목 DB 로드 완료. (wait_for_load)")

    def log(self, message):
        print(message)

    def load_all_masters(self):
        try:
            self.log("[마스터] 국내 주식 마스터 파일 다운로드 및 파싱 시작...")
            
            # (1) 코스피
            kospi_df = self.load_domestic_master("kospi", "kospi_code.mst", 228)
            if kospi_df is not None:
                for idx, row in kospi_df.iterrows():
                    code = str(row['단축코드']).strip()
                    name = str(row['한글종목명']).strip() 
                    if code and name:
                        info = {"code": code, "market": "KRX", "type": "domestic", "name": name}
                        self.master_db[name.upper()] = info
                        self.master_db[code] = info
                self.log(f"[마스터] 코스피({len(kospi_df)}건) 로드 완료.")
            
            # (2) 코스닥
            kosdaq_df = self.load_domestic_master("kosdaq", "kosdaq_code.mst", 222)
            if kosdaq_df is not None:
                for idx, row in kosdaq_df.iterrows():
                    code = str(row['단축코드']).strip()
                    name = str(row['한글종목명']).strip()
                    if code and name:
                        info = {"code": code, "market": "KRX", "type": "domestic", "name": name}
                        self.master_db[name.upper()] = info
                        self.master_db[code] = info
                self.log(f"[마스터] 코스닥({len(kosdaq_df)}건) 로드 완료.")

            # (3) 해외 (기존 유지)
            overseas_files = {"NASD": "NASMST.txt", "NYSE": "NYSMST.txt", "AMEX": "AMSMST.txt"}
            for market, filename in overseas_files.items():
                self.log(f"[마스터] 해외 주식({market}) 마스터 로드 ({filename})...")
                filepath = os.path.join(self.base_dir, filename)
                try:
                    if not os.path.exists(filepath): continue
                    with open(filepath, 'r', encoding='EUC-KR') as f:
                        for line in f:
                            if line.strip():
                                parts = line.split('\t')
                                if len(parts) > 7:
                                    stock_code = parts[4].strip()
                                    kor_name = parts[6].strip()
                                    eng_name = parts[7].strip()
                                    if not stock_code: continue
                                    stock_info = {"code": stock_code, "market": market, "type": "overseas", "name": kor_name if kor_name else eng_name}
                                    if kor_name: self.master_db[kor_name.upper()] = stock_info
                                    if eng_name: self.master_db[eng_name.upper()] = stock_info
                                    if stock_code: self.master_db[stock_code.upper()] = stock_info
                except: pass

            self.log(f"[마스터] *** 총 {len(self.master_db)}개의 종목 검색어 DB 구축 완료 ***")

        except Exception as e:
            self.log(f"[치명적 오류] 마스터 파일 로드 실패: {e}")
        finally:
            self.is_loaded = True 

    # [신규] 전체 국내 종목 코드 반환 (스캐닝용)
    def get_all_domestic_codes(self):
        unique_stocks = {}
        for key, info in self.master_db.items():
            if info["type"] == "domestic":
                unique_stocks[info["code"]] = info
        return list(unique_stocks.values())

    def download_master_file(self, market_name, filename):
        zip_path = os.path.join(self.base_dir, f"{market_name}_code.zip")
        mst_path = os.path.join(self.base_dir, filename)
        if os.path.exists(mst_path):
             if datetime.date.fromtimestamp(os.path.getmtime(mst_path)) == datetime.date.today():
                return True
        
        ssl._create_default_https_context = ssl._create_unverified_context
        try:
            urllib.request.urlretrieve(f"https://new.real.download.dws.co.kr/common/master/{filename}.zip", zip_path)
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(self.base_dir)
            if os.path.exists(zip_path): os.remove(zip_path)
            return True
        except:
            return False

    def load_domestic_master(self, market_name, filename, part2_len):
        if not self.download_master_file(market_name, filename): return None 
        file_path = os.path.join(self.base_dir, filename)
        tmp_fil1 = os.path.join(self.base_dir, f"{market_name}_part1.tmp")
        tmp_fil2 = os.path.join(self.base_dir, f"{market_name}_part2.tmp")

        try:
            wf1 = open(tmp_fil1, mode="w", encoding="cp949")
            wf2 = open(tmp_fil2, mode="w", encoding="cp949")
            with open(file_path, mode="r", encoding="cp949") as f:
                for row in f:
                    rf1 = row[0:len(row) - part2_len]
                    rf1_1 = rf1[0:9].rstrip()   
                    rf1_2 = rf1[9:21].rstrip()  
                    rf1_3 = rf1[21:].strip()    
                    wf1.write(f"{rf1_1},{rf1_2},{rf1_3}\n")
                    wf2.write(row[-part2_len:])
            wf1.close(); wf2.close()
            
            part1_columns = ['단축코드', '표준코드', '한글종목명'] 
            df1 = pd.read_csv(tmp_fil1, header=None, names=part1_columns, encoding='cp949')
            os.remove(tmp_fil1); os.remove(tmp_fil2)
            return df1
        except: return None

    def find_stock(self, query):
        if not self.is_loaded: return None
        query_upper = query.upper().strip() 
        if query_upper in self.master_db: return self.master_db[query_upper]
        for name, info in self.master_db.items():
            if query_upper in name.upper(): return info
        return None