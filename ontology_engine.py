#!/usr/bin/env python3
"""
Palantir Foundry-style Semantic & Action Ontology Engine over Hostinger MySQL.

Responsibilities:
  1. Loads declarative domain model from ontology.yaml (Object Types, Link Types,
     Derived Concepts, Governed Metrics, and Action Types).
  2. Resolves shortest multi-hop paths across the 18-table graph using BFS and compiles
     parameterized SQL JOIN queries safely (zero raw LLM-generated SQL).
  3. Evaluates formal Derived Concept axioms (e.g. DefectiveRiskSupplier, SLABottleneckRoute,
     AtRiskVIPCustomer, LowStockVariant, NegativeSentimentProduct).
  4. Computes canonical business metrics across vetted dimensions.
  5. Enforces deterministic Action Precondition Axioms before executing (or dry-running)
     database mutations, recording an immutable audit trail in ontology_action_log.
"""

from __future__ import annotations

import collections
import datetime as dt
import decimal
import json
import pathlib
from typing import Any

import pymysql
import pymysql.cursors
import yaml

from apply_schema import load_env

BASE_DIR = pathlib.Path(__file__).resolve().parent
ONTOLOGY_PATH = BASE_DIR / "ontology.yaml"


def _json_safe(obj: Any) -> Any:
    """Converts Decimal/datetime objects from pymysql into JSON-serializable primitives."""
    if isinstance(obj, decimal.Decimal):
        return float(obj)
    if isinstance(obj, (dt.datetime, dt.date)):
        return obj.isoformat(sep=" ")
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


