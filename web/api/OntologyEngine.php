<?php
declare(strict_types=1);

if (basename((string)($_SERVER['SCRIPT_FILENAME'] ?? '')) === basename(__FILE__)) {
    http_response_code(403);
    exit('Forbidden');
}

/**
 * Palantir Foundry-style Semantic & Action Ontology Engine in pure PHP 8 (PDO).
 * Zero external library dependencies — runs locally or directly on Hostinger shared hosting.
 */
final class OntologyEngine
{
    private array $spec;
    private array $objectTypes;
    private array $linkTypes;
    private array $derivedConcepts;
    private array $metrics;
    private array $actionTypes;
    private array $adjacency = [];
    private PDO $pdo;

    public function __construct(PDO $pdo, ?string $ontologyJsonPath = null)
    {
        $this->pdo = $pdo;
        $path = $ontologyJsonPath ?? (dirname(__DIR__) . '/ontology.json');
        $raw = file_get_contents($path);
        if ($raw === false) {
            throw new RuntimeException('Unable to read ontology.json');
        }
        $this->spec = json_decode($raw, true, 512, JSON_THROW_ON_ERROR);
        $this->objectTypes = $this->spec['object_types'] ?? [];
        $this->linkTypes = $this->spec['link_types'] ?? [];
        $this->derivedConcepts = $this->spec['derived_concepts'] ?? [];
        $this->metrics = $this->spec['metrics'] ?? [];
        $this->actionTypes = $this->spec['action_types'] ?? [];
        $this->buildAdjacencyGraph();
    }

    public function getFullSpec(): array
    {
        return $this->spec;
    }

    private function buildAdjacencyGraph(): void
    {
        $groupingEdges = [
            'categorizes_product' => true,
            'owns_product'        => true,
            'scopes_promotion'    => true,
            'discounts_order'     => true,
            'classifies_customer' => true,
            'parent_of_category'  => true,
        ];

        foreach ($this->linkTypes as $link) {
            $src = $link['source'];
            $tgt = $link['target'];
            $weight = isset($groupingEdges[$link['name']]) ? 4 : 1;

            $this->adjacency[$src][] = [
                'edge_name' => $link['name'],
                'raw_link'  => $link['name'],
                'from_obj'  => $src,
                'to_obj'    => $tgt,
                'from_col'  => $link['source_col'],
                'to_col'    => $link['target_col'],
                'weight'    => $weight,
            ];

            if ($src !== $tgt) {
                $this->adjacency[$tgt][] = [
                    'edge_name' => $link['inverse_name'],
                    'raw_link'  => $link['name'],
                    'from_obj'  => $tgt,
                    'to_obj'    => $src,
                    'from_col'  => $link['target_col'],
                    'to_col'    => $link['source_col'],
                    'weight'    => $weight,
                ];
            }
        }
    }

    /**
     * Weighted Dijkstra shortest causal semantic path between two Object Types.
     */
    public function findOntologyPath(string $sourceType, string $targetType): array
    {
        if (!isset($this->objectTypes[$sourceType])) {
            throw new InvalidArgumentException("Unknown source object_type '{$sourceType}'.");
        }
        if (!isset($this->objectTypes[$targetType])) {
            throw new InvalidArgumentException("Unknown target object_type '{$targetType}'.");
        }
        if ($sourceType === $targetType) {
            return [];
        }

        $bestCost = [$sourceType => 0];
        $queue = [[0, $sourceType, []]];

        while (!empty($queue)) {
            // Pop lowest-cost entry
            $minIdx = 0;
            foreach ($queue as $idx => $item) {
                if ($item[0] < $queue[$minIdx][0]) {
                    $minIdx = $idx;
                }
            }
            [$cost, $curr, $path] = $queue[$minIdx];
            array_splice($queue, $minIdx, 1);

            if ($curr === $targetType) {
                return $path;
            }
            if ($cost > ($bestCost[$curr] ?? PHP_INT_MAX)) {
                continue;
            }

            foreach ($this->adjacency[$curr] ?? [] as $edge) {
                $nxt = $edge['to_obj'];
                $ncost = $cost + (int)$edge['weight'];
                if ($ncost < ($bestCost[$nxt] ?? PHP_INT_MAX)) {
                    $bestCost[$nxt] = $ncost;
                    $newPath = $path;
                    $newPath[] = $edge;
                    $queue[] = [$ncost, $nxt, $newPath];
                }
            }
        }
        throw new RuntimeException("No semantic link path connects {$sourceType} to {$targetType}.");
    }

    /**
     * Tool 1: describe_ontology
     */
    public function describeOntology(): array
    {
        $objs = [];
        foreach ($this->objectTypes as $name => $cfg) {
            $objs[$name] = [
                'table'        => $cfg['table'],
                'primary_key'  => $cfg['primary_key'],
                'business_key' => $cfg['business_key'] ?? null,
                'domain'       => $cfg['domain'],
                'description'  => $cfg['description'],
            ];
        }
        return [
            'domain'           => $this->spec['domain'],
            'object_types'     => $objs,
            'derived_concepts' => $this->derivedConcepts,
            'metrics'          => $this->metrics,
            'action_types'     => $this->actionTypes,
            'nodes_visited'    => [],
        ];
    }

