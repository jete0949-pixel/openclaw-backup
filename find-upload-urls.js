const http = require('http');

const CDP_PORT = 18800;

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, (res) => {
      let data = '';
      res.on('data', (chunk) => (data += chunk));
      res.on('end', () => {
        try {
          resolve(JSON.parse(data));
        } catch (e) {
          reject(e);
        }
      });
      res.on('error', reject);
    }).on('error', reject);
  });
}

function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => {
      ws.close();
      reject(new Error('CDP timeout'));
    }, 25000);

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

    ws.addEventListener('error', (e) => {
      clearTimeout(timer);
      reject(e);
    });
  });
}

(async () => {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
  const iframe = targets.find((t) => t.type === 'iframe' && t.url.includes('beautiful-people'));
  if (!iframe) {
    console.error('no beautiful iframe target');
    process.exit(1);
  }

  const expr = `
    (function () {
      const found = new Set();
      const maxDepth = 3;
      const seen = new WeakSet();

      function addString(s) {
        if (typeof s !== 'string') return;
        const m = s.match(/https?:\\/\\/[^\\s\"']+/g);
        if (!m) return;
        for (const u of m) {
          if (/aigc\\.uploads\\.dev|\\.(png|jpg|jpeg|webp)(\\?|$)/i.test(u)) {
            found.add(u);
          }
        }
      }

      function walk(v, depth) {
        if (depth > maxDepth || v == null) return;
        const t = typeof v;
        if (t === 'string') {
          addString(v);
          return;
        }
        if (t !== 'object' && t !== 'function') return;
        if (seen.has(v)) return;
        seen.add(v);

        try {
          if (Array.isArray(v)) {
            for (const item of v.slice(0, 200)) walk(item, depth + 1);
          } else {
            const keys = Object.keys(v).slice(0, 200);
            for (const k of keys) {
              addString(k);
              let val;
              try { val = v[k]; } catch (e) { continue; }
              walk(val, depth + 1);
            }
          }
        } catch (e) {}
      }

      // search known roots
      walk(window, 0);
      try { walk(window.root, 0); } catch (e) {}
      try { walk(window.PERCH, 0); } catch (e) {}

      // search script contents for URLs
      document.querySelectorAll('script').forEach((s) => addString(s.textContent || ''));

      return JSON.stringify({ count: found.size, urls: Array.from(found).slice(0, 200) });
    })();
  `;

  const result = await cdpEval(iframe.webSocketDebuggerUrl, expr);
  console.log(result.result.value);
})();
