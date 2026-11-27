# Enterprise AI Ontology Layer (Semantic + Action Architecture)

This folder implements a **Palantir Foundry-style Semantic & Action Ontology** directly over your live Hostinger MySQL database (`u409673832_ontology`, **18 tables / 270,280 rows**) with **zero data duplication**.

---

## 1. How It Works (Architecture)

| File | Role in the Ontology Stack |
| :--- | :--- |
| [ontology.yaml](file:///Volumes/outside/learning/ontology/ontology.yaml) | **Declarative Ontology Spec:** Defines all `18 Object Types`, `25 Bidirectional Link Types`, `5 Derived Concepts` (with formal axioms), `5 Canonical Metrics`, and `4 Precondition-Guarded Actions`. |
| [ontology_engine.py](file:///Volumes/outside/learning/ontology/ontology_engine.py) | **Deterministic Ontology Runtime:** Uses BFS shortest-path resolution to compile multi-hop graph traversals into parameterized SQL `JOIN`s, evaluates concept axioms, computes governed metrics, and enforces Action guardrails with immutable audit logging (`ontology_action_log`). |
| [agent.py](file:///Volumes/outside/learning/ontology/agent.py) | **DeepSeek / OpenAI Tool-Calling Agent:** Exposes *only* the 6 ontology tools (never raw SQL!) so the LLM cannot hallucinate join keys, invent wrong revenue/margin math, or execute unsafe database updates. |

---

## 2. Why This Beats Raw Text-to-SQL

1. **Multi-Hop Graph Traversal Without Join Hallucination:**
   Ask `traverse_links("Supplier", "SUP-019", "SupportTicket")` and the Ontology Engine automatically finds the 5-hop semantic path:
   `Supplier -> Product -> SKUVariant -> OrderItem -> ReturnRMA -> SupportTicket`
   and compiles the exact 6-table SQL query.
2. **Formal Derived Concepts (Axioms):**
   Concepts like `DefectiveRiskSupplier`, `SLABottleneckRoute`, and `AtRiskVIPCustomer` encode domain definitions once in `ontology.yaml` / `ontology_engine.py`.
3. **Deterministic Action Guardrails:**
   If an AI agent tries to call `put_supplier_on_hold("SUP-001")`, the Ontology Engine checks the live database, sees `SUP-001` only has a `~1.4%` defect rate (below the `10.0%` axiom threshold), and deterministically **blocks the action** (`ACTION_BLOCKED_BY_AXIOM`).

---

## 3. Running It Now & Connecting DeepSeek Later

### A. Run the Live Ontology Walkthrough (No API Key Needed)
```bash
PYTHONPATH=/Volumes/outside/learning/ontology \
  /Volumes/outside/learning/ontology/.venv/bin/python \
  /Volumes/outside/learning/ontology/agent.py --demo
```

### B. Plug In Your DeepSeek API Key Later
Add one line to [.env](file:///Volumes/outside/learning/ontology/.env):
```env
DEEPSEEK_API_KEY=sk-your-deepseek-key-here
DEEPSEEK_MODEL=deepseek-chat
```
Then ask multi-hop questions or launch interactive mode:
```bash
PYTHONPATH=/Volumes/outside/learning/ontology \
  /Volumes/outside/learning/ontology/.venv/bin/python \
  /Volumes/outside/learning/ontology/agent.py \
  "Investigate why defective returns and support tickets are elevated, identify which active suppliers can be put on hold, and dry-run the hold action."
```