    /**
     * Tool 2: count_or_list_objects
     * Safely counts, groups, or lists instances of any Object Type using column whitelisting.
     */
    public function countOrListObjects(
        string $objectType,
        ?string $groupByColumn = null,
        ?string $statusFilter = null,
        int $limit = 12
    ): array {
        if (!isset($this->objectTypes[$objectType])) {
            throw new InvalidArgumentException(
                "Unknown object_type '{$objectType}'. Valid: " . implode(', ', array_keys($this->objectTypes))
            );
        }
        $cfg = $this->objectTypes[$objectType];
        $tbl = $cfg['table'];
        $pk  = $cfg['primary_key'];
        $limit = max(1, min($limit, 50));

        // Fetch valid column names from information_schema to prevent any SQL injection
        $colStmt = $this->pdo->prepare(
            'SELECT column_name FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = ?'
        );
        $colStmt->execute([$tbl]);
        $validCols = array_map(
            static fn(array $r): string => (string)($r['column_name'] ?? $r['COLUMN_NAME']),
            $colStmt->fetchAll()
        );

        $where = [];
        $params = [];
        if ($statusFilter !== null && $statusFilter !== '' && !empty($cfg['status_column'])) {
            $stCol = $cfg['status_column'];
            if (in_array($stCol, $validCols, true)) {
                $where[] = "{$stCol} = ?";
                $params[] = $statusFilter;
            }
        }
        $whereSql = $where ? ('WHERE ' . implode(' AND ', $where)) : '';

        // Total count
        $cntSql = "SELECT COUNT(*) AS total_count FROM {$tbl} {$whereSql}";
        $st = $this->pdo->prepare($cntSql);
        $st->execute($params);
        $totalCount = (int)$st->fetchColumn();

        $breakdown = null;
        $compiledSql = $cntSql;
        if ($groupByColumn !== null && $groupByColumn !== '') {
            if (!in_array($groupByColumn, $validCols, true)) {
                throw new InvalidArgumentException(
                    "Invalid group_by_column '{$groupByColumn}' on {$objectType}. Valid columns: " . implode(', ', $validCols)
                );
            }
            $grpSql = "SELECT {$groupByColumn} AS group_value, COUNT(*) AS count FROM {$tbl} {$whereSql} GROUP BY {$groupByColumn} ORDER BY count DESC LIMIT {$limit}";
            $gst = $this->pdo->prepare($grpSql);
            $gst->execute($params);
            $breakdown = $gst->fetchAll();
            $compiledSql = $grpSql;
        }

        // Sample rows
        $sampleSql = "SELECT * FROM {$tbl} {$whereSql} ORDER BY {$pk} ASC LIMIT " . min($limit, 10);
        $sst = $this->pdo->prepare($sampleSql);
        $sst->execute($params);
        $samples = $sst->fetchAll();

        return [
            'object_type'   => $objectType,
            'table'         => $tbl,
            'total_count'   => $totalCount,
            'grouped_by'    => $groupByColumn,
            'breakdown'     => $breakdown,
            'sample_rows'   => $samples,
            'nodes_visited' => [$objectType],
            'compiled_sql'  => $compiledSql,
        ];
    }

    /**
     * Tool 3: get_object
     */
    public function getObject(string $objectType, string|int $identifier): array
    {
        if (!isset($this->objectTypes[$objectType])) {
            throw new InvalidArgumentException("Unknown object_type '{$objectType}'.");
        }
        $cfg = $this->objectTypes[$objectType];
        $tbl = $cfg['table'];
        $pk  = $cfg['primary_key'];
        $bkey = $cfg['business_key'] ?? null;

        $row = null;
        $compiledSql = '';
        if (ctype_digit((string)$identifier)) {
            $compiledSql = "SELECT * FROM {$tbl} WHERE {$pk} = ? LIMIT 1";
            $st = $this->pdo->prepare($compiledSql);
            $st->execute([(int)$identifier]);
            $row = $st->fetch() ?: null;
        }
        if ($row === null && $bkey) {
            $compiledSql = "SELECT * FROM {$tbl} WHERE {$bkey} = ? LIMIT 1";
            $st = $this->pdo->prepare($compiledSql);
            $st->execute([(string)$identifier]);
            $row = $st->fetch() ?: null;
        }
        if ($row === null) {
            return [
                'found'         => false,
                'object_type'   => $objectType,
                'identifier'    => $identifier,
                'nodes_visited' => [$objectType],
            ];
        }

        $pkVal = $row[$pk];
        $neighborCounts = [];
        $visited = [$objectType];
        foreach ($this->adjacency[$objectType] ?? [] as $edge) {
            $targetCfg = $this->objectTypes[$edge['to_obj']];
            $targetTbl = $targetCfg['table'];
            if ($edge['from_col'] === $pk) {
                $cst = $this->pdo->prepare("SELECT COUNT(*) FROM {$targetTbl} WHERE {$edge['to_col']} = ?");
                $cst->execute([$pkVal]);
                $cnt = (int)$cst->fetchColumn();
            } else {
                $fkVal = $row[$edge['from_col']] ?? null;
                if ($fkVal === null) {
                    $cnt = 0;
                } else {
                    $cst = $this->pdo->prepare("SELECT COUNT(*) FROM {$targetTbl} WHERE {$edge['to_col']} = ?");
                    $cst->execute([$fkVal]);
                    $cnt = (int)$cst->fetchColumn();
                }
            }
            $neighborCounts["{$edge['edge_name']} -> {$edge['to_obj']}"] = $cnt;
            if ($cnt > 0) {
                $visited[] = $edge['to_obj'];
            }
        }

        return [
            'found'                => true,
            'object_type'          => $objectType,
            'properties'           => $row,
            'linked_object_counts' => $neighborCounts,
            'nodes_visited'        => array_values(array_unique($visited)),
            'compiled_sql'         => $compiledSql,
        ];
    }

