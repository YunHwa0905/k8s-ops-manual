# AI API Kubernetes 운영 매뉴얼

sklearn 기반 텍스트 감정분석 API를 Docker로 컨테이너화하고 Kubernetes(kind)에 배포하여, 무중단 업데이트·리소스 관리·헬스 체크·장애 재현·원인 분석·롤백까지 수행한 실습 저장소임.

## 목차

- [개요](#개요)
- [기술 스택](#기술-스택)
- [프로젝트 구조](#프로젝트-구조)
- [실행 방법](#실행-방법)
- [API 명세](#api-명세)
- [Kubernetes 배포](#kubernetes-배포)
- [무중단 업데이트](#무중단-업데이트)
- [장애 재현 및 대응](#장애-재현-및-대응)
- [핵심 정리](#핵심-정리)

## 개요

모델 성능이 아닌 Kubernetes 운영 절차 검증에 목적을 두고, 경량 모델(TF-IDF + LogisticRegression)을 직접 학습시켜 FastAPI로 서빙함. 정상 배포 절차뿐 아니라 운영 중 발생 가능한 장애 상황(이미지 오류, Probe 오설정, 메모리 초과)을 의도적으로 재현하고, `describe`·`logs`·`events`를 통해 원인을 분석한 뒤 롤백까지 수행함.

## 기술 스택

| 구분 | 사용 기술 |
|---|---|
| 운영체제/가상화 | WSL2 (Ubuntu 24.04) |
| 컨테이너 | Docker |
| 오케스트레이션 | Kubernetes (kind) |
| 애플리케이션 | Python 3.11, FastAPI, uvicorn |
| 모델 | scikit-learn (TF-IDF + LogisticRegression) |
| 데이터 | NSMC (Naver Sentiment Movie Corpus) |

## 프로젝트 구조

```
.
├── app/
│   ├── main.py              # FastAPI 서빙 앱
│   ├── requirements.txt     # 서빙용 의존성
│   └── model/
│       ├── vectorizer.pkl   # 학습된 TF-IDF 벡터라이저
│       └── sentiment_model.pkl  # 학습된 분류 모델
├── k8s/
│   ├── deployment.yaml      # Deployment 매니페스트
│   └── service.yaml         # Service 매니페스트
├── train.py                 # 모델 학습 스크립트
├── train_requirements.txt   # 학습용 의존성
├── Dockerfile
├── .dockerignore
├── kind-config.yaml          # kind 클러스터 설정
└── .gitignore
```

## 실행 방법

### 1. 모델 학습 (선택 — 저장소에 학습된 모델 파일이 이미 포함되어 있음)

```bash
pip install -r train_requirements.txt

curl -sL -o ratings_train.txt https://raw.githubusercontent.com/e9t/nsmc/master/ratings_train.txt
curl -sL -o ratings_test.txt https://raw.githubusercontent.com/e9t/nsmc/master/ratings_test.txt

python3 train.py
```

### 2. Docker 이미지 빌드

```bash
docker build -t sentiment-api:v1 .
```

### 3. 로컬 컨테이너로 검증

```bash
docker run -d -p 8000:8000 --name test-api sentiment-api:v1

curl http://localhost:8000/
curl -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"text": "정말 재밌는 영화였다"}'

docker stop test-api && docker rm test-api
```

### 4. kind 클러스터 생성 및 배포

```bash
kind create cluster --config kind-config.yaml
kind load docker-image sentiment-api:v1 --name ai-api-cluster

kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml

kubectl get pods
kubectl get svc
```

### 5. Service를 통한 동작 확인

```bash
curl http://localhost:30080/
curl http://localhost:30080/health
curl http://localhost:30080/ready
curl -X POST http://localhost:30080/predict \
  -H "Content-Type: application/json" \
  -d '{"text": "정말 재밌는 영화였다"}'
```

## API 명세

| Method | Path | 설명 |
|---|---|---|
| GET | `/` | 버전 정보 반환 (배포 버전 확인용) |
| POST | `/predict` | 텍스트를 입력받아 감정(긍정/부정) 분류 결과 반환 |
| GET | `/health` | livenessProbe용 — 프로세스 생존 여부만 확인 |
| GET | `/ready` | readinessProbe용 — 모델 로드 완료 및 트래픽 수신 가능 여부 확인 |

`/predict`는 `stress=true` 쿼리 파라미터로 의도적인 메모리 부하를 유발할 수 있음 (장애 재현 전용, 프로덕션 코드에는 포함되면 안 됨).

## Kubernetes 배포

`k8s/deployment.yaml`의 주요 설정:

| 설정 | 의미 |
|---|---|
| `replicas: 2` | 무중단 업데이트 시 트래픽이 끊기지 않도록 최소 2개 파드 유지 |
| `strategy.rollingUpdate.maxUnavailable: 0` | 업데이트 중에도 기존 정상 파드 수를 항상 유지 |
| `strategy.rollingUpdate.maxSurge: 1` | 새 버전 파드를 최대 1개 추가로 띄우며 점진적으로 교체 |
| `resources.requests` | 스케줄링 시 최소 보장 리소스 |
| `resources.limits` | 초과 시 CPU는 스로틀링, 메모리는 OOMKilled로 강제 종료 |
| `livenessProbe → /health` | 실패 시 컨테이너 재시작 |
| `readinessProbe → /ready` | 실패 시 재시작 없이 Service 라우팅 대상에서만 제외 |

## 무중단 업데이트

```bash
# v2 이미지 빌드 및 로드
docker build -t sentiment-api:v2 .
kind load docker-image sentiment-api:v2 --name ai-api-cluster

# 매니페스트 수정 (image, 환경변수) 후 적용
kubectl apply -f k8s/deployment.yaml
kubectl rollout status deployment/sentiment-api
```

반복 요청(`while true; do curl -s http://localhost:30080/; sleep 0.5; done`)으로 관찰한 결과, 요청 실패 및 연결 끊김 없이 v1에서 v2로 전환됨을 확인함.

## 장애 재현 및 대응

정상 배포 절차 확인에 그치지 않고, 아래 3가지 장애 상황을 의도적으로 재현하고 원인 분석 및 복구를 수행함.

| 장애 | 재현 방법 | Status | Exit Code | 복구 방법 |
|---|---|---|---|---|
| 잘못된 이미지 태그 | 존재하지 않는 태그로 배포 | `ImagePullBackOff` | — | `kubectl rollout undo` |
| Probe 오설정 | livenessProbe 경로를 존재하지 않는 경로로 설정 | `CrashLoopBackOff` | `0` (SIGTERM) | probe 설정 수정 후 `kubectl apply` |
| 메모리 초과 | `stress=true` 요청으로 limits 초과 유발 | `OOMKilled` | `137` (SIGKILL) | K8s self-healing으로 자동 재시작 |

공통 분석 명령: `kubectl describe pod` · `kubectl logs --previous` · `kubectl get events` · `kubectl rollout undo`

**핵심 정리**: `kubectl get pods`의 STATUS 값만으로는 장애의 정확한 원인을 특정할 수 없으며, `describe`의 Exit Code와 `logs`를 함께 확인해야 정확한 원인 파악이 가능함.

## 핵심 정리

- 정상 배포 이후 Probe 실패, 이미지 오류, 메모리 초과 상황을 설계하여 재현하고 원인을 분석함
- STATUS 값만으로 판단하지 않고 describe·logs·events·Exit Code를 함께 확인하는 절차를 적용함
- kubectl 명령으로 클러스터를 즉시 수정한 이후에도 매니페스트 파일을 실제 클러스터 상태와 동기화하여 관리함
- 로컬 학습 환경과 컨테이너 환경의 라이브러리 버전 불일치를 확인하고, 버전 고정(pinning)을 통해 해결함

---

**Kubernetes를 안다 = 클러스터를 쓰는 것. 운영한다 = 장애를 읽고 복구할 수 있는 것.**