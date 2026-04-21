const http = require('http');
const CDP_PORT = 18800;

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => resolve(JSON.parse(data)));
    });
  });
}

function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => { ws.close(); reject(new Error('CDP timeout')); }, 10000);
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

(async () => {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
  const iframe = targets.find(t => t.url && t.url.includes('beautiful-people') && t.type === 'iframe');
  if (!iframe) { console.log('no iframe'); return; }

  const r = await cdpEval(iframe.webSocketDebuggerUrl, `
    (function() {
      // Find and click the generate button
      const btns = Array.from(document.querySelectorAll('button'));
      const genBtn = btns.find(b => b.textContent.trim().toLowerCase() === 'generate');
      if (!genBtn) return 'ERROR: no generate button found';
      genBtn.click();
      return 'OK: clicked generate button';
    })()
  `);
  console.log(r.result.value);
})();
