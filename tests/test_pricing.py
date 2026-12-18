"""
Checks pricing/rules.py against the 'rule' rows already stored in price_recommendations.
Run from the RetailVision folder:  python tests/test_pricing.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
from pricing.rules import recommend_price, get_engine

engine = get_engine()
df = pd.read_sql("""
    SELECT r.product_id, r.freshness_score, r.days_of_stock_cover, r.discount_pct, r.recommended_price,
           p.base_price, p.cost_price
    FROM price_recommendations r JOIN products p ON p.id = r.product_id
    WHERE r.price_source = 'rule'
""", engine)

def mine(row):
    return recommend_price(row.freshness_score, row.base_price, row.cost_price,
                           stock_cover_days=row.days_of_stock_cover)["recommended_price"]

df["my_price"] = df.apply(mine, axis=1)
df["match"] = (df.my_price - df.recommended_price).abs() < 0.01
print(f"Checked {len(df):,} rule-based prices: {df.match.mean():.1%} match")
bad = df[~df.match]
if len(bad):
    print("Mismatches (usually a score or stock cover sitting right on a band edge after rounding):")
    print(bad.head(10).to_string(index=False))