    /**
     * Tool 4: traverse_links (Multi-Hop Causal Graph Traversal -> Compiled SQL)
     */
    public function traverseLinks(
        string $sourceType,
        string|int $identifier,
        string $targetType,
        ?string $targetStatusFilter = null,
        int $limit = 12
    ): array {
        $limit = max(1, min($limit, 50));
        $path = $this->findOntologyPath($sourceType, $targetType);
        if (empty($path)) {
            throw new InvalidArgumentException('source_type and target_type must be distinct.');
        }

        $srcCfg = $this->objectTypes[$sourceType];
        $tgtCfg = $this->objectTypes[$targetType];

        $joins = [];
        $nodesVisited = [$sourceType];
        $edgesVisited = [];
        foreach ($path as $idx => $edge) {
            $nextCfg = $this->objectTypes[$edge['to_obj']];
            $prevAlias = "t{$idx}";
            $nextAlias = 't' . ($idx + 1);
            $joins[] = "JOIN {$nextCfg['table']} {$nextAlias} ON {$nextAlias}.{$edge['to_col']} = {$prevAlias}.{$edge['from_col']}";
            $nodesVisited[] = $edge['to_obj'];
            $edgesVisited[] = $edge['raw_link'];
        }

        $lastAlias = 't' . count($path);
        $where = [];
        $params = [];

        if (ctype_digit((string)$identifier)) {
            $where[] = "t0.{$srcCfg['primary_key']} = ?";
            $params[] = (int)$identifier;
        } elseif (!empty($srcCfg['business_key'])) {
            $where[] = "t0.{$srcCfg['business_key']} = ?";
            $params[] = (string)$identifier;
        } else {
            throw new InvalidArgumentException("{$sourceType} requires numeric primary key.");
        }

        if ($targetStatusFilter !== null && $targetStatusFilter !== '' && !empty($tgtCfg['status_column'])) {
            $where[] = "{$lastAlias}.{$tgtCfg['status_column']} = ?";
            $params[] = $targetStatusFilter;
        }

        $whereSql = implode(' AND ', $where);
        $joinSql  = implode("\n", $joins);
        $tgtPk    = $tgtCfg['primary_key'];

        $countSql = "SELECT COUNT(DISTINCT {$lastAlias}.{$tgtPk}) FROM {$srcCfg['table']} t0\n{$joinSql}\nWHERE {$whereSql}";
        $cst = $this->pdo->prepare($countSql);
        $cst->execute($params);
        $totalMatches = (int)$cst->fetchColumn();

        $rowsSql = "SELECT DISTINCT {$lastAlias}.* FROM {$srcCfg['table']} t0\n{$joinSql}\nWHERE {$whereSql}\nORDER BY {$lastAlias}.{$tgtPk} DESC\nLIMIT {$limit}";
        $rst = $this->pdo->prepare($rowsSql);
        $rst->execute($params);
        $rows = $rst->fetchAll();

        $hopPath = array_map(
            static fn(array $e): string => "{$e['from_obj']} --({$e['edge_name']})--> {$e['to_obj']}",
            $path
        );

        return [
            'source'                 => ['object_type' => $sourceType, 'identifier' => $identifier],
            'target_type'            => $targetType,
            'semantic_hop_path'      => $hopPath,
            'hop_count'              => count($path),
            'total_matching_objects' => $totalMatches,
            'returned_sample_count'  => count($rows),
            'objects'                => $rows,
            'nodes_visited'          => array_values(array_unique($nodesVisited)),
            'edges_visited'          => $edgesVisited,
            'compiled_sql'           => $rowsSql,
        ];
    }

