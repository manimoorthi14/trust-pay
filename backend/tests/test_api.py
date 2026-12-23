import os, tempfile
d = tempfile.mkdtemp()
os.environ.update(DATABASE_URL=f"sqlite:///{d}/t.db", MODEL_PATH=f"{d}/m.joblib",
                  DEMO_PASSWORD="test-only-pass", SECRET_KEY="x"*40)
import pytest
from fastapi.testclient import TestClient
from app.main import app

RISKY = dict(amount=90000, transaction_type="transfer", hour=2, payment_method="card", location="international",
             device="new", account_age_days=5, previous_count=0, failed_count=5, frequency_24h=12)

@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client

def auth(c, email, pw):
    r = c.post("/api/auth/login", data={"username": email, "password": pw})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}

def test_auth_and_roles(c):
    r = c.post("/api/auth/register", json={"email": "a@example.com", "password": "password123"})
    assert r.status_code == 201 and "password_hash" not in r.json()
    h = auth(c, "a@example.com", "password123")
    assert c.get("/api/auth/me", headers=h).json()["role"] == "user"
    assert c.get("/api/admin/users", headers=h).status_code == 403
    assert c.get("/api/auth/me").status_code == 401

def test_predict_alert_and_isolation(c):
    h = auth(c, "demo@trustpay.dev", "test-only-pass")
    r = c.post("/api/fraud/predict", json=RISKY, headers=h).json()
    assert r["category"] == "HIGH" and 70 <= r["risk_score"] <= 100
    assert any(a["transaction_id"] == r["id"] for a in c.get("/api/fraud/alerts", headers=h).json())
    assert c.get("/api/dashboard/stats", headers=h).json()["total"] == 61
    c.post("/api/auth/register", json={"email": "b@example.com", "password": "password123"})
    other = auth(c, "b@example.com", "password123")
    assert c.get(f"/api/transactions/{r['id']}", headers=other).status_code == 404
    assert c.delete(f"/api/transactions/{r['id']}", headers=h).status_code == 204

def test_validation(c):
    h = auth(c, "demo@trustpay.dev", "test-only-pass")
    assert c.post("/api/transactions", json={**RISKY, "amount": -1}, headers=h).status_code == 422
