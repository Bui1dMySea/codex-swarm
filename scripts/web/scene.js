import {catalog, normalize, readJSON, loadRuns, cachedRuns} from './live.js';

const sprites=new Map();
function sprite(i,size=36,tint=i){
 const key=i+':'+size+':'+tint;
 if(sprites.has(key))return sprites.get(key);
 const colors=[['#ff772d','#cc4811','#ffb76c'],['#36c5a3','#158573','#80edc3'],['#6984ff','#3154ce','#aec6ff'],['#9b73ef','#6b41bc','#d2b9ff'],['#ffbc3a','#d47b18','#ffe09b'],['#53b6e4','#2675b0','#a4e5f6'],['#8198ee','#4b5faa','#c2d3ff'],['#c19ae9','#7759aa','#f0d5ff'],['#ff9678','#ad5148','#ffd694'],['#89d9ac','#408579','#ccffba'],['#e997d4','#934987','#ffd0f4'],['#91a3fb','#5167b9','#d2daff'],['#eddacf','#b38183','#ffaba9']][tint];
 const [p,d,h]=colors,ink='#192442',w='#fffaf0';
 const rect=(c,...v)=>Array.from({length:v.length/4},(_,k)=>{const [x,y,a,b]=v.slice(k*4,k*4+4);return `<rect x="${x}" y="${y}" width="${a}" height="${b}" fill="${c}"/>`}).join('');
 let s='';
 if(i===0){
   s=rect(d,3,3,4,7,17,3,4,7,2,10,20,7,4,17,16,3,7,20,10,2)+rect(p,3,2,3,8,6,4,2,5,18,2,3,8,16,4,2,5,5,7,14,12,3,9,18,8,1,12,22,4)+rect(h,5,8,14,2,3,10,2,2)+rect(w,3,14,5,3,16,14,5,3,5,16,14,2,8,15,8,5)+rect(ink,6,11,2,4,16,11,2,4,10,15,4,2,11,17,2,1);
 }else if(i===1){
   s=rect(d,2,10,20,8,5,18,14,3,3,5,7,7,14,5,7,7)+rect(p,1,10,22,6,3,8,18,10,4,4,6,7,14,4,6,7,5,17,14,2)+rect(h,4,5,5,1,15,5,5,1,6,15,12,4)+rect(w,5,7,4,4,15,7,4,4)+rect(ink,7,8,2,3,15,8,2,3,9,14,6,1,8,13,1,1,15,13,1,1)+rect('#ff907d',4,13,3,1,17,13,3,1);
 }else if(i===2){
   s=rect(d,11,3,2,5,1,11,22,6,4,7,16,14)+rect(p,5,6,14,15,3,8,18,10,1,11,2,4,21,11,2,4)+rect(h,6,7,12,1,5,18,14,1)+rect(ink,5,10,14,6,7,9,10,8)+rect('#d1fffd',8,11,2,4,14,11,2,4)+rect('#ffb336',10,1,4,3)+rect(w,11,1,2,1);
 }else if(i===3){
   s=rect(d,3,9,18,10,6,17,3,4,15,17,3,4,1,16,3,4,20,16,3,4)+rect(p,8,3,8,17,5,5,14,14,3,8,18,9,1,14,22,4,2,18,2,2,6,17,3,3,15,17,3,3,20,18,2,2)+rect(h,7,6,5,2,6,8,2,2,11,4,4,1)+rect(ink,6,11,3,4,15,11,3,4,11,15,2,1)+rect(w,6,11,1,2,15,11,1,2);
 }else if(i===4){
   s=rect(d,2,12,19,6,5,18,14,3)+rect(p,6,5,13,14,4,8,17,10,2,12,8,5,8,3,3,4,12,4,3,2)+rect(h,7,6,7,2,5,14,5,3)+rect(ink,14,9,2,3)+rect('#f46731',16,13,7,3,16,16,5,1)+rect('#fff1cc',10,15,6,4);
 }else if(i===8){
   // Cat
   s=rect(d,3,3,4,12,17,3,4,12,5,16,14,5)+rect(p,4,2,3,8,17,2,3,8,6,5,3,5,15,5,3,5,3,8,18,10,5,16,14,4)+rect(h,9,7,2,4,13,7,2,4)+rect(ink,6,12,2,3,16,12,2,3,11,15,2,2)+rect(w,8,16,3,2,13,16,3,2);
 }else if(i===9){
   // Owl
   s=rect(d,2,5,20,12,6,17,12,5)+rect(p,4,7,16,12,2,4,5,5,17,4,5,5)+rect(h,8,16,8,4)+rect(w,4,9,7,6,13,9,7,6)+rect(ink,7,10,3,4,14,10,3,4)+rect('#ffc665',11,14,2,3);
 }else if(i===10){
   // Sprout
   s=rect('#58ca91',5,2,6,3,8,4,5,3,13,2,5,3,12,4,4,2,11,6,2,4)+rect(d,4,10,16,10,7,18,10,4)+rect(p,3,11,18,6,6,8,12,12)+rect(h,6,10,6,1)+rect(ink,7,13,2,3,15,13,2,3,11,16,2,1);
 }else if(i===11){
   // Whale
   s=rect(d,5,11,16,7,8,18,10,3)+rect(p,1,6,3,6,4,9,3,5,6,9,16,8,9,6,10,5)+rect(h,9,7,5,2,13,2,2,3,16,1,2,2)+rect(w,8,17,12,2)+rect(ink,16,11,2,3);
 }else if(i===12){
   // Rabbit
   s=rect(d,4,1,5,13,15,1,5,13,5,9,14,12)+rect(p,5,2,4,10,15,2,4,10,3,11,18,7,6,9,12,11)+rect(h,6,3,2,5,16,3,2,5)+rect(ink,7,12,2,3,15,12,2,3,11,15,2,2)+rect(w,9,17,6,2);
 }else if(i>=13){
   // Distinct silhouettes, with a shared gold crest for research leads.
   const ears=[rect(p,3,4,4,8,17,4,4,8),rect(p,5,2,3,9,16,2,3,9)+rect(h,3,3,2,4,19,3,2,4),
     rect(d,2,5,6,6,16,5,6,6)+rect(h,3,6,4,4,17,6,4,4),rect(h,1,9,5,3,18,9,5,3,2,12,4,3,18,12,4,3),
     rect(p,3,6,18,4,1,8,22,2)+rect(h,6,4,12,3)];
   const j=(i-13)%ears.length;
   s=ears[j]+rect(d,4,10,16,9,7,18,10,4)+rect(p,5,7,14,12,3,10,18,6,8,18,8,2)
    +rect(h,6,8,12,2)+rect(w,5,10,6,6,13,10,6,6,8,15,8,4)
    +rect(ink,7,11,3,4,14,11,3,4)+rect(w,7,11,1,1,14,11,1,1)
    +rect(j===0?'#ffac37':ink,11,15,2,2)+rect('#ffcb64',9,4,6,2,11,2,2,2)+rect(w,11,4,2,1);
 }else if(i>=6){
   s=rect(d,6,3,12,2,4,6,16,11,7,16,10,4,4,20,16,3)
    +rect(p,7,2,10,4,4,5,16,11,6,17,12,3,3,21,18,2)
    +rect(h,7,4,10,2,7,17,10,1)
    +rect(ink,6,8,12,6,8,14,8,2)+rect(w,8,9,2,3,14,9,2,3,11,14,2,1)
    +(i===6?rect(h,3,8,2,5,19,8,2,5):rect(h,10,0,4,3,17,4,3,2));
 }else{
   s=rect(d,1,11,22,7,4,17,16,3)+rect(p,2,10,20,7,4,7,16,12,7,4,10,14,1,12,22,4)+rect(h,7,5,8,2,4,8,4,2)+rect(w,5,12,14,4,7,10,10,8)+rect(ink,7,12,2,3,15,12,2,3,11,15,2,1);
 }
 const image=`<svg class="sprite" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" shape-rendering="crispEdges">${s}</svg>`;
 sprites.set(key,image);return image;
}

