#!/usr/bin/env python3
"""
Streams /Volumes/outside/learning/ontology/data/seed_data.sql into the Hostinger
MariaDB/MySQL database and verifies exact row counts and referential/ontology signals.
"""

from __future__ import annotations

import pathlib
import time
import pymysql
from apply_schema import load_env

BASE_DIR = pathlib.Path(__file__).resolve().parent
SQL_DUMP_PATH = BASE_DIR / "data" / "seed_data.sql"


def iter_sql_statements(sql_path: pathlib.Path):
    """Yields complete SQL statements from seed_data.sql without loading everything into RAM."""
    buf: list[str] = []
    with sql_path.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped.startswith("--"):
                continue
            buf.append(line)
            if stripped.endswith(";"):
                stmt = "".join(buf).strip()
                buf.clear()
                if stmt:
                    yield stmt


def main() -> None:
    env = load_env(BASE_DIR / ".env")
    host = env["DB_HOST"]
    port = int(env.get("DB_PORT", "3306"))
    user = env["DB_USER"]
    password = env["DB_PASSWORD"]
    database = env["DB_NAME"]

    print(f"Connecting to {host}:{port}/{database} ...")
    conn = pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        charset="utf8mb4",
        connect_timeout=20,
        read_timeout=180,
        write_timeout=180,
        autocommit=False,
    )

    t0 = time.perf_counter()
    stmt_count = 0
    current_table = ""
    table_start = t0

    try:
        with conn.cursor() as cur:
            for stmt in iter_sql_statements(SQL_DUMP_PATH):
                upper_prefix = stmt[:40].upper()
                if upper_prefix.startswith("TRUNCATE TABLE "):
                    current_table = stmt.split()[2].rstrip(";")
                    table_start = time.perf_counter()
                cur.execute(stmt)
                stmt_count += 1
                if upper_prefix.startswith("COMMIT") and current_table:
                    conn.commit()
                    dt_s = time.perf_counter() - table_start
                    print(f"  Loaded {current_table:<20} ({dt_s:.2f}s)")
                    current_table = ""
            conn.commit()

            total_load_s = time.perf_counter() - t0
            print(f"\nExecuted {stmt_count} statements in {total_load_s:.2f}s. Verifying live row counts...\n")

            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = %s
                ORDER BY table_name
                """,
                (database,),
            )
            tables = [r[0] for r in cur.fetchall()]
            union_sql = " UNION ALL ".join(
                f"SELECT '{t}' AS tbl, COUNT(*) AS cnt FROM {t}" for t in tables
            )
            cur.execute(union_sql)
            counts = cur.fetchall()
            grand_total = 0
            for tbl, cnt in counts:
                grand_total += cnt
                print(f"  {tbl:<22} : {cnt:>9,}")
            print(f"  {'-' * 34}")
            print(f"  {'TOTAL ROWS':<22} : {grand_total:>9,}\n")

            # Sanity-check a multi-hop ontology query (Supplier -> Product -> Variant -> OrderItem -> Defective Return)
            cur.execute(
                """
                SELECT s.code, s.name, s.reliability_score,
                       COUNT(DISTINCT oi.order_item_id) AS items_sold,
                       SUM(CASE WHEN r.reason_code = 'DEFECTIVE' THEN 1 ELSE 0 END) AS defective_returns
                FROM suppliers s
                JOIN products p ON p.primary_supplier_id = s.supplier_id
                JOIN product_variants pv ON pv.product_id = p.product_id
                JOIN order_items oi ON oi.variant_id = pv.variant_id
                LEFT JOIN returns r ON r.order_item_id = oi.order_item_id
                GROUP BY s.supplier_id, s.code, s.name, s.reliability_score
                ORDER BY defective_returns DESC
                LIMIT 5
                """
            )
            print("Sample Multi-Hop Ontology Check (Top 5 Suppliers by Defective Returns):")
            for scode, sname, rel, sold, def_ret in cur.fetchall():
                pct = (def_ret / sold * 100) if sold else 0
                print(f"  {scode} ({sname[:28]:<28} | rel={rel}) -> {def_ret}/{sold} ({pct:.1f}% defective)")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
