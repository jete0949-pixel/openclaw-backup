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

  // Check current state: what does generate button look like, are images loading?
  const r = await cdpEval(iframe.webSocketDebuggerUrl, `JSON.stringify({
    generateBtn: document.querySelector('button')?.textContent?.trim(),
    allBtnTexts: Array.from(document.querySelectorAll('button')).slice(0,5).map(b=>b.textContent.trim()),
    imageCount: document.querySelectorAll('img').length,
    outputDiv: document.querySelector('#output')?.innerHTML?.substring(0,200) || 'no #output',
    promptTA: document.getElementById('promptControllerTextarea')?.value?.substring(0,80) || 'N/A',
    windowPrompt: typeof window.prompt === 'string' ? window.prompt.substring(0,80) : typeof window.prompt,
    generateBtnAll: Array.from(document.querySelectorAll('button')).filter(b=>b.textContent.trim().toLowerCase().includes('generat')).map(b=>({text:b.textContent.trim(),id:b.id,cls:b.className}))
  })`);
  console.log(JSON.stringify(JSON.parse(r.result.value), null, 2));
})();
