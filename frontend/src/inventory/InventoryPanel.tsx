import React, { useState } from "react";
import { ArrowLeftRight, Plus, Trash2 } from "lucide-react";
import { apiRequest } from "../services/api";
import { InventoryItem, LanguageCode, Warehouse } from "../types";
import { translate } from "../i18n/translations";

interface Props {
  language: LanguageCode;
  warehouses: Warehouse[];
  inventory: InventoryItem[];
  transactions: any[];
  onRefresh: () => Promise<void>;
}

export const InventoryPanel: React.FC<Props> = ({
  language,
  warehouses,
  inventory,
  transactions,
  onRefresh,
}) => {
  const t = (k: string) => translate(language, k);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    warehouse_id: warehouses[0]?.id || 1,
    item_name: "Drinking Water",
    category: "WATER",
    unit: "litres",
    quantity_available: 500,
    min_threshold: 200,
    unit_weight_kg: 1.0,
    expiry_date: "",
  });
  const [transfer, setTransfer] = useState({
    source_warehouse_id: warehouses[0]?.id || 1,
    target_warehouse_id: warehouses[1]?.id || 2,
    item_name: "Drinking Water",
    quantity: 100,
  });

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/inventory", {
        method: "POST",
        body: JSON.stringify({
          ...form,
          warehouse_id: Number(form.warehouse_id || warehouses[0]?.id),
          expiry_date: form.expiry_date || null,
        }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleEditDelta = async (item: InventoryItem, delta: number) => {
    setError(null);
    try {
      await apiRequest(`/api/inventory/${item.id}`, {
        method: "PATCH",
        body: JSON.stringify({ quantity_available: Math.max(0, item.quantity_available + delta) }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleReserve = async (item: InventoryItem) => {
    setError(null);
    try {
      await apiRequest(`/api/inventory/${item.id}/reserve`, {
        method: "POST",
        body: JSON.stringify({ quantity: 50, reference_id: `MANUAL-RES-${Date.now()}` }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleDelete = async (id: number) => {
    setError(null);
    try {
      await apiRequest(`/api/inventory/${id}`, { method: "DELETE" });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleTransfer = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/inventory/transfer", {
        method: "POST",
        body: JSON.stringify({
          ...transfer,
          source_warehouse_id: Number(transfer.source_warehouse_id),
          target_warehouse_id: Number(transfer.target_warehouse_id),
          quantity: Number(transfer.quantity),
        }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}

      <div className="grid-2">
        <form className="card" onSubmit={handleAdd}>
          <div className="card-title"><Plus size={15} /> {t("addStock")}</div>
          <div className="form-grid">
            <select
              className="select"
              value={form.warehouse_id || warehouses[0]?.id || ""}
              onChange={(e) => setForm({ ...form, warehouse_id: Number(e.target.value) })}
            >
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>{w.code} — {w.name}</option>
              ))}
            </select>
            <input className="input" placeholder="Item Name" value={form.item_name} onChange={(e) => setForm({ ...form, item_name: e.target.value })} required />
            <input className="input" placeholder="Category" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} required />
            <input className="input" placeholder="Unit" value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} required />
            <input className="input" type="number" min="0" step="1" placeholder="Qty" value={form.quantity_available} onChange={(e) => setForm({ ...form, quantity_available: Number(e.target.value) })} required />
            <input className="input" type="number" min="0" step="1" placeholder="Min Threshold" value={form.min_threshold} onChange={(e) => setForm({ ...form, min_threshold: Number(e.target.value) })} required />
            <input className="input" type="date" value={form.expiry_date} onChange={(e) => setForm({ ...form, expiry_date: e.target.value })} />
          </div>
          <button className="btn btn-primary" type="submit">{t("addStock")}</button>
        </form>

        <form className="card" onSubmit={handleTransfer}>
          <div className="card-title"><ArrowLeftRight size={15} /> {t("transferStock")}</div>
          <div className="form-grid">
            <select className="select" value={transfer.source_warehouse_id} onChange={(e) => setTransfer({ ...transfer, source_warehouse_id: Number(e.target.value) })}>
              {warehouses.map((w) => <option key={w.id} value={w.id}>From: {w.code}</option>)}
            </select>
            <select className="select" value={transfer.target_warehouse_id} onChange={(e) => setTransfer({ ...transfer, target_warehouse_id: Number(e.target.value) })}>
              {warehouses.map((w) => <option key={w.id} value={w.id}>To: {w.code}</option>)}
            </select>
            <input className="input" placeholder="Item Name" value={transfer.item_name} onChange={(e) => setTransfer({ ...transfer, item_name: e.target.value })} required />
            <input className="input" type="number" min="1" value={transfer.quantity} onChange={(e) => setTransfer({ ...transfer, quantity: Number(e.target.value) })} required />
          </div>
          <button className="btn btn-primary" type="submit">{t("transferStock")}</button>
        </form>
      </div>

      <div className="card">
        <div className="card-title">{t("nav_inventory")} ({inventory.length} SKUs)</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Warehouse</th>
                <th>Item</th>
                <th>Available</th>
                <th>Reserved</th>
                <th>Threshold</th>
                <th>Expiry</th>
                <th>Alerts</th>
                <th>{t("actions")}</th>
              </tr>
            </thead>
            <tbody>
              {inventory.map((it) => (
                <tr key={it.id}>
                  <td><strong>{it.warehouse_code}</strong><div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{it.warehouse_name}</div></td>
                  <td><strong>{it.item_name}</strong><div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{it.category} · {it.unit_weight_kg} kg/{it.unit}</div></td>
                  <td className="mono"><strong>{it.quantity_available}</strong> {it.unit}</td>
                  <td className="mono">{it.quantity_reserved} {it.unit}</td>
                  <td className="mono">{it.min_threshold}</td>
                  <td>{it.expiry_date || "N/A"}</td>
                  <td>
                    {it.is_expired && <span className="badge badge-danger">EXPIRED</span>}
                    {it.is_low_stock && <span className="badge badge-warning">LOW (+{it.recommended_restock})</span>}
                    {!it.is_low_stock && !it.is_expired && <span className="badge badge-ok">OK</span>}
                  </td>
                  <td>
                    <div style={{ display: "flex", gap: 4 }}>
                      <button className="btn btn-sm" onClick={() => handleEditDelta(it, 100)}>+100</button>
                      <button className="btn btn-sm" onClick={() => handleEditDelta(it, -50)}>-50</button>
                      <button className="btn btn-sm" onClick={() => handleReserve(it)}>Reserve 50</button>
                      <button className="btn btn-danger btn-sm" onClick={() => handleDelete(it.id)} aria-label="Delete stock"><Trash2 size={12} /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-title">Stock Transaction Ledger</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Type</th><th>Qty</th><th>Balance After</th><th>Ref</th><th>Notes</th><th>Time</th></tr>
            </thead>
            <tbody>
              {transactions.slice(0, 15).map((tx) => (
                <tr key={tx.id}>
                  <td><span className="badge badge-info">{tx.transaction_type}</span></td>
                  <td className="mono">{tx.quantity}</td>
                  <td className="mono">{tx.balance_after}</td>
                  <td className="mono">{tx.reference_id}</td>
                  <td style={{ fontSize: 12 }}>{tx.notes}</td>
                  <td style={{ fontSize: 11, color: "var(--text-secondary)" }}>{tx.created_at ? new Date(tx.created_at).toLocaleString() : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
