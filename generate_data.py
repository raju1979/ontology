#!/usr/bin/env python3
"""
Generates a realistic ~265K-row e-commerce dataset across all 18 tables.
Outputs:
  1. /Volumes/outside/learning/ontology/data/csv/<table>.csv (18 CSV files)
  2. /Volumes/outside/learning/ontology/data/seed_data.sql (batched MySQL/MariaDB INSERT dump)

Includes realistic multi-hop domain signals for AI Ontology / Knowledge Graph discovery:
  - Problematic suppliers (SUP-007, SUP-019, SUP-031) -> higher DEFECTIVE return rates,
    1-2 star product reviews, and PRODUCT_DEFECT support tickets.
  - Regional logistics bottleneck (WH-US-WEST + FEDEX STANDARD, WH-APAC-IN + BLUEDART) ->
    higher DELAYED shipments -> LATE_DELIVERY support tickets (escalated for VIP/GOLD).
  - Strict temporal, financial, and CHECK-constraint integrity across all 18 tables.
"""

from __future__ import annotations

import csv
import datetime as dt
import pathlib
import random
import time
import uuid
from typing import Any, Sequence

BASE_DIR = pathlib.Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CSV_DIR = DATA_DIR / "csv"
SQL_DUMP_PATH = DATA_DIR / "seed_data.sql"

SEED = 20261127
BATCH_ROWS = 1200  # ~180-320 KB per INSERT statement, well below max_allowed_packet


def sql_literal(val: Any) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int, float)):
        return str(val)
    # Escape backslashes and single quotes for MySQL/MariaDB
    s = str(val).replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "")
    return f"'{s}'"


def fmt_dt(d: dt.datetime | None) -> str | None:
    if d is None:
        return None
    return d.strftime("%Y-%m-%d %H:%M:%S")


class DumpWriter:
    def __init__(self, csv_dir: pathlib.Path, sql_path: pathlib.Path) -> None:
        self.csv_dir = csv_dir
        self.csv_dir.mkdir(parents=True, exist_ok=True)
        self.sql_path = sql_path
        self.sql_file = sql_path.open("w", encoding="utf-8", buffering=1024 * 1024)
        self.total_rows = 0
        self.table_counts: list[tuple[str, int]] = []

        self.sql_file.write(
            "-- ============================================================================\n"
            "-- E-Commerce Synthetic Dataset (~265K rows across 18 tables)\n"
            "-- Generated deterministically for MySQL 8+ / MariaDB 10.6+\n"
            "-- ============================================================================\n"
            "SET NAMES utf8mb4;\n"
            "SET FOREIGN_KEY_CHECKS = 0;\n"
            "SET UNIQUE_CHECKS = 0;\n"
            "SET autocommit = 0;\n\n"
        )

    def write_table(
        self,
        order_idx: int,
        table_name: str,
        columns: Sequence[str],
        rows: Sequence[Sequence[Any]],
    ) -> None:
        csv_path = self.csv_dir / f"{order_idx:02d}_{table_name}.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as cf:
            writer = csv.writer(cf)
            writer.writerow(columns)
            writer.writerows(rows)

        col_list = ", ".join(columns)
        self.sql_file.write(f"-- Table: {table_name} ({len(rows):,} rows)\n")
        self.sql_file.write(f"TRUNCATE TABLE {table_name};\n")

        for start in range(0, len(rows), BATCH_ROWS):
            chunk = rows[start : start + BATCH_ROWS]
            values_sql = ",\n".join(
                "(" + ",".join(sql_literal(v) for v in row) + ")"
                for row in chunk
            )
            self.sql_file.write(f"INSERT INTO {table_name} ({col_list}) VALUES\n{values_sql};\n")

        self.sql_file.write("COMMIT;\n\n")
        self.total_rows += len(rows)
        self.table_counts.append((table_name, len(rows)))
        print(f"  [{order_idx:02d}/18] {table_name:<20} -> {len(rows):>8,} rows")

    def close(self) -> None:
        self.sql_file.write(
            "SET UNIQUE_CHECKS = 1;\n"
            "SET FOREIGN_KEY_CHECKS = 1;\n"
            "SET autocommit = 1;\n"
        )
        self.sql_file.close()


