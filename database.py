import sqlite3
import datetime
import os

class DatabaseManager:
    """
    [SQLite DB 관리자]
    마크 미너비니 전략으로 선별된 종목(Trend Template 통과)을 영구 저장합니다.
    """
    def __init__(self, db_name="stock_bot.db"):
        # 프로젝트 루트 경로에 DB 파일 생성 (파일이 없으면 자동 생성됨)
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.db_path = os.path.join(base_dir, db_name)
        self._init_db()

    def _init_db(self):
        """ 테이블 초기화 (없으면 생성) """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # scan_results 테이블 생성
            # code: 종목코드 (PK)
            # f_score: 50일 이동평균선 (SMA50) 가격 저장 (필드 재활용)
            # m_score: 200일 이동평균선 (SMA200) 가격 저장 (필드 재활용)
            # llm_score: 1 (조건 만족 표시)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS scan_results (
                    code TEXT PRIMARY KEY,
                    name TEXT,
                    f_score REAL,       
                    m_score REAL,       
                    llm_score INTEGER,  
                    news_summary TEXT,  
                    discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, 
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP     
                )
            """)
            conn.commit()

    def save_scan_result(self, stock_data):
        """ 
        스캔 결과 저장 또는 업데이트 (Upsert)
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            now = datetime.datetime.now()
            
            cursor.execute("""
                INSERT INTO scan_results (code, name, f_score, m_score, llm_score, news_summary, discovered_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET
                    f_score=excluded.f_score,
                    m_score=excluded.m_score,
                    llm_score=excluded.llm_score,
                    news_summary=excluded.news_summary,
                    updated_at=excluded.updated_at
            """, (
                stock_data['code'],
                stock_data['name'],
                stock_data['f_score'],    # SMA50
                stock_data['m_score'],    # SMA200
                stock_data['llm_score'],  # 1 (Pass)
                stock_data.get('news_summary', 'Minervini Trend OK'),
                now,
                now
            ))
            conn.commit()

    def get_recent_candidates(self, limit=50):
        """ 
        최근 업데이트된 유망 종목 조회 (봇 초기화 시 사용)
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row # 딕셔너리 형태로 반환
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM scan_results 
                ORDER BY updated_at DESC 
                LIMIT ?
            """, (limit,))
            return [dict(row) for row in cursor.fetchall()]