const $=id=>document.getElementById(id),esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const status={retired:'已退役',submitted:'已交付',dataWait:'等数据',waiting:'等待中',delegated:'成员执行中',active:'工作中',ready:'待命',sleep:'休眠',alert:'需处理',end:'已结束',paused:'已暂停'};
const icon=(d,size=17)=>'<svg aria-hidden="true" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+d+'"/></svg>';
const find='M21 21l-5-5M10 3a7 7 0 1 0 .01 0',arrow='M9 6l6 6-6 6',playIcon='M6 4l13 8-13 8Z',pauseIcon='M8 5v14M16 5v14';
$('brand').innerHTML=sprite(0,32)+'<strong>一休 Swarm</strong>';
$('sceneMode').insertAdjacentHTML('afterbegin',icon('M10 2h4v4h-4zM2 17h4v4H2zM18 17h4v4h-4zM12 6v5H4v6m8-6h8v6'));
$('history').insertAdjacentHTML('afterbegin',icon('M3 5v5h5M3 10a9 9 0 1 1 2 8M12 7v5l4 2'));
$('searchbox').insertAdjacentHTML('afterbegin',icon(find));
const mobile=()=>innerWidth<880,reduce=()=>matchMedia('(prefers-reduced-motion: reduce)').matches;
const clockFormat=new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
const fmt=at=>clockFormat.format(at*1000);
const names=id=>id==='root'?'一休':/^(?:[A-Z]|L[0-9]+)$/.test(id)?(job?.teams.find(t=>t.id===id)?.leadName||'Astra '+id):people.find(m=>m.id===id)?.name||id;
const isCreation=m=>m[6]===true;
const pair=m=>[m[1],m[2]].sort().join('~'),has=(m,id)=>m[1]===id||m[2]===id;
function threadOrder(items){
 // Only pin the original brief in the pair panel. Replay stays chronological.
 return selected.includes('~')?items.sort((a,b)=>Number(isCreation(b))-Number(isCreation(a))):items
}
function excerpt(m){
 const body=m[4].replace(/\*\*|^#{1,6}\s+/gm,'').split(/\{\s*"(?:tool|path|member)"|\x60\x60\x60/)[0].replace(/\s+/g,' ').trim();
 if(!body)return '发来了一份操作说明，点开查看原文。';
 const sentence=body.match(/^.{9,62}?[。？！]/);
 return sentence?sentence[0]:body.slice(0,60)+(body.length>60?'…':'');
}
let index=0,job,people=[],msgs=[],selected='',historyMode=false,tab='overview',points=new Map,links=new Map,active,fromButton,live=false,liveError=false;
const state=m=>m.mode;
const faces=[1,2,3,4,5,8,9,10,11,12];
function avatar(id,size){
 if(id==='root')return sprite(0,size);
 const lead=job?.teams.findIndex(g=>g.id===id);
 if(lead>=0)return sprite(13+lead,size,[5,10,4,1,3,8,11,2][lead%8]);
 const n=Math.max(0,people.findIndex(m=>m.id===id));
 // Permute both shape and palette across teams, keeping the same identity in every panel.
 const cycle=Math.floor(n/faces.length),i=(n*7+cycle*3)%faces.length;
 return sprite(faces[i],size,faces[(i+cycle)%faces.length])
}
const list=()=>msgs.filter(m=>!selected||(selected.includes('~')?pair(m)===selected:has(m,selected)));
let groups=[],batch,records=[],requested='',epoch=0,revision=0,reading=false;
const dateFormat=new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
const shortDate=t=>dateFormat.format(t*1000);
const allBatches=()=>groups.flatMap(g=>g.batches);
const resolveBatch=id=>allBatches().find(b=>b.runs.some(r=>r.id===id));
let projectHTML='';
function projects(){
 const q=$('search').value.trim().toLowerCase(),filter=$('taskFilter').value;
 const items=groups.filter(g=>{
  if(filter==='active'&&!g.active||filter==='open'&&g.current.end||filter==='ended'&&!g.current.end)return false;
  return !q||[g.name,g.project,...g.batches.flatMap(b=>[b.title,...b.runs.map(r=>r.id)])].join(' ').toLowerCase().includes(q)
 });
 const html=items.map(g=>{
  const current=batch?.group.id===g.id,b=g.current;
  const label=b.active?'进行中':b.terminated?'已终止':b.end?'已结束':current&&b.id===batch.id&&job?.pauseLabel||'未结束';
  const meta=g.batches.length>1?g.batches.length+' 个阶段':b.total+' 名成员';
  return '<button class="target" data-index="'+b.id+'" aria-current="'+current+'"><small><span class="'+(b.active?'green':'')+'">'+label+'</span><time title="最新阶段创建时间" datetime="'+new Date(g.created*1000).toISOString()+'">'+shortDate(g.created)+'</time></small><b>'+esc(g.name)+'</b><span class="sub"><span>'+esc(g.project)+'</span>'+meta+'</span></button>'
 }).join('')||'<h3>'+(q?'没找到任务':filter==='active'?'暂无进行中的任务':'暂无符合条件的任务')+'</h3>';
 const box=$('projects');
 if(projectHTML===html)return;
 const focused=box.contains(document.activeElement)&&document.activeElement.dataset.index;
 box.innerHTML=html;projectHTML=html;
 if(focused)box.querySelector('[data-index="'+CSS.escape(focused)+'"]')?.focus({preventScroll:true})
}
function stages(){
 const items=batch.group.batches;
 const choices=items.map((b,i)=>'<option value="'+b.id+'">'+esc((b.id===batch.id&&job?.pauseLabel?job.pauseLabel+' · ':b.active?'进行中 · ':b.terminated?'已终止 · ':b.end?'已结束 · ':'')+shortDate(b.created)+'　'+b.title)+'</option>').join('');
 const el=$('stages');
 if(el.dataset.key!==choices){el.innerHTML=choices;el.dataset.key=choices}
 el.value=batch.id;el.hidden=items.length<2;
 el.title='切换阶段 · '+batch.title
}
function agentStrip(){
 const person=({id,mode})=>{
  const label=esc(names(id)+' · '+status[mode]);
  return '<span class="stripGroup" data-person="'+esc(id)+'" data-state="'+mode+'" role="img" tabindex="0" aria-label="'+label+'"><span class="stripFace">'+avatar(id,22)+'</span><span>'+status[mode]+'</span></span>'
 };
 const row=(lead,members)=>'<span class="stripRow">'+person(lead)+(members.length?'<span class="stripMembers">'+members.map(person).join('')+'</span>':'')+'</span>';
 const direct=job.teams.find(t=>t.id==='root');
 return row({id:'root',mode:job.review?'active':direct?.mode||'ready'},direct?.members||[])+
  job.teams.filter(t=>t.id!=='root').map(t=>row(t,t.members)).join('')
}
function heading(){
 document.querySelector('h1').textContent=job.name;$('crumb').textContent=job.title;
 const scope=selected?selected.split('~').map(names).join(' ↔ '):'全队';
 $('everyone').hidden=!!selected||(!historyMode&&!job.end);
 $('reset').hidden=!selected;
 $('sub').removeAttribute('title');
 const overview=!selected&&!historyMode&&!job.end;
 $('sub').classList.toggle('agentStrip',overview);
 const counts=job.pool&&!people.length&&job.teams.length>1
  ? '负责人互聊 '+job.peerCount+' 条　研究笔记 '+job.notes.length+' 条　交付 '+job.deliveries+' 次'
  :people.length+' 名成员　'+links.size+' 组对话　'+msgs.length+' 条记录';
 const summary=overview?agentStrip():selected?esc(scope)+' · '+list().length+' 条记录':historyMode?counts:'所有成员已结束';
 if($('sub')._summary!==summary){$('sub').innerHTML=summary;$('sub')._summary=summary}
 $('stamp').className=live&&!liveError&&job.active&&!job.pauseLabel?'live':'';
 const label=liveError?'连接中断':job.terminated?'已终止':job.end?'主 Agent 已结束':job.pauseLabel||(job.active?'实时同步':'暂无执行');
 $('stamp').innerHTML='<i></i>'+label;
 document.querySelector('.heroTime').textContent=innerWidth<=580?label:'';
 $('history').setAttribute('aria-pressed',historyMode);$('sceneMode').setAttribute('aria-pressed',!historyMode);
 $('key').innerHTML=historyMode?'':[['#6de9cf','工作中'],['#889dcc','待命'],['#bba7ff','休眠'],['#ffb17a','需处理'],...(people.some(m=>m.mode==='retired')?[['#aab3c6','已退役']]:[])].map(([c,n])=>'<span><i style="--c:'+c+'"></i>'+n+'</span>').join('');
 if(msgs.length&&!(!historyMode&&job.end))$('key').insertAdjacentHTML('beforeend','<span id="frequency"><svg width="22" height="12" aria-hidden="true"><path d="M1 2H21" stroke="#8dbaff"/><path d="M1 9H21" stroke="#8dbaff" stroke-width="3.5"/></svg>累计交流量</span>');
 $('lineMode').hidden=!!selected||historyMode||job.end||people.filter(m=>state(m)!=="end").length<13;
 $('play').disabled=job.preview||!list().length||(!historyMode&&job.end);
 $('play').innerHTML=icon(playIcon,15)+(job.preview?'加载回放…':'回放交流');playerControls()
}
function rebuild(){
 people=job.teams.flatMap(t=>t.members);msgs=job.messages.sort((a,b)=>b[3]-a[3]);links=new Map();
 for(const m of msgs){let k=pair(m);if(!links.has(k))links.set(k,[]);links.get(k).push(m)}
}

const placements=new Map(), limit=(n,lo,hi)=>Math.min(hi,Math.max(lo,n));
let space,drag,blockedClick,edges=[],hovered='',lastFrame=0;
// Keep one badge per sender, even when two people reply on the same link.
const arrivals=new Map(),notices=new Map(),signals=new Map();
const flightMs=2120,signalMs=10000,maxSignals=6;
let signalFrame,expiryTimer;
function signalArrivals(items){
 if(playback||historyMode||document.hidden)return;
 const start=performance.now();
 for(const m of items){
  if(!points.has(m[1])||!points.has(m[2]))continue;
  const k=m[1]+'~'+m[2];
  arrivals.delete(k);
  arrivals.set(k,{m,start})
 }
 expireSignals()
}
function expireSignals(){
 clearTimeout(expiryTimer);
 const now=performance.now();
 for(const [k,v] of arrivals)if(now-v.start>=signalMs)arrivals.delete(k);
 if(arrivals.size){
  const delay=arrivals.values().next().value.start+signalMs-now;
  expiryTimer=setTimeout(()=>{expireSignals();paint()},Math.ceil(delay))
 }
}
function updateNotices(){
 const latest=new Map();
 signals.clear();
 for(const item of arrivals.values()){
  const {m}=item,k=pair(m);
  if(!points.has(m[1])||!points.has(m[2])||selected&&selected!==k&&!has(m,selected))continue;
  latest.set(m[1],m);
  signals.delete(k);signals.set(k,item);
  if(signals.size>maxSignals)signals.delete(signals.keys().next().value)
 }
 for(const [id,item] of notices)if(!latest.has(id)){
  if(item.el===document.activeElement)points.get(id)?.el.focus({preventScroll:true});
  item.el.remove();notices.delete(id)
 }
 for(const [id,m] of latest){
  let item=notices.get(id);
  if(item?.m===m)continue;
  if(!item){
   const el=document.createElement('button');
   el.className='liveBubble';el.dataset.sender=id;
   el.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24"><path fill="#68f5bd" stroke="#0d322e" stroke-width="1.5" stroke-linejoin="round" d="M5 2H19V4H22V16H19V18H11L5 23V18H2V5H5Z"/><path fill="#104538" d="M6 9h2.5v2.5H6zM11 9h2.5v2.5H11zM16 9h2.5v2.5H16z"/></svg>';
   item={el};notices.set(id,item);$('scene').append(el);
   el.onclick=()=>openMessage(item.m)
  }
  item.m=m;item.el.dataset.message=m[0];
  item.el.setAttribute('aria-label','展开 '+names(id)+' 发给 '+names(m[2])+' 的消息')
 }
}
function positionNotices(){
 const used=[];
 for(const [id,{el}] of notices){
  const a=points.get(id);
  if(!a)continue;
  const d=a.r*.82+6;
  let best=Infinity,x,y;
  for(const [dx,dy] of [[1,-1],[-1,-1],[0,-1.4],[1.4,0],[-1.4,0],[1,1],[-1,1]]){
   const cx=limit(a.x+dx*d,13,space.w-13),cy=limit(a.y+dy*d,13,space.h-13);
   let cost=used.some(([u,v])=>Math.abs(cx-u)<26&&Math.abs(cy-v)<26)?100:0;
   for(const p of space.all)if(p!==a&&cx+12>p.x-p.l&&cx-12<p.x+p.rgt&&cy+12>p.y-p.top&&cy-12<p.y+p.bot)cost++;
   if(cost<best){best=cost;x=cx;y=cy}
   if(!cost)break
  }
  el.style.transform='translate3d('+Math.round(x-13)+'px,'+Math.round(y-13)+'px,0)';
  used.push([x,y])
 }
}
const auto=$('auto'),reducedMotion=matchMedia('(prefers-reduced-motion: reduce)');
reducedMotion.onchange=draw;
auto.innerHTML=icon('M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M7 12h10m-5-5v10');
auto.onclick=()=>{placements.delete(index);draw()};
function prepareScene(w,h){
 const saved=placements.get(index);
 space={index,w,h,dense:$('scene').classList.contains('dense'),all:[...points.values()],panel:null};
 for(const el of $('nodes').children){
  const id=el.dataset.agent,p=points.get(id),c=el.querySelector('.caption').getBoundingClientRect(),rect=el.getBoundingClientRect();
  const xy=job.pool&&id==='root'?null:saved?.get(id);
  Object.assign(p,{el,id,baseX:p.x,baseY:p.y,
   l:Math.max(p.r,rect.x+p.r-c.left)+6,rgt:Math.max(p.r,c.right-rect.x-p.r)+6,
   top:p.r+7,bot:Math.max(p.r,c.bottom-rect.y-p.r)+6,
   fixed:!!xy});
  if(xy){p.x=xy[0]*w;p.y=xy[1]*h}
  bound(p)
 }
 // Settle only on layout changes. A message never moves an avatar.
 const placed=[];
 for(const p of space.all.slice().sort((a,b)=>a.fixed-b.fixed)){
  fitDrop(p,placed);placed.push(p);positionNode(p)
 }
}
function bound(p){
 p.x=limit(p.x,p.l+2,space.w-p.rgt-2);
 p.y=limit(p.y,p.top+1,space.h-p.bot-1)
}
function fitDrop(p,others,self=p){
 const peers=others.filter(q=>q!==self);
 const free=(x,y)=>peers.every(q=>x+p.rgt<=q.x-q.l||x-p.l>=q.x+q.rgt||y+p.bot<=q.y-q.top||y-p.top>=q.y+q.bot);
 if(free(p.x,p.y))return;
 const xs=[p.x,p.l+2,space.w-p.rgt-2],ys=[p.y,p.top+1,space.h-p.bot-1];
 for(const q of peers){
  xs.push(q.x-q.l-p.rgt-1,q.x+q.rgt+p.l+1);
  ys.push(q.y-q.top-p.bot-1,q.y+q.bot+p.top+1)
 }
 let best=Infinity,tx=p.x,ty=p.y;
 for(const x of xs)for(const y of ys){
  if(x<p.l+2||x>space.w-p.rgt-2||y<p.top+1||y>space.h-p.bot-1)continue;
  const d=(x-p.x)**2+(y-p.y)**2;
  if(d<best&&free(x,y)){best=d;tx=x;ty=y}
 }
 p.x=tx;p.y=ty
}
function positionNode(p){
 p.el.style.transform='translate(-50%,-50%) translate3d('+(p.x-p.baseX)+'px,'+(p.y-p.baseY)+'px,0)'
}
function bow(a,b,turn=1){
 const dx=b.x-a.x,dy=b.y-a.y,f=turn*(a.id>b.id?-1:1)*Math.min(.25,84/(Math.hypot(dx,dy)||1));
 return [(a.x+b.x)*.5-dy*f,(a.y+b.y)*.5+dx*f]
}
// Choose a shallow bend clear of intervening avatars and labels. Keep it
// fixed during a drag and while animating a message along the same path.
function clearBend(a,b){
 let best=Infinity,turn=1;
 const steps=limit(Math.ceil(Math.hypot(a.x-b.x,a.y-b.y)/12),6,64);
 for(const f of [.65,-.65,0,1.5,-1.5,2.5,-2.5]){
  const [x,y]=bow(a,b,f);
  let cost=0;
  for(let i=1;i<steps&&cost<best;i++){
   const t=i/steps,u=1-t;
   const px=u*u*a.x+2*t*u*x+t*t*b.x,py=u*u*a.y+2*t*u*y+t*t*b.y;
   if(px<5||px>space.w-5||py<5||py>space.h-5){cost+=20;continue}
   for(const q of space.all){
    if(px<q.x-q.l||px>q.x+q.rgt||py<q.y-q.top||py>q.y+q.bot)continue;
    if(py>q.y+q.r+1)cost+=2;
    else if(q!==a&&q!==b&&Math.abs(px-q.x)<q.r+6)cost+=4
   }
  }
  if(cost<best){best=cost;turn=f}
  if(!cost)break
 }
 return turn
}
function syncEdges(now,signalOnly=false){
 if(!signalOnly&&notices.size)positionNotices();
 for(const edge of edges){
  const {p,q,lines,arrow,trail}=edge;
  if(signalOnly&&!trail.length)continue;
  if(!signalOnly&&!drag&&!settle&&space.dense&&edges.length<=24)edge.turn=clearBend(p,q);
  const [x,y]=bow(p,q,edge.turn),path='M'+[p.x,p.y]+' Q'+[x,y]+' '+[q.x,q.y];
  if(!signalOnly)for(const l of lines)l.setAttribute('d',path);
  const at=t=>[(1-t)**2*p.x+2*t*(1-t)*x+t*t*q.x,(1-t)**2*p.y+2*t*(1-t)*y+t*t*q.y];
  if(!signalOnly&&arrow)arrow.setAttribute('transform','translate('+at(.5)+')rotate('+Math.atan2(q.y-p.y,q.x-p.x)*180/Math.PI+')');
  if(!trail.length)continue;
  const elapsed=playback?playback.elapsed:Math.max(0,now-edge.start);
  const phase=(playback?elapsed:elapsed%2500)/flightMs;
  trail.forEach((dot,i)=>{
   const t=phase-i*.018;
   dot.setAttribute('visibility',t>0&&t<1?'visible':'hidden');
   if(t>0&&t<1)dot.setAttribute('transform','translate('+at(t)+')')
  });
  if(elapsed<2500&&phase>.89&&phase<1.4&&!q.el.classList.contains('arrived'))q.el.classList.add('arrived')
 }
 if(!signalOnly&&space.panel){
  const a=points.get(active?.[1]),tail=$('links').querySelector('.pointer');
  if(a&&tail){
   const b=space.panel,x=limit(a.x,b.x-b.l+6,b.x+b.rgt-6),y=limit(a.y,b.y-b.top+6,b.y+b.bot-6);
   tail.setAttribute('d','M'+[a.x,a.y]+' L'+[x,y])
  }
 }
}
function tickScene(now){
 signalFrame=0;
 if(playback||!space||!signals.size||reducedMotion.matches)return;
 if(now-lastFrame>=30){syncEdges(now,true);lastFrame=now}
 signalFrame=requestAnimationFrame(tickScene)
}
function savePlace(p,x=p.x,y=p.y){
 const {w,h}=space;
 if(!placements.has(index))placements.set(index,new Map());
 placements.get(index).set(p.id,[x/w,y/h]);
 p.fixed=true;auto.hidden=false
}
const board=$('nodes');
board.addEventListener('animationend',e=>{
 if(e.animationName==='receive')e.target.closest('.person')?.classList.remove('arrived')
});
// Coalesce high-rate pointer input, flushing the final sample before release.
let settle=null;
function track(g,e){
 if(!g||g.id!==e.pointerId)return;
 g.dx=e.clientX-g.sx;g.dy=e.clientY-g.sy;
 if(!g.moved&&Math.hypot(g.dx,g.dy)<5)return;
 g.moved=true;
 if(!g.frame)g.frame=requestAnimationFrame(()=>renderMove(g))
}
function renderMove(g){
 g.frame=0;
 if(g===pan){
  viewportPan.classList.add('panning');
  const left=limit(Math.round(g.left-g.dx),0,g.maxX),top=limit(Math.round(g.top-g.dy),0,g.maxY);
  viewportPan.scrollTo(left,top);
  placeCanvas(g.x+g.dx+left-g.left,g.y+g.dy+top-g.top,g);
  return
 }
 if(g!==drag)return;
 const {p}=g;
 p.el.classList.add('moving');$('scene').classList.add('moving');space.panel=null;
 p.x=g.x+g.dx;p.y=g.y+g.dy;bound(p);
 positionNode(p);syncEdges(performance.now());
 // Preview the nearest unobstructed landing without displacing other members.
 const target={...p};fitDrop(target,space.all,p);
 g.tx=target.x;g.ty=target.y;
 if(!g.hint){
  g.hint=document.createElement('span');g.hint.className='dropHint';
  g.hint.style.width=2*p.r+'px';$('scene').append(g.hint)
 }
 g.hint.hidden=Math.hypot(g.tx-p.x,g.ty-p.y)<4;
 g.hint.style.transform='translate3d('+g.tx+'px,'+g.ty+'px,0) translate(-50%,-50%)'
}
function land(g,finish=false){
 const {p,tx,ty}=g;
 const t=finish?1:limit((performance.now()-g.start)/165,0,1);
 p.x=tx+(g.fromX-tx)*(1-t)**3;p.y=ty+(g.fromY-ty)*(1-t)**3;
 if(t===1)settle=null;
 else g.frame=requestAnimationFrame(()=>land(g));
 positionNode(p);syncEdges(performance.now());
 if(t===1&&!$('bubble').hidden)locate()
}
function finishLanding(){
 if(settle){cancelAnimationFrame(settle.frame);land(settle,true)}
}
board.addEventListener('pointerdown',e=>{
 blockedClick=null;
 const el=e.target.closest('.person');if(!el||!space||drag||pan||e.button||!e.isPrimary)return;
 finishLanding();
 if(job.pool&&el.dataset.agent==='root')return;
 const p=points.get(el.dataset.agent);
 drag={id:e.pointerId,p,sx:e.clientX,sy:e.clientY,x:p.x,y:p.y};
 el.setPointerCapture(e.pointerId)
});
board.addEventListener('pointermove',e=>track(drag,e));
board.addEventListener('pointercancel',e=>{if(drag?.id===e.pointerId)drag.cancelled=true});
board.addEventListener('lostpointercapture',e=>{
 if(!drag||drag.id!==e.pointerId||drag.p.el!==e.target)return;
 const g=drag,{p,moved}=g;
 if(g.frame){cancelAnimationFrame(g.frame);renderMove(g)}
 drag=null;
 if(!moved)return;
 g.hint.remove();p.el.classList.remove('moving');$('scene').classList.remove('moving');
 blockedClick=p.el;
 if(g.cancelled){g.tx=g.x;g.ty=g.y}
 else savePlace(p,g.tx,g.ty);
 settle=Object.assign(g,{fromX:p.x,fromY:p.y,start:performance.now()});
 land(g,reducedMotion.matches||Math.hypot(g.tx-p.x,g.ty-p.y)<4)
});
board.addEventListener('click',e=>{
 if(blockedClick&&e.detail&&blockedClick.contains(e.target)){e.stopPropagation();blockedClick=null}
},true);
board.addEventListener('keydown',e=>{
 const pos={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowDown:[0,1],ArrowUp:[0,-1]}[e.key];
 if(!space||!pos||drag||pan)return;
 finishLanding();
 const p=points.get(e.target.dataset.agent);if(!p)return;
 e.preventDefault();p.x+=pos[0]*16;p.y+=pos[1]*16;bound(p);fitDrop(p,space.all);savePlace(p);
 positionNode(p);syncEdges(performance.now());if(!$('bubble').hidden)locate()
});

// Keep graph geometry in CSS pixels. Text and hit targets have their own minimums.
const zoomByStage=new Map();
const zoomKey=()=>index+(historyMode?':history':':live');
// Pan the whole graph independently of individual node placements.
const viewportPan=$('scroll'),offsets=new Map();
let pan=null;
function panBounds(){
 const w=viewportPan.clientWidth,h=viewportPan.clientHeight;
 return {w,h,maxX:Math.max(0,$('frame').offsetWidth-w),maxY:Math.max(0,$('frame').offsetHeight-h)}
}
function placeCanvas(x,y,{w,h}=panBounds()){
 // Use stable viewport bounds, never the overflow created by our own translation.
 x=limit(x,-w*.65,w*.65);y=limit(y,-h*.65,h*.65);
 offsets.set(zoomKey(),[x,y]);
 $('scene').style.translate=x+'px '+y+'px'
}
viewportPan.addEventListener('pointerdown',e=>{
 if(!job||!e.isPrimary||e.button!==0||pan||drag||e.target.closest('button,a,input,select,[data-pair]'))return;
 if(e.target===viewportPan&&(e.offsetX>=viewportPan.clientWidth||e.offsetY>=viewportPan.clientHeight))return;
 const [x,y]=offsets.get(zoomKey())||[0,0];
 pan={id:e.pointerId,x,y,sx:e.clientX,sy:e.clientY,left:viewportPan.scrollLeft,top:viewportPan.scrollTop,...panBounds()};
 viewportPan.setPointerCapture(e.pointerId)
});
viewportPan.addEventListener('pointermove',e=>{
 track(pan,e);
 if(pan?.id===e.pointerId&&pan.moved)blankPress=null
});
function endPan(e){
 if(pan?.id!==e.pointerId)return;
 if(pan.frame){cancelAnimationFrame(pan.frame);renderMove(pan)}
 pan=null;viewportPan.classList.remove('panning')
}
for(const type of ['pointerup','pointercancel','lostpointercapture'])window.addEventListener(type,endPan);
let scale=1;
function sizeScene(box,mid,cols){
 const viewport=$('scroll'),vw=viewport.clientWidth,vh=viewport.clientHeight;
 const teams=job.teams.length,dual=teams===2,total=cols.reduce((n,c)=>n+c.length,0);
 const dense=(job.pool||!historyMode&&!job.end)&&total>=13,compact=!job.pool&&dual&&cols.every(c=>c.length<=6);
 const narrow=vw<535,largest=Math.max(1,...cols.map(c=>c.length));
 const lead=job.teams.some(t=>t.id!=='root');
 const columns=job.pool?limit(Math.floor(vw/teams/(dense?104:139)),1,6):dense?limit(Math.floor(vw/teams/90),narrow?2:3,dual?5:7):Math.max(1,Math.floor(vw/teams/136));
 const rows=Math.ceil(largest/columns);
 const head=dense?(lead?(dual?208:264):138):lead?302:189;
 let minHeight=compact?Math.max(510,...cols.map(c=>c.length*76+40)):Math.max(460,head+rows*124-12);
 if(dense)minHeight=head+rows*(vw<690?102:115);
 if(historyMode)minHeight=Math.max(460,mid*(narrow?50:58)+32);
 if(job.pool)minHeight=(dense?238:278)+rows*(dense?98:120);
 const minWidth=job.pool?teams*Math.max(144,Math.min(largest,columns)*112):dense?teams*columns*124:vw;
 const fit=limit(Math.min(vw/minWidth,vh/minHeight),dense?.61:.78,1);
 const manual=zoomByStage.get(zoomKey());
 scale=manual??fit;
 const w=Math.round(Math.max(vw/fit,minWidth)*scale),h=Math.round(Math.max(vh/fit,minHeight)*scale);
 const width=Math.max(w,dense?teams*columns*76:Math.min(372,vw));
 box.style.width=width+'px';box.style.height=h+'px';
 box.classList.toggle('dense',dense);
 box.style.setProperty('--label',limit(Math.round(15*scale),12,17)+'px');
 box.style.setProperty('--cell',Math.floor(width/teams/columns)-12+'px');
 $('zoomFit').setAttribute('aria-pressed',String(!manual));
 $('zoomLevel').textContent=Math.round(scale*100)+'%';
 $('zoomOut').disabled=scale<=.6;$('zoomIn').disabled=scale>=1.6;
 return {columns,head:head*scale,compact,dense,mob:narrow}
}
function zoom(step,clientX,clientY){
 if(!job||pan||drag||$('zoom').hidden||playback)return;
 const viewport=$('scroll'),box=$('scene'),rect=box.getBoundingClientRect(),view=viewport.getBoundingClientRect();
 const x=clientX??view.left+viewport.clientWidth/2,y=clientY??view.top+viewport.clientHeight/2;
 const key=zoomKey();
 if(step!==null)zoomByStage.set(key,limit(Math.round((scale+step)*100)/100,.6,1.6));
 else zoomByStage.delete(key);
 draw();
 if(step===null){placeCanvas(0,0);viewport.scrollTo(0,0);return}
 const next=box.getBoundingClientRect();
 viewport.scrollLeft+=next.left+(x-rect.left)*next.width/rect.width-x;
 viewport.scrollTop+=next.top+(y-rect.top)*next.height/rect.height-y
}
$('zoomOut').onclick=()=>zoom(-.1);
$('zoomIn').onclick=()=>zoom(.1);
$('zoomLevel').onclick=()=>zoom(1-scale);
$('zoomFit').onclick=()=>zoom(null);
$('scroll').addEventListener('wheel',e=>{
 if(!(e.ctrlKey||e.metaKey)||!e.deltaY||$('zoom').hidden||playback)return;
 e.preventDefault();zoom(-Math.sign(e.deltaY)*.05,e.clientX,e.clientY)
},{passive:false});

let drawnWidth=0,drawnHeight=0;
function memberStatus(id,mob){
 if(people.some(m=>m.id===id&&m.mode==='retired'))return status.retired;
 return mob?'':msgs.filter(m=>has(m,id)).length+' 条'
}
function memberSub(m,compact){
 if(m.mode==='retired'||m.mode==='end')return status[m.mode];
 if(m.transfer)return status.ready;
 if(compact)return '';
 if(m.activity)return m.activity.phase;
 return m.mode==='ready'?(m.roleName?m.name:''):status[m.mode]
}
// Status transitions do not change geometry. Leave focus, drag positions,
// pointer hover and CSS animation clocks on the original buttons.
function refreshNodes(){
 const members=new Map(people.map(m=>[m.id,m]));
 for(const el of board.querySelectorAll('.person')){
  const id=el.dataset.agent,member=members.get(id),small=el.querySelector('.caption small');
  if(historyMode){
   if(small)small.textContent=memberStatus(id,false);
   continue
  }
  const lead=job.teams.find(t=>t.id===id);
  const mode=id==='root'?(job.review?'active':''):member?.mode||lead?.mode;
  const sub=member?memberSub(member,space.compact):id==='root'?'':lead?.activity?.phase||status[mode];
  if(el.dataset.mode===mode&&(small?.textContent||'')===(sub||''))continue;
  if(el.dataset.mode)el.classList.remove(el.dataset.mode);
  if(mode)el.classList.add(mode);
  el.dataset.mode=mode||'';
  const desc=sub||status[mode];

  el.setAttribute('aria-label',names(id)+' '+el.querySelector('b').textContent+' '+(desc||''));
  el.querySelector('i').textContent=mode==='alert'?'!':'';
  const caption=el.querySelector('.caption');
  if(sub){
   const line=small||caption.appendChild(document.createElement('small'));
   line.textContent=sub
  }else small?.remove()
 }
}
function draw(){
 if(!job)return;
 if(settle){cancelAnimationFrame(settle.frame);settle=null}
 drag?.hint?.remove();
 hovered='';edges=[];space=null;drag=null;
 // Set toolbar geometry before measuring, including on returning from history.
 auto.hidden=historyMode||job.end||!placements.has(index);
 $('zoom').hidden=job.end&&!historyMode;
 $('scene').classList.remove('moving');
 const box=$('scene');
 box.classList.toggle('pool',!!job.pool);
 placeCanvas(...(offsets.get(zoomKey())||[0,0]));
 const cols=job.teams.map(t=>t.members);
 const ids=[...people.map(m=>m.id),...job.teams.filter(t=>t.id!=='root').map(t=>t.id),...new Set(msgs.flatMap(m=>m.slice(1,3)))].filter((x,i,a)=>a.indexOf(x)===i);
 const mid=Math.ceil(ids.length/2);
 const {columns,head,compact,dense,mob}=sizeScene(box,mid,cols);
 const w=box.clientWidth,h=box.clientHeight;points=new Map();
 drawnWidth=$('scroll').clientWidth;drawnHeight=$('scroll').clientHeight;
 if(job.end&&!historyMode){$('nodes').innerHTML='<div class="ended">'+avatar('root',68)+'<h2>任务已结束</h2><button class="button" data-history>查看交互历史</button></div>';$('links').innerHTML='';return}
 let html='';
 function add(id,x,y,side,kind,label,sub,mode=''){
  const member=people.find(m=>m.id===id);
  const base=historyMode&&!job.pool?(mob?32:38):kind?(mob?43:60):dense?44:(mob?34:w<710?41:48);
  const size=Math.max(kind&&(job.pool||!historyMode)?36:28,Math.round(base*scale));
  const seed=Array.from(id).reduce((v,c)=>(v*31+c.charCodeAt(0))>>>0,17);
  const desc=member?status[state(member)]:sub;
  points.set(id,{x,y,side,r:size/2});
  html+='<button class="person '+kind+' '+mode+' '+(side<0?'west':side>0?'east':'center')+'" style="--beat:'+((46+seed%26)/10)+'s;--delay:-'+(seed%64/10)+'s;--lean:'+(seed%2?1:-1)+';left:'+x+'px;top:'+y+'px;--limit:'+Math.max(40,Math.min(x,w-x)-size/2-18)+'px;--size:'+size+'px" data-mode="'+mode+'" data-agent="'+esc(id)+'" aria-label="'+esc(names(id)+' '+label+' '+(desc||''))+'"><span class="orb">'+avatar(id,size)+'<i>'+(mode==='alert'?'!':'')+'</i></span><span class="caption"><b>'+esc(label)+'</b>'+(sub?'<small>'+esc(sub)+'</small>':'')+'</span></button>'
 }
 if(job.pool){
  // Same hierarchy in live and replay. Keep each Owner over its own members.
  const span=Math.min(w,job.teams.length*Math.max(360*scale,Math.max(...cols.map(c=>Math.min(columns,c.length)))*176*scale));
  const zone=span/job.teams.length;
  const rows=Math.max(1,...cols.map(c=>Math.ceil(c.length/columns)));
  const gap=Math.min(212*scale,(h-112*scale)/(2+(rows-1)*.74));
  const top=Math.max(46*scale,(h-gap*(2+(rows-1)*.74)-36*scale)/2);
  const label=(id,sub)=>historyMode?memberStatus(id,false):sub;
  add('root',w/2,top,0,'big boss','一休',label('root',''),job.review?'active':'');
  job.teams.forEach((t,g)=>{
   const center=(w-span)/2+zone*(g+.5);
   add(t.id,center,top+gap,0,'big',names(t.id),label(t.id,t.activity?.phase||status[t.mode]),historyMode?'':t.mode);
   t.members.forEach((m,i)=>{
    const row=Math.floor(i/columns),count=Math.min(columns,t.members.length-row*columns);
    const offset=i%columns-(count-1)/2;
    const x=center+offset*Math.min(zone/count,174*scale);
    const y=top+gap*(2+row*.74)-Math.abs(offset)*4*scale;
    add(m.id,x,y,0,'',m.roleName||m.name,label(m.id,memberSub(m,mob||dense)),historyMode&&m.mode!=='retired'?'':state(m));
   })
  })
 }else if(historyMode){
  const half=Math.min(410*scale,w/2-Math.min(156,w*.33)),height=Math.min(h-72,(mid-1)*78*scale);
  ids.forEach((id,i)=>{
   const side=i<mid?-1:1,count=side<0?mid:ids.length-mid,k=count<2?0:(i%mid/(count-1)-.5)*2;
   const text=names(id).replace('sandbox_','沙箱 ');
   add(id,w/2+side*half*(1-.35*k*k),h/2+k*height/2,side,'past',text,memberStatus(id,mob),people.find(m=>m.id===id)?.mode==='retired'?'retired':'')
  });
 }else{
  const dual=job.teams.length===2;
  const spread=!mob;
  const clusters=[[[.24,.10],[.095,.33],[.12,.605],[.245,.814],[.405,.817],[.383,.306]],
                  [[.748,.116],[.905,.31],[.91,.567],[.79,.818],[.609,.817],[.588,.37]]];

  const rootMode=job.review?'active':'';
  add('root',w*.5,compact?h*.094:dense&&!dual?46*scale:52*scale,0,'big boss','一休','',rootMode);
  job.teams.forEach((t,g)=>{
   const side=g?1:-1,members=cols[g],lead=t.id!=='root';
   const zone=w/job.teams.length,center=zone*(g+.5);
   if(lead&&t.mode!=='end')add(t.id,compact?w*(spread?(g?.75:.239):(g?.645:.355)):center,compact?h*(spread?(g?.431:.398):.35):(dense?(dual?104:157):164)*scale,0,'big',names(t.id),t.mode==='active'?'工作中':status[t.mode],t.mode);
   members.forEach((m,i)=>{
    const k=members.length===1?0:i/(members.length-1)*2-1;
    let x,y;
    if(compact){
     const [u,v]=clusters[g][i];
     x=spread?u*w:w/2+side*(w/2-Math.max(80,w*.207)-12*k*k-6*Math.sin(i*4+g));
     y=h*(spread?v:.49+.398*k+.011*Math.cos(i+g))
    }else{
     const top=head,cols=Math.min(columns,members.length);
     const rows=Math.ceil(members.length/cols),row=Math.floor(i/cols);
     const n=Math.min(cols,members.length-row*cols);
     x=center+(i%cols-(n-1)/2)*Math.min(zone/cols,210*scale);
     if(dense){
      // Shallow offset arcs leave a quiet channel between the two groups.
      const pitch=(h-top)/rows,slot=Math.min(zone/cols,178*scale);
      const slack=limit(pitch-66,0,40);
      const u=(i%cols-(n-1)/2)/Math.max(1,(n-1)/2);
      x=center+slot*(i%cols-(n-1)/2)+Math.min(slack,slot*.32)*(.32*Math.sin(row*2.4+g)+.14*Math.cos(i*4+g));
      y=top+pitch*(row+.28)+slack*(.51*u*u+.24*Math.sin(i*2.6+g))
     }else y=top+row*Math.min(156*scale,(h-top-95*scale)/Math.max(1,rows-1))
    }
    const label=m.roleName||m.name,mode=state(m);
    add(m.id,x,y,compact&&!spread?side:0,'',label,memberSub(m,mob||dense),mode)
   })
  })
 }
 $('nodes').innerHTML=html;
 for(const b of document.querySelectorAll('.person'))if(!b.classList.contains('active')&&b.querySelector('.caption small')?.textContent==='工作中')b.classList.add('active');
 if(!historyMode){prepareScene(w,h);space.compact=mob||dense}
 paint();if(!$('bubble').hidden)locate()
}
const curve=(a,b,history)=>{
 if(history&&!job.pool){
  const pull=a.side===b.side?Math.min($('scene').clientWidth*.25,54+Math.abs(a.y-b.y)*.64):Math.abs(b.x-a.x)*.42;
  return 'M'+[a.x,a.y]+' C'+[a.x-a.side*pull,a.y]+' '+[b.x-b.side*pull,b.y]+' '+[b.x,b.y]
 }
 if(a.side&&a.side===b.side){
  const pull=Math.min($('scene').clientWidth*.14,36+Math.abs(a.y-b.y)*.26);
  return 'M'+[a.x,a.y]+' C'+[a.x-a.side*pull,a.y]+' '+[b.x-b.side*pull,b.y]+' '+[b.x,b.y]
 }
 const dx=(b.x-a.x)*.52;return 'M'+[a.x,a.y]+' C'+[a.x+dx,a.y]+' '+[b.x-dx,b.y]+' '+[b.x,b.y]
};
function messageCounts(){
 if(!playback)return new Map([...links].map(([k,items])=>[k,items.reduce((n,m)=>n+Number(!isCreation(m)),0)]));
 // Use playback order, since several messages can share the same timestamp.
 const counts=new Map();
 for(let i=0;i<=playback.index;i++){
  const k=pair(playback.items[i]);
  counts.set(k,(counts.get(k)||0)+Number(!isCreation(playback.items[i])))
 }
 return counts
}
// Pick a few independent conversations per team. Keep the full message index
// for inspecting a member, opening a pair and replaying the unfiltered history.
function crosses(a,b,c,d){
 const side=(p,q,r)=>(q.x-p.x)*(r.y-p.y)-(q.y-p.y)*(r.x-p.x);
 return side(a,b,c)*side(a,b,d)<0&&side(c,d,a)*side(c,d,b)<0
}
function topPairs(rates){
 const visible=new Set();
 for(const team of job.teams){
  const members=new Set(team.members.map(m=>m.id));
  const ranked=[];
  for(const [k,items] of links){
   const n=rates.get(k);
   if(!n)continue;
   const m=items[0];
   const a=m[1],b=m[2];
   if(!points.has(a)||!points.has(b))continue;
   if(/^(?:[A-Z]|L[0-9]+)~(?:[A-Z]|L[0-9]+)$/.test(k)){visible.add(k);continue}
   if(job.pool?(!members.has(a)&&!members.has(b)):(!members.has(a)||!members.has(b)))continue;
   ranked.push({k,a,b,score:n})
  }
  const used=new Set(),paths=[];
  for(const {k,a,b} of ranked.sort((x,y)=>y.score-x.score)){
   if(used.has(a)||used.has(b))continue;
   const p=points.get(a),q=points.get(b);
   if(paths.some(([c,d])=>crosses(p,q,c,d)))continue;
   paths.push([p,q]);visible.add(k);used.add(a);used.add(b);
   if(used.size>=6)break
  }
 }
 return visible
}
let lastPaths='';
function paint(){
 const preview=playback?'':hovered;
 if(space)updateNotices();
 const rates=messageCounts();
 const visible=playback?playback.items.slice(0,playback.index+1):msgs;
 const launches=new Map(visible.filter(isCreation).map(m=>[pair(m),m]));
 const directions=new Set(visible.map(m=>m[1]+'~'+m[2]));
 const legend=$('frequency');
 if(legend)legend.title='实线越粗，双方在本任务中互发的消息越多。虚线表示团队归属，创建派工不计入交流量。';
 edges=[];
 const rows=[],key=selected||preview,near=new Set(key.split('~')),lit=new Set();
 const highlight=playback&&active?pair(active):key.includes('~')?key:'';
 const dense=$('scene').classList.contains('dense');
 const simplified=dense&&$('lineMode').value==='top';
 const shortlist=simplified&&!key&&!playback?topPairs(rates):null;
 const line=(a,b,color,opacity,width,k='',flow=false,linked=false)=>{
  const keyOfLine=[a,b].sort().join('~');
  if(!k&&launches.has(keyOfLine))return;
  if(!k&&links.has(keyOfLine)&&(rates.get(keyOfLine)||signals.has(keyOfLine)||keyOfLine===highlight||key===a||key===b))return;
  const p=points.get(a),q=points.get(b);if(!p||!q)return;
  let d=curve(p,q,historyMode),path='<path '+(linked?'class="related" ':'')+(k?'data-count="'+rates.get(k)+'" ':'stroke-dasharray="3 5" ')+'fill="none" d="'+d+'" stroke="'+color+'" stroke-width="'+width+'" opacity="'+opacity+'"/>';
  if(k){
   const reverse=directions.has(b+'~'+a);
   const y=(p.y+q.y)/2,same=p.side===q.side;
   const pull=historyMode?(same?Math.min($('scene').clientWidth*.25,54+Math.abs(p.y-q.y)*.64):Math.abs(q.x-p.x)*.42):Math.min($('scene').clientWidth*.14,36+Math.abs(p.y-q.y)*.26);
   const x=(p.x+q.x)/2-(same?p.side*pull*.75:0);
   const angle=Math.atan2(q.y-p.y,(q.x-p.x)*(historyMode?.58:.48))*180/Math.PI;
   path+='<path d="M1 -3L5 0 1 3'+(reverse?'M-1 -3L-5 0 -1 3':'')+'" fill="none" stroke="'+color+'" stroke-width="1.6" opacity="'+opacity+'" transform="translate('+x+' '+y+')rotate('+angle+')"/>';
  }
  if(k)path+='<path class="hit" d="'+d+'" data-pair="'+esc(k)+'"><title>'+esc((launches.has(k)?launches.get(k)[5]+' · '+names(launches.get(k)[1])+' → '+names(launches.get(k)[2]):names(a)+' 与 '+names(b))+'，累计交流 '+rates.get(k)+' 条')+'</title></path>';
  if(flow&&!reduce())path+='<g class="signal"'+(historyMode?' visibility="hidden"':'')+'>'+Array.from({length:12},(_,i)=>{
   const dot='<circle r="'+(4-i*.31)+'" fill="'+(i?'#7bffe0':'#fff')+'" opacity="'+(1-i*.082)+'">';
   const timing=' begin="'+(i*.032)+'s" dur="2.12s"';
   const motion=historyMode?'<set attributeName="visibility" to="visible"'+timing+'/><animateMotion'+timing+' path="'+d+'"/>':'';
   return dot+motion+'</circle>'
  }).join('')+'</g>';
  if(!historyMode){
   edges.push({p,q,start:signals.get(k)?.start});
   path=(flow?'<g class="transmitting">':'<g>')+path+'</g>'
  }
  rows.push(path)
 };
 if((job.pool||!historyMode)&&!key&&!playback){
  for(const t of job.teams){
   if(t.id!=='root')line('root',t.id,'#8aa5f6',.47,1.05);
   if(simplified&&!job.pool)continue;
   for(const m of t.members)if(job.pool||m.mode!=='retired'&&m.mode!=='end')line(t.id,m.id,state(m)==='active'?'#78daca':'#758fc6',key?.12:dense?.16:state(m)==='active'?.49:.36,1.05)
  }
 }
 const late=[];
 const retired=new Set(people.filter(m=>m.mode==='retired').map(m=>m.id));
 for(const [k,l] of links){
  if(playback&&!rates.has(k))continue;
  const signal=signals.get(k);
  const launch=launches.get(k);
  const msg=signal?.m||(playback&&k===highlight?active:launch||l[0]),a=msg[1],b=msg[2];
  const linked=k===key||a===key||b===key,main=!!signal||k===highlight&&(!key||linked),cross=/^(?:[A-Z]|L[0-9]+)~(?:[A-Z]|L[0-9]+)$/.test(k);
  if(!launch&&!historyMode&&!playback&&!linked&&(retired.has(a)||retired.has(b)))continue;
  if(key&&!linked&&(!signal||selected))continue;
  if(!launch&&!historyMode&&!main&&shortlist&&!shortlist.has(k))continue;
  if(linked||signal){near.add(a);near.add(b)}
  if(!launch&&!historyMode&&!main&&!linked&&!cross&&!rates.get(k))continue;
  const flowing=!!signal||!!playback&&main;
  if(flowing){lit.add(a);lit.add(b)}
  const bright=main||linked,n=rates.get(k);
  const dispatch=[a,b].some(id=>id==='root'||/^(?:[A-Z]|L[0-9]+)$/.test(id));
  const opacity=main?.98:linked?.96:cross?.72:launch&&!n?(dense?.34:.68):dense?(dispatch?.18:.49):n?.72:.36;
  const weight=(flowing?1.7:linked?1.45:.85)+Math.log2(1+n)*(dense?.72:1.06);
  const args=[a,b,main?'#78ffe0':linked?'#71f3d4':cross?'#b1a2fb':launch&&!n?'#a2baff':n?'#8dbaff':'#809dd7',opacity,weight,k,flowing,linked];
  if(bright)late.push(args);else line(...args)
 }
 late.forEach(args=>line(...args));
 const paths=rows.join('');
 // Keep event targets intact on polls with no change to the visible links.
 if(!space?.panel&&!playback)$('links').querySelector('.pointer')?.remove();
 if(paths!==lastPaths||playback||!$('links').childElementCount){
  const pointer=space?.panel&&$('links').querySelector('.pointer');
  $('links').innerHTML=paths;lastPaths=paths;
  if(pointer)$('links').append(pointer)
 }
 if(playback&&historyMode)$('links').setCurrentTime((playback?.elapsed||0)/1000);
 if(space){
  edges.forEach((edge,i)=>{
   const group=$('links').children[i];
   edge.lines=group.querySelectorAll('path:not([transform])');
   edge.arrow=group.querySelector('[transform]');
   edge.trail=group.querySelectorAll('circle')
  });
  syncEdges(performance.now());
  if(signals.size&&!reduce()&&!signalFrame)signalFrame=requestAnimationFrame(tickScene)
 }
 for(const b of document.querySelectorAll('.person')){
  const id=b.dataset.agent;b.classList.toggle('preview',id===preview);b.setAttribute('aria-pressed',id===selected);b.classList.toggle('dim',!!key&&!near.has(id));b.classList.toggle('lit',lit.has(id))
 }
}
function locate(){
 if(space)space.panel=null;
 const el=$('bubble'),a=active&&points.get(active[1]);if(!a){el.hidden=true;return}
 const w=$('scene').clientWidth,h=$('scene').clientHeight,left=a.x<w/2;
 const bw=el.offsetWidth,bh=el.offsetHeight,box=$('scene').getBoundingClientRect();
 const obstacles=space?[]:[...document.querySelectorAll('#nodes .orb,#nodes .caption')].map(b=>{const rect=b.getBoundingClientRect();return [rect.left-box.left-10,rect.top-box.top-9,rect.right-box.left+10,rect.bottom-box.top+9]});
 if(space){
  for(const p of space.all)obstacles.push([p.x-p.l-3,p.y-p.top-3,p.x+p.rgt+3,p.y+p.bot+3])
 }
 const tx=left?a.x+a.r+18:a.x-a.r-bw-18,ty=a.y-bh/2;
 let best={cost:Infinity};
 const samples=[];
 if(historyMode){
  const path=$('links').querySelector('.hit[data-pair="'+CSS.escape(pair(active))+'"]');
  if(path){
   const length=path.getTotalLength();
   for(let i=1;i<12;i++){
    const p=path.getPointAtLength(length*i/12);samples.push([p.x,p.y])
   }
  }
 }else if(space&&points.has(active[2])){
  const b=points.get(active[2]),[cx,cy]=bow(a,b,edges.find(e=>e.p===a&&e.q===b)?.turn);
  for(let u=.1;u<.95;u+=.1)samples.push([(1-u)**2*a.x+2*u*(1-u)*cx+u*u*b.x,(1-u)**2*a.y+2*u*(1-u)*cy+u*u*b.y])
 }
 for(let x of [tx,w/2-bw/2,...Array.from({length:Math.ceil(w/10)},(_,i)=>i*10)]){
  x=Math.max(8,Math.min(w-bw-8,x));
  for(let y=8;y<h-bh-6;y+=6){
   const overlap=obstacles.reduce((s,[l,t,r,b])=>s+Math.max(0,Math.min(x+bw,r)-Math.max(x,l))*Math.max(0,Math.min(y+bh,b)-Math.max(y,t)),0);
   let cost=overlap*10+Math.abs(x-tx)+Math.abs(y-ty);
   if(cost>=best.cost)continue;
   for(const [px,py] of samples)if(px>x-6&&px<x+bw+6&&py>y-6&&py<y+bh+6)cost+=110;
   if(cost<best.cost)best={x,y,cost}
  }
 }
 const {x,y}=best;
 el.style.left=x+'px';el.style.top=y+'px';
 if(space)space.panel={x:x+bw/2,y:y+bh/2,l:bw/2+2,rgt:bw/2+2,top:bh/2+2,bot:bh/2+2};
 const tail=!space&&Math.abs(x-tx)<2&&a.y>y+12&&a.y<y+bh-12;
 el.className=tail?left?'fromL':'fromR':'free';
 el.style.setProperty('--pin',a.y-y-6+'px');
 $('links').querySelector('.pointer')?.remove();
 if(!tail){
  const toX=left?x:x+bw,toY=y+bh/2;
  $('links').insertAdjacentHTML('beforeend','<path class="pointer" d="M'+[a.x,a.y]+' Q'+[a.x,toY]+' '+[toX,toY]+'" fill="none" stroke="#98dff2" stroke-opacity=".72" stroke-dasharray="3 5"/>')
  if(space)syncEdges(performance.now())
 }
}
function bubble(m,kind){
 active=m;$('bubble').dataset.kind=kind;
 if(playback)for(const el of board.querySelectorAll('.arrived'))el.classList.remove('arrived');
 paint();
 const el=$('bubble');el.hidden=false;el.dataset.message=m[0];
 el.innerHTML='<div class="row"><b>'+esc((names(m[1]))+' → '+(names(m[2])))+'</b><span>'+kind+'</span><time>'+fmt(m[3])+'</time></div><p>'+esc(excerpt(m))+'</p>';
 el.title=kind+' '+fmt(m[3])+'　查看双方对话';locate();
}
// Keep the message order fixed while live arrivals update the rest of the board.
const interval=4400;
let playback=null,frame=0;
function stop(keepLive=false){
 cancelAnimationFrame(frame);
 if(!keepLive){
  for(const item of notices.values())item.el.remove();
  notices.clear();arrivals.clear()
 }
 cancelAnimationFrame(signalFrame);signalFrame=0;clearTimeout(expiryTimer);signals.clear();if(keepLive)expireSignals();hovered='';
 playback=null;active=null;$('bubble').hidden=true;
 $('links').unpauseAnimations();
 if(space)space.panel=null
}
function playerControls(){
 const p=playback;
 $('control').classList.toggle('replaying',!!p);
 $('key').hidden=!!p;$('player').hidden=!p;
 if(!p)return;
 const label=p.done?'重播':p.paused?'继续':'暂停';
 $('togglePlay').innerHTML=icon(p.paused?playIcon:pauseIcon,15)+'<span>'+label+'</span>';
 $('togglePlay').setAttribute('aria-label',p.done?'重新回放':label+'回放');
 $('seek').max=p.items.length;$('seek').value=p.index+1;
 $('seek').disabled=p.items.length===1;
 $('seek').setAttribute('aria-valuetext','第 '+(p.index+1)+' 条，共 '+p.items.length+' 条');
 $('position').textContent=(p.index+1)+' / '+p.items.length;
}
function showFrame(index){
 const p=playback;
 p.index=index;p.elapsed=0;p.done=false;p.last=performance.now();
 playerControls();
 bubble(p.items[index],isCreation(p.items[index])?p.items[index][5]:'回放');
 $('bubble').scrollIntoView({block:'nearest',inline:'nearest'})
}
function tickReplay(now){
 const p=playback;
 if(!p||p.paused)return;
 p.elapsed+=Math.max(0,now-p.last)*Number($('speed').value);p.last=now;
 if(p.elapsed>=interval){
  if(p.index+1===p.items.length){
   p.paused=p.done=true;playerControls();return
  }
  showFrame(p.index+1)
 }else if(!reduce()&&p.elapsed<2600){
  if(historyMode){
   $('links').setCurrentTime(p.elapsed/1000);
   if(p.elapsed>1880)$('nodes').querySelector('[data-agent="'+CSS.escape(active[2])+'"]')?.classList.add('arrived')
  }
  else syncEdges(now,true)
 }
 frame=requestAnimationFrame(tickReplay)
}
function toggleReplay(){
 const p=playback;
 if(!p)return;
 cancelAnimationFrame(frame);
 p.paused=!p.paused;
 if(p.done)showFrame(0);
 p.last=performance.now();playerControls();
 if(!p.paused)frame=requestAnimationFrame(tickReplay)
}
function replay(){
 const items=list().reverse();
 if(!items.length)return;
 if(!historyMode&&items.some(m=>!points.has(m[1])||!points.has(m[2])))go(index,true,selected,tab);
 stop();
 playback={items,paused:false};
 $('links').pauseAnimations();
 showFrame(0);$('togglePlay').focus({preventScroll:true});
 frame=requestAnimationFrame(tickReplay)
}
$('togglePlay').onclick=toggleReplay;
$('seek').oninput=()=>{if(playback)showFrame(Number($('seek').value)-1)};
$('exitPlay').onclick=()=>{
 stop();heading();paint();$('play').focus({preventScroll:true})
};
const panel=$('panel');
import('./formula.js').then(({ watchMath }) => watchMath(panel, $('bubble'))).catch(err => console.warn('Formula rendering unavailable', err));
function cacheSummary(meter){
 if(!meter?.turns)return '';
 const {turns,metered,usage,first_usage:first,last_usage:last}=meter;
 if(!usage?.inputTokens||metered!==turns)return '<small>缓存统计不完整 · 已记录 '+Number(metered)+' / '+Number(turns)+' 轮</small>';
 const pct=(hit,total)=>{
  if(!(total>0))return '暂无';
  const value=(hit*100/total).toFixed(2);
  return value==='90.00'&&hit*10<total*9?'&lt;90%':value+'%';
 };
 const input=Number(usage.inputTokens),hit=Number(usage.cachedInputTokens);
 const warm=first?pct(hit-first.cachedInputTokens,input-first.inputTokens):'暂无';
 return '<details><summary>缓存命中率 · 全程 '+pct(hit,input)+' · 去首轮 '+warm+'</summary>'+
  '<p>'+esc([meter.provider,meter.model,meter.runtime].filter(Boolean).join(' · '))+'<br>已缓存 '+hit+' / '+input+' 输入 Token<br>未缓存 '+(input-hit)+' · 输出 '+Number(usage.outputTokens)+
  (first?'<br>首轮命中 '+Number(first.cachedInputTokens)+' / '+Number(first.inputTokens)+' · 共 '+Number(turns)+' 轮':'')+
  (last?'<br>最近一轮 '+pct(last.cachedInputTokens,last.inputTokens):'')+'</p></details>';
}
function workLine(person,link=true){
 const a=person.activity,tag=link?'button':'section';
 const subject=a.subject.replace(/\s+/g,' ').replace(/^【[^】]+】/,'').split(/[。！？]/)[0];
 return '<'+tag+' class="workLine" data-work="'+esc(person.id)+'" '+(link?'data-pick="'+esc(person.id)+'"':'')+'>'+
  avatar(person.id,28)+'<span><strong>'+esc(names(person.id))+'</strong><b data-mode="'+esc(person.mode)+'">'+esc(a.phase)+'</b>'+
  '<time>'+ (a.at?fmt(a.at):'')+'</time><span class="what">'+esc(subject)+'</span>'+
  (a.last?'<small>'+esc(a.last)+'</small>':'')+'</span></'+tag+'>';
}
function activityCard(g,m){
 if((m||g).activity&&!job.end)return workLine(m||g,false);
 const orders=g.dispatch.filter(d=>!m||d.to.includes(m.id));
 const latest=orders.at(-1), note=orders.slice().reverse().find(d=>d.reason);
 const active=(m||g).mode==='active';
 let phase=status[(m||g).mode], body='';
 if(m){
  if(active)phase=({experiment:'执行实验',host_job:'执行主机任务',thinking:'等待模型回复',testing:'运行测试',checking:'检查结果',baseline:'验证基线',replay:'重放验证',recovering:'恢复执行',resuming:'继续任务'})[m.phase]||'执行任务';
  else if(m.status==='done')phase='已交付';
  else if(m.status==='pending'&&!orders.length&&!m.progress&&g.id!=='root'&&['ready','sleep'].includes(m.mode))phase='尚未派工';
  body=active?(m.progress||note?.reason||m.work):'';
 }else{
  if(active)phase=({experiment:'执行实验',reviewing:'分析结果与决策'})[latest?.action]||'工作中';
  body=note?.reason||'';
 }
 const label=(m?m.name:names(g.id))+' · '+phase;
 const when=latest?.at?' · '+fmt(latest.at)+' '+(m?'派工':'记录'):'';
 const prefix=body&&(!active||note!==latest)&&!m?'上次记录 · ':'';
 return '<section class="activityCard"><b>'+esc(label)+'</b><small>'+esc(when)+'</small>'+(body?'<p>'+esc(prefix+body)+'</p>':'')+'</section>';
}
const entry=(id,text,sub)=>'<button class="entry" data-pick="'+id+'">'+avatar(id,28)+'<span><b>'+esc(text)+'</b><small>'+esc(sub)+'</small></span>'+icon(arrow,15)+'</button>';
function row(m){
 if(m[4]===undefined)return '<p class="sub" data-loading="'+esc(m[0])+'">'+esc(names(m[1])+' → '+names(m[2]))+' · 正在读取…</p>';
 return '<details '+(isCreation(m)&&selected===pair(m)?'open ':'')+'class="flow" data-message="'+esc(m[0])+'"><summary><span class="contact">'+avatar(m[1],21)+'<span>'+esc(names(m[1]))+'</span><i></i>'+avatar(m[2],21)+'<span>'+esc(names(m[2]))+'</span><time>'+esc((m[5]?m[5]+' · ':'')+shortDate(m[3]))+'</time></span><span class="excerpt">'+esc(excerpt(m))+'</span></summary><p class="raw">'+esc(m[4])+'</p>'+(selected===pair(m)?'':'<button class="textbtn" data-pair="'+esc(pair(m))+'">只看双方对话</button>')+'</details>'
}
function issue(m){
 if(m.mode!=='alert')return '';
 if(m.status==='uncertain')return m.error?.includes('WebSocketTimeoutException')?'回复超时，交付待确认':'执行结果待确认';
 return '需要检查'
}
function reportBody(report){
 if(!report)return '';
 const notes=[['依据',report.evidence],['反例与局限',report.counterexample],['资源消耗',report.cost]];
 return '<p class="point">'+esc(report.finding)+'</p><p>下一步 · '+esc(report.next_step)+'</p>'+
  '<details><summary>证据、反例与消耗</summary>'+notes.map(([label,value])=>'<h3>'+label+'</h3><p class="raw">'+esc(value)+'</p>').join('')+'</details>'
}
function goalProofs(progress){
 const checks=Object.entries(progress?.checks||{});
 if(!checks.length)return '';
 const rows=checks.map(([name,check])=>{
  const refs=Object.entries(check.proofs||{});
  const label={open:'待补证',review:'待一休复核',limited:'证据受限',verified:refs.length?'回执已核对':'负责人自评'}[check.state]||'待核对';
  const metrics=refs.map(([id,p])=>{
   const summary=p.kind==='tested'?'测试 '+p.passed+'/'+p.total:p.kind==='implemented'?'已生成产物':
    Object.entries(p.metrics||{}).map(([k,v])=>k+' '+v).join(' · ');
   return '<p class="raw">'+esc(id+' · '+summary)+'</p>';
  }).join('');
  return '<h3>'+esc(name)+' · '+label+'</h3>'+metrics+'<p class="raw">'+esc([check.issue||check.evidence,check.followup].filter(Boolean).join(' · '))+'</p>';
 });
 return '<details><summary>验收依据 · '+checks.length+' 项</summary>'+rows.join('')+'</details>';
}
function researchBranches(study={}){
 const {branches={},trial_stats:trials={},findings={}}=study;
 const phases={explore:'探索',verify:'独立复验',scale:'扩大验证',paused:'等待',stopped:'已止损',done:'已完成'};
 const items=Object.values(branches);
 const stale=b=>!!b.needs_review?.length;
 const pending=items.filter(stale).length;
 const rows=items.sort((a,b)=>Number(stale(b))-Number(stale(a))||b.number-a.number).map(b=>{
  const trial=trials[b.id];
  const facts=[b.parent&&('来自 '+b.parent),trial&&('实跑 '+trial.count+' 次 · 含排队 '+trial.elapsed+' 秒'),
   stale(b)&&'依赖的成果已撤回'];
  return '<h3>'+esc((stale(b)?'待复核':phases[b.phase])+' · '+b.id)+'</h3>'+
   '<p class="point">'+esc(b.hypothesis)+'</p><p class="raw">'+esc(b.finding)+'</p>'+
   '<small>'+esc(facts.filter(Boolean).join(' · '))+'</small>'+
   '<p class="raw">'+esc('止损条件 · '+b.stop_when)+'</p>'+
   '<p class="raw">'+esc('取舍 · '+b.reason)+'</p>';
 });
 const posts=Object.values(findings).sort((a,b)=>b.at-a.at).map(p=>{
  const metrics=Object.entries(p.metrics||{}).map(([name,value])=>name+' '+value).join(' · ');
  return '<h3>'+esc((p.withdrawn?'已撤回':'已共享')+' · '+p.branch)+'</h3><p class="raw">'+esc(p.summary)+'</p>'+
   (p.withdrawn?'':p.diagnostic?'<p class="warning">样本不足，仅作诊断</p>':'<p class="point">'+esc(metrics)+'</p>')+'<small>'+esc(p.receipt)+'</small>';
 });
 return (rows.length?'<details><summary>研究分支 · '+rows.length+' 条'+(pending?' · '+pending+' 条待复核':'')+'</summary>'+rows.join('')+'</details>':'')+
   (posts.length?'<details><summary>跨队成果 · '+posts.length+' 条</summary>'+posts.join('')+'</details>':'');
}
function topicBody(g){
 const topic=g.agenda?.current;
 if(!topic)return '';
 const parts={support:'已有证据',alternative:'潜在反例',metric_review:'指标审查',unknowns:'未解决问题',next_test:'下一步决策',response:'回应'};
 const revision=g.agenda.history.slice(0,-1).reverse().map(r=>{
  const delta=Object.entries(r.changes).map(([k,v])=>'<p><b>'+esc(parts[k]||'假设')+'</b>　'+esc(v)+'</p>').join('');
  return '<h3>第 '+r.number+' 次决策</h3>'+delta
 });
 const debate=(g.debate||[]).map(m=>'<p class="raw"><b>'+esc(names(m[1])+' → '+names(m[2])+' · '+m[5])+'</b><br>'+esc(m[4])+'</p>');
 const more=(label,items)=>items.length?'<details><summary>'+label+' · '+items.length+'</summary>'+items.join('')+'</details>':'';
 return '<section class="topic"><h3>'+esc(g.leadName)+' · 当前假设</h3><p class="point">'+esc(topic.hypothesis)+'</p>'+
   Object.entries(parts).filter(([k])=>topic[k]).map(([k,l])=>'<p><b>'+l+'</b>　'+esc(topic[k])+'</p>').join('')+
   debate.slice(0,1).join('')+more('此前讨论',debate.slice(1))+more('此前修订',revision)+'</section>'
}
function researchSummary(g){
 const {scheduler:s,notification:n}=g.study||{};
 const wait={gpu:'等待 GPU',model:'等待模型',data:'等待数据',peer:'等待另一位 Astra 回复',sleep:'主动休眠',source:'查阅原文',blocked:'排障复查'};
 const state={blocked:'持续阻塞',waiting:wait[s?.kind],available:'条件已满足，待核验开工',elapsed:'休眠到期',timeout:'等待超时',started:'已进入执行位',verified:'执行回执成功',failed:'执行回执异常',recheck:'阻塞复查'};
 const note={pending:'通知待投递',queued:'通知已入队',sending:'正在通知一休',started:'一休已开始处理',completed:'一休本轮处理完成',failed:'一休处理未完成',unknown:'通知待核实',cancelled:'通知已取消'};
 const labels=[!g.closed&&state[s?.state],n&&note[n.state]&&('第 '+n.number+' 次决策 · '+note[n.state])].filter(Boolean);
 const branches=researchBranches(g.study||{});
 const agenda=topicBody(g),units=g.latest?.support;
 const insufficient=units&&!units.sufficient;
 const warning=insufficient?'<p class="warning">找不到足够可比数据 · '+esc(units.unit)+' '+esc(String(units.count??'未核实'))+' / '+units.minimum+' · 仅作诊断</p>':'';
 if(agenda)return warning+agenda+(labels.length?'<small>'+esc(labels.join(' · '))+'</small>':'')+
  '<details><summary>实验记录与回执</summary>'+reportBody(g.latest?.report)+branches+goalProofs(g.study?.goal_review)+'</details>';
 if(!g.latest&&!labels.length&&!g.study?.goal_review&&!branches)return '';
 return warning+'<h3>'+esc(g.leadName)+' · 研究进展</h3>'+reportBody(g.latest?.report)+
   (labels.length?'<small>'+esc(labels.join(' · '))+'</small>':'')+branches+goalProofs(g.study?.goal_review)
}
function inspect(fill=false){
 $('updates').hidden=true;
 $('overview').setAttribute('aria-pressed',tab==='overview');$('mail').setAttribute('aria-pressed',tab==='mail');$('mail').textContent='交流记录 '+list().length;
 const m=people.find(m=>m.id===selected),t=job.teams.find(t=>t.id===selected),pairView=selected.includes('~');
 const title=selected?selected.split('~').map(names).join(' ↔ '):'全队';
 const origin=pairView&&history.state?.origin;
 const back=origin?'<button class="textbtn back" data-back>'+icon('M15 5l-7 7 7 7',16)+'返回 '+esc(names(origin))+'</button>':'';
 const base=selected?back+'<div class="row"><h2>'+esc(title)+'</h2><button class="textbtn" data-reset>返回全队</button></div>':'';
 if(!fill)$('right').scrollTop=0;
 if(tab==='mail'){
  if(job.preview){panel.innerHTML=base+'<p class="sub" role="status">正在读取交流记录…</p>';return}
  panel.innerHTML=base+'<input class="stack" type="search" id="q" aria-label="搜索消息" placeholder="搜消息或成员"><div id="thread"></div><button id="more" class="button more">查看更多</button>';
  let n=0,items=[];
  function more(){ $('thread').insertAdjacentHTML('beforeend',items.slice(n,n+14).map(row).join(''));n+=14;$('more').style.display=n>=items.length?'none':'flex' }
  function filter(){const q=$('q').value.toLowerCase();items=list().filter(m=>[names(m[1]),names(m[2]),m[4],m[5]].join(' ').toLowerCase().includes(q));items=threadOrder(items);
   n=0;$('thread').innerHTML=items.length?'':'<p>没有匹配的消息</p>';more()}
  $('q').oninput=filter;$('more').onclick=more;filter();return
 }
 const results=people.filter(m=>!t||m.group===t.id);
 const work=results.filter(m=>['active','alert'].includes(state(m))).sort((a,b)=>Number(state(b)==='alert')-Number(state(a)==='alert'));
 let html=base;
 if(m){
  const evidence=m.tests.total?'固定测试 '+m.tests.passed+' / '+m.tests.total:'';
  html+='<div class="flex stack">'+avatar(m.id,43)+'<span><b class="headName">'+esc(m.roleName||m.name)+'</b><small style="display:block">'+status[state(m)]+(m.status==='done'?' · 已交付':'')+'</small></span></div>';
  html+=activityCard(job.teams.find(g=>g.id===m.group),m);
  if(m.owner)html+='<div class="row"><small>创建者 · Owner</small><b>'+esc(m.owner)+' · '+esc(m.ownerId)+'</b></div>'+m.requested.map(x=>'<p>请求来自 '+esc(x)+'</p>').join('');
  html+=cacheSummary(m.meter);
  html+='<h3>负责什么</h3><p>'+esc(m.work)+'</p>';
  if(m.work!==m.task)html+='<details><summary>任务原文</summary><p class="raw">'+esc(m.task)+'</p></details>';
  const membership=m.membership;
  if(membership){
   const joined=membership.joined?'第 '+membership.joined+' 次决策加入'+(membership.replaces?' · 接替 '+membership.replaces:''):'';
   const left=membership.released?'第 '+membership.released+' 次决策退役'+(membership.successor?' · 交给 '+membership.successor:''):'';
   html+='<h3>成员交接</h3><p>'+[joined,left,membership.reason].filter(Boolean).map(esc).join('<br>')+'</p>';
  }
  if(m.transfer)html+='<h3>负责人接手</h3><p>'+esc(names(m.group)+' · '+fmt(m.transfer.at))+'</p><p>'+esc(m.transfer.reason)+'</p><small>此前报错 · '+esc(m.error||'执行失败')+'</small>';
  const problem=issue(m);
  if(problem)html+='<h3 class="warning">'+esc(problem)+'</h3>'+(m.error?'<small>'+esc(m.error)+'</small>':'');
  if(m.slow&&!['end','retired'].includes(m.mode))html+='<p class="warning">等待模型回复 '+Number(m.slow)+' 秒</p>';
  const progress=m.finding||(m.progress==='负责人已下达修正方案，按新要求恢复'?'已收到修正指令':m.progress),prior=!!problem||['end','retired'].includes(m.mode)&&m.status!=='done';
  if(progress||evidence){
   const title=prior?'此前记录':m.finding?'结论':'最近进展';
   html+='<h3>'+title+'</h3><p>'+esc(progress||evidence)+'</p>';
   if(evidence&&progress)html+='<small>'+esc(evidence)+'</small>'
  }
  const chats=[...links].filter(([k,l])=>has(l[0],m.id)).sort((a,b)=>b[1].length-a[1].length);
  if(chats.length)html+='<h3>联系过的人</h3>'+chats.map(([k,l])=>{
   const peer=k.split('~').find(x=>x!==m.id);return '<button class="entry" data-pair="'+esc(k)+'">'+avatar(peer,24)+'<span>'+esc(names(peer))+'</span><small>'+l.length+' 条</small>'+icon(arrow,14)+'</button>'
  }).join('')
 }else{
  if(t)html+=cacheSummary(t.meter);
  if(!t&&job.workflow){
   const w=job.workflow;
   html+='<div class="row"><small>工作流 · '+esc(w.name)+'</small><b>第 '+w.step+' / '+w.steps+' 步</b></div>';
   html+='<p class="raw">'+triggerText({type:w.trigger})+' · '+esc(w.event)+'</p>';
  }
  if(!t&&job.materials?.length){
   html+='<h3>本次引用</h3>'+job.materials.map(item=>{
    const recipient=records[0].agents[item.recipient]?.name||'全队';
    return '<div class="row"><button class="textbtn" data-ref="'+esc(item.ref)+'">'+esc(item.ref)+'</button><small>'+esc(recipient)+'</small></div>';
   }).join('');
  }
  if(job.pool){
   const count=results.filter(x=>x.mode!=='retired').length;
   let label='任务成员池 · 含休眠',value=count+' / '+job.capacity;
   if(!job.capacity){
    label='成员创建';value='本次未开放';
   }else if(job.end||t){
    label=t?'该负责人累计创建':'累计创建 · 在册上限 '+job.capacity;
    value=results.length+' 名成员';
   }
   html+='<div class="row"><small>'+esc(label)+'</small><b>'+esc(value)+'</b></div>';
  }
  const activityVisible=job.pool&&!job.end&&job.teams.some(g=>g.activity);
  if(activityVisible){
   const rows=(t?[t]:job.teams).flatMap(g=>[g,...g.members]).filter(x=>x.activity&&x.mode!=='retired');
   html+='<h3>当前工作</h3>'+rows.map(x=>workLine(x,x!==t)).join('');
  }
  html+=(t?[t]:job.teams).map(researchSummary).join('');
  if(!t&&job.consumption){
   const used=job.consumption;
   html+='<details><summary>任务用量</summary>'+[['model_calls','模型调用（含在途）'],['tools','工具调用'],['tokens','已报告 Token']].map(([key,label])=>{
    const cap=used.limits[key],n=used[key];
    return '<div class="row"><small>'+label+'</small><b>'+Number(n).toLocaleString()+(cap?' / '+Number(cap).toLocaleString():'')+'</b></div>'
   }).join('')+'</details>'
  }
  if(!job.end&&!job.preview&&!activityVisible){
   const visible=t?[t]:job.teams;
   const activity=visible.map(g=>activityCard(g)+g.members.filter(x=>x.mode==='active').map(x=>activityCard(g,x)).join('')).join('');
   html+=visible.some(g=>g.agenda)?'<details><summary>成员活动</summary>'+activity+'</details>':'<h3>当前工作</h3>'+activity;
  }
  const current=job.end?results:results.filter(x=>!x.membership?.released);
  const count=current.filter(x=>x.status==='done').length;
  if(!job.end)for(const g of (t?[t]:job.teams)){
   if(g.roster)html+='<div class="row"><small>'+esc(names(g.id))+' · 在册助手</small><b>'+g.roster.count+' / '+g.roster.limit+'</b></div>';
  }
  const study=!t && job.revisions?.length ? job.revisions : null;
  if(study){
   const questions=study.filter(v=>v.current&&v.field==='question');
   html+='<h3>共同研究问题</h3>'+(questions.length?questions.map(v=>'<small>'+esc(v.name)+' · v'+v.number+'</small><p class="point">'+esc(v.text)+'</p>').join(''):'<p class="point">'+esc(job.goal)+'</p>');
   html+='<details id="studyHistory"><summary>问题与方案的演变 · '+study.length+' 版</summary><h3>原始目标</h3><p class="raw">'+esc(job.goal)+'</p>'+[...study].reverse().map(v=>
     '<details><summary>'+esc('v'+v.number+' · '+v.name+' · '+(v.field==='question'?'问题':'方案')+(v.parents.length?' · 接续 '+v.parents.map(n=>'v'+n).join('、'):''))+'</summary><p class="raw">'+esc(v.text)+'</p></details>').join('')+'</details>'
  }
  const goal=study?'':t?.goal||job.goal;
  if(!study&&(t||job.teams.length===1))html+='<span class="label">'+((t||job).terminated?'已终止':job.end?'任务已结束':'任务目标')+'</span><p class="goal">'+esc(goal.length>130?(t?.title||job.name):goal)+'</p>';
  if(goal.length>130||t?.acceptance)html+='<details><summary>完整目标与验收</summary><p class="raw">'+esc([goal,t?.acceptance].filter(Boolean).join('\n\n'))+'</p></details>';
  if(current.length)html+='<div class="row"><small>'+(current.length===results.length?'已交付':'在册已交付')+'</small><b>'+count+' / '+current.length+' 人</b></div><div class="meter">'+current.map((_,i)=>'<span class="'+(i<count?'ok':'')+'"></span>').join('')+'</div>';
  if(!t&&job.teams.length>1)html+=job.teams.map(group=>entry(group.id,names(group.id)+' · '+(group.terminated?'已终止':group.closed?'已结束':group.mode==='active'?'工作中':status[group.mode]),group.title)).join('');
  if(job.review)html+='<p class="point">正在复核</p>';
  if(work.length)html+='<h3>'+(work.some(x=>x.mode==='active')?'正在处理':'需处理')+'</h3>'+work.map(x=>entry(x.id,(x.mode==='alert'?'需处理 · ':'')+(x.roleName||x.name),x.mode==='alert'?(x.status==='uncertain'?issue(x):x.error||x.work):x.work)).join('');
  const stopped=(t?[t]:job.teams).filter(g=>g.terminated);
  const sameReason=stopped.length===job.teams.length&&new Set(stopped.map(g=>g.conclusion)).size===1;
  if(stopped.length)html+='<h3>终止原因</h3>'+(sameReason?stopped.slice(0,1):stopped).map(g=>'<p class="point">'+esc((t||sameReason?'':names(g.id)+' · ')+g.conclusion)+'</p>').join('');
  const proposals=study?.filter(v=>v.current&&v.field==='answer')||[];
  const facts=proposals.length?proposals.map(v=>v.name+' · v'+v.number+' · '+v.text):t?[t.conclusion].filter(x=>x&&!t.terminated):job.findings;
  if(facts.length)html+='<h3>'+(proposals.length?(proposals.length>1?'并行方案':'当前方案'):job.pool?'研究结论':'验收结果')+'</h3>'+[...new Set(facts)].map(f=>'<p class="point">'+esc(f)+'</p>').join('');
 }
 const notes=job.notes?.filter(n=>selected?n.author===selected:!job.revisions?.length||!n.revision);
 if(notes?.length)html+='<h3>公开研究笔记</h3>'+notes.slice().reverse().map(n=>'<details><summary>'+esc(names(n.author))+' · '+fmt(n.at)+'</summary><p class="raw">'+esc(n.text)+'</p></details>').join('');
 if(list().length)html+='<div class="row"><h3>最近交流</h3><button class="textbtn" data-thread>全部 '+list().length+' 条</button></div>'+list().slice(0,3).map(row).join('');
 const sources=job.teams.filter(g=>m?g.id===m.group:!t||g===t);
 const orders=sources.flatMap(g=>g.dispatch.filter(d=>!m||d.to.includes(m.id)).map(d=>({...d,lead:g.id}))).sort((a,b)=>b.at-a.at);
 const decisionBody='<details><summary>查看 '+orders.length+' 条记录</summary><input id="orderQ" type="search" placeholder="搜成员或理由" aria-label="搜索派工"><div id="orders"></div></details>';
 if(orders.length)html+='<h3>决策与派工</h3>'+(job.preview?'<small id="loadingOrders">正在读取 '+orders.length+' 条记录…</small>':decisionBody);
 if(!m&&results.length)html+='<h3>成员记录</h3>'+results.map(x=>entry(x.id,names(x.id)+' · '+(x.membership?.released?'已退役':x.status==='done'?'已交付':x.mode==='end'?'未交付':status[x.mode]),x.finding||x.work)).join('');
 if(fill){
  // Keep contact buttons, scroll position and opened evidence attached during delivery.
  for(const el of panel.querySelectorAll('[data-loading]')){
   const item=msgs.find(m=>m[0]===el.dataset.loading);
   if(item)el.outerHTML=row(item)
  }
  if($('loadingOrders'))$('loadingOrders').outerHTML=decisionBody
 }else panel.innerHTML=html;
 if(!job.preview&&orders.length){
  const actions={experiment:'执行实验',reviewing:'分析与决策',dispatch:'派工',wait:'等待',message:'沟通',complete:'已完成',terminate:'已终止',handoff:'交回一休',error:'需处理',continue:'继续',superseded:'已更新'};
  const filter=()=>{$('orders').innerHTML=orders.filter(d=>('#'+d.id+' '+d.to.map(names).join(' ')+' '+d.reason).toLowerCase().includes($('orderQ').value.toLowerCase())).map(d=>'<details><summary><small>'+esc(names(d.lead)+' #'+d.id+' · '+shortDate(d.at))+'</small><br>'+esc([actions[d.action]||d.action,...d.to.map(names)].join(' · '))+'</summary><p class="raw">'+esc(d.reason||'未记录理由')+'</p>'+reportBody(d.report)+'</details>').join('')||'<p>无匹配记录</p>'};
  const search=$('orderQ'),details=search.closest('details');
  search.oninput=filter;
  details.ontoggle=()=>{if(details.open&&!$('orders').hasChildNodes())filter()}
 }
}
const workspace=document.querySelector('main');
const panes=[
 {button:$('openTasks'),key:'tasks',label:'左侧任务栏',narrow:matchMedia('(max-width:1119px)')},
 {button:$('openInfo'),key:'info',label:'右侧详情栏',narrow:matchMedia('(max-width:879px)')}
];
function syncPaneButtons(){
 for(const {button,key,label,narrow} of panes){
  const shown=narrow.matches?document.body.classList.contains(key):!workspace.hasAttribute('data-'+key+'-hidden');
  button.setAttribute('aria-expanded',String(shown));
  button.title=(shown?'收起':'展开')+label;
  button.setAttribute('aria-label',button.title)
 }
}
for(const {button,key,narrow} of panes){
 const attr='data-'+key+'-hidden',pref='swarm.scene.'+key+'.hidden';
 button.insertAdjacentHTML('afterbegin','<svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20" stroke="currentColor" stroke-width="1.5" fill="none"><rect x="1.5" y="2.5" width="17" height="15" rx="2.5"/><rect class="pane" x="'+(key==='tasks'?2:12)+'" y="3" width="6" height="14" stroke="none"/><path d="M'+(key==='tasks'?8:12)+' 3v14"/></svg>');
 try{workspace.toggleAttribute(attr,localStorage.getItem(pref)==='true')}catch(e){console.warn('无法读取侧栏偏好',e.name)}
 button.onclick=()=>{
  if(narrow.matches){
   fromButton=button;drawer(document.body.classList.contains(key)?'':key);return
  }
  const hidden=workspace.toggleAttribute(attr);
  try{localStorage.setItem(pref,String(hidden))}catch(e){console.warn('侧栏偏好仅本次生效',e.name)}
  syncPaneButtons()
 }
}
function drawer(key=''){
 const c=document.body.classList;c.toggle('tasks',key==='tasks');c.toggle('info',key==='info');
 syncPaneButtons();
 $('stage').inert=!!key;$('left').inert=key==='info';$('right').inert=key==='tasks';
 if(key)$(key==='info'?'hideInfo':'hideTasks').focus();else if(fromButton?.isConnected)fromButton.focus({preventScroll:true})
}

function refreshPanel(){
 const right=$('right'),offset=right.scrollTop,focus=document.activeElement;
 if(job.pool&&!job.end){
  const current=new Map(job.teams.flatMap(g=>[g,...g.members]).map(a=>[a.id,a]));
  for(const row of panel.querySelectorAll('[data-work]')){
   const person=current.get(row.dataset.work);
   if(person?.activity){
    const fragment=document.createElement('template');
    fragment.innerHTML=workLine(person,row.matches('button'));
    row.replaceChildren(...fragment.content.firstElementChild.childNodes);
   }
  }
 }
 if(panel.contains(focus)||panel.querySelector('details[open]')||offset>0||$('q')?.value||$('orderQ')?.value){
  $('mail').textContent='交流记录 '+list().length;$('updates').hidden=false;return
 }
 inspect()
}
$('updates').onclick=()=>inspect();
function writeLocation(replace,state=null){
 const hash='#'+new URLSearchParams({run:requested,view:historyMode?'history':'scene',pick:selected,tab});
 if(location.hash!==hash)history[replace?'replaceState':'pushState'](state,'',hash)
}
function go(i,mode,id='',view='overview',open=false,replace=false,state=null){
 if(!job)return;
 stop(!mode&&!historyMode&&space?.index===index&&!job.end);historyMode=mode;selected=id;tab=view;
 if(!links.has(id)&&!people.some(m=>m.id===id)&&!job.teams.some(t=>t.id===id)&&id!=='root')selected='';
 writeLocation(replace,state);heading();draw();inspect();
 if(open&&!mobile()&&workspace.hasAttribute('data-info-hidden'))$('openInfo').click();
 drawer(open&&mobile()?'info':'')
}
function problem(text){
 $('problem').hidden=!text;$('problemText').textContent=text;
 if(!job){$('stamp').textContent=text?'未连接':'正在连接';document.querySelector('h1').textContent=text?'无法打开任务':'正在读取任务'}
}
let failedTarget,navigation;
async function navigate(id,params=null){
 failedTarget=id;
 const target=resolveBatch(id);
 if(!target){problem('找不到这次运行');return}
 if(id===requested&&!params&&job&&!liveError&&$('problem').hidden&&!$('stage').hasAttribute('aria-busy')){
  if(selected||tab!=='overview')go(index,historyMode);
  drawer();return
 }
 const token=++epoch;
 navigation?.abort();
 navigation=new AbortController();
 $('stage').setAttribute('aria-busy','true');
 const button=$('projects').querySelector('[data-index="'+target.id+'"]');
 button?.setAttribute('aria-busy','true');
 try{
  const next=cachedRuns(target)||await loadRuns(target,[],navigation.signal);
  if(epoch!==token)return;
  $('libraryOpen').disabled=false;batch=target;requested=id;index=batch.id;records=next;
  job=normalize(batch,records);live=true;liveError=false;rebuild();problem('');
  projects();stages();
  const mode=params?.get('view');
  go(index,job.terminated||(mode?mode==='history':job.end),params?.get('pick')||'',params?.get('tab')==='mail'?'mail':'overview',false,!!params);
  $('scroll').scrollTo(0,0);
  if(!historyMode&&!job.end){
   const age=Date.now()/1000;
   const fresh=msgs.filter(m=>isCreation(m)&&Math.abs(age-m[3])<signalMs/1000);
   if(fresh.length){signalArrivals(fresh.reverse());paint()}
  }
  if(job.preview)requestAnimationFrame(()=>{if(token===epoch)completePreview(token)});
 }catch(error){
  if(token!==epoch)return;
  console.warn('读取任务失败',id,error);
  problem('读取失败，请重试');if(job)$('stages').value=batch.id
 }finally{button?.removeAttribute('aria-busy');if(token===epoch)$('stage').removeAttribute('aria-busy')}
}
function restore(){
 const params=new URLSearchParams(location.hash.slice(1));
 const id=params.get('run')||groups[0]?.current.id;
 if(id===requested&&job&&batch.runs.length===records.length&&params.has('pick')){
  const state=history.state,scroll=$('scroll').scrollTop;
  go(index,params.get('view')==='history',params.get('pick'),params.get('tab')==='mail'?'mail':'overview',!!state?.contact||!!state?.origin,true,state);
  $('scroll').scrollTop=scroll;
  if(state?.contact){
   $('right').scrollTop=state.offset;
   panel.querySelector('[data-pair="'+CSS.escape(state.contact)+'"]')?.focus({preventScroll:true})
  }
  return
 }
 if(id)return navigate(id,params)
}
$('stages').onchange=e=>navigate(e.target.value);
async function refreshCatalog(){
 const rows=await readJSON('/api/projects');
 groups=catalog(rows);
 if(!groups.length){$('stamp').textContent='已连接';document.querySelector('h1').textContent='暂无任务';projects();return}
 if(!job){projects();await restore();return}
 const latest=resolveBatch(requested);
 if(latest){
  const changed=latest.runs.length!==records.length;
  batch=latest;stages();if(changed)await restore()
 }
 projects()
}
async function completePreview(token){
 try{
  const next=await loadRuns(batch,records,navigation.signal);
  if(token!==epoch)return;
  const offset=$('right').scrollTop;
  const changed=records.some((r,i)=>r.revision!==next[i].revision);
  records=next;job=normalize(batch,records);rebuild();
  heading();if(changed)draw();inspect(!changed);
  $('right').scrollTop=offset
 }catch(error){
  if(token!==epoch)return;
  console.warn('读取历史正文失败',error);
  problem('正文读取失败，请重试')
 }
}
async function sync(){
 if(!job||job.preview||pan||drag||$('stage').hasAttribute('aria-busy'))return;
 const token=epoch,previous=records,next=await loadRuns(batch,records,navigation?.signal);
 if(token!==epoch||drag||pan)return;
 if(liveError){liveError=false;heading()}
 if(next.every((r,i)=>r===previous[i])){
  if(!active&&!playback&&!historyMode&&!job.end&&Math.floor(Date.now()/15000)!==revision){
   revision=Math.floor(Date.now()/15000);paint()
  }
  return
 }
 const old=new Set(msgs.map(m=>m[0])),prevEnd=job.end;
 const current=normalize(batch,next);
 const shape=j=>JSON.stringify(j.teams.map(t=>[t.id,t.mode==='end',t.leadName,...t.members.map(m=>[m.id,m.name,historyMode&&m.mode==='retired'])]));
 const redraw=shape(job)!==shape(current)||prevEnd!==current.end;
 const removed=current.teams.filter(m=>m.id!=='root'&&m.mode==='end'&&points.has(m.id));
 if(removed.length&&!historyMode&&!reduce()){
  for(const p of removed)points.get(p.id).el.classList.add('leaving');
  await new Promise(resolve=>setTimeout(resolve,510));
  if(epoch!==token||drag||pan){for(const p of removed)points.get(p.id)?.el?.classList.remove('leaving');return}
 }
 records=next;job=current;rebuild();
 const incoming=msgs.filter(m=>!old.has(m[0]));
 if(job.end&&!prevEnd){stop();historyMode=true;writeLocation(true);await refreshCatalog();if(token!==epoch)return}
 if(!historyMode&&active&&removed.some(p=>has(active,p.id)))stop();
 heading();projects();stages();
 if(redraw)draw();
 else refreshNodes();
 if(briefTarget&&!briefCard.hidden&&briefTarget.isConnected)renderBrief(briefTarget);
 refreshPanel();
 if(!historyMode&&incoming.length)signalArrivals(incoming.reverse());
 if(!playback&&(!redraw||incoming.length))paint()
}
let cycle=0,timer;
async function poll(){
 if(reading)return;
 clearTimeout(timer);reading=true;
 try{
  if(!document.hidden){
   const token=epoch,refresh=!job||++cycle%6===0;
   if(refresh)await refreshCatalog();
   if(job&&token===epoch&&(!job.end||refresh))await sync()
  }
 }catch(err){
  if(err.name==='AbortError')return;
  console.warn('同步看板失败',err);liveError=true;
  if(job)heading();else problem('连接中断，正在重试')
 }finally{
  reading=false;timer=setTimeout(poll,job?.pool&&!job.end&&!job.pauseLabel?1200:2200)
 }
}
$('retry').onclick=()=>{if(job?.preview&&failedTarget===requested){problem('');completePreview(epoch)}else if(failedTarget&&resolveBatch(failedTarget))navigate(failedTarget);else poll()};
document.addEventListener('visibilitychange',()=>{if(document.hidden){if(playback&&!playback.paused)toggleReplay()}else{if(arrivals.size){expireSignals();paint()}poll()}});
function pick(id,view='overview'){
 const origin=selected&&id.includes('~')&&id.split('~').includes(selected)&&tab==='overview'?selected:null;
 if(origin)history.replaceState({contact:id,offset:$('right').scrollTop},'',location.href);
 go(index,historyMode,id,view,true,false,origin?{origin}:null)
}
function backToMember(){
 if(selected.includes('~')&&history.state?.origin){history.back();return true}
 return false
}
$('search').oninput=projects;
$('taskFilter').onchange=projects;
$('sceneMode').onclick=()=>go(index,false);$('history').onclick=()=>go(index,true);
$('play').onclick=replay;
$('reset').innerHTML=icon('M20 12H4m7-7-7 7 7 7',16)+'返回全队';
$('reset').onclick=()=>go(index,historyMode);
$('lineMode').onchange=()=>paint();
// A press must start and finish on empty canvas. Dragging an avatar, touching
// the scrollbar or releasing a link on the background must not clear a pin.
const canvas=$('scroll');
let blankPress;
const blank=e=>e.target.matches('#scene,#frame,#nodes,#links');
canvas.addEventListener('pointerdown',e=>{
 blankPress=selected&&e.isPrimary&&!e.button&&blank(e)?[e.clientX,e.clientY]:null
});
canvas.addEventListener('pointercancel',()=>{blankPress=null});
canvas.addEventListener('click',e=>{
 const start=blankPress;blankPress=null;
 if(start&&(blank(e)||e.target===canvas)&&Math.hypot(e.clientX-start[0],e.clientY-start[1])<5)go(index,historyMode)
});
$('overview').onclick=()=>backToMember()||pick(selected.includes('~')?'':selected);
$('mail').onclick=()=>pick(selected,'mail');
$('hideInfo').onclick=$('hideTasks').onclick=()=>drawer();
$('bubble').onclick=()=>openMessage(active);
function openMessage(message){
 if(!message)return;
 const id=message[0],key=pair(message);
 pick(key,'mail');
 const pos=threadOrder(list()).findIndex(m=>m[0]===id);
 if(pos<0)return;
 for(let i=14;i<=pos;i+=14)$('more').click();
 const item=$('thread').children[pos];item.open=true;item.scrollIntoView({block:'nearest'})
}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-back],[data-index],[data-pick],[data-pair],[data-agent],[data-history],[data-reset],[data-thread]');
 if(!b)return;
 const d=b.dataset;
 if(d.index!==undefined){navigate(d.index);return}
 if(d.back!==undefined)return backToMember();
 if(d.history!==undefined)return go(index,true);
 if(d.reset!==undefined)return go(index,historyMode);
 if(d.thread!==undefined)return pick(selected,'mail');
 if(d.pair)return pick(d.pair,'mail');
 if(d.agent)fromButton=b;
 pick(d.agent||d.pick)
});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('library').open){if(playback)$('exitPlay').click();else if(!backToMember()){if(document.body.className)drawer();else go(index,historyMode)}}});
// Show the same project brief from the status strip and from a scene node.
const briefCard=document.createElement('div');
briefCard.id='briefCard';briefCard.hidden=true;briefCard.setAttribute('role','tooltip');document.body.append(briefCard);
let briefTarget,briefTimer;
function closeBrief(){
 clearTimeout(briefTimer);briefTarget?.removeAttribute('aria-describedby');briefTarget=null;briefCard.hidden=true
}
function openBrief(el){
 if(el===briefTarget)return;
 closeBrief();briefTarget=el;
 briefTimer=setTimeout(()=>renderBrief(el),180)
}
function renderBrief(el){
  if(!el.isConnected||drag||pan||playback)return closeBrief();
  const id=el.dataset.person||el.dataset.agent,m=people.find(x=>x.id===id),g=job.teams.find(x=>x.id===(m?.group||id));
  const owner=id==='root',role=owner?'主 Agent':m?names(g.id)+' 团队':'负责人';
  const mode=owner?(job.end?'end':job.review?'active':g?.mode||'ready'):(m||g)?.mode;
  const first=g?.dispatch.find(d=>d.source==='lead'&&d.reason),finding=g?.latest?.report?.finding;
  const line=(title,value)=>value?'<div><small>'+title+'</small><p>'+esc(String(value).trim())+'</p></div>':'';
  const act=!job.end&&(m||g)?.activity;
  briefCard.innerHTML='<strong>'+avatar(id,24)+esc(names(id))+'<small>'+esc(role)+'</small><em>'+esc(status[mode]||'待命')+'</em></strong>'+
   (owner?line('职责','方向决策、最终验收与报告')+line('本轮研究',job.name):
   act?line(esc(act.phase)+(act.at?' · '+fmt(act.at):''),act.subject)+line('最近进展',act.last)+(m?line('创建者',m.owner):''):
   m?(m.owner?line('创建者',m.owner):'')+line('研究任务',m.work)+(m.transfer?line('负责人接手',names(g.id)+' · '+m.transfer.reason):line(m.error&&mode==='alert'?'需处理':'最近进展',mode==='alert'&&m.error||m.finding||m.progress)):
   line('研究方向',g?.goal?.replace(/^【[^】]+】/,'').split('。')[0]||g?.title)+line('首轮判断',first?.reason)+line('最新发现',finding));
  briefCard.hidden=false;el.setAttribute('aria-describedby','briefCard');
  const r=el.getBoundingClientRect(),w=briefCard.offsetWidth,h=briefCard.offsetHeight;
  briefCard.style.left=Math.max(8,Math.min(innerWidth-w-8,r.left))+'px';
  briefCard.style.top=Math.max(8,r.bottom+h+12<innerHeight?r.bottom+8:r.top-h-8)+'px'
}
for(const event of ['pointerover','focusin'])document.addEventListener(event,e=>{
 const el=e.target.closest?.('.stripGroup,.person[data-agent]');
 if(el&&e.pointerType!=='touch'&&(event!=='focusin'||el.matches(':focus-visible')))openBrief(el)
});
for(const event of ['pointerout','focusout'])document.addEventListener(event,e=>{
 if(briefTarget?.contains(e.target)&&!briefTarget.contains(e.relatedTarget))closeBrief()
});
for(const event of ['pointerdown','scroll','resize','blur','keydown'])window.addEventListener(event,closeBrief,true);
new MutationObserver(()=>{if(briefTarget&&!briefTarget.isConnected)closeBrief()}).observe($('sub'),{childList:true});
board.onpointerover=e=>{
 const id=e.target.closest('.person')?.dataset.agent;
 if(id&&id!==hovered&&!selected&&!drag&&!pan&&!playback&&e.pointerType!=='touch'){
  hovered=id;paint()
 }
};
board.onpointerout=e=>{
 if(hovered&&!e.relatedTarget?.closest?.('.person')){hovered='';paint()}
};
window.onpopstate=restore;
window.onresize=()=>drawer();
const layers=Array.from($('sky').children);
// A static wash and cached glows keep the background independent of graph layout.
function starSprite(color){
 const tile=document.createElement('canvas');tile.width=tile.height=64;
 const ink=tile.getContext('2d'),g=ink.createRadialGradient(32,32,0,32,32,32);
 for(const [at,alpha] of [[0,'ff'],[.16,'ba'],[.45,'46'],[1,'00']])g.addColorStop(at,color+alpha);
 ink.fillStyle=g;ink.fillRect(0,0,64,64);return tile
}
const glows=['#90baff','#aeacff','#84e6f2'].map(starSprite);
let seed=14591;
const random=()=>((seed=seed*16807%2147483647)/2147483647);
const stars=Array.from({length:620},()=>[random(),random(),random(),random()*Math.PI*2]);
function sky(){
 const w=$('sky').clientWidth,h=$('sky').clientHeight,dpr=Math.min(devicePixelRatio,2);
 const contexts=layers.map(cv=>{
  cv.width=Math.round(w*dpr);cv.height=Math.round(h*dpr);
  const ink=cv.getContext('2d');ink.setTransform(dpr,0,0,dpr,0,0);ink.fillStyle='#e1efff';
  return ink
 });
 const count=Math.min(stars.length,Math.ceil(w*h/2000));
 for(let i=0;i<count;i++){
  const ctx=contexts[i%2],[x,y,t,p]=stars[i],pulse=.66+.34*Math.sin(p);
  const sx=x*w,sy=y*h;
  const r=.3+t*t*.79;
  if(t>.69){
   const spread=4+8*t*pulse;
   ctx.globalAlpha=(.2+pulse*.55)*t;
   ctx.drawImage(glows[i%3],sx-spread,sy-spread,spread*2,spread*2)
  }
  ctx.globalAlpha=.16+t*t*(.22+.55*pulse);
  ctx.fillRect(sx-r,sy-r,2*r,2*r);
  if(t>.95){
   const arm=2+2.5*pulse;
   ctx.fillRect(sx-arm,sy-.45,arm*2,.9);ctx.fillRect(sx-.45,sy-arm,.9,arm*2)
  }
 }
}
new ResizeObserver(sky).observe($('sky'));
new ResizeObserver(()=>{
 const el=$('scroll');
 if(el.clientWidth!==drawnWidth||el.clientHeight!==drawnHeight)draw()
}).observe($('scroll'));
syncPaneButtons();poll();

