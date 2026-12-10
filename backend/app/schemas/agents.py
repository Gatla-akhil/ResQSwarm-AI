from typing import Any, Dict, List, Optional, TypedDict
from pydantic import BaseModel, Field


class ResourceRequirement(BaseModel):
    item: str
    quantity: float = Field(gt=0)
    unit: str
    priority: str = "HIGH"


class AgentToolResult(BaseModel):
    tool_name: str
    success: bool
    summary: str
    data: Dict[str, Any] = Field(default_factory=dict)


class AgentDecisionOutput(BaseModel):
    agent_name: str
    status: str  # COMPLETED | FAILED | SKIPPED
    incident_id: int
    summary: str
    decision_explanation: str
    tool_results: List[AgentToolResult] = Field(default_factory=list)
    payload: Dict[str, Any] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)


class EmergencySwarmState(TypedDict, total=False):
    execution_id: str
    incident_id: int
    incident_code: str
    severity: str
    disaster_type: str
    location: Dict[str, float]
    affected_population: int
    verification_status: str
    status: str
    step_count: int
    max_steps: int
    simulate_failure_agent: Optional[str]
    required_resources: List[Dict[str, Any]]
    affected_areas: List[Dict[str, Any]]
    weather_report: Dict[str, Any]
    inventory_report: Dict[str, Any]
    allocation_plan: Dict[str, Any]
    supplier_report: Dict[str, Any]
    fleet_report: Dict[str, Any]
    route_report: Dict[str, Any]
    proposed_orders: Dict[str, Any]
    communication_report: Dict[str, Any]
    errors: List[Dict[str, Any]]
    history: List[Dict[str, Any]]
    completed: bool
