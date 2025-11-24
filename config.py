import os
from dotenv import load_dotenv

# .env 파일에서 환경 변수를 로드합니다.
load_dotenv()

# [필수] KIS API 키 및 계좌 정보
MY_APP_KEY = os.environ.get("MY_APP_KEY")
MY_APP_SECRET = os.environ.get("MY_APP_SECRET")
MY_ACCOUNT_PREFIX = os.environ.get("MY_ACCOUNT_PREFIX")
MY_ACCOUNT_SUFFIX = os.environ.get("MY_ACCOUNT_SUFFIX")
MY_HTS_ID = os.environ.get("MY_HTS_ID")

# [중요] 실전/모의 투자 설정
# True: 모의투자 (해외주식 Polling)
# False: 실전투자 (해외주식 WebSocket)
IS_PAPER_TRADING = True

# [신규] 유튜브 및 Gemini API 설정 (실시간 예측용)
YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEYS")
YOUTUBE_CHANNEL_ID = os.environ.get("CHANNEL_ID")

# Gemini API 키는 여러 개일 수 있으므로 쉼표로 구분된 문자열을 리스트로 변환
_gemini_keys_str = os.environ.get("GEMINI_API_KEYS", "")
GEMINI_API_KEYS = [k.strip() for k in _gemini_keys_str.split(",") if k.strip()]

# 학습된 모델 파일 경로 (기본값 설정)
MODEL_FILE_PATH = os.environ.get("MODEL_FILE_PATH", "short_term_surge_model.pkl")

def validate_keys():
    """ 필수 키 값이 로드되었는지 확인합니다. """
    # 1. 증권사 필수 키 확인
    kis_keys = [MY_APP_KEY, MY_APP_SECRET, MY_ACCOUNT_PREFIX, MY_ACCOUNT_SUFFIX, MY_HTS_ID]
    if not all(kis_keys):
        print("="*60)
        print("!!! [오류] KIS 증권사 필수 환경 변수가 설정되지 않았습니다. !!!")
        print("MY_APP_KEY, MY_APP_SECRET, MY_ACCOUNT_PREFIX, MY_ACCOUNT_SUFFIX, MY_HTS_ID 값을 확인하세요.")
        print("="*60)
        return False

    # 2. 유튜브/Gemini 필수 키 확인 (실시간 예측 기능 사용 시)
    # 만약 이 기능이 선택사항이라면 아래 검증 로직을 조정하거나 경고만 출력하도록 할 수 있습니다.
    youtube_keys = [YOUTUBE_API_KEY, YOUTUBE_CHANNEL_ID, GEMINI_API_KEYS]
    if not all(youtube_keys) or not GEMINI_API_KEYS:
        print("="*60)
        print("!!! [경고] 유튜브/Gemini API 설정이 부족합니다. 실시간 예측 기능이 제한될 수 있습니다. !!!")
        print("YOUTUBE_API_KEY, CHANNEL_ID, GEMINI_API_KEYS 값을 확인하세요.")
        print("="*60)
        # 여기서는 False를 반환하지 않고 경고만 줍니다. (증권사 기능은 작동하도록)
        # return False 
    
    return True