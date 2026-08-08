"""
sklearn 감정분석 모델을 서빙하는 FastAPI 앱
- /predict : 실제 추론
- /health  : livenessProbe용 (프로세스 생존 여부만 체크)
- /ready   : readinessProbe용 (모델 로드 완료 + 트래픽 수신 가능 여부)
- /        : 버전 정보 (RollingUpdate 시연 시 버전 전환 확인용)
- /predict?stress=true : 의도적 메모리 부하 (OOM 재현용)
"""
import os
import time
import logging
from contextlib import asynccontextmanager

import joblib
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ai-api")

MODEL_DIR = os.getenv("MODEL_DIR", "/app/model")
APP_VERSION = os.getenv("APP_VERSION", "v1")

# 전역 상태: 모델 로딩 완료 여부를 readinessProbe가 참조함
app_state = {"model_loaded": False, "vectorizer": None, "model": None}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 컨테이너 시작 시 모델 로드 (일부러 약간의 지연을 흉내내 readiness 개념을 보여줄 수 있음)
    logger.info("모델 로딩 시작...")
    try:
        app_state["vectorizer"] = joblib.load(os.path.join(MODEL_DIR, "vectorizer.pkl"))
        app_state["model"] = joblib.load(os.path.join(MODEL_DIR, "sentiment_model.pkl"))
        app_state["model_loaded"] = True
        logger.info("모델 로딩 완료")
    except Exception as e:
        logger.error(f"모델 로딩 실패: {e}")
        app_state["model_loaded"] = False
    yield
    logger.info("앱 종료")


app = FastAPI(title="AI Sentiment API", lifespan=lifespan)


class PredictRequest(BaseModel):
    text: str


class PredictResponse(BaseModel):
    text: str
    sentiment: str
    confidence: float


@app.get("/")
def root():
    return {"service": "ai-sentiment-api", "version": APP_VERSION, "note": "응답 형식 개선판 (v2)"}


@app.get("/health")
def health():
    # livenessProbe: 프로세스가 요청에 응답할 수 있는 상태인지만 확인.
    # 무거운 로직을 넣지 않는 것이 중요 (Probe 자체가 부하가 되면 안 됨)
    return {"status": "alive"}


@app.get("/ready")
def ready():
    # readinessProbe: 모델이 로드되어 실제 트래픽을 받을 준비가 됐는지 확인.
    # 로드 실패/진행 중이면 503을 반환해 트래픽이 이 파드로 오지 않도록 함
    if not app_state["model_loaded"]:
        raise HTTPException(status_code=503, detail="model not loaded yet")
    return {"status": "ready"}


@app.post("/predict", response_model=PredictResponse)
def predict(req: PredictRequest, stress: bool = False):
    if not app_state["model_loaded"]:
        raise HTTPException(status_code=503, detail="model not loaded")

    if stress:
        # OOM 재현용: 의도적으로 큰 배열을 할당해 메모리 사용량을 급증시킴
        # (실제 서비스 코드에는 절대 있으면 안 되는 코드 - 장애 시연 전용)
        _leak = [bytearray(10_000_000) for _ in range(50)]  # 약 500MB 할당
        logger.warning("stress 모드로 메모리 부하 발생시킴")

    vectorizer = app_state["vectorizer"]
    model = app_state["model"]

    vec = vectorizer.transform([req.text])
    pred = model.predict(vec)[0]
    prob = model.predict_proba(vec)[0][pred]

    sentiment = "긍정" if pred == 1 else "부정"
    return PredictResponse(text=req.text, sentiment=sentiment, confidence=round(float(prob), 4))
