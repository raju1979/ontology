// In-Browser WebGPU Ontology Agent powered by @mlc-ai/web-llm (Qwen 2.5 1.5B / 3B + Llama 3.2 1B / 3B)
// Runs 100% locally on the user's GPU while executing governed Ontology tools via PHP over Hostinger MySQL.

export const WEBLLM_MODELS = [
  {
    id: 'Qwen2.5-1.5B-Instruct-q4f16_1-MLC',
    label: 'Qwen 2.5 • 1.5B (Recommended — Fast & Sharp JSON Tools, ~950 MB)',
    shortName: 'Qwen2.5-1.5B'
  },
  {
    id: 'Qwen2.5-3B-Instruct-q4f16_1-MLC',
    label: 'Qwen 2.5 • 3B (Strongest Local Multi-Hop Reasoning, ~1.9 GB)',
    shortName: 'Qwen2.5-3B'
  },
  {
    id: 'Llama-3.2-1B-Instruct-q4f16_1-MLC',
    label: 'Llama 3.2 • 1B (Ultra-Light & Fastest Download, ~700 MB)',
    shortName: 'Llama-3.2-1B'
  },
  {
    id: 'Llama-3.2-3B-Instruct-q4f16_1-MLC',
    label: 'Llama 3.2 • 3B (Rich Executive Markdown Summaries, ~1.8 GB)',
    shortName: 'Llama-3.2-3B'
  }
];

const state = {
  engine: null,
  loadedModelId: null,
  status: 'idle', // 'idle' | 'loading' | 'ready' | 'unsupported' | 'error'
  progressPct: 0,
  progressText: 'Model not loaded yet',
  errorMessage: '',
  listeners: new Set()
};

function notify() {
  const snapshot = getWebLlmState();
  for (const fn of state.listeners) {
    try {
      fn(snapshot);
    } catch (_) {}
  }
}

export function subscribeWebLlm(fn) {
  state.listeners.add(fn);
  fn(getWebLlmState());
  return () => state.listeners.delete(fn);
}

export function getWebLlmState() {
  const found = WEBLLM_MODELS.find((m) => m.id === state.loadedModelId);
  return {
    status: state.status,
    isReady: state.status === 'ready' && Boolean(state.engine),
    isLoading: state.status === 'loading',
    loadedModelId: state.loadedModelId,
    shortModelName: found ? found.shortName : state.loadedModelId || '',
    progressPct: state.progressPct,
    progressText: state.progressText,
    errorMessage: state.errorMessage,
    hasWebGPU: typeof navigator !== 'undefined' && 'gpu' in navigator
  };
}

export function formatWebLlmError(err) {
  if (!err) return 'Unknown WebLLM error';
  if (typeof err === 'string') return err;
  if (typeof err.message === 'string' && err.message) return err.message;
  try {
    return JSON.stringify(err);
  } catch (_) {
    return String(err);
  }
}

export async function checkWebGpuSupport() {
  if (typeof navigator === 'undefined' || !('gpu' in navigator)) {
    return {
      supported: false,
      reason: 'WebGPU is not available in this browser (use Chrome, Edge, or Safari 18+ over HTTPS/localhost).'
    };
  }
  try {
    const adapter = await navigator.gpu.requestAdapter();
    if (!adapter) {
      return { supported: false, reason: 'No compatible WebGPU graphics adapter detected.' };
    }
    return { supported: true, reason: '' };
  } catch (err) {
    return { supported: false, reason: String(err?.message || err) };
  }
}

