# TrustPay – Intelligent Payment Security System
Academic fraud-detection **simulation**. No real money or banking connections. All data is synthetic.

## Status
Backend API and React frontend (login, dashboard, analyze, history, alerts, model comparison, CSV training).
Not yet: search and sorting, detail view, admin and settings screens, weekly/monthly analytics, frontend tests,
migrations, academic documents and diagrams.

## Frontend (second terminal, Node 20.19+)
    cd frontend
    npm install
    npm run dev      # open http://localhost:5173

## Run
    cd backend
    python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    export SECRET_KEY="any-long-random-string-of-32+-chars"
    export DEMO_PASSWORD="Demo@12345"                    # Windows PowerShell: $env:NAME="value"
    python -m app.ml                                     # train and compare models
    uvicorn app.main:app --reload                        # API docs: http://127.0.0.1:8000/docs
    python -m pytest                                     # tests

Demo admin (local development only): `demo@trustpay.dev` / `Demo@12345`.
Variables in `.env.example` must be exported in the shell; the app does not read `.env` files.

## Method and limitations
- Features: amount, type, hour, method, location, device, account age, previous/failed counts, 24h frequency. Target: `is_fraud`.
- Source: generator in `app/ml.py`. Scores show how well models recover its rules, not real-world performance.
- 60/20/20 stratified split, balanced weights, preprocessing fitted on training data only. Best model: highest validation PR-AUC.
- **Probability** is model output (class weighting means it is not calibrated). **Risk score** = 80 × probability + up to 20 rule points.
- "Contributing factors" are rule-based indicators, not model explanations.
