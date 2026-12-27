const $=id=>document.getElementById(id);
let selected=null,rows=[],page=0,tab='chat',loading=false;
const PAGE_SIZE=12;
let opsKey=sessionStorage.getItem('rescueOpsKey')||'';
let tenantKey='';
const labels={CUSTOMER_NOT_REACHABLE:'Unreachable',ADDRESS_ISSUE:'Address issue',COD_NOT_READY:'COD not ready',CUSTOMER_REFUSED:'Refused',FUTURE_DELIVERY_REQUESTED:'Future delivery'};
const statuses={active:'Active',resolved:'Resolved',human:'Human queue',pending:'Pending write',returned:'RTO',opted_out:'Opted out',closed:'Closed'};
const languages={en:'English',hinglish:'Hinglish',hi:'Hindi',ta:'Tamil'};
function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function formatTime(t){return t?new Date(t*1000).toLocaleString('en-IN',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',hour12:true}):'—';}
function pretty(v){return String(v||'').replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());}
function pill(s){return '<span class="pill '+esc(s)+'">'+esc(statuses[s]||s)+'</span>';}
async function api(path,opts={}){
 const res=await fetch(path,{...opts,headers:{'Content-Type':'application/json','X-Ops-Key':opsKey,...opts.headers}});
 if(!res.ok){let detail;try{detail=(await res.json()).detail}catch{};throw new Error(typeof detail==='string'?detail:'Request failed ('+res.status+')');}
 return res.json();
}
function notice(message){$('notice').textContent=message;$('notice').hidden=!message;}
function show(view){
 $('settings').hidden=view!=='settings';$('dashboard').hidden=view==='settings';
 document.querySelectorAll('.nav').forEach(b=>b.classList.toggle('active',b.dataset.view===view));
 if(view==='queue'){$('status').value='human';page=0;refresh()}
 if(view==='dashboard'&&$('status').value==='human'){$('status').value='';page=0;refresh()}
}
document.querySelectorAll('.nav').forEach(b=>b.addEventListener('click',()=>show(b.dataset.view)));
$('authBtn').onclick=()=>{show('settings');$('opsKey').focus()};
$('emptySetup').onclick=()=>show('settings');
$('refreshBtn').onclick=()=>refresh();
$('opsKey').value=opsKey;
$('saveOps').onclick=()=>{opsKey=$('opsKey').value.trim();sessionStorage.setItem('rescueOpsKey',opsKey);show('dashboard');refresh()};
async function refresh(){
 if(loading)return;loading=true;
 try{
  const q=new URLSearchParams();for(const id of ['status','reason','language','search'])if($(id).value.trim())q.set(id,$(id).value.trim());
  const [data,m]=await Promise.all([api('/api/ops/conversations?'+q),api('/api/ops/metrics')]);
  rows=data.conversations;
  $('contacted').textContent=m.contacted;$('resolved').textContent=m.resolved;$('rescuedPct').textContent=m.rescued_pct.toFixed(1)+'%';
  $('rescuedCount').textContent=m.rescued+' confirmed TMS changes';$('median').textContent=m.median_minutes.toFixed(1)+'m';
  $('humanQueue').textContent=m.human_queue;$('queueCount').textContent=m.human_queue;
  $('syncLabel').textContent=data.sync.running?'Syncing…':data.sync.error?'Sync issue':'Ready';
  page=Math.min(page,Math.max(0,Math.ceil(rows.length/PAGE_SIZE)-1));renderRows();notice('');
  if(selected)await detail(selected,true);
 }catch(e){notice(e.message+(e.message.includes('token')?' — open Access to enter the token.':''));}finally{loading=false;}
}
function renderRows(){
 const start=page*PAGE_SIZE,shown=rows.slice(start,start+PAGE_SIZE);
 $('rows').innerHTML=shown.map(r=>'<tr tabindex="0" data-id="'+esc(r.id)+'" class="'+(r.id===selected?'selected':'')+'"><td><span class="shipment-id">'+esc(r.awb)+'</span><span class="row-brand">'+esc(r.brand)+' · '+esc(languages[r.language]||r.language)+'</span></td><td>'+esc(labels[r.reason]||pretty(r.reason))+'</td><td>'+pill(r.status)+'</td><td>'+esc(formatTime(r.updated))+'</td><td>›</td></tr>').join('');
 document.querySelectorAll('tr[data-id]').forEach(tr=>{tr.onclick=()=>detail(tr.dataset.id);tr.onkeydown=e=>{if(e.key==='Enter')detail(tr.dataset.id)}});
 $('empty').hidden=rows.length>0;$('countLabel').textContent=rows.length+' conversations';
 $('pageLabel').textContent=rows.length?String(start+1)+'–'+Math.min(start+PAGE_SIZE,rows.length)+' of '+rows.length:'0 shipments';
 $('prevPage').disabled=page===0;$('nextPage').disabled=(page+1)*PAGE_SIZE>=rows.length;
}
$('prevPage').onclick=()=>{page--;renderRows()};$('nextPage').onclick=()=>{page++;renderRows()};
for(const id of ['status','reason','language'])$(id).onchange=()=>{page=0;refresh()};
let searchTimer;$('search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{page=0;refresh()},250)};
async function detail(id,quiet=false){
 try{
  if(quiet&&document.activeElement?.id==='operatorText')return;
  selected=id;const d=await api('/api/ops/conversations/'+id),c=d.conversation;renderRows();
  const previous=$('detail').querySelector('.transcript');const scrollBottom=!previous||previous.scrollHeight-previous.scrollTop-previous.clientHeight<35;
  const previousScroll=previous?.scrollTop||0;
  const canTake=!['opted_out','resolved','returned','closed'].includes(c.status);
  const body=tab==='chat'?'<div class="transcript">'+d.messages.map(m=>'<div class="chat-bubble '+esc(m.sender)+'">'+esc(m.text)+'<div class="bubble-meta"><span>'+esc(pretty(m.sender))+'</span><span>'+esc(formatTime(m.created))+'</span></div></div>').join('')+'</div>':
  '<div class="timeline-list">'+d.timeline.map(e=>'<div class="timeline-item"><strong>'+esc(pretty(e.event))+'</strong><small>'+esc(formatTime(e.created))+'</small><p>'+esc(e.detail)+'</p></div>').join('')+'</div>';
  $('detail').innerHTML='<div class="detail-header"><h2>'+esc(c.awb)+'</h2><div class="detail-meta">'+pill(c.status)+'<span>'+esc(c.brand)+'</span><span>•</span><span>'+esc(labels[c.reason])+'</span><span>•</span><span>'+esc(languages[c.language])+'</span></div>'+(c.outcome?'<p class="subtle">Outcome: <strong>'+esc(pretty(c.outcome))+'</strong></p>':'')+'<div class="detail-actions"><a class="btn secondary" target="_blank" rel="noreferrer" href="/chat/'+esc(id)+'">Open customer chat ↗</a>'+(canTake?'<button id="takeoverBtn" class="btn '+(c.takeover?'secondary':'primary')+'">'+(c.takeover?'Resume agent':'Take over')+'</button>':'')+'</div></div><div class="tabs"><button class="tab '+(tab==='chat'?'active':'')+'" id="chatTab">Conversation</button><button class="tab '+(tab==='timeline'?'active':'')+'" id="timelineTab">Timeline</button></div>'+body+(c.takeover&&canTake&&tab==='chat'?'<form class="operator-box" id="operatorForm"><input id="operatorText" required maxlength="3000" placeholder="Reply as operator"><button class="btn primary">Send</button></form>':'');
  const transcript=$('detail').querySelector('.transcript');if(transcript)transcript.scrollTop=scrollBottom?transcript.scrollHeight:previousScroll;
  $('chatTab').onclick=()=>{tab='chat';detail(id)};$('timelineTab').onclick=()=>{tab='timeline';detail(id)};
  if($('takeoverBtn'))$('takeoverBtn').onclick=async()=>{try{await api('/api/ops/conversations/'+id+'/takeover',{method:'POST',body:JSON.stringify({enabled:!c.takeover})});refresh()}catch(e){notice(e.message)}};
  if($('operatorForm'))$('operatorForm').onsubmit=async e=>{e.preventDefault();const text=$('operatorText').value.trim();if(!text)return;try{await api('/api/ops/conversations/'+id+'/messages',{method:'POST',body:JSON.stringify({text})});$('operatorText').value='';await detail(id)}catch(e){notice(e.message)}};
 }catch(e){if(!quiet)notice(e.message)}
}
$('newDemoBtn').onclick=()=>{$('demoKey').value=tenantKey;$('demoError').textContent='';$('demoDialog').showModal()};
$('createDemo').onclick=async()=>{
 const btn=$('createDemo');btn.disabled=true;btn.textContent='Creating…';$('demoError').textContent='';
 try{
  tenantKey=$('demoKey').value.trim()||tenantKey;
  const d=await api('/api/ops/demo',{method:'POST',body:JSON.stringify({tms_api_key:tenantKey||null,reason_code:$('demoReason').value,language:$('demoLang').value})});
  $('demoDialog').close();selected=d.id;await refresh();await detail(d.id);
 }catch(e){$('demoError').textContent=e.message}finally{btn.disabled=false;btn.textContent='Create shipment'}
};
$('importBtn').onclick=async()=>{
 const btn=$('importBtn');btn.disabled=true;btn.textContent='Importing…';tenantKey=$('tenantKey').value.trim()||tenantKey;
 try{const d=await api('/api/ops/import',{method:'POST',body:JSON.stringify({tms_api_key:tenantKey||null,limit:Number($('importLimit').value)})});show('dashboard');await refresh();notice('Imported '+d.imported+' new conversations.')}
 catch(e){alert(e.message)}finally{btn.disabled=false;btn.textContent='Import open NDRs'}
};
refresh();setInterval(()=>{if(!$('dashboard').hidden)refresh()},6000);
