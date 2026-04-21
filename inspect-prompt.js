const http = require('http');
const CDP_PORT = 18800;

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, res => {
      let d = ''; res.on('data', c => d += c);
      res.on('end', () => { try { resolve(JSON.parse(d)); } catch(e) { reject(e); } });
    });
  });
}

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

async function main() {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
  const iframe = targets.find(t => t.type === 'iframe' && t.url.includes('beautiful-people'));
  if (!iframe) { console.log('ERROR: no beautiful-people iframe'); process.exit(1); }

  const code = `(function(){
    const results = {};
    
    // 1. Check textarea
    const ta = document.querySelector('textarea');
    results.textareaValue = ta ? ta.value.substring(0,300) : 'NO TEXTAREA';
    results.textareaCount = document.querySelectorAll('textarea').length;
    
    // 2. Check all textareas
    results.allTextareas = Array.from(document.querySelectorAll('textarea')).map(t => ({
      id: t.id, name: t.name, cls: t.className,
      val: t.value.substring(0,200),
      placeholder: (t.placeholder||'').substring(0,80)
    }));
    
    // 3. Check common global prompt variables
    const varNames = ['promptText','prompt','userPrompt','currentPrompt','textInput',
                      'promptValue','inputText','generationPrompt','customPrompt',
                      'promptEl','promptInput','text','description'];
    results.globalVars = {};
    for (const v of varNames) {
      try {
        const val = eval(v);
        if (val !== undefined && typeof val !== 'function') {
          results.globalVars[v] = String(val).substring(0,200);
        }
      } catch(e) {}
    }
    
    // 4. Find generate button and its behavior
    const allBtns = Array.from(document.querySelectorAll('button'));
    const genBtn = allBtns.find(b => {
      const t = b.textContent.toLowerCase();
      return t.includes('generate') || t.includes('✨') || t.includes('create');
    });
    results.generateBtn = genBtn ? {
      text: genBtn.textContent.trim().substring(0,100),
      onclick: genBtn.onclick ? genBtn.onclick.toString().substring(0,500) : 'none',
      id: genBtn.id,
      className: genBtn.className
    } : 'NOT FOUND';
    
    // 5. Search for data attributes or hidden inputs
    const hiddenInputs = Array.from(document.querySelectorAll('input[type=hidden]'));
    results.hiddenInputs = hiddenInputs.map(i => ({name:i.name, id:i.id, val:i.value.substring(0,100)}));
    
    // 6. Check if there's a Vue/React/Svelte component with state
    results.hasVue = !!document.querySelector('[data-v-app]') || !!document.querySelector('.__vue_app__');
    results.hasReact = !!document.querySelector('[data-reactroot]');
    
    // 7. Check for __vue__ on textarea
    if (ta && ta.__vue__) {
      results.vueData = 'has __vue__';
    }
    if (ta && ta._value !== undefined) {
      results.taInternalValue = String(ta._value).substring(0,200);
    }
    
    // 8. Look at script tags for clues about prompt handling
    const scripts = Array.from(document.querySelectorAll('script'));
    const inlineScripts = scripts.filter(s => !s.src && s.textContent.length > 0);
    results.inlineScriptCount = inlineScripts.length;
    
    // Search for 'prompt' or 'generate' in inline scripts
    for (const s of inlineScripts) {
      const text = s.textContent;
      if (text.includes('prompt') || text.includes('generate')) {
        // Find the relevant section
        const idx = text.indexOf('prompt');
        if (idx >= 0) {
          results.promptScriptSnippet = text.substring(Math.max(0,idx-100), idx+300);
          break;
        }
      }
    }
    
    // 9. Check for Perchance-specific globals
    const perchanceVars = ['oc','output','gen','generator','thread','channel'];
    results.perchanceGlobals = {};
    for (const v of perchanceVars) {
      try {
        const val = eval(v);
        if (val !== undefined) {
          results.perchanceGlobals[v] = typeof val === 'object' ? Object.keys(val).join(',') : String(val).substring(0,200);
        }
      } catch(e) {}
    }
    
    return JSON.stringify(results, null, 2);
  })()`;

  const result = await cdpEval(iframe.webSocketDebuggerUrl, code);
  console.log(result.result.value);
}

main().catch(e => { console.error('FATAL:', e.message); process.exit(1); });
