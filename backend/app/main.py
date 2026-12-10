from contextlib import asynccontextmanager
import os
import threading
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from app.api import agents, analytics, auth, deliveries, incidents, inventory, routes, suppliers, vehicles
from app.core.config import get_settings
from app.database.seed import ensure_roles_and_users, seed_scenario
from app.database.session import Base, SessionLocal, engine
from app.integrations.routing.osrm import OSRMRoutingProvider
from app.integrations.weather.open_meteo import fetch_open_meteo_weather
from app.models.models import EmergencyIncident, SystemState
from app.services.websocket_manager import ws_manager

settings = get_settings()
_init_lock = threading.Lock()
_db_initialized = False


def ensure_db_initialized() -> None:
    global _db_initialized
    if _db_initialized:
        return
    with _init_lock:
        if _db_initialized:
            return
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            ensure_roles_and_users(db)
            if db.query(EmergencyIncident).count() == 0:
                seed_scenario(db, "FLOOD_HYDERABAD")
            mode_row = db.query(SystemState).filter(SystemState.key == "app_mode").first()
            if not mode_row:
                db.add(SystemState(key="app_mode", value={"mode": settings.APP_MODE.lower()}))
            else:
                mode_row.value = {"mode": settings.APP_MODE.lower()}
            db.commit()
            _db_initialized = True
        finally:
            db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_db_initialized()

    # Probe real Open-Meteo & OSRM status cleanly on startup (skip on serverless cold starts)
    if not os.getenv("VERCEL"):
        try:
            await fetch_open_meteo_weather(17.3850, 78.4867, allow_demo_fallback=False)
        except Exception:
            pass
        try:
            await OSRMRoutingProvider().calculate((17.4018, 78.5602), (17.3920, 78.5180))
        except Exception:
            pass
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="ResQSwarm AI — Autonomous Emergency Response & Supply Chain Logistics Multi-Agent System",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _ensure_serverless_db(request: Request, call_next):
    ensure_db_initialized()
    return await call_next(request)


app.include_router(auth.router)
app.include_router(incidents.router)
app.include_router(inventory.router)
app.include_router(suppliers.router)
app.include_router(vehicles.router)
app.include_router(routes.router)
app.include_router(deliveries.router)
app.include_router(agents.router)
app.include_router(analytics.router)


@app.get("/api/health")
def health_check():
    ensure_db_initialized()
    db = SessionLocal()
    try:
        mode_row = db.query(SystemState).filter(SystemState.key == "app_mode").first()
        eff_mode = (
            str(mode_row.value.get("mode", settings.APP_MODE)).lower()
            if (mode_row and isinstance(mode_row.value, dict))
            else settings.APP_MODE.lower()
        )
    finally:
        db.close()
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "mode": eff_mode,
        "is_demo_mode": eff_mode == "demo",
    }


@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"event": "pong"})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
