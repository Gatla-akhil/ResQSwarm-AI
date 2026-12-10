from typing import Any, Dict, Optional
import httpx

_GEOCODE_CACHE: Dict[str, Dict[str, Any]] = {}


async def reverse_geocode(latitude: float, longitude: float) -> Dict[str, Any]:
    cache_key = f"{latitude:.3f},{longitude:.3f}"
    if cache_key in _GEOCODE_CACHE:
        return _GEOCODE_CACHE[cache_key]

    url = "https://nominatim.openstreetmap.org/reverse"
    params = {"lat": latitude, "lon": longitude, "format": "json"}
    headers = {"User-Agent": "ResQSwarmAI/1.0"}

    for _ in range(2):
        try:
            async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
                resp = await client.get(url, params=params, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            result = {
                "display_name": data.get("display_name", f"{latitude:.4f}, {longitude:.4f}"),
                "address": data.get("address", {}),
                "provider": "OPENSTREETMAP_NOMINATIM",
            }
            _GEOCODE_CACHE[cache_key] = result
            return result
        except Exception:
            pass

    return {
        "display_name": f"{latitude:.4f}, {longitude:.4f}",
        "address": {},
        "provider": "COORDINATE_FALLBACK",
    }
