"""
RetailVision - dynamic pricing based on the freshness score.

Main rule (freshness score -> discount):
    score >= 80  ->  0% off
    60 - 79      -> 10% off
    40 - 59      -> 25% off
    20 - 39      -> 40% off
    below 20     -> remove from sale
Optional: +10% more when stock cover is above 3 days (set use_stock_cover=False to price on freshness alone).
Floor: the price never drops below cost price.
"""
import os
from pathlib import Path

# (minimum score, discount %) checked from the top down
DISCOUNT_BANDS = [(80, 0), (60, 10), (40, 25), (20, 40)]
REMOVE_BELOW = 20
OVERSTOCK_DAYS = 3
OVERSTOCK_EXTRA = 10


def freshness_discount(score: float):
    """Discount % for a freshness score, or None if the item must be removed from sale."""
    if score < REMOVE_BELOW:
        return None
    for min_score, discount in DISCOUNT_BANDS:
        if score >= min_score:
            return discount
    return None


def recommend_price(score: float, base_price: float, cost_price: float,
                    stock_cover_days: float | None = None, use_stock_cover: bool = True) -> dict:
    """
    Returns a dict:
      action            'sell' or 'remove'
      discount_pct      final discount after the cost floor
      recommended_price price to charge (None when removed)
      reason            one-line explanation for the dashboard
    """
    score = float(score)
    discount = freshness_discount(score)

    if discount is None:
        return {"action": "remove", "freshness_score": round(score, 1), "discount_pct": None,
                "recommended_price": None,
                "reason": f"Score {int(score)} is below {REMOVE_BELOW} -> remove from sale"}

    reason = f"Score {int(score)}"
    if use_stock_cover and stock_cover_days is not None:
        reason += f", {stock_cover_days:.1f} days of stock"
        if stock_cover_days > OVERSTOCK_DAYS:
            discount += OVERSTOCK_EXTRA
    reason += f" -> {discount}% off"

    price = round(base_price * (1 - discount / 100), 2)
    if price < cost_price:                       # cost floor
        price = float(cost_price)
        discount = round(100 * (1 - price / base_price), 1)
        reason += " (floored at cost)"

    return {"action": "sell", "freshness_score": round(score, 1), "discount_pct": discount,
            "recommended_price": price, "reason": reason}


# ----------------------------------------------------------------- database helpers
def get_engine():
    from dotenv import load_dotenv
    from sqlalchemy import create_engine
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    return create_engine(os.getenv("DB_URL"))


def price_for_product(engine, product_id: int, score: float, use_stock_cover: bool = True) -> dict:
    """Looks up the product's prices and stock in MySQL, then applies recommend_price."""
    from sqlalchemy import text
    with engine.connect() as con:
        prod = con.execute(text("SELECT name, base_price, cost_price FROM products WHERE id = :id"),
                           {"id": product_id}).mappings().first()
        if prod is None:
            raise ValueError(f"No product with id {product_id}")
        stock = con.execute(text(
            "SELECT quantity FROM inventory WHERE product_id = :id ORDER BY date DESC LIMIT 1"),
            {"id": product_id}).scalar() or 0
        # forecast daily demand = average units sold per day over the last 7 days of sales data
        avg = con.execute(text("""
            SELECT SUM(qty) / 7 FROM sales
            WHERE product_id = :id
              AND sold_at >= (SELECT DATE_SUB(MAX(sold_at), INTERVAL 7 DAY) FROM sales WHERE product_id = :id)
        """), {"id": product_id}).scalar()
    avg = float(avg or 0) or 0.5
    cover = float(stock) / avg

    result = recommend_price(score, float(prod["base_price"]), float(prod["cost_price"]),
                             stock_cover_days=cover, use_stock_cover=use_stock_cover)
    result.update({"product_id": product_id, "product": prod["name"],
                   "base_price": float(prod["base_price"]), "stock_on_hand": int(stock),
                   "days_of_stock_cover": round(cover, 2)})
    return result


def save_recommendation(engine, result: dict, freshness_id: int | None = None, batch_id: int | None = None):
    """Writes a 'sell' recommendation to price_recommendations and returns its new id."""
    from sqlalchemy import text
    if result["action"] != "sell":
        return None
    with engine.begin() as con:
        r = con.execute(text("""
            INSERT INTO price_recommendations
              (product_id, freshness_id, batch_id, base_price, freshness_score, stock_on_hand,
               days_of_stock_cover, discount_pct, recommended_price, price_source, reason, created_at)
            VALUES (:product_id, :freshness_id, :batch_id, :base_price, :freshness_score, :stock_on_hand,
                    :days_of_stock_cover, :discount_pct, :recommended_price, 'rule', :reason, NOW())
        """), {**result, "freshness_id": freshness_id, "batch_id": batch_id})
        return r.lastrowid


if __name__ == "__main__":
    # Quick demo without the database
    for s in (92, 71, 52, 33, 12):
        print(recommend_price(s, base_price=35, cost_price=22, stock_cover_days=2.0))
    print(recommend_price(52, base_price=35, cost_price=22, stock_cover_days=5.0))
    print(recommend_price(52, base_price=35, cost_price=22, use_stock_cover=False))