def main() -> None:
    t0 = time.perf_counter()
    rng = random.Random(SEED)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    writer = DumpWriter(CSV_DIR, SQL_DUMP_PATH)

    print("Generating synthetic e-commerce ontology dataset...")

    # -------------------------------------------------------------------------
    # 1. customer_segments (4 rows)
    # -------------------------------------------------------------------------
    customer_segments = [
        (1, "STANDARD", "Standard Member", "0.00", "0.00", 0, 0),
        (2, "SILVER", "Silver Loyalty", "500.00", "3.00", 0, 0),
        (3, "GOLD", "Gold Premier", "2000.00", "7.50", 1, 1),
        (4, "VIP", "VIP Platinum", "6000.00", "12.00", 1, 1),
    ]
    writer.write_table(
        1,
        "customer_segments",
        [
            "segment_id", "code", "name", "min_annual_spend",
            "discount_pct", "free_shipping_eligible", "priority_support",
        ],
        customer_segments,
    )

    # -------------------------------------------------------------------------
    # 2. customers (10,000 rows) & 3. addresses (~16,000 rows)
    # -------------------------------------------------------------------------
    first_names = [
        "Aarav", "Vivaan", "Aditya", "Ananya", "Diya", "Isha", "Rohan", "Priya",
        "Kiran", "Meera", "Liam", "Emma", "Noah", "Olivia", "Ethan", "Sophia",
        "Lucas", "Mia", "Mason", "Amelia", "Mateo", "Camila", "Sofia", "Diego",
        "Hannah", "Lukas", "Clara", "Felix", "Chloe", "Arthur", "Yuki", "Haruto",
        "Mei", "Wei", "Zara", "Omar", "Nadia", "Daniel", "Elena", "Marcus",
    ]
    last_names = [
        "Sharma", "Patel", "Verma", "Nair", "Iyer", "Reddy", "Singh", "Gupta",
        "Smith", "Johnson", "Williams", "Brown", "Jones", "Miller", "Davis",
        "Garcia", "Rodriguez", "Martinez", "Lopez", "Gonzalez", "Mueller",
        "Schmidt", "Fischer", "Weber", "Dubois", "Laurent", "Tanaka", "Sato",
        "Chen", "Lin", "Wong", "Kim", "Silva", "Santos", "Costa", "mensah",
    ]
    domains = ["gmail.com", "outlook.com", "icloud.com", "yahoo.com", "proton.me", "fastmail.com"]
    channels = ["ORGANIC", "PAID_SEARCH", "SOCIAL", "REFERRAL", "AFFILIATE", "DIRECT"]
    channel_weights = [30, 24, 18, 10, 8, 10]

    locations = [
        # (city, state, postal_prefix, country_code, region, dial_prefix)
        ("New York", "NY", "100", "US", "NA", "+1"),
        ("Austin", "TX", "787", "US", "NA", "+1"),
        ("Seattle", "WA", "981", "US", "NA", "+1"),
        ("San Jose", "CA", "951", "US", "NA", "+1"),
        ("Chicago", "IL", "606", "US", "NA", "+1"),
        ("Toronto", "ON", "M5V", "CA", "NA", "+1"),
        ("London", "England", "SW1", "GB", "EMEA", "+44"),
        ("Berlin", "Berlin", "101", "DE", "EMEA", "+49"),
        ("Amsterdam", "NH", "101", "NL", "EMEA", "+31"),
        ("Bengaluru", "KA", "560", "IN", "APAC", "+91"),
        ("Mumbai", "MH", "400", "IN", "APAC", "+91"),
        ("Delhi", "DL", "110", "IN", "APAC", "+91"),
        ("Singapore", "SG", "048", "SG", "APAC", "+65"),
        ("Sao Paulo", "SP", "013", "BR", "LATAM", "+55"),
        ("Mexico City", "CDMX", "066", "MX", "LATAM", "+52"),
    ]
    loc_weights = [12, 9, 8, 9, 8, 6, 8, 7, 4, 9, 7, 5, 4, 2, 2]
    street_names = [
        "Oak St", "Maple Ave", "Market St", "Park Rd", "MG Road", "High St",
        "Cedar Ln", "Lakeview Dr", "Station Rd", "Victoria Ave", "Sunset Blvd", " Harbor Way",
    ]

    base_start = dt.datetime(2024, 1, 1, 0, 0, 0)
    end_now = dt.datetime(2026, 11, 20, 23, 59, 59)
    total_span_secs = int((end_now - base_start).total_seconds())

    num_customers = 10_000
    customers_rows: list[tuple[Any, ...]] = []
    addresses_rows: list[tuple[Any, ...]] = []

    # Keep lookup arrays for fast downstream generation
    cust_reg_dt: list[dt.datetime] = [base_start] * (num_customers + 1)
    cust_segment: list[int] = [1] * (num_customers + 1)
    cust_region: list[str] = ["NA"] * (num_customers + 1)
    cust_country: list[str] = ["US"] * (num_customers + 1)
    cust_addresses: list[list[int]] = [[] for _ in range(num_customers + 1)]

    addr_id_seq = 0
    for cid in range(1, num_customers + 1):
        fn = rng.choice(first_names)
        ln = rng.choice(last_names).capitalize()
        ext_ref = str(uuid.UUID(int=rng.getrandbits(128), version=4))
        email = f"{fn.lower()}.{ln.lower()}.{cid}@{rng.choice(domains)}"
        loc = rng.choices(locations, weights=loc_weights, k=1)[0]
        city, state_prov, postal_pfx, ccode, region, dial = loc
        phone = f"{dial}-{rng.randint(200, 999)}-{rng.randint(100, 999)}-{rng.randint(1000, 9999)}"

        seg_id = rng.choices([1, 2, 3, 4], weights=[55, 25, 14, 6], k=1)[0]
        acc_status = rng.choices(["ACTIVE", "SUSPENDED", "CHURNED"], weights=[88, 3, 9], k=1)[0]
        channel = rng.choices(channels, weights=channel_weights, k=1)[0]
        opt_in = 1 if rng.random() < 0.62 else 0

        # Customers register earlier so they have window to place orders
        reg_offset = int((rng.random() ** 1.15) * (total_span_secs - 86400 * 30))
        reg_dt = base_start + dt.timedelta(seconds=reg_offset)
        active_dt = reg_dt + dt.timedelta(seconds=rng.randint(3600, max(7200, int((end_now - reg_dt).total_seconds()))))

        cust_reg_dt[cid] = reg_dt
        cust_segment[cid] = seg_id
        cust_region[cid] = region
        cust_country[cid] = ccode

        customers_rows.append((
            cid, ext_ref, email, phone, fn, ln, seg_id,
            acc_status, channel, opt_in, fmt_dt(reg_dt), fmt_dt(active_dt),
        ))

        num_addr = rng.choices([1, 2, 3], weights=[50, 40, 10], k=1)[0]
        for a_idx in range(num_addr):
            addr_id_seq += 1
            if num_addr == 1:
                atype = "BOTH"
            else:
                atype = "SHIPPING" if a_idx == 0 else ("BILLING" if a_idx == 1 else "SHIPPING")
            line1 = f"{rng.randint(10, 9800)} {rng.choice(street_names).strip()}"
            line2 = f"Apt {rng.randint(1, 40)}{rng.choice(['A', 'B', 'C'])}" if rng.random() < 0.35 else None
            postal = f"{postal_pfx}{rng.randint(10, 99)}"
            is_def = 1 if a_idx == 0 else 0
            a_created = reg_dt + dt.timedelta(minutes=a_idx * rng.randint(5, 1440))

            addresses_rows.append((
                addr_id_seq, cid, atype, f"{fn} {ln}", line1, line2,
                city, state_prov, postal, ccode, region, is_def, fmt_dt(a_created),
            ))
            cust_addresses[cid].append(addr_id_seq)

    writer.write_table(
        2,
        "customers",
        [
            "customer_id", "external_ref", "email", "phone", "first_name", "last_name",
            "segment_id", "account_status", "acquisition_channel", "marketing_opt_in",
            "registered_at", "last_active_at",
        ],
        customers_rows,
    )
    del customers_rows

    writer.write_table(
        3,
        "addresses",
        [
            "address_id", "customer_id", "address_type", "recipient_name", "line1", "line2",
            "city", "state_province", "postal_code", "country_code", "region", "is_default", "created_at",
        ],
        addresses_rows,
    )
    del addresses_rows

    # -------------------------------------------------------------------------
    # 4. categories (36 rows: 6 root -> 12 sub -> 18 leaf)
    # -------------------------------------------------------------------------
    taxonomy = [
        ("Electronics", "electronics", [
            ("Computers & Tablets", "computers-tablets", [("Laptops", "laptops"), ("Tablets", "tablets")]),
            ("Audio & Headphones", "audio-headphones", [("Wireless Earbuds", "wireless-earbuds"), ("Studio Headphones", "studio-headphones")]),
        ]),
        ("Apparel", "apparel", [
            ("Menswear", "menswear", [("Men Jackets", "men-jackets"), ("Men Shirts", "men-shirts")]),
            ("Womenswear", "womenswear", [("Women Dresses", "women-dresses"), ("Women Activewear", "women-activewear")]),
        ]),
        ("Home & Kitchen", "home-kitchen", [
            ("Small Appliances", "small-appliances", [("Espresso Machines", "espresso-machines"), ("Air Fryers", "air-fryers")]),
            ("Cookware & Dining", "cookware-dining", [("Cast Iron Cookware", "cast-iron-cookware"), ("Knife Sets", "knife-sets")]),
        ]),
        ("Sports & Outdoors", "sports-outdoors", [
            ("Fitness Gear", "fitness-gear", [("Smart Watches", "smart-watches"), ("Strength Equipment", "strength-equipment")]),
            ("Camping & Hiking", "camping-hiking", [("Backpacks", "backpacks"), ("Tents & Shelters", "tents-shelters")]),
        ]),
        ("Beauty & Personal Care", "beauty-personal-care", [
            ("Skincare", "skincare", [("Serums & Moisturizers", "serums-moisturizers")]),
            ("Haircare Tools", "haircare-tools", [("Ionic Hair Dryers", "ionic-hair-dryers")]),
        ]),
        ("Office & Ergonomics", "office-ergonomics", [
            ("Workspace Furniture", "workspace-furniture", [("Ergonomic Chairs", "ergonomic-chairs")]),
            ("Desk Accessories", "desk-accessories", [("Mechanical Keyboards", "mechanical-keyboards")]),
        ]),
    ]
    categories_rows: list[tuple[Any, ...]] = []
    leaf_category_ids: list[int] = []
    leaf_cat_names: dict[int, str] = {}
    cat_id_seq = 0

    # Insert level 0, then level 1, then level 2 so parent_category_id always exists earlier
    lvl1_queue: list[tuple[int, str, str, list[tuple[str, str]]]] = []
    for root_name, root_slug, subs in taxonomy:
        cat_id_seq += 1
        root_id = cat_id_seq
        categories_rows.append((root_id, None, root_slug, root_name, 0, 1))
        for sub_name, sub_slug, leaves in subs:
            lvl1_queue.append((root_id, sub_name, sub_slug, leaves))

    lvl2_queue: list[tuple[int, str, str]] = []
    for root_id, sub_name, sub_slug, leaves in lvl1_queue:
        cat_id_seq += 1
        sub_id = cat_id_seq
        categories_rows.append((sub_id, root_id, sub_slug, sub_name, 1, 1))
        for leaf_name, leaf_slug in leaves:
            lvl2_queue.append((sub_id, leaf_name, leaf_slug))

    for sub_id, leaf_name, leaf_slug in lvl2_queue:
        cat_id_seq += 1
        leaf_id = cat_id_seq
        categories_rows.append((leaf_id, sub_id, leaf_slug, leaf_name, 2, 1))
        leaf_category_ids.append(leaf_id)
        leaf_cat_names[leaf_id] = leaf_name

    writer.write_table(
        4,
        "categories",
        ["category_id", "parent_category_id", "slug", "name", "level_depth", "is_active"],
        categories_rows,
    )

    # -------------------------------------------------------------------------
    # 5. brands (60 rows)
    # -------------------------------------------------------------------------
    brand_prefixes = [
        "Aether", "Vanguard", "Nordic", "Solstice", "Apex", "Kinetix", "Terra", "Lumina",
        "Vertex", "Pulse", "Aura", "Crest", "Zenith", "Strata", "Orion", "Ember",
        "Veloce", "Boreal", "Cobalt", "Halcyon", "Monolith", "Prism", "Harbor", "Summit",
        "Cascade", "Quartz", "Atlas", "Saffron", "Indigo", "Evergreen",
    ]
    brand_suffixes = ["Labs", "Works", "Collective", "Gear", "Studio", "Home", "Tech", "Originals"]
    brand_countries = ["US", "DE", "JP", "GB", "IN", "SE", "CA", "KR", "IT", "FR"]

    brands_rows: list[tuple[Any, ...]] = []
    used_brand_names: set[str] = set()
    for bid in range(1, 61):
        while True:
            bname = f"{brand_prefixes[(bid - 1) % len(brand_prefixes)]} {rng.choice(brand_suffixes)}"
            if bname not in used_brand_names:
                used_brand_names.add(bname)
                break
        bslug = bname.lower().replace(" ", "-")
        cc = brand_countries[bid % len(brand_countries)]
        is_house = 1 if bid <= 8 else 0
        brands_rows.append((bid, bname, bslug, cc, is_house))

    writer.write_table(
        5,
        "brands",
        ["brand_id", "name", "slug", "country_code", "is_house_brand"],
        brands_rows,
    )

    # -------------------------------------------------------------------------
    # 6. suppliers (45 rows, with 3 intentionally low-reliability suppliers!)
    # -------------------------------------------------------------------------
    defect_prone_suppliers = {7, 19, 31}
    supplier_countries = ["CN", "VN", "IN", "US", "DE", "TW", "MX", "IT", "KR"]
    suppliers_rows: list[tuple[Any, ...]] = []
    for sid in range(1, 46):
        scode = f"SUP-{sid:03d}"
        if sid == 7:
            sname, rel, lead, st = "Apex MicroTech Manufacturing", "61.50", 28, "ON_HOLD"
        elif sid == 19:
            sname, rel, lead, st = "NovaFab Global Textiles", "64.20", 24, "ACTIVE"
        elif sid == 31:
            sname, rel, lead, st = "VoltEdge OEM Components", "58.80", 32, "ON_HOLD"
        else:
            sname = f"Global Supply Partner {sid:02d} Ltd"
            rel = f"{rng.uniform(88.0, 99.4):.2f}"
            lead = rng.randint(5, 21)
            st = "TERMINATED" if sid == 44 else "ACTIVE"
        cc = supplier_countries[sid % len(supplier_countries)]
        c_email = f"ops@{scode.lower()}.supplychain-example.com"
        suppliers_rows.append((sid, scode, sname, c_email, cc, lead, rel, st))

    writer.write_table(
        6,
        "suppliers",
        [
            "supplier_id", "code", "name", "contact_email",
            "country_code", "lead_time_days", "reliability_score", "status",
        ],
        suppliers_rows,
    )

    # -------------------------------------------------------------------------
    # 7. products (1,000 rows) & 8. product_variants (3,500 rows)
    # -------------------------------------------------------------------------
    adjectives = [
        "Pro", "Ultra", "Signature", "Essential", "Aero", "Max", "Precision",
        "Compact", "Elite", "Prime", "Heritage", "Quantum", "Core", "Series-X",
    ]
    colors = ["Obsidian Black", "Arctic Silver", "Midnight Navy", "Forest Green", "Sandstone", "Crimson", "Graphite", "Pearl White"]
    sizes_apparel = ["XS", "S", "M", "L", "XL"]
    sizes_tech = ["Standard", "Pro-Edition", "Plus", "Compact"]
    materials = ["Anodized Aluminum", "Organic Cotton", "Stainless Steel", "Carbon Composite", "Merino Blend", "BPA-Free Polymer"]

    num_products = 1_000
    products_rows: list[tuple[Any, ...]] = []
    variants_rows: list[tuple[Any, ...]] = []

    prod_supplier: list[int] = [1] * (num_products + 1)
    prod_returnable: list[int] = [1] * (num_products + 1)
    prod_category: list[int] = [19] * (num_products + 1)

    variant_product: list[int] = [0]
    variant_cost: list[float] = [0.0]
    variant_price: list[float] = [0.0]

    var_id_seq = 0
    for pid in range(1, num_products + 1):
        cat_id = leaf_category_ids[(pid - 1) % len(leaf_category_ids)]
        cat_label = leaf_cat_names[cat_id]
        brand_id = rng.randint(1, 60)
        sup_id = rng.randint(1, 43)  # active / on-hold suppliers
        adj = adjectives[(pid - 1) % len(adjectives)]
        pname = f"{adj} {cat_label[:-1] if cat_label.endswith('s') else cat_label} {100 + (pid % 900)}"
        pslug = f"{pname.lower().replace(' ', '-')}-p{pid}"
        desc = f"{pname} engineered for durability and everyday performance in {cat_label.lower()}."
        lifecycle = rng.choices(["ACTIVE", "SEASONAL", "DISCONTINUED", "DRAFT"], weights=[82, 10, 6, 2], k=1)[0]
        tax_cls = "REDUCED" if cat_id in (33, 34) else "STANDARD"
        is_ret = 0 if (cat_id in (33, 34) and rng.random() < 0.5) else 1

        p_created = base_start - dt.timedelta(days=rng.randint(10, 400))
        p_launched = p_created + dt.timedelta(days=rng.randint(3, 25)) if lifecycle != "DRAFT" else None

        prod_supplier[pid] = sup_id
        prod_returnable[pid] = is_ret
        prod_category[pid] = cat_id

        products_rows.append((
            pid, cat_id, brand_id, sup_id, pslug, pname, desc,
            lifecycle, tax_cls, is_ret, fmt_dt(p_launched), fmt_dt(p_created),
        ))

        # Base price range by category
        if cat_id in (19, 20, 27, 35):  # laptops, tablets, espresso, chairs
            base_price = rng.uniform(180.0, 1250.0)
            base_weight = rng.uniform(1.4, 14.0)
        elif cat_id in (21, 22, 28, 29, 30, 31, 32, 34, 36):
            base_price = rng.uniform(55.0, 340.0)
            base_weight = rng.uniform(0.3, 4.5)
        else:
            base_price = rng.uniform(24.0, 145.0)
            base_weight = rng.uniform(0.15, 1.5)

        # Target exactly 3,500 variants across 1,000 products (alternate 3 and 4 variants)
        n_vars = 4 if pid % 2 == 0 else 3
        chosen_colors = rng.sample(colors, k=n_vars)
        for v_idx in range(n_vars):
            var_id_seq += 1
            sku = f"SKU-{pid:04d}-{var_id_seq:05d}"
            ean = f"890100{var_id_seq:07d}"
            col = chosen_colors[v_idx]
            sz = sizes_apparel[v_idx % len(sizes_apparel)] if cat_id in (23, 24, 25, 26) else sizes_tech[v_idx % len(sizes_tech)]
            mat = materials[(pid + v_idx) % len(materials)]

            price = round(base_price * (1.0 + 0.06 * v_idx), 2)
            margin_factor = rng.uniform(0.42, 0.68)
            cost = round(price * margin_factor, 2)
            wt = round(base_weight * (1.0 + 0.03 * v_idx), 3)
            v_active = 1 if lifecycle in ("ACTIVE", "SEASONAL") else 0

            variants_rows.append((
                var_id_seq, pid, sku, ean, col, sz, mat,
                f"{cost:.2f}", f"{price:.2f}", f"{wt:.3f}", v_active, fmt_dt(p_created),
            ))
            variant_product.append(pid)
            variant_cost.append(cost)
            variant_price.append(price)

    num_variants = var_id_seq
    writer.write_table(
        7,
        "products",
        [
            "product_id", "category_id", "brand_id", "primary_supplier_id", "slug", "name",
            "description", "lifecycle_status", "tax_class", "is_returnable", "launched_at", "created_at",
        ],
        products_rows,
    )
    del products_rows

    writer.write_table(
        8,
        "product_variants",
        [
            "variant_id", "product_id", "sku", "barcode_ean", "color", "size_label",
            "material_or_spec", "unit_cost", "list_price", "weight_kg", "is_active", "created_at",
        ],
        variants_rows,
    )
    del variants_rows

    # -------------------------------------------------------------------------
    # 9. warehouses (8 rows) & 10. inventory_levels (21,000 rows: 6 wh/variant)
    # -------------------------------------------------------------------------
    warehouses = [
        (1, "WH-US-EAST", "Newark Fulfillment Hub", "Newark", "US", "NA", 250000, 1),
        (2, "WH-US-WEST", "Ontario Logistics Center", "Ontario", "US", "NA", 220000, 1),
        (3, "WH-CA-TOR", "Mississauga Distribution Hub", "Mississauga", "CA", "NA", 120000, 1),
        (4, "WH-EU-CENTRAL", "Frankfurt EuroHub", "Frankfurt", "DE", "EMEA", 190000, 1),
        (5, "WH-UK-LON", "Midlands Fulfillment Center", "Coventry", "GB", "EMEA", 140000, 1),
        (6, "WH-APAC-IN", "Bhiwandi Mega Warehouse", "Mumbai", "IN", "APAC", 210000, 1),
        (7, "WH-APAC-SG", "Jurong Regional Hub", "Singapore", "SG", "APAC", 110000, 1),
        (8, "WH-LATAM-BR", "Campinas Fulfillment Node", "Campinas", "BR", "LATAM", 95000, 1),
    ]
    region_warehouses = {
        "NA": [1, 2, 3],
        "EMEA": [4, 5],
        "APAC": [6, 7],
        "LATAM": [8, 1],
    }
    writer.write_table(
        9,
        "warehouses",
        ["warehouse_id", "code", "name", "city", "country_code", "region", "max_capacity_units", "is_active"],
        warehouses,
    )

    inventory_rows: list[tuple[Any, ...]] = []
    inv_id_seq = 0
    all_wh_ids = [1, 2, 3, 4, 5, 6, 7, 8]
    for vid in range(1, num_variants + 1):
        stocked_whs = sorted(rng.sample(all_wh_ids, k=6))
        for wid in stocked_whs:
            inv_id_seq += 1
            on_hand = rng.randint(0, 420)
            reserved = rng.randint(0, min(on_hand, 45))
            reorder_pt = rng.choice([15, 25, 40, 60])
            reorder_qty = reorder_pt * 4
            restocked = end_now - dt.timedelta(days=rng.randint(2, 75))
            updated = end_now - dt.timedelta(hours=rng.randint(1, 72))
            inventory_rows.append((
                inv_id_seq, wid, vid, on_hand, reserved,
                reorder_pt, reorder_qty, fmt_dt(restocked), fmt_dt(updated),
            ))

    writer.write_table(
        10,
        "inventory_levels",
        [
            "inventory_id", "warehouse_id", "variant_id", "quantity_on_hand",
            "quantity_reserved", "reorder_point", "reorder_quantity", "last_restocked_at", "updated_at",
        ],
        inventory_rows,
    )
    del inventory_rows

    # -------------------------------------------------------------------------
    # 11. promotions (40 rows)
    # -------------------------------------------------------------------------
    promo_defs: list[tuple[Any, ...]] = []
    promo_meta: dict[int, tuple[str, float, float]] = {}  # pid -> (type, val, min_subtotal)
    for pmid in range(1, 41):
        p_start = base_start + dt.timedelta(days=(pmid - 1) * 24)
        p_end = p_start + dt.timedelta(days=90)
        if pmid % 5 == 0:
            ptype, pval, min_sub = "FREE_SHIPPING", 0.0, 50.0
            code = f"FREESHIP{pmid:02d}"
            pname = f"Free Shipping Event #{pmid}"
        elif pmid % 3 == 0:
            ptype, pval, min_sub = "FIXED_AMOUNT", float(rng.choice([10, 15, 25, 40])), 100.0
            code = f"SAVE{int(pval)}X{pmid:02d}"
            pname = f"Flat ${int(pval)} Off Campaign #{pmid}"
        else:
            ptype, pval, min_sub = "PERCENTAGE", float(rng.choice([10, 15, 20, 25])), 60.0
            code = f"PROMO{int(pval)}P{pmid:02d}"
            pname = f"Seasonal {int(pval)}% Off Sale #{pmid}"

        scoped_cat = rng.choice(leaf_category_ids) if pmid % 4 == 0 else None
        ulimit = 5000 if pmid % 2 == 0 else None
        promo_meta[pmid] = (ptype, pval, min_sub)
        promo_defs.append([
            pmid, code, pname, ptype, f"{pval:.2f}", f"{min_sub:.2f}",
            scoped_cat, ulimit, 0, fmt_dt(p_start), fmt_dt(p_end), 1,
        ])

    # -------------------------------------------------------------------------
    # 12. orders (36,000), 13. order_items (~78,000), 14. payments, 15. shipments,
    # 16. returns, 17. product_reviews, 18. support_tickets
    # -------------------------------------------------------------------------
    num_orders = 36_000
    orders_rows: list[tuple[Any, ...]] = []
    order_items_rows: list[tuple[Any, ...]] = []
    payments_rows: list[tuple[Any, ...]] = []
    shipments_rows: list[tuple[Any, ...]] = []
    returns_rows: list[tuple[Any, ...]] = []
    reviews_rows: list[tuple[Any, ...]] = []
    tickets_rows: list[tuple[Any, ...]] = []

    sales_channels = ["WEB", "MOBILE_APP", "MARKETPLACE", "B2B_PORTAL"]
    sales_weights = [46, 36, 13, 5]
    pay_methods_by_region = {
        "NA": (["CREDIT_CARD", "DEBIT_CARD", "WALLET", "BNPL"], [52, 20, 18, 10], ["STRIPE", "PAYPAL", "KLARNA"]),
        "EMEA": (["CREDIT_CARD", "WALLET", "BNPL", "BANK_TRANSFER"], [40, 25, 20, 15], ["ADYEN", "STRIPE", "KLARNA"]),
        "APAC": (["UPI", "CREDIT_CARD", "WALLET", "DEBIT_CARD"], [42, 26, 20, 12], ["RAZORPAY", "STRIPE", "PAYPAL"]),
        "LATAM": (["CREDIT_CARD", "DEBIT_CARD", "BANK_TRANSFER", "WALLET"], [48, 24, 16, 12], ["STRIPE", "ADYEN", "PAYPAL"]),
    }
    carriers_by_region = {
        "NA": ["FEDEX", "UPS", "USPS"],
        "EMEA": ["DHL", "UPS", "FEDEX"],
        "APAC": ["BLUEDART", "DHL", "FEDEX"],
        "LATAM": ["DHL", "FEDEX", "UPS"],
    }

    # Weight customer selection by loyalty tier so VIP/GOLD order more often
    cust_weights = [1.0 if cust_segment[c] == 1 else (1.8 if cust_segment[c] == 2 else (3.0 if cust_segment[c] == 3 else 5.0)) for c in range(1, num_customers + 1)]
    cust_population = list(range(1, num_customers + 1))
    chosen_customers = rng.choices(cust_population, weights=cust_weights, k=num_orders)

    oi_id_seq = 0
    pay_id_seq = 0
    ship_id_seq = 0
    ret_id_seq = 0
    rev_id_seq = 0
    tck_id_seq = 0

    promo_usage_counts = [0] * 41

    for oid in range(1, num_orders + 1):
        cid = chosen_customers[oid - 1]
        reg_dt = cust_reg_dt[cid]
        avail_secs = max(3600, int((end_now - reg_dt).total_seconds()))
        placed_dt = reg_dt + dt.timedelta(seconds=rng.randint(600, avail_secs))
        order_num = f"ORD-{placed_dt.year}-{oid:07d}"

        c_addrs = cust_addresses[cid]
        ship_addr = c_addrs[0]
        bill_addr = c_addrs[1] if len(c_addrs) > 1 else c_addrs[0]
        region = cust_region[cid]
        seg_id = cust_segment[cid]
        s_chan = rng.choices(sales_channels, weights=sales_weights, k=1)[0]

        # Decide base lifecycle status depending on how recent the order is
        age_days = (end_now - placed_dt).days
        if age_days < 3:
            ostatus = rng.choices(["PENDING", "PAID", "FULFILLING", "SHIPPED"], weights=[20, 35, 25, 20], k=1)[0]
        elif age_days < 10:
            ostatus = rng.choices(["SHIPPED", "DELIVERED", "CANCELLED"], weights=[35, 58, 7], k=1)[0]
        else:
            ostatus = rng.choices(["DELIVERED", "CANCELLED", "REFUNDED"], weights=[86, 8, 6], k=1)[0]

        # Generate 1..5 line items (avg ~2.16 -> ~77,800 order_items)
        n_items = rng.choices([1, 2, 3, 4, 5], weights=[34, 34, 18, 10, 4], k=1)[0]
        chosen_vars = rng.sample(range(1, num_variants + 1), k=n_items)

        wh_pool = region_warehouses[region]
        primary_wh = wh_pool[0] if rng.random() < 0.72 else rng.choice(wh_pool)

        # Optional promo (~26% of orders)
        promo_id: int | None = None
        if rng.random() < 0.26:
            promo_id = rng.randint(1, 40)

        raw_lines: list[tuple[int, int, int, float, float]] = []
        subtotal = 0.0
        for vid in chosen_vars:
            qty = rng.choices([1, 2, 3, 4], weights=[68, 22, 7, 3], k=1)[0]
            uprice = variant_price[vid]
            ucost = variant_cost[vid]
            item_wh = primary_wh if rng.random() < 0.88 else rng.choice(wh_pool)
            raw_lines.append((vid, item_wh, qty, uprice, ucost))
            subtotal += qty * uprice
        subtotal = round(subtotal, 2)

        # Calculate order discount safely (cap <= 45% of subtotal so total > 0 always)
        discount_total = 0.0
        free_ship_promo = False
        if promo_id is not None:
            ptype, pval, min_sub = promo_meta[promo_id]
            if subtotal >= min_sub:
                promo_usage_counts[promo_id] += 1
                if ptype == "PERCENTAGE":
                    discount_total = round(subtotal * (pval / 100.0), 2)
                elif ptype == "FIXED_AMOUNT":
                    discount_total = round(min(pval, subtotal * 0.40), 2)
                elif ptype == "FREE_SHIPPING":
                    free_ship_promo = True
            else:
                promo_id = None
        elif seg_id in (3, 4):
            # Loyalty automatic discount
            pct = 0.075 if seg_id == 3 else 0.12
            discount_total = round(subtotal * pct, 2)

        discount_total = min(discount_total, round(subtotal * 0.45, 2))

        # Shipping & tax
        if free_ship_promo or seg_id in (3, 4) or subtotal >= 150.0:
            shipping_amt = 0.0
        else:
            shipping_amt = round(rng.choice([6.99, 9.99, 12.99, 16.99]), 2)

        tax_rate = 0.0825 if region == "NA" else (0.18 if region == "APAC" else 0.19)

        # Build line items so line discounts and taxes sum cleanly
        order_tax_sum = 0.0
        remaining_disc = discount_total
        current_order_items: list[tuple[int, int, int, float, str]] = []  # (oi_id, vid, qty, line_total, istatus)

        for idx_l, (vid, item_wh, qty, uprice, ucost) in enumerate(raw_lines):
            oi_id_seq += 1
            gross_line = round(qty * uprice, 2)
            if idx_l == len(raw_lines) - 1:
                ldisc = round(min(remaining_disc, gross_line * 0.5), 2)
            else:
                ldisc = round(min(remaining_disc, discount_total * (gross_line / subtotal)), 2)
                remaining_disc = round(max(0.0, remaining_disc - ldisc), 2)

            taxable_line = max(0.0, gross_line - ldisc)
            ltax = round(taxable_line * tax_rate, 2)
            ltotal = round(taxable_line + ltax, 2)
            order_tax_sum = round(order_tax_sum + ltax, 2)

            if ostatus in ("PENDING", "PAID", "FULFILLING"):
                istatus = "ALLOCATED"
            elif ostatus == "SHIPPED":
                istatus = "SHIPPED"
            elif ostatus == "CANCELLED":
                istatus = "CANCELLED"
            else:
                istatus = "DELIVERED"

            wh_val = None if ostatus == "CANCELLED" else item_wh
            order_items_rows.append([
                oi_id_seq, oid, vid, wh_val, qty,
                f"{uprice:.2f}", f"{ucost:.2f}", f"{ldisc:.2f}", f"{ltax:.2f}", f"{ltotal:.2f}", istatus,
            ])
            current_order_items.append((oi_id_seq, vid, qty, ltotal, istatus))

        # Recompute exact discount_amount from lines for strict arithmetic identity
        actual_disc_sum = round(sum(float(order_items_rows[len(order_items_rows) - len(raw_lines) + k][7]) for k in range(len(raw_lines))), 2)
        total_amt = round(subtotal - actual_disc_sum + shipping_amt + order_tax_sum, 2)
        cancelled_dt = (placed_dt + dt.timedelta(hours=rng.randint(1, 36))) if ostatus == "CANCELLED" else None

        orders_rows.append((
            oid, order_num, cid, ship_addr, bill_addr, promo_id, ostatus,
            s_chan, "USD", f"{subtotal:.2f}", f"{actual_disc_sum:.2f}",
            f"{shipping_amt:.2f}", f"{order_tax_sum:.2f}", f"{total_amt:.2f}",
            fmt_dt(placed_dt), fmt_dt(cancelled_dt),
        ))

        # ---------------------------------------------------------------------
        # Payments for this order
        # ---------------------------------------------------------------------
        pmethods, pweights, pproviders = pay_methods_by_region[region]
        pmeth = rng.choices(pmethods, weights=pweights, k=1)[0]
        pprov = rng.choice(pproviders)

        failed_payment_occurred = False
        if ostatus == "PENDING":
            pay_id_seq += 1
            payments_rows.append((
                pay_id_seq, oid, pmeth, pprov, "CAPTURE", "PENDING",
                f"{total_amt:.2f}", f"TXN-{pay_id_seq:08d}-P", None,
                fmt_dt(placed_dt + dt.timedelta(minutes=2)),
            ))
        elif ostatus == "CANCELLED":
            # 60% of cancelled orders had a failed payment attempt
            if rng.random() < 0.60:
                pay_id_seq += 1
                failed_payment_occurred = True
                freason = rng.choice(["INSUFFICIENT_FUNDS", "FRAUD_BLOCK", "EXPIRED_CARD"])
                payments_rows.append((
                    pay_id_seq, oid, pmeth, pprov, "CAPTURE", "FAILED",
                    f"{total_amt:.2f}", f"TXN-{pay_id_seq:08d}-F", freason,
                    fmt_dt(placed_dt + dt.timedelta(minutes=3)),
                ))
        else:
            # 11% had an initial failed attempt before retry succeeded
            if rng.random() < 0.11:
                pay_id_seq += 1
                failed_payment_occurred = True
                freason = rng.choice(["INSUFFICIENT_FUNDS", "EXPIRED_CARD"])
                payments_rows.append((
                    pay_id_seq, oid, pmeth, pprov, "CAPTURE", "FAILED",
                    f"{total_amt:.2f}", f"TXN-{pay_id_seq:08d}-R1", freason,
                    fmt_dt(placed_dt + dt.timedelta(minutes=1)),
                ))
            pay_id_seq += 1
            payments_rows.append((
                pay_id_seq, oid, pmeth, pprov, "CAPTURE", "SUCCEEDED",
                f"{total_amt:.2f}", f"TXN-{pay_id_seq:08d}-OK", None,
                fmt_dt(placed_dt + dt.timedelta(minutes=8)),
            ))

        # ---------------------------------------------------------------------
        # Shipments (for SHIPPED, DELIVERED, REFUNDED orders)
        # ---------------------------------------------------------------------
        delivered_dt: dt.datetime | None = None
        is_delayed_shipment = False
        if ostatus in ("SHIPPED", "DELIVERED", "REFUNDED"):
            distinct_whs = sorted({raw_lines[k][1] for k in range(len(raw_lines))})
            for s_idx, swid in enumerate(distinct_whs):
                ship_id_seq += 1
                carrier = rng.choice(carriers_by_region[region])
                slevel = rng.choices(["STANDARD", "EXPRESS", "NEXT_DAY", "FREIGHT"], weights=[62, 25, 10, 3], k=1)[0]
                shipped_dt = placed_dt + dt.timedelta(hours=rng.randint(6, 48))
                sla_days = 1 if slevel == "NEXT_DAY" else (3 if slevel == "EXPRESS" else 6)
                est_deliv = shipped_dt + dt.timedelta(days=sla_days)

                # Intentional ontology bottleneck signal:
                # WH-US-WEST (2) + FEDEX + STANDARD or WH-APAC-IN (6) + BLUEDART -> 34% delay rate!
                bottleneck = (swid == 2 and carrier == "FEDEX" and slevel == "STANDARD") or (swid == 6 and carrier == "BLUEDART")
                delay_prob = 0.34 if bottleneck else 0.05

                if ostatus == "SHIPPED":
                    if rng.random() < delay_prob:
                        s_status = "DELAYED"
                        is_delayed_shipment = True
                    else:
                        s_status = rng.choices(["LABEL_CREATED", "IN_TRANSIT", "OUT_FOR_DELIVERY"], weights=[15, 60, 25], k=1)[0]
                    deliv_val = None
                else:
                    if rng.random() < delay_prob:
                        # Delivered late (or still marked DELAYED on active escalation)
                        is_delayed_shipment = True
                        deliv_val = est_deliv + dt.timedelta(days=rng.randint(2, 6))
                        if deliv_val > end_now:
                            deliv_val = end_now - dt.timedelta(hours=2)
                        s_status = "DELIVERED"
                    else:
                        deliv_val = shipped_dt + dt.timedelta(days=rng.randint(1, sla_days))
                        if deliv_val > end_now:
                            deliv_val = end_now - dt.timedelta(hours=1)
                        s_status = "DELIVERED"
                    if s_idx == 0:
                        delivered_dt = deliv_val

                actual_ship_cost = round(rng.uniform(4.20, 22.50), 2)
                trk = f"TRK-{carrier[:3]}-{ship_id_seq:08d}"
                shipments_rows.append((
                    ship_id_seq, oid, swid, carrier, slevel, trk, s_status,
                    f"{actual_ship_cost:.2f}", fmt_dt(shipped_dt), fmt_dt(est_deliv), fmt_dt(deliv_val),
                ))

        # ---------------------------------------------------------------------
        # Returns & Refunds (on DELIVERED / REFUNDED orders)
        # ---------------------------------------------------------------------
        order_return_id_for_ticket: int | None = None
        order_had_defect_return = False

        if ostatus in ("DELIVERED", "REFUNDED") and delivered_dt is not None:
            for k_idx, (oi_id, vid, qty, ltotal, _ist) in enumerate(current_order_items):
                pid = variant_product[vid]
                sup_id = prod_supplier[pid]
                is_ret_allowed = prod_returnable[pid]

                # Ontology signal: defect-prone suppliers have 26% return rate vs 4.5% baseline!
                base_ret_prob = 0.26 if sup_id in defect_prone_suppliers else 0.045
                if ostatus == "REFUNDED" and k_idx == 0:
                    do_return = True
                else:
                    do_return = rng.random() < base_ret_prob

                if do_return:
                    ret_id_seq += 1
                    q_ret = rng.randint(1, qty)
                    if sup_id in defect_prone_suppliers:
                        reason = rng.choices(
                            ["DEFECTIVE", "NOT_AS_DESCRIBED", "DAMAGED_IN_TRANSIT"],
                            weights=[72, 18, 10], k=1
                        )[0]
                    elif is_ret_allowed == 0:
                        reason = rng.choice(["DEFECTIVE", "DAMAGED_IN_TRANSIT"])
                    else:
                        reason = rng.choices(
                            ["WRONG_SIZE", "CHANGED_MIND", "NOT_AS_DESCRIBED", "DEFECTIVE", "DAMAGED_IN_TRANSIT"],
                            weights=[34, 28, 16, 12, 10], k=1
                        )[0]

                    if reason == "DEFECTIVE":
                        order_had_defect_return = True

                    req_dt = min(end_now - dt.timedelta(hours=1), delivered_dt + dt.timedelta(days=rng.randint(1, 14)))
                    if req_dt < delivered_dt:
                        req_dt = delivered_dt + dt.timedelta(minutes=30)

                    if ostatus == "REFUNDED":
                        r_status = "REFUNDED"
                    else:
                        r_status = rng.choices(
                            ["REFUNDED", "RECEIVED", "APPROVED", "REQUESTED", "REJECTED"],
                            weights=[58, 14, 12, 10, 6], k=1
                        )[0]

                    cond = None
                    res_dt = None
                    if r_status in ("RECEIVED", "REFUNDED", "REJECTED"):
                        cond = "DAMAGED" if reason in ("DEFECTIVE", "DAMAGED_IN_TRANSIT") else rng.choice(["UNOPENED", "RESELLABLE"])
                        res_dt = min(end_now, req_dt + dt.timedelta(days=rng.randint(2, 8)))

                    refund_amt = round(ltotal * (q_ret / qty), 2) if r_status == "REFUNDED" else 0.0
                    rma = f"RMA-{req_dt.year}-{ret_id_seq:06d}"

                    returns_rows.append((
                        ret_id_seq, rma, oid, oi_id, cid, q_ret, reason,
                        cond, r_status, f"{refund_amt:.2f}", fmt_dt(req_dt), fmt_dt(res_dt),
                    ))
                    order_return_id_for_ticket = ret_id_seq

                    # Update order_item status to RETURNED when refunded/received
                    if r_status in ("REFUNDED", "RECEIVED"):
                        oi_row_idx = len(order_items_rows) - len(current_order_items) + k_idx
                        order_items_rows[oi_row_idx][10] = "RETURNED"

                    # Create matching REFUND payment record when refunded
                    if r_status == "REFUNDED" and refund_amt > 0:
                        pay_id_seq += 1
                        payments_rows.append((
                            pay_id_seq, oid, pmeth, pprov, "REFUND", "SUCCEEDED",
                            f"{refund_amt:.2f}", f"TXN-{pay_id_seq:08d}-RF", None,
                            fmt_dt(res_dt or req_dt),
                        ))

            # -----------------------------------------------------------------
            # Product Reviews (~38% of delivered orders leave a review)
            # -----------------------------------------------------------------
            if rng.random() < 0.38:
                oi_id, vid, _qty, _ltot, _ist = rng.choice(current_order_items)
                pid = variant_product[vid]
                sup_id = prod_supplier[pid]
                rev_id_seq += 1

                if sup_id in defect_prone_suppliers:
                    rating = rng.choices([1, 2, 3, 4, 5], weights=[42, 33, 13, 7, 5], k=1)[0]
                else:
                    rating = rng.choices([1, 2, 3, 4, 5], weights=[3, 5, 12, 36, 44], k=1)[0]

                if rating >= 4:
                    sent = "POSITIVE"
                    rtitle = rng.choice(["Great build quality", "Exceeded expectations", "Worth every penny", "Solid everyday performance"])
                    rbody = "Arrived well packaged and performs exactly as described. Would buy again."
                elif rating == 3:
                    sent = "NEUTRAL"
                    rtitle = rng.choice(["Decent for the price", "Good but room for improvement", "Average experience"])
                    rbody = "Works fine overall, though packaging and finish could be slightly better."
                else:
                    sent = "NEGATIVE"
                    rtitle = rng.choice(["Stopped working quickly", "Quality control issue", "Disappointed with durability", "Defective unit received"])
                    rbody = "Experienced hardware/material defects within the first week of use. Had to request a return."

                rev_dt = min(end_now, delivered_dt + dt.timedelta(days=rng.randint(2, 21)))
                helpful = rng.randint(0, 35) if rating <= 2 else rng.randint(0, 14)
                mod_st = "FLAGGED" if rng.random() < 0.02 else "PUBLISHED"

                reviews_rows.append((
                    rev_id_seq, pid, cid, oi_id, rating, sent, rtitle, rbody,
                    helpful, mod_st, fmt_dt(rev_dt),
                ))

        # ---------------------------------------------------------------------
        # Support Tickets (correlated with delays, defects, and payment failures)
        # ---------------------------------------------------------------------
        ticket_reason: str | None = None
        if order_had_defect_return and rng.random() < 0.65:
            ticket_reason = "PRODUCT_DEFECT"
        elif is_delayed_shipment and rng.random() < 0.55:
            ticket_reason = "LATE_DELIVERY"
        elif order_return_id_for_ticket is not None and rng.random() < 0.35:
            ticket_reason = "RETURN_REFUND"
        elif failed_payment_occurred and rng.random() < 0.30:
            ticket_reason = "PAYMENT_ISSUE"
        elif rng.random() < 0.03:
            ticket_reason = "ACCOUNT_ACCESS"

        if ticket_reason is not None:
            tck_id_seq += 1
            t_open = min(end_now - dt.timedelta(minutes=30), placed_dt + dt.timedelta(days=rng.randint(1, 12)))
            tck_num = f"TCK-{t_open.year}-{tck_id_seq:06d}"

            if seg_id == 4:
                prio = "URGENT" if ticket_reason in ("LATE_DELIVERY", "PRODUCT_DEFECT") else "HIGH"
            elif seg_id == 3:
                prio = "HIGH"
            else:
                prio = rng.choices(["LOW", "MEDIUM", "HIGH"], weights=[25, 55, 20], k=1)[0]

            t_status = rng.choices(
                ["RESOLVED", "CLOSED", "IN_PROGRESS", "WAITING_CUSTOMER", "OPEN"],
                weights=[42, 34, 10, 7, 7], k=1
            )[0]
            if t_status in ("RESOLVED", "CLOSED"):
                t_res = min(end_now, t_open + dt.timedelta(hours=rng.randint(2, 96)))
                csat = rng.choices([1, 2, 3, 4, 5], weights=[15, 20, 25, 25, 15], k=1)[0] if ticket_reason in ("LATE_DELIVERY", "PRODUCT_DEFECT") else rng.choices([3, 4, 5], weights=[15, 40, 45], k=1)[0]
            else:
                t_res = None
                csat = None

            subj_map = {
                "PRODUCT_DEFECT": f"Defective item received on order {order_num}",
                "LATE_DELIVERY": f"Shipment delayed past SLA for order {order_num}",
                "RETURN_REFUND": f"Refund status inquiry for order {order_num}",
                "PAYMENT_ISSUE": f"Payment decline / billing question on {order_num}",
                "ACCOUNT_ACCESS": "Unable to update saved account preferences",
            }
            linked_oid = None if ticket_reason == "ACCOUNT_ACCESS" else oid
            linked_rid = order_return_id_for_ticket if ticket_reason in ("PRODUCT_DEFECT", "RETURN_REFUND") else None

            tickets_rows.append((
                tck_id_seq, tck_num, cid, linked_oid, linked_rid, ticket_reason,
                prio, t_status, subj_map[ticket_reason], csat, fmt_dt(t_open), fmt_dt(t_res),
            ))

    # Update promotions times_used before writing promotions table
    for pmid in range(1, 41):
        promo_defs[pmid - 1][8] = promo_usage_counts[pmid]

    writer.write_table(
        11,
        "promotions",
        [
            "promotion_id", "code", "name", "discount_type", "discount_value",
            "min_order_subtotal", "applies_to_category_id", "usage_limit",
            "times_used", "starts_at", "ends_at", "is_active",
        ],
        promo_defs,
    )
    writer.write_table(
        12,
        "orders",
        [
            "order_id", "order_number", "customer_id", "shipping_address_id", "billing_address_id",
            "promotion_id", "order_status", "sales_channel", "currency_code", "subtotal_amount",
            "discount_amount", "shipping_amount", "tax_amount", "total_amount", "placed_at", "cancelled_at",
        ],
        orders_rows,
    )
    writer.write_table(
        13,
        "order_items",
        [
            "order_item_id", "order_id", "variant_id", "fulfilled_warehouse_id", "quantity",
            "unit_list_price", "unit_cost_snapshot", "line_discount_amount", "line_tax_amount",
            "line_total_amount", "item_status",
        ],
        order_items_rows,
    )
    writer.write_table(
        14,
        "payments",
        [
            "payment_id", "order_id", "payment_method", "provider", "transaction_type",
            "payment_status", "amount", "provider_tx_ref", "failure_reason", "processed_at",
        ],
        payments_rows,
    )
    writer.write_table(
        15,
        "shipments",
        [
            "shipment_id", "order_id", "warehouse_id", "carrier", "service_level",
            "tracking_number", "shipment_status", "shipping_cost_actual",
            "shipped_at", "estimated_delivery_at", "delivered_at",
        ],
        shipments_rows,
    )
    writer.write_table(
        16,
        "returns",
        [
            "return_id", "rma_number", "order_id", "order_item_id", "customer_id",
            "quantity_returned", "reason_code", "inspection_condition", "return_status",
            "refund_amount", "requested_at", "resolved_at",
        ],
        returns_rows,
    )
    writer.write_table(
        17,
        "product_reviews",
        [
            "review_id", "product_id", "customer_id", "order_item_id", "rating",
            "sentiment_label", "title", "review_body", "helpful_votes",
            "moderation_status", "created_at",
        ],
        reviews_rows,
    )
    writer.write_table(
        18,
        "support_tickets",
        [
            "ticket_id", "ticket_number", "customer_id", "order_id", "return_id",
            "issue_category", "priority", "ticket_status", "subject", "csat_score",
            "opened_at", "resolved_at",
        ],
        tickets_rows,
    )

    writer.close()
    elapsed = time.perf_counter() - t0
    sql_mb = SQL_DUMP_PATH.stat().st_size / (1024 * 1024)
    print(f"\nDone in {elapsed:.2f}s! Total rows generated: {writer.total_rows:,}")
    print(f"SQL dump: {SQL_DUMP_PATH} ({sql_mb:.2f} MB)")
    print(f"CSV dir : {CSV_DIR} (18 files)")


if __name__ == "__main__":
    main()
