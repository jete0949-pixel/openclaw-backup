// Inspect iframe DOM to find where generated images live
const http = require('http');
const CDP_PORT = 18800;

http.get(`http://127.0.0.1:${CDP_PORT}/json/list`, r => {
  let d = ''; r.on('data', c => d += c); r.on('end', () => {
    const targets = JSON.parse(d);
    const iframe = targets.find(t => t.type === 'iframe' && t.url.includes('beautiful-people'));
    if (!iframe) { console.log('no iframe'); return; }
    
    const ws = new WebSocket(iframe.webSocketDebuggerUrl);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: {
        expression: `(function(){
          const all = document.querySelectorAll('img, canvas, [style*="background"], video, svg');
          const res = [];
          all.forEach(el => {
            const tag = el.tagName;
            const w = el.naturalWidth || el.width || el.offsetWidth || 0;
            const h = el.naturalHeight || el.height || el.offsetHeight || 0;
            const src = (el.src || '').substring(0, 120);
            const bg = (el.style.backgroundImage || '').substring(0, 120);
            const cls = (el.className || '').substring(0, 60);
            const id = (el.id || '').substring(0, 40);
            if (w > 50 || h > 50 || src || bg) 
              res.push(tag + ' ' + w + 'x' + h + ' id=' + id + ' cls=' + cls + ' src=' + src + ' bg=' + bg);
          });
          // Also check for blob URLs or data URLs in any element
          const allEls = document.querySelectorAll('[src*="blob:"], [src*="data:image"]');
          allEls.forEach(el => {
            res.push('BLOB/DATA: ' + el.tagName + ' src=' + (el.src||'').substring(0,120));
          });
          return res.join('\\n');
        })()`,
        returnByValue: true
      }}));
    });
    ws.addEventListener('message', evt => {
      const msg = JSON.parse(evt.data);
      if (msg.id === 1) {
        console.log('=== ELEMENTS FOUND ===');
        console.log(msg.result.result.value || '(empty)');
        
        // Also get total element count and body HTML snippet
        ws.send(JSON.stringify({ id: 2, method: 'Runtime.evaluate', params: {
          expression: `document.querySelectorAll('*').length + ' elements total. Body children: ' + document.body.children.length + '. First 2000 chars: ' + document.body.innerHTML.substring(0, 2000)`,
          returnByValue: true
        }}));
      }
      if (msg.id === 2) {
        console.log('\n=== BODY OVERVIEW ===');
        console.log(msg.result.result.value);
        ws.close();
      }
    });
  });
}).on('error', e => console.log('err:', e.message));
