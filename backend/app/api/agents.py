from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload
from app.core.permissions import get_current_user, record_audit_log, require_permission
from app.database.session import get_db
from app.models.models import (
    AgentExecution,
    AgentTask,
    Approval,
    DeliveryOrder,
    EmergencyIncident,
    PurchaseOrder,
    Route,
    User,
    Vehicle,
)
from app.services.allocation_service import reserve_inventory_atomic
from app.services.websocket_manager import ws_manager
from app.workflows.emergency_workflow import run_emergency_swarm

router = APIRouter(prefix="/api/agents", tags=["AI Agents & Approvals"])

AGENT_CATALOG = [
    ("EmergencyMonitoringAgent", "Monitors weather via Open-Meteo, assesses severity, verifies source"),
    ("InventoryManagementAgent", "Audits warehouse stock, expiry dates, thresholds, and shortages"),
    ("SupplierCoordinationAgent", "Queries DB supplier catalogues, compares prices and lead times"),
    ("FleetManagementAgent", "Checks vehicle capacity, fuel, and GPS telemetry source"),
    ("RouteOptimisationAgent", "Calculates routes via OSRM adapter & avoids restricted hazard zones"),
    ("LogisticsOrchestratorAgent", "Runs OR-Tools allocation and creates approval-gated orders"),
    ("ReliefCommunicationAgent", "Builds canonical alerts & translates into 8 regional languages"),
]


class RunWorkflowRequest(BaseModel):
    simulate_failure_agent: Optional[str] = None


class ApprovalDecisionRequest(BaseModel):
    decision: str  # APPROVED | REJECTED
    reason: Optional[str] = None


@router.get("/status")
def get_agents_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("agents:read")),
):
    latest_exec = db.query(AgentExecution).order_by(AgentExecution.started_at.desc()).first()
    tasks_by_agent = {}
    if latest_exec:
        tasks = db.query(AgentTask).filter(AgentTask.execution_id == latest_exec.execution_id).all()
        for t in tasks:
            tasks_by_agent[t.agent_name] = t

    agents = []
    for name, role_desc in AGENT_CATALOG:
        task = tasks_by_agent.get(name)
        agents.append({
            "agent_name": name,
            "role": role_desc,
            "online": True,
            "current_task": task.decision_explanation if task else "Idle / Ready for trigger",
            "last_execution_time": task.completed_at.isoformat() if (task and task.completed_at) else None,
            "current_incident_id": latest_exec.incident_id if latest_exec else None,
            "task_status": task.status if task else "READY",
            "retry_count": task.retry_count if task else 0,
            "error": task.error_message if task else None,
            "tool_results": task.tool_results if task else [],
        })
    return {
        "latest_execution": {
            "execution_id": latest_exec.execution_id,
            "incident_id": latest_exec.incident_id,
            "orchestrator_status": latest_exec.orchestrator_status,
            "total_steps": latest_exec.total_steps,
            "started_at": latest_exec.started_at.isoformat() if latest_exec.started_at else None,
            "completed_at": latest_exec.completed_at.isoformat() if latest_exec.completed_at else None,
            "error_message": latest_exec.error_message,
            "shared_state": latest_exec.shared_state,
        } if latest_exec else None,
        "agents": agents,
    }


@router.get("/executions")
def list_executions(
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("agents:read")),
):
    execs = (
        db.query(AgentExecution)
        .options(joinedload(AgentExecution.tasks))
        .order_by(AgentExecution.started_at.desc())
        .limit(min(limit, 50))
        .all()
    )
    return [
        {
            "execution_id": e.execution_id,
            "incident_id": e.incident_id,
            "orchestrator_status": e.orchestrator_status,
            "total_steps": e.total_steps,
            "error_message": e.error_message,
            "shared_state": e.shared_state,
            "started_at": e.started_at.isoformat() if e.started_at else None,
            "completed_at": e.completed_at.isoformat() if e.completed_at else None,
            "tasks": [
                {
                    "step_order": t.step_order,
                    "agent_name": t.agent_name,
                    "status": t.status,
                    "decision_explanation": t.decision_explanation,
                    "tool_results": t.tool_results,
                    "retry_count": t.retry_count,
                    "error_message": t.error_message,
                    "started_at": t.started_at.isoformat() if t.started_at else None,
                    "completed_at": t.completed_at.isoformat() if t.completed_at else None,
                }
                for t in sorted(e.tasks, key=lambda x: x.step_order)
            ],
        }
        for e in execs
    ]