export async function initWebLlmEngine(modelId = WEBLLM_MODELS[0].id) {
  if (state.status === 'loading') return false;
  if (state.status === 'ready' && state.loadedModelId === modelId && state.engine) {
    return true;
  }

  const gpuCheck = await checkWebGpuSupport();
  if (!gpuCheck.supported) {
    state.status = 'unsupported';
    state.errorMessage = gpuCheck.reason;
    state.progressText = gpuCheck.reason;
    notify();
    return false;
  }

  state.status = 'loading';
  state.progressPct = 0;
  state.progressText = `Initializing @mlc-ai/web-llm (${modelId})...`;
  state.errorMessage = '';
  notify();

  try {
    const webllm = await import('https://esm.run/@mlc-ai/web-llm');

    const initProgressCallback = (report) => {
      const pct = Math.round((report.progress || 0) * 100);
      state.progressPct = pct;
      state.progressText = report.text || `Downloading & compiling WebGPU shaders (${pct}%)...`;
      notify();
    };

    if (state.engine && typeof state.engine.unload === 'function') {
      try {
        await state.engine.unload();
      } catch (_) {}
      state.engine = null;
    }

    try {
      const worker = new Worker(new URL('./llmWorker.js', import.meta.url), { type: 'module' });
      let gotFirstProgress = false;
      const wrappedProgress = (report) => {
        gotFirstProgress = true;
        initProgressCallback(report);
      };
      const workerInitPromise = webllm.CreateWebWorkerMLCEngine(worker, modelId, {
        initProgressCallback: wrappedProgress
      });
      const watchdogPromise = new Promise((_, reject) => {
        setTimeout(() => {
          if (!gotFirstProgress) {
            try { worker.terminate(); } catch (_) {}
            reject(new Error('Worker WebGPU init timed out; switching to main-thread WebGPU'));
          }
        }, 12000);
      });
      state.engine = await Promise.race([workerInitPromise, watchdogPromise]);
    } catch (workerErr) {
      console.warn('WebWorkerMLCEngine fallback to main-thread CreateMLCEngine:', workerErr);
      state.engine = await webllm.CreateMLCEngine(modelId, { initProgressCallback });
    }

    state.loadedModelId = modelId;
    state.status = 'ready';
    state.progressPct = 100;
    state.progressText = `Ready on WebGPU (${modelId})`;
    try {
      localStorage.setItem('ont_webllm_model', modelId);
    } catch (_) {}
    notify();
    return true;
  } catch (err) {
    console.error('WebLLM init error:', err);
    state.status = 'error';
    state.errorMessage = formatWebLlmError(err);
    state.progressText = `Error: ${state.errorMessage}`;
    notify();
    return false;
  }
}

export async function unloadWebLlmEngine() {
  if (state.engine && typeof state.engine.unload === 'function') {
    try {
      await state.engine.unload();
    } catch (_) {}
  }
  state.engine = null;
  state.loadedModelId = null;
  state.status = 'idle';
  state.progressPct = 0;
  state.progressText = 'Model unloaded from GPU memory';
  notify();
}

// Canonicalize slightly off-case object_type names that small 1B/1.5B models occasionally emit
const OBJECT_ALIASES = {
  customer: 'Customer', customers: 'Customer',
  customersegment: 'CustomerSegment', segment: 'CustomerSegment', customer_segments: 'CustomerSegment',
  address: 'Address', addresses: 'Address',
  category: 'Category', categories: 'Category',
  brand: 'Brand', brands: 'Brand',
  supplier: 'Supplier', suppliers: 'Supplier',
  product: 'Product', products: 'Product',
  skuvariant: 'SKUVariant', variant: 'SKUVariant', sku: 'SKUVariant', product_variants: 'SKUVariant',
  warehouse: 'Warehouse', warehouses: 'Warehouse',
  inventorylevel: 'InventoryLevel', inventory: 'InventoryLevel', inventory_levels: 'InventoryLevel',
  promotion: 'Promotion', promotions: 'Promotion',
  order: 'Order', orders: 'Order',
  orderitem: 'OrderItem', order_items: 'OrderItem',
  payment: 'Payment', payments: 'Payment',
  shipment: 'Shipment', shipments: 'Shipment',
  returnrma: 'ReturnRMA', return: 'ReturnRMA', returns: 'ReturnRMA', rma: 'ReturnRMA',
  productreview: 'ProductReview', review: 'ProductReview', reviews: 'ProductReview',
  supportticket: 'SupportTicket', ticket: 'SupportTicket', tickets: 'SupportTicket', support_tickets: 'SupportTicket'
};

function normalizeObjType(raw) {
  if (!raw) return 'Customer';
  const key = String(raw).trim().toLowerCase().replace(/[\s_-]+/g, '');
  for (const [k, v] of Object.entries(OBJECT_ALIASES)) {
    if (k.replace(/_/g, '') === key) return v;
  }
  return String(raw).trim();
}

