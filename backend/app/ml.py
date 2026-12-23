"""Training and inference. All data here is SYNTHETIC."""
import os
from pathlib import Path
import joblib, numpy as np, pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, precision_score, recall_score, f1_score,
    roc_auc_score, average_precision_score, confusion_matrix, precision_recall_curve)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.utils.class_weight import compute_sample_weight

NUM = ["amount", "hour", "account_age_days", "previous_count", "failed_count", "frequency_24h"]
CAT = ["transaction_type", "payment_method", "location", "device"]
PATH = Path(os.getenv("MODEL_PATH", "model.joblib"))

def synthetic(n=6000, seed=42):
    r = np.random.default_rng(seed)
    d = pd.DataFrame({
        "amount": r.lognormal(7, 1.2, n).round(2) + 1, "hour": r.integers(0, 24, n),
        "account_age_days": r.integers(1, 2000, n), "previous_count": r.integers(0, 500, n),
        "failed_count": r.poisson(.5, n), "frequency_24h": r.poisson(3, n),
        "transaction_type": r.choice(["purchase", "transfer", "withdrawal"], n),
        "payment_method": r.choice(["upi", "card", "netbanking", "wallet"], n),
        "location": r.choice(["domestic", "international"], n, p=[.92, .08]),
        "device": r.choice(["known", "new"], n, p=[.88, .12])})
    z = (-6 + 1.2*(d.amount > 5000) + 1*(d.hour < 5) + 1.8*(d.device == "new")
         + 1.6*(d.location == "international") + .8*d.failed_count
         + .25*(d.frequency_24h - 3) + 1.2*(d.account_age_days < 90))
    d["is_fraud"] = (r.random(n) < 1/(1+np.exp(-z))).astype(int)
    return d

def train(df=None):
    df = (synthetic() if df is None else df).drop_duplicates().dropna(subset=["is_fraud"])
    X, y = df[NUM+CAT], df.is_fraud
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=.2, stratify=y, random_state=1)
    Xtr, Xva, ytr, yva = train_test_split(Xtr, ytr, test_size=.25, stratify=ytr, random_state=1)
    models = {"logistic_regression": LogisticRegression(max_iter=1000),
              "random_forest": RandomForestClassifier(150, min_samples_leaf=5, random_state=1),
              "gradient_boosting": GradientBoostingClassifier(n_estimators=100, max_depth=2, random_state=1)}
    results, fitted = {}, {}
    for name, m in models.items():
        prep = ColumnTransformer([
            ("n", Pipeline([("i", SimpleImputer(strategy="median")), ("s", StandardScaler())]), NUM),
            ("c", Pipeline([("i", SimpleImputer(strategy="most_frequent")),
                            ("o", OneHotEncoder(handle_unknown="ignore"))]), CAT)])
        p = Pipeline([("prep", prep), ("model", m)])
        p.fit(Xtr, ytr, model__sample_weight=compute_sample_weight("balanced", ytr))
        prob, pred = p.predict_proba(Xte)[:, 1], p.predict(Xte)
        pr, rc, _ = precision_recall_curve(yte, prob)
        step = max(1, len(pr)//50)
        results[name] = dict(
            validation_pr_auc=average_precision_score(yva, p.predict_proba(Xva)[:, 1]),
            accuracy=accuracy_score(yte, pred), precision=precision_score(yte, pred, zero_division=0),
            recall=recall_score(yte, pred), f1=f1_score(yte, pred),
            roc_auc=roc_auc_score(yte, prob), pr_auc=average_precision_score(yte, prob),
            confusion_matrix=confusion_matrix(yte, pred).tolist(),
            pr_curve={"precision": pr[::step].tolist(), "recall": rc[::step].tolist()})
        fitted[name] = p
    best = max(results, key=lambda k: results[k]["validation_pr_auc"])
    bundle = {"name": best, "pipeline": fitted[best], "results": results,
              "data": "synthetic", "rows": len(df), "fraud_rate": float(y.mean())}
    joblib.dump(bundle, PATH)
    return bundle

def load():
    return joblib.load(PATH) if PATH.exists() else train()

def score(bundle, f, medium=30, high=70):
    prob = float(bundle["pipeline"].predict_proba(pd.DataFrame([f]))[0, 1])
    rules = [(f["device"] == "new", "New device"), (f["location"] == "international", "International location"),
             (f["failed_count"] >= 3, "Repeated failed attempts"), (f["amount"] > 5000, "High amount"),
             (f["hour"] < 5, "Late-night transaction"), (f["account_age_days"] < 90, "New account"),
             (f["frequency_24h"] >= 8, "High frequency")]
    factors = [label for hit, label in rules if hit]
    # Risk score = 80% model probability + up to 20 rule points. It is not a probability.
    risk = round(80*prob + min(20, 5*len(factors)))
    cat = "HIGH" if risk >= high else "MEDIUM" if risk >= medium else "LOW"
    action = {"HIGH": "Hold and review manually", "MEDIUM": "Request extra verification", "LOW": "Allow"}[cat]
    return dict(probability=prob, risk_score=risk, category=cat, factors=factors, action=action,
                prediction="fraud" if prob >= .5 else "legitimate")

if __name__ == "__main__":
    b = train()
    print("best:", b["name"], "fraud rate:", round(b["fraud_rate"], 3))
    for k, v in b["results"].items():
        print(k, {m: round(v[m], 3) for m in ("accuracy", "precision", "recall", "f1", "roc_auc", "pr_auc")})
