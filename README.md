# Ontology OS — Enterprise Semantic & Action AI Layer

**Live Production Console:** https://ontology.ajarafashion.com

**Ontology OS** is a Palantir Foundry-inspired **Semantic & Action Ontology** built over a live **18-table, 270,280-row E-Commerce MySQL/MariaDB database**. Instead of exposing brittle, hallucination-prone raw Text-to-SQL to an LLM, Ontology OS compels the AI model (**DeepSeek `deepseek-chat`**) to reason, traverse multi-hop operational lineages, compute standardized financial metrics, and execute precondition-guarded state changes exclusively through **7 deterministic Ontology tools**.

It ships with two complete runtimes over the same declarative specification:
1. **Web + PHP 8 Production Stack (`web/`):** Zero-dependency interactive 3-pane Knowledge Graph Console + hardened PHP 8 PDO Ontology Engine deployed on Hostinger.
2. **Python Data & CLI Agent Stack (`*.py`):** Schema migration, 270K-row deterministic data generator, MySQL streaming importer, and terminal REPL/demo agent.

---

## Table of Contents

1. [What It Does & Why Not Raw Text-to-SQL](#1-what-it-does--why-not-raw-text-to-sql)
2. [System Architecture](#2-system-architecture)
3. [Ontology Domain Model (18 Objects, 5 Concepts, 5 Metrics, 4 Actions)](#3-ontology-domain-model)
4. [Project Structure](#4-project-structure)
5. [Security Architecture](#5-security-architecture)
6. [Local Setup & CLI Usage](#6-local-setup--cli-usage)
7. [Hostinger Deployment Guide (Step-by-Step)](#7-hostinger-deployment-guide-step-by-step)
8. [Post-Deployment Verification](#8-post-deployment-verification)

---

## 1. What It Does & Why Not Raw Text-to-SQL

Traditional Text-to-SQL assistants guess foreign keys, invent inconsistent revenue formulas across turns, and cannot safely mutate production records. Ontology OS solves all three problems:

- **Multi-Hop Causal Graph Traversal (Zero Join Hallucinations):**
  Asking *"Trace `SUP-019` to downstream `SupportTicket`s"* invokes `traverse_links("Supplier", "SUP-019", "SupportTicket")`. Weighted **Dijkstra shortest-path resolution** automatically discovers the 5-hop operational lineage:
  `Supplier → Product → SKUVariant → OrderItem → ReturnRMA → SupportTicket`
  and compiles parameterized 6-table `JOIN` SQL deterministically while illuminating visited nodes and edges on the live SVG graph.
- **Axiom-Backed Derived Concepts:**
  High-level business classifications (`DefectiveRiskSupplier`, `SLABottleneckRoute`, `AtRiskVIPCustomer`, `LowStockVariant`, `NegativeSentimentProduct`) are encoded once with formal mathematical thresholds rather than re-guessed in prompts.
- **Canonical Governed Metrics:**
  GMV, Net Realized Revenue (net of discounts and `REFUNDED` RMAs), Contribution Margin, Defective Return Rate %, and Shipment SLA Breach % use locked formulas and allowlisted `GROUP BY` dimensions.
- **Precondition-Guarded Actions + Immutable Audit Log:**
  Every write tool (`execute_action`) validates domain preconditions in SQL inside a database transaction before mutating state:
  - Attempting `put_supplier_on_hold("SUP-001")` on a healthy supplier (`~1.4%` defect rate) is deterministically rejected with `ACTION_BLOCKED_BY_AXIOM`.
  - Attempting `put_supplier_on_hold("SUP-019")` (`17.97%` defect rate across `2,103` sold units, `>= 10.0%` threshold) passes validation (`DRY_RUN_VALIDATED` by default, or `COMMITTED` + logged to `ontology_action_log` when **Allow DB Writes** is enabled).

---

## 2. System Architecture

```mermaid
flowchart LR
    subgraph Browser["Browser Console (web/index.html)"]
        UI["3-Pane SVG Graph + Chat + Trace UI\n(DOMPurify + SRI + CSRF Header)"]
    end

    subgraph Hostinger["Hostinger PHP 8 Backend (web/api/)"]
        Auth["Auth + CSRF + IP Rate Limiter\n(query.php + config.php)"]
        Loop["DeepSeek Tool-Calling Loop\n(7 Governed Ontology Tools)"]
        Engine["OntologyEngine.php\n(Dijkstra Path Compiler + Axiom Guardrails)"]
    end

    subgraph ExternalAI["DeepSeek API"]
        LLM["deepseek-chat\n(HTTPS-Only Server Key)"]
    end

    subgraph Database["Hostinger MySQL / MariaDB"]
        DB[("u409673832_ontology\n18 Tables • 270,280 Rows\n+ ontology_action_log")]
    end

    UI <-->|"HTTPS JSON\n(ONTOLOGY_SESSID + X-CSRF-Token)"| Auth
    Auth --> Loop
    Loop <-->|"Function Calling"| LLM
    Loop --> Engine
    Engine <-->|"Unix Socket (localhost)\nNative PDO Prepared SQL"| DB
```

---

## 3. Ontology Domain Model

### A. 18 Governed Object Types (Across 6 Bounded Domains)

| Bounded Domain | Object Types (`MySQL Table`) |
| :--- | :--- |
| **Customers & Loyalty** | `CustomerSegment` (`customer_segments`), `Customer` (`customers`), `Address` (`addresses`) |
| **Catalog & Supply** | `Category` (`categories`), `Brand` (`brands`), `Supplier` (`suppliers`), `Product` (`products`), `SKUVariant` (`product_variants`) |
| **Inventory & Fulfillment** | `Warehouse` (`warehouses`), `InventoryLevel` (`inventory_levels`), `Shipment` (`shipments`) |
| **Pricing & Promotions** | `Promotion` (`promotions`) |
| **Orders & Payments** | `Order` (`orders`), `OrderItem` (`order_items`), `Payment` (`payments`) |
| **Post-Purchase & Support** | `ReturnRMA` (`returns`), `ProductReview` (`product_reviews`), `SupportTicket` (`support_tickets`) |

### B. 5 Axiom-Backed Derived Concepts (`query_concept`)

| Concept | Base Object | Formal Domain Axiom |
| :--- | :--- | :--- |
| `DefectiveRiskSupplier` | `Supplier` | `items_sold >= 100` AND `defective_return_rate_pct >= 10.0%` |
| `SLABottleneckRoute` | `Warehouse` | `(warehouse, carrier, service_level)` with `total_shipments >= 100` AND `sla_breach_rate_pct >= 20.0%` |
| `AtRiskVIPCustomer` | `Customer` | Tier in `('VIP', 'GOLD')` AND (`open_tickets >= 1` OR `defect_or_delay_tickets >= 2`) |
| `LowStockVariant` | `InventoryLevel` | Active warehouse & SKU where `(quantity_on_hand - quantity_reserved) <= reorder_point` |
| `NegativeSentimentProduct` | `Product` | `published_reviews >= 8` AND `avg_rating < 2.60` |

### C. 5 Canonical Metrics (`compute_metric`)

| Metric | Allowed Dimensions |
| :--- | :--- |
| `gross_merchandise_value` | `segment`, `sales_channel`, `region`, `month`, `order_status` |
| `net_revenue` | `segment`, `sales_channel`, `region`, `month` |
| `contribution_margin` | `category`, `brand`, `supplier`, `warehouse` |
| `defective_return_rate_pct` | `supplier`, `category`, `brand`, `product` |
| `shipment_sla_breach_pct` | `warehouse`, `carrier`, `service_level`, `region` |

### D. 4 Precondition-Guarded Actions (`execute_action`)

| Action | Preconditions Verified Before Mutation | Target Mutation |
| :--- | :--- | :--- |
| `put_supplier_on_hold` | Supplier exists, `status == 'ACTIVE'`, `items_sold >= 100`, `defective_rate_pct >= 10.0%` | `suppliers.status = 'ON_HOLD'` |
| `escalate_vip_ticket` | Ticket is open/in-progress/waiting AND (`loyalty_tier IN ('VIP','GOLD')` OR `order_total >= $500`) | `priority = 'URGENT'`, `ticket_status = 'IN_PROGRESS'` |
| `approve_return_refund` | RMA in `('REQUESTED','APPROVED','RECEIVED')` AND (`is_returnable == 1` OR reason in `('DEFECTIVE','DAMAGED_IN_TRANSIT')`) | `return_status = 'REFUNDED'`, pro-rated `refund_amount` |
| `trigger_inventory_restock` | `(quantity_on_hand - quantity_reserved) <= reorder_point` | `quantity_on_hand += reorder_quantity` |

---

## 4. Project Structure

```text
ontology/
├── README.md                          # Project & deployment documentation
├── ONTOLOGY_GUIDE.md                  # Quick reference for the Python Ontology CLI
├── ecommerce-schema.md                # Detailed relational schema specification
├── ontology.yaml                      # Canonical YAML Ontology definition
├── schema.sql                         # DDL for all 18 InnoDB tables, FKs, & indexes
├── apply_schema.py                    # Applies schema.sql to MySQL and verifies FKs
├── generate_data.py                   # Deterministically generates ~270K rows + multi-hop signals
├── import_data.py                     # Streams data/seed_data.sql into MySQL
├── ontology_engine.py                 # Python Ontology runtime (graph pathfinding + guardrails)
├── agent.py                           # Python CLI DeepSeek agent + offline --demo mode
├── .env                               # Local environment config (gitignored / never committed)
├── ontology-ajarafashion-deploy.zip   # Built deployment bundle for Hostinger
└── web/                               # Deployable Production Web + PHP 8 Application
    ├── index.html                     # 3-pane Ontology OS UI (Login Gate + SVG Graph + Trace)
    ├── ontology.json                  # JSON mirror of ontology.yaml read by OntologyEngine.php
    ├── .htaccess                      # Blocks .env / internal files + sets CSP & security headers
    ├── .env                           # Server-side DB, DeepSeek, & Login credentials
    └── api/
        ├── config.php                 # Env loader, localhost-first PDO connector, sessions, IP rate limiter
        ├── OntologyEngine.php         # Pure PHP 8 PDO Ontology Engine (7 governed tools)
        └── query.php                  # Auth/CSRF endpoints + DeepSeek tool-calling controller
```

---

## 5. Security Architecture

- **Backend-Only Secret Management & SSRF Prevention:** `DEEPSEEK_API_KEY` resides exclusively in `.env` on the server (never exposed to the browser or `localStorage`). `query.php` hardcodes `https://api.deepseek.com/chat/completions`, enforces `CURLPROTO_HTTPS` with strict TLS verification, and allowlists `deepseek-chat`.
- **Session Authentication + CSRF + Same-Origin Policy:** Access to both schema and query endpoints requires signing in (`APP_LOGIN_ID` / `APP_PASSWORD`, verified via timing-safe `hash_equals` or `password_verify` with `APP_PASSWORD_HASH`). Sessions use `ONTOLOGY_SESSID` (`Secure`, `HttpOnly`, `SameSite=Strict`), session ID regeneration on login, a 64-character `X-CSRF-Token` header requirement, and strict same-origin validation.
- **Sliding-Window IP Rate Limiting:** Atomic file-locked rate buckets in OS temp storage cap login attempts (`8` per `10` minutes per IP + `250ms` failed-login delay) and ontology queries (`15` per `60` seconds per IP, `600`-character query cap, `16 KB` body limit).
- **SQL Injection & Malicious Query Execution Immunity (5-Layer Guardrails):**
  1. **Driver Multi-Statement Lock & `READ ONLY` Session Default:** PDO sets `PDO::MYSQL_ATTR_MULTI_STATEMENTS => false` (blocking stacked `; DROP ...` queries) and locks every database session with `SET SESSION TRANSACTION READ ONLY` and `SET SESSION max_statement_time = 5` on connect. Runtime DDL (`CREATE/DROP`) is removed.
  2. **Strict Identifier Regex + Backtick Quoting (`ident()`):** Every dynamic table, alias, join key, and `GROUP BY` column is validated against `/^[a-zA-Z_][a-zA-Z0-9_]{0,63}$/` and backtick-escaped alongside `information_schema.columns` allowlisting.
  3. **Two-Phase Human Approval Tokens (Indirect Prompt-Injection Defense):** LLM tool calls execute `execute_action` strictly in `dry_run = true` mode—the AI model can never autonomously commit a database write. Validated dry runs return a 5-minute, single-use, session-bound HMAC `approval_token` redeemable only via a dedicated human click on `?action=commit_action`.
  4. **Execution Timeouts & Hop Caps:** MariaDB aborts any statement exceeding `5s` (`max_statement_time = 5`), and graph pathfinding caps traversals at `<= 6` hops.
  5. **Sensitive Column & Physical Schema Lockdown:** Explicit safe column projections replace `SELECT *`, stripping sensitive patterns (`password|secret|token|api_key|private_key|ssn|credit_card|cvv`) and internal surrogate `*_id` keys. Physical table names, primary/foreign key columns, and `compiled_sql` strings are completely omitted from `?action=schema`, LLM tool outputs, and UI traces, and database/SQL schema reconnaissance prompts are deterministically blocked (`SCHEMA_RECON_BLOCKED`).
- **XSS & HTTP Header Hardening:** Markdown output is sanitized with `DOMPurify v3.1.7` loaded with pinned SHA-384 Subresource Integrity (`integrity`) hashes alongside `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy`.
- **Web-Root File Isolation & MySQL Network Lockdown:** `.htaccess` returns `HTTP 403` for `/.env`, `/.htaccess`, `/ontology.json`, `/api/`, `/api/config.php`, and `/api/OntologyEngine.php`. On Linux, PHP connects to MySQL over the local Unix socket (`localhost`), while external port `3306` access in Hostinger is restricted exclusively to the developer's IP address (wildcard `%` disabled).

---

## 6. Local Setup & CLI Usage

### Prerequisites
- **Python 3.11+** (with `pymysql` and `pyyaml` inside `.venv`)
- **PHP 8.1+** with `pdo_mysql` and `curl` extensions (optional, for running `web/` locally)

### 1. Configure `.env`

Create `.env` (for Python scripts) and `web/.env` (for the web app):

```env
DB_HOST=srv1674.hstgr.io
DB_PORT=3306
DB_NAME=u409673832_ontology
DB_USER=u409673832_raju
DB_PASSWORD='YOUR_MYSQL_PASSWORD'

DEEPSEEK_API_KEY=sk-your-deepseek-api-key
DEEPSEEK_MODEL=deepseek-chat

APP_LOGIN_ID=your_login_id
APP_PASSWORD=your_strong_password
```

> **Tip:** You can also store a bcrypt hash via `APP_PASSWORD_HASH` (generated with `php -r 'echo password_hash("your_password", PASSWORD_BCRYPT) . PHP_EOL;'`) instead of plaintext `APP_PASSWORD`.

### 2. Provision Schema & Seed Data (First-Time DB Setup Only)

```bash
# Create virtual environment and install dependencies
python3 -m venv .venv
.venv/bin/pip install pymysql pyyaml

# 1. Apply 18-table DDL schema
.venv/bin/python apply_schema.py

# 2. (Optional) Regenerate deterministic 270,280-row synthetic dataset
.venv/bin/python generate_data.py

# 3. Stream seed_data.sql into MySQL and verify row counts
.venv/bin/python import_data.py
```

### 3. Run the Python CLI Ontology Agent

```bash
# Run deterministic Ontology + Guardrail walkthrough (no API key required)
.venv/bin/python agent.py --demo

# Ask a single natural-language question via DeepSeek tool-calling
.venv/bin/python agent.py "Find DefectiveRiskSuppliers and dry-run putting SUP-019 on hold"

# Launch interactive REPL
.venv/bin/python agent.py
```

### 4. Run the Web Console Locally

```bash
php -S localhost:8080 -t web
```
Then open `http://localhost:8080` and sign in with `APP_LOGIN_ID` / `APP_PASSWORD`.

---

## 7. Hostinger Deployment Guide (Step-by-Step)

The web frontend and PHP 8 backend deploy together as a single self-contained bundle from `web/` to the subdomain **`ontology.ajarafashion.com`**.

### Step 1: Create Subdomain & MySQL Database in hPanel
1. In **Hostinger hPanel → Websites → Domains → Subdomains**, ensure `ontology.ajarafashion.com` exists (document root: `public_html/ontology`).
2. In **Databases → Management**, ensure database `u409673832_ontology` exists and has `schema.sql` + `data/seed_data.sql` imported.
3. Under **External connections**:
   - Keep **`Any IP address (%)` deleted**.
   - Only add your own workstation's public IPv4 address if you want to run Python scripts from your local machine. The deployed Hostinger PHP app connects internally via `localhost` (`<1ms` Unix socket) and needs **no external IP rule**.

### Step 2: Verify `web/.env`
Ensure `web/.env` contains valid production values for `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DEEPSEEK_API_KEY`, `APP_LOGIN_ID`, and `APP_PASSWORD`.

### Step 3: Lint PHP & Build the Deployment Archive
Package the contents of `web/` into `ontology-ajarafashion-deploy.zip` at the repository root (deploying via archive ensures `.htaccess` and `.env` are included intact):

```bash
# Validate PHP syntax before packaging
php -l web/api/config.php && php -l web/api/OntologyEngine.php && php -l web/api/query.php

# Build clean deployment zip from inside web/
cd web
rm -f ../ontology-ajarafashion-deploy.zip
zip -r ../ontology-ajarafashion-deploy.zip index.html ontology.json .htaccess .env api/
cd ..
```

### Step 4: Deploy to `ontology.ajarafashion.com`

#### Option A: Automated Deploy via Hostinger MCP (Recommended)
With `@hostinger/mcp` connected in Antigravity (or Claude/Cursor), ask the agent to deploy or invoke `hosting_deploy` followed by `hosting_cache_clear`:

1. **`hosting_deploy` parameters:**
   ```json
   {
     "domain": "ontology.ajarafashion.com",
     "path": "/Volumes/outside/learning/ontology/ontology-ajarafashion-deploy.zip",
     "type": "static"
   }
   ```
   *(In Hostinger MCP, `type: "static"` extracts HTML + PHP + `.htaccess` archives directly into the subdomain document root.)*
2. **`hosting_cache_clear` parameters:**
   ```json
   {
     "domain": "ontology.ajarafashion.com",
     "scope": "all"
   }
   ```

#### Option B: Manual Deploy via hPanel File Manager
1. Open **hPanel → Files → File Manager** and navigate to `domains/ajarafashion.com/public_html/ontology/`.
2. Upload `ontology-ajarafashion-deploy.zip` into that folder.
3. Right-click `ontology-ajarafashion-deploy.zip` → **Extract** into `.` (overwriting existing files), then **Delete** the `.zip` archive from `public_html/ontology/` so the archive itself is never web-accessible.
4. In **hPanel → Performance → Cache Manager**, click **Purge All**.

---

## 8. Post-Deployment Verification

Run these checks from your terminal after any deployment to confirm availability and security controls:

```bash
# 1. Frontend should return HTTP 200
curl -sSI https://ontology.ajarafashion.com/ | head -n 15

# 2. Sensitive files & internal PHP libraries MUST all return HTTP 403
for p in "/.env" "/.htaccess" "/ontology.json" "/api/" "/api/config.php" "/api/OntologyEngine.php"; do
  printf "%-25s -> " "$p"
  curl -sS -o /dev/null -w "HTTP %{http_code}\n" "https://ontology.ajarafashion.com${p}"
done

# 3. Unauthenticated API calls MUST return HTTP 401
curl -i https://ontology.ajarafashion.com/api/query.php?action=schema
```

Finally, open https://ontology.ajarafashion.com, sign in with your `APP_LOGIN_ID` and `APP_PASSWORD`, and click any preset scenario chip to verify live multi-hop graph traversal, DeepSeek reasoning, and action axiom guardrails.
