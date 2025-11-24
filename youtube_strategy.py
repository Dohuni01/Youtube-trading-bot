import pandas as pd
import json
import re
import unicodedata
import joblib
import datetime
from datetime import timezone, timedelta

# 필요 라이브러리: pip install google-api-python-client youtube-transcript-api google-generativeai scikit-learn
from googleapiclient.discovery import build
from youtube_transcript_api import YouTubeTranscriptApi
import google.generativeai as genai
from google.generativeai import GenerativeModel, GenerationConfig
from google.api_core.exceptions import ResourceExhausted

class YouTubeStrategy:
    def __init__(self, youtube_key, gemini_keys, model_path, channel_id):
        self.youtube_key = youtube_key
        self.gemini_keys = [k.strip() for k in gemini_keys if k.strip()]
        self.model_path = model_path
        self.channel_id = channel_id
        self.prediction_threshold = 0.80 # 급증 확률 임계값
        self.sentiment_threshold = 0.2   # 매수 감성 점수 기준
        
        self.model = self._load_model()
        self.youtube = build("youtube", "v3", developerKey=self.youtube_key)
        self.gemini_idx = 0
        self._init_gemini()
        self.last_check_time = datetime.datetime.now(timezone.utc) - timedelta(minutes=60)

    def _load_model(self):
        try: return joblib.load(self.model_path)
        except: return None

    def _init_gemini(self):
        if not self.gemini_keys: return
        genai.configure(api_key=self.gemini_keys[self.gemini_idx])
        self.gen_model = GenerativeModel("gemini-1.5-flash", generation_config=GenerationConfig(temperature=0.0, response_mime_type="application/json"))

    def check_signals(self):
        """ 신규 영상을 확인하고 매수 신호를 반환 """
        if not self.model: return []
        signals = []
        try:
            res = self.youtube.search().list(
                channelId=self.channel_id, part="snippet", order="date", type="video",
                publishedAfter=self.last_check_time.isoformat()
            ).execute()
            
            self.last_check_time = datetime.datetime.now(timezone.utc) # 시간 갱신
            
            for video in res.get("items", []):
                # 1. 급증 예측
                surge_prob = self._predict_surge(video['snippet'])
                if surge_prob >= self.prediction_threshold:
                    # 2. 자막 & 감성 분석
                    transcript = self._get_transcript(video['id']['videoId'])
                    if transcript:
                        tickers = self._extract_tickers(transcript)
                        sentiment = self._analyze_sentiment(transcript)
                        if sentiment >= self.sentiment_threshold:
                            for t in tickers:
                                signals.append({'ticker': t, 'score': sentiment})
        except Exception as e:
            print(f"[유튜브 에러] {e}")
        return signals

    def _predict_surge(self, snippet):
        text = self._normalize(snippet['title'] + " " + snippet['description'])
        dt = pd.to_datetime(snippet['publishedAt']).tz_convert(None)
        X = pd.DataFrame({'text_features': [text], 'upload_hour': [dt.hour], 'upload_weekday': [dt.weekday()]})
        return self.model.predict_proba(X)[0][1]

    def _get_transcript(self, vid_id):
        try:
            txt = YouTubeTranscriptApi.get_transcript(vid_id)
            return " ".join([t['text'] for t in txt])
        except: return None

    def _extract_tickers(self, text):
        prompt = """Extract US stock tickers (e.g. AAPL) from text. Return JSON list: [{"TICKER": "AAPL"}] Text: {TEXT}"""
        res = self._call_gemini(prompt, text)
        return [i.get('TICKER') for i in res if i.get('TICKER')] if res else []

    def _analyze_sentiment(self, text):
        prompt = """Analyze sentiment. Return JSON: {"score": 0.0} (-1.0 to 1.0). Text: {TEXT}"""
        res = self._call_gemini(prompt, text)
        return float(res.get('score', 0)) if res else 0

    def _call_gemini(self, prompt, text):
        for _ in range(len(self.gemini_keys)):
            try:
                res = self.gen_model.generate_content(prompt.format(TEXT=text[:15000]))
                return json.loads(res.text)
            except ResourceExhausted:
                self.gemini_idx = (self.gemini_idx + 1) % len(self.gemini_keys)
                self._init_gemini()
            except: return None
        return None

    def _normalize(self, s):
        return re.sub(r"[^a-z0-9\s]", " ", unicodedata.normalize("NFKC", str(s)).lower()).strip()