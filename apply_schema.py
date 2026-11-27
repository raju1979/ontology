#!/usr/bin/env python3
"""Connects to the Hostinger MySQL/MariaDB instance, executes schema.sql, and verifies tables & FKs."""

import os
import pathlib
import pymysql
from pymysql.constants import CLIENT

BASE_DIR = pathlib.Path(__file__).resolve().parent


def load_env(env_path: pathlib.Path) -> dict[str, str]:
    config: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        val = val.strip()
        if (val.startswith("'") and val.endswith("'")) or (val.startswith('"') and val.endswith('"')):
            val = val[1:-1]
        config[key.strip()] = val
    return config


def main() -> None:
    env = load_env(BASE_DIR / ".env")
    sql_script = (BASE_DIR / "schema.sql").read_text(encoding="utf-8")

    host = env["DB_HOST"]
    port = int(env.get("DB_PORT", "3306"))
    user = env["DB_USER"]
    password = env["DB_PASSWORD"]
    database = env["DB_NAME"]

    print(f"Connecting to {host}:{port} / database={database} as {user} ...")
    conn = pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        charset="utf8mb4",
        client_flag=CLIENT.MULTI_STATEMENTS,
        connect_timeout=15,
        read_timeout=60,
        write_timeout=60,
        autocommit=True,
    )

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION()")
            version = cur.fetchone()[0]
            print(f"Connected! Server version: {version}")

            # Execute statements individually for clear error diagnostics
            statements = [
                stmt.strip()
                for stmt in sql_script.split(";")
                if stmt.strip() and not all(
                    ln.strip().startswith("--") or not ln.strip()
                    for ln in stmt.strip().splitlines()
                )
            ]
            for idx, stmt in enumerate(statements, 1):
                cur.execute(stmt)
            print(f"Executed {len(statements)} SQL statements from schema.sql successfully.")

            # Verify created tables
            cur.execute(
                """
                SELECT table_name, engine, table_collation
                FROM information_schema.tables
                WHERE table_schema = %s
                ORDER BY table_name
                """,
                (database,),
            )
            tables = cur.fetchall()
            print(f"\nVerified {len(tables)} tables in '{database}':")
            for idx, (tname, engine, collation) in enumerate(tables, 1):
                print(f"  {idx:2d}. {tname:<22} ({engine}, {collation})")

            # Verify foreign keys
            cur.execute(
                """
                SELECT constraint_name, table_name, column_name,
                       referenced_table_name, referenced_column_name
                FROM information_schema.key_column_usage
                WHERE table_schema = %s
                  AND referenced_table_name IS NOT NULL
                ORDER BY table_name, constraint_name
                """,
                (database,),
            )
            fks = cur.fetchall()
            print(f"\nVerified {len(fks)} foreign key relationships:")
            for cname, tname, col, ref_table, ref_col in fks:
                print(f"  - {tname}.{col} -> {ref_table}.{ref_col} ({cname})")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
