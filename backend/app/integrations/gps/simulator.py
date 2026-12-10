from abc import ABC, abstractmethod
from datetime import datetime, timezone
import math
from typing import Dict, List, Optional
from sqlalchemy.orm import Session
from app.database.session import haversine_km
from app.models.models import DeliveryOrder, GPSLocation, Route, Vehicle


class GPSProvider(ABC):
    @abstractmethod
    def step_vehicles(self, db: Session) -> List[Dict]:
        pass


class SimulatedGPSProvider(GPSProvider):
    """
    Moves active/dispatched vehicles incrementally along their assigned route polyline.
    Always explicitly tags every GPS coordinate with source='SIMULATED'.
    """

    def step_vehicles(self, db: Session, step_fraction: float = 0.25) -> List[Dict]:
        updates: List[Dict] = []
        active_deliveries = (
            db.query(DeliveryOrder)
            .filter(DeliveryOrder.status.in_(["DISPATCHED", "IN_TRANSIT"]))
            .all()
        )
        for delivery in active_deliveries:
            if not delivery.vehicle_id:
                continue
            vehicle = db.query(Vehicle).filter(Vehicle.id == delivery.vehicle_id).first()
            if not vehicle:
                continue

            route = db.query(Route).filter(Route.id == delivery.route_id).first() if delivery.route_id else None
            coords = []
            if route and route.polyline_geojson:
                coords = route.polyline_geojson.get("coordinates") or []

            if len(coords) >= 2:
                # Find closest point index on route and advance
                best_idx = 0
                best_dist = float("inf")
                for idx, (lng, lat) in enumerate(coords):
                    d = haversine_km(vehicle.current_lat, vehicle.current_lng, lat, lng)
                    if d < best_dist:
                        best_dist = d
                        best_idx = idx

                advance = max(1, int(len(coords) * step_fraction))
                next_idx = min(len(coords) - 1, best_idx + advance)
                new_lng, new_lat = coords[next_idx]
                dest_lng, dest_lat = coords[-1]
                remaining_km = haversine_km(new_lat, new_lng, dest_lat, dest_lng)
            else:
                # Fallback if no route attached
                continue

            heading = _bearing(vehicle.current_lat, vehicle.current_lng, new_lat, new_lng)
            vehicle.current_lat = round(float(new_lat), 6)
            vehicle.current_lng = round(float(new_lng), 6)
            vehicle.gps_source = "SIMULATED"
            vehicle.fuel_level_pct = max(5.0, round(vehicle.fuel_level_pct - 0.8, 1))
            vehicle.eta_minutes = max(0, int((remaining_km / 35.0) * 60))

            if remaining_km <= 0.35 or next_idx >= len(coords) - 1:
                delivery.status = "DELIVERED"
                delivery.actual_arrival = datetime.now(timezone.utc)
                vehicle.status = "AVAILABLE"
                vehicle.current_cargo_kg = 0.0
                vehicle.current_assignment_id = None
                vehicle.eta_minutes = 0
            else:
                delivery.status = "IN_TRANSIT"
                vehicle.status = "IN_TRANSIT"

            gps_row = GPSLocation(
                vehicle_id=vehicle.id,
                latitude=vehicle.current_lat,
                longitude=vehicle.current_lng,
                speed_kmh=0.0 if delivery.status == "DELIVERED" else 38.5,
                heading=heading,
                source="SIMULATED",
            )
            db.add(gps_row)
            updates.append({
                "vehicle_id": vehicle.id,
                "vehicle_code": vehicle.vehicle_code,
                "latitude": vehicle.current_lat,
                "longitude": vehicle.current_lng,
                "status": vehicle.status,
                "delivery_id": delivery.id,
                "delivery_status": delivery.status,
                "eta_minutes": vehicle.eta_minutes,
                "fuel_level_pct": vehicle.fuel_level_pct,
                "gps_source": "SIMULATED",
                "is_simulated": True,
            })

        db.commit()
        return updates


class LiveWebhookGPSProvider(GPSProvider):
    """Ingests live GPS coordinates pushed from external vehicle telematics hardware."""

    def ingest(
        self,
        db: Session,
        vehicle_id: int,
        latitude: float,
        longitude: float,
        speed_kmh: float = 0.0,
        heading: float = 0.0,
    ) -> Optional[Vehicle]:
        if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
            raise ValueError(f"Invalid GPS coordinates: ({latitude}, {longitude})")
        vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
        if not vehicle:
            return None
        vehicle.current_lat = latitude
        vehicle.current_lng = longitude
        vehicle.gps_source = "LIVE_TELEMATICS"
        db.add(GPSLocation(
            vehicle_id=vehicle.id,
            latitude=latitude,
            longitude=longitude,
            speed_kmh=speed_kmh,
            heading=heading,
            source="LIVE_TELEMATICS",
        ))
        db.commit()
        db.refresh(vehicle)
        return vehicle

    def step_vehicles(self, db: Session) -> List[Dict]:
        return []


def _bearing(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    y = math.sin(dl) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dl)
    return round((math.degrees(math.atan2(y, x)) + 360.0) % 360.0, 1)
