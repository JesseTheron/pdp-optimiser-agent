"""CSS and JS assets for dashboard.py — kept separate to stay under the 400-line limit."""


def _css() -> str:
    """Return inline <style> block for the dashboard."""
    return """<style>
*{box-sizing:border-box;margin:0;padding:0}
body{background:#0a0f1e;color:#e2e8f0;font-family:system-ui,sans-serif;padding:24px}
h1{color:#f0c040;font-size:1.6rem;margin-bottom:4px}
h2{color:#f0c040;font-size:1.1rem;margin:28px 0 12px}
.sub{color:#94a3b8;font-size:.85rem;margin-bottom:16px}
.analyse-bar{display:flex;gap:10px;margin-bottom:12px;align-items:center;flex-wrap:wrap}
.search-wrap{flex:1;min-width:280px;position:relative}
.search-wrap input{width:100%;background:#111827;border:1px solid #2d3f55;
  color:#e2e8f0;padding:9px 14px;border-radius:6px;font-size:.9rem;outline:none}
.search-wrap input:focus{border-color:#f0c040}
.search-wrap input::placeholder{color:#4b5563}
.suggestions{display:none;position:absolute;top:calc(100% + 4px);left:0;right:0;
  background:#111827;border:1px solid #2d3f55;border-radius:6px;z-index:100;
  max-height:260px;overflow-y:auto}
.sug-item{padding:9px 14px;cursor:pointer;font-size:.88rem;border-bottom:1px solid #1e2a3a}
.sug-item:last-child{border-bottom:none}
.sug-item:hover{background:#1e2a3a;color:#f0c040}
.analyse-bar button{background:#f0c040;color:#0a0f1e;border:none;padding:9px 18px;
  border-radius:6px;font-weight:700;font-size:.88rem;cursor:pointer;white-space:nowrap}
.analyse-bar button:hover:not(:disabled){background:#fbbf24}
.analyse-bar button:disabled{opacity:.45;cursor:not-allowed}
.srv-status{font-size:.75rem;white-space:nowrap}
.srv-status.connected{color:#22c55e}
.srv-status.offline{color:#f59e0b}
.run-log{background:#0d1117;border:1px solid #2d3f55;border-radius:6px;
  padding:12px 14px;margin-bottom:8px;font-family:monospace;font-size:.82rem;
  color:#e2e8f0;max-height:220px;overflow-y:auto;white-space:pre-wrap;word-break:break-all}
.run-log.run-ok{border-color:#22c55e}
.run-log.run-error{border-color:#ef4444;color:#fca5a5}
.report-link-btn{display:inline-block;background:#22c55e;color:#0a0f1e;padding:7px 16px;
  border-radius:6px;font-weight:700;font-size:.85rem;text-decoration:none;margin-bottom:18px}
.report-link-btn:hover{background:#16a34a;text-decoration:none}
.cards{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:8px}
.card{background:#111827;border-radius:8px;padding:16px 20px;min-width:140px;flex:1}
.card .num{font-size:2rem;font-weight:700;color:#f0c040}
.card .lbl{font-size:.78rem;color:#94a3b8;margin-top:2px}
.card.warn .num{color:#f59e0b}
.card.danger .num{color:#ef4444}
table{width:100%;border-collapse:collapse;font-size:.82rem}
th{background:#111827;color:#f0c040;padding:8px 10px;text-align:left;cursor:pointer;
   user-select:none;white-space:nowrap}
th:hover{background:#1e2a3a}
td{padding:7px 10px;border-bottom:1px solid #1e2a3a;vertical-align:middle}
tr:hover td{background:#0f1927}
#pt.rankings-collapsed tbody tr:nth-child(n+11){display:none}
.rankings-toggle{background:#111827;border:1px solid #2d3f55;color:#f0c040;
  border-radius:5px;padding:8px 14px;font-weight:800;font-size:.8rem;cursor:pointer;margin-top:10px}
.rankings-toggle:hover{background:#1e2a3a;border-color:#f0c040}
a{color:#60a5fa;text-decoration:none}
a:hover{text-decoration:underline}
.badge{display:inline-block;padding:2px 7px;border-radius:4px;font-size:.73rem;
       font-weight:600;white-space:nowrap}
.bar-wrap{background:#1e2a3a;border-radius:3px;height:8px;width:80px;display:inline-block;
          vertical-align:middle;margin-right:6px}
.bar{height:8px;border-radius:3px;background:#f0c040}
.gap-icon{width:15px;height:15px;stroke:currentColor;stroke-width:1.5;fill:none;
          vertical-align:middle;margin-right:3px;color:#64748b;display:inline-block}
.icon-gap{display:inline-block;vertical-align:middle}
code{background:#1e2a3a;padding:2px 6px;border-radius:4px;font-size:.8rem;cursor:pointer}
code:hover{background:#2d3f55}
.run-product-btn{background:#f0c040;color:#0a0f1e;border:none;border-radius:5px;
  padding:5px 12px;font-weight:800;font-size:.78rem;cursor:pointer;white-space:nowrap}
.run-product-btn:hover{background:#fbbf24}
.run-product-btn:disabled{opacity:.5;cursor:not-allowed}
.dim{color:#94a3b8;font-size:.78rem}
.note{background:#111827;border-left:3px solid #f0c040;padding:10px 14px;
      border-radius:0 6px 6px 0;font-size:.82rem;color:#94a3b8;margin:12px 0}
.placeholder{opacity:.4;pointer-events:none}
.ph-lbl{font-size:.73rem;font-style:italic}
.section{margin-bottom:36px}
.svgwrap{background:#111827;border-radius:8px;padding:16px;overflow:auto}
</style>"""


