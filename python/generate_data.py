"""
generate_data.py
----------------
Generates a realistic, Kaggle-style retail & e-commerce synthetic dataset
(seed=42) in Indian Rupees (INR / ₹) with deliberate data-quality edge cases
for the Product Returns and Refund Analysis portfolio project.

Outputs (written to data/raw/):
    - products.csv      (50 products across 7 categories, prices in INR)
    - orders.csv        (5,000 orders over 2024-01-01 to 2025-12-31)
    - order_items.csv   (~11,500 order lines, unique (order_id, product_id))
    - returns.csv       (returns with ~9% unit return rate + injected edge cases)
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys
import numpy as np
import pandas as pd

PYTHON_DIR = Path(__file__).resolve().parent
if str(PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_DIR))

from config import CANONICAL_REASONS, FX_USD_TO_INR, PROJECT_ROOT, RAW_DIR, SEED, get_logger  # noqa: E402

logger = get_logger(__name__)

# 7 categories with realistic baseline return probabilities (unit-level)
CATEGORY_CONFIG = {
    "Apparel & Footwear": {
        "base_return_prob": 0.19,
        "price_range": (24.99, 149.99),
        "margin": 0.55,
        "reason_weights": [0.10, 0.06, 0.48, 0.12, 0.16, 0.04, 0.04],
        "products": [
            ("Classic Cotton Crewneck Tee", "Tops", "NordicWear"),
            ("Slim Fit Chino Trousers", "Bottoms", "UrbanThread"),
            ("Running Mesh Sneakers", "Footwear", "StridePro"),
            ("Waterproof Trench Coat", "Outerwear", "NordicWear"),
            ("Merino Wool Cardigan", "Tops", "AlpineKnit"),
            ("Leather Chelsea Boots", "Footwear", "StridePro"),
            ("High-Rise Yoga Leggings", "Activewear", "FlexForm"),
            ("Linen Button-Down Shirt", "Tops", "UrbanThread"),
        ],
    },
    "Electronics": {
        "base_return_prob": 0.12,
        "price_range": (39.99, 499.99),
        "margin": 0.35,
        "reason_weights": [0.38, 0.08, 0.02, 0.22, 0.14, 0.06, 0.10],
        "products": [
            ("Noise-Cancelling Wireless Earbuds", "Audio", "SoundCoreX"),
            ("4K USB-C Docking Station", "Accessories", "VoltLink"),
            ("Mechanical Gaming Keyboard", "Peripherals", "KeyCraft"),
            ("Smart Fitness Watch Pro", "Wearables", "PulseTech"),
            ("Portable SSD 1TB NVMe", "Storage", "VoltLink"),
            ("HD Webcam with Ring Light", "Peripherals", "KeyCraft"),
            ("Bluetooth Portable Speaker", "Audio", "SoundCoreX"),
            ("Wireless Ergonomic Mouse", "Peripherals", "KeyCraft"),
        ],
    },
    "Home & Kitchen": {
        "base_return_prob": 0.09,
        "price_range": (19.99, 229.99),
        "margin": 0.45,
        "reason_weights": [0.22, 0.10, 0.04, 0.20, 0.14, 0.06, 0.24],
        "products": [
            ("Stainless Steel French Press", "Coffee & Tea", "BrewHaven"),
            ("Non-Stick Ceramic Skillet 12in", "Cookware", "ChefCraft"),
            ("HEPA Air Purifier Compact", "Appliances", "PureAir"),
            ("Memory Foam Ergonomic Pillow", "Bedding", "RestWell"),
            ("Digital Kitchen Food Scale", "Gadgets", "ChefCraft"),
            ("Bamboo Drawer Organizer Set", "Storage", "NeatNest"),
            ("Electric Gooseneck Kettle", "Coffee & Tea", "BrewHaven"),
        ],
    },
    "Sports & Outdoors": {
        "base_return_prob": 0.10,
        "price_range": (18.99, 189.99),
        "margin": 0.48,
        "reason_weights": [0.18, 0.08, 0.30, 0.15, 0.15, 0.05, 0.09],
        "products": [
            ("Insulated Hydration Flask 32oz", "Hydration", "TrailPeak"),
            ("Adjustable Dumbbell Pair 25lb", "Fitness", "IronCore"),
            ("Ultralight Camping Hammock", "Camping", "TrailPeak"),
            ("Resistance Bands Pro Set", "Fitness", "IronCore"),
            ("Polarized Cycling Sunglasses", "Cycling", "AeroRide"),
            ("Waterproof Trail Backpack 30L", "Camping", "TrailPeak"),
            ("Non-Slip Cork Yoga Mat", "Yoga", "FlexForm"),
        ],
    },
    "Beauty & Personal Care": {
        "base_return_prob": 0.07,
        "price_range": (14.99, 89.99),
        "margin": 0.62,
        "reason_weights": [0.12, 0.10, 0.03, 0.25, 0.24, 0.06, 0.20],
        "products": [
            ("Vitamin C Brightening Serum", "Skincare", "LuminaLab"),
            ("Ionic Ceramic Hair Dryer", "Hair Tools", "VelvetGlow"),
            ("Hyaluronic Acid Moisturizer", "Skincare", "LuminaLab"),
            ("Electric Sonic Facial Brush", "Devices", "VelvetGlow"),
            ("Botanical Beard Grooming Kit", "Grooming", "OakMan"),
            ("SPF 50 Mineral Sunscreen", "Skincare", "LuminaLab"),
            ("Aromatherapy Essential Oil Set", "Wellness", "PureCalm"),
        ],
    },
    "Accessories": {
        "base_return_prob": 0.08,
        "price_range": (15.99, 119.99),
        "margin": 0.58,
        "reason_weights": [0.14, 0.18, 0.15, 0.18, 0.22, 0.06, 0.07],
        "products": [
            ("RFID Blocking Leather Wallet", "Wallets", "HeritageCo"),
            ("Canvas Weekender Duffel Bag", "Bags", "HeritageCo"),
            ("Minimalist Analog Wristwatch", "Watches", "ChronosOne"),
            ("Blue-Light Blocking Glasses", "Eyewear", "AeroRide"),
            ("Laptop Sleeve 15-inch Felt", "Tech Bags", "UrbanThread"),
            ("Braided Nylon Watch Band", "Watches", "ChronosOne"),
            ("Silk Patterned Neck Scarf", "Scarves", "NordicWear"),
        ],
    },
    "Books & Stationery": {
        "base_return_prob": 0.035,
        "price_range": (9.99, 49.99),
        "margin": 0.50,
        "reason_weights": [0.06, 0.24, 0.00, 0.14, 0.16, 0.10, 0.30],
        "products": [
            ("Hardcover Dotted Bullet Journal", "Notebooks", "PaperCraft"),
            ("Fountain Pen Fine Nib Set", "Writing", "InkWell"),
            ("Data Engineering Design Patterns", "Books", "TechPress"),
            ("SQL Performance Tuning Guide", "Books", "TechPress"),
            ("Desk Leather Blotter Pad", "Desk", "PaperCraft"),
            ("Archival Gel Pen 12-Pack", "Writing", "InkWell"),
        ],
    },
}


def build_products(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    idx = 1
    for category, cfg in CATEGORY_CONFIG.items():
        low, high = cfg["price_range"]
        for name, subcat, brand in cfg["products"]:
            price = round(float(rng.uniform(low, high)), 2)
            # Round to .99 or .49 retail style, then convert to INR (₹)
            price = float(int(price)) + (0.99 if rng.random() < 0.7 else 0.49)
            price = round(price * FX_USD_TO_INR, 2)
            cost = round(price * (1.0 - cfg["margin"]) * rng.uniform(0.92, 1.08), 2)
            launch_offset = int(rng.integers(0, 365))
            launch_date = (pd.Timestamp("2023-01-01") + pd.Timedelta(days=launch_offset)).strftime("%Y-%m-%d")
            rows.append(
                {
                    "product_id": f"PROD-{idx:03d}",
                    "product_name": name,
                    "category": category,
                    "sub_category": subcat,
                    "brand": brand,
                    "unit_price": round(price, 2),
                    "unit_cost": cost,
                    "supplier_id": f"SUP-{int(rng.integers(1, 16)):02d}",
                    "launch_date": launch_date,
                }
            )
            idx += 1
    return pd.DataFrame(rows)


def build_orders(rng: np.random.Generator, n_orders: int = 5000) -> pd.DataFrame:
    # Seasonal order volume across 2024-01-01 to 2025-12-31 (Q4 spike)
    all_dates = pd.date_range("2024-01-01", "2025-12-31", freq="D")
    weights = np.ones(len(all_dates), dtype=float)
    for i, d in enumerate(all_dates):
        if d.month in (11, 12):
            weights[i] = 1.55
        elif d.month in (6, 7):
            weights[i] = 1.15
        elif d.month in (1, 2):
            weights[i] = 0.85
    weights /= weights.sum()

    order_dates = pd.Series(rng.choice(all_dates, size=n_orders, p=weights)).sort_values().reset_index(drop=True)
    channels = rng.choice(["Web", "Mobile App", "Marketplace"], size=n_orders, p=[0.52, 0.34, 0.14])
    regions = rng.choice(["North", "South", "East", "West"], size=n_orders, p=[0.27, 0.24, 0.26, 0.23])
    payment_methods = rng.choice(
        ["Credit Card", "Debit Card", "UPI / Digital Wallet", "PayPal"],
        size=n_orders,
        p=[0.44, 0.22, 0.22, 0.12],
    )
    customer_ids = [f"CUST-{int(c):04d}" for c in rng.integers(1, 1601, size=n_orders)]

    return pd.DataFrame(
        {
            "order_id": [f"ORD-{i:06d}" for i in range(1, n_orders + 1)],
            "customer_id": customer_ids,
            "order_date": order_dates.dt.strftime("%Y-%m-%d"),
            "channel": channels,
            "region": regions,
            "payment_method": payment_methods,
            "order_status": "Delivered",
        }
    )


def build_order_items(
    rng: np.random.Generator, orders_df: pd.DataFrame, products_df: pd.DataFrame
) -> pd.DataFrame:
    product_ids = products_df["product_id"].to_numpy()
    price_map = dict(zip(products_df["product_id"], products_df["unit_price"]))

    # ~2.4 lines per order -> ~11,500 order lines; unique products per order
    line_counts = rng.choice([1, 2, 3, 4], size=len(orders_df), p=[0.24, 0.36, 0.26, 0.14])
    rows = []
    item_idx = 1
    for order_id, n_lines in zip(orders_df["order_id"], line_counts):
        chosen_prods = rng.choice(product_ids, size=int(n_lines), replace=False)
        for pid in chosen_prods:
            qty = int(rng.choice([1, 2, 3, 4], p=[0.56, 0.27, 0.12, 0.05]))
            unit_price = price_map[pid]
            disc = float(rng.choice([0.0, 0.05, 0.10, 0.15, 0.20], p=[0.55, 0.15, 0.15, 0.10, 0.05]))
            line_total = round(qty * unit_price * (1.0 - disc), 2)
            rows.append(
                {
                    "order_item_id": f"OI-{item_idx:06d}",
                    "order_id": order_id,
                    "product_id": pid,
                    "quantity": qty,
                    "unit_price": unit_price,
                    "discount_pct": disc,
                    "line_total": line_total,
                }
            )
            item_idx += 1
    return pd.DataFrame(rows)


def build_returns_with_edge_cases(
    rng: np.random.Generator,
    orders_df: pd.DataFrame,
    order_items_df: pd.DataFrame,
    products_df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict]:
    order_date_map = dict(zip(orders_df["order_id"], pd.to_datetime(orders_df["order_date"])))
    order_channel_map = dict(zip(orders_df["order_id"], orders_df["channel"]))
    prod_cat_map = dict(zip(products_df["product_id"], products_df["category"]))

    # Boost certain products slightly so realistic top-return-rate outliers emerge naturally
    outlier_boost = {
        "PROD-003": 1.45,  # Running Mesh Sneakers (Size/Fit heavy)
        "PROD-006": 1.35,  # Leather Chelsea Boots
        "PROD-009": 1.50,  # Noise-Cancelling Wireless Earbuds (Defective)
        "PROD-014": 1.30,  # HD Webcam with Ring Light
        "PROD-027": 1.30,  # Polarized Cycling Sunglasses
    }

    rows = []
    ret_idx = 1

    # Track some lines for deliberate repeated/over-return injection
    matched_candidates = []

    for row in order_items_df.itertuples(index=False):
        cat = prod_cat_map[row.product_id]
        cfg = CATEGORY_CONFIG[cat]
        prob = cfg["base_return_prob"] * outlier_boost.get(row.product_id, 1.0)
        if order_channel_map[row.order_id] == "Marketplace":
            prob *= 1.15
        odate = order_date_map[row.order_id]
        if odate.month in (11, 12):
            prob *= 1.12

        if rng.random() < prob:
            if row.quantity > 1 and rng.random() < 0.65:
                r_qty = int(rng.integers(1, row.quantity))
            else:
                r_qty = int(row.quantity)

            days_after = int(rng.integers(2, 32))
            r_date = (odate + pd.Timedelta(days=days_after)).strftime("%Y-%m-%d")
            reason = str(rng.choice(CANONICAL_REASONS, p=cfg["reason_weights"]))
            net_unit = row.unit_price * (1.0 - row.discount_pct)
            refund_amt = round(r_qty * net_unit, 2)
            status = str(rng.choice(["Processed", "Pending", "Rejected"], p=[0.84, 0.11, 0.05]))

            rec = {
                "return_id": f"RET-{ret_idx:06d}",
                "order_id": row.order_id,
                "product_id": row.product_id,
                "return_date": r_date,
                "return_qty": float(r_qty),
                "return_reason": reason,
                "refund_amount": refund_amt,
                "refund_status": status,
            }
            rows.append(rec)
            matched_candidates.append((len(rows) - 1, row))
            ret_idx += 1

    # --- EDGE CASE B & C: Repeated returns (both valid cumulative <= qty and over-return > qty) ---
    repeated_valid_added = 0
    repeated_over_added = 0
    for list_pos, item_row in matched_candidates:
        cur = rows[list_pos]
        if item_row.quantity >= 2 and cur["return_qty"] < item_row.quantity and repeated_valid_added < 35:
            rem_qty = int(item_row.quantity - cur["return_qty"])
            add_qty = 1 if rem_qty >= 1 else 0
            if add_qty > 0:
                r_date = (pd.Timestamp(cur["return_date"]) + pd.Timedelta(days=int(rng.integers(3, 10)))).strftime(
                    "%Y-%m-%d"
                )
                net_unit = item_row.unit_price * (1.0 - item_row.discount_pct)
                rows.append(
                    {
                        "return_id": f"RET-{ret_idx:06d}",
                        "order_id": item_row.order_id,
                        "product_id": item_row.product_id,
                        "return_date": r_date,
                        "return_qty": float(add_qty),
                        "return_reason": cur["return_reason"],
                        "refund_amount": round(add_qty * net_unit, 2),
                        "refund_status": "Processed",
                    }
                )
                ret_idx += 1
                repeated_valid_added += 1
        elif repeated_over_added < 12 and cur["return_qty"] == item_row.quantity:
            r_date = (pd.Timestamp(cur["return_date"]) + pd.Timedelta(days=4)).strftime("%Y-%m-%d")
            net_unit = item_row.unit_price * (1.0 - item_row.discount_pct)
            rows.append(
                {
                    "return_id": f"RET-{ret_idx:06d}",
                    "order_id": item_row.order_id,
                    "product_id": item_row.product_id,
                    "return_date": r_date,
                    "return_qty": 1.0,
                    "return_reason": "Changed Mind",
                    "refund_amount": round(1.0 * net_unit, 2),
                    "refund_status": "Pending",
                }
            )
            ret_idx += 1
            repeated_over_added += 1

    pair_counts = Counter((r["order_id"], r["product_id"]) for r in rows)
    single_over_added = 0
    for list_pos, item_row in matched_candidates[50:120]:
        if single_over_added >= 6:
            break
        cur = rows[list_pos]
        if pair_counts[(cur["order_id"], cur["product_id"])] == 1:
            over_qty = int(item_row.quantity) + 2
            net_unit = item_row.unit_price * (1.0 - item_row.discount_pct)
            cur["return_qty"] = float(over_qty)
            cur["refund_amount"] = round(over_qty * net_unit, 2)
            single_over_added += 1

    # --- EDGE CASE A: Orphan returns (no matching order or order-product line) ---
    all_pids = products_df["product_id"].tolist()
    price_map = dict(zip(products_df["product_id"], products_df["unit_price"]))
    orphan_missing_order = 26
    for k in range(1, orphan_missing_order + 1):
        pid = str(rng.choice(all_pids))
        r_date = pd.Timestamp("2024-03-01") + pd.Timedelta(days=int(rng.integers(0, 620)))
        rows.append(
            {
                "return_id": f"RET-{ret_idx:06d}",
                "order_id": f"ORD-99{k:04d}",
                "product_id": pid,
                "return_date": r_date.strftime("%Y-%m-%d"),
                "return_qty": 1.0,
                "return_reason": str(rng.choice(CANONICAL_REASONS)),
                "refund_amount": round(price_map[pid], 2),
                "refund_status": "Pending",
            }
        )
        ret_idx += 1

    existing_pairs = set(zip(order_items_df["order_id"], order_items_df["product_id"]))
    orphan_mismatch = 0
    for oid in orders_df["order_id"].sample(25, random_state=SEED):
        if orphan_mismatch >= 8:
            break
        for pid in all_pids:
            if (oid, pid) not in existing_pairs:
                odate = order_date_map[oid]
                rows.append(
                    {
                        "return_id": f"RET-{ret_idx:06d}",
                        "order_id": oid,
                        "product_id": pid,
                        "return_date": (odate + pd.Timedelta(days=8)).strftime("%Y-%m-%d"),
                        "return_qty": 1.0,
                        "return_reason": "Wrong Item",
                        "refund_amount": round(price_map[pid], 2),
                        "refund_status": "Pending",
                    }
                )
                ret_idx += 1
                orphan_mismatch += 1
                break

    returns_df = pd.DataFrame(rows)

    # --- EDGE CASE D: Dirty values (messy strings, bad date formats, nulls, negatives, duplicates) ---
    n = len(returns_df)
    used_indices = set()

    def pick_clean_indices(count: int) -> list[int]:
        avail = [i for i in range(n - 34) if i not in used_indices]
        chosen = rng.choice(avail, size=count, replace=False).tolist()
        used_indices.update(chosen)
        return chosen

    messy_map = {
        "Defective": "  defective ",
        "Size/Fit": "SIZE / FIT",
        "Damaged in Transit": "damaged in transit",
        "Not as Described": "Not As Described ",
        "Changed Mind": "changed_mind",
        "Wrong Item": "wrong item ",
        "Late Delivery": "Late  Delivery",
    }
    messy_idx = pick_clean_indices(30)
    for idx in messy_idx:
        orig = returns_df.at[idx, "return_reason"]
        returns_df.at[idx, "return_reason"] = messy_map.get(orig, orig.lower())

    null_reason_idx = pick_clean_indices(10)
    returns_df.loc[null_reason_idx, "return_reason"] = np.nan

    null_refund_idx = pick_clean_indices(14)
    returns_df.loc[null_refund_idx, "refund_amount"] = np.nan

    neg_refund_idx = pick_clean_indices(12)
    returns_df.loc[neg_refund_idx, "refund_amount"] = -returns_df.loc[neg_refund_idx, "refund_amount"].abs()

    bad_qty_idx = pick_clean_indices(8)
    for j, idx in enumerate(bad_qty_idx):
        returns_df.at[idx, "return_qty"] = -1.0 if j % 2 == 0 else 0.0

    bad_date_idx = pick_clean_indices(28)
    for j, idx in enumerate(bad_date_idx):
        dt = pd.Timestamp(returns_df.at[idx, "return_date"])
        if j < 8:
            returns_df.at[idx, "return_date"] = dt.strftime("%Y/%m/%d")
        elif j < 16:
            returns_df.at[idx, "return_date"] = dt.strftime("%d-%m-%Y")
        elif j < 24:
            returns_df.at[idx, "return_date"] = dt.strftime("%b %d, %Y")
        else:
            returns_df.at[idx, "return_date"] = "2024-02-30" if j % 2 == 0 else "UNKNOWN_DATE"

    dup_sample = returns_df.iloc[pick_clean_indices(18)].copy()
    returns_df = pd.concat([returns_df, dup_sample], ignore_index=True)
    returns_df = returns_df.sample(frac=1.0, random_state=SEED).reset_index(drop=True)

    summary = {
        "currency": "INR",
        "fx_usd_to_inr": FX_USD_TO_INR,
        "products": len(products_df),
        "orders": len(orders_df),
        "order_items": len(order_items_df),
        "total_units_sold": int(order_items_df["quantity"].sum()),
        "returns_raw_rows": len(returns_df),
        "injected_exact_duplicates": len(dup_sample),
        "injected_orphan_missing_order": orphan_missing_order,
        "injected_orphan_order_product_mismatch": orphan_mismatch,
        "injected_repeated_valid_returns": repeated_valid_added,
        "injected_repeated_over_returns": repeated_over_added,
        "injected_single_over_returns": single_over_added,
    }
    return returns_df, summary


def generate_dataset(output_dir: Path = RAW_DIR, seed: int = SEED, n_orders: int = 5000) -> dict:
    """Generate synthetic raw retail CSVs deterministically and return generation summary."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    products_df = build_products(rng)
    orders_df = build_orders(rng, n_orders=n_orders)
    order_items_df = build_order_items(rng, orders_df, products_df)
    returns_df, summary = build_returns_with_edge_cases(rng, orders_df, order_items_df, products_df)

    products_df.to_csv(output_dir / "products.csv", index=False)
    orders_df.to_csv(output_dir / "orders.csv", index=False)
    order_items_df.to_csv(output_dir / "order_items.csv", index=False)
    returns_df.to_csv(output_dir / "returns.csv", index=False)

    logger.info("Synthetic INR dataset generated (seed=%d, 1 USD = %.1f INR) in %s", seed, FX_USD_TO_INR, output_dir)
    return summary


def main() -> None:
    """CLI entrypoint to generate synthetic raw datasets into data/raw/."""
    summary = generate_dataset()
    for k, v in summary.items():
        logger.info("  %s: %s", k, v)


if __name__ == "__main__":
    main()
