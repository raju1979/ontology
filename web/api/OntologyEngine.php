<?php
declare(strict_types=1);

if (basename((string)($_SERVER['SCRIPT_FILENAME'] ?? '')) === basename(__FILE__)) {
    http_response_code(403);
    exit('Forbidden');
}

/**
 * Palantir Foundry-style Semantic & Action Ontology Engine in pure PHP 8 (PDO).
 * Full Production Lockdown:
 *  - Zero exposure of physical table names, primary/foreign keys, or compiled SQL strings
 *  - Surrogate `*_id` keys and sensitive columns stripped from all returned payloads
 *  - Strict regex identifier validation + backtick escaping (`ident()`)
 *  - Max semantic hop cap (<= 6 hops) + engine-level `READ ONLY` session default
 */
final class OntologyEngine
{
    private const MAX_TRAVERSAL_HOPS = 6;
    private const SENSITIVE_COL_REGEX = '/(password|passwd|secret|token|api_key|private_key|ssn|credit_card|cvv)/i';

    private array $spec;
    private array $objectTypes;
    private array $linkTypes;
    private array $derivedConcepts;
    private array $metrics;
    private array $actionTypes;
    private array $adjacency = [];
    private array $tableColumnsCache = [];
    private ?PDO $pdo;

    public function __construct(?PDO $pdo = null, ?string $ontologyJsonPath = null)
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

