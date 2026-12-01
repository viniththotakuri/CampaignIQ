# CampaignIQ — Banking Campaign Response Prediction & Contact Prioritization

## 1. Project Overview

**CampaignIQ** is an ML-powered banking call center operations platform built for **Team Leaders** and **Calling Agents** to prioritize term-deposit campaign outreach, balance agent calling workloads, log call dispositions, manage follow-up callbacks, and monitor real-time campaign performance.

---

## 2. Problem Statement

Bank telemarketing teams often dial customers sequentially without propensity ranking, wasting agent capacity on low-propensity leads and missing callbacks or incomplete customer records. CampaignIQ solves this by scoring customer pools with missingness-aware XGBoost models, ranking leads into High/Medium/Low priority queues, and automating balanced workload distribution across active agents.

---

## 3. Main Objectives

- Prioritize potential term-deposit subscribers accurately using pre-trained XGBoost models.
- Route incomplete customer profiles seamlessly to a Missingness-Aware V2 pipeline without target leakage (`duration` excluded).
- Balance calling queues fairly across active agents based on live workload and capacity limits.
- Provide role-based workspaces for Team Leaders (KPIs, charts, campaign lifecycle, CSV bulk import) and Calling Agents (Smart Next Call, timer-enabled disposition logging, follow-up tracking).

---

## 4. Technology Stack

| Component | Technology |
|---|---|
| **Frontend** | HTML5, CSS3, Vanilla JavaScript, Chart.js 4.4 |
| **Backend API** | FastAPI + Uvicorn (ASGI) |
| **Database** | MySQL Community Server 8.0+ (managed with MySQL Workbench) |
| **ORM & Driver** | SQLAlchemy 2.0 + PyMySQL + Cryptography |
| **Validation** | Pydantic v2 |
| **API Documentation** | Swagger UI (`/docs`), ReDoc (`/redoc`), OpenAPI (`/openapi.json`) |
| **Machine Learning** | XGBoost (`campaigniq_xgboost.pkl`, `campaigniq_xgboost_v2.pkl`), scikit-learn (`joblib`) |
| **Data Processing** | Pandas, NumPy |
| **Testing** | Pytest, FastAPI TestClient / HTTPX |

---

## 5. System Architecture

```mermaid
graph TD
    UI[Frontend: HTML / CSS / JS / Chart.js] -->|REST APIs + CORS| API[FastAPI + Uvicorn]
    API -->|Pydantic Validation & DI| Services[Business Services Layer]
    Services -->|SQLAlchemy ORM + PyMySQL| DB[(MySQL Database: campaigniq)]
    Services -->|Feature Prep & Missingness Routing| ML[ML Engine]
    ML -->|Inference Pipelines| Models[Preserved XGBoost & V2 Models]
    API -->|OpenAPI 3.1| Docs["/docs & /redoc"]
```

---

## 6. Folder Structure

```text
CampaignIQ/
├── backend/
│   ├── app/
│   │   ├── main.py                      # FastAPI application, middleware, Swagger, static mounts
│   │   ├── database.py                  # MySQL/SQLAlchemy engine, session & get_db dependency
│   │   ├── seed_data.py                 # Idempotent default users & UCI benchmark seeder
│   │   ├── models/                      # ORM models (user, customer, campaign, prediction, assignment, call_log, followup)
│   │   ├── schemas/                     # Pydantic v2 request/response schemas
│   │   ├── routers/                     # FastAPI endpoints across 10 operational modules
│   │   ├── services/                    # Campaign, customer/CSV, assignment, and analytics services
│   │   ├── ml/                          # Preserved XGBoost model loader & inference engine
│   │   └── utils/                       # Global exception & validation error handlers
│   ├── migrations/
│   │   └── migrate_sqlite_to_mysql.py   # Safe, verifiable SQLite-to-MySQL migration script
│   ├── campaigniq_xgboost.pkl           # Original XGBoost model
│   ├── campaigniq_xgboost_preprocessor.pkl
│   ├── campaigniq_xgboost_v2.pkl        # Missingness-Aware V2 XGBoost model
│   ├── campaigniq_xgboost_v2_preprocessor.pkl
│   └── requirements.txt
├── frontend/
│   ├── index.html
│   ├── css/style.css
│   └── js/app.js
├── tests/                               # Automated Pytest suite (41 tests)
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 7. Installation Instructions

1. **Prerequisites:** Python 3.10+ and MySQL Community Server 8.0+.
2. **Create and activate a virtual environment (recommended):**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   ```
3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

---

## 8. MySQL Configuration

1. Ensure the MySQL service (`MySQL80`) is running and create the `campaigniq` database (or let the migration script create it automatically):
   ```sql
   CREATE DATABASE IF NOT EXISTS campaigniq
     CHARACTER SET utf8mb4
     COLLATE utf8mb4_unicode_ci;
   ```
2. Copy `.env.example` to `.env` in the project root and set your local MySQL credentials:
   ```ini
   MYSQL_HOST=localhost
   MYSQL_PORT=3306
   MYSQL_USER=root
   MYSQL_PASSWORD=your_mysql_password_here
   MYSQL_DATABASE=campaigniq

   SECRET_KEY=change-this-secret-key-in-production
   APP_HOST=127.0.0.1
   APP_PORT=8000
   CORS_ORIGINS=*
   ```
3. **Migrate existing SQLite backup (optional, if restoring legacy data):**
   ```bash
   python backend/migrations/migrate_sqlite_to_mysql.py --sqlite-path path/to/campaigniq.db
   ```
   Or seed a fresh MySQL database with default users and 25 benchmark customers:
   ```bash
   python -m app.seed_data   # run from backend/
   ```

---

## 9. Application Startup Commands

Run from the project root:

```bash
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Or from `backend/`:

```bash
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- **Web Application:** `http://127.0.0.1:8000/`
- **Health Check:** `http://127.0.0.1:8000/api/health`

---

## 10. Swagger Documentation

- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`
- **OpenAPI JSON:** `http://127.0.0.1:8000/openapi.json`

---

## 11. Machine Learning Workflow

1. **Leakage Prevention:** `duration` is strictly excluded from all training/inference features.
2. **Feature Engineering:** Computes `was_previously_contacted` (`pdays != 999`) and `had_previous_campaign` (`previous > 0`).
3. **Missingness-Aware Model Routing:**
   - $\le 3$ missing optional fields → **Original XGBoost** (`Complete`, `10% missing`, `25% missing`)
   - $> 3$ missing optional fields → **Missingness-Aware V2** (`40% missing`, `60% missing`, `100% missing`)
4. **Priority Classification:** `High` ($\ge 60\%$), `Medium` ($30\%\text{–}59.99\%$), `Low` ($< 30\%$).

---

## 12. Testing Instructions

Run the complete automated test suite from the project root:

```bash
pytest -v
```