    /**
     * Tool 5: query_concept
     */
    public function queryConcept(string $conceptName, int $limit = 12): array
    {
        if (!isset($this->derivedConcepts[$conceptName])) {
            throw new InvalidArgumentException("Unknown concept '{$conceptName}'.");
        }
        $limit = max(1, min($limit, 50));
        $meta = $this->derivedConcepts[$conceptName];

        $configs = [
            'DefectiveRiskSupplier' => [
                'nodes' => ['Supplier', 'Product', 'SKUVariant', 'OrderItem', 'ReturnRMA'],
                'edges' => ['supplies_product', 'has_variant', 'purchased_in_line', 'returned_as_rma'],
                'sql'   => "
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
                    LIMIT {$limit}
                ",
            ],
            'SLABottleneckRoute' => [
                'nodes' => ['Warehouse', 'Shipment', 'Order'],
                'edges' => ['dispatches_shipment', 'shipped_via'],
                'sql'   => "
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
                    LIMIT {$limit}
                ",
            ],
            'AtRiskVIPCustomer' => [
                'nodes' => ['CustomerSegment', 'Customer', 'SupportTicket', 'Order'],
                'edges' => ['classifies_customer', 'opens_ticket', 'places_order'],
                'sql'   => "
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
                    LIMIT {$limit}
                ",
            ],
            'LowStockVariant' => [
                'nodes' => ['Warehouse', 'InventoryLevel', 'SKUVariant', 'Product'],
                'edges' => ['stocks_inventory', 'variant_inventory', 'has_variant'],
                'sql'   => "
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
                    LIMIT {$limit}
                ",
            ],
            'NegativeSentimentProduct' => [
                'nodes' => ['Supplier', 'Product', 'ProductReview'],
                'edges' => ['supplies_product', 'product_has_review'],
                'sql'   => "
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
                    LIMIT {$limit}
                ",
            ],
        ];

        $entry = $configs[$conceptName];
        $rows = $this->pdo->query($entry['sql'])->fetchAll();

        return [
            'concept'       => $conceptName,
            'base_object'   => $meta['base_object'],
            'formal_axiom'  => trim((string)$meta['axiom']),
            'matched_count' => count($rows),
            'instances'     => $rows,
            'nodes_visited' => $entry['nodes'],
            'edges_visited' => $entry['edges'],
            'compiled_sql'  => trim($entry['sql']),
        ];
    }

