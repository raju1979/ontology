-- ============================================================================
-- E-Commerce Domain Ontology Schema (MySQL 8.0+ / MariaDB 10.6+)
-- Database: u409673832_ontology
-- Total Tables: 18 across 6 bounded domains
-- ============================================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

DROP TABLE IF EXISTS support_tickets;
DROP TABLE IF EXISTS product_reviews;
DROP TABLE IF EXISTS returns;
DROP TABLE IF EXISTS shipments;
DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS promotions;
DROP TABLE IF EXISTS inventory_levels;
DROP TABLE IF EXISTS warehouses;
DROP TABLE IF EXISTS product_variants;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS suppliers;
DROP TABLE IF EXISTS brands;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS addresses;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS customer_segments;

SET FOREIGN_KEY_CHECKS = 1;

-- ============================================================================
-- DOMAIN 1: CUSTOMERS & LOYALTY
-- ============================================================================

CREATE TABLE customer_segments (
    segment_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    code VARCHAR(30) NOT NULL,
    name VARCHAR(80) NOT NULL,
    min_annual_spend DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    discount_pct DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    free_shipping_eligible TINYINT(1) NOT NULL DEFAULT 0,
    priority_support TINYINT(1) NOT NULL DEFAULT 0,
    PRIMARY KEY (segment_id),
    UNIQUE KEY uq_customer_segments_code (code),
    CONSTRAINT chk_seg_min_spend CHECK (min_annual_spend >= 0),
    CONSTRAINT chk_seg_discount CHECK (discount_pct >= 0 AND discount_pct <= 100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE customers (
    customer_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    external_ref VARCHAR(36) NOT NULL,
    email VARCHAR(255) NOT NULL,
    phone VARCHAR(30) NULL,
    first_name VARCHAR(100) NOT NULL,
    last_name VARCHAR(100) NOT NULL,
    segment_id BIGINT UNSIGNED NOT NULL,
    account_status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    acquisition_channel VARCHAR(40) NOT NULL,
    marketing_opt_in TINYINT(1) NOT NULL DEFAULT 0,
    registered_at DATETIME NOT NULL,
    last_active_at DATETIME NULL,
    PRIMARY KEY (customer_id),
    UNIQUE KEY uq_customers_external_ref (external_ref),
    UNIQUE KEY uq_customers_email (email),
    KEY idx_customers_segment (segment_id),
    KEY idx_customers_status_channel (account_status, acquisition_channel),
    KEY idx_customers_registered_at (registered_at),
    CONSTRAINT fk_customers_segment
        FOREIGN KEY (segment_id) REFERENCES customer_segments (segment_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_customers_status
        CHECK (account_status IN ('ACTIVE', 'SUSPENDED', 'CHURNED')),
    CONSTRAINT chk_customers_channel
        CHECK (acquisition_channel IN ('ORGANIC', 'PAID_SEARCH', 'SOCIAL', 'REFERRAL', 'AFFILIATE', 'DIRECT'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE addresses (
    address_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    customer_id BIGINT UNSIGNED NOT NULL,
    address_type VARCHAR(20) NOT NULL DEFAULT 'BOTH',
    recipient_name VARCHAR(200) NOT NULL,
    line1 VARCHAR(255) NOT NULL,
    line2 VARCHAR(255) NULL,
    city VARCHAR(100) NOT NULL,
    state_province VARCHAR(100) NOT NULL,
    postal_code VARCHAR(20) NOT NULL,
    country_code CHAR(2) NOT NULL,
    region VARCHAR(30) NOT NULL,
    is_default TINYINT(1) NOT NULL DEFAULT 0,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (address_id),
    KEY idx_addresses_customer (customer_id),
    KEY idx_addresses_country_region (country_code, region),
    CONSTRAINT fk_addresses_customer
        FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT chk_addresses_type
        CHECK (address_type IN ('SHIPPING', 'BILLING', 'BOTH')),
    CONSTRAINT chk_addresses_region
        CHECK (region IN ('NA', 'EMEA', 'APAC', 'LATAM'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================================================
-- DOMAIN 2: CATALOG & SUPPLY
-- ============================================================================

CREATE TABLE categories (
    category_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    parent_category_id BIGINT UNSIGNED NULL,
    slug VARCHAR(120) NOT NULL,
    name VARCHAR(120) NOT NULL,
    level_depth SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    PRIMARY KEY (category_id),
    UNIQUE KEY uq_categories_slug (slug),
    KEY idx_categories_parent (parent_category_id),
    CONSTRAINT fk_categories_parent
        FOREIGN KEY (parent_category_id) REFERENCES categories (category_id)
        ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE brands (
    brand_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    name VARCHAR(120) NOT NULL,
    slug VARCHAR(120) NOT NULL,
    country_code CHAR(2) NOT NULL,
    is_house_brand TINYINT(1) NOT NULL DEFAULT 0,
    PRIMARY KEY (brand_id),
    UNIQUE KEY uq_brands_name (name),
    UNIQUE KEY uq_brands_slug (slug)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE suppliers (
    supplier_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    code VARCHAR(30) NOT NULL,
    name VARCHAR(150) NOT NULL,
    contact_email VARCHAR(255) NOT NULL,
    country_code CHAR(2) NOT NULL,
    lead_time_days SMALLINT UNSIGNED NOT NULL,
    reliability_score DECIMAL(5, 2) NOT NULL DEFAULT 95.00,
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    PRIMARY KEY (supplier_id),
    UNIQUE KEY uq_suppliers_code (code),
    KEY idx_suppliers_status (status),
    CONSTRAINT chk_suppliers_lead_time CHECK (lead_time_days > 0),
    CONSTRAINT chk_suppliers_reliability CHECK (reliability_score >= 0 AND reliability_score <= 100),
    CONSTRAINT chk_suppliers_status CHECK (status IN ('ACTIVE', 'ON_HOLD', 'TERMINATED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE products (
    product_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    category_id BIGINT UNSIGNED NOT NULL,
    brand_id BIGINT UNSIGNED NOT NULL,
    primary_supplier_id BIGINT UNSIGNED NOT NULL,
    slug VARCHAR(180) NOT NULL,
    name VARCHAR(200) NOT NULL,
    description TEXT NULL,
    lifecycle_status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    tax_class VARCHAR(20) NOT NULL DEFAULT 'STANDARD',
    is_returnable TINYINT(1) NOT NULL DEFAULT 1,
    launched_at DATETIME NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (product_id),
    UNIQUE KEY uq_products_slug (slug),
    KEY idx_products_category (category_id),
    KEY idx_products_brand (brand_id),
    KEY idx_products_supplier (primary_supplier_id),
    KEY idx_products_lifecycle (lifecycle_status),
    CONSTRAINT fk_products_category
        FOREIGN KEY (category_id) REFERENCES categories (category_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_products_brand
        FOREIGN KEY (brand_id) REFERENCES brands (brand_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_products_supplier
        FOREIGN KEY (primary_supplier_id) REFERENCES suppliers (supplier_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_products_lifecycle
        CHECK (lifecycle_status IN ('DRAFT', 'ACTIVE', 'DISCONTINUED', 'SEASONAL')),
    CONSTRAINT chk_products_tax_class
        CHECK (tax_class IN ('STANDARD', 'REDUCED', 'ZERO'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE product_variants (
    variant_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    product_id BIGINT UNSIGNED NOT NULL,
    sku VARCHAR(60) NOT NULL,
    barcode_ean VARCHAR(20) NULL,
    color VARCHAR(50) NULL,
    size_label VARCHAR(40) NULL,
    material_or_spec VARCHAR(80) NULL,
    unit_cost DECIMAL(12, 2) NOT NULL,
    list_price DECIMAL(12, 2) NOT NULL,
    weight_kg DECIMAL(8, 3) NOT NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (variant_id),
    UNIQUE KEY uq_product_variants_sku (sku),
    UNIQUE KEY uq_product_variants_ean (barcode_ean),
    KEY idx_product_variants_product (product_id),
    KEY idx_product_variants_active_price (is_active, list_price),
    CONSTRAINT fk_product_variants_product
        FOREIGN KEY (product_id) REFERENCES products (product_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT chk_variants_cost CHECK (unit_cost > 0),
    CONSTRAINT chk_variants_price CHECK (list_price > 0),
    CONSTRAINT chk_variants_weight CHECK (weight_kg > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================================================
-- DOMAIN 3: INVENTORY & FULFILLMENT NETWORK
-- ============================================================================

CREATE TABLE warehouses (
    warehouse_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    code VARCHAR(20) NOT NULL,
    name VARCHAR(120) NOT NULL,
    city VARCHAR(100) NOT NULL,
    country_code CHAR(2) NOT NULL,
    region VARCHAR(30) NOT NULL,
    max_capacity_units INT UNSIGNED NOT NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    PRIMARY KEY (warehouse_id),
    UNIQUE KEY uq_warehouses_code (code),
    KEY idx_warehouses_region (region),
    CONSTRAINT chk_warehouses_capacity CHECK (max_capacity_units > 0),
    CONSTRAINT chk_warehouses_region CHECK (region IN ('NA', 'EMEA', 'APAC', 'LATAM'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE inventory_levels (
    inventory_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    warehouse_id BIGINT UNSIGNED NOT NULL,
    variant_id BIGINT UNSIGNED NOT NULL,
    quantity_on_hand INT NOT NULL DEFAULT 0,
    quantity_reserved INT NOT NULL DEFAULT 0,
    reorder_point INT NOT NULL DEFAULT 10,
    reorder_quantity INT NOT NULL DEFAULT 50,
    last_restocked_at DATETIME NULL,
    updated_at DATETIME NOT NULL,
    PRIMARY KEY (inventory_id),
    UNIQUE KEY uq_inventory_warehouse_variant (warehouse_id, variant_id),
    KEY idx_inventory_variant (variant_id),
    CONSTRAINT fk_inventory_warehouse
        FOREIGN KEY (warehouse_id) REFERENCES warehouses (warehouse_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_inventory_variant
        FOREIGN KEY (variant_id) REFERENCES product_variants (variant_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT chk_inventory_qty
        CHECK (quantity_on_hand >= 0 AND quantity_reserved >= 0 AND quantity_reserved <= quantity_on_hand),
    CONSTRAINT chk_inventory_reorder
        CHECK (reorder_point >= 0 AND reorder_quantity > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================================================
-- DOMAIN 4: PRICING & PROMOTIONS
-- ============================================================================

CREATE TABLE promotions (
    promotion_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    code VARCHAR(40) NOT NULL,
    name VARCHAR(150) NOT NULL,
    discount_type VARCHAR(20) NOT NULL,
    discount_value DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    min_order_subtotal DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    applies_to_category_id BIGINT UNSIGNED NULL,
    usage_limit INT UNSIGNED NULL,
    times_used INT UNSIGNED NOT NULL DEFAULT 0,
    starts_at DATETIME NOT NULL,
    ends_at DATETIME NOT NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    PRIMARY KEY (promotion_id),
    UNIQUE KEY uq_promotions_code (code),
    KEY idx_promotions_category (applies_to_category_id),
    KEY idx_promotions_dates (starts_at, ends_at),
    CONSTRAINT fk_promotions_category
        FOREIGN KEY (applies_to_category_id) REFERENCES categories (category_id)
        ON UPDATE CASCADE ON DELETE SET NULL,
    CONSTRAINT chk_promotions_type
        CHECK (discount_type IN ('PERCENTAGE', 'FIXED_AMOUNT', 'FREE_SHIPPING')),
    CONSTRAINT chk_promotions_values
        CHECK (discount_value >= 0 AND min_order_subtotal >= 0),
    CONSTRAINT chk_promotions_window
        CHECK (ends_at > starts_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================================================
-- DOMAIN 5: ORDERS, PAYMENTS & LOGISTICS
-- ============================================================================

CREATE TABLE orders (
    order_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_number VARCHAR(30) NOT NULL,
    customer_id BIGINT UNSIGNED NOT NULL,
    shipping_address_id BIGINT UNSIGNED NOT NULL,
    billing_address_id BIGINT UNSIGNED NOT NULL,
    promotion_id BIGINT UNSIGNED NULL,
    order_status VARCHAR(25) NOT NULL,
    sales_channel VARCHAR(20) NOT NULL DEFAULT 'WEB',
    currency_code CHAR(3) NOT NULL DEFAULT 'USD',
    subtotal_amount DECIMAL(12, 2) NOT NULL,
    discount_amount DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    shipping_amount DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    tax_amount DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    total_amount DECIMAL(12, 2) NOT NULL,
    placed_at DATETIME NOT NULL,
    cancelled_at DATETIME NULL,
    PRIMARY KEY (order_id),
    UNIQUE KEY uq_orders_order_number (order_number),
    KEY idx_orders_customer (customer_id),
    KEY idx_orders_shipping_addr (shipping_address_id),
    KEY idx_orders_billing_addr (billing_address_id),
    KEY idx_orders_promotion (promotion_id),
    KEY idx_orders_status_placed (order_status, placed_at),
    KEY idx_orders_placed_at (placed_at),
    CONSTRAINT fk_orders_customer
        FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_orders_shipping_address
        FOREIGN KEY (shipping_address_id) REFERENCES addresses (address_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_orders_billing_address
        FOREIGN KEY (billing_address_id) REFERENCES addresses (address_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_orders_promotion
        FOREIGN KEY (promotion_id) REFERENCES promotions (promotion_id)
        ON UPDATE CASCADE ON DELETE SET NULL,
    CONSTRAINT chk_orders_status
        CHECK (order_status IN ('PENDING', 'PAID', 'FULFILLING', 'SHIPPED', 'DELIVERED', 'CANCELLED', 'REFUNDED')),
    CONSTRAINT chk_orders_channel
        CHECK (sales_channel IN ('WEB', 'MOBILE_APP', 'MARKETPLACE', 'B2B_PORTAL')),
    CONSTRAINT chk_orders_amounts
        CHECK (subtotal_amount >= 0 AND discount_amount >= 0 AND shipping_amount >= 0 AND tax_amount >= 0 AND total_amount >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE order_items (
    order_item_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id BIGINT UNSIGNED NOT NULL,
    variant_id BIGINT UNSIGNED NOT NULL,
    fulfilled_warehouse_id BIGINT UNSIGNED NULL,
    quantity INT UNSIGNED NOT NULL,
    unit_list_price DECIMAL(12, 2) NOT NULL,
    unit_cost_snapshot DECIMAL(12, 2) NOT NULL,
    line_discount_amount DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    line_tax_amount DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    line_total_amount DECIMAL(12, 2) NOT NULL,
    item_status VARCHAR(25) NOT NULL,
    PRIMARY KEY (order_item_id),
    KEY idx_order_items_order (order_id),
    KEY idx_order_items_variant (variant_id),
    KEY idx_order_items_warehouse (fulfilled_warehouse_id),
    CONSTRAINT fk_order_items_order
        FOREIGN KEY (order_id) REFERENCES orders (order_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_order_items_variant
        FOREIGN KEY (variant_id) REFERENCES product_variants (variant_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_order_items_warehouse
        FOREIGN KEY (fulfilled_warehouse_id) REFERENCES warehouses (warehouse_id)
        ON UPDATE CASCADE ON DELETE SET NULL,
    CONSTRAINT chk_order_items_qty CHECK (quantity > 0),
    CONSTRAINT chk_order_items_amounts
        CHECK (unit_list_price >= 0 AND unit_cost_snapshot >= 0 AND line_discount_amount >= 0 AND line_tax_amount >= 0 AND line_total_amount >= 0),
    CONSTRAINT chk_order_items_status
        CHECK (item_status IN ('ALLOCATED', 'SHIPPED', 'DELIVERED', 'CANCELLED', 'RETURNED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE payments (
    payment_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id BIGINT UNSIGNED NOT NULL,
    payment_method VARCHAR(25) NOT NULL,
    provider VARCHAR(40) NOT NULL,
    transaction_type VARCHAR(20) NOT NULL DEFAULT 'CAPTURE',
    payment_status VARCHAR(20) NOT NULL,
    amount DECIMAL(12, 2) NOT NULL,
    provider_tx_ref VARCHAR(80) NOT NULL,
    failure_reason VARCHAR(80) NULL,
    processed_at DATETIME NOT NULL,
    PRIMARY KEY (payment_id),
    UNIQUE KEY uq_payments_tx_ref (provider_tx_ref),
    KEY idx_payments_order (order_id),
    KEY idx_payments_status_type (payment_status, transaction_type),
    CONSTRAINT fk_payments_order
        FOREIGN KEY (order_id) REFERENCES orders (order_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT chk_payments_method
        CHECK (payment_method IN ('CREDIT_CARD', 'DEBIT_CARD', 'WALLET', 'BNPL', 'BANK_TRANSFER', 'UPI')),
    CONSTRAINT chk_payments_tx_type
        CHECK (transaction_type IN ('CAPTURE', 'REFUND')),
    CONSTRAINT chk_payments_status
        CHECK (payment_status IN ('SUCCEEDED', 'FAILED', 'PENDING')),
    CONSTRAINT chk_payments_amount CHECK (amount > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE shipments (
    shipment_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id BIGINT UNSIGNED NOT NULL,
    warehouse_id BIGINT UNSIGNED NOT NULL,
    carrier VARCHAR(40) NOT NULL,
    service_level VARCHAR(25) NOT NULL,
    tracking_number VARCHAR(60) NOT NULL,
    shipment_status VARCHAR(25) NOT NULL,
    shipping_cost_actual DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    shipped_at DATETIME NULL,
    estimated_delivery_at DATETIME NOT NULL,
    delivered_at DATETIME NULL,
    PRIMARY KEY (shipment_id),
    UNIQUE KEY uq_shipments_tracking (tracking_number),
    KEY idx_shipments_order (order_id),
    KEY idx_shipments_warehouse (warehouse_id),
    KEY idx_shipments_status (shipment_status),
    CONSTRAINT fk_shipments_order
        FOREIGN KEY (order_id) REFERENCES orders (order_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_shipments_warehouse
        FOREIGN KEY (warehouse_id) REFERENCES warehouses (warehouse_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_shipments_service
        CHECK (service_level IN ('STANDARD', 'EXPRESS', 'NEXT_DAY', 'FREIGHT')),
    CONSTRAINT chk_shipments_status
        CHECK (shipment_status IN ('LABEL_CREATED', 'IN_TRANSIT', 'OUT_FOR_DELIVERY', 'DELIVERED', 'DELAYED', 'LOST')),
    CONSTRAINT chk_shipments_cost CHECK (shipping_cost_actual >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE returns (
    return_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    rma_number VARCHAR(30) NOT NULL,
    order_id BIGINT UNSIGNED NOT NULL,
    order_item_id BIGINT UNSIGNED NOT NULL,
    customer_id BIGINT UNSIGNED NOT NULL,
    quantity_returned INT UNSIGNED NOT NULL,
    reason_code VARCHAR(35) NOT NULL,
    inspection_condition VARCHAR(25) NULL,
    return_status VARCHAR(25) NOT NULL,
    refund_amount DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    requested_at DATETIME NOT NULL,
    resolved_at DATETIME NULL,
    PRIMARY KEY (return_id),
    UNIQUE KEY uq_returns_rma (rma_number),
    KEY idx_returns_order (order_id),
    KEY idx_returns_order_item (order_item_id),
    KEY idx_returns_customer (customer_id),
    KEY idx_returns_reason_status (reason_code, return_status),
    CONSTRAINT fk_returns_order
        FOREIGN KEY (order_id) REFERENCES orders (order_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_returns_order_item
        FOREIGN KEY (order_item_id) REFERENCES order_items (order_item_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_returns_customer
        FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_returns_qty CHECK (quantity_returned > 0),
    CONSTRAINT chk_returns_reason
        CHECK (reason_code IN ('DEFECTIVE', 'WRONG_SIZE', 'NOT_AS_DESCRIBED', 'DAMAGED_IN_TRANSIT', 'CHANGED_MIND')),
    CONSTRAINT chk_returns_condition
        CHECK (inspection_condition IS NULL OR inspection_condition IN ('UNOPENED', 'RESELLABLE', 'DAMAGED', 'SCRAP')),
    CONSTRAINT chk_returns_status
        CHECK (return_status IN ('REQUESTED', 'APPROVED', 'RECEIVED', 'REFUNDED', 'REJECTED')),
    CONSTRAINT chk_returns_refund CHECK (refund_amount >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================================================
-- DOMAIN 6: REVIEWS & CUSTOMER SUPPORT
-- ============================================================================

CREATE TABLE product_reviews (
    review_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    product_id BIGINT UNSIGNED NOT NULL,
    customer_id BIGINT UNSIGNED NOT NULL,
    order_item_id BIGINT UNSIGNED NULL,
    rating SMALLINT UNSIGNED NOT NULL,
    sentiment_label VARCHAR(15) NOT NULL,
    title VARCHAR(150) NOT NULL,
    review_body TEXT NULL,
    helpful_votes INT UNSIGNED NOT NULL DEFAULT 0,
    moderation_status VARCHAR(20) NOT NULL DEFAULT 'PUBLISHED',
    created_at DATETIME NOT NULL,
    PRIMARY KEY (review_id),
    KEY idx_reviews_product (product_id),
    KEY idx_reviews_customer (customer_id),
    KEY idx_reviews_order_item (order_item_id),
    KEY idx_reviews_rating_sentiment (rating, sentiment_label),
    CONSTRAINT fk_reviews_product
        FOREIGN KEY (product_id) REFERENCES products (product_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_reviews_customer
        FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_reviews_order_item
        FOREIGN KEY (order_item_id) REFERENCES order_items (order_item_id)
        ON UPDATE CASCADE ON DELETE SET NULL,
    CONSTRAINT chk_reviews_rating CHECK (rating BETWEEN 1 AND 5),
    CONSTRAINT chk_reviews_sentiment CHECK (sentiment_label IN ('POSITIVE', 'NEUTRAL', 'NEGATIVE')),
    CONSTRAINT chk_reviews_moderation CHECK (moderation_status IN ('PUBLISHED', 'FLAGGED', 'HIDDEN'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE support_tickets (
    ticket_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    ticket_number VARCHAR(30) NOT NULL,
    customer_id BIGINT UNSIGNED NOT NULL,
    order_id BIGINT UNSIGNED NULL,
    return_id BIGINT UNSIGNED NULL,
    issue_category VARCHAR(35) NOT NULL,
    priority VARCHAR(15) NOT NULL DEFAULT 'MEDIUM',
    ticket_status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
    subject VARCHAR(200) NOT NULL,
    csat_score SMALLINT UNSIGNED NULL,
    opened_at DATETIME NOT NULL,
    resolved_at DATETIME NULL,
    PRIMARY KEY (ticket_id),
    UNIQUE KEY uq_tickets_number (ticket_number),
    KEY idx_tickets_customer (customer_id),
    KEY idx_tickets_order (order_id),
    KEY idx_tickets_return (return_id),
    KEY idx_tickets_category_status (issue_category, ticket_status),
    CONSTRAINT fk_tickets_customer
        FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_tickets_order
        FOREIGN KEY (order_id) REFERENCES orders (order_id)
        ON UPDATE CASCADE ON DELETE SET NULL,
    CONSTRAINT fk_tickets_return
        FOREIGN KEY (return_id) REFERENCES returns (return_id)
        ON UPDATE CASCADE ON DELETE SET NULL,
    CONSTRAINT chk_tickets_category
        CHECK (issue_category IN ('LATE_DELIVERY', 'PAYMENT_ISSUE', 'RETURN_REFUND', 'PRODUCT_DEFECT', 'ACCOUNT_ACCESS')),
    CONSTRAINT chk_tickets_priority
        CHECK (priority IN ('LOW', 'MEDIUM', 'HIGH', 'URGENT')),
    CONSTRAINT chk_tickets_status
        CHECK (ticket_status IN ('OPEN', 'IN_PROGRESS', 'WAITING_CUSTOMER', 'RESOLVED', 'CLOSED')),
    CONSTRAINT chk_tickets_csat
        CHECK (csat_score IS NULL OR (csat_score BETWEEN 1 AND 5))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ontology_action_log (
    log_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    action_name VARCHAR(60) NOT NULL,
    target_object VARCHAR(40) NOT NULL,
    target_identifier VARCHAR(80) NOT NULL,
    parameters_json TEXT NOT NULL,
    outcome VARCHAR(30) NOT NULL,
    evidence_json TEXT NOT NULL,
    executed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (log_id),
    KEY idx_action_log_executed (executed_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
