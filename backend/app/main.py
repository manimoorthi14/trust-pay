import os, secrets
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Literal
import bcrypt, joblib, jwt
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, func
from . import ml
from .db import *

SECRET = os.getenv("SECRET_KEY") or secrets.token_hex(32)  # random: tokens expire on restart
MEDIUM, HIGH = int(os.getenv("RISK_MEDIUM", 30)), int(os.getenv("RISK_HIGH", 70))
bearer = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
state = {}

class Register(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)

class Txn(BaseModel):
    amount: float = Field(gt=0, le=10_000_000)
    transaction_type: Literal["purchase", "transfer", "withdrawal"]
    hour: int = Field(ge=0, le=23)
    payment_method: Literal["upi", "card", "netbanking", "wallet"]
    location: Literal["domestic", "international"]
    device: Literal["known", "new"]
    account_age_days: int = Field(ge=0)
    previous_count: int = Field(ge=0)
    failed_count: int = Field(ge=0)
    frequency_24h: int = Field(ge=0)

class AlertUpdate(BaseModel):
    status: Literal["open", "reviewed", "resolved"]

def get_db():
    with Session() as s:
        yield s

def current(token: str = Depends(bearer), db=Depends(get_db)):
    try:
        user = db.get(User, int(jwt.decode(token, SECRET, algorithms=["HS256"])["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        user = None
    if not user:
        raise HTTPException(401, "Invalid or expired token")
    return user

def admin(u=Depends(current)):
    if u.role != "admin":
        raise HTTPException(403, "Admin only")
    return u

def public(u):
    return {"id": u.id, "email": u.email, "role": u.role}

def row(o):
    return {c.name: getattr(o, c.name) for c in o.__table__.columns}

def add_user(db, email, password, role="user"):
    u = User(email=email.lower(), role=role,
             password_hash=bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode())
    db.add(u); db.commit()
    return u

def record(db, user, f):
    r = ml.score(state["model"], f, MEDIUM, HIGH)
    t = Transaction(user_id=user.id, amount=f["amount"], payment_method=f["payment_method"], features=f,
                    **{k: r[k] for k in ("prediction", "probability", "risk_score", "category")})
    t.logs.append(PredictionLog(model_name=state["model"]["name"], probability=r["probability"]))
    if r["category"] != "LOW":
        t.alert = FraudAlert(severity=r["category"])
    db.add(t); db.add(SystemActivity(user_id=user.id, action="prediction")); db.commit()
    return {**row(t), "factors": r["factors"], "action": r["action"]}

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    state["model"] = ml.load()
    with Session() as db:
        if not db.scalar(select(ModelVersion.id).limit(1)):
            db.add(ModelVersion(name=state["model"]["name"], metrics=state["model"]["results"])); db.commit()
        pw = os.getenv("DEMO_PASSWORD")
        if pw and not db.scalar(select(User.id).where(User.email == "demo@trustpay.dev")):
            demo = add_user(db, "demo@trustpay.dev", pw, "admin")
            for f in ml.synthetic(60, seed=7).drop(columns="is_fraud").to_dict("records"):
                record(db, demo, f)
    yield

app = FastAPI(title="TrustPay (synthetic academic simulation)", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["*"], allow_headers=["*"])

@app.post("/api/auth/register", status_code=201)
def register(body: Register, db=Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    return public(add_user(db, body.email, body.password))

@app.post("/api/auth/login")
def login(form: OAuth2PasswordRequestForm = Depends(), db=Depends(get_db)):
    u = db.scalar(select(User).where(User.email == form.username.lower()))
    pw = form.password.encode()
    if not u or len(pw) > 72 or not bcrypt.checkpw(pw, u.password_hash.encode()):
        raise HTTPException(401, "Incorrect email or password")
    token = jwt.encode({"sub": str(u.id), "exp": now() + timedelta(hours=1)}, SECRET, algorithm="HS256")
    return {"access_token": token, "token_type": "bearer"}

@app.get("/api/auth/me")
def me(u=Depends(current)):
    return public(u)

@app.post("/api/fraud/predict", status_code=201)
@app.post("/api/transactions", status_code=201)
def predict(body: Txn, u=Depends(current), db=Depends(get_db)):
    return record(db, u, body.model_dump())

def scoped(q, u):
    return q if u.role == "admin" else q.where(Transaction.user_id == u.id)

@app.get("/api/transactions")
def transactions(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                 category: str | None = None, u=Depends(current), db=Depends(get_db)):
    q = scoped(select(Transaction), u)
    if category:
        q = q.where(Transaction.category == category)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    items = db.scalars(q.order_by(Transaction.id.desc()).offset((page-1)*size).limit(size))
    return {"total": total, "items": [row(t) for t in items]}

def owned(db, u, tid):
    t = db.scalar(scoped(select(Transaction).where(Transaction.id == tid), u))
    if not t:
        raise HTTPException(404, "Transaction not found")
    return t

@app.get("/api/transactions/{tid}")
def transaction(tid: int, u=Depends(current), db=Depends(get_db)):
    return row(owned(db, u, tid))

@app.delete("/api/transactions/{tid}", status_code=204)
def delete(tid: int, u=Depends(admin), db=Depends(get_db)):
    db.delete(owned(db, u, tid)); db.commit()

@app.get("/api/fraud/alerts")
def alerts(u=Depends(current), db=Depends(get_db)):
    q = scoped(select(FraudAlert).join(Transaction), u).order_by(FraudAlert.id.desc())
    return [row(a) for a in db.scalars(q)]

@app.patch("/api/fraud/alerts/{aid}")
def update_alert(aid: int, body: AlertUpdate, u=Depends(admin), db=Depends(get_db)):
    a = db.get(FraudAlert, aid)
    if not a:
        raise HTTPException(404, "Alert not found")
    a.status = body.status
    db.add(SystemActivity(user_id=u.id, action=f"alert {aid} {body.status}")); db.commit()
    return row(a)

@app.get("/api/dashboard/stats")
def stats(u=Depends(current), db=Depends(get_db)):
    items = list(db.scalars(scoped(select(Transaction), u)))
    n, value = len(items), sum(t.amount for t in items)
    fraud = sum(t.prediction == "fraud" for t in items)
    return {"total": n, "fraudulent": fraud, "legitimate": n-fraud,
            "under_review": sum(bool(t.alert and t.alert.status == "open") for t in items),
            "flagged_rate": fraud/n if n else 0, "total_value": value, "average_value": value/n if n else 0}

@app.get("/api/ml/performance")
def performance(u=Depends(current)):
    return {k: v for k, v in state["model"].items() if k != "pipeline"}

@app.get("/api/admin/users")
def users(u=Depends(admin), db=Depends(get_db)):
    return [public(x) for x in db.scalars(select(User))]

# Dataset, charts, export, password
import io, pandas as pd
from fastapi import UploadFile
from fastapi.responses import Response

@app.post("/api/dataset/train")
def train_upload(file: UploadFile, u=Depends(admin), db=Depends(get_db)):
    raw = file.file.read(2_000_001)
    if not file.filename.lower().endswith(".csv") or len(raw) > 2_000_000:
        raise HTTPException(400, "Upload a CSV file of at most 2 MB")
    try:
        df = pd.read_csv(io.BytesIO(raw))
        missing = set(ml.NUM + ml.CAT + ["is_fraud"]) - set(df.columns)
        if missing:
            raise ValueError(f"Missing columns: {', '.join(sorted(missing))}")
        counts = df.is_fraud.value_counts()
        if set(counts.index) != {0, 1} or counts.min() < 10:
            raise ValueError("is_fraud needs 0 and 1, at least 10 rows each")
        state["model"] = ml.train(df)
    except ValueError as e:
        raise HTTPException(400, str(e)[:300])
    state["model"]["data"] = "uploaded"
    m = state["model"]
    joblib.dump(m, ml.PATH)
    db.add(ModelVersion(name=m["name"], metrics=m["results"])); db.commit()
    return {"rows": len(df), "fraud": int(counts[1]), "legitimate": int(counts[0]),
            "missing_values": int(df.isna().sum().sum()), "best": m["name"]}

@app.get("/api/dashboard/charts")
def charts(u=Depends(current), db=Depends(get_db)):
    days, methods, risk = {}, {}, {"LOW": 0, "MEDIUM": 0, "HIGH": 0}
    for t in db.scalars(scoped(select(Transaction), u).order_by(Transaction.created_at)):
        d = days.setdefault(t.created_at.strftime("%Y-%m-%d"), {"total": 0, "fraud": 0})
        d["total"] += 1; d["fraud"] += t.prediction == "fraud"
        methods[t.payment_method] = methods.get(t.payment_method, 0) + 1
        risk[t.category] += 1
    pairs = lambda x: [{"name": k, "value": v} for k, v in x.items()]
    return {"daily": [{"day": k, **v} for k, v in days.items()], "methods": pairs(methods), "risk": pairs(risk)}

@app.get("/api/export")
def export(u=Depends(current), db=Depends(get_db)):
    data = pd.DataFrame([row(t) for t in db.scalars(scoped(select(Transaction), u))]).to_csv(index=False)
    return Response(data, media_type="text/csv")