    /**
     * Tool 6: compute_metric
     */
    public function computeMetric(string $metricName, ?string $groupBy = null, int $limit = 12): array
    {
        if (!isset($this->metrics[$metricName])) {
            throw new InvalidArgumentException("Unknown metric '{$metricName}'.");
        }
        $meta = $this->metrics[$metricName];
        if ($groupBy !== null && $groupBy !== '' && !in_array($groupBy, $meta['allowed_dimensions'], true)) {
            throw new InvalidArgumentException(
                "Dimension '{$groupBy}' not valid for {$metricName}. Allowed: " . implode(', ', $meta['allowed_dimensions'])
            );
        }
        $limit = max(1, min($limit, 30));
        $groupBy = ($groupBy === '') ? null : $groupBy;

        $nodes = ['Order'];
        if ($metricName === 'gross_merchandise_value') {
            $dimMap = [
                ''              => ["'ALL'", '', ['Order']],
                'segment'       => ['cs.code', 'JOIN customers c ON c.customer_id = o.customer_id JOIN customer_segments cs ON cs.segment_id = c.segment_id', ['Order', 'Customer', 'CustomerSegment']],
                'sales_channel' => ['o.sales_channel', '', ['Order']],
                'region'        => ['a.region', 'JOIN addresses a ON a.address_id = o.shipping_address_id', ['Order', 'Address']],
                'month'         => ["DATE_FORMAT(o.placed_at, '%Y-%m')", '', ['Order']],
                'order_status'  => ['o.order_status', '', ['Order']],
            ];
            [$dimExpr, $joins, $nodes] = $dimMap[$groupBy ?? ''];
            $sql = "
                SELECT {$dimExpr} AS dimension_value,
                       COUNT(*) AS orders_count,
                       ROUND(SUM(o.subtotal_amount), 2) AS metric_value
                FROM orders o
                {$joins}
                WHERE o.order_status != 'CANCELLED'
                GROUP BY dimension_value
                ORDER BY metric_value DESC
                LIMIT {$limit}
            ";
        } elseif ($metricName === 'net_revenue') {
            $dimMap = [
                ''              => ["'ALL'", '', ['Order', 'ReturnRMA']],
                'segment'       => ['cs.code', 'JOIN customers c ON c.customer_id = o.customer_id JOIN customer_segments cs ON cs.segment_id = c.segment_id', ['Order', 'ReturnRMA', 'Customer', 'CustomerSegment']],
                'sales_channel' => ['o.sales_channel', '', ['Order', 'ReturnRMA']],
                'region'        => ['a.region', 'JOIN addresses a ON a.address_id = o.shipping_address_id', ['Order', 'ReturnRMA', 'Address']],
                'month'         => ["DATE_FORMAT(o.placed_at, '%Y-%m')", '', ['Order', 'ReturnRMA']],
            ];
            [$dimExpr, $joins, $nodes] = $dimMap[$groupBy ?? ''];
            $sql = "
                SELECT {$dimExpr} AS dimension_value,
                       COUNT(DISTINCT o.order_id) AS orders_count,
                       ROUND(SUM(o.subtotal_amount - o.discount_amount) - COALESCE(SUM(r_agg.refunded_amt), 0), 2) AS metric_value
                FROM orders o
                {$joins}
                LEFT JOIN (
                    SELECT order_id, SUM(refund_amount) AS refunded_amt
                    FROM returns
                    WHERE return_status = 'REFUNDED'
                    GROUP BY order_id
                ) r_agg ON r_agg.order_id = o.order_id
                WHERE o.order_status != 'CANCELLED'
                GROUP BY dimension_value
                ORDER BY metric_value DESC
                LIMIT {$limit}
            ";
        } elseif ($metricName === 'contribution_margin') {
            $dimMap = [
                ''          => ["'ALL'", '', ['OrderItem']],
                'category'  => ['cat.name', 'JOIN product_variants pv ON pv.variant_id = oi.variant_id JOIN products p ON p.product_id = pv.product_id JOIN categories cat ON cat.category_id = p.category_id', ['OrderItem', 'SKUVariant', 'Product', 'Category']],
                'brand'     => ['b.name', 'JOIN product_variants pv ON pv.variant_id = oi.variant_id JOIN products p ON p.product_id = pv.product_id JOIN brands b ON b.brand_id = p.brand_id', ['OrderItem', 'SKUVariant', 'Product', 'Brand']],
                'supplier'  => ["CONCAT(s.code, ' - ', s.name)", 'JOIN product_variants pv ON pv.variant_id = oi.variant_id JOIN products p ON p.product_id = pv.product_id JOIN suppliers s ON s.supplier_id = p.primary_supplier_id', ['OrderItem', 'SKUVariant', 'Product', 'Supplier']],
                'warehouse' => ['w.code', 'JOIN warehouses w ON w.warehouse_id = oi.fulfilled_warehouse_id', ['OrderItem', 'Warehouse']],
            ];
            [$dimExpr, $joins, $nodes] = $dimMap[$groupBy ?? ''];
            $sql = "
                SELECT {$dimExpr} AS dimension_value,
                       SUM(oi.quantity) AS units_sold,
                       ROUND(SUM((oi.unit_list_price - oi.unit_cost_snapshot) * oi.quantity - oi.line_discount_amount), 2) AS metric_value
                FROM order_items oi
                {$joins}
                WHERE oi.item_status IN ('DELIVERED', 'SHIPPED')
                GROUP BY dimension_value
                ORDER BY metric_value DESC
                LIMIT {$limit}
            ";
        } elseif ($metricName === 'defective_return_rate_pct') {
            $dimMap = [
                ''         => ["'ALL'", '', ['OrderItem', 'SKUVariant', 'Product', 'ReturnRMA']],
                'supplier' => ["CONCAT(s.code, ' (', s.name, ')')", 'JOIN suppliers s ON s.supplier_id = p.primary_supplier_id', ['Supplier', 'Product', 'SKUVariant', 'OrderItem', 'ReturnRMA']],
                'category' => ['cat.name', 'JOIN categories cat ON cat.category_id = p.category_id', ['Category', 'Product', 'SKUVariant', 'OrderItem', 'ReturnRMA']],
                'brand'    => ['b.name', 'JOIN brands b ON b.brand_id = p.brand_id', ['Brand', 'Product', 'SKUVariant', 'OrderItem', 'ReturnRMA']],
                'product'  => ['p.name', '', ['Product', 'SKUVariant', 'OrderItem', 'ReturnRMA']],
            ];
            [$dimExpr, $extraJoin, $nodes] = $dimMap[$groupBy ?? ''];
            $sql = "
                SELECT {$dimExpr} AS dimension_value,
                       COUNT(DISTINCT oi.order_item_id) AS items_sold,
                       SUM(CASE WHEN r.reason_code = 'DEFECTIVE' THEN 1 ELSE 0 END) AS defective_returns,
                       ROUND(100.0 * SUM(CASE WHEN r.reason_code = 'DEFECTIVE' THEN 1 ELSE 0 END)
                             / COUNT(DISTINCT oi.order_item_id), 2) AS metric_value
                FROM order_items oi
                JOIN product_variants pv ON pv.variant_id = oi.variant_id
                JOIN products p ON p.product_id = pv.product_id
                {$extraJoin}
                LEFT JOIN returns r ON r.order_item_id = oi.order_item_id
                GROUP BY dimension_value
                HAVING items_sold >= 50
                ORDER BY metric_value DESC
                LIMIT {$limit}
            ";
        } else {
            // shipment_sla_breach_pct
            $dimMap = [
                ''              => ["'ALL'", '', ['Shipment']],
                'warehouse'     => ['w.code', 'JOIN warehouses w ON w.warehouse_id = sh.warehouse_id', ['Warehouse', 'Shipment']],
                'carrier'       => ['sh.carrier', '', ['Shipment']],
                'service_level' => ['sh.service_level', '', ['Shipment']],
                'region'        => ['w.region', 'JOIN warehouses w ON w.warehouse_id = sh.warehouse_id', ['Warehouse', 'Shipment']],
            ];
            [$dimExpr, $extraJoin, $nodes] = $dimMap[$groupBy ?? ''];
            $sql = "
                SELECT {$dimExpr} AS dimension_value,
                       COUNT(*) AS total_shipments,
                       SUM(CASE WHEN sh.shipment_status = 'DELAYED'
                                  OR (sh.delivered_at IS NOT NULL AND sh.delivered_at > sh.estimated_delivery_at)
                                THEN 1 ELSE 0 END) AS breached_shipments,
                       ROUND(100.0 * SUM(CASE WHEN sh.shipment_status = 'DELAYED'
                                                OR (sh.delivered_at IS NOT NULL AND sh.delivered_at > sh.estimated_delivery_at)
                                              THEN 1 ELSE 0 END) / COUNT(*), 2) AS metric_value
                FROM shipments sh
                {$extraJoin}
                GROUP BY dimension_value
                ORDER BY metric_value DESC
                LIMIT {$limit}
            ";
        }

        $rows = $this->pdo->query($sql)->fetchAll();
        return [
            'metric'        => $metricName,
            'label'         => $meta['label'],
            'unit'          => $meta['unit'],
            'formula'       => $meta['formula_doc'],
            'grouped_by'    => $groupBy ?? 'TOTAL',
            'results'       => $rows,
            'nodes_visited' => $nodes,
            'compiled_sql'  => trim($sql),
        ];
    }

