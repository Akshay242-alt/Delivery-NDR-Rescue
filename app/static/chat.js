const cid=location.pathname.split('/').filter(Boolean).pop(),$=id=>document.getElementById(id);let busy=false,lastCount=-1;
function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
async function load(force=false){
 try{const r=await fetch('/api/chat/'+encodeURIComponent(cid));if(!r.ok)throw Error('Conversation unavailable');const d=await r.json(),c=d.conversation;
 $('chatSubtitle').textContent=c.takeover?'Human support · '+c.brand:'Delivery assistance · '+c.brand;
 if(force||lastCount!==d.messages.length){
  lastCount=d.messages.length;$('chatMessages').innerHTML='<div class="day-label">Delivery assistance</div>'+d.messages.filter(m=>m.text).map(m=>'<div class="chat-bubble '+esc(m.sender)+'">'+esc(m.text)+'<div class="bubble-meta"><span>'+esc(m.sender==='customer'?'You':m.sender==='operator'?'Support':'Dellivery')+'</span><span>'+new Date(m.created*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})+'</span></div></div>').join('');$('chatMessages').scrollTop=$('chatMessages').scrollHeight;
 }
 const closed=['opted_out','closed','returned','resolved'].includes(c.status);
 $('customerInput').disabled=closed||busy;$('quick').hidden=closed;$('customerForm').querySelector('button').disabled=closed||busy;
 if(closed)$('customerInput').placeholder='Conversation closed';
 }catch(e){$('chatMessages').textContent=e.message}
}
async function send(text){
 if(busy||!text.trim())return;busy=true;$('customerInput').value='';$('customerInput').disabled=true;$('customerForm').querySelector('button').disabled=true;
 try{const r=await fetch('/api/chat/'+encodeURIComponent(cid)+'/messages',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})});if(!r.ok)throw Error('Message could not be sent. Please retry.');await load(true)}catch(e){alert(e.message)}finally{busy=false;await load();if(!$('customerInput').disabled)$('customerInput').focus()}
}
$('customerForm').onsubmit=e=>{e.preventDefault();send($('customerInput').value)};
document.querySelectorAll('[data-text]').forEach(b=>b.onclick=()=>send(b.dataset.text));
load(true);setInterval(()=>{if(!busy)load()},2500);
