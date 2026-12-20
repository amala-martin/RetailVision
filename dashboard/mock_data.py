"""Deterministic mock data and in-memory state for RetailVision dashboard.

Seeded at module load so initial data is identical on every run, while
mutations (updating stock, logging sales, resolving alerts,
adding expenses, registering RFID tags) persist across pages during a session.
"""

from __future__ import annotations

import hashlib
import random
from datetime import date, datetime, timedelta, timezone
from typing import Any

# Fixed seed for reproducible initial datasets and mock inference sequences
_DATA_SEED = 42
_FRESHNESS_SEED = 202

_freshness_rng = random.Random(_FRESHNESS_SEED)


def _build_initial_state() -> dict[str, Any]:
    """Create the initial seeded mock store."""
    rng = random.Random(_DATA_SEED)
    today = date.today()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 3 fresh produce products with realistic Indian prices (INR)
    products = [
        {
            "id": 1,
            "name": "Tomato",
            "category": "Vegetables",
            "unit": "kg",
            "cost_price": 28.0,
            "base_price": 40.0,
            "lead_time_days": 1,
            "safety_stock": 15,
        },
        {
            "id": 2,
            "name": "Banana",
            "category": "Fruits",
            "unit": "dozen",
            "cost_price": 34.0,
            "base_price": 50.0,
            "lead_time_days": 1,
            "safety_stock": 12,
        },
        {
            "id": 3,
            "name": "Apple",
            "category": "Fruits",
            "unit": "kg",
            "cost_price": 120.0,
            "base_price": 160.0,
            "lead_time_days": 2,
            "safety_stock": 10,
        },
    ]

    # Inventory entries for all 3 products
    inventory = [
        {
            "product_id": 1,
            "name": "Tomato",
            "quantity": 18,
            "reorder_point": 15,
            "last_freshness_score": 64,
            "last_freshness_class": "Near-expiry",
            "nearest_expiry_days": None,
            "updated_at": now_str,
            "source": "load_cell",
        },
        {
            "product_id": 2,
            "name": "Banana",
            "quantity": 9,
            "reorder_point": 12,
            "last_freshness_score": 58,
            "last_freshness_class": "Near-expiry",
            "nearest_expiry_days": None,
            "updated_at": now_str,
            "source": "load_cell",
        },
        {
            "product_id": 3,
            "name": "Apple",
            "quantity": 22,
            "reorder_point": 10,
            "last_freshness_score": 88,
            "last_freshness_class": "Fresh",
            "nearest_expiry_days": None,
            "updated_at": now_str,
            "source": "manual",
        },
    ]

    # 90 days of daily item-level sales with weekday patterns and noise
    # Weekends (Fri=4, Sat=5, Sun=6) have ~25-35% higher demand
    base_daily_qty = {
        1: 24,  # Tomato
        2: 18,  # Banana
        3: 10,  # Apple
    }
    prod_map = {p["id"]: p for p in products}
    sales_records: list[dict[str, Any]] = []
    for days_ago in range(89, -1, -1):
        sale_date = today - timedelta(days=days_ago)
        weekday = sale_date.weekday()
        if weekday in (5, 6):
            day_mult = 1.32
        elif weekday == 4:
            day_mult = 1.15
        elif weekday == 1:
            day_mult = 0.88
        else:
            day_mult = 1.0

        for pid, avg_qty in base_daily_qty.items():
            noise = rng.uniform(0.75, 1.25)
            qty = max(1, int(round(avg_qty * day_mult * noise)))
            # Occasional small discount on near-expiry produce
            disc = 20 if (pid in (1, 2) and rng.random() < 0.15) else 0
            unit_price = round(prod_map[pid]["base_price"] * (1 - disc / 100.0), 2)
            sales_records.append(
                {
                    "date": sale_date.isoformat(),
                    "product_id": pid,
                    "product_name": prod_map[pid]["name"],
                    "qty": qty,
                    "unit_price": unit_price,
                    "discount_pct": disc,
                    "revenue": round(qty * unit_price, 2),
                }
            )

    # 6 months of expenses (rent, wages, other)
    expenses: list[dict[str, Any]] = []
    expense_id = 1
    first_of_this_month = today.replace(day=1)
    months_list: list[str] = []
    cursor = first_of_this_month
    for _ in range(6):
        months_list.append(cursor.strftime("%Y-%m"))
        cursor = (cursor - timedelta(days=1)).replace(day=1)
    months_list.reverse()

    for m_idx, month_str in enumerate(months_list):
        monthly_rows = [
            ("rent", 18000.0),
            ("wages", 24000.0 + (1000.0 if m_idx >= 4 else 0.0)),
            ("other", round(4200.0 + rng.uniform(-400, 700), 0)),
        ]
        for cat, amt in monthly_rows:
            expenses.append(
                {
                    "id": expense_id,
                    "month": month_str,
                    "category": cat,
                    "amount": float(amt),
                }
            )
            expense_id += 1

    # Open alerts covering all 5 types: restock, spoilage, expiry, health, storage
    alerts = [
        {
            "id": 1,
            "type": "restock",
            "product_name": "Banana",
            "message": "Stock dropped to 9 dozen (below reorder point of 12 dozen).",
            "created_at": (today - timedelta(days=0)).strftime("%Y-%m-%d 08:40"),
            "resolved": False,
        },
        {
            "id": 2,
            "type": "spoilage",
            "product_name": "Tomato",
            "message": "Freshness score fell to 64 (Near-expiry). Apply clearance discount.",
            "created_at": (today - timedelta(days=0)).strftime("%Y-%m-%d 09:15"),
            "resolved": False,
        },
        {
            "id": 3,
            "type": "expiry",
            "product_name": "Banana",
            "message": "Bananas received 6 days ago are past their usual shelf life — check and clear.",
            "created_at": (today - timedelta(days=1)).strftime("%Y-%m-%d 17:30"),
            "resolved": False,
        },
        {
            "id": 4,
            "type": "health",
            "product_name": "Store Overall",
            "message": "Perishable wastage rose above 6% this week; monitor produce markdowns.",
            "created_at": (today - timedelta(days=1)).strftime("%Y-%m-%d 19:00"),
            "resolved": False,
        },
        {
            "id": 5,
            "type": "storage",
            "product_name": "Tomato",
            "message": "Produce crate temperature rose to 16.5°C (recommended 10–13°C).",
            "created_at": (today - timedelta(days=2)).strftime("%Y-%m-%d 14:20"),
            "resolved": False,
        },
    ]

    # Unregistered RFID tags waiting to be linked to products
    rfid_unregistered = [
        {"uid": "E2-00-41-9A-88-12", "first_seen": (today - timedelta(days=0)).strftime("%Y-%m-%d 09:05")},
        {"uid": "E2-00-41-9A-88-47", "first_seen": (today - timedelta(days=1)).strftime("%Y-%m-%d 16:45")},
    ]

    # Business health monthly history aligned with the 6 expense months
    history_labels = ["Healthy", "Healthy", "Healthy", "At risk", "Healthy", "At risk"]
    health_history = [
        {"month": m, "label": lbl} for m, lbl in zip(months_list, history_labels)
    ]

    return {
        "products": products,
        "inventory": inventory,
        "sales": sales_records,
        "expenses": expenses,
        "next_expense_id": expense_id,
        "alerts": alerts,
        "rfid_unregistered": rfid_unregistered,
        "health_history": health_history,
        "pricing_overrides": {},  # product_id -> {recommended_price, discount_pct, reason}
    }


