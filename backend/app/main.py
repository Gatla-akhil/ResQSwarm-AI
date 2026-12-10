from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from app.api import agents, analytics, auth, deliveries, incidents, inventory, routes, suppliers, vehicles
from app.core.config import get_settings
from app.database.seed import ensure_roles_and_users, seed_scenario
from app.database.session import Base, SessionLocal, engine
from app.models.models import EmergencyIncident
from app.services.websocket_manager import ws_manager

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create tables if not already migrated and seed default demo scenario on first run
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        ensure_roles_and_users(db)
        if db.query(EmergencyIncident).count() == 0:
            seed_scenario(db, "FLOOD_HYDERABAD")
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="ResQSwarm AI — Autonomous Emergency Response & Supply Chain Logistics Multi-Agent System",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "mode": settings.APP_MODE,
        "is_demo_mode": settings.is_demo_mode,
    }


@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep connection alive; clients can also send ping messages
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"event": "pong"})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