function triggerText(trigger){
 if(trigger.type==='schedule')return trigger.every_minutes?'每 '+trigger.every_minutes+' 分钟':'定时';
 if(trigger.type==='event')return trigger.topic?'事件 · '+esc(trigger.topic):'事件';
 return '手动';
}

function libraryEntry(item,ref){
 const label=item.name+'@'+item.version;
 const authors=item.author?esc(item.author)+' · ':'';
 const state=item.withdrawn?'<small class="withdrawn">已撤回</small>':'';
 const source=item.run?'<button class="textbtn" data-source="'+esc(item.run)+'">来源任务 · '+esc(item.title)+' ↗</button>':'';
 return '<details '+(label===ref?'open':'')+'><summary><b>'+esc(label)+'</b> '+state+
  '<small>'+authors+shortDate(item.at)+'</small></summary>'+
  (item.withdrawn?'<p class="withdrawn">'+esc(item.reason)+'</p>':'')+
  '<p>'+esc(item.text)+'</p>'+source+'</details>';
}

function libraryFlow(row){
 const steps=row.steps.map(step=>'<li>'+esc(step)+'</li>').join('');
 return '<details><summary><b>'+esc(row.name)+'</b><small>'+
  (row.enabled?triggerText(row.trigger):'已停用')+' · '+row.steps.length+' 步</small></summary><ol>'+steps+'</ol></details>';
}

