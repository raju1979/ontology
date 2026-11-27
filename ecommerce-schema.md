# E-Commerce Domain Data Schema

A moderately complex, production-style **18-table** relational schema spanning **6 bounded domains**. Designed for realistic OLTP/analytics workloads as well as **AI Ontology / Knowledge Graph** mapping (hierarchical taxonomies, SKU variants, multi-warehouse fulfillment, reverse logistics, and multi-hop entity relationships).

---

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    customer_segments ||--o{ customers : classifies
    customers ||--o{ addresses : has
    customers ||--o{ orders : places
    customers ||--o{ product_reviews : writes
    customers ||--o{ returns : requests
    customers ||--o{ support_tickets : opens

    categories ||--o{ categories : parent_of
    categories ||--o{ products : categorizes
    categories ||--o{ promotions : scopes
    brands ||--o{ products : owns
    suppliers ||--o{ products : supplies

    products ||--o{ product_variants : has_sku
    products ||--o{ product_reviews : receives

    warehouses ||--o{ inventory_levels : stocks
    product_variants ||--o{ inventory_levels : stocked_as

    promotions ||--o{ orders : discounts
    addresses ||--o{ orders : ships_or_bills_to

    orders ||--|{ order_items : contains
    product_variants ||--o{ order_items : purchased_as
    warehouses ||--o{ order_items : fulfills

    orders ||--o{ payments : paid_via
    orders ||--o{ shipments : shipped_via
    warehouses ||--o{ shipments : dispatches

    orders ||--o{ returns : has_rma
    order_items ||--o{ returns : returned_line
    order_items ||--o| product_reviews : verified_purchase

    orders ||--o{ support_tickets : about_order
    returns ||--o{ support_tickets : about_return
```

---

## 2. Domain Overview (18 Tables)

| Domain | Tables | Key Modeling Features |
| :--- | :--- | :--- |
| **1. Customers & Loyalty** | `customer_segments`, `customers`, `addresses` | Loyalty tiers, acquisition attribution, multiple shipping/billing addresses |
| **2. Catalog & Supply** | `categories`, `brands`, `suppliers`, `products`, `product_variants` | Self-referencing category tree, base product vs. purchasable SKU variants, vendor lead times |
| **3. Inventory & Fulfillment Network** | `warehouses`, `inventory_levels` | Regional fulfillment centers, on-hand vs. reserved stock, reorder thresholds |
| **4. Pricing & Promotions** | `promotions` | Percentage/fixed/free-shipping campaigns, optional category scoping, usage caps |
| **5. Orders, Payments & Logistics** | `orders`, `order_items`, `payments`, `shipments`, `returns` | Split-warehouse fulfillment, multi-attempt payments, SLA tracking, item-level RMAs |
| **6. Reviews & Customer Support** | `product_reviews`, `support_tickets` | Verified-purchase linkage, ticket escalations tied to orders and returns |

---

## 3. Table Specifications

### Domain 1: Customers & Loyalty

#### 3.1 `customer_segments`
Defines loyalty tiers and automatic benefits.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `segment_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `code` | `VARCHAR(30)` | No | **UNIQUE** (`STANDARD`, `SILVER`, `GOLD`, `VIP`) |
| `name` | `VARCHAR(80)` | No | Display name |
| `min_annual_spend` | `DECIMAL(12,2)` | No | Default `0.00`, `>= 0` |
| `discount_pct` | `DECIMAL(5,2)` | No | `0.00` to `100.00` |
| `free_shipping_eligible` | `BOOLEAN` | No | Default `false` |
| `priority_support` | `BOOLEAN` | No | Default `false` |

#### 3.2 `customers`
Core customer identity and lifecycle state.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `customer_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `external_ref` | `VARCHAR(36)` | No | **UNIQUE** UUID / public identifier |
| `email` | `VARCHAR(255)` | No | **UNIQUE** |
| `phone` | `VARCHAR(30)` | Yes | E.164 format preferred |
| `first_name` | `VARCHAR(100)` | No | |
| `last_name` | `VARCHAR(100)` | No | |
| `segment_id` | `BIGINT` | No | **FK** -> `customer_segments.segment_id` |
| `account_status` | `VARCHAR(20)` | No | `ACTIVE`, `SUSPENDED`, `CHURNED` |
| `acquisition_channel` | `VARCHAR(40)` | No | `ORGANIC`, `PAID_SEARCH`, `SOCIAL`, `REFERRAL`, `AFFILIATE`, `DIRECT` |
| `marketing_opt_in` | `BOOLEAN` | No | Default `false` |
| `registered_at` | `TIMESTAMPTZ` | No | |
| `last_active_at` | `TIMESTAMPTZ` | Yes | |

#### 3.3 `addresses`
Saved customer shipping and billing locations.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `address_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `customer_id` | `BIGINT` | No | **FK** -> `customers.customer_id` |
| `address_type` | `VARCHAR(20)` | No | `SHIPPING`, `BILLING`, `BOTH` |
| `recipient_name` | `VARCHAR(200)` | No | |
| `line1` | `VARCHAR(255)` | No | |
| `line2` | `VARCHAR(255)` | Yes | |
| `city` | `VARCHAR(100)` | No | |
| `state_province` | `VARCHAR(100)` | No | |
| `postal_code` | `VARCHAR(20)` | No | |
| `country_code` | `CHAR(2)` | No | ISO 3166-1 alpha-2 (`US`, `IN`, `GB`, `DE`, `CA`, etc.) |
| `region` | `VARCHAR(30)` | No | `NA`, `EMEA`, `APAC`, `LATAM` |
| `is_default` | `BOOLEAN` | No | Default `false` |
| `created_at` | `TIMESTAMPTZ` | No | |

---

### Domain 2: Catalog & Supply

#### 3.4 `categories`
Hierarchical product taxonomy (supports multi-level parent/child trees).
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `category_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `parent_category_id` | `BIGINT` | Yes | **FK** -> `categories.category_id` (`NULL` for root categories) |
| `slug` | `VARCHAR(120)` | No | **UNIQUE** |
| `name` | `VARCHAR(120)` | No | |
| `level_depth` | `SMALLINT` | No | `0` = root, `1` = sub-category, `2` = leaf |
| `is_active` | `BOOLEAN` | No | Default `true` |

#### 3.5 `brands`
First-party and third-party brands sold on the platform.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `brand_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `name` | `VARCHAR(120)` | No | **UNIQUE** |
| `slug` | `VARCHAR(120)` | No | **UNIQUE** |
| `country_code` | `CHAR(2)` | No | Brand HQ country |
| `is_house_brand` | `BOOLEAN` | No | Default `false` (`true` = private label) |

#### 3.6 `suppliers`
Upstream vendors/manufacturers supplying catalog products.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `supplier_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `code` | `VARCHAR(30)` | No | **UNIQUE** |
| `name` | `VARCHAR(150)` | No | |
| `contact_email` | `VARCHAR(255)` | No | |
| `country_code` | `CHAR(2)` | No | |
| `lead_time_days` | `SMALLINT` | No | `> 0` |
| `reliability_score` | `DECIMAL(4,2)` | No | `0.00` to `100.00` |
| `status` | `VARCHAR(20)` | No | `ACTIVE`, `ON_HOLD`, `TERMINATED` |

#### 3.7 `products`
Conceptual/master product entity (grouped above SKU variants).
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `product_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `category_id` | `BIGINT` | No | **FK** -> `categories.category_id` |
| `brand_id` | `BIGINT` | No | **FK** -> `brands.brand_id` |
| `primary_supplier_id` | `BIGINT` | No | **FK** -> `suppliers.supplier_id` |
| `slug` | `VARCHAR(180)` | No | **UNIQUE** |
| `name` | `VARCHAR(200)` | No | |
| `description` | `TEXT` | Yes | |
| `lifecycle_status` | `VARCHAR(20)` | No | `DRAFT`, `ACTIVE`, `DISCONTINUED`, `SEASONAL` |
| `tax_class` | `VARCHAR(20)` | No | `STANDARD`, `REDUCED`, `ZERO` |
| `is_returnable` | `BOOLEAN` | No | Default `true` |
| `launched_at` | `TIMESTAMPTZ` | Yes | |
| `created_at` | `TIMESTAMPTZ` | No | |

#### 3.8 `product_variants`
Concrete, purchasable SKUs (size/color/capacity configurations).
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `variant_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `product_id` | `BIGINT` | No | **FK** -> `products.product_id` |
| `sku` | `VARCHAR(60)` | No | **UNIQUE** |
| `barcode_ean` | `VARCHAR(20)` | Yes | **UNIQUE** |
| `color` | `VARCHAR(50)` | Yes | |
| `size_label` | `VARCHAR(40)` | Yes | e.g., `S`, `M`, `L`, `256GB`, `15-inch` |
| `material_or_spec` | `VARCHAR(80)` | Yes | |
| `unit_cost` | `DECIMAL(12,2)` | No | Wholesale/COGS cost (`> 0`) |
| `list_price` | `DECIMAL(12,2)` | No | Retail price (`>= unit_cost` typically) |
| `weight_kg` | `DECIMAL(8,3)` | No | `> 0` |
| `is_active` | `BOOLEAN` | No | Default `true` |
| `created_at` | `TIMESTAMPTZ` | No | |

---

### Domain 3: Inventory & Fulfillment Network

#### 3.9 `warehouses`
Physical fulfillment nodes.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `warehouse_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `code` | `VARCHAR(20)` | No | **UNIQUE** (e.g., `WH-US-EAST`, `WH-EU-CENTRAL`) |
| `name` | `VARCHAR(120)` | No | |
| `city` | `VARCHAR(100)` | No | |
| `country_code` | `CHAR(2)` | No | |
| `region` | `VARCHAR(30)` | No | `NA`, `EMEA`, `APAC`, `LATAM` |
| `max_capacity_units` | `INTEGER` | No | `> 0` |
| `is_active` | `BOOLEAN` | No | Default `true` |

#### 3.10 `inventory_levels`
Stock position per `(warehouse, variant)` pair.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `inventory_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `warehouse_id` | `BIGINT` | No | **FK** -> `warehouses.warehouse_id` |
| `variant_id` | `BIGINT` | No | **FK** -> `product_variants.variant_id` |
| `quantity_on_hand` | `INTEGER` | No | `>= 0` (Unique composite on `warehouse_id, variant_id`) |
| `quantity_reserved` | `INTEGER` | No | `>= 0` and `<= quantity_on_hand` |
| `reorder_point` | `INTEGER` | No | `>= 0` |
| `reorder_quantity` | `INTEGER` | No | `> 0` |
| `last_restocked_at` | `TIMESTAMPTZ` | Yes | |
| `updated_at` | `TIMESTAMPTZ` | No | |

---

### Domain 4: Pricing & Promotions

#### 3.11 `promotions`
Promotional campaigns and coupon codes.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `promotion_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `code` | `VARCHAR(40)` | No | **UNIQUE** |
| `name` | `VARCHAR(150)` | No | |
| `discount_type` | `VARCHAR(20)` | No | `PERCENTAGE`, `FIXED_AMOUNT`, `FREE_SHIPPING` |
| `discount_value` | `DECIMAL(12,2)` | No | `>= 0` (`0` when `FREE_SHIPPING`) |
| `min_order_subtotal` | `DECIMAL(12,2)` | No | Default `0.00` |
| `applies_to_category_id` | `BIGINT` | Yes | **FK** -> `categories.category_id` (`NULL` = storewide) |
| `usage_limit` | `INTEGER` | Yes | `NULL` = unlimited |
| `times_used` | `INTEGER` | No | Default `0` |
| `starts_at` | `TIMESTAMPTZ` | No | |
| `ends_at` | `TIMESTAMPTZ` | No | `ends_at > starts_at` |
| `is_active` | `BOOLEAN` | No | Default `true` |

---

### Domain 5: Orders, Payments & Logistics

#### 3.12 `orders`
Customer order header and financial summary.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `order_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `order_number` | `VARCHAR(30)` | No | **UNIQUE** (e.g., `ORD-2026-0001042`) |
| `customer_id` | `BIGINT` | No | **FK** -> `customers.customer_id` |
| `shipping_address_id` | `BIGINT` | No | **FK** -> `addresses.address_id` |
| `billing_address_id` | `BIGINT` | No | **FK** -> `addresses.address_id` |
| `promotion_id` | `BIGINT` | Yes | **FK** -> `promotions.promotion_id` |
| `order_status` | `VARCHAR(25)` | No | `PENDING`, `PAID`, `FULFILLING`, `SHIPPED`, `DELIVERED`, `CANCELLED`, `REFUNDED` |
| `sales_channel` | `VARCHAR(20)` | No | `WEB`, `MOBILE_APP`, `MARKETPLACE`, `B2B_PORTAL` |
| `currency_code` | `CHAR(3)` | No | Default `USD` |
| `subtotal_amount` | `DECIMAL(12,2)` | No | Sum of item `quantity * unit_price` |
| `discount_amount` | `DECIMAL(12,2)` | No | `>= 0` |
| `shipping_amount` | `DECIMAL(12,2)` | No | `>= 0` |
| `tax_amount` | `DECIMAL(12,2)` | No | `>= 0` |
| `total_amount` | `DECIMAL(12,2)` | No | `subtotal - discount + shipping + tax` |
| `placed_at` | `TIMESTAMPTZ` | No | |
| `cancelled_at` | `TIMESTAMPTZ` | Yes | |

#### 3.13 `order_items`
Individual SKU lines on an order, including warehouse allocation and unit COGS snapshot.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `order_item_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `order_id` | `BIGINT` | No | **FK** -> `orders.order_id` |
| `variant_id` | `BIGINT` | No | **FK** -> `product_variants.variant_id` |
| `fulfilled_warehouse_id` | `BIGINT` | Yes | **FK** -> `warehouses.warehouse_id` |
| `quantity` | `INTEGER` | No | `> 0` |
| `unit_list_price` | `DECIMAL(12,2)` | No | Price at time of purchase |
| `unit_cost_snapshot` | `DECIMAL(12,2)` | No | COGS snapshot for margin calculation |
| `line_discount_amount` | `DECIMAL(12,2)` | No | Default `0.00` |
| `line_tax_amount` | `DECIMAL(12,2)` | No | Default `0.00` |
| `line_total_amount` | `DECIMAL(12,2)` | No | `(quantity * unit_list_price) - line_discount_amount + line_tax_amount` |
| `item_status` | `VARCHAR(25)` | No | `ALLOCATED`, `SHIPPED`, `DELIVERED`, `CANCELLED`, `RETURNED` |

#### 3.14 `payments`
Payment attempts, captures, and refunds per order (supports retries & partial refunds).
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `payment_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `order_id` | `BIGINT` | No | **FK** -> `orders.order_id` |
| `payment_method` | `VARCHAR(25)` | No | `CREDIT_CARD`, `DEBIT_CARD`, `WALLET`, `BNPL`, `BANK_TRANSFER`, `UPI` |
| `provider` | `VARCHAR(40)` | No | `STRIPE`, `ADYEN`, `PAYPAL`, `KLARNA`, `RAZORPAY` |
| `transaction_type` | `VARCHAR(20)` | No | `CAPTURE`, `REFUND` |
| `payment_status` | `VARCHAR(20)` | No | `SUCCEEDED`, `FAILED`, `PENDING` |
| `amount` | `DECIMAL(12,2)` | No | `> 0` |
| `provider_tx_ref` | `VARCHAR(80)` | No | **UNIQUE** |
| `failure_reason` | `VARCHAR(80)` | Yes | e.g., `INSUFFICIENT_FUNDS`, `FRAUD_BLOCK`, `EXPIRED_CARD` |
| `processed_at` | `TIMESTAMPTZ` | No | |

#### 3.15 `shipments`
Physical packages dispatched from warehouses (supports split shipments per order).
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `shipment_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `order_id` | `BIGINT` | No | **FK** -> `orders.order_id` |
| `warehouse_id` | `BIGINT` | No | **FK** -> `warehouses.warehouse_id` |
| `carrier` | `VARCHAR(40)` | No | `FEDEX`, `UPS`, `DHL`, `USPS`, `BLUEDART` |
| `service_level` | `VARCHAR(25)` | No | `STANDARD`, `EXPRESS`, `NEXT_DAY`, `FREIGHT` |
| `tracking_number` | `VARCHAR(60)` | No | **UNIQUE** |
| `shipment_status` | `VARCHAR(25)` | No | `LABEL_CREATED`, `IN_TRANSIT`, `OUT_FOR_DELIVERY`, `DELIVERED`, `DELAYED`, `LOST` |
| `shipping_cost_actual` | `DECIMAL(10,2)` | No | Carrier cost billed to merchant |
| `shipped_at` | `TIMESTAMPTZ` | Yes | |
| `estimated_delivery_at` | `TIMESTAMPTZ` | No | |
| `delivered_at` | `TIMESTAMPTZ` | Yes | |

#### 3.16 `returns`
Reverse logistics / RMA records linked to specific order items.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `return_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `rma_number` | `VARCHAR(30)` | No | **UNIQUE** (e.g., `RMA-2026-00419`) |
| `order_id` | `BIGINT` | No | **FK** -> `orders.order_id` |
| `order_item_id` | `BIGINT` | No | **FK** -> `order_items.order_item_id` |
| `customer_id` | `BIGINT` | No | **FK** -> `customers.customer_id` |
| `quantity_returned` | `INTEGER` | No | `> 0` and `<= order_items.quantity` |
| `reason_code` | `VARCHAR(35)` | No | `DEFECTIVE`, `WRONG_SIZE`, `NOT_AS_DESCRIBED`, `DAMAGED_IN_TRANSIT`, `CHANGED_MIND` |
| `inspection_condition` | `VARCHAR(25)` | Yes | `UNOPENED`, `RESELLABLE`, `DAMAGED`, `SCRAP` |
| `return_status` | `VARCHAR(25)` | No | `REQUESTED`, `APPROVED`, `RECEIVED`, `REFUNDED`, `REJECTED` |
| `refund_amount` | `DECIMAL(12,2)` | No | `>= 0` |
| `requested_at` | `TIMESTAMPTZ` | No | |
| `resolved_at` | `TIMESTAMPTZ` | Yes | |

---

### Domain 6: Reviews & Customer Support

#### 3.17 `product_reviews`
Customer ratings and text reviews with verified-purchase attribution.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `review_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `product_id` | `BIGINT` | No | **FK** -> `products.product_id` |
| `customer_id` | `BIGINT` | No | **FK** -> `customers.customer_id` |
| `order_item_id` | `BIGINT` | Yes | **FK** -> `order_items.order_item_id` (`NOT NULL` = verified purchase) |
| `rating` | `SMALLINT` | No | `1` to `5` |
| `sentiment_label` | `VARCHAR(15)` | No | `POSITIVE`, `NEUTRAL`, `NEGATIVE` |
| `title` | `VARCHAR(150)` | No | |
| `review_body` | `TEXT` | Yes | |
| `helpful_votes` | `INTEGER` | No | Default `0` |
| `moderation_status` | `VARCHAR(20)` | No | `PUBLISHED`, `FLAGGED`, `HIDDEN` |
| `created_at` | `TIMESTAMPTZ` | No | |

#### 3.18 `support_tickets`
Customer service cases linked to customers, orders, and/or returns.
| Column | Logical Type | Nullable | Constraints / Notes |
| :--- | :--- | :--- | :--- |
| `ticket_id` | `BIGINT` / `SERIAL` | No | **PK** |
| `ticket_number` | `VARCHAR(30)` | No | **UNIQUE** (e.g., `TCK-2026-01920`) |
| `customer_id` | `BIGINT` | No | **FK** -> `customers.customer_id` |
| `order_id` | `BIGINT` | Yes | **FK** -> `orders.order_id` |
| `return_id` | `BIGINT` | Yes | **FK** -> `returns.return_id` |
| `issue_category` | `VARCHAR(35)` | No | `LATE_DELIVERY`, `PAYMENT_ISSUE`, `RETURN_REFUND`, `PRODUCT_DEFECT`, `ACCOUNT_ACCESS` |
| `priority` | `VARCHAR(15)` | No | `LOW`, `MEDIUM`, `HIGH`, `URGENT` |
| `ticket_status` | `VARCHAR(20)` | No | `OPEN`, `IN_PROGRESS`, `WAITING_CUSTOMER`, `RESOLVED`, `CLOSED` |
| `subject` | `VARCHAR(200)` | No | |
| `csat_score` | `SMALLINT` | Yes | `1` to `5` (`NULL` until resolved/rated) |
| `opened_at` | `TIMESTAMPTZ` | No | |
| `resolved_at` | `TIMESTAMPTZ` | Yes | |

---

## 4. Key Domain Rules & Ontology Axioms (For Downstream SQL & Data Generation)

1. **Temporal Consistency:**
   - `customers.registered_at <= orders.placed_at <= shipments.shipped_at <= shipments.delivered_at <= returns.requested_at <= returns.resolved_at`.
2. **Financial Integrity:**
   - `orders.total_amount = subtotal_amount - discount_amount + shipping_amount + tax_amount`.
   - Succeeded `CAPTURE` payments for a paid/delivered order sum to `orders.total_amount`.
   - `REFUND` payments correlate with `returns` in `REFUNDED` status or `REFUNDED` orders.
3. **Catalog & Return Eligibility:**
   - Non-returnable products (`products.is_returnable = false`) only permit returns when `reason_code IN ('DEFECTIVE', 'DAMAGED_IN_TRANSIT')`.
4. **Inventory Allocation:**
   - Every `inventory_levels` row satisfies `0 <= quantity_reserved <= quantity_on_hand`.
5. **Multi-Hop Reasoning Paths (Ontology Ready):**
   - *Supplier Quality Impact:* `suppliers -> products -> product_variants -> order_items -> returns (DEFECTIVE) -> support_tickets`.
   - *Logistics SLA Impact:* `warehouses -> shipments (DELAYED) -> orders -> customers (VIP) -> support_tickets (LATE_DELIVERY)`.
   - *Margin & Promo Attribution:* `promotions -> categories -> products -> product_variants (unit_cost vs list_price) -> order_items`.
