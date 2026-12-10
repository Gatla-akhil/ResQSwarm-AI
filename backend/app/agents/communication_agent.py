from typing import Any, Dict, List
from sqlalchemy.orm import Session
from app.integrations.ai.provider import explain_with_ai_or_fallback
from app.models.models import EmergencyIncident, Notification, ReliefCentre
from app.schemas.agents import AgentDecisionOutput, AgentToolResult, EmergencySwarmState
from app.services.translation_service import (
    SUPPORTED_LANGUAGES,
    build_canonical_relief_message,
    render_canonical_message_in_language,
)


async def run_communication_agent(db: Session, state: EmergencySwarmState) -> AgentDecisionOutput:
    incident = db.query(EmergencyIncident).filter(EmergencyIncident.id == state["incident_id"]).first()
    if not incident:
        raise ValueError(f"Incident {state['incident_id']} not found")

    relief_centres = db.query(ReliefCentre).all()
    deliveries = state.get("proposed_orders", {}).get("proposed_deliveries", [])

    notifications_created: List[Dict[str, Any]] = []
    for rc in relief_centres[:5]:
        rc_items = []
        for d in deliveries:
            if d.get("relief_centre_name") == rc.name:
                rc_items = d.get("items", [])
                break
        if not rc_items:
            rc_items = incident.required_resources[:3]

        canonical = build_canonical_relief_message(
            incident_code=incident.incident_code,
            title=incident.title,
            severity=incident.severity,
            location_name=rc.name,
            latitude=rc.latitude,
            longitude=rc.longitude,
            supplies=rc_items,
        )

        # Render in target relief centre language + all 8 supported languages
        translations = {}
        for lang_code in SUPPORTED_LANGUAGES:
            translations[lang_code] = render_canonical_message_in_language(canonical, lang_code)

        target_lang = rc.preferred_language if rc.preferred_language in SUPPORTED_LANGUAGES else "en"
        notif = Notification(
            incident_id=incident.id,
            relief_centre_id=rc.id,
            recipient_role="RELIEF_CENTRE",
            channel="DASHBOARD",
            canonical_message=canonical,
            translations=translations,
            source_language="en",
            target_language=target_lang,
            status="SENT",
        )
        db.add(notif)
        db.flush()
        notifications_created.append({
            "notification_id": notif.id,
            "relief_centre": rc.name,
            "target_language": target_lang,
            "languages_generated": list(translations.keys()),
        })

    db.commit()

    default_exp = (
        f"Relief Communication Agent generated {len(notifications_created)} structured multilingual "
        f"emergency bulletin(s) across all {len(SUPPORTED_LANGUAGES)} supported languages while preserving exact quantities and helplines."
    )
    ai_summary = await explain_with_ai_or_fallback(
        "Relief Communication Agent",
        {"notifications_count": len(notifications_created), "languages": list(SUPPORTED_LANGUAGES.keys()), "default_explanation": default_exp},
    )

    return AgentDecisionOutput(
        agent_name="ReliefCommunicationAgent",
        status="COMPLETED",
        incident_id=state["incident_id"],
        summary=f"Issued {len(notifications_created)} multilingual relief bulletins (8 languages)",
        decision_explanation=ai_summary["explanation"],
        tool_results=[
            AgentToolResult(
                tool_name="generate_multilingual_bulletins",
                success=True,
                summary=f"Translated canonical messages into {len(SUPPORTED_LANGUAGES)} languages",
                data={"notifications": notifications_created},
            )
        ],
        payload={"notifications": notifications_created},
    )