function normalizeCall(call) {
  if (!call || typeof call !== 'object') return null;
  const tool = String(call.tool || call.name || '').trim();
  const args = { ...(call.arguments || call.params || {}) };

  if (tool === 'count_or_list_objects') {
    args.object_type = normalizeObjType(args.object_type);
  } else if (tool === 'get_object') {
    args.object_type = normalizeObjType(args.object_type);
  } else if (tool === 'traverse_links') {
    args.source_type = normalizeObjType(args.source_type);
    args.target_type = normalizeObjType(args.target_type);
  } else if (tool === 'execute_action' && (!args.parameters || typeof args.parameters !== 'object')) {
    const { action_name, ...rest } = args;
    return { tool, arguments: { action_name, parameters: rest } };
  }
  return { tool, arguments: args };
}

function safeParseJson(raw) {
  const txt = String(raw || '{}')
    .trim()
    .replace(/^```(?:json)?\s*/i, '')
    .replace(/\s*```$/i, '');
  const firstBrace = txt.indexOf('{');
  const lastBrace = txt.lastIndexOf('}');
  const slice = firstBrace !== -1 && lastBrace > firstBrace ? txt.slice(firstBrace, lastBrace + 1) : txt;
  return JSON.parse(slice);
}

const PLANNER_SYSTEM_PROMPT = `You are an Ontology Tool Planner for an e-commerce database.
Given the user's question, output ONLY a JSON object selecting 1 or 2 Ontology tool calls:
{"calls": [{"tool": "<tool_name>", "arguments": {...}}]}

AVAILABLE TOOLS:
1. count_or_list_objects
   arguments: {"object_type": "<ObjectType>", "group_by_column": "<optional col>", "limit": 10}
   Valid ObjectTypes: Customer, CustomerSegment, Address, Category, Brand, Supplier, Product, SKUVariant, Warehouse, InventoryLevel, Promotion, Order, OrderItem, Payment, Shipment, ReturnRMA, ProductReview, SupportTicket.
   Useful group_by_column examples: Customer->account_status, Warehouse->region, Supplier->status, Order->order_status, SupportTicket->issue_category, ReturnRMA->reason_code.

2. get_object
   arguments: {"object_type": "<ObjectType>", "identifier": "<ID or code like SUP-019, WH-US-WEST, ORD-..., TCK-..., RMA-...>"}

3. traverse_links
   arguments: {"source_type": "<ObjectType>", "identifier": "<code/ID>", "target_type": "<ObjectType>", "limit": 8}
   Example: {"source_type": "Supplier", "identifier": "SUP-019", "target_type": "SupportTicket", "limit": 8}

4. query_concept
   arguments: {"concept_name": "<Concept>", "limit": 10}
   Valid concept_name values:
   - "DefectiveRiskSupplier" (suppliers with high defective return rates)
   - "SLABottleneckRoute" (warehouse + carrier shipping routes breaching SLA / delayed)
   - "AtRiskVIPCustomer" (VIP/GOLD customers with open or delay/defect tickets)
   - "LowStockVariant" (inventory items at or below reorder point)
   - "NegativeSentimentProduct" (products with low review ratings)

5. compute_metric
   arguments: {"metric_name": "<Metric>", "group_by": "<dimension>", "limit": 10}
   Valid metric_name & group_by:
   - "gross_merchandise_value" -> group_by: "segment", "sales_channel", "region", "month", "order_status"
   - "net_revenue" -> group_by: "segment", "sales_channel", "region", "month"
   - "contribution_margin" -> group_by: "category", "brand", "supplier", "warehouse"
   - "defective_return_rate_pct" -> group_by: "supplier", "category", "brand", "product"
   - "shipment_sla_breach_pct" -> group_by: "warehouse", "carrier", "service_level", "region"

6. execute_action
   arguments: {"action_name": "<Action>", "parameters": {...}}
   Valid actions:
   - "put_supplier_on_hold" -> parameters: {"supplier_code": "SUP-019", "reason": "High defect rate"}
   - "escalate_vip_ticket" -> parameters: {"ticket_number": "TCK-...", "escalation_note": "VIP SLA escalation"}
   - "approve_return_refund" -> parameters: {"rma_number": "RMA-..."}
   - "trigger_inventory_restock" -> parameters: {"warehouse_code": "WH-...", "sku": "SKU-..."}

Output ONLY valid JSON with key "calls".`;

