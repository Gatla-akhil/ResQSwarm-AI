from datetime import datetime, timezone
import uuid
from typing import Optional
from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session
from app.agents.base import execute_agent_step
from app.agents.communication_agent import run_communication_agent
from app.agents.fleet_agent import run_fleet_agent
from app.agents.inventory_agent import run_inventory_agent
from app.agents.monitoring_agent import run_monitoring_agent
from app.agents.orchestrator_agent import run_orchestrator_agent
from app.agents.route_agent import run_route_agent
from app.agents.supplier_agent import run_supplier_agent
from app.core.config import get_settings
from app.models.models import AgentExecution, EmergencyIncident
from app.schemas.agents import EmergencySwarmState
from app.services.websocket_manager import ws_manager

settings = get_settings()


def build_emergency_graph(db: Session):
    """
    Constructs the LangGraph multi-agent workflow sharing EmergencySwarmState across all 7 agents.
    """
    async def node_monitoring(state: EmergencySwarmState) -> EmergencySwarmState:
        out = await execute_agent_step(
            db=db, state=state, agent_name="EmergencyMonitoringAgent", step_order=1,
            fn=lambda: run_monitoring_agent(db, state),
        )
        p = out.payload
        return {
            **state,
            "severity": p["severity"],
            "verification_status": p["verification_status"],
            "weather_report": p["weather"],
            "affected_areas": p["affected_areas"],
            "required_resources": p.get("required_resources", []),
            "history": state.get("history", []) + [{"agent": out.agent_name, "summary": out.summary}],
        }

    async def node_inventory(state: EmergencySwarmState) -> EmergencySwarmState:
        out = await execute_agent_step(
            db=db, state=state, agent_name="InventoryManagementAgent", step_order=2,
            fn=lambda: run_inventory_agent(db, state),
        )
        return {
            **state,
            "inventory_report": out.payload,
            "history": state.get("history", []) + [{"agent": out.agent_name, "summary": out.summary}],
        }

    async def node_supplier(state: EmergencySwarmState) -> EmergencySwarmState:
        out = await execute_agent_step(
            db=db, state=state, agent_name="SupplierCoordinationAgent", step_order=3,
            fn=lambda: run_supplier_agent(db, state),
        )
        return {
            **state,
            "supplier_report": out.payload,
            "history": state.get("history", []) + [{"agent": out.agent_name, "summary": out.summary}],
        }

    async def node_fleet(state: EmergencySwarmState) -> EmergencySwarmState:
        out = await execute_agent_step(
            db=db, state=state, agent_name="FleetManagementAgent", step_order=4,
            fn=lambda: run_fleet_agent(db, state),
        )
        return {
            **state,
            "fleet_report": out.payload,
            "history": state.get("history", []) + [{"agent": out.agent_name, "summary": out.summary}],
        }

    async def node_route(state: EmergencySwarmState) -> EmergencySwarmState:
        out = await execute_agent_step(
            db=db, state=state, agent_name="RouteOptimisationAgent", step_order=5,
            fn=lambda: run_route_agent(db, state),
        )
        return {
            **state,
            "route_report": out.payload,
            "history": state.get("history", []) + [{"agent": out.agent_name, "summary": out.summary}],
        }

    async def node_orchestrator(state: EmergencySwarmState) -> EmergencySwarmState:
        out = await execute_agent_step(
            db=db, state=state, agent_name="LogisticsOrchestratorAgent", step_order=6,
            fn=lambda: run_orchestrator_agent(db, state),
        )
        return {
            **state,
            "allocation_plan": out.payload.get("allocation", {}),
            "proposed_orders": {
                "proposed_deliveries": out.payload.get("proposed_deliveries", []),
                "proposed_purchase_orders": out.payload.get("proposed_purchase_orders", []),
                "pending_approvals": out.payload.get("pending_approvals", []),
            },
            "status": "PENDING_APPROVAL",
            "history": state.get("history", []) + [{"agent": out.agent_name, "summary": out.summary}],
        }

    async def node_communication(state: EmergencySwarmState) -> EmergencySwarmState:
        out = await execute_agent_step(
            db=db, state=state, agent_name="ReliefCommunicationAgent", step_order=7,
            fn=lambda: run_communication_agent(db, state),
        )
        return {
            **state,
            "communication_report": out.payload,
            "completed": True,
            "history": state.get("history", []) + [{"agent": out.agent_name, "summary": out.summary}],
        }

    graph = StateGraph(EmergencySwarmState)
    graph.add_node("monitoring", node_monitoring)
    graph.add_node("inventory", node_inventory)
    graph.add_node("supplier", node_supplier)
    graph.add_node("fleet", node_fleet)
    graph.add_node("route", node_route)
    graph.add_node("orchestrator", node_orchestrator)
    graph.add_node("communication", node_communication)

    graph.set_entry_point("monitoring")
    graph.add_edge("monitoring", "inventory")
    graph.add_edge("inventory", "supplier")
    graph.add_edge("supplier", "fleet")
    graph.add_edge("fleet", "route")
    graph.add_edge("route", "orchestrator")
    graph.add_edge("orchestrator", "communication")
    graph.add_edge("communication", END)

    return graph.compile()