def _js() -> str:
    """Return inline <script> block for sorting, autocomplete, server ping, and analysis runner."""
    return r"""<script>
function sortTable(tblId,col,num){
  const t=document.getElementById(tblId),b=t.querySelector('tbody');
  const rows=[...b.rows];
  const asc=t.dataset.col==col&&t.dataset.dir=='asc';
  rows.sort((a,b)=>{
    let av=a.cells[col].dataset.val??a.cells[col].textContent.trim();
    let bv=b.cells[col].dataset.val??b.cells[col].textContent.trim();
    if(num){av=parseFloat(av)||0;bv=parseFloat(bv)||0;}
    return asc?(av>bv?1:-1):(av<bv?1:-1);
  });
  rows.forEach(r=>b.appendChild(r));
  t.dataset.col=col;t.dataset.dir=asc?'desc':'asc';
  if(t.id==='pt')applyRankingsCollapse();
}

function applyRankingsCollapse(){
  const t=document.getElementById('pt');
  const btn=document.getElementById('rankings-toggle');
  if(!t||!btn)return;
  const collapsed=t.dataset.collapsed!=='false';
  t.classList.toggle('rankings-collapsed',collapsed);
  btn.textContent=collapsed?'Show all '+t.tBodies[0].rows.length+' products':'Show top 10 products';
}

function toggleRankings(){
  const t=document.getElementById('pt');
  if(!t)return;
  t.dataset.collapsed=t.dataset.collapsed==='false'?'true':'false';
  applyRankingsCollapse();
}

document.querySelectorAll('code').forEach(el=>{
  el.title='Click to copy';
  el.addEventListener('click',()=>{
    navigator.clipboard&&navigator.clipboard.writeText(el.textContent);
    const orig=el.textContent;
    el.textContent='Copied!';setTimeout(()=>el.textContent=orig,1200);
  });
});

document.addEventListener('click',e=>{
  const btn=e.target.closest('.run-product-btn');
  if(!btn)return;
  const url=btn.dataset.url;
  if(!url)return;
  _input.value=url;
  _sug.style.display='none';
  document.querySelector('.analyse-bar')?.scrollIntoView({behavior:'smooth',block:'center'});
  _input.focus();
  runAnalyse();
});

// Server connectivity check on load
window.addEventListener('DOMContentLoaded',()=>{
  const s=document.getElementById('srv-status');
  fetch('/health').then(r=>r.json()).then(()=>{
    s.textContent='Connected';s.className='srv-status connected';
  }).catch(()=>{
    s.textContent='Server offline - run: python run.py --dashboard';
    s.className='srv-status offline';
  });
});

// Autocomplete — searches PRODUCTS array injected by generate_dashboard()
const _input=document.getElementById('pdp-url');
const _sug=document.getElementById('suggestions');

function selectProduct(url){
  _input.value=url;
  _sug.style.display='none';
  runAnalyse();
}

function renderSuggestions(matches){
  _sug.innerHTML='';
  matches.forEach(p=>{
    const item=document.createElement('div');
    item.className='sug-item';
    item.textContent=p.name;
    item.dataset.url=p.url;
    item.addEventListener('click',()=>selectProduct(item.dataset.url));
    _sug.appendChild(item);
  });
  _sug.style.display='block';
}

_input.addEventListener('input',function(){
  const val=this.value.trim();
  if(val.startsWith('http')||val.length<3){_sug.style.display='none';return;}
  const lower=val.toLowerCase();
  const list=typeof PRODUCTS!=='undefined'?PRODUCTS:[];
  const matches=list.filter(p=>p.name.toLowerCase().includes(lower)).slice(0,8);
  if(!matches.length){_sug.style.display='none';return;}
  renderSuggestions(matches);
});

_input.addEventListener('keydown',function(e){
  if(e.key==='Escape'){_sug.style.display='none';return;}
  if(e.key==='Enter'){
    const val=this.value.trim();
    if(val.startsWith('http')){runAnalyse();return;}
    const lower=val.toLowerCase();
    const list=typeof PRODUCTS!=='undefined'?PRODUCTS:[];
    const match=list.find(p=>p.name.toLowerCase().includes(lower));
    if(match)selectProduct(match.url);
  }
});

document.addEventListener('click',e=>{
  if(!e.target.closest('.search-wrap'))_sug.style.display='none';
});

async function runAnalyse(){
  const url=_input.value.trim();
  const log=document.getElementById('run-log');
  const link=document.getElementById('report-link');
  const btn=document.getElementById('analyse-btn');
  _sug.style.display='none';
  link.style.display='none';
  if(!url){log.style.display='none';return;}
  if(!url.includes('theproteinworks.com')){
    log.style.display='block';log.className='run-log run-error';
    log.textContent='Paste a theproteinworks.com URL or select a product from the dropdown.';return;
  }
  log.style.display='block';log.className='run-log';
  log.textContent='Connecting to analysis server...\n';
  btn.disabled=true;
  let reportPath=null;
  try{
    const res=await fetch('/run',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({url})
    });
    if(!res.ok)throw new Error('Server returned '+res.status);
    const {job_id}=await res.json();
    log.textContent='Running analysis... this may take 2-5 min.\n';
    const es=new EventSource('/stream/'+job_id);
    es.onmessage=(e)=>{
      if(e.data.startsWith('__done__:')){
        es.close();btn.disabled=false;
        const rc=parseInt(e.data.split(':')[1]);
        if(rc===0){
          log.textContent+='\nDone.';log.className='run-log run-ok';
          if(reportPath){
            document.getElementById('report-anchor').href=reportPath;
            link.style.display='block';
          }
        }else{
          log.textContent+='\nPipeline exited with an error.';log.className='run-log run-error';
        }
      }else{
        if(e.data.includes('Report saved to ')){
          reportPath='/'+e.data.split('Report saved to ')[1].trim();
        }
        log.textContent+=e.data+'\n';log.scrollTop=log.scrollHeight;
      }
    };
    es.onerror=()=>{es.close();btn.disabled=false;log.textContent+='\nStream closed.\n';};
  }catch(err){
    log.style.display='block';log.className='run-log run-error';
    log.textContent='Cannot reach the analysis server.\nMake sure you opened this via: python run.py --dashboard';
    btn.disabled=false;
  }
}
</script>"""
