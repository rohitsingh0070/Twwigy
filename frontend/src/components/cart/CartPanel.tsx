import React from "react";
import type { CartResponse, OrderPreviewResponse } from "../../types/api";
import { getDishImage } from "../../utils/dishImages";

interface CartPanelProps {
  cart: CartResponse | null;
  preview: OrderPreviewResponse | null;
  busy: boolean;
  deliveryAddress?: string | null;
  onUpdateQty: (itemId: string, qty: number) => void;
  onRemove: (itemId: string) => void;
  onPreview: () => void;
  onConfirmOrder: (highValueConfirmed: boolean) => void;
  onDismissPreview: () => void;
  onAddMoreItems?: () => void;
}

export const CartPanel: React.FC<CartPanelProps> = ({
  cart,
  preview,
  busy,
  deliveryAddress,
  onUpdateQty,
  onRemove,
  onPreview,
  onConfirmOrder,
  onDismissPreview,
  onAddMoreItems,
}) => {
  const items = cart?.items ?? [];
  const totalQty = items.reduce((acc, i) => acc + i.quantity, 0);

  return (
    <div className="panel-box cart-panel-modern">
      <div className="cp-header">
        <h3>
          <span>Cart ({totalQty})</span>
        </h3>
        {cart?.restaurant_name && (
          <span className="meta-text" style={{ fontWeight: 600 }}>
            {cart.restaurant_name}
          </span>
        )}
      </div>

      {/* Domino's-style Deliver ETA & Address strip */}
      <div className="cp-deliver-strip">
        <div className="cp-eta-col">
          <span className="cp-deliver-label">DELIVER</span>
          <span className="cp-deliver-eta">
            {cart?.estimated_eta_minutes ? `${cart.estimated_eta_minutes} Mins` : "~30 Mins"}
          </span>
        </div>
        <span className="cp-strip-divider" />
        <div className="cp-addr-col">
          <span className="cp-addr-text">
            {deliveryAddress || "Bengaluru Central"}
          </span>
        </div>
      </div>

      {items.length === 0 ? (
        <div className="meta-text" style={{ padding: "8px 0" }}>
          Your cart is empty. Add multiple dishes from any restaurant or ask Genie!
        </div>
      ) : (
        <>
          <div className="cp-items-list">
            {items.map((item) => (
              <div key={item.id} className="cp-item-row">
                <img
                  className="cp-item-thumb"
                  src={getDishImage(item.dish_name)}
                  alt={item.dish_name}
                  loading="lazy"
                />

                <div className="cp-item-info">
                  <div className="cp-item-title">
                    <span className={`veg-dot ${item.veg_type === "nonveg" ? "nonveg" : ""}`} />
                    <span className="cp-item-name">{item.dish_name}</span>
                  </div>
                  <div className="meta-text" style={{ fontSize: 11 }}>
                    {item.veg_type}
                    {item.jain_friendly ? " · Jain" : ""}
                    {item.allergens.length > 0 ? ` · ${item.allergens.join(", ")}` : ""}
                  </div>
                </div>

                <div className="cp-item-right">
                  <div className="cp-stepper">
                    <button
                      type="button"
                      className="cp-step-btn"
                      disabled={busy}
                      aria-label="Decrease quantity"
                      onClick={() =>
                        item.quantity > 1
                          ? onUpdateQty(item.id, item.quantity - 1)
                          : onRemove(item.id)
                      }
                    >
                      −
                    </button>
                    <span className="cp-step-qty tabular">{item.quantity}</span>
                    <button
                      type="button"
                      className="cp-step-btn"
                      disabled={busy}
                      aria-label="Increase quantity"
                      onClick={() => onUpdateQty(item.id, item.quantity + 1)}
                    >
                      +
                    </button>
                  </div>
                  <span className="cp-item-price tabular">₹{item.line_total.toFixed(0)}</span>
                </div>
              </div>
            ))}

            {onAddMoreItems && (
              <button type="button" className="cp-add-more" onClick={onAddMoreItems}>
                + Add more items
              </button>
            )}
          </div>

          <div className="totals">
            <div className="totals-row">
              <span>Item Total</span>
              <span className="tabular">₹{cart!.subtotal.toFixed(2)}</span>
            </div>
            <div className="totals-row">
              <span>Delivery Fee</span>
              <span className="tabular">₹{cart!.delivery_fee.toFixed(2)}</span>
            </div>
            <div className="totals-row">
              <span>Taxes (5%)</span>
              <span className="tabular">₹{cart!.taxes.toFixed(2)}</span>
            </div>
            <div className="totals-row grand">
              <span>TO PAY</span>
              <span className="tabular">₹{cart!.total.toFixed(2)}</span>
            </div>
          </div>

          {!preview ? (
            <button className="btn-primary" disabled={busy} onClick={onPreview}>
              {busy ? "Validating…" : "Order Place →"}
            </button>
          ) : (
            <div className={`approval-box ${preview.requires_high_value_approval ? "high-value" : ""}`}>
              <div style={{ fontWeight: 700, fontSize: 13 }}>
                {preview.requires_high_value_approval
                  ? "⚠️ High-Value Order (>₹2,000)"
                  : "✓ Ready for Explicit Approval"}
              </div>
              <div className="meta-text" style={{ color: "var(--text)" }}>
                {preview.approval_message}
              </div>
              <div className="approval-actions">
                <button
                  className="btn-success"
                  disabled={busy}
                  onClick={() => onConfirmOrder(preview.requires_high_value_approval)}
                >
                  {preview.requires_high_value_approval
                    ? "Confirm High-Value Order"
                    : "Yes, Place Order"}
                </button>
                <button className="btn-outline" disabled={busy} onClick={onDismissPreview}>
                  Edit Cart
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};