async def run_emergency_swarm(
    db: Session,
    incident_id: int,
    simulate_failure_agent: Optional[str] = None,
) -> dict:
    incident = db.query(EmergencyIncident).filter(EmergencyIncident.id == incident_id).first()
    if not incident:
        raise ValueError(f"Incident {incident_id} not found")

    execution_id = f"EXEC-{uuid.uuid4().hex[:10].upper()}"
    exec_row = AgentExecution(
        execution_id=execution_id,
        incident_id=incident.id,
        orchestrator_status="RUNNING",
        shared_state={},
        total_steps=0,
    )
    db.add(exec_row)
    db.commit()

    initial_state: EmergencySwarmState = {
        "execution_id": execution_id,
        "incident_id": incident.id,
        "incident_code": incident.incident_code,
        "severity": incident.severity,
        "disaster_type": incident.disaster_type,
        "location": {"latitude": incident.latitude, "longitude": incident.longitude},
        "affected_population": incident.affected_population,
        "verification_status": incident.verification_status,
        "status": incident.status,
        "step_count": 0,
        "max_steps": settings.AGENT_MAX_STEPS,
        "simulate_failure_agent": simulate_failure_agent,
        "history": [],
        "errors": [],
        "completed": False,
    }

    compiled = build_emergency_graph(db)
    try:
        final_state = await compiled.ainvoke(initial_state)
        exec_row.orchestrator_status = "AWAITING_APPROVAL"
        exec_row.shared_state = {
            "incident_id": final_state.get("incident_id"),
            "incident_code": final_state.get("incident_code"),
            "severity": final_state.get("severity"),
            "location": final_state.get("location"),
            "affected_population": final_state.get("affected_population"),
            "status": final_state.get("status"),
            "history": final_state.get("history", []),
            "proposed_orders": final_state.get("proposed_orders", {}),
        }
        exec_row.completed_at = datetime.now(timezone.utc)
        db.commit()

        await ws_manager.broadcast(
            "workflow_completed",
            {
                "execution_id": execution_id,
                "incident_id": incident.id,
                "status": exec_row.orchestrator_status,
                "proposed_orders": final_state.get("proposed_orders", {}),
            },
        )
        return {
            "execution_id": execution_id,
            "status": exec_row.orchestrator_status,
            "shared_state": exec_row.shared_state,
            "proposed_orders": final_state.get("proposed_orders", {}),
            "allocation_plan": final_state.get("allocation_plan", {}),
            "route_report": final_state.get("route_report", {}),
            "communication_report": final_state.get("communication_report", {}),
        }
    except Exception as exc:
        exec_row.orchestrator_status = "FAILED"
        exec_row.error_message = str(exc)
        exec_row.completed_at = datetime.now(timezone.utc)
        db.commit()
        await ws_manager.broadcast(
            "workflow_failed",
            {"execution_id": execution_id, "incident_id": incident.id, "error": str(exc)},
        )
        raise