const SYNTH_SYSTEM_PROMPT = `You are an Enterprise E-Commerce Operations Analyst.
Summarize the JSON evidence returned from the Ontology tools into a clear, concise GitHub-flavored Markdown answer (use Markdown tables and bold key numbers).
Rules:
1. Use ONLY the exact numbers, codes, statuses, and facts present in the JSON tool output. Never invent figures.
2. If an action returned ACTION_BLOCKED_BY_AXIOM, clearly state that the Ontology Guardrail blocked the action and quote the exact violation and defect rate.
3. If an action returned DRY_RUN_VALIDATED, clearly state that all preconditions passed in dry-run mode and tell the user they can click "Approve & Commit Action to MySQL" in the right-hand Trace panel.
4. Keep the answer concise, executive-friendly, and formatted in clean Markdown.`;

function buildFallbackPlan(queryText) {
  const q = String(queryText || '').toLowerCase();
  const supMatch = queryText.match(/\b(sup-\d{3})\b/i);
  if (supMatch && /\b(hold|suspend|block)\b/i.test(q)) {
    return [{
      tool: 'execute_action',
      arguments: {
        action_name: 'put_supplier_on_hold',
        parameters: { supplier_code: supMatch[1].toUpperCase(), reason: queryText }
      }
    }];
  }
  if (supMatch && /\b(trace|ticket|return|review|order)\b/i.test(q)) {
    return [
      { tool: 'get_object', arguments: { object_type: 'Supplier', identifier: supMatch[1].toUpperCase() } },
      { tool: 'traverse_links', arguments: { source_type: 'Supplier', identifier: supMatch[1].toUpperCase(), target_type: 'SupportTicket', limit: 8 } }
    ];
  }
  if (q.includes('defect') || (q.includes('supplier') && q.includes('risk'))) {
    return [{ tool: 'query_concept', arguments: { concept_name: 'DefectiveRiskSupplier', limit: 10 } }];
  }
  if (q.includes('sla') || q.includes('delay') || q.includes('shipping') || q.includes('route')) {
    const calls = [{ tool: 'query_concept', arguments: { concept_name: 'SLABottleneckRoute', limit: 8 } }];
    if (q.includes('vip')) calls.push({ tool: 'query_concept', arguments: { concept_name: 'AtRiskVIPCustomer', limit: 8 } });
    return calls;
  }
  if (q.includes('vip')) {
    return [{ tool: 'query_concept', arguments: { concept_name: 'AtRiskVIPCustomer', limit: 8 } }];
  }
  if (q.includes('revenue') || q.includes('gmv')) {
    return [
      { tool: 'compute_metric', arguments: { metric_name: 'gross_merchandise_value', group_by: 'segment', limit: 10 } },
      { tool: 'compute_metric', arguments: { metric_name: 'net_revenue', group_by: 'segment', limit: 10 } }
    ];
  }
  if (q.includes('margin') || (q.includes('category') && q.includes('sales'))) {
    return [{ tool: 'compute_metric', arguments: { metric_name: 'contribution_margin', group_by: 'category', limit: 10 } }];
  }
  if (q.includes('warehouse') && q.includes('customer')) {
    return [
      { tool: 'count_or_list_objects', arguments: { object_type: 'Customer', group_by_column: 'account_status', limit: 10 } },
      { tool: 'count_or_list_objects', arguments: { object_type: 'Warehouse', group_by_column: 'region', limit: 10 } }
    ];
  }
  if (q.includes('warehouse')) return [{ tool: 'count_or_list_objects', arguments: { object_type: 'Warehouse', group_by_column: 'region', limit: 10 } }];
  if (q.includes('category') || q.includes('categories')) return [{ tool: 'count_or_list_objects', arguments: { object_type: 'Category', group_by_column: 'level_depth', limit: 10 } }];
  if (q.includes('order')) return [{ tool: 'count_or_list_objects', arguments: { object_type: 'Order', group_by_column: 'order_status', limit: 10 } }];
  return [{ tool: 'count_or_list_objects', arguments: { object_type: 'Customer', group_by_column: 'account_status', limit: 10 } }];
}