@router.post("/run/{incident_id}")
async def trigger_swarm_workflow(
    incident_id: int,
    payload: Optional[RunWorkflowRequest] = None,
    request: Request = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("agents:trigger")),
):
    inc = db.query(EmergencyIncident).filter(EmergencyIncident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    record_audit_log(
        db,
        user=current_user,
        action="AGENT_WORKFLOW_TRIGGERED",
        resource_type="incident",
        resource_id=str(incident_id),
        details={"incident_code": inc.incident_code},
        request=request,
    )
    db.commit()

    try:
        result = await run_emergency_swarm(
            db,
            incident_id=incident_id,
            simulate_failure_agent=payload.simulate_failure_agent if payload else None,
        )
        return result
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Multi-agent workflow error: {exc}")


@router.get("/approvals")
def list_approvals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = db.query(Approval).order_by(Approval.created_at.desc()).all()
    users = {u.id: u.full_name for u in db.query(User).all()}
    return [
        {
            "id": a.id,
            "approval_type": a.approval_type,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "title": a.title,
            "description": a.description,
            "payload": a.payload,
            "status": a.status,
            "decided_by_name": users.get(a.decided_by) if a.decided_by else None,
            "decision_reason": a.decision_reason,
            "created_at": a.created_at.isoformat() if a.created_at else None,
            "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        }
        for a in rows
    ]


@router.post("/approvals/{approval_id}/decide")
async def decide_approval(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("approvals:decide")),
):
    decision = payload.decision.upper()
    if decision not in ("APPROVED", "REJECTED"):
        raise HTTPException(status_code=400, detail="Decision must be APPROVED or REJECTED")

    app_row = db.query(Approval).filter(Approval.id == approval_id).first()
    if not app_row:
        raise HTTPException(status_code=404, detail="Approval record not found")
    if app_row.status != "PENDING":
        raise HTTPException(status_code=400, detail=f"Approval is already {app_row.status}")

    app_row.status = decision
    app_row.decided_by = current_user.id
    app_row.decision_reason = payload.reason
    app_row.decided_at = datetime.now(timezone.utc)

    # Execute consequential action only upon APPROVED
    if app_row.entity_type == "DeliveryOrder":
        dlv = (
            db.query(DeliveryOrder)
            .options(joinedload(DeliveryOrder.items))
            .filter(DeliveryOrder.id == app_row.entity_id)
            .first()
        )
        if dlv:
            if decision == "APPROVED":
                veh = db.query(Vehicle).filter(Vehicle.id == dlv.vehicle_id).first() if dlv.vehicle_id else None
                if not veh or veh.status != "AVAILABLE":
                    db.rollback()
                    raise HTTPException(status_code=409, detail="Assigned vehicle is no longer available")
                if dlv.total_weight_kg > veh.max_cargo_kg:
                    db.rollback()
                    raise HTTPException(status_code=400, detail="Cargo weight exceeds vehicle capacity")

                try:
                    for item in dlv.items:
                        if item.inventory_item_id:
                            reserve_inventory_atomic(
                                db,
                                item.inventory_item_id,
                                item.quantity,
                                dlv.order_number,
                                current_user.id,
                                f"Approved dispatch {dlv.order_number}",
                            )
                except (ValueError, RuntimeError) as exc:
                    db.rollback()
                    raise HTTPException(status_code=409, detail=str(exc))

                dlv.status = "DISPATCHED"
                veh.status = "IN_TRANSIT"
                veh.current_cargo_kg = dlv.total_weight_kg
                veh.current_assignment_id = dlv.id
                if dlv.route_id:
                    rte = db.query(Route).filter(Route.id == dlv.route_id).first()
                    if rte:
                        rte.approved_by = current_user.id
                        if rte.safety_status == "UNVERIFIED":
                            rte.safety_status = "VERIFIED_SAFE"
                if dlv.incident_id:
                    inc = db.query(EmergencyIncident).filter(EmergencyIncident.id == dlv.incident_id).first()
                    if inc:
                        inc.status = "DISPATCHED"
            else:
                dlv.status = "CANCELLED"

    elif app_row.entity_type == "PurchaseOrder":
        po = db.query(PurchaseOrder).filter(PurchaseOrder.id == app_row.entity_id).first()
        if po:
            po.status = "APPROVED" if decision == "APPROVED" else "REJECTED"

    record_audit_log(
        db,
        user=current_user,
        action=f"APPROVAL_{decision}",
        resource_type=app_row.entity_type,
        resource_id=str(app_row.entity_id),
        details={"approval_id": app_row.id, "reason": payload.reason},
        request=request,
    )
    db.commit()
    await ws_manager.broadcast("approval_update", {"approval_id": app_row.id, "status": decision})
    await ws_manager.broadcast("inventory_update", {"approval_id": app_row.id})
    return {"id": app_row.id, "status": app_row.status, "decided_by": current_user.full_name}
