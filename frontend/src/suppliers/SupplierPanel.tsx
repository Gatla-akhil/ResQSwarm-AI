import React, { useState } from "react";
import { CheckCircle2, Plus, XCircle } from "lucide-react";
import { apiRequest } from "../services/api";
import { LanguageCode, Supplier } from "../types";
import { translate } from "../i18n/translations";

interface Props {
  language: LanguageCode;
  suppliers: Supplier[];
  purchaseOrders: any[];
  onRefresh: () => Promise<void>;
}

export const SupplierPanel: React.FC<Props> = ({
  language,
  suppliers,
  purchaseOrders,
  onRefresh,
}) => {
  const t = (k: string) => translate(language, k);
  const [error, setError] = useState<string | null>(null);
  const [supForm, setSupForm] = useState({
    name: "",
    latitude: 17.42,
    longitude: 78.48,
    address: "",
    contact_email: "",
    contact_phone: "",
    lead_time_hours: 4,
  });
  const [prodForm, setProdForm] = useState({
    supplier_id: suppliers[0]?.id || 1,
    item_name: "Drinking Water",
    category: "WATER",
    unit: "litres",
    available_quantity: 1000,
    unit_price: 15,
    lead_time_hours: 3,
  });

  const handleAddProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const sid = Number(prodForm.supplier_id || suppliers[0]?.id);
    if (!sid) return;
    try {
      await apiRequest(`/api/suppliers/${sid}/products`, {
        method: "POST",
        body: JSON.stringify(prodForm),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/suppliers", { method: "POST", body: JSON.stringify(supForm) });
      setSupForm({ ...supForm, name: "", address: "", contact_email: "", contact_phone: "" });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleCreatePO = async (supplierId: number, itemName: string, unitPrice: number) => {
    setError(null);
    try {
      await apiRequest("/api/suppliers/purchase-orders", {
        method: "POST",
        body: JSON.stringify({
          supplier_id: supplierId,
          idempotency_key: `ui-po-${supplierId}-${itemName}-${Date.now()}`,
          items: [{ item_name: itemName, quantity: 200, unit: "units", unit_price: unitPrice }],
        }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleConfirmPO = async (poId: number, action: "CONFIRM" | "REJECT") => {
    setError(null);
    try {
      await apiRequest(`/api/suppliers/purchase-orders/${poId}/confirm`, {
        method: "POST",
        body: JSON.stringify({ action, notes: `Supplier ${action.toLowerCase()}ed via portal` }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}

      <form className="card" onSubmit={handleRegister}>
        <div className="card-title"><Plus size={15} /> {t("registerSupplier")}</div>
        <div className="form-grid">
          <input className="input" placeholder="Supplier Name" value={supForm.name} onChange={(e) => setSupForm({ ...supForm, name: e.target.value })} required />
          <input className="input" type="number" step="0.0001" placeholder="Latitude" value={supForm.latitude} onChange={(e) => setSupForm({ ...supForm, latitude: Number(e.target.value) })} required />
          <input className="input" type="number" step="0.0001" placeholder="Longitude" value={supForm.longitude} onChange={(e) => setSupForm({ ...supForm, longitude: Number(e.target.value) })} required />
          <input className="input" placeholder="Contact Email" value={supForm.contact_email} onChange={(e) => setSupForm({ ...supForm, contact_email: e.target.value })} />
          <input className="input" placeholder="Phone" value={supForm.contact_phone} onChange={(e) => setSupForm({ ...supForm, contact_phone: e.target.value })} />
          <input className="input" type="number" min="1" placeholder="Lead Time (hrs)" value={supForm.lead_time_hours} onChange={(e) => setSupForm({ ...supForm, lead_time_hours: Number(e.target.value) })} />
        </div>
        <button className="btn btn-primary" type="submit">{t("registerSupplier")}</button>
      </form>

      <form className="card" onSubmit={handleAddProduct}>
        <div className="card-title"><Plus size={15} /> Add Product to Supplier Catalogue</div>
        <div className="form-grid">
          <select className="select" value={prodForm.supplier_id || suppliers[0]?.id || ""} onChange={(e) => setProdForm({ ...prodForm, supplier_id: Number(e.target.value) })}>
            {suppliers.map((s) => <option key={s.id} value={s.id}>{s.code} — {s.name}</option>)}
          </select>
          <input className="input" placeholder="Item Name" value={prodForm.item_name} onChange={(e) => setProdForm({ ...prodForm, item_name: e.target.value })} required />
          <input className="input" placeholder="Category" value={prodForm.category} onChange={(e) => setProdForm({ ...prodForm, category: e.target.value })} required />
          <input className="input" placeholder="Unit" value={prodForm.unit} onChange={(e) => setProdForm({ ...prodForm, unit: e.target.value })} required />
          <input className="input" type="number" min="1" placeholder="Available Qty" value={prodForm.available_quantity} onChange={(e) => setProdForm({ ...prodForm, available_quantity: Number(e.target.value) })} required />
          <input className="input" type="number" min="1" step="0.5" placeholder="Unit Price (INR)" value={prodForm.unit_price} onChange={(e) => setProdForm({ ...prodForm, unit_price: Number(e.target.value) })} required />
        </div>
        <button className="btn btn-primary" type="submit">Add Product</button>
      </form>

      <div className="card">
        <div className="card-title">Regional Supplier Directory & Product Catalogue</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Supplier</th><th>Status</th><th>Lead Time</th><th>Products & Unit Prices</th></tr>
            </thead>
            <tbody>
              {suppliers.map((s) => (
                <tr key={s.id}>
                  <td>
                    <strong>{s.name}</strong> <span className="mono" style={{ fontSize: 11 }}>({s.code})</span>
                    <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{s.address} · {s.contact_email}</div>
                  </td>
                  <td><span className={`badge ${s.status === "ACTIVE" ? "badge-ok" : "badge-warning"}`}>{s.status}</span></td>
                  <td className="mono">{s.lead_time_hours}h</td>
                  <td>
                    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                      {s.products.map((p) => (
                        <div key={p.id} style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12 }}>
                          <span><strong>{p.item_name}</strong>: {p.available_quantity} {p.unit} @ {p.currency} {p.unit_price}</span>
                          <button className="btn btn-sm" onClick={() => handleCreatePO(s.id, p.item_name, p.unit_price)}>
                            Request PO (200)
                          </button>
                        </div>
                      ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-title">Purchase Orders & Supplier Portal Confirmations</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>PO #</th><th>Supplier</th><th>Total Cost</th><th>Status</th><th>{t("actions")}</th></tr>
            </thead>
            <tbody>
              {purchaseOrders.length === 0 && <tr><td colSpan={5} style={{ color: "var(--text-secondary)" }}>{t("noData")}</td></tr>}
              {purchaseOrders.map((po) => (
                <tr key={po.id}>
                  <td className="mono"><strong>{po.po_number}</strong></td>
                  <td>{po.supplier_name}</td>
                  <td className="mono">{po.currency} {po.total_cost}</td>
                  <td>
                    <span className={`badge ${po.status === "CONFIRMED" || po.status === "APPROVED" ? "badge-ok" : po.status === "REJECTED" ? "badge-danger" : "badge-warning"}`}>
                      {po.status}
                    </span>
                  </td>
                  <td>
                    {(po.status === "APPROVED" || po.status === "PENDING_APPROVAL") && (
                      <div style={{ display: "flex", gap: 6 }}>
                        {po.status === "APPROVED" && (
                          <button className="btn btn-success btn-sm" onClick={() => handleConfirmPO(po.id, "CONFIRM")}>
                            <CheckCircle2 size={12} /> Confirm
                          </button>
                        )}
                        <button className="btn btn-danger btn-sm" onClick={() => handleConfirmPO(po.id, "REJECT")}>
                          <XCircle size={12} /> Reject
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
