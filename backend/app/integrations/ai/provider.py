from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, Optional
import httpx
from app.core.config import get_settings

settings = get_settings()


class AIProviderStatus:
    last_success_at: Optional[str] = None
    last_error: Optional[str] = None
    provider: str = settings.AI_PROVIDER


ai_status = AIProviderStatus()


class BaseAIProvider(ABC):
    @abstractmethod
    async def summarize_decision(self, role: str, context: Dict[str, Any]) -> Dict[str, Any]:
        pass


class DeterministicAIProvider(BaseAIProvider):
    """Rule-based explainable reasoning engine used when no external LLM key is configured."""

    async def summarize_decision(self, role: str, context: Dict[str, Any]) -> Dict[str, Any]:
        ai_status.last_success_at = datetime.now(timezone.utc).isoformat()
        ai_status.provider = "deterministic"
        return {
            "provider": "deterministic",
            "is_llm": False,
            "explanation": context.get("default_explanation", f"{role} completed structured analysis."),
            "recommendations": context.get("default_recommendations", []),
        }


class GeminiAIProvider(BaseAIProvider):
    async def summarize_decision(self, role: str, context: Dict[str, Any]) -> Dict[str, Any]:
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent"
        prompt = (
            f"You are {role} in ResQSwarm AI emergency logistics. "
            f"Given this verified operational JSON context, provide a concise 2-sentence operational explanation "
            f"without inventing any numbers or facts:\n{context}"
        )
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                url,
                params={"key": settings.GEMINI_API_KEY},
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            resp.raise_for_status()
            data = resp.json()
        text = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
            .strip()
        )
        ai_status.last_success_at = datetime.now(timezone.utc).isoformat()
        ai_status.last_error = None
        ai_status.provider = "gemini"
        return {
            "provider": "gemini",
            "is_llm": True,
            "explanation": text or context.get("default_explanation", ""),
            "recommendations": context.get("default_recommendations", []),
        }


class OpenAIAIProvider(BaseAIProvider):
    async def summarize_decision(self, role: str, context: Dict[str, Any]) -> Dict[str, Any]:
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        url = "https://api.openai.com/v1/chat/completions"
        prompt = (
            f"You are {role} in ResQSwarm AI emergency logistics. "
            f"Summarize this verified operational state in 2 concise sentences without inventing facts:\n{context}"
        )
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                json={
                    "model": settings.OPENAI_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.1,
                    "max_tokens": 180,
                },
            )
            resp.raise_for_status()
            data = resp.json()
        text = data["choices"][0]["message"]["content"].strip()
        ai_status.last_success_at = datetime.now(timezone.utc).isoformat()
        ai_status.last_error = None
        ai_status.provider = "openai"
        return {
            "provider": "openai",
            "is_llm": True,
            "explanation": text or context.get("default_explanation", ""),
            "recommendations": context.get("default_recommendations", []),
        }


def get_ai_provider() -> BaseAIProvider:
    p = settings.AI_PROVIDER.lower()
    if p == "gemini" and settings.GEMINI_API_KEY:
        return GeminiAIProvider()
    if p == "openai" and settings.OPENAI_API_KEY:
        return OpenAIAIProvider()
    return DeterministicAIProvider()


async def explain_with_ai_or_fallback(role: str, context: Dict[str, Any]) -> Dict[str, Any]:
    provider = get_ai_provider()
    try:
        return await provider.summarize_decision(role, context)
    except Exception as exc:
        ai_status.last_error = str(exc)
        return await DeterministicAIProvider().summarize_decision(role, context)