class OntologyEngine:
    def __init__(self, ontology_path: pathlib.Path = ONTOLOGY_PATH, env_path: pathlib.Path | None = None) -> None:
        self.spec: dict[str, Any] = yaml.safe_load(ontology_path.read_text(encoding="utf-8"))
        self.object_types: dict[str, dict[str, Any]] = self.spec["object_types"]
        self.link_types: list[dict[str, Any]] = self.spec["link_types"]
        self.derived_concepts: dict[str, dict[str, Any]] = self.spec["derived_concepts"]
        self.metrics: dict[str, dict[str, Any]] = self.spec["metrics"]
        self.action_types: dict[str, dict[str, Any]] = self.spec["action_types"]

        self.env = load_env(env_path or (BASE_DIR / ".env"))
        self._adj = self._build_adjacency_graph()

    def _connect(self, autocommit: bool = True) -> pymysql.Connection:
        return pymysql.connect(
            host=self.env["DB_HOST"],
            port=int(self.env.get("DB_PORT", "3306")),
            user=self.env["DB_USER"],
            password=self.env["DB_PASSWORD"],
            database=self.env["DB_NAME"],
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
            connect_timeout=15,
            read_timeout=60,
            write_timeout=60,
            autocommit=autocommit,
        )

    def _build_adjacency_graph(self) -> dict[str, list[dict[str, Any]]]:
        """Builds weighted bidirectional semantic graph for causal Dijkstra pathfinding."""
        # Taxonomy/grouping edges get higher traversal cost so paths never cut across
        # shared Category/Brand/Promotion/Segment hubs when a direct transactional lineage exists.
        grouping_edges = {
            "categorizes_product", "owns_product", "scopes_promotion",
            "discounts_order", "classifies_customer", "parent_of_category",
        }
        adj: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
        for link in self.link_types:
            src = link["source"]
            tgt = link["target"]
            weight = 4 if link["name"] in grouping_edges else 1
            adj[src].append({
                "edge_name": link["name"],
                "from_obj": src,
                "to_obj": tgt,
                "from_col": link["source_col"],
                "to_col": link["target_col"],
                "weight": weight,
            })
            if src != tgt:
                adj[tgt].append({
                    "edge_name": link["inverse_name"],
                    "from_obj": tgt,
                    "to_obj": src,
                    "from_col": link["target_col"],
                    "to_col": link["source_col"],
                    "weight": weight,
                })
        return adj

    def find_ontology_path(self, source_type: str, target_type: str) -> list[dict[str, Any]]:
        """Finds lowest-cost causal semantic relationship chain between two Object Types (Dijkstra)."""
        import heapq

        if source_type not in self.object_types:
            raise ValueError(f"Unknown source object_type '{source_type}'. Valid: {list(self.object_types)}")
        if target_type not in self.object_types:
            raise ValueError(f"Unknown target object_type '{target_type}'. Valid: {list(self.object_types)}")
        if source_type == target_type:
            return []

        heap: list[tuple[int, int, str, list[dict[str, Any]]]] = [(0, 0, source_type, [])]
        best_cost: dict[str, int] = {source_type: 0}
        tie = 0

        while heap:
            cost, _, curr, path = heapq.heappop(heap)
            if curr == target_type:
                return path
            if cost > best_cost.get(curr, 10**9):
                continue
            for edge in self._adj[curr]:
                nxt = edge["to_obj"]
                ncost = cost + int(edge["weight"])
                if ncost < best_cost.get(nxt, 10**9):
                    best_cost[nxt] = ncost
                    tie += 1
                    heapq.heappush(heap, (ncost, tie, nxt, path + [edge]))
        raise ValueError(f"No semantic link path connects {source_type} to {target_type}.")

    # =========================================================================
    # TOOL 1: describe_ontology
    # =========================================================================
    def describe_ontology(self) -> dict[str, Any]:
        """Returns compact semantic catalog of Object Types, Links, Concepts, Metrics, and Actions."""
        return {
            "domain": self.spec["domain"],
            "object_types": {
                name: {
                    "table": cfg["table"],
                    "primary_key": cfg["primary_key"],
                    "business_key": cfg.get("business_key"),
                    "domain": cfg["domain"],
                    "description": cfg["description"],
                }
                for name, cfg in self.object_types.items()
            },
            "derived_concepts": {
                name: {"base_object": cfg["base_object"], "axiom": cfg["axiom"].strip()}
                for name, cfg in self.derived_concepts.items()
            },
            "metrics": {
                name: {
                    "label": cfg["label"],
                    "unit": cfg["unit"],
                    "formula": cfg["formula_doc"],
                    "allowed_dimensions": cfg["allowed_dimensions"],
                }
                for name, cfg in self.metrics.items()
            },
            "action_types": {
                name: {
                    "target_object": cfg["target_object"],
                    "parameters": cfg["parameters"],
                    "preconditions": cfg["preconditions"],
                }
                for name, cfg in self.action_types.items()
            },
        }

    # =========================================================================
    # TOOL 2: get_object
    # =========================================================================
    def get_object(self, object_type: str, identifier: str | int) -> dict[str, Any]:
        """Fetches a single Ontology Object instance by primary_key or business_key, plus link counts."""
        if object_type not in self.object_types:
            raise ValueError(f"Unknown object_type '{object_type}'. Valid: {list(self.object_types)}")
        cfg = self.object_types[object_type]
        tbl = cfg["table"]
        pk = cfg["primary_key"]
        bkey = cfg.get("business_key")

        conn = self._connect()
        try:
            with conn.cursor() as cur:
                row = None
                if str(identifier).isdigit():
                    cur.execute(f"SELECT * FROM {tbl} WHERE {pk} = %s LIMIT 1", (int(identifier),))
                    row = cur.fetchone()
                if row is None and bkey:
                    cur.execute(f"SELECT * FROM {tbl} WHERE {bkey} = %s LIMIT 1", (str(identifier),))
                    row = cur.fetchone()
                if row is None:
                    return {"found": False, "object_type": object_type, "identifier": identifier}

                pk_val = row[pk]
                neighbor_counts: dict[str, int] = {}
                for edge in self._adj[object_type]:
                    target_cfg = self.object_types[edge["to_obj"]]
                    target_tbl = target_cfg["table"]
                    if edge["from_col"] == pk:
                        cur.execute(
                            f"SELECT COUNT(*) AS cnt FROM {target_tbl} WHERE {edge['to_col']} = %s",
                            (pk_val,),
                        )
                    else:
                        fk_val = row.get(edge["from_col"])
                        if fk_val is None:
                            neighbor_counts[f"{edge['edge_name']} ({edge['to_obj']})"] = 0
                            continue
                        cur.execute(
                            f"SELECT COUNT(*) AS cnt FROM {target_tbl} WHERE {edge['to_col']} = %s",
                            (fk_val,),
                        )
                    neighbor_counts[f"{edge['edge_name']} -> {edge['to_obj']}"] = int(cur.fetchone()["cnt"])

                return _json_safe({
                    "found": True,
                    "object_type": object_type,
                    "properties": row,
                    "linked_object_counts": neighbor_counts,
                })
        finally:
            conn.close()

    # =========================================================================
    # TOOL 3: traverse_links (Multi-Hop Ontology Graph Traversal -> Compiled SQL)
    # =========================================================================
    def traverse_links(
        self,
        source_type: str,
        identifier: str | int,
        target_type: str,
        target_status_filter: str | None = None,
        limit: int = 15,
    ) -> dict[str, Any]:
        """
        Traverses the semantic link graph from a specific source object instance
        to any connected target_type across 1..N hops, returning total count + sample objects.
        """
        limit = max(1, min(int(limit), 50))
        path = self.find_ontology_path(source_type, target_type)
        if not path:
            raise ValueError("source_type and target_type must be distinct for traversal.")

        src_cfg = self.object_types[source_type]
        tgt_cfg = self.object_types[target_type]

        # Build SQL JOIN chain dynamically from vetted ontology metadata
        joins: list[str] = []
        for idx, edge in enumerate(path):
            next_cfg = self.object_types[edge["to_obj"]]
            prev_alias = f"t{idx}"
            next_alias = f"t{idx + 1}"
            joins.append(
                f"JOIN {next_cfg['table']} {next_alias} "
                f"ON {next_alias}.{edge['to_col']} = {prev_alias}.{edge['from_col']}"
            )

        last_alias = f"t{len(path)}"
        where_clauses: list[str] = []
        params: list[Any] = []

        if str(identifier).isdigit():
            where_clauses.append(f"t0.{src_cfg['primary_key']} = %s")
            params.append(int(identifier))
        elif src_cfg.get("business_key"):
            where_clauses.append(f"t0.{src_cfg['business_key']} = %s")
            params.append(str(identifier))
        else:
            raise ValueError(f"{source_type} requires numeric primary key identifier.")

        if target_status_filter and tgt_cfg.get("status_column"):
            where_clauses.append(f"{last_alias}.{tgt_cfg['status_column']} = %s")
            params.append(target_status_filter)

        where_sql = " AND ".join(where_clauses)
        join_sql = "\n".join(joins)
        tgt_pk = tgt_cfg["primary_key"]

        count_sql = f"""
            SELECT COUNT(DISTINCT {last_alias}.{tgt_pk}) AS total_matches
            FROM {src_cfg['table']} t0
            {join_sql}
            WHERE {where_sql}
        """
        rows_sql = f"""
            SELECT DISTINCT {last_alias}.*
            FROM {src_cfg['table']} t0
            {join_sql}
            WHERE {where_sql}
            ORDER BY {last_alias}.{tgt_pk} DESC
            LIMIT {limit}
        """

        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute(count_sql, tuple(params))
                total_matches = int(cur.fetchone()["total_matches"])
                cur.execute(rows_sql, tuple(params))
                rows = cur.fetchall()
                return _json_safe({
                    "source": {"object_type": source_type, "identifier": identifier},
                    "target_type": target_type,
                    "semantic_hop_path": [
                        f"{e['from_obj']} --({e['edge_name']})--> {e['to_obj']}" for e in path
                    ],
                    "hop_count": len(path),
                    "total_matching_objects": total_matches,
                    "returned_sample_count": len(rows),
                    "objects": rows,
                })
        finally:
            conn.close()

    # =========================================================================
    # TOOL 4: query_concept (Formal Derived Concept Classifiers)
    # =========================================================================
    def query_concept(self, concept_name: str, limit: int = 15) -> dict[str, Any]:
        """Evaluates a named Derived Concept's formal axiom against the live database."""
        if concept_name not in self.derived_concepts:
            raise ValueError(
                f"Unknown concept '{concept_name}'. Valid concepts: {list(self.derived_concepts)}"
            )
        limit = max(1, min(int(limit), 50))
        concept_meta = self.derived_concepts[concept_name]

        sql_map = {
            "DefectiveRiskSupplier": f"""
                SELECT s.supplier_id, s.code AS supplier_code, s.name AS supplier_name,
                       s.status AS current_status, s.reliability_score, s.lead_time_days,
                       COUNT(DISTINCT p.product_id) AS products_supplied,
                       COUNT(DISTINCT oi.order_item_id) AS items_sold,
                       SUM(CASE WHEN r.reason_code = 'DEFECTIVE' THEN 1 ELSE 0 END) AS defective_returns,
                       ROUND(100.0 * SUM(CASE WHEN r.reason_code = 'DEFECTIVE' THEN 1 ELSE 0 END)
                             / COUNT(DISTINCT oi.order_item_id), 2) AS defective_return_rate_pct
                FROM suppliers s
                JOIN products p ON p.primary_supplier_id = s.supplier_id
                JOIN product_variants pv ON pv.product_id = p.product_id
                JOIN order_items oi ON oi.variant_id = pv.variant_id
                LEFT JOIN returns r ON r.order_item_id = oi.order_item_id
                GROUP BY s.supplier_id, s.code, s.name, s.status, s.reliability_score, s.lead_time_days
                HAVING items_sold >= 100 AND defective_return_rate_pct >= 10.0
                ORDER BY defective_return_rate_pct DESC
                LIMIT {limit}
            """,
            "SLABottleneckRoute": f"""
                SELECT w.code AS warehouse_code, w.name AS warehouse_name, w.region,
                       sh.carrier, sh.service_level,
                       COUNT(*) AS total_shipments,
                       SUM(CASE WHEN sh.shipment_status = 'DELAYED'
                                  OR (sh.delivered_at IS NOT NULL AND sh.delivered_at > sh.estimated_delivery_at)
                                THEN 1 ELSE 0 END) AS breached_shipments,
                       ROUND(100.0 * SUM(CASE WHEN sh.shipment_status = 'DELAYED'
                                                OR (sh.delivered_at IS NOT NULL AND sh.delivered_at > sh.estimated_delivery_at)
                                              THEN 1 ELSE 0 END) / COUNT(*), 2) AS sla_breach_rate_pct
                FROM shipments sh
                JOIN warehouses w ON w.warehouse_id = sh.warehouse_id
                GROUP BY w.warehouse_id, w.code, w.name, w.region, sh.carrier, sh.service_level
                HAVING total_shipments >= 100 AND sla_breach_rate_pct >= 20.0
                ORDER BY sla_breach_rate_pct DESC
                LIMIT {limit}
            """,
            "AtRiskVIPCustomer": f"""
                SELECT c.customer_id, c.email, CONCAT(c.first_name, ' ', c.last_name) AS customer_name,
                       cs.code AS loyalty_tier,
                       COUNT(DISTINCT t.ticket_id) AS total_tickets,
                       SUM(CASE WHEN t.ticket_status IN ('OPEN', 'IN_PROGRESS', 'WAITING_CUSTOMER') THEN 1 ELSE 0 END) AS open_tickets,
                       SUM(CASE WHEN t.issue_category IN ('LATE_DELIVERY', 'PRODUCT_DEFECT') THEN 1 ELSE 0 END) AS defect_or_delay_tickets,
                       ROUND(COALESCE((SELECT SUM(o.total_amount) FROM orders o WHERE o.customer_id = c.customer_id AND o.order_status != 'CANCELLED'), 0), 2) AS lifetime_spend_usd
                FROM customers c
                JOIN customer_segments cs ON cs.segment_id = c.segment_id
                JOIN support_tickets t ON t.customer_id = c.customer_id
                WHERE cs.code IN ('VIP', 'GOLD')
                GROUP BY c.customer_id, c.email, c.first_name, c.last_name, cs.code
                HAVING open_tickets >= 1 OR defect_or_delay_tickets >= 2
                ORDER BY open_tickets DESC, lifetime_spend_usd DESC
                LIMIT {limit}
            """,
            "LowStockVariant": f"""
                SELECT w.code AS warehouse_code, pv.sku, p.name AS product_name,
                       il.quantity_on_hand, il.quantity_reserved,
                       (il.quantity_on_hand - il.quantity_reserved) AS available_units,
                       il.reorder_point, il.reorder_quantity
                FROM inventory_levels il
                JOIN warehouses w ON w.warehouse_id = il.warehouse_id
                JOIN product_variants pv ON pv.variant_id = il.variant_id
                JOIN products p ON p.product_id = pv.product_id
                WHERE w.is_active = 1 AND pv.is_active = 1
                  AND (il.quantity_on_hand - il.quantity_reserved) <= il.reorder_point
                ORDER BY available_units ASC
                LIMIT {limit}
            """,
            "NegativeSentimentProduct": f"""
                SELECT p.product_id, p.slug, p.name AS product_name,
                       s.code AS supplier_code, s.name AS supplier_name, s.status AS supplier_status,
                       COUNT(pr.review_id) AS published_reviews,
                       ROUND(AVG(pr.rating), 2) AS avg_rating,
                       SUM(CASE WHEN pr.sentiment_label = 'NEGATIVE' THEN 1 ELSE 0 END) AS negative_reviews
                FROM products p
                JOIN suppliers s ON s.supplier_id = p.primary_supplier_id
                JOIN product_reviews pr ON pr.product_id = p.product_id
                WHERE pr.moderation_status = 'PUBLISHED'
                GROUP BY p.product_id, p.slug, p.name, s.code, s.name, s.status
                HAVING published_reviews >= 8 AND avg_rating < 2.60
                ORDER BY avg_rating ASC, published_reviews DESC
                LIMIT {limit}
            """,
        }

        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute(sql_map[concept_name])
                rows = cur.fetchall()
                return _json_safe({
                    "concept": concept_name,
                    "base_object": concept_meta["base_object"],
                    "formal_axiom": concept_meta["axiom"].strip(),
                    "matched_count": len(rows),
                    "instances": rows,
                })
        finally:
            conn.close()

    # =========================================================================
    # TOOL 5: compute_metric (Governed Canonical Metrics)
    # =========================================================================
    def compute_metric(
        self,
        metric_name: str,
        group_by: str | None = None,
        limit: int = 12,
    ) -> dict[str, Any]:
        """Computes a canonical ontology metric, optionally grouped by a governed dimension."""
        if metric_name not in self.metrics:
            raise ValueError(f"Unknown metric '{metric_name}'. Valid: {list(self.metrics)}")
        meta = self.metrics[metric_name]
        if group_by and group_by not in meta["allowed_dimensions"]:
            raise ValueError(
                f"Dimension '{group_by}' not valid for {metric_name}. Allowed: {meta['allowed_dimensions']}"
            )
        limit = max(1, min(int(limit), 30))

        # Build canonical query per metric
        if metric_name == "gross_merchandise_value":
            dim_map = {
                None: ("'ALL'", ""),
                "segment": ("cs.code", "JOIN customers c ON c.customer_id = o.customer_id JOIN customer_segments cs ON cs.segment_id = c.segment_id"),
                "sales_channel": ("o.sales_channel", ""),
                "region": ("a.region", "JOIN addresses a ON a.address_id = o.shipping_address_id"),
                "month": ("DATE_FORMAT(o.placed_at, '%Y-%m')", ""),
                "order_status": ("o.order_status", ""),
            }
            dim_expr, joins = dim_map[group_by]
            sql = f"""
                SELECT {dim_expr} AS dimension_value,
                       COUNT(*) AS orders_count,
                       ROUND(SUM(o.subtotal_amount), 2) AS metric_value
                FROM orders o
                {joins}
                WHERE o.order_status != 'CANCELLED'
                GROUP BY dimension_value
                ORDER BY metric_value DESC
                LIMIT {limit}
            """
        elif metric_name == "net_revenue":
            dim_map = {
                None: ("'ALL'", ""),
                "segment": ("cs.code", "JOIN customers c ON c.customer_id = o.customer_id JOIN customer_segments cs ON cs.segment_id = c.segment_id"),
                "sales_channel": ("o.sales_channel", ""),
                "region": ("a.region", "JOIN addresses a ON a.address_id = o.shipping_address_id"),
                "month": ("DATE_FORMAT(o.placed_at, '%Y-%m')", ""),
            }
            dim_expr, joins = dim_map[group_by]
            sql = f"""
                SELECT {dim_expr} AS dimension_value,
                       COUNT(DISTINCT o.order_id) AS orders_count,
                       ROUND(SUM(o.subtotal_amount - o.discount_amount) - COALESCE(SUM(r_agg.refunded_amt), 0), 2) AS metric_value
                FROM orders o
                {joins}
                LEFT JOIN (
                    SELECT order_id, SUM(refund_amount) AS refunded_amt
                    FROM returns
                    WHERE return_status = 'REFUNDED'
                    GROUP BY order_id
                ) r_agg ON r_agg.order_id = o.order_id
                WHERE o.order_status != 'CANCELLED'
                GROUP BY dimension_value
                ORDER BY metric_value DESC
                LIMIT {limit}
            """
        elif metric_name == "contribution_margin":
            dim_map = {
                None: ("'ALL'", ""),
                "category": ("cat.name", "JOIN product_variants pv ON pv.variant_id = oi.variant_id JOIN products p ON p.product_id = pv.product_id JOIN categories cat ON cat.category_id = p.category_id"),
                "brand": ("b.name", "JOIN product_variants pv ON pv.variant_id = oi.variant_id JOIN products p ON p.product_id = pv.product_id JOIN brands b ON b.brand_id = p.brand_id"),
                "supplier": ("CONCAT(s.code, ' - ', s.name)", "JOIN product_variants pv ON pv.variant_id = oi.variant_id JOIN products p ON p.product_id = pv.product_id JOIN suppliers s ON s.supplier_id = p.primary_supplier_id"),
                "warehouse": ("w.code", "JOIN warehouses w ON w.warehouse_id = oi.fulfilled_warehouse_id"),
            }
            dim_expr, joins = dim_map[group_by]
            sql = f"""
                SELECT {dim_expr} AS dimension_value,
                       SUM(oi.quantity) AS units_sold,
                       ROUND(SUM((oi.unit_list_price - oi.unit_cost_snapshot) * oi.quantity - oi.line_discount_amount), 2) AS metric_value
                FROM order_items oi
                {joins}
                WHERE oi.item_status IN ('DELIVERED', 'SHIPPED')
                GROUP BY dimension_value
                ORDER BY metric_value DESC
                LIMIT {limit}
            """
        elif metric_name == "defective_return_rate_pct":
            dim_map = {
                None: ("'ALL'", ""),
                "supplier": ("CONCAT(s.code, ' (', s.name, ')')", "JOIN suppliers s ON s.supplier_id = p.primary_supplier_id"),
                "category": ("cat.name", "JOIN categories cat ON cat.category_id = p.category_id"),
                "brand": ("b.name", "JOIN brands b ON b.brand_id = p.brand_id"),
                "product": ("p.name", ""),
            }
            dim_expr, extra_join = dim_map[group_by]
            sql = f"""
                SELECT {dim_expr} AS dimension_value,
                       COUNT(DISTINCT oi.order_item_id) AS items_sold,
                       SUM(CASE WHEN r.reason_code = 'DEFECTIVE' THEN 1 ELSE 0 END) AS defective_returns,
                       ROUND(100.0 * SUM(CASE WHEN r.reason_code = 'DEFECTIVE' THEN 1 ELSE 0 END)
                             / COUNT(DISTINCT oi.order_item_id), 2) AS metric_value
                FROM order_items oi
                JOIN product_variants pv ON pv.variant_id = oi.variant_id
                JOIN products p ON p.product_id = pv.product_id
                {extra_join}
                LEFT JOIN returns r ON r.order_item_id = oi.order_item_id
                GROUP BY dimension_value
                HAVING items_sold >= 50
                ORDER BY metric_value DESC
                LIMIT {limit}
            """
        elif metric_name == "shipment_sla_breach_pct":
            dim_map = {
                None: ("'ALL'", ""),
                "warehouse": ("w.code", "JOIN warehouses w ON w.warehouse_id = sh.warehouse_id"),
                "carrier": ("sh.carrier", ""),
                "service_level": ("sh.service_level", ""),
                "region": ("w.region", "JOIN warehouses w ON w.warehouse_id = sh.warehouse_id"),
            }
            dim_expr, extra_join = dim_map[group_by]
            sql = f"""
                SELECT {dim_expr} AS dimension_value,
                       COUNT(*) AS total_shipments,
                       SUM(CASE WHEN sh.shipment_status = 'DELAYED'
                                  OR (sh.delivered_at IS NOT NULL AND sh.delivered_at > sh.estimated_delivery_at)
                                THEN 1 ELSE 0 END) AS breached_shipments,
                       ROUND(100.0 * SUM(CASE WHEN sh.shipment_status = 'DELAYED'
                                                OR (sh.delivered_at IS NOT NULL AND sh.delivered_at > sh.estimated_delivery_at)
                                              THEN 1 ELSE 0 END) / COUNT(*), 2) AS metric_value
                FROM shipments sh
                {extra_join}
                GROUP BY dimension_value
                ORDER BY metric_value DESC
                LIMIT {limit}
            """
        else:
            raise ValueError(f"Unhandled metric {metric_name}")

        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute(sql)
                rows = cur.fetchall()
                return _json_safe({
                    "metric": metric_name,
                    "label": meta["label"],
                    "unit": meta["unit"],
                    "formula": meta["formula_doc"],
                    "grouped_by": group_by or "TOTAL",
                    "results": rows,
                })
        finally:
            conn.close()

    # =========================================================================
    # TOOL 6: execute_action (Precondition-Guarded Ontology Actions + Audit Log)
    # =========================================================================
    def _ensure_audit_table(self, cur: pymysql.cursors.DictCursor) -> None:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS ontology_action_log (
                log_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
                action_name VARCHAR(60) NOT NULL,
                target_object VARCHAR(40) NOT NULL,
                target_identifier VARCHAR(80) NOT NULL,
                parameters_json TEXT NOT NULL,
                outcome VARCHAR(30) NOT NULL,
                evidence_json TEXT NOT NULL,
                executed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (log_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )

    def execute_action(
        self,
        action_name: str,
        parameters: dict[str, Any],
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """
        Validates formal Ontology Precondition Axioms against live MySQL state before
        simulating (dry_run=True) or committing (dry_run=False) a governed business action.
        """
        if action_name not in self.action_types:
            raise ValueError(f"Unknown action '{action_name}'. Valid: {list(self.action_types)}")

        conn = self._connect(autocommit=False)
        try:
            with conn.cursor() as cur:
                self._ensure_audit_table(cur)

                if action_name == "put_supplier_on_hold":
                    scode = str(parameters.get("supplier_code", "")).strip()
                    reason = str(parameters.get("reason", "Ontology quality threshold breach")).strip()
                    cur.execute(
                        """
                        SELECT s.supplier_id, s.code, s.name, s.status,
                               COUNT(DISTINCT oi.order_item_id) AS items_sold,
                               SUM(CASE WHEN r.reason_code = 'DEFECTIVE' THEN 1 ELSE 0 END) AS defective_returns,
                               ROUND(100.0 * SUM(CASE WHEN r.reason_code = 'DEFECTIVE' THEN 1 ELSE 0 END)
                                     / NULLIF(COUNT(DISTINCT oi.order_item_id), 0), 2) AS defective_rate_pct
                        FROM suppliers s
                        LEFT JOIN products p ON p.primary_supplier_id = s.supplier_id
                        LEFT JOIN product_variants pv ON pv.product_id = p.product_id
                        LEFT JOIN order_items oi ON oi.variant_id = pv.variant_id
                        LEFT JOIN returns r ON r.order_item_id = oi.order_item_id
                        WHERE s.code = %s
                        GROUP BY s.supplier_id, s.code, s.name, s.status
                        """,
                        (scode,),
                    )
                    sup = cur.fetchone()
                    if not sup:
                        return {"status": "ACTION_BLOCKED_BY_AXIOM", "reason": f"Supplier '{scode}' does not exist."}

                    evidence = _json_safe(sup)
                    rate = float(sup["defective_rate_pct"] or 0.0)
                    sold = int(sup["items_sold"] or 0)

                    if sup["status"] != "ACTIVE":
                        return {
                            "status": "ACTION_BLOCKED_BY_AXIOM",
                            "action": action_name,
                            "violation": f"Supplier {scode} status is already '{sup['status']}' (must be ACTIVE).",
                            "evidence": evidence,
                        }
                    if sold < 100 or rate < 10.0:
                        return {
                            "status": "ACTION_BLOCKED_BY_AXIOM",
                            "action": action_name,
                            "violation": (
                                f"Axiom violation: Supplier {scode} defective return rate is {rate:.2f}% across {sold} items "
                                f"(threshold requires >= 10.0% across >= 100 items). Healthy suppliers cannot be put on hold."
                            ),
                            "evidence": evidence,
                        }

                    mutation = {"table": "suppliers", "set": {"status": "ON_HOLD"}, "where": {"code": scode}, "reason": reason}
                    if dry_run:
                        conn.rollback()
                        return {
                            "status": "DRY_RUN_VALIDATED",
                            "action": action_name,
                            "preconditions_satisfied": True,
                            "evidence": evidence,
                            "proposed_mutation": mutation,
                        }

                    cur.execute("UPDATE suppliers SET status = 'ON_HOLD' WHERE supplier_id = %s", (sup["supplier_id"],))
                    cur.execute(
                        """
                        INSERT INTO ontology_action_log
                            (action_name, target_object, target_identifier, parameters_json, outcome, evidence_json)
                        VALUES (%s, 'Supplier', %s, %s, 'COMMITTED', %s)
                        """,
                        (action_name, scode, json.dumps(parameters), json.dumps(evidence)),
                    )
                    conn.commit()
                    return {"status": "COMMITTED", "action": action_name, "evidence": evidence, "mutation": mutation}

                elif action_name == "escalate_vip_ticket":
                    tnum = str(parameters.get("ticket_number", "")).strip()
                    note = str(parameters.get("escalation_note", "Escalated via Ontology VIP SLA rule")).strip()
                    cur.execute(
                        """
                        SELECT t.ticket_id, t.ticket_number, t.ticket_status, t.priority, t.issue_category,
                               c.email AS customer_email, cs.code AS loyalty_tier,
                               COALESCE(o.total_amount, 0.00) AS order_total
                        FROM support_tickets t
                        JOIN customers c ON c.customer_id = t.customer_id
                        JOIN customer_segments cs ON cs.segment_id = c.segment_id
                        LEFT JOIN orders o ON o.order_id = t.order_id
                        WHERE t.ticket_number = %s
                        """,
                        (tnum,),
                    )
                    tck = cur.fetchone()
                    if not tck:
                        return {"status": "ACTION_BLOCKED_BY_AXIOM", "reason": f"Ticket '{tnum}' does not exist."}
                    evidence = _json_safe(tck)

                    if tck["ticket_status"] not in ("OPEN", "IN_PROGRESS", "WAITING_CUSTOMER"):
                        return {
                            "status": "ACTION_BLOCKED_BY_AXIOM",
                            "action": action_name,
                            "violation": f"Ticket {tnum} is '{tck['ticket_status']}' (cannot escalate resolved/closed tickets).",
                            "evidence": evidence,
                        }
                    if tck["loyalty_tier"] not in ("VIP", "GOLD") and float(tck["order_total"]) < 500.0:
                        return {
                            "status": "ACTION_BLOCKED_BY_AXIOM",
                            "action": action_name,
                            "violation": (
                                f"Customer tier is '{tck['loyalty_tier']}' and order total is ${float(tck['order_total']):.2f} "
                                f"(requires VIP/GOLD tier or order >= $500)."
                            ),
                            "evidence": evidence,
                        }

                    mutation = {
                        "table": "support_tickets",
                        "set": {"priority": "URGENT", "ticket_status": "IN_PROGRESS"},
                        "where": {"ticket_number": tnum},
                        "note": note,
                    }
                    if dry_run:
                        conn.rollback()
                        return {
                            "status": "DRY_RUN_VALIDATED",
                            "action": action_name,
                            "preconditions_satisfied": True,
                            "evidence": evidence,
                            "proposed_mutation": mutation,
                        }

                    cur.execute(
                        "UPDATE support_tickets SET priority = 'URGENT', ticket_status = 'IN_PROGRESS' WHERE ticket_id = %s",
                        (tck["ticket_id"],),
                    )
                    cur.execute(
                        """
                        INSERT INTO ontology_action_log
                            (action_name, target_object, target_identifier, parameters_json, outcome, evidence_json)
                        VALUES (%s, 'SupportTicket', %s, %s, 'COMMITTED', %s)
                        """,
                        (action_name, tnum, json.dumps(parameters), json.dumps(evidence)),
                    )
                    conn.commit()
                    return {"status": "COMMITTED", "action": action_name, "evidence": evidence, "mutation": mutation}

                elif action_name == "approve_return_refund":
                    rma = str(parameters.get("rma_number", "")).strip()
                    cur.execute(
                        """
                        SELECT r.return_id, r.rma_number, r.return_status, r.reason_code, r.quantity_returned,
                               oi.quantity AS purchased_qty, oi.line_total_amount,
                               p.name AS product_name, p.is_returnable
                        FROM returns r
                        JOIN order_items oi ON oi.order_item_id = r.order_item_id
                        JOIN product_variants pv ON pv.variant_id = oi.variant_id
                        JOIN products p ON p.product_id = pv.product_id
                        WHERE r.rma_number = %s
                        """,
                        (rma,),
                    )
                    ret = cur.fetchone()
                    if not ret:
                        return {"status": "ACTION_BLOCKED_BY_AXIOM", "reason": f"Return '{rma}' does not exist."}
                    evidence = _json_safe(ret)

                    if ret["return_status"] not in ("REQUESTED", "APPROVED", "RECEIVED"):
                        return {
                            "status": "ACTION_BLOCKED_BY_AXIOM",
                            "action": action_name,
                            "violation": f"Return {rma} is already in status '{ret['return_status']}'.",
                            "evidence": evidence,
                        }
                    if int(ret["is_returnable"]) == 0 and ret["reason_code"] not in ("DEFECTIVE", "DAMAGED_IN_TRANSIT"):
                        return {
                            "status": "ACTION_BLOCKED_BY_AXIOM",
                            "action": action_name,
                            "violation": (
                                f"Product '{ret['product_name']}' is non-returnable unless DEFECTIVE or DAMAGED_IN_TRANSIT "
                                f"(reason_code={ret['reason_code']})."
                            ),
                            "evidence": evidence,
                        }

                    refund_amt = round(float(ret["line_total_amount"]) * (int(ret["quantity_returned"]) / int(ret["purchased_qty"])), 2)
                    mutation = {
                        "table": "returns",
                        "set": {"return_status": "REFUNDED", "refund_amount": refund_amt},
                        "where": {"rma_number": rma},
                    }
                    if dry_run:
                        conn.rollback()
                        return {
                            "status": "DRY_RUN_VALIDATED",
                            "action": action_name,
                            "preconditions_satisfied": True,
                            "evidence": evidence,
                            "proposed_mutation": mutation,
                        }

                    cur.execute(
                        "UPDATE returns SET return_status = 'REFUNDED', refund_amount = %s, resolved_at = NOW() WHERE return_id = %s",
                        (refund_amt, ret["return_id"]),
                    )
                    cur.execute(
                        """
                        INSERT INTO ontology_action_log
                            (action_name, target_object, target_identifier, parameters_json, outcome, evidence_json)
                        VALUES (%s, 'ReturnRMA', %s, %s, 'COMMITTED', %s)
                        """,
                        (action_name, rma, json.dumps(parameters), json.dumps(evidence)),
                    )
                    conn.commit()
                    return {"status": "COMMITTED", "action": action_name, "evidence": evidence, "mutation": mutation}

                elif action_name == "trigger_inventory_restock":
                    wcode = str(parameters.get("warehouse_code", "")).strip()
                    sku = str(parameters.get("sku", "")).strip()
                    cur.execute(
                        """
                        SELECT il.inventory_id, w.code AS warehouse_code, pv.sku,
                               il.quantity_on_hand, il.quantity_reserved,
                               (il.quantity_on_hand - il.quantity_reserved) AS available_units,
                               il.reorder_point, il.reorder_quantity
                        FROM inventory_levels il
                        JOIN warehouses w ON w.warehouse_id = il.warehouse_id
                        JOIN product_variants pv ON pv.variant_id = il.variant_id
                        WHERE w.code = %s AND pv.sku = %s
                        """,
                        (wcode, sku),
                    )
                    inv = cur.fetchone()
                    if not inv:
                        return {"status": "ACTION_BLOCKED_BY_AXIOM", "reason": f"No inventory record for ({wcode}, {sku})."}
                    evidence = _json_safe(inv)

                    if int(inv["available_units"]) > int(inv["reorder_point"]):
                        return {
                            "status": "ACTION_BLOCKED_BY_AXIOM",
                            "action": action_name,
                            "violation": (
                                f"Available stock ({inv['available_units']}) exceeds reorder_point ({inv['reorder_point']}); "
                                f"restock PO not permitted."
                            ),
                            "evidence": evidence,
                        }

                    new_qty = int(inv["quantity_on_hand"]) + int(inv["reorder_quantity"])
                    mutation = {
                        "table": "inventory_levels",
                        "set": {"quantity_on_hand": new_qty},
                        "where": {"warehouse_code": wcode, "sku": sku},
                    }
                    if dry_run:
                        conn.rollback()
                        return {
                            "status": "DRY_RUN_VALIDATED",
                            "action": action_name,
                            "preconditions_satisfied": True,
                            "evidence": evidence,
                            "proposed_mutation": mutation,
                        }

                    cur.execute(
                        "UPDATE inventory_levels SET quantity_on_hand = %s, last_restocked_at = NOW(), updated_at = NOW() WHERE inventory_id = %s",
                        (new_qty, inv["inventory_id"]),
                    )
                    cur.execute(
                        """
                        INSERT INTO ontology_action_log
                            (action_name, target_object, target_identifier, parameters_json, outcome, evidence_json)
                        VALUES (%s, 'InventoryLevel', %s, %s, 'COMMITTED', %s)
                        """,
                        (action_name, f"{wcode}:{sku}", json.dumps(parameters), json.dumps(evidence)),
                    )
                    conn.commit()
                    return {"status": "COMMITTED", "action": action_name, "evidence": evidence, "mutation": mutation}

                raise ValueError(f"Unhandled action {action_name}")
        finally:
            conn.close()
