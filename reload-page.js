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

function cdpSend(wsUrl, method, params = {}) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => { ws.close(); reject(new Error('timeout')); }, 15000);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({ id: 1, method, params }));
    });
    ws.addEventListener('message', (evt) => {
      clearTimeout(timer);
      ws.close();
      resolve(JSON.parse(evt.data));
    });
    ws.addEventListener('error', (e) => { clearTimeout(timer); reject(e); });
  });
}

(async () => {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
  const page = targets.find(t => t.type === 'page' && t.url.includes('beautiful-people'));
  if (!page) { console.log('no page'); return; }
  
  console.log('Reloading page...');
  await cdpSend(page.webSocketDebuggerUrl, 'Page.reload', { ignoreCache: false });
  console.log('Page reload triggered. Wait for it to load...');
})();
