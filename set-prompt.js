/**
 * set-prompt.js
 * ใช้ CDP inject prompt ลง textarea ใน perchance iframe
 * Usage: node set-prompt.js "your prompt here"
 */
const http = require('http');
const CDP_PORT = 18800;
const prompt = process.argv[2] || '';

if (!prompt) {
  console.error('Usage: node set-prompt.js "your prompt"');
  process.exit(1);
}

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => { try { resolve(JSON.parse(data)); } catch(e) { reject(e); } });
      res.on('error', reject);
    });
  });
}

function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => { ws.close(); reject(new Error('CDP timeout')); }, 8000);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression, returnByValue: true } }));
    });
    ws.addEventListener('message', (evt) => {
      clearTimeout(timer);
      ws.close();
      const msg = JSON.parse(evt.data);
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result);
    });
    ws.addEventListener('error', (e) => { clearTimeout(timer); reject(e); });
  });
}

async function main() {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);

  // Try to find perchance iframe as separate target first
  const iframeTarget = targets.find(t =>
    t.url && t.url.includes('perchance.org') && t.type === 'iframe'
  );

  const mainTarget = targets.find(t =>
    t.url && t.url.includes('perchance.org') && t.type !== 'iframe'
  );

  if (!mainTarget && !iframeTarget) {
    console.error('ERROR: No perchance.org page found. Navigate to perchance first.');
    process.exit(1);
  }

  const expr = `
    (function() {
      const ta = document.querySelector('textarea');
      if (!ta) return 'ERROR: no textarea found';

      // Clear all existing intervals
      const highestId = setInterval(() => {}, 99999);
      for (let i = 0; i <= highestId; i++) clearInterval(i);

      // Override setInterval so page can't create new rotation intervals
      window._origSetInterval = window.setInterval;
      window.setInterval = function(fn, delay) {
        // Allow intervals with delay > 5000ms (UI/legit stuff), block prompt rotation (usually fast)
        if (delay < 5000) return 0;
        return window._origSetInterval(fn, delay);
      };

      // Set value
      const nativeInputValueSetter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
      nativeInputValueSetter.call(ta, ${JSON.stringify(prompt)});
      ta.dispatchEvent(new Event('input', { bubbles: true }));
      ta.dispatchEvent(new Event('change', { bubbles: true }));

      // Lock the value with defineProperty
      let locked = ${JSON.stringify(prompt)};
      Object.defineProperty(ta, 'value', {
        get: () => locked,
        set: (v) => { /* ignore external sets */ },
        configurable: true
      });

      return 'OK: ' + locked.substring(0, 80);
    })()
  `;

  // Try iframe target first (direct access, no cross-origin restriction)
  if (iframeTarget) {
    try {
      const result = await cdpEval(iframeTarget.webSocketDebuggerUrl, expr);
      console.log('iframe result:', result);
      if (result && result.result && result.result.value && result.result.value.startsWith('OK')) {
        console.log('SUCCESS');
        return;
      }
    } catch(e) {
      console.log('iframe CDP failed:', e.message, '- trying main page...');
    }
  }

  // Fallback: try from main page (may fail if cross-origin)
  if (mainTarget) {
    const parentExpr = `
      (function() {
        const iframe = document.querySelector('#outputIframeEl');
        if (!iframe) return 'ERROR: no #outputIframeEl';
        try {
          const doc = iframe.contentDocument;
          const ta = doc.querySelector('textarea');
          if (!ta) return 'ERROR: no textarea in iframe';
          ta.value = ${JSON.stringify(prompt)};
          ta.dispatchEvent(new Event('input', { bubbles: true }));
          ta.dispatchEvent(new Event('change', { bubbles: true }));
          return 'OK: ' + ta.value.substring(0, 80);
        } catch(e) {
          return 'CROSS-ORIGIN: ' + e.message;
        }
      })()
    `;
    const result = await cdpEval(mainTarget.webSocketDebuggerUrl, parentExpr);
    console.log('main page result:', result);
  }
}

main().catch(err => { console.error('FATAL:', err.message); process.exit(1); });