export async function runWebLlmOntologyQuery({
  queryText,
  callBackendTool,
  onProgressStatus,
  onStreamMarkdown
}) {
  if (!state.engine || state.status !== 'ready') {
    throw new Error('Local WebLLM model is not loaded yet.');
  }

  const t0 = performance.now();
  if (onProgressStatus) {
    onProgressStatus(`Planning Ontology tools on WebGPU (${getWebLlmState().shortModelName})...`);
  }

  // Step 1: Plan 1..2 Ontology Tool Calls WITHOUT xgrammar response_format (avoids CDN worker WASM throw!)
  let plannedCalls = [];
  try {
    const planResp = await state.engine.chat.completions.create({
      messages: [
        { role: 'system', content: PLANNER_SYSTEM_PROMPT },
        { role: 'user', content: `${queryText}\n\nRespond with raw JSON only: {"calls": [...]}` }
      ],
      temperature: 0.1,
      max_tokens: 260
    });
    const parsed = safeParseJson(planResp?.choices?.[0]?.message?.content);
    const rawList = Array.isArray(parsed.calls) ? parsed.calls : (parsed.tool ? [parsed] : []);
    plannedCalls = rawList.map(normalizeCall).filter((c) => c && c.tool).slice(0, 3);
  } catch (e) {
    console.warn('WebLLM planner fallback triggered:', formatWebLlmError(e));
  }

  if (!plannedCalls.length) {
    plannedCalls = buildFallbackPlan(queryText);
  }

  // Step 2: Execute each tool call against PHP OntologyEngine on Hostinger MySQL
  const trace = [];
  const nodesSet = new Set();
  const edgesSet = new Set();
  const evidenceForLlm = [];

  for (let i = 0; i < plannedCalls.length; i++) {
    const call = plannedCalls[i];
    if (onProgressStatus) {
      onProgressStatus(`Executing Ontology tool #${i + 1}: ${call.tool}()...`);
    }
    const backendRes = await callBackendTool(call.tool, call.arguments);
    if (backendRes.restricted) {
      return backendRes;
    }
    if (backendRes.trace_step) {
      trace.push(backendRes.trace_step);
      const compactRes = { ...backendRes.trace_step.result };
      if (Array.isArray(compactRes.sample_rows)) compactRes.sample_rows = compactRes.sample_rows.slice(0, 8);
      if (Array.isArray(compactRes.objects)) compactRes.objects = compactRes.objects.slice(0, 6);
      if (Array.isArray(compactRes.instances)) compactRes.instances = compactRes.instances.slice(0, 8);
      evidenceForLlm.push({
        tool: call.tool,
        arguments: call.arguments,
        status: backendRes.trace_step.status,
        output: compactRes
      });
    }
    (backendRes.nodes_visited || []).forEach((n) => nodesSet.add(n));
    (backendRes.edges_visited || []).forEach((e) => edgesSet.add(e));
  }

  // Step 3: Synthesize grounded Markdown on WebGPU (streaming with non-streaming fallback)
  if (onProgressStatus) {
    onProgressStatus(`Synthesizing grounded response on WebGPU...`);
  }

  const synthMessages = [
    { role: 'system', content: SYNTH_SYSTEM_PROMPT },
    {
      role: 'user',
      content: `User Question: ${queryText}\n\nVerified Ontology Tool Evidence (JSON):\n${JSON.stringify(evidenceForLlm)}`
    }
  ];

  let fullAnswer = '';
  try {
    const stream = await state.engine.chat.completions.create({
      messages: synthMessages,
      temperature: 0.2,
      max_tokens: 650,
      stream: true
    });
    for await (const chunk of stream) {
      const delta = chunk?.choices?.[0]?.delta?.content || '';
      if (delta) {
        fullAnswer += delta;
        if (onStreamMarkdown) {
          onStreamMarkdown(fullAnswer);
        }
      }
    }
  } catch (streamErr) {
    console.warn('WebLLM stream fallback to non-stream:', formatWebLlmError(streamErr));
    const syncResp = await state.engine.chat.completions.create({
      messages: synthMessages,
      temperature: 0.2,
      max_tokens: 650
    });
    fullAnswer = syncResp?.choices?.[0]?.message?.content || '';
  }

  const totalMs = Math.round(performance.now() - t0);
  return {
    ok: true,
    mode: 'webllm_gpu',
    model: getWebLlmState().shortModelName,
    answer: fullAnswer || 'Completed local WebGPU Ontology analysis.',
    trace,
    nodes_visited: Array.from(nodesSet),
    edges_visited: Array.from(edgesSet),
    total_latency_ms: totalMs
  };
}
