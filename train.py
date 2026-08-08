"""
NSMC(네이버 영화 리뷰) 데이터로 TF-IDF + LogisticRegression 감정분석 모델 학습
GPU 불필요, CPU로 수십 초 내 학습 완료
"""
import time
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report
import joblib

SAMPLE_SIZE = 20000  # 전체 15만개 중 2만개만 샘플링 (빠른 학습, 면접 데모용으로 충분)

def load_data(path):
    df = pd.read_csv(path, sep="\t")
    df = df.dropna(subset=["document"])
    return df

def main():
    print("=== 데이터 로드 ===")
    train_df = load_data("ratings_train.txt")
    test_df = load_data("ratings_test.txt")

    # 학습 속도를 위해 샘플링 (라벨 비율 유지)
    pos_df = train_df[train_df["label"] == 1].sample(n=SAMPLE_SIZE // 2, random_state=42)
    neg_df = train_df[train_df["label"] == 0].sample(n=SAMPLE_SIZE // 2, random_state=42)
    train_df = pd.concat([pos_df, neg_df]).sample(frac=1, random_state=42).reset_index(drop=True)
    test_df = test_df.sample(min(len(test_df), 5000), random_state=42)

    print(f"학습 데이터: {len(train_df)}건, 테스트 데이터: {len(test_df)}건")

    X_train, y_train = train_df["document"], train_df["label"]
    X_test, y_test = test_df["document"], test_df["label"]

    print("=== TF-IDF 벡터화 ===")
    t0 = time.time()
    vectorizer = TfidfVectorizer(max_features=20000, ngram_range=(1, 2), min_df=2)
    X_train_vec = vectorizer.fit_transform(X_train)
    X_test_vec = vectorizer.transform(X_test)
    print(f"벡터화 소요 시간: {time.time() - t0:.2f}초")

    print("=== 모델 학습 (LogisticRegression) ===")
    t0 = time.time()
    model = LogisticRegression(max_iter=1000, C=1.0)
    model.fit(X_train_vec, y_train)
    print(f"학습 소요 시간: {time.time() - t0:.2f}초")

    print("=== 평가 ===")
    y_pred = model.predict(X_test_vec)
    acc = accuracy_score(y_test, y_pred)
    print(f"정확도: {acc:.4f}")
    print(classification_report(y_test, y_pred, target_names=["부정", "긍정"]))

    print("=== 모델 저장 ===")
    joblib.dump(vectorizer, "vectorizer.pkl")
    joblib.dump(model, "sentiment_model.pkl")
    print("vectorizer.pkl, sentiment_model.pkl 저장 완료")

    # 샘플 예측 테스트
    print("\n=== 샘플 예측 테스트 ===")
    samples = ["이 영화 진짜 재미없다", "인생 최고의 영화였다", "그냥 그랬음"]
    sample_vec = vectorizer.transform(samples)
    preds = model.predict(sample_vec)
    probs = model.predict_proba(sample_vec)
    for s, p, pr in zip(samples, preds, probs):
        label = "긍정" if p == 1 else "부정"
        print(f"  '{s}' -> {label} (확률: {pr[p]:.3f})")

if __name__ == "__main__":
    main()
