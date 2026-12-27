import React from "react";
import type { OrderResponse } from "../../types/api";

const STEPS = [
  { key: "PLACED", label: "Order Placed" },
  { key: "ACCEPTED", label: "Accepted" },
  { key: "PREPARING", label: "Preparing" },
  { key: "OUT_FOR_DELIVERY", label: "Out for Delivery" },
  { key: "DELIVERED", label: "Delivered" },
];

interface OrderTrackerProps {
  order: OrderResponse | null;
  onCancel?: (orderId: string) => void;
}

export const OrderTracker: React.FC<OrderTrackerProps> = ({ order, onCancel }) => {
  if (!order) {
    return (
      <div className="panel-box">
        <h3>Track Your Order</h3>
        <div className="meta-text">No active order yet. Place an order to track it live.</div>
      </div>
    );
  }

  const isCancelled = order.status === "CANCELLED";
  const currentIdx = STEPS.findIndex((s) => s.key === order.status);
  const canCancel = order.status === "PLACED" || order.status === "ACCEPTED";

  return (
    <div className="panel-box">
      <h3>
        <span>Track Your Order</span>
        <span className="badge badge-jain" style={isCancelled ? { background: "var(--danger-bg)", color: "var(--danger)" } : undefined}>
          {order.status}
        </span>
      </h3>
      <div className="meta-text">
        ID: <code>{order.id.slice(0, 8)}…</code> • ₹{order.total.toFixed(2)}
      </div>

      <div className="timeline">
        {STEPS.map((step, idx) => {
          const done = !isCancelled && idx <= currentIdx;
          const hist = order.status_history.find((h) => h.status === step.key);
          return (
            <div key={step.key} className={`timeline-step ${done ? "done" : ""}`}>
              <span className="timeline-dot" />
              <span>
                {step.label}
                {hist && (
                  <span className="meta-text" style={{ marginLeft: 6 }}>
                    {new Date(hist.changed_at).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                )}
              </span>
            </div>
          );
        })}
        {isCancelled && (
          <div className="timeline-step cancelled">
            <span className="timeline-dot" />
            <span>Cancelled{order.cancel_reason ? ` — ${order.cancel_reason}` : ""}</span>
          </div>
        )}
      </div>

      {canCancel && onCancel && (
        <button className="btn-danger-outline" onClick={() => onCancel(order.id)}>
          Cancel Order
        </button>
      )}
    </div>
  );
};
