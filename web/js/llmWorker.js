// Dedicated Web Worker for @mlc-ai/web-llm
// Buffers any early messages arriving while the ESM bundle downloads, then forwards to handler.onmessage(msg)
const pendingMessages = [];
let handler = null;

self.onmessage = (msg) => {
  if (handler) {
    handler.onmessage(msg);
  } else {
    pendingMessages.push(msg);
  }
};

import('https://esm.run/@mlc-ai/web-llm')
  .then(({ WebWorkerMLCEngineHandler }) => {
    handler = new WebWorkerMLCEngineHandler();
    while (pendingMessages.length > 0) {
      handler.onmessage(pendingMessages.shift());
    }
  })
  .catch((err) => {
    console.error('WebLLM Worker import error:', err);
    self.postMessage({ kind: 'init', uuid: '', content: String(err) });
  });
