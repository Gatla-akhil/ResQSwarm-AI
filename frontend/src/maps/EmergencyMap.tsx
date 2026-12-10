import React, { useEffect, useRef } from "react";
import L from "leaflet";
import {
  DeliveryOrder,
  Incident,
  ReliefCentre,
  RoadRestriction,
  Supplier,
  Vehicle,
  Warehouse,
} from "../types";

interface Props {
  incidents: Incident[];
  warehouses: Warehouse[];
  suppliers: Supplier[];
  vehicles: Vehicle[];
  reliefCentres: ReliefCentre[];
  restrictions: RoadRestriction[];
  deliveries: DeliveryOrder[];
  height?: number;
}

export const EmergencyMap: React.FC<Props> = ({
  incidents,
  warehouses,
  suppliers,
  vehicles,
  reliefCentres,
  restrictions,
  deliveries,
  height = 540,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const center: [number, number] = incidents[0]
      ? [incidents[0].latitude, incidents[0].longitude]
      : [17.385, 78.4867];
    const map = L.map(containerRef.current).setView(center, 11);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(map);
    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerGroupRef.current = group;

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();
    const bounds: L.LatLngExpression[] = [];

    // 1. Road Restrictions & Flooded Zones
    restrictions.forEach((r) => {
      if (!r.is_active) return;
      const color =
        r.restriction_type === "RELIEF_CORRIDOR"
          ? "#22c55e"
          : r.restriction_type === "FLOODED_ROAD"
          ? "#ef4444"
          : "#f59e0b";
      L.circle([r.center_lat, r.center_lng], {
        radius: r.radius_km * 1000,
        color,
        fillColor: color,
        fillOpacity: 0.22,
        weight: 2,
        dashArray: r.restriction_type === "RELIEF_CORRIDOR" ? "6,4" : undefined,
      })
        .bindPopup(
          `<strong>${r.name}</strong><br/>Type: ${r.restriction_type}<br/>Severity: ${r.severity}<br/>${r.notes || ""}`
        )
        .addTo(group);
      bounds.push([r.center_lat, r.center_lng]);
    });

    // 2. Incidents & Affected Areas
    incidents.forEach((inc) => {
      L.circleMarker([inc.latitude, inc.longitude], {
        radius: 11,
        color: "#dc2626",
        fillColor: "#ef4444",
        fillOpacity: 0.85,
        weight: 2,
      })
        .bindPopup(
          `<strong>INCIDENT: ${inc.incident_code}</strong><br/>${inc.title}<br/>Severity: ${inc.severity} | Source: ${inc.verification_status}<br/>Affected Pop: ${inc.affected_population}`
        )
        .addTo(group);
      bounds.push([inc.latitude, inc.longitude]);

      inc.affected_areas?.forEach((area) => {
        L.circle([area.latitude, area.longitude], {
          radius: area.radius_km * 1000,
          color: "#fb923c",
          fillColor: "#fb923c",
          fillOpacity: 0.14,
          weight: 1.5,
        })
          .bindPopup(
            `<strong>Affected Zone: ${area.name}</strong><br/>Pop: ${area.affected_population}<br/>Priority: ${area.priority}<br/>Access: ${area.accessibility_status}`
          )
          .addTo(group);
      });
    });

    // 3. Warehouses
    warehouses.forEach((w) => {
      L.circleMarker([w.latitude, w.longitude], {
        radius: 9,
        color: "#0284c7",
        fillColor: "#38bdf8",
        fillOpacity: 0.9,
        weight: 2,
      })
        .bindPopup(`<strong>Warehouse: ${w.name}</strong> (${w.code})<br/>Status: ${w.status}<br/>Mgr: ${w.manager_name || ""}`)
        .addTo(group);
      bounds.push([w.latitude, w.longitude]);
    });

    // 4. Suppliers
    suppliers.forEach((s) => {
      L.circleMarker([s.latitude, s.longitude], {
        radius: 7,
        color: "#7c3aed",
        fillColor: "#a78bfa",
        fillOpacity: 0.9,
        weight: 2,
      })
        .bindPopup(`<strong>Supplier: ${s.name}</strong><br/>Status: ${s.status}<br/>Lead Time: ${s.lead_time_hours}h`)
        .addTo(group);
    });

    // 5. Relief Centres
    reliefCentres.forEach((rc) => {
      L.circleMarker([rc.latitude, rc.longitude], {
        radius: 8,
        color: "#15803d",
        fillColor: "#4ade80",
        fillOpacity: 0.9,
        weight: 2,
      })
        .bindPopup(
          `<strong>Relief Centre: ${rc.name}</strong><br/>Occupancy: ${rc.current_occupancy}/${rc.capacity}<br/>Lang: ${rc.preferred_language.toUpperCase()}`
        )
        .addTo(group);
      bounds.push([rc.latitude, rc.longitude]);
    });

    // 6. Vehicles
    vehicles.forEach((v) => {
      L.circleMarker([v.current_lat, v.current_lng], {
        radius: 7,
        color: "#eab308",
        fillColor: "#fde047",
        fillOpacity: 0.95,
        weight: 2,
      })
        .bindPopup(
          `<strong>Vehicle: ${v.vehicle_code} (${v.vehicle_type})</strong><br/>Status: ${v.status}<br/>Cargo: ${v.current_cargo_kg}/${v.max_cargo_kg} kg<br/>GPS: ${v.gps_source}${v.is_simulated_gps ? " (SIMULATED)" : ""}`
        )
        .addTo(group);
    });

    // 7. Delivery Routes
    deliveries.forEach((d) => {
      const coords = d.route?.polyline_geojson?.coordinates;
      if (!coords || coords.length < 2) return;
      const latlngs: L.LatLngExpression[] = coords.map(([lng, lat]) => [lat, lng]);
      const safety = d.route?.safety_status || "UNVERIFIED";
      const routeColor =
        safety === "VERIFIED_SAFE" || safety === "RESTRICTED_AVOIDED"
          ? "#22c55e"
          : safety === "BLOCKED"
          ? "#ef4444"
          : "#f59e0b";
      L.polyline(latlngs, { color: routeColor, weight: 4, opacity: 0.85 })
        .bindPopup(
          `<strong>Order ${d.order_number}</strong><br/>Status: ${d.status}<br/>Route Safety: ${safety}<br/>Distance: ${d.route?.distance_km} km (${d.route?.duration_minutes} min)`
        )
        .addTo(group);
    });

    if (bounds.length > 0) {
      map.fitBounds(L.latLngBounds(bounds), { padding: [30, 30], maxZoom: 12 });
    }
  }, [incidents, warehouses, suppliers, vehicles, reliefCentres, restrictions, deliveries]);

  return (
    <div>
      <div
        ref={containerRef}
        style={{ height, width: "100%", borderRadius: 10, border: "1px solid var(--border)", zIndex: 1 }}
      />
      <div style={{ display: "flex", flexWrap: "wrap", gap: 14, marginTop: 10, fontSize: 12 }}>
        <span><span style={{ color: "#ef4444" }}>●</span> Incident / Flooded Zone</span>
        <span><span style={{ color: "#fb923c" }}>●</span> Affected Area</span>
        <span><span style={{ color: "#38bdf8" }}>●</span> Warehouse</span>
        <span><span style={{ color: "#a78bfa" }}>●</span> Supplier</span>
        <span><span style={{ color: "#4ade80" }}>●</span> Relief Centre / Safe Route</span>
        <span><span style={{ color: "#fde047" }}>●</span> Fleet Vehicle (GPS)</span>
        <span><span style={{ color: "#f59e0b" }}>━</span> Unverified Route (Requires Approval)</span>
      </div>
    </div>
  );
};