    /**
     * Tool 7: execute_action (Precondition-Guarded Actions + Audit Log)
     */
    public function executeAction(string $actionName, array $parameters, bool $dryRun = true): array
    {
        if (!isset($this->actionTypes[$actionName])) {
            throw new InvalidArgumentException("Unknown action '{$actionName}'.");
        }

        $this->pdo->exec("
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
        ");

        if ($actionName === 'put_supplier_on_hold') {
            $scode  = trim((string)($parameters['supplier_code'] ?? ''));
            $reason = trim((string)($parameters['reason'] ?? 'Ontology quality threshold breach'));
            $checkSql = "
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
                WHERE s.code = ?
                GROUP BY s.supplier_id, s.code, s.name, s.status
            ";
            $st = $this->pdo->prepare($checkSql);
            $st->execute([$scode]);
            $sup = $st->fetch();
            $nodes = ['Supplier', 'Product', 'SKUVariant', 'OrderItem', 'ReturnRMA'];

            if (!$sup) {
                return [
                    'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                    'action'        => $actionName,
                    'violation'     => "Supplier '{$scode}' does not exist.",
                    'nodes_visited' => ['Supplier'],
                    'compiled_sql'  => trim($checkSql),
                ];
            }

            $rate = (float)($sup['defective_rate_pct'] ?? 0.0);
            $sold = (int)($sup['items_sold'] ?? 0);

            if ($sup['status'] !== 'ACTIVE') {
                return [
                    'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                    'action'        => $actionName,
                    'violation'     => "Supplier {$scode} status is already '{$sup['status']}' (must be ACTIVE).",
                    'evidence'      => $sup,
                    'nodes_visited' => $nodes,
                    'compiled_sql'  => trim($checkSql),
                ];
            }
            if ($sold < 100 || $rate < 10.0) {
                return [
                    'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                    'action'        => $actionName,
                    'violation'     => sprintf(
                        'Axiom violation: Supplier %s defective return rate is %.2f%% across %d items (threshold requires >= 10.0%% across >= 100 items). Healthy suppliers cannot be suspended.',
                        $scode,
                        $rate,
                        $sold
                    ),
                    'evidence'      => $sup,
                    'nodes_visited' => $nodes,
                    'compiled_sql'  => trim($checkSql),
                ];
            }

            $mutation = ['table' => 'suppliers', 'set' => ['status' => 'ON_HOLD'], 'where' => ['code' => $scode], 'reason' => $reason];
            if ($dryRun) {
                return [
                    'status'                  => 'DRY_RUN_VALIDATED',
                    'action'                  => $actionName,
                    'preconditions_satisfied' => true,
                    'evidence'                => $sup,
                    'proposed_mutation'       => $mutation,
                    'nodes_visited'           => $nodes,
                    'compiled_sql'            => trim($checkSql),
                ];
            }

            $this->pdo->beginTransaction();
            $up = $this->pdo->prepare("UPDATE suppliers SET status = 'ON_HOLD' WHERE supplier_id = ?");
            $up->execute([$sup['supplier_id']]);
            $lg = $this->pdo->prepare("INSERT INTO ontology_action_log (action_name, target_object, target_identifier, parameters_json, outcome, evidence_json) VALUES (?, 'Supplier', ?, ?, 'COMMITTED', ?)");
            $lg->execute([$actionName, $scode, json_encode($parameters), json_encode($sup)]);
            $this->pdo->commit();

            return [
                'status'        => 'COMMITTED',
                'action'        => $actionName,
                'evidence'      => $sup,
                'mutation'      => $mutation,
                'nodes_visited' => $nodes,
                'compiled_sql'  => "UPDATE suppliers SET status = 'ON_HOLD' WHERE code = '{$scode}'",
            ];
        }

        if ($actionName === 'escalate_vip_ticket') {
            $tnum = trim((string)($parameters['ticket_number'] ?? ''));
            $note = trim((string)($parameters['escalation_note'] ?? 'Escalated via Ontology VIP SLA rule'));
            $checkSql = "
                SELECT t.ticket_id, t.ticket_number, t.ticket_status, t.priority, t.issue_category,
                       c.email AS customer_email, cs.code AS loyalty_tier,
                       COALESCE(o.total_amount, 0.00) AS order_total
                FROM support_tickets t
                JOIN customers c ON c.customer_id = t.customer_id
                JOIN customer_segments cs ON cs.segment_id = c.segment_id
                LEFT JOIN orders o ON o.order_id = t.order_id
                WHERE t.ticket_number = ?
            ";
            $st = $this->pdo->prepare($checkSql);
            $st->execute([$tnum]);
            $tck = $st->fetch();
            $nodes = ['SupportTicket', 'Customer', 'CustomerSegment', 'Order'];

            if (!$tck) {
                return [
                    'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                    'action'        => $actionName,
                    'violation'     => "Ticket '{$tnum}' does not exist.",
                    'nodes_visited' => ['SupportTicket'],
                    'compiled_sql'  => trim($checkSql),
                ];
            }
            if (!in_array($tck['ticket_status'], ['OPEN', 'IN_PROGRESS', 'WAITING_CUSTOMER'], true)) {
                return [
                    'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                    'action'        => $actionName,
                    'violation'     => "Ticket {$tnum} status is '{$tck['ticket_status']}' (resolved/closed tickets cannot be escalated).",
                    'evidence'      => $tck,
                    'nodes_visited' => $nodes,
                    'compiled_sql'  => trim($checkSql),
                ];
            }
            if (!in_array($tck['loyalty_tier'], ['VIP', 'GOLD'], true) && (float)$tck['order_total'] < 500.0) {
                return [
                    'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                    'action'        => $actionName,
                    'violation'     => "Customer tier is '{$tck['loyalty_tier']}' and order total is \${$tck['order_total']} (requires VIP/GOLD or order >= \$500).",
                    'evidence'      => $tck,
                    'nodes_visited' => $nodes,
                    'compiled_sql'  => trim($checkSql),
                ];
            }

            $mutation = ['table' => 'support_tickets', 'set' => ['priority' => 'URGENT', 'ticket_status' => 'IN_PROGRESS'], 'where' => ['ticket_number' => $tnum], 'note' => $note];
            if ($dryRun) {
                return [
                    'status'                  => 'DRY_RUN_VALIDATED',
                    'action'                  => $actionName,
                    'preconditions_satisfied' => true,
                    'evidence'                => $tck,
                    'proposed_mutation'       => $mutation,
                    'nodes_visited'           => $nodes,
                    'compiled_sql'            => trim($checkSql),
                ];
            }

            $this->pdo->beginTransaction();
            $up = $this->pdo->prepare("UPDATE support_tickets SET priority = 'URGENT', ticket_status = 'IN_PROGRESS' WHERE ticket_id = ?");
            $up->execute([$tck['ticket_id']]);
            $lg = $this->pdo->prepare("INSERT INTO ontology_action_log (action_name, target_object, target_identifier, parameters_json, outcome, evidence_json) VALUES (?, 'SupportTicket', ?, ?, 'COMMITTED', ?)");
            $lg->execute([$actionName, $tnum, json_encode($parameters), json_encode($tck)]);
            $this->pdo->commit();

            return ['status' => 'COMMITTED', 'action' => $actionName, 'evidence' => $tck, 'mutation' => $mutation, 'nodes_visited' => $nodes];
        }

        if ($actionName === 'approve_return_refund') {
            $rma = trim((string)($parameters['rma_number'] ?? ''));
            $checkSql = "
                SELECT r.return_id, r.rma_number, r.return_status, r.reason_code, r.quantity_returned,
                       oi.quantity AS purchased_qty, oi.line_total_amount,
                       p.name AS product_name, p.is_returnable
                FROM returns r
                JOIN order_items oi ON oi.order_item_id = r.order_item_id
                JOIN product_variants pv ON pv.variant_id = oi.variant_id
                JOIN products p ON p.product_id = pv.product_id
                WHERE r.rma_number = ?
            ";
            $st = $this->pdo->prepare($checkSql);
            $st->execute([$rma]);
            $ret = $st->fetch();
            $nodes = ['ReturnRMA', 'OrderItem', 'SKUVariant', 'Product'];

            if (!$ret) {
                return ['status' => 'ACTION_BLOCKED_BY_AXIOM', 'action' => $actionName, 'violation' => "Return '{$rma}' does not exist.", 'nodes_visited' => ['ReturnRMA']];
            }
            if (!in_array($ret['return_status'], ['REQUESTED', 'APPROVED', 'RECEIVED'], true)) {
                return ['status' => 'ACTION_BLOCKED_BY_AXIOM', 'action' => $actionName, 'violation' => "Return {$rma} is already '{$ret['return_status']}'.", 'evidence' => $ret, 'nodes_visited' => $nodes];
            }
            if ((int)$ret['is_returnable'] === 0 && !in_array($ret['reason_code'], ['DEFECTIVE', 'DAMAGED_IN_TRANSIT'], true)) {
                return ['status' => 'ACTION_BLOCKED_BY_AXIOM', 'action' => $actionName, 'violation' => "Product '{$ret['product_name']}' is non-returnable unless DEFECTIVE or DAMAGED_IN_TRANSIT.", 'evidence' => $ret, 'nodes_visited' => $nodes];
            }

            $refundAmt = round((float)$ret['line_total_amount'] * ((int)$ret['quantity_returned'] / (int)$ret['purchased_qty']), 2);
            $mutation = ['table' => 'returns', 'set' => ['return_status' => 'REFUNDED', 'refund_amount' => $refundAmt], 'where' => ['rma_number' => $rma]];
            if ($dryRun) {
                return ['status' => 'DRY_RUN_VALIDATED', 'action' => $actionName, 'preconditions_satisfied' => true, 'evidence' => $ret, 'proposed_mutation' => $mutation, 'nodes_visited' => $nodes, 'compiled_sql' => trim($checkSql)];
            }

            $this->pdo->beginTransaction();
            $up = $this->pdo->prepare("UPDATE returns SET return_status = 'REFUNDED', refund_amount = ?, resolved_at = NOW() WHERE return_id = ?");
            $up->execute([$refundAmt, $ret['return_id']]);
            $lg = $this->pdo->prepare("INSERT INTO ontology_action_log (action_name, target_object, target_identifier, parameters_json, outcome, evidence_json) VALUES (?, 'ReturnRMA', ?, ?, 'COMMITTED', ?)");
            $lg->execute([$actionName, $rma, json_encode($parameters), json_encode($ret)]);
            $this->pdo->commit();
            return ['status' => 'COMMITTED', 'action' => $actionName, 'evidence' => $ret, 'mutation' => $mutation, 'nodes_visited' => $nodes];
        }

        // trigger_inventory_restock
        $wcode = trim((string)($parameters['warehouse_code'] ?? ''));
        $sku   = trim((string)($parameters['sku'] ?? ''));
        $checkSql = "
            SELECT il.inventory_id, w.code AS warehouse_code, pv.sku,
                   il.quantity_on_hand, il.quantity_reserved,
                   (il.quantity_on_hand - il.quantity_reserved) AS available_units,
                   il.reorder_point, il.reorder_quantity
            FROM inventory_levels il
            JOIN warehouses w ON w.warehouse_id = il.warehouse_id
            JOIN product_variants pv ON pv.variant_id = il.variant_id
            WHERE w.code = ? AND pv.sku = ?
        ";
        $st = $this->pdo->prepare($checkSql);
        $st->execute([$wcode, $sku]);
        $inv = $st->fetch();
        $nodes = ['Warehouse', 'InventoryLevel', 'SKUVariant'];

        if (!$inv) {
            return ['status' => 'ACTION_BLOCKED_BY_AXIOM', 'action' => $actionName, 'violation' => "No inventory record for ({$wcode}, {$sku}).", 'nodes_visited' => $nodes];
        }
        if ((int)$inv['available_units'] > (int)$inv['reorder_point']) {
            return [
                'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                'action'        => $actionName,
                'violation'     => "Available stock ({$inv['available_units']}) exceeds reorder_point ({$inv['reorder_point']}); restock PO blocked.",
                'evidence'      => $inv,
                'nodes_visited' => $nodes,
                'compiled_sql'  => trim($checkSql),
            ];
        }
        $newQty = (int)$inv['quantity_on_hand'] + (int)$inv['reorder_quantity'];
        $mutation = ['table' => 'inventory_levels', 'set' => ['quantity_on_hand' => $newQty], 'where' => ['warehouse_code' => $wcode, 'sku' => $sku]];
        if ($dryRun) {
            return ['status' => 'DRY_RUN_VALIDATED', 'action' => $actionName, 'preconditions_satisfied' => true, 'evidence' => $inv, 'proposed_mutation' => $mutation, 'nodes_visited' => $nodes, 'compiled_sql' => trim($checkSql)];
        }

        $this->pdo->beginTransaction();
        $up = $this->pdo->prepare("UPDATE inventory_levels SET quantity_on_hand = ?, last_restocked_at = NOW(), updated_at = NOW() WHERE inventory_id = ?");
        $up->execute([$newQty, $inv['inventory_id']]);
        $lg = $this->pdo->prepare("INSERT INTO ontology_action_log (action_name, target_object, target_identifier, parameters_json, outcome, evidence_json) VALUES (?, 'InventoryLevel', ?, ?, 'COMMITTED', ?)");
        $lg->execute([$actionName, "{$wcode}:{$sku}", json_encode($parameters), json_encode($inv)]);
        $this->pdo->commit();
        return ['status' => 'COMMITTED', 'action' => $actionName, 'evidence' => $inv, 'mutation' => $mutation, 'nodes_visited' => $nodes];
    }
}