async function openLibrary(ref){
 const dialog=$('library'),filters=$('libraryFilters'),items=$('libraryItems');
 const id=batch.runs[0].id;
 $('libraryProject').textContent=batch.group.project;
 items.textContent='正在加载…';
 filters.hidden=true;
 dialog.showModal();
 try{
  const data=await readJSON('/api/workspace/'+id);
  if(!dialog.open||id!==batch.runs[0].id)return;
  const entries=data.items.sort((a,b)=>b.at-a.at);
  const active=entries.find(item=>item.name+'@'+item.version===ref);
  const choices={artifact:'成果',template:'带教模板',flow:'工作流'};
  function render(kind){
   for(const button of filters.children){
    const type=button.dataset.kind;
    const count=type==='flow'?data.workflows.length:entries.filter(item=>item.kind===type).length;
    button.textContent=choices[type]+' '+count;
    button.setAttribute('aria-pressed',String(type===kind));
   }
   const rows=kind==='flow'?data.workflows.map(libraryFlow):
    entries.filter(item=>item.kind===kind).map(item=>libraryEntry(item,ref));
   items.innerHTML=rows.join('')||'<small>当前项目还没有'+choices[kind]+'</small>';
   items.scrollTop=0;
   items.querySelector('details[open]')?.scrollIntoView({block:'nearest'});
  }
  filters.hidden=false;
  filters.onclick=e=>{if(e.target.dataset.kind)render(e.target.dataset.kind)};
  render(active?.kind||'artifact');
 }catch(error){
  console.warn('读取项目库失败',error);
  items.textContent='项目库暂时无法读取，请稍后再试。';
 }
}
$('libraryOpen').onclick=()=>openLibrary();
panel.addEventListener('click',e=>{
 const ref=e.target.closest('[data-ref]')?.dataset.ref;
 if(ref)openLibrary(ref);
});
$('libraryItems').onclick=e=>{
 const source=e.target.closest('[data-source]')?.dataset.source;
 if(source){$('library').close();navigate(source)}
};