_STATE: dict[str, Any] = _build_initial_state()


def reset_mock_state() -> None:
    """Reset in-memory mock data back to its seeded initial state."""
    global _STATE, _freshness_rng
    _STATE = _build_initial_state()
    _freshness_rng = random.Random(_FRESHNESS_SEED)
    _freshness_history.clear()


def _get_product(product_id: int) -> dict[str, Any]:
    for p in _STATE["products"]:
        if p["id"] == int(product_id):
            return p
    raise ValueError(f"Unknown product_id: {product_id}")


def mock_get_products() -> list[dict[str, Any]]:
    return [dict(p) for p in _STATE["products"]]


def mock_get_inventory() -> list[dict[str, Any]]:
    return [dict(item) for item in _STATE["inventory"]]


def mock_update_inventory(product_id: int, quantity: int) -> dict[str, Any]:
    for item in _STATE["inventory"]:
        if item["product_id"] == int(product_id):
            item["quantity"] = max(0, int(quantity))
            item["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            item["source"] = "manual"
            return dict(item)
    raise ValueError(f"Product {product_id} not found in inventory")


# Demo freshness checks (same JSON shape as POST /api/v1/freshness/analyze). In-memory only.
_DEMO_MODEL_PRODUCTS = ("Banana", "Bitter melon", "Cucumber", "Eggplant", "Orange", "Papaya", "Pineapple", "Tomato")
_freshness_history: list[dict[str, Any]] = []


def _demo_score_band(score: float) -> str:
    # Same bands as freshness/scoring.py (kept in sync by hand; demo only).
    for lower, label in ((90, "Very high"), (75, "High"), (50, "Moderate"), (25, "Low")):
        if score >= lower:
            return label
    return "Very poor"


def mock_predict_freshness(product_id: int | None, image_bytes: bytes = b"") -> dict[str, Any]:
    """DEMO ONLY: random result in the real API's response structure. Not a model prediction.

    Does not update mock inventory or pricing: price recommendations are a later phase.
    """
    prod = _get_product(product_id) if product_id is not None else None
    weights = [_freshness_rng.random() + 0.05 for _ in range(3)]
    top = _freshness_rng.randrange(3)
    weights[top] += 1.5
    total = sum(weights)
    p_fresh, p_mild = round(weights[0] / total, 4), round(weights[1] / total, 4)
    p_rotten = round(1.0 - p_fresh - p_mild, 4)
    probs = {"Fresh": p_fresh, "Mild": p_mild, "Rotten": p_rotten}
    condition = max(probs, key=probs.get)
    score = round(100 * p_fresh + 50 * p_mild, 1)

    record = {
        "id": len(_freshness_history) + 1,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "product_id": prod["id"] if prod else None,
        "product_name": prod["name"] if prod else None,
        "condition": condition,
        "display_condition": {"Fresh": "Fresh", "Mild": "Semi-Fresh", "Rotten": "Rotten"}[condition],
        "confidence": probs[condition],
        "probabilities": probs,
        "freshness_score": score,
        "score_band": _demo_score_band(score),
        "score_method": "heuristic_expected_class_anchor_v1",
        "model_version": "demo-mock",
        "suggested_product": _freshness_rng.choice(_DEMO_MODEL_PRODUCTS),
        "product_confidence": round(_freshness_rng.uniform(0.3, 0.99), 4),
        "image_sha256": hashlib.sha256(image_bytes).hexdigest(),
        "image_size_bytes": len(image_bytes) or 1,
        "limitations": [
            "DEMO MODE: this result is randomly generated. It is not a model prediction and is not saved to the database.",
        ],
    }
    _freshness_history.insert(0, record)
    return dict(record)


def mock_get_freshness_history(limit: int = 20) -> list[dict[str, Any]]:
    """DEMO ONLY: checks made in this dashboard process, newest first."""
    return [dict(r) for r in _freshness_history[: int(limit)]]


def mock_get_pricing(product_id: int) -> dict[str, Any]:
    prod = _get_product(product_id)
    if int(product_id) in _STATE["pricing_overrides"]:
        return dict(_STATE["pricing_overrides"][int(product_id)])

    base = prod["base_price"]
    # Derive recommendation from current inventory freshness or nearest expiry
    inv = next((i for i in _STATE["inventory"] if i["product_id"] == int(product_id)), None)
    if inv:
        f_class = inv.get("last_freshness_class") or "Fresh"
        if f_class == "Near-expiry":
            disc = 25
            reason = "Produce is near-expiry; 25% discount recommended to prevent spoilage."
        elif f_class == "Spoiled":
            disc = 60
            reason = "Produce quality is spoiled; withdraw from shelf or heavily mark down."
        else:
            disc = 0
            reason = "Freshness is optimal; no markdown needed."
    else:
        disc = 0
        reason = "Standard pricing applies."

    return {
        "base_price": base,
        "recommended_price": round(base * (1 - disc / 100.0), 2),
        "discount_pct": disc,
        "reason": reason,
    }


def mock_record_sale(
    product_id: int,
    qty: int,
    unit_price: float,
    discount_pct: float = 0.0,
    sale_date: str | None = None,
) -> dict[str, Any]:
    prod = _get_product(product_id)
    dt = sale_date or date.today().isoformat()
    effective_price = round(float(unit_price) * (1 - float(discount_pct) / 100.0), 2)
    record = {
        "date": dt,
        "product_id": int(product_id),
        "product_name": prod["name"],
        "qty": int(qty),
        "unit_price": effective_price,
        "discount_pct": float(discount_pct),
        "revenue": round(int(qty) * effective_price, 2),
    }
    _STATE["sales"].append(record)

    # Deduct sold units from inventory (clamped at 0)
    for inv in _STATE["inventory"]:
        if inv["product_id"] == int(product_id):
            inv["quantity"] = max(0, int(inv["quantity"]) - int(qty))
            inv["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            break
    return record


def mock_get_sales_analytics(date_from: str | None = None, date_to: str | None = None) -> dict[str, Any]:
    today = date.today()
    start = date_from or (today - timedelta(days=29)).isoformat()
    end = date_to or today.isoformat()

    filtered = [s for s in _STATE["sales"] if start <= s["date"] <= end]

    daily_totals: dict[str, float] = {}
    product_totals: dict[str, dict[str, Any]] = {}
    for s in filtered:
        d = s["date"]
        daily_totals[d] = round(daily_totals.get(d, 0.0) + s["revenue"], 2)
        name = s["product_name"]
        if name not in product_totals:
            product_totals[name] = {"name": name, "revenue": 0.0, "qty": 0}
        product_totals[name]["revenue"] = round(product_totals[name]["revenue"] + s["revenue"], 2)
        product_totals[name]["qty"] += int(s["qty"])

    daily_revenue = [{"date": d, "revenue": daily_totals[d]} for d in sorted(daily_totals)]
    ranked_desc = sorted(product_totals.values(), key=lambda x: x["revenue"], reverse=True)
    ranked_asc = sorted(product_totals.values(), key=lambda x: x["revenue"])

    return {
        "daily_revenue": daily_revenue,
        "top_products": ranked_desc[:5],
        "slow_products": ranked_asc[:5],
        "wastage_pct": 4.8,
    }


def mock_get_forecast(product_id: int, days: int = 7) -> dict[str, Any]:
    _get_product(product_id)
    today = date.today()
    # Aggregate last 21 days of actual sales for this product
    start_hist = (today - timedelta(days=20)).isoformat()
    by_date: dict[str, int] = {}
    for s in _STATE["sales"]:
        if s["product_id"] == int(product_id) and s["date"] >= start_hist:
            by_date[s["date"]] = by_date.get(s["date"], 0) + int(s["qty"])

    history = []
    for offset in range(20, -1, -1):
        d_str = (today - timedelta(days=offset)).isoformat()
        history.append({"date": d_str, "qty": by_date.get(d_str, 0)})

    recent_qtys = [h["qty"] for h in history[-7:]] or [10]
    ma_7 = sum(recent_qtys) / len(recent_qtys)

    forecast = []
    baseline = []
    for step in range(1, int(days) + 1):
        f_date = today + timedelta(days=step)
        weekday = f_date.weekday()
        day_factor = 1.24 if weekday in (5, 6) else (1.10 if weekday == 4 else 0.96)
        xgb_qty = round(ma_7 * day_factor, 1)
        base_qty = round(ma_7, 1)
        forecast.append({"date": f_date.isoformat(), "qty": xgb_qty})
        baseline.append({"date": f_date.isoformat(), "qty": base_qty})

    return {
        "history": history,
        "forecast": forecast,
        "baseline": baseline,
        "mae_xgb": 2.4,
        "mae_baseline": 4.1,
    }


def mock_get_reorder() -> list[dict[str, Any]]:
    return [
        {
            "product_id": row["product_id"],
            "name": row["name"],
            "quantity": row["quantity"],
            "reorder_point": row["reorder_point"],
        }
        for row in _STATE["inventory"]
        if row["quantity"] <= row["reorder_point"]
    ]


def mock_get_expenses() -> list[dict[str, Any]]:
    return [dict(e) for e in _STATE["expenses"]]


def mock_add_expense(month: str, category: str, amount: float) -> dict[str, Any]:
    item = {
        "id": _STATE["next_expense_id"],
        "month": month,
        "category": category,
        "amount": float(amount),
    }
    _STATE["next_expense_id"] += 1
    _STATE["expenses"].append(item)
    return dict(item)


def mock_get_business_health() -> dict[str, Any]:
    # Compute live context so open alerts / low stock lightly influence the health view
    open_alerts = sum(1 for a in _STATE["alerts"] if not a["resolved"])
    low_stock_count = len(mock_get_reorder())
    if open_alerts >= 5 or low_stock_count >= 3:
        label = "At risk"
        prob = 0.72
    elif open_alerts <= 1 and low_stock_count == 0:
        label = "Healthy"
        prob = 0.86
    else:
        label = "At risk"
        prob = 0.65

    top_factors = [
        {"feature": "Perishable Wastage Rate", "impact": -0.24},
        {"feature": "Near-Expiry Stock Ratio", "impact": -0.18},
        {"feature": "Weekday Gross Margin", "impact": 0.29},
        {"feature": "Expense-to-Revenue Ratio", "impact": -0.12},
        {"feature": "Inventory Turnover Speed", "impact": 0.19},
    ]

    return {
        "label": label,
        "probability": prob,
        "top_factors": top_factors,
        "history": list(_STATE["health_history"]),
    }


def mock_get_alerts() -> list[dict[str, Any]]:
    return [dict(a) for a in _STATE["alerts"]]


def mock_resolve_alert(alert_id: int) -> dict[str, Any]:
    for a in _STATE["alerts"]:
        if a["id"] == int(alert_id):
            a["resolved"] = True
            return dict(a)
    raise ValueError(f"Alert {alert_id} not found")


def mock_get_unregistered_rfid() -> list[dict[str, Any]]:
    return [dict(tag) for tag in _STATE["rfid_unregistered"]]


def mock_register_rfid(uid: str, product_id: int) -> dict[str, Any]:
    prod = _get_product(product_id)
    _STATE["rfid_unregistered"] = [t for t in _STATE["rfid_unregistered"] if t["uid"] != uid]
    return {"uid": uid, "product_id": int(product_id), "product_name": prod["name"], "status": "registered"}