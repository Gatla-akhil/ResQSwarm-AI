from datetime import datetime, timezone
from typing import Any, Dict, Optional
import httpx
from app.core.config import get_settings

settings = get_settings()


class WeatherIntegrationState:
    last_success_at: Optional[str] = None
    last_error: Optional[str] = None
    status: str = "NOT_CHECKED"


weather_status = WeatherIntegrationState()


async def fetch_open_meteo_weather(
    latitude: float,
    longitude: float,
    simulated_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Fetch real weather and forecast data from Open-Meteo.
    Never silently replaces live API failures with fake data:
    - In live mode, returns explicit error & unavailable status while preserving existing data.
    - In demo mode, returns explicitly labelled simulated weather if API is unreachable or override is active.
    """
    if simulated_override and settings.is_demo_mode:
        return {
            "provider": "SIMULATED_WEATHER",
            "is_simulated": True,
            "verified": False,
            "latitude": latitude,
            "longitude": longitude,
            "temperature_c": simulated_override.get("temperature_c", 27.0),
            "rainfall_mm_hr": simulated_override.get("rainfall_mm_hr", 45.0),
            "wind_kmh": simulated_override.get("wind_kmh", 40.0),
            "weather_code": simulated_override.get("weather_code", 95),
            "alerts": simulated_override.get("alerts", []),
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "api_status": "SIMULATION_OVERRIDE",
        }

    url = f"{settings.OPEN_METEO_BASE_URL.rstrip('/')}/forecast"
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,precipitation,rain,wind_speed_10m,weather_code",
        "hourly": "precipitation,wind_speed_10m",
        "forecast_days": 1,
        "timezone": "UTC",
    }

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()

        current = data.get("current", {})
        hourly = data.get("hourly", {})
        fetched_at = datetime.now(timezone.utc).isoformat()
        weather_status.last_success_at = fetched_at
        weather_status.last_error = None
        weather_status.status = "CONNECTED"

        alerts = []
        rain_val = float(current.get("rain") or current.get("precipitation") or 0.0)
        wind_val = float(current.get("wind_speed_10m") or 0.0)
        if rain_val >= 30.0:
            alerts.append({"type": "HEAVY_RAIN_THRESHOLD", "value": rain_val, "unit": "mm/h"})
        if wind_val >= 60.0:
            alerts.append({"type": "HIGH_WIND_THRESHOLD", "value": wind_val, "unit": "km/h"})

        return {
            "provider": "OPEN_METEO",
            "is_simulated": False,
            "verified": True,
            "latitude": latitude,
            "longitude": longitude,
            "temperature_c": float(current.get("temperature_2m") or 0.0),
            "rainfall_mm_hr": rain_val,
            "wind_kmh": wind_val,
            "weather_code": int(current.get("weather_code") or 0),
            "hourly_precipitation": (hourly.get("precipitation") or [])[:12],
            "alerts": alerts,
            "fetched_at": fetched_at,
            "api_status": "CONNECTED",
        }
    except Exception as exc:
        weather_status.last_error = str(exc)
        weather_status.status = "UNAVAILABLE"
        if settings.is_demo_mode:
            return {
                "provider": "SIMULATED_FALLBACK",
                "is_simulated": True,
                "verified": False,
                "latitude": latitude,
                "longitude": longitude,
                "temperature_c": 26.5,
                "rainfall_mm_hr": 38.0,
                "wind_kmh": 34.0,
                "weather_code": 65,
                "alerts": [{"type": "SIMULATED_MONSOON_ALERT", "note": f"Open-Meteo unavailable: {exc}"}],
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "api_status": "DEMO_FALLBACK",
                "warning": f"Live Open-Meteo API unreachable ({exc}). Showing explicitly labelled demo weather.",
            }
        return {
            "provider": "OPEN_METEO",
            "is_simulated": False,
            "verified": False,
            "latitude": latitude,
            "longitude": longitude,
            "api_status": "UNAVAILABLE",
            "error": str(exc),
            "last_success_at": weather_status.last_success_at,
        }
