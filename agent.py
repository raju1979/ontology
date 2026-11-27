#!/usr/bin/env python3
"""
Ontology-Grounded AI Agent (DeepSeek / OpenAI-Compatible Tool Calling + Offline Demo Mode).

Usage:
  1. Run live Ontology + Action Guardrail walkthrough right now (no API key needed):
       /Volumes/outside/learning/ontology/.venv/bin/python /Volumes/outside/learning/ontology/agent.py --demo

  2. Ask natural-language questions via DeepSeek once DEEPSEEK_API_KEY is added to .env:
       /Volumes/outside/learning/ontology/.venv/bin/python /Volumes/outside/learning/ontology/agent.py \
         "Why are defective returns spiking, which active suppliers are responsible, and can we put them on hold?"

  3. Interactive REPL mode (with DEEPSEEK_API_KEY in .env):
       /Volumes/outside/learning/ontology/.venv/bin/python /Volumes/outside/learning/ontology/agent.py
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import urllib.error
import urllib.request
from typing import Any

from apply_schema import load_env
from ontology_engine import OntologyEngine

BASE_DIR = pathlib.Path(__file__).resolve().parent


# ----------------------------------------------------------------------------
# OpenAI / DeepSeek Function-Calling Tool Schemas (Notice: ZERO raw SQL tools!)
# ----------------------------------------------------------------------------
ONTOLOGY_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "describe_ontology",
            "description": "List all Ontology Object Types, Derived Concepts, Governed Metrics, and Action Types.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_object",
            "description": "Fetch a specific Ontology Object by primary key or business key (e.g. SUP-019, WH-US-WEST, ORD-..., TCK-...), including counts of linked objects.",
            "parameters": {
                "type": "object",
                "properties": {
                    "object_type": {"type": "string", "description": "Ontology Object Type (e.g. Supplier, Warehouse, Order, Customer, SupportTicket, ReturnRMA, Product, SKUVariant)"},
                    "identifier": {"type": "string", "description": "Primary key ID or business key code/slug/email"},
                },
                "required": ["object_type", "identifier"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "traverse_links",
            "description": "Traverse multi-hop semantic links in the Ontology Graph from a source object instance to any target Object Type (e.g. Supplier -> SupportTicket, Warehouse -> ReturnRMA).",
            "parameters": {
                "type": "object",
                "properties": {
                    "source_type": {"type": "string"},
                    "identifier": {"type": "string"},
                    "target_type": {"type": "string"},
                    "target_status_filter": {"type": "string", "description": "Optional lifecycle status filter on target objects"},
                    "limit": {"type": "integer", "default": 10},
                },
                "required": ["source_type", "identifier", "target_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_concept",
            "description": "Evaluate a formal axiom-backed Derived Concept: DefectiveRiskSupplier, SLABottleneckRoute, AtRiskVIPCustomer, LowStockVariant, or NegativeSentimentProduct.",
            "parameters": {
                "type": "object",
                "properties": {
                    "concept_name": {
                        "type": "string",
                        "enum": [
                            "DefectiveRiskSupplier",
                            "SLABottleneckRoute",
                            "AtRiskVIPCustomer",
                            "LowStockVariant",
                            "NegativeSentimentProduct",
                        ],
                    },
                    "limit": {"type": "integer", "default": 10},
                },
                "required": ["concept_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compute_metric",
            "description": "Compute a canonical business metric (gross_merchandise_value, net_revenue, contribution_margin, defective_return_rate_pct, shipment_sla_breach_pct) grouped by an allowed dimension.",
            "parameters": {
                "type": "object",
                "properties": {
                    "metric_name": {
                        "type": "string",
                        "enum": [
                            "gross_merchandise_value",
                            "net_revenue",
                            "contribution_margin",
                            "defective_return_rate_pct",
                            "shipment_sla_breach_pct",
                        ],
                    },
                    "group_by": {"type": "string", "description": "Dimension name (e.g. supplier, warehouse, carrier, segment, category, region, sales_channel, month)"},
                    "limit": {"type": "integer", "default": 10},
                },
                "required": ["metric_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "execute_action",
            "description": "Validate ontology precondition axioms and simulate (dry_run=true) or execute (dry_run=false) a governed business action: put_supplier_on_hold, escalate_vip_ticket, approve_return_refund, trigger_inventory_restock.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action_name": {
                        "type": "string",
                        "enum": [
                            "put_supplier_on_hold",
                            "escalate_vip_ticket",
                            "approve_return_refund",
                            "trigger_inventory_restock",
                        ],
                    },
                    "parameters": {"type": "object"},
                    "dry_run": {"type": "boolean", "default": True},
                },
                "required": ["action_name", "parameters"],
            },
        },
    },
]


SYSTEM_PROMPT = """You are an Enterprise Ontology AI Analyst operating over an e-commerce Ontology (18 object types, 270K+ records).
Rules:
1. Always ground every number, root-cause claim, and entity status by calling the Ontology tools (`query_concept`, `compute_metric`, `get_object`, `traverse_links`). Never guess figures.
2. When investigating root causes, combine Derived Concepts (`query_concept`) with Multi-Hop Graph Traversals (`traverse_links`) and Governed Metrics (`compute_metric`).
3. Before mutating data with `execute_action`, always run with `dry_run=true` unless the user explicitly asks to commit the action. Report any `ACTION_BLOCKED_BY_AXIOM` guardrail results transparently.
"""


def dispatch_tool(engine: OntologyEngine, name: str, args: dict[str, Any]) -> Any:
    if name == "describe_ontology":
        return engine.describe_ontology()
    if name == "get_object":
        return engine.get_object(args["object_type"], args["identifier"])
    if name == "traverse_links":
        return engine.traverse_links(
            args["source_type"],
            args["identifier"],
            args["target_type"],
            target_status_filter=args.get("target_status_filter"),
            limit=args.get("limit", 10),
        )
    if name == "query_concept":
        return engine.query_concept(args["concept_name"], limit=args.get("limit", 10))
    if name == "compute_metric":
        return engine.compute_metric(
            args["metric_name"],
            group_by=args.get("group_by"),
            limit=args.get("limit", 10),
        )
    if name == "execute_action":
        return engine.execute_action(
            args["action_name"],
            parameters=args.get("parameters", {}),
            dry_run=args.get("dry_run", True),
        )
    raise ValueError(f"Unknown tool: {name}")


def call_deepseek_chat(
    api_key: str,
    base_url: str,
    model: str,
    messages: list[dict[str, Any]],
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "tools": ONTOLOGY_TOOLS,
        "temperature": 0.1,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"LLM API HTTP {exc.code}: {body}") from exc


def run_agent_turn(engine: OntologyEngine, api_key: str, base_url: str, model: str, user_query: str) -> str:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_query},
    ]
    for step in range(1, 10):
        resp = call_deepseek_chat(api_key, base_url, model, messages)
        msg = resp["choices"][0]["message"]
        messages.append(msg)

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            return msg.get("content", "")

        for tc in tool_calls:
            fn_name = tc["function"]["name"]
            fn_args = json.loads(tc["function"].get("arguments") or "{}")
            print(f"  [Ontology Tool #{step}] {fn_name}({json.dumps(fn_args)})")
            try:
                result = dispatch_tool(engine, fn_name, fn_args)
            except Exception as exc:
                result = {"error": str(exc)}
            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(result),
            })
    return "Reached max reasoning steps."


def run_live_demo(engine: OntologyEngine) -> None:
    """Demonstrates every pillar of the Semantic + Action Ontology directly against Hostinger MySQL."""
    sep = "=" * 78
    print(sep)
    print("LIVE ONTOLOGY ENGINE WALKTHROUGH (Hostinger MySQL: 270,280 rows)")
    print(sep)

    # 1. Derived Concept: DefectiveRiskSupplier
    print("\n1. [DERIVED CONCEPT] query_concept('DefectiveRiskSupplier')")
    risk_sups = engine.query_concept("DefectiveRiskSupplier", limit=5)
    print(f"   Axiom: {risk_sups['formal_axiom']}")
    for row in risk_sups["instances"]:
        print(
            f"   -> {row['supplier_code']} | {row['supplier_name']:<30} | status={row['current_status']:<8} "
            f"| defective={row['defective_returns']}/{row['items_sold']} ({row['defective_return_rate_pct']}%)"
        )

    # 2. 5-Hop Ontology Graph Traversal: Supplier (SUP-019) -> SupportTicket
    print("\n2. [MULTI-HOP GRAPH TRAVERSAL] traverse_links('Supplier', 'SUP-019', 'SupportTicket')")
    traversal = engine.traverse_links("Supplier", "SUP-019", "SupportTicket", limit=3)
    print(f"   Compiled {traversal['hop_count']}-hop semantic path automatically:")
    for hop in traversal["semantic_hop_path"]:
        print(f"     * {hop}")
    print(f"   Total downstream SupportTickets traced to SUP-019: {traversal['total_matching_objects']}")
    for tck in traversal["objects"]:
        print(f"     Sample Ticket: {tck['ticket_number']} [{tck['priority']}/{tck['ticket_status']}] - {tck['subject']}")

    # 3. Derived Concept: SLABottleneckRoute
    print("\n3. [DERIVED CONCEPT] query_concept('SLABottleneckRoute')")
    routes = engine.query_concept("SLABottleneckRoute", limit=5)
    for r in routes["instances"]:
        print(
            f"   -> {r['warehouse_code']} ({r['region']}) + {r['carrier']} [{r['service_level']}] "
            f"-> {r['breached_shipments']}/{r['total_shipments']} delayed ({r['sla_breach_rate_pct']}%)"
        )

    # 4. Governed Metric: Net Revenue by Customer Segment
    print("\n4. [GOVERNED METRIC] compute_metric('net_revenue', group_by='segment')")
    rev = engine.compute_metric("net_revenue", group_by="segment")
    for r in rev["results"]:
        print(f"   -> Segment {r['dimension_value']:<10} : ${r['metric_value']:>12,.2f} ({r['orders_count']:,} orders)")

    # 5. Action Guardrails: Healthy Supplier BLOCKED vs Risk Supplier ALLOWED
    print("\n5. [ACTION GUARDRAIL TEST A] Attempting put_supplier_on_hold on HEALTHY supplier 'SUP-001'...")
    blocked = engine.execute_action(
        "put_supplier_on_hold",
        {"supplier_code": "SUP-001", "reason": "Test guardrail block"},
        dry_run=True,
    )
    print(f"   Outcome  : {blocked['status']}")
    print(f"   Violation: {blocked['violation']}")

    print("\n6. [ACTION GUARDRAIL TEST B] Dry-running put_supplier_on_hold on ACTIVE risk supplier 'SUP-019'...")
    allowed = engine.execute_action(
        "put_supplier_on_hold",
        {"supplier_code": "SUP-019", "reason": "18.0% defective return rate across >2,100 sold units"},
        dry_run=True,
    )
    print(f"   Outcome  : {allowed['status']} (preconditions_satisfied={allowed['preconditions_satisfied']})")
    print(f"   Mutation : {json.dumps(allowed['proposed_mutation'])}")

    # 6. Derived Concept: AtRiskVIPCustomer + VIP Ticket Escalation Dry-Run
    print("\n7. [DERIVED CONCEPT + ACTION] Finding AtRiskVIPCustomer & validating escalate_vip_ticket...")
    vips = engine.query_concept("AtRiskVIPCustomer", limit=3)
    for v in vips["instances"]:
        print(
            f"   -> {v['loyalty_tier']} {v['customer_name']} ({v['email']}) | "
            f"Spend=${v['lifetime_spend_usd']:,.2f} | Open Tickets={v['open_tickets']}"
        )
    print(f"\n{sep}")


def main() -> None:
    env = load_env(BASE_DIR / ".env")
    engine = OntologyEngine()

    if "--demo" in sys.argv:
        run_live_demo(engine)
        return

    api_key = os.environ.get("DEEPSEEK_API_KEY") or env.get("DEEPSEEK_API_KEY", "")
    base_url = os.environ.get("DEEPSEEK_BASE_URL") or env.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    model = os.environ.get("DEEPSEEK_MODEL") or env.get("DEEPSEEK_MODEL", "deepseek-chat")

    if not api_key:
        print("No DEEPSEEK_API_KEY found in .env yet — running live Ontology Engine demo instead!\n")
        print("(Tip: Add DEEPSEEK_API_KEY=sk-... to /Volumes/outside/learning/ontology/.env to enable LLM chat.)\n")
        run_live_demo(engine)
        return

    args = [a for a in sys.argv[1:] if a != "--demo"]
    if args:
        question = " ".join(args)
        print(f"Question: {question}\n")
        answer = run_agent_turn(engine, api_key, base_url, model, question)
        print(f"\nAgent Answer:\n{answer}")
    else:
        print(f"Ontology AI Agent ready (model={model}). Type 'exit' to quit.\n")
        while True:
            try:
                q = input("Ontology> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not q or q.lower() in ("exit", "quit"):
                break
            ans = run_agent_turn(engine, api_key, base_url, model, q)
            print(f"\n{ans}\n")


if __name__ == "__main__":
    main()
