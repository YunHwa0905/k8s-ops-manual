# 경량 베이스 이미지 사용 (불필요한 OS 패키지 없이 Python만)
FROM python:3.11-slim

# 파이썬 출력 버퍼링 비활성화 (로그가 실시간으로 바로 보이게)
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# 의존성 파일만 먼저 복사해서 requirements가 안 바뀌면 Docker 레이어 캐시를 재사용하게 함
# (코드만 바뀌었을 때 매번 pip install 다시 안 하도록)
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 앱 코드와 학습된 모델 파일 복사
COPY app/main.py .
COPY app/model ./model

# 보안 관례: root가 아닌 별도 유저로 실행
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser

ENV MODEL_DIR=/app/model
ENV APP_VERSION=v1

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]