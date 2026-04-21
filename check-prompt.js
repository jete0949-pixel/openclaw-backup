const http = require('http');
function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => { ws.close(); reject(new Error('timeout')); }, 10000);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression, returnByValue: true } }));
    });
    ws.addEventListener('message', evt => {
      clearTimeout(timer);
      const msg = JSON.parse(evt.data);
      ws.close();
      resolve(msg.result);
    });
    ws.addEventListener('error', e => { clearTimeout(timer); reject(e); });
  });
}
(async () => {
  const targets = await new Promise((resolve, reject) => {
    http.get('http://127.0.0.1:18800/json/list', res => {
      let d = ''; res.on('data', c => d += c);
      res.on('end', () => resolve(JSON.parse(d)));
    });
  });
  const iframe = targets.find(t => t.type === 'iframe' && t.url.includes('beautiful-people'));
  if (!iframe) { console.log('no iframe'); return; }
  const r = await cdpEval(iframe.webSocketDebuggerUrl, `JSON.stringify({
    storyprompt: document.getElementById('storypromptControllerTextarea').value.substring(0,150),
    promptController: document.getElementById('promptControllerTextarea').value.substring(0,150),
    windowPrompt: typeof window.prompt === 'string' ? window.prompt.substring(0,150) : typeof window.prompt
  })`);
  console.log(r.result.value);
})();
