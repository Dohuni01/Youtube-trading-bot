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

def validate_keys():
    """ 필수 키 값이 로드되었는지 확인합니다. """
    if not all([MY_APP_KEY, MY_APP_SECRET, MY_ACCOUNT_PREFIX, MY_ACCOUNT_SUFFIX, MY_HTS_ID]):
        print("="*60)
        print("!!! [오류] .env 파일에 필수 환경 변수가 설정되지 않았습니다. !!!")
        print("MY_APP_KEY, MY_APP_SECRET, MY_ACCOUNT_PREFIX, MY_ACCOUNT_SUFFIX, MY_HTS_ID 값을 확인하세요.")
        print("="*60)
        return False
    return True