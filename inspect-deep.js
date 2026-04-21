/**
 * inspect-deep.js — Find individual image data in beautiful-people iframe
 */
const http = require('http');
const CDP_PORT = 18800;

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, res => {
      let d = ''; res.on('data', c => d += c);
      res.on('end', () => { try { resolve(JSON.parse(d)); } catch (e) { reject(e); } });
    });
  });
}

function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => { ws.close(); reject(new Error('timeout')); }, 15000);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression, returnByValue: true } }));
    });
    ws.addEventListener('message', (evt) => {
      clearTimeout(timer); ws.close();
      const msg = JSON.parse(evt.data);
      resolve(msg.result);
    });
    ws.addEventListener('error', e => { clearTimeout(timer); reject(e); });
  });
}

async function main() {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
  const iframe = targets.find(t => t.url && t.url.includes('beautiful-people') && t.type === 'iframe');
  if (!iframe) { console.log('no iframe'); return; }

  const expr = `
    (function(){
      const info = {};

      // 1) Check common variable names
      const checkVars = ['images','generatedImages','outputImages','imageUrls',
        'imageDataUrls','results','generatedResults','imageList','allImages',
        'currentImages','savedImages','imageBlobs','canvasImages','thumbnails',
        'galleryImages','outputImageUrls','blobUrls','numImages','imageCount',
        'numOutputImages','outputImageElements'];
      for(const v of checkVars) {
        if(window[v] !== undefined) info[v] = typeof window[v] + ' ' + (Array.isArray(window[v]) ? 'len='+window[v].length : String(window[v]).substring(0,100));
      }

      // 2) Check common functions
      const checkFns = ['saveImage','downloadImage','getImageUrl','getImageData',
        'exportImage','generate','createImage','renderImage','downloadAll',
        'saveAll','getOutput','getResults'];
      for(const f of checkFns) {
        if(typeof window[f] === 'function') info['fn_'+f] = 'exists';
      }

      // 3) Look for arrays on window that might hold image data
      for(const key of Object.keys(window)) {
        try {
          const val = window[key];
          if(Array.isArray(val) && val.length >= 2 && val.length <= 20) {
            const first = val[0];
            if(typeof first === 'string' && (first.startsWith('data:') || first.startsWith('blob:') || first.startsWith('http'))) {
              info['arr_'+key] = 'len='+val.length+' first='+first.substring(0,100);
            } else if(first && first.tagName) {
              info['arr_'+key] = 'len='+val.length+' tag='+first.tagName;
            }
          }
        } catch(e) {}
      }

      // 4) Check output-container children and structure
      const oc = document.getElementById('output-container');
      if(oc) {
        info.outputContainer_children = oc.children.length;
        info.outputContainer_html_snippet = oc.innerHTML.substring(0, 500);
      }

      // 5) Check for ImageData on canvases
      const canvases = document.querySelectorAll('canvas');
      info.canvas_count = canvases.length;
      canvases.forEach((c,i) => {
        info['canvas_'+i] = c.width+'x'+c.height+' parent='+
          (c.parentElement ? c.parentElement.id || c.parentElement.tagName : 'none');
      });

      // 6) Look for variables with 'image' or 'img' in name (case insensitive)
      for(const key of Object.keys(window)) {
        if(/image|img|output|result|generat/i.test(key) && typeof window[key] !== 'function') {
          try {
            const val = window[key];
            if(val !== null && val !== undefined && typeof val !== 'boolean' && typeof val !== 'number') {
              const str = JSON.stringify(val);
              if(str && str.length > 2 && str.length < 5000) {
                info['var_'+key] = str.substring(0,200);
              } else if(str && str.length >= 5000) {
                info['var_'+key] = typeof val + ' len=' + str.length;
              }
            } else if(typeof val === 'number') {
              info['var_'+key] = val;
            }
          } catch(e) {
            info['var_'+key] = typeof window[key] + ' (not serializable)';
          }
        }
      }

      return JSON.stringify(info, null, 2);
    })()
  `;

  const r = await cdpEval(iframe.webSocketDebuggerUrl, expr);
  console.log(r.result.value);
}

main().catch(e => console.error(e.message));