        $this->validateOntologyIdentifiers();
        $this->buildAdjacencyGraph();
    }

    /**
     * Returns strictly semantic Ontology metadata for the UI graph & catalog
     * (all physical table names, primary/foreign key columns, and SQL formulas stripped).
     */
    public function getPublicSemanticSpec(): array
    {
        $objs = [];
        foreach ($this->objectTypes as $name => $cfg) {
            $objs[$name] = [
                'domain'      => $cfg['domain'] ?? '',
                'description' => $cfg['description'] ?? '',
            ];
        }

        $links = [];
        foreach ($this->linkTypes as $l) {
            $links[] = [
                'name'         => $l['name'],
                'inverse_name' => $l['inverse_name'] ?? '',
                'source'       => $l['source'],
                'target'       => $l['target'],
            ];
        }

        $concepts = [];
        foreach ($this->derivedConcepts as $name => $cfg) {
            $concepts[$name] = [
                'base_object' => $cfg['base_object'] ?? '',
                'description' => $cfg['description'] ?? '',
            ];
        }

        $metrics = [];
        foreach ($this->metrics as $name => $cfg) {
            $metrics[$name] = [
                'label'              => $cfg['label'] ?? $name,
                'unit'               => $cfg['unit'] ?? '',
                'allowed_dimensions' => $cfg['allowed_dimensions'] ?? [],
            ];
        }

        $actions = [];
        foreach ($this->actionTypes as $name => $cfg) {
            $actions[$name] = [
                'target_object' => $cfg['target_object'] ?? '',
                'parameters'    => $cfg['parameters'] ?? [],
                'preconditions' => $cfg['preconditions'] ?? [],
            ];
        }

        return [
            'domain'           => $this->spec['domain'] ?? 'enterprise_operations',
            'object_types'     => $objs,
            'link_types'       => $links,
            'derived_concepts' => $concepts,
            'metrics'          => $metrics,
            'action_types'     => $actions,
        ];
    }

    private function ident(string $name): string
    {
        if (!preg_match('/^[a-zA-Z_][a-zA-Z0-9_]{0,63}$/', $name)) {
            throw new InvalidArgumentException('Rejected unsafe identifier.');
        }
        return "`{$name}`";
    }

    private function validateOntologyIdentifiers(): void
    {
        foreach ($this->objectTypes as $cfg) {
            $this->ident((string)$cfg['table']);
            $this->ident((string)$cfg['primary_key']);
            if (!empty($cfg['business_key'])) {
                $this->ident((string)$cfg['business_key']);
            }
            if (!empty($cfg['status_column'])) {
                $this->ident((string)$cfg['status_column']);
            }
        }
        foreach ($this->linkTypes as $link) {
            $this->ident((string)$link['source_col']);
            $this->ident((string)$link['target_col']);
        }
    }

    private function getSafeTableColumns(string $tableName): array
    {
        $this->ident($tableName);
        if (isset($this->tableColumnsCache[$tableName])) {
            return $this->tableColumnsCache[$tableName];
        }

        $st = $this->pdo->prepare(
            'SELECT column_name FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = ? ORDER BY ordinal_position ASC'
        );
        $st->execute([$tableName]);
        $allCols = array_map(
            static fn(array $r): string => (string)($r['column_name'] ?? $r['COLUMN_NAME']),
            $st->fetchAll()
        );

        $safeCols = [];
        foreach ($allCols as $col) {
            if (preg_match('/^[a-zA-Z_][a-zA-Z0-9_]{0,63}$/', $col) && !preg_match(self::SENSITIVE_COL_REGEX, $col)) {
                $safeCols[] = $col;
            }
        }
        if (empty($safeCols)) {
            throw new RuntimeException('No readable properties resolved for object.');
        }
        $this->tableColumnsCache[$tableName] = $safeCols;
        return $safeCols;
    }

    private function buildProjectionSql(string $tableName, ?string $tableAlias = null): string
    {
        $cols = $this->getSafeTableColumns($tableName);
        $prefix = $tableAlias !== null ? ($this->ident($tableAlias) . '.') : '';
        $parts = array_map(fn(string $c): string => $prefix . $this->ident($c), $cols);
        return implode(', ', $parts);
    }

    /**
     * Strips physical relational surrogate keys (`*_id`) and any sensitive keys from outgoing object dicts.
     */
    private function sanitizePublicRow(array $row): array
    {
        $clean = [];
        foreach ($row as $k => $v) {
            $key = (string)$k;
            if (str_ends_with($key, '_id') || preg_match(self::SENSITIVE_COL_REGEX, $key)) {
                continue;
            }
            $clean[$key] = $v;
        }
        return $clean;
    }

    private function sanitizePublicRows(array $rows): array
    {
        return array_map(fn(array $r): array => $this->sanitizePublicRow($r), $rows);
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
     * Tool 1: describe_ontology (Strictly Semantic — Zero Physical Table/PK Exposure)
     */
    public function describeOntology(): array
    {
        $pub = $this->getPublicSemanticSpec();
        return [
            'domain'           => $pub['domain'],
            'object_types'     => $pub['object_types'],
            'derived_concepts' => $pub['derived_concepts'],
            'metrics'          => $pub['metrics'],
            'action_types'     => $pub['action_types'],
            'nodes_visited'    => [],
        ];
    }

    /**
     * Tool 2: count_or_list_objects
     */
    public function countOrListObjects(
        string $objectType,
        ?string $groupByColumn = null,
        ?string $statusFilter = null,
        int $limit = 12
    ): array {
        if (!isset($this->objectTypes[$objectType])) {
            throw new InvalidArgumentException(
                "Unknown object_type '{$objectType}'. Valid Object Types: " . implode(', ', array_keys($this->objectTypes))
            );
        }
        $cfg = $this->objectTypes[$objectType];
        $rawTbl = (string)$cfg['table'];
        $tbl = $this->ident($rawTbl);
        $pk  = $this->ident((string)$cfg['primary_key']);
        $limit = max(1, min($limit, 50));

        $validCols = $this->getSafeTableColumns($rawTbl);
        $publicAttrs = array_values(array_filter($validCols, static fn(string $c): bool => !str_ends_with($c, '_id')));

        $where = [];
        $params = [];
        if ($statusFilter !== null && $statusFilter !== '' && !empty($cfg['status_column'])) {
            $stColRaw = (string)$cfg['status_column'];
            if (in_array($stColRaw, $validCols, true)) {
                $stCol = $this->ident($stColRaw);
                $where[] = "{$stCol} = ?";
                $params[] = $statusFilter;
            }
        }
        $whereSql = $where ? ('WHERE ' . implode(' AND ', $where)) : '';

        $cntSql = "SELECT COUNT(*) AS total_count FROM {$tbl} {$whereSql}";
        $st = $this->pdo->prepare($cntSql);
        $st->execute($params);
        $totalCount = (int)$st->fetchColumn();

        $breakdown = null;
        if ($groupByColumn !== null && $groupByColumn !== '') {
            if (!in_array($groupByColumn, $publicAttrs, true)) {
                throw new InvalidArgumentException(
                    "Unsupported grouping attribute '{$groupByColumn}' on {$objectType}."
                );
            }
            $grpCol = $this->ident($groupByColumn);
            $grpSql = "SELECT {$grpCol} AS group_value, COUNT(*) AS count FROM {$tbl} {$whereSql} GROUP BY {$grpCol} ORDER BY count DESC LIMIT {$limit}";
            $gst = $this->pdo->prepare($grpSql);
            $gst->execute($params);
            $breakdown = $gst->fetchAll();
        }

        $projSql = $this->buildProjectionSql($rawTbl);
        $sampleLimit = min($limit, 10);
        $sampleSql = "SELECT {$projSql} FROM {$tbl} {$whereSql} ORDER BY {$pk} ASC LIMIT {$sampleLimit}";
        $sst = $this->pdo->prepare($sampleSql);
        $sst->execute($params);
        $samples = $this->sanitizePublicRows($sst->fetchAll());

        return [
            'object_type'   => $objectType,
            'total_count'   => $totalCount,
            'grouped_by'    => $groupByColumn,
            'breakdown'     => $breakdown,
            'sample_rows'   => $samples,
            'nodes_visited' => [$objectType],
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
        $rawTbl = (string)$cfg['table'];
        $rawPk  = (string)$cfg['primary_key'];
        $tbl    = $this->ident($rawTbl);
        $pk     = $this->ident($rawPk);
        $bkey   = !empty($cfg['business_key']) ? $this->ident((string)$cfg['business_key']) : null;
        $projSql = $this->buildProjectionSql($rawTbl);

        $row = null;
        if (ctype_digit((string)$identifier)) {
            $st = $this->pdo->prepare("SELECT {$projSql} FROM {$tbl} WHERE {$pk} = ? LIMIT 1");
            $st->execute([(int)$identifier]);
            $row = $st->fetch() ?: null;
        }
        if ($row === null && $bkey !== null) {
            $st = $this->pdo->prepare("SELECT {$projSql} FROM {$tbl} WHERE {$bkey} = ? LIMIT 1");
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

        $pkVal = $row[$rawPk];
        $neighborCounts = [];
        $visited = [$objectType];
        foreach ($this->adjacency[$objectType] ?? [] as $edge) {
            $targetCfg = $this->objectTypes[$edge['to_obj']];
            $targetTbl = $this->ident((string)$targetCfg['table']);
            $toCol     = $this->ident((string)$edge['to_col']);
            if ($edge['from_col'] === $rawPk) {
                $cst = $this->pdo->prepare("SELECT COUNT(*) FROM {$targetTbl} WHERE {$toCol} = ?");
                $cst->execute([$pkVal]);
                $cnt = (int)$cst->fetchColumn();
            } else {
                $fkVal = $row[$edge['from_col']] ?? null;
                if ($fkVal === null) {
                    $cnt = 0;
                } else {
                    $cst = $this->pdo->prepare("SELECT COUNT(*) FROM {$targetTbl} WHERE {$toCol} = ?");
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
            'properties'           => $this->sanitizePublicRow($row),
            'linked_object_counts' => $neighborCounts,
            'nodes_visited'        => array_values(array_unique($visited)),
        ];
    }

    /**
     * Tool 4: traverse_links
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
        if (count($path) > self::MAX_TRAVERSAL_HOPS) {
            throw new InvalidArgumentException(
                'Semantic traversal exceeds maximum allowed hop depth (' . self::MAX_TRAVERSAL_HOPS . ').'
            );
        }

        $srcCfg = $this->objectTypes[$sourceType];
        $tgtCfg = $this->objectTypes[$targetType];

        $joins = [];
        $nodesVisited = [$sourceType];
        $edgesVisited = [];
        foreach ($path as $idx => $edge) {
            $nextCfg   = $this->objectTypes[$edge['to_obj']];
            $nextTbl   = $this->ident((string)$nextCfg['table']);
            $prevAlias = $this->ident("t{$idx}");
            $nextAlias = $this->ident('t' . ($idx + 1));
            $toCol     = $this->ident((string)$edge['to_col']);
            $fromCol   = $this->ident((string)$edge['from_col']);
            $joins[]   = "JOIN {$nextTbl} {$nextAlias} ON {$nextAlias}.{$toCol} = {$prevAlias}.{$fromCol}";
            $nodesVisited[] = $edge['to_obj'];
            $edgesVisited[] = $edge['raw_link'];
        }

        $rawLastAlias = 't' . count($path);
        $lastAlias    = $this->ident($rawLastAlias);
        $t0Alias      = $this->ident('t0');
        $srcTbl       = $this->ident((string)$srcCfg['table']);
        $tgtPk        = $this->ident((string)$tgtCfg['primary_key']);

        $where = [];
        $params = [];

        if (ctype_digit((string)$identifier)) {
            $srcPk = $this->ident((string)$srcCfg['primary_key']);
            $where[] = "{$t0Alias}.{$srcPk} = ?";
            $params[] = (int)$identifier;
        } elseif (!empty($srcCfg['business_key'])) {
            $srcBk = $this->ident((string)$srcCfg['business_key']);
            $where[] = "{$t0Alias}.{$srcBk} = ?";
            $params[] = (string)$identifier;
        } else {
            throw new InvalidArgumentException("{$sourceType} requires an identifier.");
        }

        if ($targetStatusFilter !== null && $targetStatusFilter !== '' && !empty($tgtCfg['status_column'])) {
            $tgtStCol = $this->ident((string)$tgtCfg['status_column']);
            $where[] = "{$lastAlias}.{$tgtStCol} = ?";
            $params[] = $targetStatusFilter;
        }

        $whereSql = implode(' AND ', $where);
        $joinSql  = implode("\n", $joins);

        $countSql = "SELECT COUNT(DISTINCT {$lastAlias}.{$tgtPk}) FROM {$srcTbl} {$t0Alias}\n{$joinSql}\nWHERE {$whereSql}";
        $cst = $this->pdo->prepare($countSql);
        $cst->execute($params);
        $totalMatches = (int)$cst->fetchColumn();

        $projSql = $this->buildProjectionSql((string)$tgtCfg['table'], $rawLastAlias);
        $rowsSql = "SELECT DISTINCT {$projSql} FROM {$srcTbl} {$t0Alias}\n{$joinSql}\nWHERE {$whereSql}\nORDER BY {$lastAlias}.{$tgtPk} DESC\nLIMIT {$limit}";
        $rst = $this->pdo->prepare($rowsSql);
        $rst->execute($params);
        $rows = $this->sanitizePublicRows($rst->fetchAll());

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
                    SELECT s.code AS supplier_code, s.name AS supplier_name,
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
                    SELECT c.email, CONCAT(c.first_name, ' ', c.last_name) AS customer_name,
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
                    SELECT p.slug, p.name AS product_name,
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
        $rows = $this->sanitizePublicRows($this->pdo->query($entry['sql'])->fetchAll());

        return [
            'concept'       => $conceptName,
            'base_object'   => $meta['base_object'],
            'description'   => $meta['description'] ?? '',
            'matched_count' => count($rows),
            'instances'     => $rows,
            'nodes_visited' => $entry['nodes'],
            'edges_visited' => $entry['edges'],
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
            'grouped_by'    => $groupBy ?? 'TOTAL',
            'results'       => $rows,
            'nodes_visited' => $nodes,
        ];
    }

    private function commitVerifiedMutation(callable $work): void
    {
        $this->pdo->exec('SET SESSION TRANSACTION READ WRITE');
        $this->pdo->beginTransaction();
        try {
            $work();
            $this->pdo->commit();
        } catch (Throwable $e) {
            if ($this->pdo->inTransaction()) {
                $this->pdo->rollBack();
            }
            throw $e;
        } finally {
            $this->pdo->exec('SET SESSION TRANSACTION READ ONLY');
        }
    }

    /**
     * Tool 7: execute_action (Precondition-Guarded Actions + Audit Log — Zero Physical Table/SQL Leakage)
     */
    public function executeAction(string $actionName, array $parameters, bool $dryRun = true): array
    {
        if (!isset($this->actionTypes[$actionName])) {
            throw new InvalidArgumentException("Unknown action '{$actionName}'.");
        }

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
                ];
            }

            $pubSup = $this->sanitizePublicRow($sup);
            $rate = (float)($sup['defective_rate_pct'] ?? 0.0);
            $sold = (int)($sup['items_sold'] ?? 0);

            if ($sup['status'] !== 'ACTIVE') {
                return [
                    'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                    'action'        => $actionName,
                    'violation'     => "Supplier {$scode} status is already '{$sup['status']}' (must be ACTIVE).",
                    'evidence'      => $pubSup,
                    'nodes_visited' => $nodes,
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
                    'evidence'      => $pubSup,
                    'nodes_visited' => $nodes,
                ];
            }

            $mutation = ['target_object' => 'Supplier', 'identifier' => $scode, 'changes' => ['status' => 'ON_HOLD'], 'reason' => $reason];
            if ($dryRun) {
                return [
                    'status'                  => 'DRY_RUN_VALIDATED',
                    'action'                  => $actionName,
                    'parameters'              => ['supplier_code' => $scode, 'reason' => $reason],
                    'preconditions_satisfied' => true,
                    'evidence'                => $pubSup,
                    'proposed_mutation'       => $mutation,
                    'nodes_visited'           => $nodes,
                ];
            }

            $this->commitVerifiedMutation(function () use ($actionName, $scode, $parameters, $sup): void {
                $up = $this->pdo->prepare("UPDATE `suppliers` SET `status` = 'ON_HOLD' WHERE `supplier_id` = ?");
                $up->execute([$sup['supplier_id']]);
                $lg = $this->pdo->prepare("INSERT INTO `ontology_action_log` (`action_name`, `target_object`, `target_identifier`, `parameters_json`, `outcome`, `evidence_json`) VALUES (?, 'Supplier', ?, ?, 'COMMITTED', ?)");
                $lg->execute([$actionName, $scode, json_encode($parameters), json_encode($sup)]);
            });

            return [
                'status'        => 'COMMITTED',
                'action'        => $actionName,
                'evidence'      => $pubSup,
                'mutation'      => $mutation,
                'nodes_visited' => $nodes,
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
                ];
            }
            $pubTck = $this->sanitizePublicRow($tck);
            if (!in_array($tck['ticket_status'], ['OPEN', 'IN_PROGRESS', 'WAITING_CUSTOMER'], true)) {
                return [
                    'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                    'action'        => $actionName,
                    'violation'     => "Ticket {$tnum} status is '{$tck['ticket_status']}' (resolved/closed tickets cannot be escalated).",
                    'evidence'      => $pubTck,
                    'nodes_visited' => $nodes,
                ];
            }
            if (!in_array($tck['loyalty_tier'], ['VIP', 'GOLD'], true) && (float)$tck['order_total'] < 500.0) {
                return [
                    'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                    'action'        => $actionName,
                    'violation'     => "Customer tier is '{$tck['loyalty_tier']}' and order total is \${$tck['order_total']} (requires VIP/GOLD or order >= \$500).",
                    'evidence'      => $pubTck,
                    'nodes_visited' => $nodes,
                ];
            }

            $mutation = ['target_object' => 'SupportTicket', 'identifier' => $tnum, 'changes' => ['priority' => 'URGENT', 'ticket_status' => 'IN_PROGRESS'], 'note' => $note];
            if ($dryRun) {
                return [
                    'status'                  => 'DRY_RUN_VALIDATED',
                    'action'                  => $actionName,
                    'parameters'              => ['ticket_number' => $tnum, 'escalation_note' => $note],
                    'preconditions_satisfied' => true,
                    'evidence'                => $pubTck,
                    'proposed_mutation'       => $mutation,
                    'nodes_visited'           => $nodes,
                ];
            }

            $this->commitVerifiedMutation(function () use ($actionName, $tnum, $parameters, $tck): void {
                $up = $this->pdo->prepare("UPDATE `support_tickets` SET `priority` = 'URGENT', `ticket_status` = 'IN_PROGRESS' WHERE `ticket_id` = ?");
                $up->execute([$tck['ticket_id']]);
                $lg = $this->pdo->prepare("INSERT INTO `ontology_action_log` (`action_name`, `target_object`, `target_identifier`, `parameters_json`, `outcome`, `evidence_json`) VALUES (?, 'SupportTicket', ?, ?, 'COMMITTED', ?)");
                $lg->execute([$actionName, $tnum, json_encode($parameters), json_encode($tck)]);
            });

            return ['status' => 'COMMITTED', 'action' => $actionName, 'evidence' => $pubTck, 'mutation' => $mutation, 'nodes_visited' => $nodes];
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
            $pubRet = $this->sanitizePublicRow($ret);
            if (!in_array($ret['return_status'], ['REQUESTED', 'APPROVED', 'RECEIVED'], true)) {
                return ['status' => 'ACTION_BLOCKED_BY_AXIOM', 'action' => $actionName, 'violation' => "Return {$rma} is already '{$ret['return_status']}'.", 'evidence' => $pubRet, 'nodes_visited' => $nodes];
            }
            if ((int)$ret['is_returnable'] === 0 && !in_array($ret['reason_code'], ['DEFECTIVE', 'DAMAGED_IN_TRANSIT'], true)) {
                return ['status' => 'ACTION_BLOCKED_BY_AXIOM', 'action' => $actionName, 'violation' => "Product '{$ret['product_name']}' is non-returnable unless DEFECTIVE or DAMAGED_IN_TRANSIT.", 'evidence' => $pubRet, 'nodes_visited' => $nodes];
            }

            $refundAmt = round((float)$ret['line_total_amount'] * ((int)$ret['quantity_returned'] / (int)$ret['purchased_qty']), 2);
            $mutation = ['target_object' => 'ReturnRMA', 'identifier' => $rma, 'changes' => ['return_status' => 'REFUNDED', 'refund_amount' => $refundAmt]];
            if ($dryRun) {
                return [
                    'status'                  => 'DRY_RUN_VALIDATED',
                    'action'                  => $actionName,
                    'parameters'              => ['rma_number' => $rma],
                    'preconditions_satisfied' => true,
                    'evidence'                => $pubRet,
                    'proposed_mutation'       => $mutation,
                    'nodes_visited'           => $nodes,
                ];
            }

            $this->commitVerifiedMutation(function () use ($actionName, $rma, $parameters, $ret, $refundAmt): void {
                $up = $this->pdo->prepare("UPDATE `returns` SET `return_status` = 'REFUNDED', `refund_amount` = ?, `resolved_at` = NOW() WHERE `return_id` = ?");
                $up->execute([$refundAmt, $ret['return_id']]);
                $lg = $this->pdo->prepare("INSERT INTO `ontology_action_log` (`action_name`, `target_object`, `target_identifier`, `parameters_json`, `outcome`, `evidence_json`) VALUES (?, 'ReturnRMA', ?, ?, 'COMMITTED', ?)");
                $lg->execute([$actionName, $rma, json_encode($parameters), json_encode($ret)]);
            });

            return ['status' => 'COMMITTED', 'action' => $actionName, 'evidence' => $pubRet, 'mutation' => $mutation, 'nodes_visited' => $nodes];
        }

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
        $pubInv = $this->sanitizePublicRow($inv);
        if ((int)$inv['available_units'] > (int)$inv['reorder_point']) {
            return [
                'status'        => 'ACTION_BLOCKED_BY_AXIOM',
                'action'        => $actionName,
                'violation'     => "Available stock ({$inv['available_units']}) exceeds reorder_point ({$inv['reorder_point']}); restock PO blocked.",
                'evidence'      => $pubInv,
                'nodes_visited' => $nodes,
            ];
        }
        $newQty = (int)$inv['quantity_on_hand'] + (int)$inv['reorder_quantity'];
        $mutation = ['target_object' => 'InventoryLevel', 'identifier' => "{$wcode}:{$sku}", 'changes' => ['quantity_on_hand' => $newQty]];
        if ($dryRun) {
            return [
                'status'                  => 'DRY_RUN_VALIDATED',
                'action'                  => $actionName,
                'parameters'              => ['warehouse_code' => $wcode, 'sku' => $sku],
                'preconditions_satisfied' => true,
                'evidence'                => $pubInv,
                'proposed_mutation'       => $mutation,
                'nodes_visited'           => $nodes,
            ];
        }

        $this->commitVerifiedMutation(function () use ($actionName, $wcode, $sku, $parameters, $inv, $newQty): void {
            $up = $this->pdo->prepare("UPDATE `inventory_levels` SET `quantity_on_hand` = ?, `last_restocked_at` = NOW(), `updated_at` = NOW() WHERE `inventory_id` = ?");
            $up->execute([$newQty, $inv['inventory_id']]);
            $lg = $this->pdo->prepare("INSERT INTO `ontology_action_log` (`action_name`, `target_object`, `target_identifier`, `parameters_json`, `outcome`, `evidence_json`) VALUES (?, 'InventoryLevel', ?, ?, 'COMMITTED', ?)");
            $lg->execute([$actionName, "{$wcode}:{$sku}", json_encode($parameters), json_encode($inv)]);
        });

        return ['status' => 'COMMITTED', 'action' => $actionName, 'evidence' => $pubInv, 'mutation' => $mutation, 'nodes_visited' => $nodes];
    }
}
