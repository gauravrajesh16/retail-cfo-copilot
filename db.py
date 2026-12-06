"""SQLite data layer and deterministic, richly varied synthetic retail dataset."""
from __future__ import annotations

import math
import os
import random
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

from config import DATABASE_PATH

DATASET_VERSION = "2026.12.3-star-usd"
WAREHOUSE_VERSION = "star-schema-1.0-usd"

SCHEMA = """
CREATE TABLE IF NOT EXISTS store_financials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    month TEXT NOT NULL,
    store_id TEXT NOT NULL,
    store_name TEXT NOT NULL,
    region TEXT NOT NULL,
    store_format TEXT NOT NULL,
    category TEXT NOT NULL,
    customer_segment TEXT NOT NULL,
    revenue REAL NOT NULL CHECK (revenue >= 0),
    plan_revenue REAL NOT NULL CHECK (plan_revenue >= 0),
    cogs REAL NOT NULL CHECK (cogs >= 0),
    labor REAL NOT NULL CHECK (labor >= 0),
    rent REAL NOT NULL CHECK (rent >= 0),
    utilities REAL NOT NULL CHECK (utilities >= 0),
    units INTEGER NOT NULL CHECK (units >= 0),
    UNIQUE(month, store_id, category, customer_segment)
);
CREATE INDEX IF NOT EXISTS idx_financials_month_store ON store_financials(month, store_id);
CREATE INDEX IF NOT EXISTS idx_financials_month_region ON store_financials(month, region);
CREATE INDEX IF NOT EXISTS idx_financials_category_month ON store_financials(category, month);
CREATE TABLE IF NOT EXISTS app_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""



STAR_SCHEMA = """
CREATE TABLE IF NOT EXISTS dim_store (
  store_key INTEGER PRIMARY KEY, store_id TEXT NOT NULL UNIQUE, store_name TEXT NOT NULL,
  region TEXT NOT NULL, store_format TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_product (
  product_key INTEGER PRIMARY KEY, category TEXT NOT NULL UNIQUE,
  category_share REAL NOT NULL, cogs_ratio_baseline REAL NOT NULL, average_selling_price_usd REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_customer_segment (
  segment_key INTEGER PRIMARY KEY, segment_name TEXT NOT NULL UNIQUE, segment_share REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_date (
  date_key INTEGER PRIMARY KEY, month TEXT NOT NULL UNIQUE, calendar_year INTEGER NOT NULL,
  calendar_month INTEGER NOT NULL, quarter TEXT NOT NULL, fiscal_year TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_sales (
  sales_key INTEGER PRIMARY KEY, date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
  store_key INTEGER NOT NULL REFERENCES dim_store(store_key), product_key INTEGER NOT NULL REFERENCES dim_product(product_key),
  segment_key INTEGER NOT NULL REFERENCES dim_customer_segment(segment_key),
  revenue_usd REAL NOT NULL CHECK(revenue_usd >= 0), cogs_usd REAL NOT NULL CHECK(cogs_usd >= 0),
  units INTEGER NOT NULL CHECK(units >= 0),
  UNIQUE(date_key,store_key,product_key,segment_key)
);
CREATE TABLE IF NOT EXISTS fact_budget (
  budget_key INTEGER PRIMARY KEY, date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
  store_key INTEGER NOT NULL REFERENCES dim_store(store_key), product_key INTEGER NOT NULL REFERENCES dim_product(product_key),
  segment_key INTEGER NOT NULL REFERENCES dim_customer_segment(segment_key), plan_revenue_usd REAL NOT NULL CHECK(plan_revenue_usd >= 0),
  UNIQUE(date_key,store_key,product_key,segment_key)
);
CREATE TABLE IF NOT EXISTS fact_operating_expense (
  expense_key INTEGER PRIMARY KEY, date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
  store_key INTEGER NOT NULL REFERENCES dim_store(store_key), product_key INTEGER NOT NULL REFERENCES dim_product(product_key),
  segment_key INTEGER NOT NULL REFERENCES dim_customer_segment(segment_key), labor_usd REAL NOT NULL,
  rent_usd REAL NOT NULL, utilities_usd REAL NOT NULL,
  UNIQUE(date_key,store_key,product_key,segment_key)
);
CREATE TABLE IF NOT EXISTS fact_inventory (
  inventory_key INTEGER PRIMARY KEY, date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
  store_key INTEGER NOT NULL REFERENCES dim_store(store_key), product_key INTEGER NOT NULL REFERENCES dim_product(product_key),
  on_hand_units INTEGER NOT NULL, inventory_value_usd REAL NOT NULL, stockout_days REAL NOT NULL,
  UNIQUE(date_key,store_key,product_key)
);
CREATE INDEX IF NOT EXISTS idx_sales_date_store ON fact_sales(date_key,store_key);
CREATE INDEX IF NOT EXISTS idx_sales_product ON fact_sales(product_key);
CREATE INDEX IF NOT EXISTS idx_budget_date_store ON fact_budget(date_key,store_key);
CREATE INDEX IF NOT EXISTS idx_expense_date_store ON fact_operating_expense(date_key,store_key);
CREATE INDEX IF NOT EXISTS idx_inventory_date_store ON fact_inventory(date_key,store_key);
"""



def _build_star_schema(conn: sqlite3.Connection) -> None:
    """Materialize a governed star schema from the deterministic synthetic staging rows."""
    conn.executescript(STAR_SCHEMA)
    warehouse_row = conn.execute("SELECT value FROM app_metadata WHERE key='warehouse_version'").fetchone()
    existing_fact_rows = conn.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0]
    if warehouse_row and warehouse_row[0] == WAREHOUSE_VERSION and existing_fact_rows > 0:
        return
    # Rebuild only the derived demo warehouse tables; the staging table remains the seed source.
    for table in ("fact_inventory", "fact_operating_expense", "fact_budget", "fact_sales",
                  "dim_customer_segment", "dim_product", "dim_store", "dim_date"):
        conn.execute(f"DELETE FROM {table}")
    stores = conn.execute("SELECT DISTINCT store_id,store_name,region,store_format FROM store_financials ORDER BY store_id").fetchall()
    products = conn.execute("SELECT DISTINCT category FROM store_financials ORDER BY category").fetchall()
    segments = conn.execute("SELECT DISTINCT customer_segment FROM store_financials ORDER BY customer_segment").fetchall()
    months = conn.execute("SELECT DISTINCT month FROM store_financials ORDER BY month").fetchall()
    conn.executemany("INSERT INTO dim_store(store_id,store_name,region,store_format) VALUES(?,?,?,?)", stores)
    product_meta = {"Apparel": (.39,.54,22.89), "Home": (.28,.61,40.96), "Electronics": (.33,.78,174.70)}
    conn.executemany("INSERT INTO dim_product(category,category_share,cogs_ratio_baseline,average_selling_price_usd) VALUES(?,?,?,?)",
                     [(p[0], *product_meta.get(p[0], (.0,.0,1.0))) for p in products])
    seg_share = {"18-24":.18,"25-34":.34,"35-54":.33,"55+":.15}
    conn.executemany("INSERT INTO dim_customer_segment(segment_name,segment_share) VALUES(?,?)",
                     [(x[0], seg_share.get(x[0],0.0)) for x in segments])
    for (month,) in months:
        year, mon = map(int, month.split("-"))
        conn.execute("INSERT INTO dim_date(month,calendar_year,calendar_month,quarter,fiscal_year) VALUES(?,?,?,?,?)",
                     (month, year, mon, f"Q{(mon-1)//3+1}", str(year)))
    keys = {
      "store": {r[0]:r[1] for r in conn.execute("SELECT store_id,store_key FROM dim_store")},
      "product": {r[0]:r[1] for r in conn.execute("SELECT category,product_key FROM dim_product")},
      "segment": {r[0]:r[1] for r in conn.execute("SELECT segment_name,segment_key FROM dim_customer_segment")},
      "date": {r[0]:r[1] for r in conn.execute("SELECT month,date_key FROM dim_date")},
    }
    rows = conn.execute("SELECT month,store_id,category,customer_segment,revenue,plan_revenue,cogs,labor,rent,utilities,units FROM store_financials").fetchall()
    sales, budgets, expenses = [], [], []
    inventory = []
    rng = random.Random(99271)
    for month,sid,category,segment,revenue,plan,cogs,labor,rent,utilities,units in rows:
        dk,sk,pk,gk = keys["date"][month],keys["store"][sid],keys["product"][category],keys["segment"][segment]
        # Monetary staging rows are generated natively in USD; no FX conversion is applied.
        revenue_usd, plan_usd, cogs_usd = revenue, plan, cogs
        sales.append((dk,sk,pk,gk,round(revenue_usd,2),round(cogs_usd,2),units))
        budgets.append((dk,sk,pk,gk,round(plan_usd,2)))
        expenses.append((dk,sk,pk,gk,round(labor,2),round(rent,2),round(utilities,2)))
    conn.executemany("INSERT INTO fact_sales(date_key,store_key,product_key,segment_key,revenue_usd,cogs_usd,units) VALUES(?,?,?,?,?,?,?)",sales)
    conn.executemany("INSERT INTO fact_budget(date_key,store_key,product_key,segment_key,plan_revenue_usd) VALUES(?,?,?,?,?)",budgets)
    conn.executemany("INSERT INTO fact_operating_expense(date_key,store_key,product_key,segment_key,labor_usd,rent_usd,utilities_usd) VALUES(?,?,?,?,?,?,?)",expenses)
    # Inventory is a distinct monthly store/product fact at a different grain.
    sales_by_product = conn.execute("SELECT date_key,store_key,product_key,SUM(units),SUM(revenue_usd) FROM fact_sales GROUP BY date_key,store_key,product_key").fetchall()
    for dk,sk,pk,unit_count,rev in sales_by_product:
        on_hand = max(0, int(unit_count * rng.uniform(.18,.42)))
        inv_value = on_hand * (rev/max(1,unit_count)) * .62
        stockout = round(rng.uniform(0,2.5) if on_hand < unit_count*.25 else rng.uniform(0,.8),2)
        inventory.append((dk,sk,pk,on_hand,round(inv_value,2),stockout))
    conn.executemany("INSERT INTO fact_inventory(date_key,store_key,product_key,on_hand_units,inventory_value_usd,stockout_days) VALUES(?,?,?,?,?,?)",inventory)
    conn.execute("INSERT OR REPLACE INTO app_metadata(key,value) VALUES('warehouse_version',?)", (WAREHOUSE_VERSION,))

STORES = [
    ("S001", "Bengaluru Central", "South", "Flagship", 1.28, 0.151, 0.030, 0.035),
    ("S002", "Bengaluru North", "South", "Standard", 0.94, 0.145, 0.026, 0.033),
    ("S003", "Mumbai West", "West", "Standard", 1.21, 0.158, 0.034, 0.039),
    ("S004", "Pune Central", "West", "Compact", 0.78, 0.139, 0.022, 0.031),
    ("S005", "Delhi South", "North", "Flagship", 1.16, 0.162, 0.032, 0.040),
    ("S006", "Hyderabad Central", "South", "Standard", 0.98, 0.147, 0.025, 0.034),
    ("S007", "Chennai Marina", "South", "Flagship", 1.10, 0.154, 0.029, 0.037),
    ("S008", "Jaipur Pink City", "North", "Compact", 0.72, 0.136, 0.021, 0.029),
    ("S009", "Kolkata East", "North", "Standard", 0.88, 0.149, 0.024, 0.036),
    ("S010", "Ahmedabad West", "West", "Standard", 1.03, 0.143, 0.027, 0.032),
    ("S011", "Kochi Waterfront", "South", "Compact", 0.81, 0.141, 0.023, 0.030),
    ("S012", "Lucknow Central", "North", "Standard", 0.91, 0.152, 0.025, 0.035),
]
CATEGORIES = [
    ("Apparel", 0.39, 0.54, 22.89),
    ("Home", 0.28, 0.61, 40.96),
    ("Electronics", 0.33, 0.78, 174.70),
]
SEGMENTS = [("18-24", 0.18), ("25-34", 0.34), ("35-54", 0.33), ("55+", 0.15)]


def get_connection() -> sqlite3.Connection:
    Path(DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATABASE_PATH, timeout=15.0)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def seed_demo_data(conn: sqlite3.Connection) -> None:
    """Create a reproducible dataset with variation by store, period and product; money is generated natively in USD."""
    rng = random.Random(731991)
    rows = []
    months = [f"2026-{m:02d}" for m in range(1, 12)]  # Dec is intentionally incomplete.
    category_seasonality = {
        "Apparel": [1.00, .96, 1.01, 1.00, 1.02, .99, 1.04, 1.01, 1.05, 1.12, 1.16],
        "Home": [1.03, .98, 1.08, 1.02, .99, 1.01, 1.07, 1.04, 1.02, 1.09, 1.13],
        "Electronics": [.96, .98, 1.00, 1.03, 1.08, 1.02, 1.00, 1.01, 1.04, 1.13, 1.20],
    }
    for mi, month in enumerate(months):
        for si, store in enumerate(STORES):
            sid, name, region, fmt, scale, labor_base, rent_base, utility_base = store
            store_month_factor = 0.94 + rng.random() * 0.13
            plan_factor = 1.015 + rng.random() * 0.035
            monthly_cost_shock = rng.uniform(-0.009, 0.012)
            for ci, (category, cat_share, cogs_base, asp) in enumerate(CATEGORIES):
                cat_noise = rng.uniform(0.975, 1.025)
                for gi, (segment, segment_share) in enumerate(SEGMENTS):
                    base_revenue = 5600 * scale * cat_share * segment_share
                    trend = 1.0 + 0.0065 * mi
                    season = category_seasonality[category][mi]
                    segment_mix = 1 + (gi - 1.5) * 0.012 + (si % 4 - 1.5) * 0.004
                    revenue = base_revenue * trend * season * store_month_factor * cat_noise * segment_mix
                    plan = base_revenue * trend * season * plan_factor * segment_mix
                    cogs_ratio = cogs_base + (si % 5 - 2) * 0.006 + monthly_cost_shock + rng.uniform(-0.012, 0.012)
                    cogs_ratio = min(0.88, max(0.42, cogs_ratio))
                    labor_rate = labor_base + (ci - 1) * 0.002 + monthly_cost_shock + rng.uniform(-0.008, 0.008)
                    utilities_rate = utility_base + ci * 0.002 + rng.uniform(-0.005, 0.005)
                    # Rent is mostly fixed at store level and allocated by sales mix.
                    monthly_rent = (rent_base * 12_000 * scale * (1 + 0.002 * mi)) * cat_share * segment_share
                    labor = revenue * max(0.08, labor_rate)
                    utilities = revenue * max(0.015, utilities_rate)
                    units = max(1, int(round(revenue / asp * rng.uniform(0.94, 1.06))))
                    rows.append((month, sid, name, region, fmt, category, segment,
                                 round(revenue, 2), round(plan, 2), round(revenue * cogs_ratio, 2),
                                 round(labor, 2), round(monthly_rent, 2), round(utilities, 2), units))
    conn.executemany(
        """INSERT INTO store_financials
        (month,store_id,store_name,region,store_format,category,customer_segment,
         revenue,plan_revenue,cogs,labor,rent,utilities,units)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows)


def _is_previous_demo_dataset(conn: sqlite3.Connection) -> bool:
    """Recognize only the previous six-store, three-month demo for safe refresh."""
    try:
        ids = {r[0] for r in conn.execute("SELECT DISTINCT store_id FROM store_financials")}
        months = {r[0] for r in conn.execute("SELECT DISTINCT month FROM store_financials")}
        count = conn.execute("SELECT COUNT(*) FROM store_financials").fetchone()[0]
        old_ids = {f"S{i:03d}" for i in range(1, 7)}
        new_ids = {f"S{i:03d}" for i in range(1, 13)}
        old_months = {f"2026-{m:02d}" for m in range(1, 12)}
        return bool(count and ((ids and ids.issubset(old_ids) and months.issubset({"2026-08", "2026-09", "2026-10"}) and count <= 1000)
                              or (ids == new_ids and months.issubset(old_months) and count <= 2000)))
    except sqlite3.Error:
        return False


def init_db(force: bool = False) -> None:
    """Initialize or upgrade the local synthetic DB; never silently destroy unknown data."""
    conn = get_connection()
    try:
        conn.executescript(SCHEMA)
        if force:
            if os.getenv("ALLOW_DEMO_DB_RESET", "").lower() != "true":
                raise RuntimeError("Destructive reset blocked. Set ALLOW_DEMO_DB_RESET=true explicitly.")
            conn.execute("DELETE FROM store_financials")
            conn.execute("DELETE FROM app_metadata")
        count = conn.execute("SELECT COUNT(*) FROM store_financials").fetchone()[0]
        version_row = conn.execute("SELECT value FROM app_metadata WHERE key='dataset_version'").fetchone()
        stored_version = version_row[0] if version_row else None
        if count and stored_version != DATASET_VERSION:
            if _is_previous_demo_dataset(conn):
                conn.execute("DELETE FROM store_financials")
                count = 0
            else:
                raise RuntimeError(
                    "The existing database has no matching demo dataset version. "
                    "Back it up and configure a new DATABASE_PATH, or explicitly reset a synthetic demo database."
                )
        if count == 0:
            seed_demo_data(conn)
        _build_star_schema(conn)
        conn.execute("INSERT OR REPLACE INTO app_metadata(key,value) VALUES('dataset_version',?)", (DATASET_VERSION,))
        conn.commit()
    finally:
        conn.close()


def query_df(sql: str, params: tuple[Any, ...] = ()) -> pd.DataFrame:
    conn = get_connection()
    try:
        conn.execute("PRAGMA query_only = ON")
        return pd.read_sql_query(sql, conn, params=params)
    finally:
        conn.close()


def available_months() -> list[str]:
    return query_df("SELECT DISTINCT month FROM store_financials ORDER BY month DESC")["month"].tolist()


def available_stores() -> pd.DataFrame:
    return query_df("SELECT DISTINCT store_id, store_name, region, store_format FROM store_financials ORDER BY store_id")


def available_categories() -> list[str]:
    return query_df("SELECT DISTINCT category FROM store_financials ORDER BY category")["category"].tolist()


def available_regions() -> list[str]:
    return query_df("SELECT DISTINCT region FROM store_financials ORDER BY region")["region"].tolist()
