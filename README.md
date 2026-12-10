# ResQSwarm AI — Autonomous Emergency Response & Supply Chain Logistics Multi-Agent System

ResQSwarm AI is a full-stack emergency operations and relief logistics platform built with **FastAPI**, **LangGraph**, **Google OR-Tools**, **SQLAlchemy / Alembic (PostgreSQL + PostGIS / SQLite fallback)**, **WebSockets**, **React + TypeScript**, **Leaflet + OpenStreetMap**, and **8-language internationalization**.

---

## 1. Architecture Overview

- **7 Collaborative LangGraph Agents** sharing a typed state (`EmergencySwarmState`) with step limits, timeouts, retries, tool scoping, and persistent execution logs (`AgentExecution`, `AgentTask`):
  1. `EmergencyMonitoringAgent` — Open-Meteo weather telemetry, source verification (`SIMULATION` / `UNVERIFIED_USER_REPORT` / `VERIFIED_OFFICIAL`), severity evaluation.
  2. `InventoryManagementAgent` — Multi-warehouse SKU audit, expiry exclusion, low-stock & restock alerts.
  3. `SupplierCoordinationAgent` — DB supplier catalogue matching, unit-cost/lead-time/distance ranking.
  4. `FleetManagementAgent` — Vehicle cargo capacity, fuel, availability, and GPS source tracking (`SIMULATED` vs `LIVE_TELEMATICS`).
  5. `RouteOptimisationAgent` — OSRM / custom routing adapter + Shapely geometric hazard avoidance (`FLOODED_ROAD`, `BLOCKED_BRIDGE`, `RESTRICTED_AREA`, `UNSAFE_ROAD`). Routes whose safety cannot be independently verified are flagged `UNVERIFIED` and require human approval.
  6. `LogisticsOrchestratorAgent` — Deterministic **Google OR-Tools (GLOP)** resource allocation across affected relief centres, generating idempotent `DeliveryOrder`, `PurchaseOrder`, and `Approval` records.
  7. `ReliefCommunicationAgent` — Canonical structured emergency bulletins preserving exact quantities, coordinates, and helplines across **8 languages**: English (`en`), Hindi (`hi`), Telugu (`te`), Tamil (`ta`), Kannada (`kn`), Malayalam (`ml`), Bengali (`bn`), and Marathi (`mr`), with English fallback on failure.

- **Human-in-the-Loop Safety Gate**:
  Purchasing supplies, confirming supplier orders, dispatching vehicles, and overriding unverified routes are blocked behind explicit `Approval` records (`APPROVED` / `REJECTED`) with approver identity, timestamp, reason, and idempotency keys.

- **Atomic Inventory & Capacity Guarantees**:
  Optimistic version-checked reservations (`reserve_inventory_atomic`) and DB `CHECK` constraints prevent negative inventory, double allocation, and cargo overloading beyond `max_cargo_kg`.

---

## 2. Quick Start (Local Development / Demo Mode)

### Prerequisites
- Python 3.11+ (tested on Python 3.13.6)
- Node.js 20+ (tested on Node v24.14.1)

### Backend
```bash
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. In Demo Mode, quick-login role buttons are available on the sign-in screen for all 7 RBAC roles (`SUPER_ADMIN`, `EMERGENCY_COORDINATOR`, `WAREHOUSE_MANAGER`, `SUPPLIER`, `FLEET_MANAGER`, `RELIEF_CENTRE`, `VIEWER`).

---

## 3. PostgreSQL + PostGIS Production Deployment

1. Copy `.env.example` to `.env` and configure:
   - `APP_MODE=live`
   - `SECRET_KEY=<strong-random-secret>`
   - `DATABASE_URL=postgresql+psycopg2://resqswarm:<password>@postgres:5432/resqswarm`
   - Optional live credentials: `GEMINI_API_KEY` or `OPENAI_API_KEY`, `CUSTOM_ROUTING_URL`, `GOOGLE_TRANSLATE_API_KEY`, `SMTP_*`, `TWILIO_*`.
2. Start with Docker Compose:
   ```bash
   docker compose up --build -d
   ```
   The Alembic migration automatically runs `CREATE EXTENSION IF NOT EXISTS postgis` on PostgreSQL.

---

## 4. Verification & Integration Status

### Verified & Tested Locally
- **Backend Unit & Integration Tests (`pytest`)**: RBAC permissions, full 7-agent LangGraph execution, OR-Tools allocation (1500L stock vs 2000L demand -> 500L shortage), atomic concurrent inventory reservations, vehicle cargo capacity checks, duplicate order idempotency, invalid GPS rejection, zero-vehicle fallback, supplier PO rejection, road restriction avoidance, agent fault injection + retry, translation failure fallback, and all 3 demo scenarios (`FLOOD_HYDERABAD`, `CYCLONE_COASTAL`, `SUPPLY_CHAIN_DISRUPTION`).
- **Frontend Build & Component Tests (`tsc`, `vite build`, `vitest`)**: TypeScript compilation, production bundle, 8-language translation dictionary, and login/language UI components.
- **Database Migrations (`alembic upgrade head`)**: Verified against local SQLite (`resqswarm.db`) with WAL mode and foreign keys enabled.

### Integrations Requiring External Credentials / Infrastructure Validation
- **PostgreSQL + PostGIS (`docker-compose.yml`)**: Migration includes `CREATE EXTENSION IF NOT EXISTS postgis`, not executed locally because Docker/PostgreSQL are not installed on the local host.
- **Open-Meteo (`OPEN_METEO_BASE_URL`) & OSRM (`OSRM_BASE_URL`)**: Implemented with real `httpx` clients and explicit `UNAVAILABLE` / `DEMO_FALLBACK` handling; requires outbound internet access in live mode and does not carry commercial SLA guarantees on public demo endpoints.
- **Gemini / OpenAI / Google Translate / SMTP / Twilio / Live GPS Telematics**: Provider adapters implemented and configurable via `.env`; require valid API keys/credentials and live endpoint validation before production dispatch.
- **Real-World Operational Validation**: Before live disaster deployment, routes marked `UNVERIFIED` must be verified against official municipal/highway closure feeds, and hardware GPS telematics webhooks must replace `SimulatedGPSProvider`.
