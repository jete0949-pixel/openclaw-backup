const http = require('http');
const fs = require('fs');
const path = require('path');

(async () => {
  const targets = await new Promise((resolve, reject) => {
    http.get('http://127.0.0.1:18800/json/list', res => {
      let d = ''; res.on('data', c => d += c);
      res.on('end', () => resolve(JSON.parse(d)));
    });
  });
  // Use the main page, not iframe
  const page = targets.find(t => t.type === 'page');
  if (!page) { console.log('no page found'); console.log(targets.map(t=>t.type+' '+t.url).join('\n')); return; }
  console.log('Connecting to:', page.url);
  
  const wsUrl = page.webSocketDebuggerUrl;
  console.log('WS URL:', wsUrl);
  const ws = new WebSocket(wsUrl);
  ws.addEventListener('error', e => { console.error('WS error:', e.message); process.exit(1); });
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve);
    setTimeout(() => reject(new Error('WS open timeout')), 5000);
  });
  console.log('Connected');
  
  const send = (method, params={}) => new Promise((resolve, reject) => {
    const id = Math.random()*1e9|0;
    const timer = setTimeout(() => reject(new Error('CDP timeout for ' + method)), 10000);
    const handler = (evt) => {
      const msg = JSON.parse(evt.data);
      if (msg.id === id) { clearTimeout(timer); ws.removeEventListener('message', handler); resolve(msg.result); }
    };
    ws.addEventListener('message', handler);
    ws.send(JSON.stringify({ id, method, params }));
  });
  
  const result = await send('Page.captureScreenshot', { format: 'png' });
  const outFile = path.join(__dirname, 'screenshot.png');
  fs.writeFileSync(outFile, Buffer.from(result.data, 'base64'));
  console.log('Screenshot saved to', outFile);
  ws.close();
})();
