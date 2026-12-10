import asyncio
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.models.models import AgentExecution, AgentTask
from app.schemas.agents import AgentDecisionOutput, EmergencySwarmState
from app.services.websocket_manager import ws_manager

settings = get_settings()


async def execute_agent_step(
    *,
    db: Session,
    state: EmergencySwarmState,
    agent_name: str,
    step_order: int,
    fn: Callable[[], Awaitable[AgentDecisionOutput]],
) -> AgentDecisionOutput:
    """
    Executes an agent node with:
    - Step-count guard (prevents infinite loops)
    - Timeout enforcement
    - Retry logic (up to AGENT_MAX_RETRIES)
    - Strict Pydantic output schema validation
    - Persistent AgentTask logging
    - Real-time WebSocket activity broadcast
    """
    execution_id = state["execution_id"]
    step_count = int(state.get("step_count", 0)) + 1
    max_steps = int(state.get("max_steps", settings.AGENT_MAX_STEPS))
    if step_count > max_steps:
        raise RuntimeError(f"Agent execution exceeded max steps ({max_steps})")
    state["step_count"] = step_count

    task = AgentTask(
        execution_id=execution_id,
        agent_name=agent_name,
        step_order=step_order,
        status="RUNNING",
        input_payload={
            "incident_id": state["incident_id"],
            "incident_code": state.get("incident_code"),
            "severity": state.get("severity"),
        },
        started_at=datetime.now(timezone.utc),
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    await ws_manager.broadcast(
        "agent_event",
        {
            "execution_id": execution_id,
            "incident_id": state["incident_id"],
            "agent_name": agent_name,
            "status": "RUNNING",
            "step_order": step_order,
        },
    )

    last_err = None
    for attempt in range(settings.AGENT_MAX_RETRIES + 1):
        try:
            if state.get("simulate_failure_agent") == agent_name:
                raise RuntimeError(f"Simulated fault injected for {agent_name}")

            raw_output = await asyncio.wait_for(fn(), timeout=settings.AGENT_TIMEOUT_SECONDS)
            validated = AgentDecisionOutput.model_validate(raw_output)

            task.status = validated.status
            task.output_payload = validated.payload
            task.decision_explanation = validated.decision_explanation
            task.tool_results = [t.model_dump() for t in validated.tool_results]
            task.retry_count = attempt
            task.completed_at = datetime.now(timezone.utc)

            exec_row = db.query(AgentExecution).filter(AgentExecution.execution_id == execution_id).first()
            if exec_row:
                exec_row.total_steps = step_count
            db.commit()

            await ws_manager.broadcast(
                "agent_event",
                {
                    "execution_id": execution_id,
                    "incident_id": state["incident_id"],
                    "agent_name": agent_name,
                    "status": validated.status,
                    "step_order": step_order,
                    "summary": validated.summary,
                    "explanation": validated.decision_explanation,
                },
            )
            return validated
        except Exception as exc:
            last_err = exc
            task.retry_count = attempt
            if attempt < settings.AGENT_MAX_RETRIES:
                await asyncio.sleep(0.15)

    task.status = "FAILED"
    task.error_message = str(last_err)
    task.completed_at = datetime.now(timezone.utc)
    db.commit()

    await ws_manager.broadcast(
        "agent_event",
        {
            "execution_id": execution_id,
            "incident_id": state["incident_id"],
            "agent_name": agent_name,
            "status": "FAILED",
            "step_order": step_order,
            "error": str(last_err),
        },
    )
    raise RuntimeError(f"{agent_name} failed after {settings.AGENT_MAX_RETRIES + 1} attempts: {last_err}")
