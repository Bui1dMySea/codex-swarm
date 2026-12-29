"use strict";
const $=id=>document.getElementById(id);
const roles={derive:"独立推导",experiment:"对照实验",diagnose:"根因定位",analyze:"分析",spec:"需求评审",quality:"质量评审",propose:"提案",critique:"反例检验",revise:"修订",patch:"补丁建议",synthesize:"汇总"};
const models={flash:"DeepSeek Flash",terra:"GPT-6.1 Terra",sol:"GPT-6.2 Sol"};
const columns=[["等待中","#a4afd3"],["执行中","#b3a1ff"],["需处理","#ff9e95"],["已返回","#70ddc5"]];

const stateNames={pending:"等待中",running:"执行中",uncertain:"结果未知",failed:"请求失败",done:"已返回"};
let runs=[],selected="",data=null,focusedId="",following=true,rows=false,busy=false,again=false,signature="",historySig="";
function el(tag,cls,text){
  const n=document.createElement(tag);if(cls)n.className=cls;
  if(text!==undefined)n.textContent=text;return n;
}
function button(cls,label,fn){
  const n=el("button",cls);n.type="button";n.setAttribute("aria-label",label);n.onclick=fn;return n;
}
function date(t){return new Date(t*1000).toLocaleString("zh-CN",{month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false})}
function seconds(n){
  if(n>=3600){
    const minutes=Math.floor(n/60)%60;
    return Math.floor(n/3600)+"小时"+(minutes?minutes+"分":"");
  }
  return n>=60?Math.floor(n/60)+"分"+Math.floor(n%60)+"秒":Math.max(0,n).toFixed(1)+"s"}
function duration(t){
  if(data?.team&&Number.isFinite(t.elapsed)){
    const since=t.status==="running"&&Number.isFinite(t.elapsed_at)?Math.max(0,clockNow()-t.elapsed_at):0;
    return seconds(t.elapsed+since);
  }
  return t.started&&(t.ended||t.status==="running")?seconds((t.ended||Date.now()/1000)-t.started):"—"}
function group(t){return ({pending:0,running:1,failed:2,uncertain:2,done:3})[t.status]??2}
function nameOf(t){return t.project?"自主开发":t.sandbox?"沙箱修复":roles[t.role]||t.role}
function setFollow(value){following=value;$("follow").setAttribute("aria-pressed",value)}
// Only metadata participates in history grouping. A match never creates a task
// dependency or changes the recorded plan.
let sequences=new Map();
const seriesGap=86400;
const seriesText=text=>text.normalize("NFKC").trim();
function phaseOf(text){
  const phase=seriesText(text).match(/第\s*([一二三四五六七八九十百\d]+)\s*阶段/)?.[1];
  if(!phase)return "";
  const number=phase.length===1?"一二三四五六七八九十".indexOf(phase):-1;
  return number<0?phase:String(number+1);
}
function seriesCode(title){
  return seriesText(title).match(/^[【\[「(]?\s*([A-Za-z][A-Za-z0-9_+-]{1,15})(?=$|[\s|:·】\]」)]|第)/)?.[1];
}
function groupRuns(list){
  const names=new Map(),aliases=new Map(),latest=new Map(),blocks=[],assigned=new Map();
  const key=(r,label)=>JSON.stringify([r.scope||r.project,label]);
  // Index all declared names first. The first named run can be newer or older
  // than the legacy runs. Distinct names never become aliases of each other.
  for(const r of list){
    if(!r.series)continue;
    const id=key(r,r.series);
    if(!names.has(id))names.set(id,{name:r.series,explicit:true,items:[]});
    const group=names.get(id);
    assigned.set(r,group);
    const codes=(seriesText(r.series).toUpperCase().match(/[A-Z0-9_+-]+/g)||[]).filter(t=>/^[A-Z]/.test(t));
    const code=codes.length===1?codes[0]:seriesCode(r.title)?.toUpperCase();
    if(!code||!codes.includes(code))continue;
    const alias=key(r,code);
    if(!aliases.has(alias))aliases.set(alias,[]);
    aliases.get(alias).push({group,time:r.created,phase:phaseOf(r.series)});
  }
  // Walk oldest first so later short follow-ups inherit the preceding phase.
  for(const r of list.toReversed()){
    if(r.series)continue;
    const token=seriesCode(r.title),code=token?.toUpperCase(),phase=phaseOf(r.title);
    const id=key(r,code);
    if(!code||(token!==code&&!aliases.has(id))){
      assigned.set(r,{name:"",items:[]});continue;
    }
    let block=latest.get(id);
    if(!block||r.created-block.end>seriesGap||(phase&&block.phase&&phase!==block.phase)){
      block={id,code,start:r.created,runs:[]};
      latest.set(id,block);blocks.push(block);
    }
    block.phase=phase||block.phase;block.end=r.created;block.runs.push(r);
  }
  for(const block of blocks){
    const matches=new Set();
    for(const {group,time,phase} of aliases.get(block.id)||[]){
      if(time<block.start-seriesGap||time>block.end+seriesGap)continue;
      if(phase&&block.phase&&phase!==block.phase)continue;
      matches.add(group);
    }
    // Ambiguous abbreviations are kept separate from all named series.
    const group=matches.size===1?[...matches][0]:{name:block.code,items:[]};
    group.explicit=false;
    for(const r of block.runs)assigned.set(r,group);
  }
  const ordered=new Set();
  for(const r of list){
    const group=assigned.get(r);group.items.push(r);ordered.add(group);
  }
  return [...ordered];
}
function seriesIndex(){
  const groups=groupRuns(runs);
  sequences=new Map();
  for(const group of groups)for(const r of group.items)sequences.set(r.id,group);
  return groups;
}
function renderHistory(){
  $("runCount").textContent=runs.length;
  const q=$("search").value.trim().toLowerCase();
  const key=JSON.stringify([selected,q,runs]);if(historySig===key)return;historySig=key;
  const history=$("history"),scroll=history.scrollTop;
  const expanded=new Set(Array.from(history.querySelectorAll("details[open]"),n=>n.dataset.series));
  history.replaceChildren();
  for(const s of seriesIndex()){
    const matches=s.items.filter(r=>[s.name,r.title,r.project,r.id].join(" ").toLowerCase().includes(q));
    if(!matches.length)continue;
    let parent=history;
    if(s.items.length>1){
      parent=el("details","series");
      parent.dataset.series=s.items.at(-1).id;
      parent.open=!!q||expanded.has(parent.dataset.series)||matches.some(r=>r.id===selected);
      const head=el("summary");
      head.append(icon("network"),el("b","clip",s.name),el("small","",s.items.length+" 批"+(s.explicit?"":" · 自动关联")));
      parent.append(head);history.append(parent);
    }
    for(const r of matches){
      const b=button("",r.title+" "+date(r.created),()=>choose(r.id));
      b.append(el("b","",r.title),el("small","",(parent!==history?"第 "+(s.items.length-s.items.indexOf(r))+" 批 · ":"")+date(r.created)+" · "+r.total+" 项"));
      b.title=r.project+" · "+r.id;b.setAttribute("aria-current",r.id===selected);
      parent.append(b);
    }
  }
  if(!history.childElementCount)history.append(el("p","empty","没有匹配的记录"));
  history.scrollTop=scroll;
  renderSequence();
}
function renderSequence(){
  const bar=$("sequence"),s=sequences.get(selected);
  if(batchFocus){
    const back=button("batch-back","返回系列",leaveBatchFocus);
    back.append(icon("left"),document.createTextNode("返回系列"));
    bar.hidden=false;
    bar.replaceChildren(back);
    return;
  }
  bar.hidden=!s||s.items.length<2;
  if(bar.hidden)return;
  const i=s.items.findIndex(r=>r.id===selected),n=s.items.length;
  const adjacent=(r,label,symbol)=>{
    const b=button("",label+(r?" · "+r.title:""),()=>map?.segments?visitBatch(r.id):choose(r.id));
    b.disabled=!r;b.title=r?.title||label;b.append(icon(symbol));return b;
  };
  const head=button("sequence-head","查看 "+s.name+" 的全部批次",()=>{
    $("search").value=s.name;archive(true);
  });
  head.textContent=s.name+" · 第 "+(n-i)+" / "+n+" 批";
  head.title=s.explicit?"所属系列":"按项目和标题自动关联，点击查看历史";
  bar.replaceChildren(adjacent(s.items[i+1],"上一批","left"),head,adjacent(s.items[i-1],"下一批","right"));
}


function sprite(i,size=36){
 const colors=[['#ff772d','#cc4811','#ffb76c'],['#36c5a3','#158573','#80edc3'],['#6984ff','#3154ce','#aec6ff'],['#9b73ef','#6b41bc','#d2b9ff'],['#ffbc3a','#d47b18','#ffe09b'],['#53b6e4','#2675b0','#a4e5f6'],['#8198ee','#4b5faa','#c2d3ff'],['#c19ae9','#7759aa','#f0d5ff']][i];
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
 }else if(i>=6){
   s=rect(d,6,3,12,2,4,6,16,11,7,16,10,4,4,20,16,3)
    +rect(p,7,2,10,4,4,5,16,11,6,17,12,3,3,21,18,2)
    +rect(h,7,4,10,2,7,17,10,1)
    +rect(ink,6,8,12,6,8,14,8,2)+rect(w,8,9,2,3,14,9,2,3,11,14,2,1)
    +(i===6?rect(h,3,8,2,5,19,8,2,5):rect(h,10,0,4,3,17,4,3,2));
 }else{
   s=rect(d,1,11,22,7,4,17,16,3)+rect(p,2,10,20,7,4,7,16,12,7,4,10,14,1,12,22,4)+rect(h,7,5,8,2,4,8,4,2)+rect(w,5,12,14,4,7,10,10,8)+rect(ink,7,12,2,3,15,12,2,3,11,15,2,1);
 }
 return `<svg class="sprite" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" shape-rendering="crispEdges">${s}</svg>`;
}
// The only generated SVG markup is drawn from local constants. All run text uses textContent.
const symbols={
  discuss:"M4 4h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1h-9l-6 4v-4H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM8 9h8m-8 4h5",
  report:"M6 3h8l4 4v14H6zM14 3v5h4M9 14l2 2 4-5",
  spark:"M10 4l1.9 5.8L18 12l-6.1 2.2L10 20l-2-5.8L2 12l6-2.2zM19 3v5m-2.5-2.5h5M19 17v4m-2-2h4",
  folder:"M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18",
  hash:"M10 3 6 21m12-18-4 18M4 9h17M3 15h17",
  clock:"M12 3a9 9 0 1 0 .01 0M12 7v5l3 2",
  loop:"M3 11a9 9 0 1 1 2.5 7M3 5v6h6",
  verified:"M12 3a9 9 0 1 0 .01 0M8 12l3 3 5-6",
  widen:"M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5",narrow:"M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5",
  history:"M3 11a9 9 0 1 1 2.3 7M3 5v6h6m3-4v5l3 2",
  network:"M3 9h6v6H3zM15 3h6v6h-6zM15 15h6v6h-6zM9 12h3V6h3m-3 6v6h3",
  search:"M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0ZM15.5 15.5 21 21",
  list:"M8 6h13M8 12h13M8 18h13M3 6h.8M3 12h.8M3 18h.8",
  columns:"M3 4h18v16H3zM9 4v16M15 4v16",reload:"M20 7v5h-5M4 17v-5h5M5 8a8 8 0 0 1 14 2M19 16A8 8 0 0 1 5 14",
  close:"m6 6 12 12M6 18 18 6",minus:"M5 12h14",plus:"M5 12h14M12 5v14",
  locate:"M9 3H4v5m11-5h5v5M4 16v5h5m11-5v5h-5M12 9a3 3 0 1 1 0 6 3 3 0 1 1 0-6",
  review:"M8 5H4v14h4M16 5h4v14h-4M8 13l3 3 5-7",time:"M3 5v14m18 0H3M7 6h6m-3 5h8m-4 4h7",
  left:"m15 6-6 6 6 6",right:"m9 6 6 6-6 6",up:"m6 15 6-6 6 6",down:"m6 9 6 6 6-6",
  done:"m5 12 5 5 9-10",pending:"M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18M12 7v5l3 2",
  failed:"M12 5v9m0 4v1",uncertain:"M8 8a4 4 0 1 1 6 4q-2 1-2 3m0 3v1",
  inbox:"M3 14 6 5h12l3 9v5H3zM3 14h5l2 2h4l2-2h5M12 3v8m-3-3 3 3 3-3"
};
function icon(key){
  const g=el("span","icon");
  g.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+symbols[key]+'"/></svg>';
  return g;
}
document.querySelectorAll("[data-icon]").forEach(n=>n.prepend(icon(n.dataset.icon)));
const hues=["#7edfc3","#98afff","#c2a0ff","#ffc275","#87d7f6"];
const hue=i=>hues[i%hues.length];
function face(i,size=28){
  const n=el("span","portrait");
  n.innerHTML=sprite(i<0?0:1+i%5,size);
  return n;
}
const wide=matchMedia("(min-width: 1060px)");
const minZoom=.2;
let mode="graph",autoFit=true,zoom=1,requestedZoom=null,returnFocus=null;
const indexOf=id=>data.tasks.findIndex(t=>t.id===id);
const taskById=id=>data?.tasks.find(t=>t.id===id);
const outputId="@answers";
let map=null;
function layoutGraph(run=data){
  if(run.team)return layoutTeam(run);
  const ordered=run.tasks.map((t,i)=>({t,i,parents:[],children:[]}));
  const byId=new Map(ordered.map(n=>[n.t.id,n]));
  const root={children:[],parents:[],i:-1,layer:0},sink={parents:[],children:[],i:-2};
  for(const n of ordered){
    n.parents=n.t.needs.length?[...new Set(n.t.needs)].map(id=>byId.get(id)):[root];
    if(n.parents.some(p=>!p))return null;
    n.parents.forEach(p=>p.children.push(n));
    n.waiting=n.parents.length;
  }
  // Kahn layering keeps unordered plans and skip-level links intact.
  const queue=[root],layers=[[root]];
  for(const parent of queue)for(const child of parent.children){
    child.layer=Math.max(child.layer||0,parent.layer+1);
    if(--child.waiting===0){
      queue.push(child);
      (layers[child.layer]??=[]).push(child);
    }
  }
  if(queue.length!==ordered.length+1)return null;
  // The inbox is a reader for the returned text, never a scheduled worker.
  sink.layer=layers.length;
  sink.parents=ordered.filter(n=>!n.children.length);
  layers.push([sink]);
  for(const layer of layers){
    const center=n=>n.parents.reduce((sum,p)=>sum+p.relative,0)/Math.max(n.parents.length,1);
    layer.sort((a,b)=>center(a)-center(b)||a.i-b.i);
    layer.forEach((n,i)=>n.relative=(i+.5)/layer.length);
  }
  return projectLayers(layers,run===data);
}
function taskName(text,tag="span"){
  const label=el(tag,"clip task-name");
  text.split(/(?<=[_./-])/).forEach((part,i)=>{
    if(i)label.append(el("wbr"));
    label.append(document.createTextNode(part));
  });
  return label;
}
function makeNode(n,run){
  if(n.members)return makeCluster(n,run);
  if(n.tile)return makeTile(n,run);
  if(n.i===-3)return decisionNode(n,run);
  const {i,t}=n,kind=t?"card agent":i===-1?"leader":"inbox";
  const status=t?t.phase==="sleeping"?"休眠中":stateNames[t.status]:"";
  const label=t?nameOf(t):i===-1?run.team?.lead?"Astra 派工":run.team?"一休派工":"一休":run.team?"交付汇总":"查看回复";
  const b=i===-1?el("div"):button("",t?[label,t.id,status].join(" "):run.team?"查看交付汇总和验收条件":"查看全部回复",
    ()=>openTask(t?t.id:outputId));
  b.className="node "+kind;
  if(t){
    b.dataset.card=t.id;b.dataset.status=t.status;b.style.setProperty("--hue",hue(i));
  }
  const orbit=el("span","orbit"),core=el("span","core");
  if(i===-2&&run.team){
    core.append(icon("report"));
    b.classList.add("delivery");
  }else if(i===-2){
    const mail=el("span","pixel-mail");
    mail.innerHTML='<svg viewBox="0 0 32 32" width="40" height="40" shape-rendering="crispEdges" aria-hidden="true">'
      +'<path fill="#647ccf" d="M4 10h24v16H4zM6 8h20v2H6zM2 12h28v12H2z"/>'
      +'<path fill="#c8d8ff" d="M5 10h22v14H5z"/><path fill="#f0f4ff" d="M5 10h22v3H5z"/>'
      +'<path fill="#8ba8ff" d="M4 13h3v2h3v2h3v2h6v-2h3v-2h3v-2h3v10H4z"/>'
      +'<path fill="#5268b9" d="M5 12h3v2H5zm3 2h3v2H8zm3 2h3v2h-3zm3 2h4v2h-4zm4-2h3v2h-3zm3-2h3v2h-3zm3-2h3v2h-3z"/>'
      +'<path fill="#b6c9ff" d="M5 22h3v-2h3v-2h2v2h6v-2h2v2h3v2h3v2H5z"/>'
      +'<path fill="#e8f1ff" d="M23 3h2v2h2v2h-2v2h-2V7h-2V5h2zM6 5h2v2H6z"/></svg>';
    core.append(mail);
  }else core.append(face(i,i===-1?54:44));
  orbit.append(core);
  for(const side of (i===-1?["out"]:i===-2?["in"]:["in","out"]))orbit.append(el("i","port "+side));
  if(t){
    const marker=el("span","satellite");
    marker.append(t.status==="running"?el("i"):icon(t.status));
    orbit.append(marker);
  }
  const info=el("span","caption");
  info.append(el("b","clip",label));
  if(t){
    info.append(taskName(t.id));
    if(!run.team){
      const v=t.validation;
      const outcome=v?.total&&!v.stale?"测试 "+v.passed+"/"+v.total:status;
      info.append(el("span","overview-result clip",outcome+" · "+duration(t)));
    }
    const st=el("span","sr",status);info.append(st);
  }else if(i===-1)info.append(el("span","clip","主 Agent"));
  else{
    const count=el("span","clip",run.tasks.filter(t=>t.status==="done").length+" / "+run.total);
    count.append(el("span","count-label",run.team?" 已交付":" 已返回"));info.append(count);
  }
  b.append(orbit,info);
  if(n.round){
    b.dataset.round=n.round.index+1;
    if(i===-1)info.lastChild.textContent=run.total+" 位成员";
    if(i===-2){
      const tasks=n.round.tasks;
      b.setAttribute("aria-label","查看第 "+(n.round.index+1)+" 轮交付");
      info.firstChild.textContent="第 "+(n.round.index+1)+" 轮交付";
      info.lastChild.textContent=tasks.filter(t=>t.status==="done").length+" / "+tasks.length+" 人";
      if(n.children.length)orbit.append(el("i","port out"));
      if(n.round.past)b.classList.remove("inbox");
    }
    if(i!==-1){
      b.setAttribute("aria-label","第 "+(n.round.index+1)+" 轮 · "+(t?t.id:"交付汇总"));
      b.onclick=()=>inspectNode(run.id,n);
    }
  }
  return b;
}
function decisionNode(n,run){
  const {past,index}=n.round,decision=n.round.decision;
  const action=decision?.action;
  const detail=past?"继续研发":ownerLabel(run);
  const next=detail.startsWith("需要注意")?"需要注意":detail==="一休已验收"?"验收通过":detail;
  const actor=run.team.lead&&past?"Astra 决策":decisionName(run);
  const b=button("node owner-node","第 "+(index+1)+" 轮 · "+actor+" · "+next,()=>inspectNode(run.id,n));
  b.dataset.round=index+1;
  b.dataset.action=action||(past?"continue":"pending");
  b.classList.toggle("attention",next==="需要注意");
  b.setAttribute("aria-label",b.getAttribute("aria-label")+" · "+detail);
  b.dataset.review=detail;
  const orbit=el("span","orbit"),core=el("span","core");
  core.append(face(-1,46));orbit.append(core,el("i","port in"));
  if(past)orbit.append(el("i","port out"));
  const mark=el("span","satellite");
  mark.append(icon(past?"right":action==="complete"?"done":next==="需要注意"||action==="error"?"failed":"clock"));
  orbit.append(mark);
  const caption=el("span","caption");
  caption.append(el("b","clip",!past&&run.closure?"主 Agent 已结束":actor),el("span","clip",next));
  b.append(orbit,caption);
  return b;
}
// One camera covers the whole series. A batch is an independent DAG. Its
// position on the time axis never adds a dependency or triggers a dispatch.
const records=new Map(),loading=new Set(),nextFetch=new Map();
let camera=null,drag=null,panFrame=0,batchFocus=null;
const axisHeight=54,batchLimit=3,roundLimit=3;
const slotWidth=728,prefetchRadius=2;
const stepOf=model=>model?.rounds?280:260;
const insetOf=model=>model?.rounds?150:104;
const graphWidth=model=>model?2*insetOf(model)+stepOf(model)*(model.layers.length-1):slotWidth;
const axisInset=()=>map?.solo?0:axisHeight;
const onStage=model=>model.visible||model;
function visibleBatches(items){
  const key=items.at(-1).id;
  const newest=items[0].id;
  const selectedIndex=items.length-1-items.findIndex(r=>r.id===data.id);
  const start=Math.max(0,Math.min(items.length-batchLimit,selectedIndex-1));
  if(camera?.key!==key){
    const widths=camera?.key===null?camera.widths:new Map();
    camera={key,x:null,y:0,first:start,widths};
  }else if(camera.newest!==newest&&following&&data.id===newest&&!reading){
    camera.first=start;camera.panned=false;camera.x=null;camera.y=0;
  }
  camera.newest=newest;
  camera.first=Math.max(0,Math.min(camera.first,items.length-batchLimit));
  // Retain only slot geometry outside the window, never a growing graph.
  // Preserve the world point under the pointer as earlier DAG widths arrive.
  const anchor=camera.x===null?null:camera.slots?.find(s=>camera.x<s.start+s.width);
  camera.widths.set(data.id,graphWidth(map));
  const slots=[];
  let left=0;
  for(let i=items.length-1;i>=0;i--){
    const item=items[i];
    const width=camera.widths.get(item.id)||slotWidth;
    if(item.id===anchor?.item.id)camera.x+=left-anchor.start;
    slots.push({item,start:left,width});left+=width;
  }
  camera.slots=slots;
  return slots.slice(camera.first,camera.first+batchLimit);
}
function slideWindow(delta){
  if(!map?.segments)return;
  const first=Math.max(0,Math.min(camera.first+delta,camera.slots.length-batchLimit));
  if(first===camera.first)return;
  camera.first=first;camera.panned=false;camera.x=null;camera.y=0;reading=true;
  drawSeries(currentSeries());
}
$("earlier").onclick=()=>slideWindow(-1);
$("later").onclick=()=>slideWindow(1);
const currentSeries=()=>batchFocus&&data?[data]:sequences.get(data?.id)?.items;
function drawSeries(items){
  const area=$("cards");
  area.classList.add("chronicle","compact");
  map.solo=items.length===1;
  area.classList.toggle("rounds-only",map.solo);
  const slots=visibleBatches(items);
  const ids=new Set(slots.map(s=>s.item.id));
  // Keep at most three DOM subtrees, plus two adjacent responses on each side.
  // Visible slots are first in the queue, then neighbors in distance order.
  const nearby=[...slots];
  for(let d=1;d<=prefetchRadius;d++){
    const left=camera.slots[camera.first-d],right=camera.slots[camera.first+slots.length-1+d];
    if(left)nearby.push(left);
    if(right)nearby.push(right);
  }
  camera.nearby=nearby;
  camera.cacheIds=new Set(nearby.map(s=>s.item.id));
  for(const id of records.keys())if(!camera.cacheIds.has(id))records.delete(id);
  for(const id of nextFetch.keys())if(!camera.cacheIds.has(id))nextFetch.delete(id);
  const prior=new Map();
  if(map.segments){
    for(const seg of map.segments){
      if(ids.has(seg.item.id))prior.set(seg.item.id,seg);
      else seg.band.remove();
    }
  }
  map.outside=!ids.has(data.id);
  map.segments=[];
  map.radius=32;
  let start=slots[0].start;
  for(const [offset,slot] of slots.entries()){
    const index=camera.first+offset,item=slot.item;
    const active=item.id===data.id,run=active?data:records.get(item.id);
    const old=prior.get(item.id),width=slot.width;
    if(old&&old.run===run&&old.active===active&&old.index===index&&old.item.title===item.title){
      if(old.start!==start&&old.model){
        for(const layer of old.model.layers)for(const n of layer)n.wx+=start-old.start;
      }
      old.start=start;
      map.segments.push(old);
      start+=width;
      continue;
    }
    old?.band.remove();
    const model=active?map:run?layoutGraph(run):null;
    const step=stepOf(model);
    const band=el("section","batch-field");
    band.dataset.batch=item.id;
    const marker=button("batch-mark","第 "+(index+1)+" 批 · "+item.title,()=>offerBatchDetails(marker,item));
    marker.setAttribute("aria-haspopup","dialog");
    marker.setAttribute("aria-current",active);
    const label=item.title.replace(/^.*?[｜|]\s*/,"").replace(/^([A-Z][A-Z0-9_+-]+)\s+/,"");
    const count=run?.tasks.filter(t=>group(t)===2).length;
    marker.append(el("span","batch-no","第 "+(index+1)+" 批"),
      el("span","batch-text clip",label||item.title),
      el("span","batch-count"+(count?" issue":""),date(item.created).slice(-5)+" · "+item.total+" 项"+(count?" · "+count+" 异常":"")));
    marker.title=item.title;
    if(!map.solo)band.append(marker);
    const segment={item,run,index,model,band,marker,start,width,active,height:176};
    map.segments.push(segment);
    if(model){
      // Compact crowded layers even when their dependencies prevent grouping.
      for(const layer of model.layers)if(layer.length>=6)for(const n of layer)n.tile=true;
      if(!model.rounds)paintGraph(model,run,band);
      else band.classList.add("team-map");
      for(const layer of model.layers){
        const pitch=layer.some(n=>n.members)?126:layer.every(n=>n.tile)?78:run.team?layer.length===2?222:202:146;
        segment.height=Math.max(segment.height,pitch*layer.length+(run.team?192:32));
        layer.forEach((n,j)=>{
          n.wx=start+insetOf(model)+n.layer*step;
          n.wy=(j-(layer.length-1)/2)*pitch-(n.tile||run.team?0:22);
          n.batch=index+1;
          if(!model.rounds)bindSeriesNode(segment,n);
        });
      }
    }else{
      if(!run&&!nextFetch.has(item.id)){
        band.setAttribute("aria-busy","true");
      }else{
        segment.note=button("batch-note","打开 "+item.title,()=>visitBatch(item.id));
        segment.note.textContent=run?"依赖不完整 · 查看列表":"暂时无法读取 · 重试";
        band.append(segment.note);
      }
    }
    area.insertBefore(band,area.children[offset]||null);
    start+=width;
  }
  $("faultKey").hidden=!map.segments.some(s=>s.model?.layers.some(l=>l.some(n=>n.t&&group(n.t)===2)));
  map.worldWidth=start-slots[0].start;
  map.mid=start-map.worldWidth/2;
  const activeStage=map.segments.find(s=>s.active);
  if(activeStage&&map.segments.some(s=>s.model?.rounds)){
    const count=map.rounds?.length||0;
    if(count>roundLimit){
      map.mid=roundMid(activeStage,count-roundLimit);
    }else if(map.worldWidth*zoom>$("viewport").clientWidth){
      map.mid=activeStage.start+activeStage.width/2;
    }
  }
  map.worldHeight=Math.max(...map.segments.map(s=>s.height));
  camera.maxHeight=Math.max(camera.maxHeight||0,map.worldHeight);
  placeSeries();
  highlight();hydrateSeries();
}
function bindSeriesNode(segment,n){
  const b=n.node;
  if(!segment.active){
    b.classList.remove("card","agent","cluster","inbox","primary");
    b.removeAttribute("data-card");b.removeAttribute("data-cluster");
    if(n.members)b.dataset.peerCluster=n.clusterId;else if(n.t)b.dataset.peerTask=n.t.id;
    if(n.i===-2)b.classList.add("peer-inbox");
  }
  if(n.i!==-1)b.onclick=()=>inspectNode(segment.item.id,n);
}
// Switching the inspected run must not move the user's camera. In particular,
// keep the current zoom when the new sidebar changes the available width.
const batchDetails=el("div","batch-details");
batchDetails.id="batchDetails";
batchDetails.setAttribute("popover","auto");
batchDetails.setAttribute("role","dialog");
batchDetails.setAttribute("aria-label","批次详情");
document.body.append(batchDetails);
function hideBatchDetails(){
  if(batchDetails.matches(":popover-open"))batchDetails.hidePopover();
}
function offerBatchDetails(marker,item){
  hideBatchDetails();
  const dismiss=button("","取消",hideBatchDetails);
  const enter=button("enter","进入详情",async()=>{
    if(commandBusy)return;
    enter.disabled=true;
    try{
      if(data?.id!==item.id&&!records.has(item.id)){
        const run=await get("/api/run/"+item.id);
        if(!batchDetails.matches(":popover-open")||!marker.isConnected)return;
        records.set(item.id,run);
      }
      marker.focus({preventScroll:true});
      hideBatchDetails();
      enterBatchFocus(item.id);
    }catch(err){
      console.warn("Batch detail unavailable",item.id,err.name,err.message);
      if(enter.isConnected){
        enter.disabled=false;
        status.textContent="读取失败，可再次尝试";
      }
    }
  });
  dismiss.textContent="取消";
  enter.textContent="进入详情";
  const status=el("div","batch-details-status");
  status.setAttribute("role","status");
  const number=marker.querySelector(".batch-no").textContent;
  batchDetails.replaceChildren(el("strong","","单独查看"+number+"？"),status,dismiss,enter);
  const {left,bottom}=marker.getBoundingClientRect();
  batchDetails.style.left=Math.max(8,Math.min(left,innerWidth-230))+"px";
  batchDetails.style.top=Math.min(bottom+8,innerHeight-120)+"px";
  batchDetails.showPopover({source:marker});
  enter.focus({preventScroll:true});
}
function enterBatchFocus(id){
  const run=id===data?.id?data:records.get(id);
  if(!run||!camera||batchFocus)return;
  batchFocus={run:data,camera,zoom,autoFit,following,hash:location.hash,records:new Map(records),railPreference};
  generation++;
  closeTask(false);
  setFollow(false);
  selected=id;
  history.replaceState(null,"","#run="+id);
  camera=null;
  zoom=1;autoFit=true;
  signature="";
  renderHistory();
  renderSequence();
  show(run);
  reading=true;
  showNewRuns();
  $("sequence").querySelector(".batch-back")?.focus({preventScroll:true});
}
function leaveBatchFocus(){
  const saved=batchFocus;
  if(!saved)return;
  const run=data?.id===saved.run.id?data:saved.run;
  generation++;
  closeTask(false);
  batchFocus=null;
  selected=run.id;
  setFollow(saved.following);
  history.replaceState(null,"",saved.hash||location.pathname+location.search);
  for(const [id,record] of saved.records)records.set(id,record);
  camera=saved.camera;
  zoom=saved.zoom;
  autoFit=saved.autoFit;
  railPreference=saved.railPreference;
  signature="";
  renderHistory();
  renderSequence();
  show(run);
  reading=true;
  showNewRuns();
  $("viewport").focus({preventScroll:true});
}
function visitBatch(id){
  if(commandBusy)return false;
  if(data?.id===id)return true;
  if(!map?.segments?.some(s=>s.item.id===id)){choose(id);return false}
  camera.panned=true;
  generation++;selected=id;setFollow(false);
  history.replaceState(null,"","#run="+id);
  const run=records.get(id);
  if(!run){closeTask(false);refresh();return false}
  renderHistory();show(run);showNewRuns();
  return true;
}
function inspectNode(id,n){
  if(!visitBatch(id))return;
  if(n.members){
    revealGroup(n);
  }else if(n.round&&n.t){
    openRoundMember(n.round.index,n.t.id);
  }else if(n.round&&n.i===-3){
    openTask(outputId,"decision:"+n.round.index,true);
  }else if(n.round&&(n.round.past||n.i===-2)){
    openTask(outputId,"round:"+n.round.index,true);
  }else openTask(n.t?.id||outputId,undefined,true);
}
function hydrateSeries(){
  const list=currentSeries();
  if(!list||list.length<2||!map?.segments||!data)return;

  for(const {item} of camera.nearby){
    if(loading.size>=3)break;
    const id=item.id,cache=records.get(id);
    if(id===data.id||loading.has(id)||(nextFetch.get(id)||0)>Date.now())continue;
    const visible=map.segments.some(s=>s.item.id===id);
    if(cache&&cache.total===item.total&&(!cache.active||!visible||drag))continue;
    loading.add(id);
    const owner=camera;
    get("/api/run/"+id).then(run=>{
      if(run.id!==id||!Array.isArray(run.tasks))throw Error("invalid batch");
      if(owner!==camera||!map?.segments||!owner.cacheIds.has(id)||id===data?.id)return;
      nextFetch.set(id,Date.now()+2300);
      if(cache&&JSON.stringify(cache)===JSON.stringify(run))return;
      records.set(id,run);
      owner.widths.set(id,graphWidth(layoutGraph(run)));
      if(map.segments.some(s=>s.item.id===id))scheduleSeriesDraw();
    }).catch(err=>{
      console.warn("Batch unavailable",id,err.name,err.message);
      if(owner!==camera||!owner.cacheIds.has(id))return;
      nextFetch.set(id,Date.now()+15000);
      const seg=map?.segments?.find(s=>s.item.id===id);
      if(seg&&!seg.run){
        seg.band.removeAttribute("aria-busy");
        seg.run=null;
        scheduleSeriesDraw();
      }
    }).finally(()=>{loading.delete(id);hydrateSeries()});
  }
}
let seriesDraw=0;
function scheduleSeriesDraw(){
  if(!seriesDraw)seriesDraw=requestAnimationFrame(()=>{
    seriesDraw=0;
    if(map?.segments)drawSeries(currentSeries());
  });
}
// A three-item window may be narrower than the screen. Hold the outgoing
// item until its trailing edge approaches the clip, or the next window is
// centred. The two travel directions have separate gates to avoid flicker.
function dragWindow(first,count,limit,midAt,boundary=(i,j)=>(midAt(i)+midAt(j))/2){
  const last=Math.max(0,count-limit);
  let i=Math.max(0,Math.min(first,last));
  if(!last)return {first:0,left:1,right:1};
  const half=$("viewport").clientWidth/2,scale=map.spacing;
  function margin(dir){
    const edge=boundary(i,i+dir);
    const gap=(midAt(i+dir)-midAt(i))*dir*scale;
    const next=(midAt(i+dir)-edge)*dir*scale;
    // At the old centre crossing, the trailing edge of the outgoing item
    // is one middle slot away. Use its actual width for uneven series.
    const inner=Math.abs(boundary(i,i-dir)-edge)*scale;
    const delay=Math.max(0,Math.min(next-8,half-inner-10));
    return {px:(edge-camera.x)*dir*scale+delay,range:Math.min(148,gap*.36)};
  }
  while(i>0&&margin(-1).px<0)i--;
  while(i<last&&margin(1).px<0)i++;
  function fade({px,range}){
    const x=Math.min(1,Math.max(0,px/range));
    return x*x*(3-2*x);
  }
  return {first:i,left:i<last?fade(margin(1)):1,right:i>0?fade(margin(-1)):1};
}
function roundMid(s,index){
  return s.start+insetOf(s.model)+stepOf(s.model)*(index*3+(3*roundLimit+1)/2);
}
function mountRounds(s){
  const {model,run,band}=s,count=model.rounds.length;
  const {first,left,right}=dragWindow(s.firstRound??Math.round((camera.x-roundMid(s,0))/(3*stepOf(model))),
    count,roundLimit,i=>roundMid(s,i));
  if(first!==s.firstRound){
    const rounds=model.rounds.slice(first,first+roundLimit);
    const retained=new Map(),retired=[];
    for(const tr of model.traffic||[]){
      if(rounds.includes(tr.round)){retained.set(tr.round,tr);continue}
      retired.push(tr);
    }
    model.traffic=rounds.map(round=>{
      if(retained.has(round))return retained.get(round);
      const group=el("div","round-band");
      group.dataset.round=round.index+1;
      const layers=model.layers.slice(round.index?round.layer:0,round.layer+3);
      const links=round.links;
      const tr=paintGraph(model,run,group,{layers,links,round});
      for(const layer of layers)for(const n of layer)bindSeriesNode(s,n);
      return Object.assign(tr,{band:group,layers,links});
    });
    // Keep the two common subtrees in place, including focus on a held node.
    let next=null;
    for(const tr of model.traffic.toReversed()){
      if(!tr.band.isConnected)band.insertBefore(tr.band,next);
      next=tr.band;
    }
    model.visible={layers:model.traffic.flatMap(tr=>tr.layers),links:model.traffic.flatMap(tr=>tr.links)};
    s.firstRound=first;
    // Removing a focused element synchronously fires focusout. Its trace
    // handler must already see the new set of nodes and paths.
    for(const tr of retired){
      tr.band.remove();
      for(const layer of tr.layers)for(const n of layer)n.node=null;
      for(const e of tr.links)e.path=e.arrow=e.samples=e.sampleKey=null;
    }
    if(s.active&&retired.length)highlight();
  }
  for(const [i,tr] of model.traffic.entries()){
    const opacity=i===0?left:i===roundLimit-1?right:1;
    tr.round.opacity=opacity;tr.band.style.opacity=opacity;tr.band.inert=opacity===0;
  }
}
function updatePanRange(center){
  const count=center?.model?.rounds?.length||0;
  const total=camera.slots.length,nav=$("windowNav"),range=$("windowRange");
  const first=camera.first+1,last=first+map.segments.length-1;
  const nested=count>roundLimit;
  nav.hidden=!nested&&total<=batchLimit;
  $("earlier").hidden=nested||first===1;
  $("later").hidden=nested||last===total;
  const text=nested? (map.solo?"":"第 "+(center.index+1)+" 批 · ")+
    (center.firstRound+1)+" – "+(center.firstRound+roundLimit)+" / "+count+" 轮":
    first+" – "+last+" / "+total+" 批";
  if(range.textContent!==text)range.textContent=text;
  nav.setAttribute("aria-label",nested?"横向拖动查看协作轮次和关联批次":"横向移动批次");
}
// At long range, keep the three visible chapters readable. Zoom controls
// detail while column spacing and the minimum hit target use screen pixels.
function seriesSpacing(z,w){
  if(map.solo||z>=.5||autoFit)return z;
  const k=Math.min(1,(.5-z)/.2);
  const readable=Math.min(.80,(w-32)/(slotWidth*batchLimit));
  return z+Math.max(0,readable-z)*k*k*(3-2*k);
}
function placeSeries(fitNow=false){
  const box=$("viewport"),area=$("cards"),w=box.clientWidth,h=box.clientHeight;
  const axisHeight=axisInset();
  if(!w||h<=axisHeight)return;
  // Fit is a scale policy. Recentring is an explicit action, not a side effect
  // of translating the canvas, polling, or mounting a different round.
  const initial=camera.x===null;
  if(initial)camera.x=map.mid;
  const centerStage=()=>map.segments.find(s=>s.start<=camera.x&&camera.x<s.start+s.width);
  const center=centerStage(),nested=center?.model?.rounds?.length>roundLimit;
  const team=map.segments.find(s=>s.model?.rounds);
  // Hidden rounds remain in world coordinates for panning. Counting them
  // toward fit would shrink everything when crossing a long batch's edge.
  const fitWidth=team?Math.min(map.worldWidth,roundLimit*3*stepOf(team.model)):map.worldWidth;
  const fit=Math.max(.001,Math.min(map.solo&&!team?1:32,(w-24)/fitWidth,(h-axisHeight-12)/map.worldHeight));
  if(fitNow){
    autoFit=true;camera.panned=true;
    camera.x=nested?roundMid(center,center.firstRound??0):map.mid;
    delete camera.prevBalance;
  }
  if(autoFit){
    zoom=fit;camera.y=0;
    if(initial||(!camera.panned&&!reading)||fitNow){
      const start=map.segments[0].start;
      const half=fitWidth/2;
      camera.x=Math.max(start+half,Math.min(start+map.worldWidth-half,fitNow?camera.x:map.mid));
    }
  }
  map.minZoom=Math.min(minZoom,fit,zoom);
  map.fitZoom=fit;
  // The first and last batches can be dragged to the middle even at fit zoom.
  const spacing=map.spacing=autoFit&&team?Math.max(zoom,Math.min(.8,(w-24)/fitWidth)):seriesSpacing(zoom,w);
  const single=map.solo&&map.rounds?.length===1;
  const half=single?0:Math.min(slotWidth/2,(w-24)/spacing/2);
  const end=camera.slots.at(-1);
  camera.x=Math.max(half,Math.min(end.start+end.width-half,camera.x));
  const limit=Math.max(single?h*.48/zoom:0,camera.maxHeight/2-(h-axisHeight)/zoom*.28);
  camera.y=Math.max(-limit,Math.min(limit,camera.y));
  // The center stage owns its entire span, even when it contains many more
  // rounds than both neighbors. Never evict the stage under the pointer.
  let firstOpacity=1,lastOpacity=1;
  if(camera.panned&&camera.slots.length>batchLimit){
    const midAt=i=>{
      const middle=camera.slots[i+Math.floor(batchLimit/2)];
      return middle.start+middle.width/2;
    };
    const boundary=(i,j)=>camera.slots[Math.max(i,j)+Math.floor(batchLimit/2)].start;
    const {first:i,left,right}=dragWindow(camera.first,camera.slots.length,batchLimit,midAt,boundary);
    if(i!==camera.first){camera.first=i;drawSeries(currentSeries());return}
    // Only the batch being exchanged fades. Its opacity reaches zero at
    // the swap point, so a fourth batch never needs to be mounted.
    firstOpacity=left;lastOpacity=right;
  }
  const glyph=autoFit?zoom:Math.max(zoom,Math.min(.55,spacing*.94));
  area.style.setProperty("--zoom",glyph);
  // Keep names and faces readable at overview scale without moving their anchors.
  const column=spacing*280;
  area.style.setProperty("--owner-width",Math.max(38,Math.min(120,column-24))/glyph+"px");
  area.style.setProperty("--label-width",Math.max(38,Math.min(116,column-26))/glyph+"px");
  const dots=glyph<(autoFit ? .2 : .29);
  const faceScale=Math.max(1,Math.min(1.64,.43/glyph));
  area.style.setProperty("--face-scale",faceScale);
  area.style.setProperty("--name-size",Math.min(53,12.5/glyph)+"px");
  area.style.setProperty("--reading",Math.min(2.5,Math.max(.74,.94/glyph)));
  area.classList.toggle("far",glyph<.54);
  area.classList.toggle("tight",glyph<.70);
  area.classList.toggle("micro",glyph<.37);
  area.classList.toggle("dots",dots);
  const panorama=!map.solo&&zoom<.44&&spacing>=.37;
  const cardWidth=Math.min(168,Math.round(spacing*286));
  area.classList.toggle("panorama",panorama);
  area.style.setProperty("--compact-width",cardWidth+"px");
  $("actual").textContent=(zoom<.1?(zoom*100).toFixed(1):Math.round(zoom*100))+"%";
  $("smaller").disabled=zoom<=map.minZoom+.000001;$("larger").disabled=zoom>=32;
  $("fitSeries").setAttribute("aria-pressed",autoFit);
  const offsetX=w/2-camera.x*spacing,offsetY=(h+axisHeight)/2-camera.y*zoom;
  for(const s of map.segments){
    const left=s.left=offsetX+s.start*spacing,width=s.width*spacing;
    const visible=left<w&&left+width>0;
    s.opacity=s===map.segments[0]?firstOpacity:s===map.segments.at(-1)?lastOpacity:1;
    s.band.style.opacity=s.opacity;
    s.band.inert=s.opacity===0;
    s.band.hidden=!visible;
    if(!visible&&!s.active)continue;
    s.band.style.setProperty("--edge-x",left+"px");
    // A normal-width header moves with its batch, including at the clip edge.
    const from=width<=w?left:Math.max(0,left),span=width<=w?width:Math.min(w,left+width)-from;
    s.marker.style.left=from+"px";s.marker.style.width=span+"px";
    s.marker.hidden=span<43;
    s.marker.classList.toggle("small",span<405);
    s.marker.classList.toggle("tiny",span<175);
    if(s.note){s.note.style.left=left+width/2+"px";continue}
    if(!s.model)continue;
    if(s.model.rounds)mountRounds(s);
    const {layers,links}=onStage(s.model);
    // Centre the visible envelope, including the round heading and captions.
    // A deliberate pan is an offset from this centre, never a snap target.
    let balance=0;
    for(const layer of layers){
      const compact=layer.length>=6&&layer.every(n=>n.tile);
      if(!compact)continue;
      const pitch=layer.some(n=>n.members)?126:Math.max(70,Math.min(78,(h-axisHeight-4)/glyph/layer.length));
      layer.forEach((n,i)=>{n.wy=(i-(layer.length-1)/2)*pitch});
    }
    if(single){
      const tr=s.model.traffic[0];
      const {top,bottom}=roundBounds(tr,spacing,glyph);
      balance=(top+bottom)/2;
      if(camera.prevBalance!==undefined){
        camera.y+=camera.prevBalance-balance/zoom;
        delete camera.prevBalance;
      }
      camera.balance=balance;
    }
    const y0=(h+axisHeight)/2-camera.y*zoom-balance;
    for(const layer of layers){
      const row=panorama&&!s.model.rounds&&!layer[0]?.tile;
      const room=(h-axisHeight-20)/(146*layer.length);
      let pitch=glyph;
      if(row)pitch=Math.max(.38,Math.min(.95,room));
      else if(!s.model.rounds&&!layer[0]?.tile&&layer.length>1&&!dots){
        // Allow room for the minimum-size circle, its name and the status mark.
        pitch=Math.max(glyph,Math.min(54/146,room));
      }
      layer.forEach(n=>{
        n.wideRow=!!(row&&n.t);
        if(n.wideRow)n.halfWidth=cardWidth/2;
        else if(n.members)n.halfWidth=clusterRadius*glyph*faceScale;
        else if(n.tile)n.halfWidth=120*glyph;
        else n.halfWidth=(n.i===-1?44:32)*glyph*faceScale;
        n.x=offsetX+n.wx*spacing;n.y=y0+(row?n.wy+22:n.wy)*pitch;
        n.node.style.left=n.x+"px";n.node.style.top=n.y+"px";
      });
    }
    if(s.model.traffic)placeTraffic(s.model,spacing,glyph);
    for(const {a,b,path,arrow} of links){
      if(a.round&&b.round!==a.round){
        const opacity=a.node?a.round.opacity:0;
        path.style.opacity=arrow.style.opacity=opacity;
        if(!opacity){path.setAttribute("d","");arrow.style.visibility="hidden";continue}
      }
      const x=a.x+a.halfWidth;
      const u=b.x-b.halfWidth;
      const y=a.y,v=b.y,mid=(x+u)/2;
      if(arrow){
        path.setAttribute("d","M"+[x,y]+" C"+[mid,y,mid,v,u,v]);
        arrow.setAttribute("transform","translate("+[mid,(y+v)/2]+") rotate("+Math.atan2(v-y,(u-x)/2)*180/Math.PI+")");
        arrow.style.visibility=u-x<54?"hidden":"visible";
      }else{
        const lane=offsetY-s.height*zoom/2;
        const p=x+34*zoom,q=u-34*zoom;
        path.setAttribute("d","M"+[x,y]+" C"+[p,y,p,lane,p+24*zoom,lane]+" H"+(q-24*zoom)+" C"+[q,lane,q,v,u,v]);
      }
    }
  }
  updatePanRange(centerStage());
  effects.layout();
}
function queuePan(){
  if(!panFrame)panFrame=requestAnimationFrame(()=>{panFrame=0;if(map?.segments)placeSeries()});
}
function zoomAt(next,x=0,y=0){
  if(!map?.segments)return;
  next=Math.max(map.minZoom,Math.min(32,next));
  if(next===zoom&&!autoFit)return;
  const w=$("viewport").clientWidth,was=map.spacing;
  autoFit=false;camera.panned=true;
  if(x||y){
    if(map.solo&&map.rounds?.length===1)camera.prevBalance??=(camera.balance||0)/zoom;
  }
  camera.x+=x*(1/was-1/seriesSpacing(next,w));camera.y+=y*(1/zoom-1/next);
  zoom=next;reading=true;queuePan();
}
$("fitSeries").onclick=()=>{
  if(map?.segments)placeSeries(true);
  else if(map){autoFit=true;place()}
};
const viewport=$("viewport");
viewport.addEventListener("wheel",e=>{
  if(!map?.segments)return;
  e.preventDefault();
  const r=viewport.getBoundingClientRect();
  const factor=e.deltaMode===1?16:e.deltaMode===2?r.height:1;
  if(!e.ctrlKey&&(e.shiftKey||Math.abs(e.deltaX)>Math.abs(e.deltaY))){
    reading=true;camera.panned=true;camera.x+=(e.deltaX||e.deltaY)*factor/map.spacing;queuePan();
  }else{
    const exp=Math.max(-.26,Math.min(.26,-e.deltaY*factor*(e.ctrlKey ? .006 : .0014)));
    zoomAt(zoom*Math.exp(exp),e.clientX-r.left-r.width/2,e.clientY-r.top-(r.height+axisInset())/2);
  }
},{passive:false});
viewport.addEventListener("pointerdown",e=>{
  if(!map||!e.isPrimary||e.button!==0||drag||!$("cards").contains(e.target))return;
  const series=!!map.segments;
  if(!series&&viewport.scrollWidth<=viewport.clientWidth&&viewport.scrollHeight<=viewport.clientHeight)return;
  // Capture after a real drag only. A short press still activates its button.
  drag={id:e.pointerId,x:e.clientX,y:e.clientY,series,run:data.id,cx:viewport.scrollLeft,cy:viewport.scrollTop};
});
window.addEventListener("pointermove",e=>{
  if(!drag||e.pointerId!==drag.id||!map||data.id!==drag.run||drag.series!==!!map.segments)return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  if(!drag.moved){
    if(Math.hypot(dx,dy)<4)return;
    drag.moved=true;reading=true;hidePeek();hideBatchDetails();
    viewport.setPointerCapture(e.pointerId);
    viewport.classList.add("panning");
  }
  drag.x=e.clientX;drag.y=e.clientY;
  if(!drag.series){
    // scrollLeft/Top may be rounded by the browser. Carry fractional pixels
    // across moves and discard only motion beyond a hard boundary.
    drag.cx=Math.max(0,Math.min(viewport.scrollWidth-viewport.clientWidth,drag.cx-dx));
    drag.cy=Math.max(0,Math.min(viewport.scrollHeight-viewport.clientHeight,drag.cy-dy));
    viewport.scrollTo(drag.cx,drag.cy);
    return;
  }
  camera.panned=true;camera.x-=dx/map.spacing;camera.y-=dy/zoom;
  queuePan();
});
function finishPan(e){
  if(!drag||e.pointerId!==drag.id)return;
  viewport.classList.remove("panning");
  const {moved,refreshAfter}=drag;
  drag=null;
  if(moved&&e.type==="pointerup"){
    // Only suppress the synthetic click belonging to this gesture.
    const stop=e=>{if(e.detail) e.stopImmediatePropagation()};
    viewport.addEventListener("click",stop,{capture:true,once:true});
    setTimeout(()=>viewport.removeEventListener("click",stop,true),0);
  }
  if(refreshAfter)requestAnimationFrame(refresh);
}
window.addEventListener("pointerup",finishPan);
window.addEventListener("pointercancel",finishPan);
viewport.addEventListener("lostpointercapture",finishPan);
window.addEventListener("blur",()=>{if(drag)finishPan({pointerId:drag.id})});
viewport.addEventListener("keydown",e=>{
  if(!map||e.altKey||e.metaKey||e.ctrlKey)return;
  if(!map.segments){
    if(e.key==="0"){$("fitSeries").click();e.preventDefault()}
    return;
  }
  const delta={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
  if(delta){
    if(delta[0]&&!map.rounds&&zoom<=map.fitZoom*1.01)slideWindow(delta[0]);
    else{reading=true;camera.panned=true;camera.x+=delta[0]*104/map.spacing;camera.y+=delta[1]*104/zoom;queuePan()}
  }else if(e.key==="0")$("fitSeries").click();
  else if(["+","=","-"].includes(e.key))zoomAt(zoom*(e.key==="-" ? .8 : 1.25));
  else return;
  e.preventDefault();
});

// Only sent events form edges. Received copies and owner evidence must never
// inflate peer counts. The board's recent-mail window alone can omit old turns.
function teamMail(run){
  const all=new Map();
  for(const t of run.tasks)for(const e of t.events||[]){
    const m=e.message||(e.tool==="receive"?e:null);
    if(m?.id)all.set(m.id,m);
  }
  for(const m of run.team.mail||[])all.set(m.id,m);
  return [...all.values()].sort((a,b)=>a.at-b.at||a.id.localeCompare(b.id));
}
const memberName=id=>id==="astra"?(data?.team?.lead?"Astra":"一休"):id;
const decisionName=run=>run.team?.lead&&!run.closure?"Astra 决策":"一休决策";
function peerLabel(pair){
  const first=pair.messages[0];
  return pair.messages.some(m=>m.sender!==first.sender)?pair.ids.map(memberName).join(" ↔ "):memberName(first.sender)+" → "+memberName(first.to);
}
function pairKey(m){return [m.sender,m.to].sort().join("/")}
// A new collaboration round requires a complete set of submissions followed
// by an owner message actually received by a member. A tool turn, an in-flight
// correction or a queued message alone is not a new decision.
function priorRounds(run){
  const history=[],finished=new Map(),received=new Set(),events=[],delegations=new Set();
  for(const t of run.tasks)for(const e of t.events||[]){
    if(e.tool==="receive"&&e.sender==="astra")received.add(e.id);
    if(e.tool==="finish"&&e.ok)events.push({at:e.ended??e.at,id:t.id,summary:e.summary});
  }
  for(const m of teamMail(run))events.push({at:m.at,mail:m});
  events.sort((a,b)=>a.at-b.at);
  for(const e of events){
    if(!e.mail){finished.set(e.id,e.summary);continue}
    const m=e.mail;
    if(m.decision&&m.sender==="astra"&&received.has(m.id)){
      // One atomic delegation may wake many members. The first starts round 1.
      if(delegations.size&&!delegations.has(m.decision))history.push({reason:m,results:[...finished]});
      delegations.add(m.decision);
    }else if(!m.decision&&m.sender==="astra"&&received.has(m.id)&&(finished.size===run.tasks.length||m.id.startsWith("astra:auto_"))){
      history.push({reason:m,results:[...finished]});
    }
    finished.delete(m.to);
  }
  return history;
}
// Use the same boundaries for the graph, the conversation filter and the review.
// Inactive members keep their work between rounds without becoming new deliveries.
function teamRounds(run){
  const history=priorRounds(run),mail=teamMail(run);
  const rounds=[...history,null].map((past,index)=>{
    const start=index?history[index-1].reason.at:-Infinity;
    const end=past?past.reason.at:Infinity;
    const messages=mail.filter(m=>m.at>=start&&m.at<end);
    const ids=new Set(messages.flatMap(m=>[m.sender,m.to]));
    if(index)ids.add(history[index-1].reason.to);
    const results=new Map(past?.results);
    const tasks=[];
    run.tasks.forEach(t=>{
      const events=(t.events||[]).filter(e=>(e.ended??e.at)>=start&&(e.ended??e.at)<end);
      if(index&&!ids.has(t.id)&&!events.length&&!(t.turn_started>=start&&t.turn_started<end))return;
      // A resumed member can still have the previous answer in its checkpoint.
      // Only a finish inside this interval is a delivery for this round.
      const submitted=events.findLast(e=>e.tool==="finish"&&e.ok);
      if(!past){
        if(!index){tasks.push(t);return}
        const pending=t.status==="done"&&!submitted;
        tasks.push({...t,events,answer:submitted&&t.status==="done"?t.answer:"",
          ...(pending?{status:"pending",phase:"ready",brief:null,validation:null}:{})});
        return;
      }
      const done=submitted&&results.has(t.id);
      const answer=done?submitted.summary:events.at(-1)?.summary||"";
      tasks.push({...t,events,answer,brief:done&&answer===t.answer?t.brief:null,status:done?"done":"pending",
        phase:done?"submitted":"sleeping",validation:null,error:null});
    });
    const decision=past?run.team.decisions?.findLast(d=>d.action==="dispatch"?d.key===past.reason.decision:d.action==="continue"&&"astra:auto_"+d.key===past.reason.id):
      run.closure||run.team.decision;
    const hasDecision=!!(past||decision||run.team.state==="submitted"&&tasks.every(t=>t.status==="done"));
    return {index,past,messages,tasks,decision,hasDecision,orders:[]};
  });
  // The message that opened the next round is just its first assignment.
  // Never carry over earlier members' results or another round's instructions.
  for(let i=1;i<rounds.length;i++){
    rounds[i-1].orders=rounds[i].messages.filter(m=>m.sender==="astra");
  }
  return rounds;
}
function layoutTeam(run){
  const rounds=teamRounds(run),layers=[];
  function append(nodes){
    const parents=layers.at(-1)||[];
    for(const n of nodes){
      n.layer=layers.length;n.parents=parents;n.children=[];
      for(const p of parents)p.children.push(n);
    }
    layers.push(nodes);
  }
  append([{i:-1,round:rounds[0]}]);
  for(const round of rounds){
    const {index,past,tasks}=round;
    const prefix="@round"+index+"/";
    round.layer=layers.length;
    append(tasks.map(t=>({t,i:run.tasks.findIndex(r=>r.id===t.id),round,
      key:past?prefix+t.id:t.id})));
    append([{i:-2,round,key:past?prefix+"report":outputId}]);
    if(round.hasDecision){
      append([{i:-3,round,key:prefix+"astra"}]);
    }
  }
  const model=projectLayers(layers,run===data);
  for(const round of rounds)round.links=[];
  for(const edge of model.links)edge.b.round.links.push(edge);
  model.rounds=rounds;
  return model;
}
function peerThreads(run,mail,includeOwner=false){
  const pairs=new Map(),ids=new Set(run.tasks.map(t=>t.id));
  if(includeOwner)ids.add("astra");
  for(const m of mail){
    if(!ids.has(m.sender)||!ids.has(m.to)||m.sender===m.to)continue;
    const key=pairKey(m);
    if(!pairs.has(key))pairs.set(key,{key,ids:key.split("/"),messages:[]});
    pairs.get(key).messages.push(m);
  }
  return [...pairs.values()].sort((a,b)=>b.messages.at(-1).at-a.messages.at(-1).at);
}
function ownerLabel(run){
  if(run.closure)return run.closure.action==="terminate"?"已终止":"已完成";
  const t=run.team,action=t.decision?.action;
  if(action==="complete")return "一休已验收";
  if(action==="handoff")return "待一休验收";
  if(action==="dispatch")return "Astra 待派工";
  if(t.lead&&action==="reviewing"&&run.active)return t.calls?"Astra 正在复核":"Astra 正在拆解";
  if(teamExpired(t))return "活动时间已用完";
  if(run.paused)return "派工已暂停";
  if(action==="reviewing")return run.active?"正在复核":"需要注意 · 复核中断";
  if(action==="error")return "决策失败";
  if(action==="wait")return "等待新证据";
  if(action==="continue")return "待继续派工";
  return run.active?"准备复核":"需要注意 · 尚未启动复核";
}
function addTraffic(model,run,area,svg,round){
  const wire=cls=>{
    const p=document.createElementNS(svg.namespaceURI,"path");
    p.setAttribute("class",cls);svg.append(p);return p;
  };
  const members=model.layers[round.layer],byTask=new Map();
  for(const n of members)for(const t of n.members||[n.t])byTask.set(t.id,n);
  const pairList=peerThreads(run,round.messages);
  const recordsForRound=()=>{
    if(visitBatch(run.id))openTask(outputId,(round.messages.length?"mail:":"round:")+round.index,true);
  };
  const title=button("round-title","查看第 "+(round.index+1)+" 轮"+(round.messages.length?"成员联动":"详情"),()=>{
    if(!round.messages.length){recordsForRound();return}
    if(visitBatch(run.id))showMembers({round,node:title});
  });
  title.textContent="第 "+(round.index+1)+" 轮协作";
  const frame=el("div","round-frame");
  frame.dataset.round=round.index+1;
  frame.classList.toggle("latest",!round.past);
  frame.onclick=e=>{if(e.target===frame)recordsForRound()};
  frame.append(title);area.prepend(frame);
  const groups=[];
  for(const expansion of new Set(members.map(n=>n.expansion).filter(Boolean))){
    const items=members.filter(n=>n.expansion===expansion),box=el("div","member-frame");
    box.style.setProperty("--tone",expansion.tone);
    box.dataset.group=expansion.label;
    box.setAttribute("aria-hidden","true");frame.after(box);groups.push({box,items});
  }
  const tr={pairList,members,byTask,title,frame,round,groups,dense:members.some(n=>n.tile)};
  if(round.messages.length){
    const label="本轮 "+round.messages.length+" 条";
    const link=button("round-mail",label+"消息，查看本轮通信",recordsForRound);
    link.append(icon("discuss"),el("span","",label));
    frame.append(link);tr.roundMail=link;
  }
  if(pairList.length){
    if(members.length===2&&!members[0].tile)members[0].node.classList.add("upper-member");
    const talk=button("talk-link","成员对话",()=>{
      if(visitBatch(run.id))openTask(outputId,"thread:"+round.index+":"+tr.pair.key,true);
    });
    tr.talk=talk;tr.line=wire("talk-wire");tr.heads=wire("talk-arrows");
    area.append(talk);
    chooseThread(tr,"");
  }
  return tr;
}
function chooseThread(tr,id){
  if(!tr.talk)return;
  const prefix="thread:"+tr.round.index+":";
  const selected=focusedId===outputId&&view.startsWith(prefix)?view.slice(prefix.length):"";
  // Keep the last hovered route while the pointer travels toward its button.
  const pair=tr.pairList.find(p=>p.ids.includes(id))||tr.pairList.find(p=>p.key===selected)||tr.pair||tr.pairList[0];
  if(pair===tr.pair)return;
  tr.pair=pair;
  const {talk}=tr,last=pair.messages.at(-1),both=pair.messages.some(m=>m.sender!==last.sender);
  const label=peerLabel(pair);
  talk.dataset.direction=both?"both":"single";
  talk.setAttribute("aria-label",label+"，"+pair.messages.length+" 条消息");
  talk.replaceChildren(icon("discuss"),document.createTextNode(pair.messages.length+" 条"));
  talk._pair=pair;
  if(tr.geometry)placeThread(tr,...tr.geometry);
}
// Compute group bounds from the same rendered elements the user sees.
// Cache local footprints at each zoom level: dragging only translates them.
function roundBounds(tr,z,glyph){
  if(tr.size?.z!==z||tr.size.glyph!==glyph){
    const nodes=tr.layers.flat().filter(n=>n.i!==-1);
    const boxes=nodes.map(n=>{
      const r=n.node.getBoundingClientRect();
      const caption=n.tile&&!n.members?null:n.node.querySelector(".caption")?.getBoundingClientRect();
      const rects=caption?.width?[r,caption]:[r];
      return {n,l:Math.min(...rects.map(v=>v.left))-r.x-r.width/2,
        r:Math.max(...rects.map(v=>v.right))-r.x-r.width/2,
        t:Math.min(...rects.map(v=>v.top))-r.y-r.height/2,
        b:Math.max(...rects.map(v=>v.bottom))-r.y-r.height/2};
    });
    tr.size={boxes,glyph,z:boxes[0].r>0?z:null};
  }
  const {boxes}=tr.size;
  const pad=Math.min(24,Math.max(8,20*z)),padY=Math.max(12,Math.min(22,16*z));
  const left=Math.min(...boxes.map(v=>v.n.wx*z+v.l))-pad;
  const right=Math.max(...boxes.map(v=>v.n.wx*z+v.r))+pad;
  const header=right-left>=116?40:0;
  const top=Math.min(...boxes.map(v=>v.n.wy*glyph+v.t))-header-padY;
  const bottom=Math.max(...boxes.map(v=>v.n.wy*glyph+v.b))+padY;
  return {left,right,top,bottom,header};
}
function placeTraffic(model,spacing,z){
  // At overview scale compare neighbouring rounds along the same top and bottom edges.
  const bounds=model.traffic.map(tr=>roundBounds(tr,spacing,z));
  const align=autoFit&&model.traffic.length>1&&z<.54;
  const head=align?Math.min(...bounds.map(r=>r.top)):0;
  const foot=align?Math.max(...bounds.map(r=>r.bottom)):0;
  for(const [i,tr] of model.traffic.entries()){
    const first=tr.members[0],dx=first.x-first.wx*spacing,dy=first.y-first.wy*z;
    const {left,right,header}=bounds[i];
    const top=align?head:bounds[i].top,bottom=align?foot:bounds[i].bottom;
    const width=right-left,frame=tr.frame;
    frame.style.left=left+dx+"px";
    frame.style.width=width+"px";
    frame.style.top=top+dy+"px";
    frame.style.height=bottom-top+"px";
    for(const {box,items} of tr.groups){
      const a=items[0],b=items.at(-1),pad=Math.min(6,4.5*z);
      box.style.left=a.x-120*z-pad+"px";box.style.width=240*z+pad*2+"px";
      box.style.top=a.y-29.5*z-pad+"px";box.style.height=b.y-a.y+59*z+pad*2+"px";
    }
    tr.title.hidden=!header;
    if(tr.roundMail)tr.roundMail.hidden=width<221;
    placeThread(tr,z);
  }
}
function placeThread(tr,z){
  tr.geometry=[z];
  const {members,byTask}=tr;
  const compact=z<.4;
  const at=(btn,x,y)=>{
    btn.style.left=x+"px";btn.style.top=y+"px";
  };
  if(!tr.talk)return;
  const {talk,pair,line,heads}=tr;
  const [a,b]=pair.ids.map(id=>byTask.get(id)).sort((a,b)=>a.y-b.y);
  const straight=members.length===2&&!a.tile;
  const fold=a===b||compact;
  const x=straight?a.x:a.x+(a.members?clusterRadius:a.tile?120:76)*z+(tr.dense?14:44);
  const mid=(a.y+b.y)/2;
  const r=32*z+4;
  const up=pair.messages.some(m=>byTask.get(m.to)===a);
  const down=pair.messages.some(m=>byTask.get(m.to)===b);
  let d="",arrows="";
  const arrow=(x,y,dx,dy)=>"M"+[x-dx*5+dy*4,y-dy*5-dx*4]+" L"+[x,y]+" "+[x-dx*5-dy*4,y-dy*5+dx*4];
  if(!fold&&straight){
    d="M"+[x,a.y+r]+" V"+(b.y-r);
    if(up)arrows+=arrow(x,a.y+r,0,-1);
    if(down)arrows+=arrow(x,b.y-r,0,1);
  }else if(!fold){
    const start=a.x+(a.members?clusterRadius*z:a.tile?120*z:r),dy=Math.min(14,(b.y-a.y)*.2);
    const y1=a.y+dy,y2=b.y-dy,turn=Math.min(14,(y2-y1)/2);
    d="M"+[start,y1]+" H"+(x-turn)+" Q"+[x,y1]+" "+[x,y1+turn]+" V"+(y2-turn)+" Q"+[x,y2]+" "+[x-turn,y2]+" H"+start;
    if(up)arrows+=arrow(start,y1,-1,0);
    if(down)arrows+=arrow(start,y2,-1,0);
  }
  line.setAttribute("d",d);heads.setAttribute("d",arrows);
  talk.hidden=compact||tr.dense;
  at(talk,fold?a.x:x,fold?a.y-(a.members?clusterRadius*z:a.tile?30*z:r)-19:mid);
}
function graph(){
  const area=$("cards");
  const legend=$("graphTools").querySelector(".key");
  legend.classList.toggle("team-legend",!!data.team);
  legend.children[0].textContent=data.team?"派工与交付":"已交付";
  legend.children[1].textContent=data.team?"成员对话":"等待上游";
  map=layoutGraph();
  $("groupToggle").hidden=!map?.eligible;
  $("groupToggle").textContent=expandAll||expandedIds.size||anchorId?"收起分组":useMemberMap()?"成员联动":"展开全部";
  $("groupToggle").setAttribute("aria-expanded",!!(memberWindow||expandAll||expandedIds.size||anchorId));
  $("groupToggle").setAttribute("aria-controls",useMemberMap()&&!expandAll&&!expandedIds.size&&!anchorId?"memberPanel":"cards");
  if(!map){area.append(el("p","empty","依赖信息不完整，请切到列表查看任务。"));return}
  const items=currentSeries();
  $("fitSeries").hidden=false;
  if(items?.length>1||data.team||batchFocus){
    drawSeries(items?.length?items:[data]);return;
  }
  camera=null;
  singleZoomControls();
  paintGraph(map,data,area);
  place();
}
function paintGraph(model,run,area,part=model){
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("aria-hidden","true");svg.classList.add("paths");
  area.append(svg);
  const failed=run.tasks.some(t=>group(t)===2);
  const finished=run.tasks.length>0&&run.tasks.every(t=>t.status==="done");
  for(const edge of part.links){
    const {a,b}=edge;
    const path=document.createElementNS(svg.namespaceURI,"path");
    const state=a.t?.status;
    const fault=["failed","uncertain"].includes(state);
    const delivered=a.t?state==="done":b.t?.status!=="pending";
    const active=b.t?.status==="running"&&delivered&&b.t.phase!=="paused"||
      b.i===-3&&run.active&&b.round.decision?.action==="reviewing";
    path.setAttribute("class","wire "+(fault?"blocked":delivered?"linked":"waiting")+(b.i===-2?" output":""));
    path.dataset.from=nodeKey(a);path.dataset.to=nodeKey(b);
    if(b.i===-3)path.classList.add("to-owner");
    edge.path=path;svg.append(path);
    if(b.layer===a.layer+1){
      const arrow=document.createElementNS(svg.namespaceURI,"path");
      arrow.setAttribute("class","route-arrow");
      arrow.setAttribute("d","M-4 -4 1 0 -4 4");
      svg.append(arrow);edge.arrow=arrow;
    }
    if(active)path.classList.add("flowing");
  }
  for(const n of part.layers.flat()){
    n.node=makeNode(n,run);n.node._context=n;
    const primary=n.t?(failed?group(n.t)===2:n.t.status==="running"):finished&&n===model.layers.at(-1)[0];
    n.node.classList.toggle("primary",primary);
    area.append(n.node);
  }
  if(part.round)return addTraffic(model,run,area,svg,part.round);
}
function place(){
  const box=$("viewport"),area=$("cards");
  if(!map||mode!=="graph"||!box.clientWidth||box.clientHeight<=8)return;
  if(map.segments){placeSeries();return}
  const {layers,links}=map;
  const vertical=!map.dense&&box.offsetWidth<565;
  const extent=Math.max(...layers.map(l=>l.length));
  const grouped=extent>=5&&layers.length===3;
  map.grouped=grouped;
  const skip=links.some(({a,b})=>b.layer-a.layer>1);
  const margin=skip?30:0;
  const compact=map.dense||box.offsetHeight<(extent<=2?405:485)||extent>=4;
  const roomy=!compact&&!vertical&&extent<=2&&box.offsetWidth>=920&&layers.length<=4&&(autoFit||zoom<=1.2);
  area.classList.toggle("roomy",roomy);
  map.radius=roomy?46:compact?32:37;
  map.leaderRadius=roomy?53:44;
  const flat=map.dense&&layers.slice(1,-1).every(layer=>layer.every(n=>n.tile));
  const spacing=flat?76:vertical?148:compact?136:roomy?194:159;
  // CSS fills the viewport at subpixel precision. Only the graph's intrinsic
  // footprint can create scrollbars, never a rounded clientWidth/clientHeight.
  const baseMain=layers.length*(map.dense?268:vertical?164:188);
  const baseCross=Math.max(flat?152:0,extent*spacing,
    ...layers.map(layer=>layer.some(n=>n.members)?layer.length*126:0))+margin;
  if(autoFit){
    zoom=Math.min(1,(box.clientWidth-8)/(vertical?baseCross:baseMain),(box.clientHeight-8)/(vertical?baseMain:baseCross));
    singleZoomControls();
  }
  const minMain=baseMain*zoom;
  const minCross=baseCross*zoom;
  area.classList.toggle("vertical",vertical);
  area.classList.toggle("compact",compact);
  area.style.setProperty("--map-width",(vertical?minCross:minMain)+"px");
  area.style.setProperty("--map-height",(vertical?minMain:minCross)+"px");
  area.style.setProperty("--zoom",zoom);
  const main=(vertical?area.clientHeight:area.clientWidth)/zoom;
  const across=(vertical?area.clientWidth:area.clientHeight)/zoom-margin;
  const breadth=vertical?box.clientWidth:box.clientHeight;
  const lift=compact?23:20;
  const step=Math.min(main-2*(vertical?82:102),(layers.length-1)*(vertical?218:roomy?416:345))/(layers.length-1);
  for(const layer of layers){
    const pitch=Math.min(across/layer.length,layer.some(n=>n.members)?126:spacing+(flat?16:44));
    layer.forEach((n,j)=>{
      n.m=main/2+(n.layer-(layers.length-1)/2)*step;
      n.c=margin+across/2+(j-(layer.length-1)/2)*pitch;
      if(grouped&&n.i<0)n.c=((vertical?box.scrollLeft:box.scrollTop)+breadth/2)/zoom;
      n.x=(vertical?n.c:n.m)*zoom;
      n.y=((vertical?n.m:n.c)-lift)*zoom;
      if(n.tile)n.y+=lift*zoom;
      n.node.style.left=n.x+"px";n.node.style.top=n.y+"px";
    });
  }
  const point=(m,c)=>vertical?[c*zoom,(m-lift)*zoom]:[m*zoom,(c-lift)*zoom];
  for(const {a,b,path,arrow} of links){
    if(grouped){
      const center=(a.i<0?a:b).c,member=(a.i<0?b:a).c;
      const visible=Math.abs(center-member)*zoom<breadth/2+40;
      path.style.display=visible?"":"none";
      if(arrow)arrow.style.display=path.style.display;
      if(!visible)continue;
    }
    const radius=map.radius;
    const start=a.m+(a.members?clusterRadius:a.tile?120:vertical?92:a.i===-1?(roomy?53:44):radius);
    const end=b.m-(b.members?clusterRadius:b.tile?120:radius);
    const startY=a.c+(a.tile?lift:0),endY=b.c+(b.tile?lift:0);
    const delta=(end-start)*.48;
    let d="M"+point(start,startY);
    if(b.layer-a.layer===1){
      const elbow=Math.min((end-start)*.54,Math.max(delta,step*.37));
      // Symmetric cubic. Its midpoint and tangent need no path measurement.
      const [x,y]=point((start+end)/2,(startY+endY)/2);
      const angle=Math.atan2(endY-startY,end-start-elbow)*180/Math.PI;
      arrow.setAttribute("transform","translate("+x+" "+y+") rotate("+(vertical?90-angle:angle)+")");
      arrow.style.visibility=(end-start)*zoom<46?"hidden":"visible";
      d+=" C"+point(start+elbow,startY)+" "+point(end-elbow,endY)+" "+point(end,endY);
    }else{
      // Route long dependencies above the node labels, using the inter-column gutters.
      const lane=vertical?14:lift+12, l=a.m+step/2+(vertical?28:0),r=b.m-step/2+(vertical?28:0);
      d+=" C"+point(l,startY)+" "+point(l,startY)+" "+point(l,lane+12)
        +" Q"+point(l,lane)+" "+point(l+12,lane)+" L"+point(r-12,lane)
        +" Q"+point(r,lane)+" "+point(r,lane+12)+" C"+point(r,endY)+" "+point(r,endY)+" "+point(end,endY);
    }
    path.setAttribute("d",d);
  }
  area.classList.toggle("pannable",box.scrollWidth>box.clientWidth||box.scrollHeight>box.clientHeight);
  effects.layout();
}
// Group only interchangeable branches. Compare every original edge, including
// long links, before projecting the DAG. Task IDs always refer to real tasks.
const expandedIds=new Map();
const expansionKey=(n,id=n.t.id)=>(n.round?.index??"")+"/"+id;
const statusOrder=t=>({failed:0,uncertain:0,running:1,pending:2,done:3})[t.status]??4;
let expandAll=false, reading=false, anchorId="";
const nodeKey=n=>n.clusterId||n.key||n.t?.id||(n.i===-2?outputId:"@lead");
const problems=()=>data.tasks.filter(t=>group(t)===2);
function priority(){
  return problems()[0]||data.tasks.find(t=>t.status==="running")||data.tasks.find(t=>t.status==="pending");
}
function bucket(t){
  if(t.phase==="sleeping")return "休眠中";
  if(group(t)===2)return "异常";
  if(t.phase==="paused")return "已暂停";
  if(t.repair_pending)return "待修复";
  if(t.repair_call&&t.status==="running")return "修复中";
  if(t.status==="running"){
    if(["testing","checking","baseline","replay"].includes(t.phase))return "测试中";
    return t.project?"开发中":"执行中";
  }
  return stateNames[t.status];
}
function projectLayers(layers,active){
  const byTask=new Map(),lookup=new Map();
  const member=memberView();
  let eligible=false;
  const display=layers.map(layer=>{
    if(layer.length<5)return layer;
    const families=new Map();
    for(const n of layer){
      const key=JSON.stringify([n.parents,n.children].map(nodes=>nodes.map(p=>p.i).sort((a,b)=>a-b)));
      if(!families.has(key))families.set(key,[]);
      families.get(key).push(n);
    }
    const result=[];
    for(const family of families.values()){
      if(family.length<5){result.push(...family);continue}
      eligible=true;
      const bins=new Map();
      for(const n of family){
        n.tile=true;
        const label=bucket(n.t);
        n.expansion=active&&expandedIds.get(expansionKey(n));
        const single=active&&(expandAll||n.expansion||(!member&&n.t.id===focusedId)||n.t.id===anchorId);
        const key=single?n.i:label;
        if(!bins.has(key))bins.set(key,[]);
        bins.get(key).push(n);
      }
      for(const [key,bin] of bins){
        const n=bin.length===1?bin[0]:{...bin[0],members:bin.map(o=>o.t),clusterId:"@"+family[0].layer+"-"+family[0].i+"-"+key,label:key};
        result.push(n);
        for(const original of bin)lookup.set(original,n);
      }
    }
    if(result.every(n=>n.tile)){
      const rank=n=>n.expansion?.rank??statusOrder(n.t);
      const first=n=>n.expansion?.first??n.i;
      result.sort((a,b)=>rank(a)-rank(b)||first(a)-first(b));
    }
    return result;
  });
  const links=[];
  for(const b of display.flat()){
    if(b.t)for(const task of b.members||[b.t])byTask.set(task.id,b);
    for(const a of new Set(b.parents.map(p=>lookup.get(p)||p)))links.push({a,b});
  }
  return {layers:display,links,byTask,eligible,dense:display.some(layer=>layer.some(n=>n.tile))};
}
// The conversation view is independent of graph zoom and per-round camera position.
let memberWindow=null;
function useMemberMap(){return !!data?.team&&data.tasks.length>=6}
function memberGoal(t,round){
  if(round){
    const {work,request}=roundWork(t,round);
    return work||request||nameOf(t);
  }
  if(t.status==="done"&&t.brief)return t.brief.work;
  return excerpt(t.task,105).split(/[。！？\n]/)[0]||nameOf(t);
}
function memberResult(t,round){
  if(round&&t.status==="done"){
    const {finding,quote,answer}=roundWork(t,round);
    return finding||quote||answer||"未单列结论";
  }
  if(t.status==="done"&&t.brief)return t.brief.finding;
  const last=t.events?.findLast(e=>e.tool!=="receive");
  if(group(t)===2)return summary(t);
  if(t.status==="done"&&t.answer)return excerpt(t.answer,170);
  if(last?.message)return "发给 "+last.message.to+" · "+excerpt(last.message.text,118);
  return excerpt(last?.summary||actionText(last)||summary(t),150);
}
// Place people along two facing arcs. Neighbours with frequent exchanges sit
// across from one another. Freeze the order until the user changes scope.
function contactOrder(ids,pairs){
  const order=ids.slice(),mid=Math.ceil(ids.length/2);
  if(ids.length<3||!pairs.length||ids.length>48)return order;
  const weights=new Map(order.map(id=>[id,[]]));
  for(const {ids:[a,b],messages} of pairs){
    const w=Math.sqrt(messages.length);
    weights.get(a).push([b,w]);weights.get(b).push([a,w]);
  }
  const positions=new Map(order.map((id,i)=>[id,i]));
  const cost=(id,i,skip)=>weights.get(id).reduce((sum,[other,w])=>{
    if(other===skip)return sum;
    const j=positions.get(other);
    const distance=Math.abs(i%mid-j%mid);
    return sum+w*(distance+((i<mid)===(j<mid)?mid*.52:0));
  },0);
  for(let pass=0;pass<8;pass++){
    let changed=false;
    for(let i=0;i<order.length;i++)for(let j=i+1;j<order.length;j++){
      const a=order[i],b=order[j];
      if(cost(a,i,b)+cost(b,j,a)<=cost(a,j,b)+cost(b,i,a)+.001)continue;
      order[i]=b;order[j]=a;positions.set(a,j);positions.set(b,i);changed=true;
    }
    if(!changed)break;
  }
  return order;
}
function memberThread(key){
  const state=memberWindow;
  const pair=state.links.get(key);
  if(!pair)return;
  state.selected=key;traceContacts(key);
  $("memberPairs").value=key;
  const next=(state.round===undefined?"pair:":"thread:"+state.round+":")+key;
  const dest=mailState(next);
  dest.query="";dest.member="";dest.limit=Math.max(50,pair.messages.length);
  openTask(outputId,next,true);
}
function inspectContact(id){
  const state=memberWindow;
  state.selected=id;traceContacts(id);
  $("memberPairs").value="";
  if(id==="astra")openTask(outputId,state.round===undefined?"messages":"mail:"+state.round,true);
  else if(state.round!==undefined)openRoundMember(state.round,id);
  else openTask(id,undefined,true);
}
function contactMailKey(s=memberWindow){
  return s.round===undefined?"contact:"+s.pinned:"roundcontact:"+s.round+":"+s.pinned;
}
function pinContact(id){
  const s=memberWindow;
  s.pinned=id;s.selected=id;s.preview=null;
  renderMembers();
  $("memberPairs").value="";
  openTask(outputId,contactMailKey(s),true);
}
function traceContacts(key){
  const s=memberWindow;
  if(s?.pinned&&!s.links.has(key))key=s.pinned;
  if(!s||s.preview===key)return;
  s.preview=key;
  const pair=s.links.get(key),t=s.people.get(key),area=$("memberReadout");
  const related=new Map();
  for(const p of s.links.values()){
    const active=pair?p===pair:p.ids.includes(key);
    p.line.classList.toggle("lit",active);
    if(active)for(const id of p.ids)related.set(id,p.messages.length);
  }
  $("memberMap").classList.toggle("spotlight",!!key);
  for(const cell of $("memberGrid").children){
    const id=cell.dataset.member;
    cell.classList.toggle("inspected",id===key||id===s.pinned||!!pair&&related.has(id));
    cell.classList.toggle("contact",related.has(id));
    cell.querySelector("small").textContent=id!==key&&related.has(id)?related.get(id)+" 条":"";
  }
  const hadFocus=area.contains(document.activeElement);
  const head=el("div","member-fact"),copy=el("div","network-copy");
  let action;
  copy.append(head);
  if(t){
    const incoming=s.mail.filter(m=>m.to===key),outgoing=s.mail.filter(m=>m.sender===key);
    head.append(face(indexOf(key),24),el("b","",memberName(key)),
      el("span","","收到 "+incoming.length+" 条 · 发出 "+outgoing.length+" 条"));
    if(key!=="astra"){
      head.append(el("span","member-state",bucket(t)),el("span","mission clip",memberGoal(t,s.scope)));
      copy.append(el("p","finding",memberResult(t,s.scope)));
    }
    const last=outgoing.at(-1)||incoming.at(-1);
    if(last){
      const label=last.sender===key?"发给 "+memberName(last.to):"来自 "+memberName(last.sender);
      const text=el("p","peek-mail");text.append(el("strong","",label),document.createTextNode(excerpt(last.text,180)));
      copy.append(text);
    }
    action=button("network-open","查看"+memberName(key)+"详情",()=>inspectContact(key));
    action.append(key==="astra"?"查看通信":"成员详情",icon("right"));
  }else if(pair||s.links.size){
    const p=pair||s.links.values().next().value;
    const [a,b]=p.ids,last=p.messages.at(-1),sent=p.messages.filter(m=>m.sender===a).length;
    if(!pair)head.append(el("span","lead-pair","交流最多"));
    head.append(face(indexOf(a),24),el("b","",memberName(a)),el("span","","发出 "+sent+" 条"),
      el("span","pair-dot","·"),face(indexOf(b),24),el("b","",memberName(b)),
      el("span","","发出 "+(p.messages.length-sent)+" 条"));
    const text=el("p","peek-mail");
    text.append(el("strong","",shortTime(last.at)+"  "+memberName(last.sender)+" → "+memberName(last.to)),document.createTextNode(excerpt(last.text,235)));
    copy.append(text);
    action=button("network-open","查看 "+peerLabel(p)+" 的对话",()=>memberThread(p.key));
    action.append("查看 "+p.messages.length+" 条",icon("right"));
  }else{
    head.textContent="还没有成员对话";
    copy.append(el("p","","可以点选成员查看任务与交付。"));
  }
  area.replaceChildren(copy);
  if(action)area.append(action);
  if(hadFocus)(action||$("memberClose")).focus({preventScroll:true});
}
function drawContactLines(){
  const s=memberWindow;
  if(!s)return;
  const map=$("memberMap"),w=map.clientWidth,h=map.clientHeight,positions=new Map();
  if(!w||!h)return;
  const mid=Math.ceil(s.order.length/2),half=Math.min(410,w/2-Math.min(172,w*.23));
  const height=Math.min(h-60,Math.max(mid-1,1)*84);
  for(const [i,cell] of Array.from($("memberGrid").children).entries()){
    const side=i<mid?-1:1,count=side<0?mid:s.order.length-mid;
    const k=count<2?0:(i%mid/(count-1)-.5)*2;
    const x=w/2+side*half*(1-.35*k*k),y=h/2+k*height/2;
    cell.style.left=x+"px";cell.style.top=y+"px";
    cell.style.setProperty("--label-room",Math.floor(Math.min(x,w-x)-24)+"px");
    cell.classList.toggle("east",side===1);
    positions.set(cell.dataset.member,{x,y,side});
  }
  for(const p of s.links.values()){
    const [a,b]=p.ids.map(id=>positions.get(id));
    const same=a.side===b.side;
    const pull=same?Math.min(half*.88,54+Math.abs(a.y-b.y)*.64):Math.abs(b.x-a.x)*.42;
    const control=v=>[v.x-v.side*pull,v.y];
    const d="M"+[a.x,a.y]+" C"+control(a)+" "+control(b)+" "+[b.x,b.y];
    for(const path of p.line.querySelectorAll("path"))path.setAttribute("d",d);
    // A stationary chevron retains direction when motion is paused. Sample
    // the tangent at the cubic midpoint without querying the SVG layout.
    const [cx]=control(a),[dx]=control(b);
    const angle=Math.atan2(2*(b.y-a.y),b.x-a.x+dx-cx)*180/Math.PI;
    const center=[(a.x+b.x+3*(cx+dx))/8,(a.y+b.y)/2];
    p.line.querySelector("polyline").setAttribute("transform","translate("+center+") rotate("+angle+")");
    for(const dot of p.line.querySelectorAll("circle"))dot.style.offsetPath='path("'+d+'")';
  }
}
new ResizeObserver(drawContactLines).observe($("memberMap"));
function contactLine(pair,i){
  const svg=$("memberLinks"),make=tag=>document.createElementNS(svg.namespaceURI,tag);
  const g=make("g"),hit=make("path"),line=make("path");
  g.dataset.pair=pair.key;g.dataset.count=pair.messages.length;
  g.style.setProperty("--weight",Math.min(4,1+Math.sqrt(pair.messages.length-1)*.85));
  hit.setAttribute("class","contact-hit");
  line.setAttribute("class","contact-wire");
  const mark=make("polyline"),both=pair.messages.some(m=>m.sender!==pair.messages[0].sender);
  g.classList.toggle("mutual",both);
  mark.setAttribute("points",both?"-4,-3 -8,0 -4,3 -8,0 8,0 4,-3 8,0 4,3":
    pair.messages[0].sender===pair.ids[0]?"-3,-4 2,0 -3,4":"3,-4 -2,0 3,4");
  g.append(line,mark,hit);
  for(const [j,id] of pair.ids.entries()){
    if(!pair.messages.some(m=>m.sender===id))continue;
    const dot=make("circle");
    dot.setAttribute("r","2.5");
    dot.style.setProperty("--delay",-(i*1.91+j*2.75)%7+"s");
    if(j)dot.classList.add("reverse");
    g.append(dot);
  }
  g.onpointerenter=()=>traceContacts(pair.key);
  g.onclick=()=>{
    $("memberPairs").focus({preventScroll:true});
    memberThread(pair.key);
  };
  return g;
}
function positionMembers(){
  if(!memberWindow)return;
  const header=document.querySelector(".workspace .heading");
  $("memberPanel").style.setProperty("--member-top",header.offsetTop+header.offsetHeight+"px");
}
new ResizeObserver(positionMembers).observe(document.querySelector(".workspace .heading"));
function renderMembers(){
  const s=memberWindow,grid=$("memberGrid"),panel=$("memberPanel");
  const round=s.round===undefined?null:teamRounds(data)[s.round];
  if(s.round!==undefined&&!round){closeMembers(false);return}
  const tasks=round?round.tasks:data.tasks;
  // Show direct partners across status groups. Never invent an edge from a
  // dependency or from two tasks sharing an owner.
  // A round title always includes the whole team, even when the diagram
  // has split it across status groups or another member joins on refresh.
  const scope=new Set(s.pinned?[s.pinned]:s.ids||tasks.map(t=>t.id));
  $("memberRecords").hidden=!round||!!s.pinned;
  $("memberUnpin").hidden=!s.pinned;
  s.scope=round;
  s.mail=(round?round.messages:teamMail(data)).filter(m=>scope.has(m.sender)||scope.has(m.to));
  const peers=peerThreads(data,s.mail),owner=s.mail.filter(m=>m.sender==="astra"||m.to==="astra");
  const exchanged=peers.reduce((n,p)=>n+p.messages.length,0);
  const actor=$("memberOwner");
  s.withOwner??=!peers.length&&!!owner.length;
  actor.hidden=!owner.length||s.pinned==="astra";
  actor.setAttribute("aria-pressed",s.withOwner);
  actor.replaceChildren(face(-1,19),"一休 "+owner.length+" 条");
  actor.title=(s.withOwner?"隐藏":"显示")+"一休与成员的往来";
  actor.setAttribute("aria-label","一休与成员的往来，"+owner.length+" 条消息");
  const pairs=s.withOwner||s.pinned==="astra"?peerThreads(data,s.mail,true):peers;
  pairs.sort((a,b)=>b.messages.length-a.messages.length);
  s.links=new Map(pairs.map(p=>[p.key,p]));
  const ids=new Set([...scope,...pairs.flatMap(p=>p.ids)]);
  s.people=new Map(tasks.filter(t=>ids.has(t.id)).map(t=>[t.id,t]));
  if(ids.has("astra"))s.people.set("astra",{id:"astra"});
  if(!s.people.size){closeMembers(false);return}
  const active=panel.contains(document.activeElement)?document.activeElement.dataset.member:null;
  const extra=s.people.size-Number(ids.has("astra"))-scope.size;
  $("memberTitle").textContent=(round?"第 "+(s.round+1)+" 轮":"全队")+" · "+(s.pinned?memberName(s.pinned)+" 的对话":"成员联动");
  $("memberStats").textContent=s.pinned?pairs.length+" 位联系人 · "+pairs.reduce((n,p)=>n+p.messages.length,0)+" 条消息":
    scope.size+" 人"+(extra>0?" + "+extra+" 位协作者":"")+" · 成员互发 "+exchanged+" 条";
  if(!s.order||s.people.size!==s.order.length||s.order.some(id=>!s.people.has(id))){
    s.order=contactOrder([...s.people.keys()],pairs);
  }
  const cells=new Map(Array.from(grid.children,n=>[n.dataset.member,n]));
  for(const [i,id] of s.order.entries()){
    const t=s.people.get(id);
    let cell=cells.get(id);
    if(!cell){
      cell=button("member-cell","",()=>pinContact(id));
      cell.dataset.member=id;
      cell.onfocus=()=>{if(cell.matches(":focus-visible"))traceContacts(id)};
      cell.onpointerenter=()=>traceContacts(id);
    }
    const name=memberName(id),mission=id==="astra"?name+"派工":memberGoal(t,round);
    const contacts=pairs.filter(p=>p.ids.includes(id));
    if(!cell.firstChild){
      const text=el("span","contact-name");
      text.append(el("b","clip",name),el("small"));
      const avatar=el("span","contact-avatar");avatar.append(face(indexOf(id),27));
      cell.style.setProperty("--tone",id==="astra"?"#ffad79":hue(indexOf(id)));
      cell.append(avatar,text);
    }
    cell.dataset.state=id==="astra"?"owner":group(t);
    cell.setAttribute("aria-label",name+"，"+contacts.length+" 位联系人，"+mission);
    cell.setAttribute("aria-pressed",id===s.pinned);
    cell.setAttribute("aria-controls","memberReadout detail");
    if(cell!==grid.children[i])grid.insertBefore(cell,grid.children[i]||null);
  }
  while(grid.children.length>s.order.length)grid.lastChild.remove();
  if(active&&cells.get(active)?.isConnected&&document.activeElement!==cells.get(active))cells.get(active).focus({preventScroll:true});
  const picker=$("memberPairs"),svg=$("memberLinks");
  const signature=JSON.stringify(pairs.map(p=>[p.key,peerLabel(p),p.messages.length]));
  if(signature!==s.linkSignature){
    const selected=picker.value;
    picker.replaceChildren(new Option("定位对话 · "+pairs.length+" 组",""));
    picker.hidden=!pairs.length;
    for(const p of pairs){
      const first=p.messages[0].sender;
      const sent=p.messages.filter(m=>m.sender===first).length;
      const option=new Option(peerLabel(p)+" · "+p.messages.length+" 条",p.key);
      option.setAttribute("aria-label",peerLabel(p)+"，共 "+p.messages.length+" 条，"+memberName(first)+" 发出 "+sent+" 条");
      picker.add(option);
    }
    if(s.links.has(selected))picker.value=selected;
    svg.replaceChildren(...pairs.map((p,i)=>p.line=contactLine(p,i)).reverse());
    s.linkSignature=signature;
  }else{
    for(const g of svg.children)s.links.get(g.dataset.pair).line=g;
  }
  $("noLinks").hidden=!!pairs.length;
  $("noLinks").textContent=s.pinned?"当前范围内暂无对话":"暂未记录成员间的消息";
  $("memberMap").style.setProperty("--rows",Math.ceil(s.order.length/2));
  const valid=k=>s.links.has(k)||s.people.has(k);
  if(!valid(s.selected))s.selected="";
  const key=valid(s.preview)?s.preview:s.selected;
  s.preview=null;traceContacts(key);
  positionMembers();drawContactLines();
}
function clearContact(){
  memberWindow.selected=memberWindow.pinned||"";$("memberPairs").value="";traceContacts(memberWindow.selected);
}
$("memberUnpin").onclick=()=>{
  const s=memberWindow,id=s.pinned,reopen=drawer.open&&view===contactMailKey(s);
  s.pinned="";s.selected="";s.preview=null;
  renderMembers();
  if(reopen)openTask(outputId,s.round===undefined?"messages":"mail:"+s.round,true);
  Array.from($("memberGrid").children).find(cell=>cell.dataset.member===id)?.focus({preventScroll:true});
  if(document.activeElement===$("memberUnpin")||document.activeElement===document.body)$("memberClose").focus({preventScroll:true});
};
$("memberPairs").onchange=e=>{
  memberWindow.selected=e.target.value;
  traceContacts(memberWindow.selected);
};
$("memberLinks").onpointerover=e=>{if(e.target===$("memberLinks"))traceContacts(memberWindow.selected)};
$("memberLinks").onclick=e=>{if(e.target===$("memberLinks"))clearContact()};
$("memberRecords").onclick=()=>{
  const round=memberWindow?.scope;
  if(round)openTask(outputId,(round.messages.length?"mail:":"round:")+round.index,true);
};
$("memberOwner").onclick=()=>{
  memberWindow.withOwner=!memberWindow.withOwner;memberWindow.preview="";
  renderMembers();
  if(memberWindow.pinned&&drawer.open&&view===contactMailKey())drawDetail();
};
$("memberMotion").onclick=()=>$("motion").click();
$("memberMap").onpointerleave=()=>{if(memberWindow)traceContacts(memberWindow.selected)};
function showMembers(n){
  hidePeek();reading=true;
  // A pinned agent is drawn outside its status tile, but still belongs to
  // the same group. Keep its messages in the round when opening that tile.
  const tasks=n?.round&&n.label?n.round.tasks.filter(t=>bucket(t)===n.label):n?.members;
  memberWindow={round:n?.round?.index,ids:tasks?.map(t=>t.id),origin:n?.node||$("groupToggle"),selected:""};
  $("memberPanel").hidden=false;$("groupToggle").setAttribute("aria-expanded",true);
  $("memberPanel").querySelector(".network-scroll").scrollTo(0,0);
  for(const region of document.querySelectorAll(".workspace > .stage,.workspace > .timebox"))region.inert=true;
  renderMembers();effects.sync();
  $("memberClose").focus({preventScroll:true});
}
function closeMembers(restore=true){
  if(!memberWindow)return;
  const {origin,round}=memberWindow;memberWindow=null;$("memberPanel").hidden=true;
  $("groupToggle").setAttribute("aria-expanded",!!(expandAll||expandedIds.size||anchorId));
  for(const region of document.querySelectorAll(".workspace > .stage,.workspace > .timebox"))region.inert=false;
  for(const id of ["memberGrid","memberLinks","memberReadout","memberPairs"])$(id).replaceChildren();
  effects.sync();
  if(restore){
    const source=origin.isConnected?origin:origin.matches(".round-title")?
      map?.traffic?.find(tr=>tr.round.index===round)?.title:
      Array.from($("cards").querySelectorAll("[data-cluster]")).find(n=>
        n.dataset.cluster===origin.dataset.cluster&&n.dataset.round===origin.dataset.round&&
        (n.closest("[data-batch]")?.dataset.batch||data.id)===data.id);
    (source||(!$("groupToggle").hidden?$("groupToggle"):$("viewport"))).focus({preventScroll:true});
  }
}
$("memberClose").onclick=()=>closeMembers();
function revealGroup(n){
  if(n.round&&(n.members.length>=6||zoom<.37)){
    showMembers(n);return;
  }
  const expansion={rank:statusOrder(n.t),first:n.i,label:n.label,tone:n.node.style.getPropertyValue("--hue")};
  for(const t of n.members)expandedIds.set(expansionKey(n,t.id),expansion);
  reading=true;drawStage();
  if(!map?.segments){pointAt(n.t.id,true);return}
  // Keep keyboard focus on the expanded member nearest the old group.
  const round=map.traffic?.find(tr=>tr.round.index===n.round?.index);
  const members=n.members.map(t=>(round||map).byTask.get(t.id)).filter(m=>m?.node?.isConnected);
  if(!members.length)return;
  const nearest=members.reduce((a,b)=>Math.abs(a.y-n.y)<=Math.abs(b.y-n.y)?a:b);
  nearest.node.focus({preventScroll:true});
}
function toggleGroups(reset=false){
  const collapse=reset||expandAll||expandedIds.size||anchorId;
  expandedIds.clear();expandAll=!collapse;anchorId="";
  reading=!!map?.segments;
  drawStage();
  if(!map?.segments)locate();
}
$("groupToggle").onclick=()=>{
  if(useMemberMap()&&!expandAll&&!expandedIds.size&&!anchorId)showMembers();
  else toggleGroups();
};
// Blank canvas clicks and panning never discard a reading or expansion state.
for(const id of ["viewport","timeline"]){
  for(const evt of ["pointerdown","wheel","keydown"]){
    $(id).addEventListener(evt,()=>{reading=true},{passive:true});
  }
}
const clusterRadius=39;
function clusterColor(t,label){
  if(group(t)===2)return "#ffb38c";
  if(t.status==="done")return "#78e1c3";
  if(t.status==="pending")return "#a5b2d3";
  return label==="测试中"?"#8addff":"#afbbff";
}
function makeCluster(n,run){
  const {t,members,label}=n;
  const name=members.length+" 位成员";
  const node=button("node cluster member-cluster","展开 "+name+"，"+label,()=>inspectNode(run.id,n));
  node.title=name+" · "+label;
  node.style.setProperty("--diam",clusterRadius*2+"px");
  node.style.setProperty("--hue",clusterColor(t,label));
  node.dataset.status=t.status;
  node.dataset.cluster=n.clusterId;
  node.dataset.count=members.length;
  if(n.round)node.dataset.round=n.round.index+1;
  const orbit=el("span","orbit"),core=el("span","core"),stack=el("span","cluster-faces");
  for(const member of members.slice(0,3))stack.append(face(run.tasks.findIndex(t=>t.id===member.id),22));
  core.append(stack);
  const badge=el("span","satellite");
  badge.append(icon(t.status==="running"?"pending":t.status));
  orbit.append(core,el("i","port in"),el("i","port out"),badge);
  const caption=el("span","caption");
  caption.append(el("b","clip",name));
  node.append(orbit,caption);
  return node;
}
function makeTile(n,run){
  const {t,i}=n;
  const sub=t.project&&t.status==="running"&&t.phase==="testing"
    ?"第 "+t.rounds+" 轮 · pytest":summary(t);
  const b=button("node tile agent","查看 "+t.id+" · "+sub,()=>inspectNode(run.id,n));
  if(n.round)b.dataset.round=n.round.index+1;
  b.style.setProperty("--hue",clusterColor(t,bucket(t)));b.dataset.status=t.status;
  b.dataset.card=t.id;
  const stack=el("span","stack"),caption=el("span","caption");
  stack.append(face(i,34));
  caption.append(taskName(t.id,"b"),el("span","clip",sub));
  b.append(stack,caption,icon(t.status==="running"?"clock":t.status));
  return b;
}
function alignTimeline(id){
  const box=$("timeline");
  if(!id||box.hidden)return;
  const row=Array.from(box.querySelectorAll("[data-time]")).find(n=>n.dataset.time===id);
  if(!row)return;
  const r=row.getBoundingClientRect(),v=box.getBoundingClientRect();
  const head=box.querySelector(".axis").offsetHeight;
  if(r.top<v.top+head||r.bottom>v.bottom)box.scrollTop+=r.top-v.top-(v.height-r.height+head)/2;
}
function inspectedNode(id){
  const selection=drawer.open?{id:focusedId,view}:reviewMemory;
  const member=selection?.id===id&&memberView(selection.view);
  if(member&&map?.rounds){
    const round=map.rounds[member.index];
    return round&&map.layers[round.layer].find(n=>n.t?.id===id||n.members?.some(t=>t.id===id));
  }
  return map?.byTask.get(id);
}
function pointAt(id,focus=false){
  if(!map)return;
  if(map.outside){
    camera=null;drawStage();
  }
  const box=$("viewport");
  const n=(id===outputId?map.layers.at(-1)[0]:inspectedNode(id))||map.layers[1][0];
  if(map.segments){
    camera.x=n.wx;camera.y=n.wy+(n.tile?0:22);camera.panned=true;
    placeSeries();
  }else box.scrollTo(n.x-box.clientWidth/2,n.y-box.clientHeight/2+(n.tile?0:22));
  if(focus)n.node.focus({preventScroll:true});
  alignTimeline(id);
}
function locate(){
  pointAt(focusedId||reviewMemory?.id||priority()?.id||(data.team?outputId:data.tasks[0].id));
}
function keepTaskVisible(id){
  if(mode!=="graph"||!map||!id)return;
  place();
  const node=(id===outputId?map.layers.at(-1)[0]:inspectedNode(id))?.node;
  if(map.outside||!node?.isConnected||node.closest("[hidden],[inert]")){pointAt(id);return}
  const box=$("viewport"),bounds=box.getBoundingClientRect(),r=node.getBoundingClientRect();
  const label=node.querySelector(".caption");
  const caption=label?.getClientRects().length?label.getBoundingClientRect():r;
  const dock=$("dock");
  const right=dock.hidden?bounds.right:Math.min(bounds.right,dock.getBoundingClientRect().left);
  const shift=(start,end,low,high)=>start<low?start-low:end>high?end-high:0;
  const dx=shift(Math.min(r.left,caption.left),Math.max(r.right,caption.right),bounds.left+8,right-8);
  const dy=shift(Math.min(r.top,caption.top),Math.max(r.bottom,caption.bottom),bounds.top+(map.segments?axisInset():0)+4,bounds.bottom-4);
  if(!dx&&!dy)return;
  if(map.segments){
    camera.panned=true;camera.x+=dx/map.spacing;camera.y+=dy/zoom;placeSeries();
  }else box.scrollBy(dx,dy);
}
function nextProblem(){
  const issues=problems();
  return issues[(issues.findIndex(t=>t.id===focusedId)+1)%issues.length];
}
function issueLink(){
  const jump=$("jumpIssue"),issues=problems();
  jump.hidden=!issues.length;
  if(!issues.length)return;
  const next=nextProblem();
  const prefix=issues.some(t=>t.id===focusedId)&&issues.length>1?"下一项":"定位";
  jump.replaceChildren(icon("locate"),el("span","clip",issues.length+" 项异常 · "+prefix+" "+next.id),icon("right"));
  jump.title="定位 "+next.id+"，"+(data.team?.lead==="astra"&&next.status==="failed"?"交由负责人处理":data.active?"本轮结束后可重试":"查看详情");
}
$("jumpIssue").onclick=()=>{const t=nextProblem();if(t)openTask(t.id)};


function singleZoomControls(){
  $("fitSeries").setAttribute("aria-pressed",autoFit);
  $("actual").textContent=Math.round(zoom*100)+"%";
  $("smaller").disabled=zoom<=minZoom;$("larger").disabled=zoom>=1.6;
}
function scale(next){
  if(map?.segments){zoomAt(next);return}
  autoFit=false;
  zoom=Math.max(minZoom,Math.min(1.6,Math.round(next*10)/10));
  singleZoomControls();place();locate();
}
$("smaller").onclick=()=>scale(map?.segments?zoom/1.25:zoom-.1);
$("larger").onclick=()=>scale(map?.segments?zoom*1.25:zoom+.1);
$("actual").onclick=()=>scale(1);
$("locate").onclick=locate;
new ResizeObserver(place).observe($("viewport"),{box:"border-box"});
let frame=0;
$("viewport").addEventListener("scroll",()=>{
  if(map&&!frame)frame=requestAnimationFrame(()=>{frame=0;if(map?.grouped)place();else effects.layout()});
},{passive:true});
function highlight(){
  const id=$("detail").open?focusedId:"";
  const recent=id?"":reviewMemory?.id;
  const recentNode=recent&&!map?.outside?inspectedNode(recent)?.node:null;
  const person=memberView(id?view:reviewMemory?.view);
  const selected=person&&id?inspectedNode(id):null;
  document.querySelectorAll("[data-card],[data-time],[data-cluster]").forEach(n=>{
    const task=n.dataset.card||n.dataset.time;
    const match=!person||!n._context||n._context.round?.index===person.index;
    if(task)n.setAttribute("aria-pressed",!!id&&task===id&&match);
    n.classList.toggle("recent-task",!!recent&&match&&(task===recent||n===recentNode));
  });
  if(map&&!map.outside){
    const key=selected?nodeKey(selected):id;
    for(const {path} of onStage(map).links)path.classList.toggle("selected",!!id&&[path.dataset.from,path.dataset.to].includes(key));
    $("cards").querySelector(".inbox")?.setAttribute("aria-pressed",id===outputId&&!roundView());
    traceBranch("");
  }
}
function drawStage(){
  syncCollaborationView(data);
  if(useCollaboration(data)){map=null;effects.sync();return}
  const area=$("cards"),current=document.activeElement;
  const focus=current.dataset.card||current.dataset.cluster;
  const x=$("viewport").scrollLeft,y=$("viewport").scrollTop;
  if(!peekTarget?.closest("#timeline"))hidePeek();
  $("windowNav").hidden=$("fitSeries").hidden=true;
  map=null;area.classList.remove("tracing");area.replaceChildren();
  $("graphTools").hidden=mode!=="graph";
  $("faultKey").hidden=!data.tasks.some(t=>group(t)===2);
  if(mode==="graph"){area.className="space";graph()}
  else{rows=mode==="list";drawCards()}
  $("viewport").scrollTo(x,y);
  if(focus){
    const target=Array.from(area.querySelectorAll("[data-card],[data-cluster]")).find(n=>(n.dataset.card||n.dataset.cluster)===focus)||map?.byTask.get(focus)?.node;
    (target||$("viewport")).focus({preventScroll:true});
  }
  highlight();effects.sync();
}
for(const key of ["graph","kanban","list"])$(key).onclick=()=>{
  setActivityOnly(false);
  closeMembers(false);
  mode=key;
  for(const item of ["graph","kanban","list"])$(item).setAttribute("aria-pressed",item===key);
  if(data){drawStage();$("viewport").scrollTo(0,0);if(mode==="graph"&&!map?.segments)locate()}
};

// Mark at most three rows without reordering a timeline under the reader.
function importantTasks(){
  const peers=new Map(data.tasks.map(t=>[t.id,new Set()]));
  if(data.team)for(const {sender,to} of teamMail(data)){
    if(!peers.has(sender)||!peers.has(to)||sender===to)continue;
    peers.get(sender).add(to);peers.get(to).add(sender);
  }
  const candidates=data.tasks.map(t=>{
    const contacts=peers.get(t.id).size;
    const blocked=t.status==="done"?0:data.tasks.filter(p=>p.status==="pending"&&p.needs.includes(t.id)).length;
    const issue=group(t)===2;
    const label=issue?"需处理":blocked?"影响 "+blocked+" 项":contacts>=2?"联系 "+contacts+" 人":"";
    return {id:t.id,issue,blocked,contacts,label};
  });
  return new Map(candidates.filter(t=>t.label).sort((a,b)=>
    b.issue-a.issue||b.blocked-a.blocked||b.contacts-a.contacts).slice(0,3).map(t=>[t.id,t.label]));
}
// Keep rows mounted while polling so a pointer resting on a bar stays put.
function timeline(){
  const box=$("timeline"),decisions=data.team?.decisions||[];
  $("timeGrip").hidden=box.hidden;
  const capped=data.team?.decision_count>decisions.length;
  const layout=JSON.stringify([data.id,!!data.team,data.tasks.map(t=>[t.id,nameOf(t)]),capped?decisions.length:!!decisions.length]);
  if(box._layout!==layout){
    if(box.contains(peekTarget))hidePeek();
    const lastFocus=document.activeElement?.dataset?.time,scroll=box.scrollTop;
    box._layout=layout;
    const axis=el("div","axis"),ticks=el("div","ticks");
    for(let i=0;i<=4;i++)ticks.append(el("span"));
    axis.append(el("span","","任务"),ticks,el("span","time-duration",data.team?"活动用时":"耗时"));box.replaceChildren(axis);
    data.tasks.forEach((t,i)=>{
      const row=button("time-row",nameOf(t)+" "+t.id+" 查看详情",()=>openTask(t.id));
      row.dataset.time=t.id;row.style.setProperty("--accent",hue(i));
      const label=el("span","tlname");label.append(face(i,24),el("span","clip",t.id));
      row.append(label,el("span","track"),el("span","time-duration"));box.append(row);
      if(lastFocus===t.id)row.focus({preventScroll:true});
    });
    if(decisions.length){
      const row=button("time-row owner-time","查看一休的决策依据",()=>openTask(outputId,"overview",true));
      row.dataset.time=outputId;row.style.setProperty("--accent","#ffa477");
      const label=el("span","tlname");
      label.append(face(-1,24),el("span","clip",data.team?.lead?"派工与验收":capped?"一休 · 近 "+decisions.length+" 次":"一休决策"));
      row.append(label,el("span","track"),el("span","time-duration"));box.append(row);
      if(lastFocus===outputId)row.focus({preventScroll:true});
    }
    box.scrollTop=scroll;
  }
  const marks=importantTasks();
  for(const row of box.querySelectorAll(".time-row")){
    const reason=marks.get(row.dataset.time);
    row.classList.toggle("important",!!reason);
    row.querySelector(".tl-badge")?.remove();
    if(reason)row.querySelector(".tlname").append(el("span","tl-badge",reason));
  }
  updateTime();
  if(activityOnly)fitActivityRows();
}
function activityPeriods(t,now){
  if(!t.started)return [];
  const periods=[];
  // Merge consecutive turns visually, but retain their boundaries for inspection.
  if(data.team)for(const e of t.events||[]){
    if(!e.started||!e.ended)continue;
    const prev=periods.at(-1);
    if(prev&&e.started-prev.end<1){
      prev.end=Math.max(prev.end,e.ended);prev.steps.push(e);
    }else periods.push({start:e.started,end:e.ended,steps:[e]});
  }
  const live=t.status==="running";
  if(!periods.length)periods.push({start:t.started,end:t.ended||(live?now:t.started),live});
  else if(live&&t.turn_started)periods.push({start:t.turn_started,end:now,live});
  if(group(t)===2)periods.at(-1).error=true;
  return periods;
}
function updateTime(){
  const times=data.tasks.filter(t=>t.started),now=clockNow();
  const decisions=(data.team?.decisions||[]).map(d=>{
    const live=data.active&&d.action==="reviewing"&&d.key===data.team.decision?.key&&d.number===data.team.decision.number;
    return {start:d.at,end:d.ended||(live?Math.max(now,d.at):d.at),live,error:d.action==="error",decision:d};
  });
  const start=times.length?Math.min(...times.map(t=>t.started)):data.created;
  const endOf=t=>t.ended||(t.status==="running"?now:t.started);
  const span=Math.max(.01,Math.max(start,...times.map(endOf),...decisions.map(d=>d.end))-start);
  $("elapsed").textContent=times.length?"总跨度 "+seconds(span):"尚未开始";
  $("spanTime").textContent=$("timeline").hidden&&times.length?"总跨度 "+seconds(span):"";
  if($("timeline").hidden)return;
  document.querySelectorAll(".ticks span").forEach((tick,i)=>tick.textContent=times.length?seconds(span*i/4):"—");
  document.querySelectorAll(".time-row").forEach((row,i)=>{
    const t=data.tasks[i],track=row.querySelector(".track");
    const periods=t?activityPeriods(t,now):decisions;
    const total=t?null:decisions.reduce((n,d)=>n+Math.max(0,d.end-d.start),0);
    const value=row.querySelector(".time-duration");
    if(t)value.textContent=duration(t);
    else{
      const timed=total>0||decisions.some(d=>d.live);
      value.textContent=timed?seconds(total):"—";
      value.title=timed?"各次复核的活动用时合计":"只记录了决策时间，未记录耗时";
    }
    while(track.children.length>periods.length){
      if(track.lastChild===peekTarget)hidePeek();
      track.lastChild.remove();
    }
    periods.forEach((p,j)=>{
      const segment=track.children[j]||track.appendChild(el("span","bar"));
      segment._period=p;
      segment.className="bar"+(p.live?" active":p.error?" problem":"");
      const at=Math.max(0,(p.start-start)/span*100);
      const instant=p.decision&&!p.live&&p.start===p.end;
      if(instant)segment.classList.add("instant");
      segment.style.left=instant?"clamp(6px,"+at+"%,100% - 6px)":at+"%";
      segment.style.width=instant?"9px":Math.max(0,(p.end-p.start)/span*100)+"%";
    });
  });
  if(!peek.hidden&&$("timeline").contains(peekTarget))preview(peekTarget);
  effects.timelineLayout();
}
let activityOnly=false;
function fitActivityRows(){
  const box=$("timeline"),count=box.querySelectorAll(".time-row").length;
  box.style.setProperty("--row-fit",Math.max(34,Math.min(52,Math.floor((box.clientHeight-43)/Math.max(1,count))))+"px");
}
function setActivityOnly(on){
  if(on===activityOnly)return;
  if(on&&$("timeline").hidden)$("expand").click();
  hidePeek();closeMembers(false);hideBatchDetails();
  activityOnly=on;
  $("timeline").closest(".workspace").classList.toggle("activity-only",on);
  $("activityOnly").textContent=on?"返回协作图":"只看活动";
  $("activityOnly").setAttribute("aria-pressed",on);
  if(on)fitActivityRows();
  effects.layout();
}
$("activityOnly").onclick=()=>setActivityOnly(!activityOnly);
function setupTimeGrip(){
  const grip=$("timeGrip"),box=$("timeline"),area=box.closest(".workspace"),key="swarm.timelineHeight";
  const panel=box.parentElement;
  let dragSize=null,cap=0;
  const floor=84;
  const setSize=h=>panel.style.setProperty("--timeline-size",Math.round(Math.min(cap,Math.max(floor,h)))+"px");
  const save=()=>{
    try{localStorage.setItem(key,panel.style.getPropertyValue("--timeline-size"))}
    catch(error){console.warn("Cannot save timeline height",error.name)}
  };
  try{
    const stored=parseInt(localStorage.getItem(key),10);
    if(stored>=floor)panel.style.setProperty("--timeline-size",stored+"px");
  }catch(error){console.warn("Cannot restore timeline height",error.name)}
  function measure(){
    if(!area.clientHeight||box.hidden)return;
    const max=Math.max(112,area.clientHeight-area.querySelector(".heading").offsetHeight-$("opNotice").offsetHeight-
      $("graphTools").offsetHeight-area.querySelector(".section-head").offsetHeight-225);
    cap=Math.max(floor,area.clientHeight-area.querySelector(".section-head").offsetHeight-1);
    panel.style.setProperty("--timeline-room",max+"px");
    panel.style.setProperty("--timeline-max",cap+"px");
    box.style.setProperty("--timeline-limit",panel.style.getPropertyValue("--timeline-size")?"var(--timeline-max)":
      "min(clamp(190px,34vh,430px),"+Math.min(max,Math.max(148,max-123))+"px)");
    if(activityOnly)fitActivityRows();
    grip.setAttribute("aria-valuemin",floor);grip.setAttribute("aria-valuemax",cap);
    grip.setAttribute("aria-valuenow",box.clientHeight);
    grip.setAttribute("aria-valuetext",activityOnly?"只看活动":box.clientHeight+" 像素");
  }
  const obs=new ResizeObserver(measure);
  for(const node of [area,area.querySelector(".heading"),$("graphTools"),$("opNotice"),box])obs.observe(node);
  grip.onpointerdown=e=>{
    if(e.button||dragSize)return;
    e.preventDefault();measure();reading=true;
    dragSize={y:e.clientY,h:box.clientHeight,id:e.pointerId,prev:panel.style.getPropertyValue("--timeline-size")};
    grip.setPointerCapture(e.pointerId);grip.classList.add("resizing");
  };
  grip.onpointermove=e=>{
    if(dragSize?.id!==e.pointerId)return;
    const delta=dragSize.y-e.clientY,h=dragSize.h+delta;
    const full=h>=cap-(activityOnly?30:12);
    setActivityOnly(full);
    if(full)panel.style.setProperty("--timeline-size",dragSize.prev);
    else setSize(h);
    measure();
  };
  grip.onlostpointercapture=()=>{dragSize=null;grip.classList.remove("resizing");save()};
  grip.ondblclick=()=>{setActivityOnly(false);panel.style.removeProperty("--timeline-size");measure();save()};
  grip.onkeydown=e=>{
    const h={ArrowUp:box.clientHeight+42,ArrowDown:box.clientHeight-42,Home:floor,End:cap}[e.key];
    if(h===undefined)return;
    e.preventDefault();reading=true;
    if(e.key==="End"||e.key==="ArrowUp"&&h>cap){setActivityOnly(true);return}
    setActivityOnly(false);setSize(h);measure();save();
  };
}
setupTimeGrip();

let rawAnswer=false,filterFile="",view="overview",commandBusy=false,confirmation=null;
const tabs=["overview","events","diff","tests"];
const tools={recover:"恢复请求",send:"发送消息",receive:"收到消息",wait:"休眠待续",list_files:"查看文件列表",read_file:"阅读源码",search_code:"搜索代码",apply_patch:"修改代码",create_file:"新建文件",view_diff:"检查差异",run_tests:"运行 pytest",auto_tests:"自动复验",finish:"提交复验",invalid:"操作未识别"};
function renderEvents(box,t,round){
  if(data.team&&!round)renderSignals(box.appendChild(el("div","signal-host")),memberMail(t),4);
  const head=el("div","run-summary");
  for(const text of round?["本轮 "+(t.events?.length||0)+" 条记录"]:[t.rounds+" 轮交互","修复 "+(t.repairs||0)+" 次",t.tokens&&!data.team?"各轮末次上报 "+Number(t.tokens).toLocaleString()+" tokens":"",t.validation?.replayed?"干净副本复验通过":""]){
    if(text)head.append(el("span","",text));
  }
  box.append(head);
  const track=el("div","agent-track");box.append(track);
  if(!t.events?.length)track.append(el("p","verdict",round?"本轮暂无执行记录":detailText(t)));
  for(const step of (data.team?(t.events||[]).toReversed():t.events||[])){
    const line=el("div","agent-step"+(step.ok?"":" issue"));
    const time=shortTime(step.at??step.ended);
    const title=el("div","step-title");
    title.append(el("time","",time),el("strong","",tools[step.tool]||step.tool));
    if(step.total!==undefined)title.append(el("span",step.ok?"plus":"minus",step.passed+"/"+step.total+" 通过"));
    else if(!step.ok)title.append(el("span","minus","未执行"));
    line.append(title);
    const msg=step.message||(step.tool==="receive"?step:null);
    const mail=round&&msg?round.messages.find(m=>m.id===msg.id):msg;
    if(mail){
      const peer=mail.sender===t.id?mail.to:mail.sender;
      const label=mail.sender===t.id?"发给 "+peer:"来自 "+(peer==="astra"&&mail.decision?"Astra":peer==="astra"?"一休":peer);
      const peerView=peer==="astra"?el("span","",label):button("team-peer",label,()=>
        round?openRoundMember(round.index,peer,"events"):openTask(peer,"events",true));
      if(peer!=="astra")peerView.textContent=label;
      line.append(peerView,el("pre","team-text",mail.text));
      if(mail.tests)line.append(el("small","verdict","随附测试 "+mail.tests.passed+"/"+mail.tests.total+" · "+(mail.tests.replayed?"已复验":"本轮测试")+" · "+mail.tests.revision.slice(0,8)));
    }else if(step.summary)line.append(el("pre","team-text",step.summary));
    if(step.reused)line.append(el("span","verdict","复用同一版代码的测试结果"));
    if(step.subject)line.append(el("code","step-path",step.subject));
    if(step.error)line.append(el("p","minus",step.error));
    if(step.output||step.delta){
      const more=el("details","step-log");
      more.append(el("summary","",step.delta?"本轮差异":"测试输出"),el("pre","",step.output||step.delta));
      line.append(more);
    }
    track.append(line);
  }
  if(t.status==="running"&&!t.project)track.append(el("p","verdict",detailText(t)));
  if(t.error)track.append(el("p","minus","停止原因 · "+(t.error==="EmptyModelReply"?"模型空回复":t.error)));
}
function lineCounts(diff) {
  const lines=diff.split("\n").filter(s=>!s.startsWith("+++ b/")&&!s.startsWith("--- a/")&&s!=="--- /dev/null");
  return [lines.filter(s=>s.startsWith("+")).length,lines.filter(s=>s.startsWith("-")).length];
}
function stats(diff){
  const [adds,dels]=lineCounts(diff);
  const node=el("span","stats");
  node.append(el("span","plus","+"+adds),el("span","minus","−"+dels));
  return node;
}
function summary(t){
  if(t.phase==="sleeping")return "休眠中 · 等待新证据";
  if(t.phase==="submitted")return "已提交";
  if(t.project){
    if(t.phase==="paused")return "已保存进度";
    if(t.status==="uncertain"&&t.error==="EmptyModelReply")return "第 "+t.rounds+" 轮 · 模型空回复";
    if(t.status==="failed"||t.status==="uncertain")return stateNames[t.status]+" · "+(t.error||"请检查记录");
    if(t.phase==="baseline")return "原版测试中";
    if(t.phase==="replay")return "干净副本复验中";
    if(t.phase==="checking")return "自动复验中";
    if(t.phase==="testing")return "第 "+t.rounds+" 轮 · 正在跑 pytest";
    if(t.phase==="resuming")return "正在恢复进度";
    if(t.phase==="thinking")return "第 "+t.rounds+" 轮 · 等待模型回复";
    if(t.status==="running")return "第 "+t.rounds+" 轮 · "+(t.validation?.stale?"待测试":"开发中");
  }
  if(t.phase==="testing"&&t.status==="running")return "沙箱测试中";
  if(t.repair_pending)return "等待 Flash 修复";
  if(t.status==="running"&&t.repair_call)return "Flash 修复中 · "+t.auto_repairs+" / "+t.repair_limit;
  if(t.error==="InvalidPatch")return "补丁格式无效";
  if(t.status==="uncertain")return "结果未知";
  if(t.error==="SandboxError")return "沙箱执行失败";
  if(t.validation?.stale)return "修改后待测";
  if(t.validation)return t.validation.passed+"/"+t.validation.total+" 通过";
  return stateNames[t.status];
}
function renderControls(){
  const run=data;
  $("operations").hidden=!run.controls&&!run.closure;
  const pending=run.tasks.filter(t=>t.status==="pending");
  const running=run.tasks.filter(t=>t.status==="running");
  const failed=run.tasks.filter(t=>group(t)===2);
  const ready=pending.some(t=>t.needs.every(id=>run.tasks.find(p=>p.id===id)?.status==="done"));
  const paused=run.paused;
  issueLink();
  const waiting=paused&&run.active;
  const control=$("dispatch");
  const resume=paused||(!run.active&&ready&&run.tasks.some(t=>t.attempts>0));
  control.hidden=!run.controls||(!paused&&!pending.length&&!running.length)||(!paused&&!run.active&&!ready);
  control.disabled=commandBusy||waiting;
  control.dataset.action=resume?"resume":"pause";
  control.classList.toggle("primary",resume);
  control.textContent=waiting?"等待当前任务结束":resume?"继续派工":"暂停派工";
  $("runState").className=paused?"hold":run.active?"working":failed.length?"problem":pending.length?"waiting":"complete";
  $("runState").textContent=paused?"派工已暂停":run.active?"执行中":failed.length?"需处理":pending.length?"等待派工":"交付已齐";
  $("runHint").textContent=paused?(running.length?running.length+" 项继续执行，后续任务暂缓":pending.length+" 项等待中"):
    failed.length?failed.length+(run.active?" 项异常，本轮结束后可重试":" 项异常，打开任务可重试"):running.length?running.length+" 项执行中 · "+pending.length+" 项等待":
    pending.length?pending.length+" 项等待中":run.tasks.some(t=>t.validation)?"沙箱验证完成，等待一休审查":"全部任务已返回";
  $("runHint").hidden=!!failed.length||(!paused&&!running.length&&!pending.length&&!run.tasks.some(t=>t.validation));
  $("teamLog").hidden=!run.team;
  $("runHint").removeAttribute("title");
  if(run.team){
    const team=run.team;
    $("teamLog").replaceChildren(icon("discuss"),el("span","","全队 "+team.messages+" 条消息"));
    const state={sleeping:"团队休眠中",submitted:"待一休决策",ready:"等待派工",working:"协作中",budget:"活动时间已用完",blocked:"需处理"};
    if(!paused&&!run.active){
      $("runState").textContent=state[team.state]||"等待派工";
      if(team.state==="submitted"){
        $("runState").textContent=ownerLabel(run);
        $("runState").className="hold";
      }
    }
    if(!paused&&!run.active&&!team.ready.length)control.hidden=true;
    if(!paused&&!run.active&&team.ready.length){
      control.hidden=!run.controls;control.textContent="继续派工";control.dataset.action="resume";
    }
    if(team.auto_decide&&(team.decision||team.can_decide)){
      const action=team.decision?.action;
      if(!paused){
        $("runState").textContent=ownerLabel(run);
        $("runState").className=action==="complete"?"complete":action==="error"?"problem":run.active?"working":"hold";
        control.hidden=!run.controls||!(run.active||team.can_decide);
        control.dataset.action=run.active?"pause":"resume";
        control.classList.toggle("primary",!run.active);
        control.textContent=run.active?"暂停派工":action==="continue"?"继续派工":action==="error"||action==="reviewing"?"重试决策":team.lead==="astra"?"唤醒负责人":"唤醒一休";
      }
    }
    if(teamExpired(team)){
      control.hidden=true;
      if(team.state!=="submitted"){
        $("runState").className="hold";$("runState").textContent=state.budget;
      }
    }
    $("runHint").hidden=false;
    $("runHint").textContent=team.calls+" 次调用";
    showTeamTime(run);
    const lead=team.lead_lifetime;
    if(lead&&lead.state!=="active"){
      control.hidden=true;
      $("runState").className="hold";
      $("runState").textContent="Astra "+activityState[lead.state];
      $("runHint").textContent=run.active?"等待当前请求收尾":lead.state==="end"?"保留记录，未标为验收完成":"等待一休决定是否继续";
    }
  }
  if(run.closure){
    const terminated=run.closure.action==="terminate";
    $("runState").className=terminated?"":"complete";
    $("runState").textContent=terminated?"已终止":"已完成 · 主 Agent 已结束";
    $("runHint").hidden=false;
    $("runHint").textContent=date(run.closure.ended)+" 结束";
    $("runHint").title=run.closure.reason;
    control.hidden=true;
  }
  renderTaskList();
  renderEvidence();
}
function showTeamTime(run){
  if(run.closure||run.team?.lead_lifetime&&run.team.lead_lifetime.state!=="active")return;
  const team=run.team;
  if(!Number.isFinite(team.seconds))return;
  const time=run.active?"剩余 "+seconds(team.remaining_seconds):"用时 "+seconds(team.elapsed_seconds);
  const count=team.auto_decide?"成员 "+team.calls+" 次 · "+team.decision_count+" 次决策":team.calls+" 次调用";
  $("runHint").textContent=count+" · "+time+" / "+seconds(team.lead_lifetime?.seconds??team.seconds);
  $("runHint").title="团队累计活动时间，并行只计一次。休眠和暂停派工后的空闲时间不计入。";
}
// The run's wall span, the checkpoint's active budget and the last tool
// record are intentionally independent. A quiet tool log is not a timeout.
let serverOffset=0,railPreference=null,issueOnly=false;
const clockNow=()=>Date.now()/1000+serverOffset;
function brief(n){
  n=Math.max(0,Math.floor(n));
  if(n<60)return n+" 秒";
  if(n<3600)return Math.floor(n/60)+" 分 "+n%60+" 秒";
  return Math.floor(n/3600)+" 小时 "+Math.floor(n/60)%60+" 分";
}
function budget(t){
  const limit=t.project?.seconds;
  if(!limit)return "";
  if(!Number.isFinite(t.elapsed))return "活动预算 "+seconds(limit);
  const active=t.status==="running"&&t.phase!=="paused"&&Number.isFinite(t.elapsed_at);
  const spent=t.elapsed+(active?Math.max(0,clockNow()-t.elapsed_at):0);
  const left=Math.max(0,Math.min(limit-spent,data?.team?.remaining_seconds??Infinity));
  if(t.ended||t.status==="done"||group(t)===2)return "活动用时 "+brief(spent)+" / "+seconds(limit);
  return (active?"预计剩余 ":"剩余 ")+brief(left)+" / "+seconds(limit);
}
function recency(t){
  const at=t.events?.at(-1)?.at;
  if(!Number.isFinite(at))return "尚无工具记录";
  if(t.status!=="running")return "上次记录 "+date(at);
  const ago=Math.max(0,clockNow()-at);
  return "最近记录 "+(ago<60?Math.floor(ago)+" 秒":seconds(ago).replace(/分\d+秒$/,"分"))+"前";
}
function clockText(field,t){
  const node=el("span","clock-text",field==="budget"?budget(t):recency(t));
  node.dataset.clock=field;node.dataset.for=t.id;
  return node;
}
function tickClocks(){
  for(const node of document.querySelectorAll("[data-clock]")){
    const t=taskById(node.dataset.for);
    if(t)node.textContent=node.dataset.clock==="budget"?budget(t):recency(t);
  }
}
function suiteSummary(v,compact=false){
  if(!v.fixed||v.stale)return "";
  if(!v.files?.length)return "原版 "+v.passed+"/"+v.total;
  const count=part=>part.passed+"/"+part.total;
  const text=(compact?"验收 ":"固定验收 ")+count(v.fixed);
  return text+(v.added?.total?(compact?" · 新增 ":" · 新增测试 ")+count(v.added):"");
}
function testSummary(v){
  if(v.stale)return "上次测试 "+v.passed+" / "+v.total+" · 当前改动未验证";
  return suiteSummary(v)||"测试通过 "+v.passed+" / "+v.total;
}
function monitor(t){
  const box=$("monitor");box.replaceChildren();
  box.hidden=!t?.project;
  if(box.hidden)return;
  const last=t.events?.at(-1),v=t.validation;
  const tool=last?(tools[last.tool]||last.tool):"";
  const head=el("div","activity-line");
  head.append(el("span","clip",tool?"上一步 · "+tool:"执行记录"),clockText("recent",t));
  box.append(head);
  if(v?.total||v?.fixed)box.append(el("div","test-note",testSummary(v)));
  box.append(clockText("budget",t));
}
function railVisible(){
  return !$("changes").hidden&&(railPreference??wide.matches)&&!$("detail").open;
}
let reviewMemory=null,listTab="tasksTab";
function selectPanel(tab){
  if($(tab).disabled||$(tab).getAttribute("aria-selected")==="true")return;
  if(tab==="reviewTab"){
    const saved=reviewMemory;
    openTask(saved?.id||priority()?.id||data.tasks[0]?.id||outputId,saved?.view,true);
    if(saved&&focusedId===saved.id){
      body.querySelectorAll("details").forEach((d,i)=>d.open=!!saved.folds[i]);
      body.scrollTop=saved.y;
    }
  }else{
    listTab=tab;
    if(!wide.matches)railPreference=true;
    if(drawer.open){
      reviewMemory={id:focusedId,view,y:body.scrollTop,folds:Array.from(body.querySelectorAll("details"),d=>d.open)};
      closeTask(false);
      requestAnimationFrame(()=>{if(!memberWindow&&!drawer.open)keepTaskVisible(reviewMemory?.id)});
    }else syncRail();
  }
  $(tab).focus({preventScroll:true});
}
const panelTabs=Array.from($("panelTabs").children);
for(const tab of panelTabs)tab.onclick=()=>selectPanel(tab.id);
$("panelTabs").onkeydown=e=>{
  if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;
  e.preventDefault();
  const tabs=panelTabs.filter(tab=>!tab.disabled),i=tabs.indexOf(e.target);
  const next=e.key==="Home"?0:e.key==="End"?tabs.length-1:(i+(e.key==="ArrowLeft"?-1:1)+tabs.length)%tabs.length;
  selectPanel(tabs[next].id);
};
function syncRail(){
  const show=railVisible(),review=$("detail").open;
  if($(listTab).disabled)listTab="tasksTab";
  $("taskList").hidden=!show||listTab!=="tasksTab";
  $("rail").hidden=!show||listTab!=="changesTab";
  $("dock").hidden=!(show||review);
  $("changes").setAttribute("aria-expanded",show||review);
  $("dockLabel").textContent=listTab==="tasksTab"?"任务概览":"变更与测试";
  for(const tab of panelTabs){
    const selected=tab.id===(review?"reviewTab":listTab);
    tab.setAttribute("aria-selected",selected);
    tab.tabIndex=selected?0:-1;
  }
  $("railClose").hidden=review;
  $("widen").hidden=$("close").hidden=!review;
}

$("changes").onclick=()=>{
  if(drawer.open){selectPanel(listTab);return}
  railPreference=!railVisible();
  syncRail();
  if(railVisible())$("railClose").focus({preventScroll:true});
};
$("railClose").onclick=()=>{railPreference=false;syncRail();$("changes").focus({preventScroll:true})};
$("issuesOnly").onclick=()=>{issueOnly=!issueOnly;renderEvidence()};
// Older deliveries predate the two-line summary. Only use a complete,
// explicitly labelled conclusion, never an arbitrary prefix of a reply.
function overviewBrief(t){
  if(t.status==="done"&&t.brief)return t.brief;
  const first=t.task.trim().split(/[。！？；\n]/,1)[0];
  const work=first&&first.length<=32?first:
    t.sandbox?.file?"修复 "+t.sandbox.file:nameOf(t);
  if(t.status!=="done"){
    const waiting=t.needs.filter(id=>taskById(id)?.status!=="done");
    return {work,finding:t.status==="pending"&&waiting.length?"等待 "+waiting.join("、"):summary(t)};
  }
  const conclusion=t.answer?.match(/^[ \t*#]*(?:最终结论|结论|验收意见|复核结果)[：:][ \t*]*([^\n]+)/m)?.[1].trim();
  if(conclusion&&conclusion.length<=65)return {work,finding:conclusion};
  if(t.validation)return {work,finding:testSummary(t.validation)};
  return {work,finding:"未单列结论，查看完整交付"};
}
$("batchGoal").onclick=()=>openTask(outputId,"overview",true);
$("batchVerdict").onclick=()=>openTask(outputId,"decision:"+priorRounds(data).length,true);
const activityState={active:"",sleep:"已休眠",expired:"活动时限已到",end:"已结束"};
function renderUsage(){
  const panel=$("agentUsage"),rows=$("usageRows"),sessions=data.sessions||{};
  const entries=Object.entries(sessions),team=data.team;
  panel.hidden=!entries.length;
  if(panel.hidden)return;
  const n=value=>value.toLocaleString("zh-CN");
  const sum=key=>entries.reduce((total,[,s])=>total+s.usage[key],0);
  const ratio=(cached,input)=>input?(100*cached/input).toFixed(1)+"%":"—";
  const metered=entries.reduce((count,[,s])=>count+s.metered,0);
  const turns=entries.reduce((count,[,s])=>count+s.turns,0);
  panel.querySelector("b").textContent=metered?
    (metered<turns?"已记录 ":"")+n(sum("totalTokens"))+" tokens · 缓存 "+ratio(sum("cachedInputTokens"),sum("inputTokens")):"用量未上报";
  if(!panel.open)return;
  const fragment=document.createDocumentFragment();
  fragment.append(el("p","",metered+" / "+turns+" 次有记录 · 缓存命中按缓存输入占总输入计算"));
  for(const [id,s] of entries.sort((a,b)=>b[1].usage.totalTokens-a[1].usage.totalTokens)){
    const owner=id==="@astra",name=owner?(team?.lead?"Astra":"Astra 离线决策"):id.replace(/@repair$/," · 修复");
    const life=owner?team?.lead_lifetime:team?.member_lifetimes?.[id];
    const item=el("div","usage-row"),head=el("div"),u=s.usage;
    head.append(el("strong","",name),el("span","",s.metered?n(u.totalTokens)+" tokens":"未上报"));
    item.append(head);
    if(s.metered)item.append(el("p","","输入 "+n(u.inputTokens)+" · 输出 "+n(u.outputTokens)),
      el("p","","缓存 "+n(u.cachedInputTokens)+"（"+ratio(u.cachedInputTokens,u.inputTokens)+"） · 未缓存 "+n(u.inputTokens-u.cachedInputTokens)));
    item.append(el("small","",[s.model,"恢复 "+s.resumes+" 次","增量 "+s.incremental+" 次","压缩 "+s.compactions+" 次"].join(" · ")));
    if(life&&(life.seconds||activityState[life.state]))item.append(el("p","",[activityState[life.state],life.seconds?"活动 "+seconds(life.used??team.elapsed_seconds)+" / "+seconds(life.seconds):""].filter(Boolean).join(" · ")));
    fragment.append(item);
  }
  rows.replaceChildren(fragment);
}
$("agentUsage").ontoggle=()=>{if(data&&$("agentUsage").open)renderUsage()};
function renderBatchBrief(){
  const goal=$("batchGoal"),entry=$("batchVerdict");
  const text=data.team?.goal;
  goal.hidden=!text;
  if(text)goal.querySelector("strong").textContent=text.split(/(?<=[。！？])|\n/,1)[0];
  const decision=data.closure||data.team?.decision;
  entry.hidden=!data.team||!decision;
  if(entry.hidden)return;
  const state=ownerLabel(data),checks=decision.combined_tests;
  entry.dataset.action=decision.action;
  entry.querySelector(".verdict-title").textContent=decisionName(data)+" · "+state;
  entry.querySelector(".verdict-check").textContent=checks?.total?"组合复验 "+checks.passed+"/"+checks.total:"";
  const reason=entry.querySelector(".verdict-text");
  reason.hidden=!decision.reason;
  reason.textContent=decision.reason?.split(/(?<=[。！？])|\n/,1)[0]||"";
  entry.setAttribute("aria-label","查看本轮"+decisionName(data)+"，"+state);
}
function filterBriefs(){
  const query=$("briefQuery").value.trim().toLocaleLowerCase();
  const rows=$("briefRows").children;
  let count=0;
  for(const row of rows){
    row.hidden=!!query&&!row._keywords.includes(query);
    if(!row.hidden)count++;
  }
  const label=(query?count+" / ":"")+rows.length+" 项";
  if($("briefCount").textContent!==label)$("briefCount").textContent=label;
  $("briefEmpty").hidden=count>0||!query;
}
$("briefQuery").oninput=()=>{
  filterBriefs();
  $("taskList").scrollTop=0;
};
// Keep the query and scroll position through polling and trips to the inspector.
function renderTaskList(){
  const box=$("taskList"),items=$("briefRows");
  if(box.dataset.run!==data.id){
    box.dataset.run=data.id;
    items.replaceChildren();
    $("agentUsage").open=false;
    $("briefQuery").value="";
    box.scrollTop=0;
  }
  renderBatchBrief();
  renderUsage();
  $("briefFilter").hidden=data.tasks.length<8&&!$("briefQuery").value;
  const rows=new Map(Array.from(box.querySelectorAll(".task-brief"),row=>[row.dataset.id,row]));
  const tasks=data.tasks.toSorted((a,b)=>statusOrder(a)-statusOrder(b));
  for(const t of tasks){
    let row=rows.get(t.id);
    if(!row){
      row=button("task-brief","查看 "+t.id+" 的任务与进展",()=>openTask(t.id,"overview",true));
      row.dataset.id=t.id;
      const identity=el("span","brief-identity");
      identity.append(el("span","brief-by",t.id),el("span","rail-state"));
      row.append(face(indexOf(t.id),27),el("strong","brief-goal"),identity,el("span","brief-progress"));
      items.append(row);
    }
    rows.delete(t.id);
    row.dataset.status=t.status;
    const {work,finding}=overviewBrief(t);
    row.querySelector(".brief-goal").textContent=work;
    row.querySelector(".brief-progress").textContent=finding;
    const state=row.querySelector(".rail-state");
    const hold=activityState[data.team?.member_lifetimes?.[t.id]?.state];
    state.textContent=hold||((t.status==="done"||finding===bucket(t))?"":bucket(t));
    row._keywords=[t.id,nameOf(t),work,finding,bucket(t)].join(" ").toLocaleLowerCase();
    row.setAttribute("aria-label",t.id+" · "+work+"。"+finding+"，查看详情");
  }
  for(const row of rows.values())row.remove();
  filterBriefs();
}
function renderEvidence(){
  const box=$("evidence"),top=box.scrollTop;
  const tasks=data.tasks.filter(t=>t.sandbox||t.project);
  const issues=tasks.filter(t=>group(t)===2);
  const active=document.activeElement;
  const keep=box.contains(active)?[active.dataset.task,active.dataset.view]:null;
  $("changes").hidden=!data.tasks.length;
  $("changesTab").disabled=!tasks.length;
  $("changesTab").title=tasks.length?"":"本批次没有代码变更或测试";
  $("changeCount").textContent=tasks.length;
  $("issuesOnly").hidden=!issues.length;
  if(!issues.length)issueOnly=false;
  $("issuesOnly").setAttribute("aria-pressed",issueOnly);
  $("issuesOnly").textContent=issueOnly?"显示全部":"异常 "+issues.length;
  syncRail();
  if(!tasks.length){box.replaceChildren();return}
  const nodes=[];
  const rank=t=>group(t)===2?0:t.status==="running"?1:t.status==="pending"?2:3;
  const visible=issueOnly?issues:tasks;
  // Keep scroll and keyboard order stable as statuses change within a run.
  const previous=Array.from(box.children,n=>n.dataset.id);
  if((previous.length&&top>0)||keep)visible.sort((a,b)=>previous.indexOf(a.id)-previous.indexOf(b.id));
  else visible.sort((a,b)=>rank(a)-rank(b));
  for(const t of visible){
    const v=t.validation,strip=el("section","evidence-row");
    strip.dataset.id=t.id;strip.dataset.status=t.status;
    function action(key,label){
      const b=button("rail-"+key,"查看 "+t.id+" "+label,()=>openTask(t.id,key));
      b.dataset.task=t.id;b.dataset.view=key;
      return b;
    }
    const label=action("overview","任务详情");
    const name=t.sandbox?.file||t.id;
    const filename=el("b","clip",name);
    label.append(face(indexOf(t.id),24),filename);
    const result=el("span","rail-state",group(t)===2?(t.status==="uncertain"?(t.error==="EmptyModelReply"?"回复中断":"结果未知"):t.error==="InvalidPatch"?"格式异常":t.error==="TestsFailed"?"未通过":"失败"):t.status==="done"?"通过":bucket(t));
    label.append(result);strip.append(label);
    if(t.project&&t.status!=="done"){
      const line=action("events","执行记录");
      line.append(el("span","clip",summary(t)),clockText("recent",t));
      strip.append(line);
      if(t.project.seconds)strip.append(clockText("budget",t));
    }else if(t.status==="running"||!v){
      strip.append(el("span","check-hint",summary(t)));
    }
    if(v){
      const links=el("div","rail-links");
      const diff=action("diff","代码差异");
      diff.append(stats(v.diff),el("span","link",v.files?v.files.length+" 文件":"差异"));
      const tests=action("tests","测试结果");
      if(v.fixed&&!v.stale&&v.files?.length){
        for(const [label,part] of [["验收",v.fixed],["新增",v.added]]){
          if(!part?.total)continue;
          tests.append(el("span",part.missing?"old-result":part.passed===part.total?"plus":"minus",
            label+" "+part.passed+"/"+part.total));
        }
        if(v.error&&!tests.querySelector(".minus"))tests.append(el("span","minus","未完成"));
      }else{
        const count=(v.stale||v.fixed||v.baseline==null?"":v.baseline+"/"+(v.baseline_total??v.total)+" → ")+v.passed+"/"+v.total;
        tests.append(el("span",v.stale?"old-result":v.passed===v.total&&!v.error&&v.total>0?"plus":"minus",count),
          el("span","link",v.stale?"上次测试":v.fixed?"原版":"测试"));
      }
      links.append(diff,tests);strip.append(links);
    }
    nodes.push(strip);
  }
  box.replaceChildren(...nodes);box.scrollTop=top;
  if(keep)Array.from(box.querySelectorAll("button")).find(n=>n.dataset.task===keep[0]&&n.dataset.view===keep[1])?.focus({preventScroll:true});
}
function showNewRuns(){
  const count=runs.findIndex(r=>r.id===selected);
  const show=following&&drawer.open&&count>0;
  $("newRun").hidden=!show;
  $("newRun").textContent=count+" 条新运行 ↗";
  $("follow").hidden=show;
}
$("newRun").onclick=()=>{closeTask(false);followLocation()};
function retryScope(t){
  const direct=data.tasks.filter(other=>other.status==="pending"&&other.needs.includes(t.id));
  const ready=direct.filter(other=>other.needs.every(id=>id===t.id||taskById(id)?.status==="done"));
  const remaining=(t.repair_limit||0)-(t.auto_repairs||0);
  const note=remaining>0?" 测试失败后最多还会调用 Flash 修复 "+remaining+" 次。":"";
  if(!direct.length)return note;
  return note+" 成功后可直接解锁 "+ready.length+" 项"+(direct.length>ready.length?"，另有 "+(direct.length-ready.length)+" 项仍需等待其他上游":"")+"。";
}


function renderDiff(box,v){
  const header=el("div","file-head");
  header.append(el("b","",v.files?v.files.length+" 个文件":v.file),stats(v.diff));
  if(v.diff){
    const download=button("link","下载补丁",()=>{
      const url=URL.createObjectURL(new Blob([v.diff],{type:"text/plain;charset=utf-8"}));
      const anchor=el("a");anchor.href=url;anchor.download=(v.file||"project")+".diff";anchor.click();
      setTimeout(()=>URL.revokeObjectURL(url),2000);
    });
    download.textContent="下载补丁";header.append(download);
  }
  box.append(header);
  if(!v.diff){box.append(el("p","verdict","候选文件与原始文件相同。"));return}
  const code=el("div","code-lines");
  let part=code;
  const files=[];
  let a=0,b=0;
  for(const line of v.diff.replace(/\n$/,"").split("\n")){
    if(line.startsWith("--- a/")||line==="--- /dev/null")continue;
    if(line.startsWith("+++ b/")){
      if(v.files){
        part=el("section","patch-part");
        const name=line.slice(6);
        part.append(el("div","file-marker",name));files.push({name,part});code.append(part);
      }
      continue;
    }
    const hunk=/^@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(line);
    if(hunk){a=Number(hunk[1]);b=Number(hunk[2]);part.append(el("div","hunk",line));continue}
    const add=line[0]==="+",del=line[0]==="-";
    const row=el("div","diff-line "+(add?"diff-add":del?"diff-del":""));
    row.append(el("span","",add?"":a++),el("span","",del?"":b++),el("code","",line));
    part.append(row);
  }
  if(files.length>1){
    const pick=el("select","file-pick");pick.setAttribute("aria-label","筛选改动文件");
    pick.add(new Option("全部改动文件",""));
    files.forEach(({name},i)=>pick.add(new Option(name.split("/").at(-1)+"  ·  "+name,String(i))));
    pick.value=files.some(f=>f.name===filterFile)?String(files.findIndex(f=>f.name===filterFile)):"";
    const apply=()=>{
      filterFile=pick.value===""?"":files[Number(pick.value)].name;
      files.forEach(({name,part})=>part.hidden=!!filterFile&&name!==filterFile);
    };
    pick.onchange=apply;apply();box.append(pick);
  }
  box.append(code);
}
function renderTests(box,v,spec,status){
  const header=el("div","test-head");
  if(v.fixed&&!v.stale&&v.files?.length){
    for(const [label,part] of [["固定验收",v.fixed],["新增测试",v.added]]){
      if(!part?.total)continue;
      header.append(el("strong",part.missing?"old-result":part.passed===part.total?"plus":"minus",
        label+" "+part.passed+"/"+part.total));
    }
  }else{
    header.append(el("b","",v.baseline===null?"原版未完成":"原版 "+v.baseline+"/"+(v.baseline_total??v.total)),
      el("strong",v.stale?"old-result":v.passed===v.total&&!v.error&&v.total>0?"plus":"minus",(v.stale?"上次结果 ":v.files&&!v.files.length?"当前基线 ":"修改后 ")+v.passed+"/"+v.total+" 通过"));
  }
  const source=v.auto==="interrupt"?"中断后自动复验":v.auto==="stable"?"代码稳定后自动复验":"独立副本";
  box.append(header,el("p","verdict",v.runtime+(v.seconds?" · "+seconds(v.seconds):"")+" · "+source));
  if(!v.stale&&v.fixed?.missing)box.append(el("p","minus",v.fixed.missing+" 个固定用例未运行"));
  if(v.replayed)box.append(el("p","plus","干净副本复验通过"));
  if(v.stale)box.append(el("p","verdict",v.check_error?"自动复验未完成 · "+v.check_error+"，以下是旧结果。":
    ["uncertain","failed"].includes(status)?"任务已中断，当前改动未验证。以下是旧结果。":"代码已更新，等待新一轮测试。"));
  if(v.output){
    const logs=el("details","step-log");
    logs.append(el("summary","","pytest 输出"),el("pre","",v.output));box.append(logs);
  }
  if(v.error)box.append(el("pre","test-error",v.error));
  const ordered=(v.tests||[]).map((item,i)=>({item,i})).sort((a,b)=>Number(a.item.ok)-Number(b.item.ok));
  for(const {item,i} of ordered){
    const row=el("details","test-row"),label=el("summary");
    row.open=!item.ok&&box.querySelectorAll("details[open]").length<3;
    const [testFile,...testParts]=item.name.split("::");
    const shortName=v.files&&testParts.length>0&&testFile.includes("/");
    const name=shortName?testParts.join("::"):item.name;
    const heading=el("b","",(item.suite==="added"?"新增 · ":"")+name);
    heading.title=item.name;
    label.append(heading,el("span",item.ok?"plus":"minus",item.ok?"通过":"失败"));
    row.append(label);
    const vals=v.files?[["基线",item.before||"未收集"],["本次",item.actual]]:[["输入",JSON.stringify(spec.cases[i].args)],["预期",item.expected],["原版",item.before],["修改后",item.actual]];
    for(const [key,val] of vals){
      const pair=el("div","case-value");pair.append(el("span","",key),el("code","",val));row.append(pair);
    }
    if(shortName){
      const path=el("div","case-value");
      const fullName=el("code","case-path",item.name);
      fullName.tabIndex=0;
      fullName.title=item.name;
      path.append(el("span","","完整路径"),fullName);
      row.append(path);
    }
    box.append(row);
  }
}
const teamExpired=team=>team?.state==="budget"||team?.remaining_seconds<=0;
function taskTools(t){
  const member=memberView();
  $("tab-overview").textContent=member?"本轮概览":"任务详情";
  if(member){
    $("taskTools").hidden=$("taskTools").querySelector(".detail-tabs").hidden=false;
    $("retry").hidden=true;
    $("tab-events").textContent="消息与记录";
    for(const key of tabs){
      const tab=$("tab-"+key);
      tab.hidden=key!=="overview"&&key!=="events";
      tab.setAttribute("aria-pressed",member.tab===key);
    }
    return;
  }
  const leadHandlesFailure=data.team?.lead==="astra"&&t.status==="failed";
  const retryable=data.controls&&!leadHandlesFailure&&!teamExpired(data.team)&&["failed","uncertain"].includes(t.status);
  const hasEvents=!!(t.project||data.team);
  $("tab-events").textContent=data.team?"消息与记录":"执行记录";
  $("taskTools").hidden=!retryable&&!t.validation&&!hasEvents;
  $("taskTools").querySelector(".detail-tabs").hidden=!t.validation&&!hasEvents;
  $("retry").hidden=!retryable;
  $("retry").disabled=commandBusy||data.active||data.paused;
  $("retry").textContent=data.active?"本轮结束后可重试":data.paused?"继续派工后可重试":"重试任务";
  if(!t.validation&&view!=="events")view="overview";
  for(const key of tabs){
    const tab=$("tab-"+key);tab.hidden=key==="events"?!hasEvents:key==="overview"?false:!t.validation;tab.setAttribute("aria-pressed",view===key);
  }
  if(confirmation&&(!retryable||confirmation.run!==data.id||confirmation.task!==t.id||confirmation.ack!==(t.status==="uncertain")||t.attempts!==confirmation.attempts||data.active||data.paused))cancelRetry();
}
function cancelRetry(){
  confirmation=null;$("retryPrompt").hidden=true;
}
function message(node,text){
  const field=$(node);
  clearTimeout(field.dismiss);
  field.textContent=text;field.hidden=!text;
  if(text.startsWith("已"))field.dismiss=setTimeout(()=>{field.hidden=true},4500);
}
async function operate(action,payload={}){
  if(commandBusy||!data||selected!==data.id)return;
  if(!$("notice").hidden){message(action==="retry"?"taskNotice":"opNotice","连接恢复后再操作，请先核对任务状态。");return}
  const id=data.id,where=action==="retry"?"taskNotice":"opNotice";
  commandBusy=true;
  for(const key of ["dispatch","retry","confirmRetry"])$(key).disabled=true;
  message(where,"正在提交操作…");
  try{
    const response=await fetch("/api/run/"+id+"/"+action,{method:"POST",headers:{"Content-Type":"application/json","X-Tal-Swarm":"2"},
      body:JSON.stringify(payload),signal:AbortSignal.timeout(15000)});
    const result=await response.json();
    if(!response.ok)throw new Error(result.error||"操作失败，请核对最新进度");
    if(id===data?.id&&(action!=="retry"||payload.task===focusedId))message(where,action==="pause"?"已暂停后续派工，正在执行的任务会继续。":action==="resume"?"已继续派工。":"已提交重试，请查看当前进度。");
  }catch(err){
    if(id===data?.id&&(action!=="retry"||payload.task===focusedId))message(where,err.name==="Error"?err.message:"未能确认操作结果，请先查看最新进度。");
  }finally{
    commandBusy=false;
    $("confirmRetry").disabled=false;
    cancelRetry();
    signature="";
    await refresh();
  }
}
$("dispatch").onclick=()=>operate($("dispatch").dataset.action);
$("retry").onclick=()=>{
  const t=data.tasks.find(x=>x.id===focusedId);
  if(!t)return;
  confirmation={run:data.id,task:t.id,attempts:t.attempts,ack:t.status==="uncertain"};
  $("retryText").textContent=(confirmation.ack?"上次结果未知，原请求可能已扣费。":"")+
    "重试 "+t.id+" 会重新调用 TAL，可能产生费用。成功后继续派发待处理的任务，已成功的任务会保留。"+retryScope(t);
  $("retryPrompt").hidden=false;$("cancelRetry").focus();
};
$("cancelRetry").onclick=()=>{cancelRetry();$("retry").focus()};
$("confirmRetry").onclick=()=>{if(!confirmation||data?.id!==confirmation.run||confirmation.task!==focusedId)return;
  const {task,attempts,ack}=confirmation;
  const row=taskById(task);
  if(row?.attempts!==attempts||row.status!==(ack?"uncertain":"failed")||data.paused||data.active)return cancelRetry();
  operate("retry",{task,attempts,ack})};
for(const key of tabs)$("tab-"+key).onclick=()=>{
  const member=memberView();
  view=member?"member:"+member.index+":"+key:key;
  drawDetail();body.scrollTop=0;
};

function detailText(t){
  if(t.phase==="sleeping")return t.events?.at(-1)?.summary||"等待同事或一休发来新证据。";
  if(t.repair_pending)return "上次测试未全部通过，等待 Flash 根据失败用例修复。";
  if(t.project&&t.status==="running")return summary(t)+" · "+(t.events?.length?"上一步 "+(tools[t.events.at(-1).tool]||t.events.at(-1).tool):"准备独立副本");
  if(t.phase==="paused")return "已保存副本和执行记录，继续后从当前进度恢复。";
  if(t.status==="failed"&&t.sandbox)return t.validation?"沙箱验证失败 · "+summary(t):summary(t);
  if(t.phase==="testing")return "已收到候选补丁，正在独立副本中测试。";
  if(t.status==="failed")return "请求失败 · "+(t.error||"请核对运行记录");
  if(t.status==="uncertain"&&t.validation?.auto)return "模型回复未确认。已在独立副本里复验，尚未交付。";
  if(t.status==="uncertain")return "结果未知，核对原请求后再决定是否重发。";
  if(t.status==="running")return "正在请求 TAL，等待模型返回完整回复。";
  const waiting=t.needs.filter(id=>data.tasks.find(a=>a.id===id)?.status!=="done");
  return waiting.length?"等待 "+waiting.join("、"):"等待调度";
}
function drawCards(){
  const container=$("cards"),focus=document.activeElement?.dataset?.card;
  container.replaceChildren();container.className=rows?"rows":"lanes";
  const lanes=rows?[]:columns.map(([label,color],index)=>{
    const count=data.tasks.filter(t=>group(t)===index).length;
    if(!count)return null;
    const lane=el("section","lane"),head=el("h3");
    lane.style.setProperty("--tone",color);
    head.append(el("span","dot"),document.createTextNode(label),el("span","",count));
    lane.append(head);container.append(lane);
    return lane;
  });
  data.tasks.forEach((t,i)=>{
    const {work,finding}=overviewBrief(t);
    const card=button("card",nameOf(t)+" "+t.id+" "+stateNames[t.status]+" · "+work+" · "+finding,()=>openTask(t.id));
    card.dataset.card=t.id;card.style.setProperty("--accent",hue(i));
    card.style.setProperty("--tone",columns[group(t)][1]);
    const top=el("span","row-head"),body=el("span","row-info"),foot=el("span","row-foot");
    const who=el("strong","clip",t.id);
    who.title=t.id;
    top.append(face(i,26),who,el("span","clip",nameOf(t)));
    if(rows){
      const state=el("span","state-label");
      state.append(el("span","dot"),document.createTextNode(stateNames[t.status]));card.append(state);
    }
    body.append(el("strong","",work),el("span","",finding));
    const v=t.validation,last=el("span","",duration(t));
    last.dataset.duration=t.id;
    if(t.status==="done"&&v&&!v.stale&&v.total){
      const tests=testSummary(v);
      if(finding!==tests)foot.append(el("span","card-result clip "+(v.passed===v.total?"plus":"minus"),tests));
    }
    if(!foot.children.length)foot.append(el("span","clip",models[t.model]||t.model));
    foot.append(last);
    card.append(top,body,foot);(rows?container:lanes[group(t)]).append(card);
    if(t.id===focus)card.focus({preventScroll:true});
  });
}

// Local previews use the node's own batch. IDs often repeat in neighbouring runs.
const peek=$("peek");
let peekTimer=0,peekTarget=null,peekX=null;
function hidePeek(){
  clearTimeout(peekTimer);peek.hidden=true;
  peek.classList.remove("time-peek");peekX=null;
  peekTarget?.removeAttribute("aria-describedby");peekTarget=null;
}
function excerpt(value,len){
  const s=String(value||"").replace(/[\x60*#]+/g,"").replace(/\s+/g," ").trim();
  return s.length>len?s.slice(0,len)+"…":s;
}
function activityAt(node){
  const p=node._period;
  if(!p?.steps)return null;
  const box=node.getBoundingClientRect();
  const at=p.start+(p.end-p.start)*Math.max(0,Math.min(1,(peekX-box.left)/box.width));
  return p.steps.find(s=>s.ended>=at)||p.steps.at(-1);
}
function shortTime(at){return new Date(at*1000).toLocaleTimeString("zh-CN",{hour12:false})}
function actionText(step){
  if(!step)return "";
  const title=tools[step.tool]||step.tool;
  const detail=step.error||step.subject||(step.message?"":step.summary);
  return [title,detail,step.total!==undefined?step.passed+"/"+step.total+" 通过":""].filter(Boolean).join(" · ");
}
function appendMail(m,parent=peek){
  const line=el("p","peek-mail");
  line.append(el("strong","","发给 "+(m.to==="astra"?"一休":m.to)),document.createTextNode(excerpt(m.text,112)));
  parent.append(line);
}
function timePreview(node,row){
  const p=node._period,t=taskById(row.dataset.time);
  const step=activityAt(node),d=p?.decision||(!t&&data.team?.decisions?.at(-1));
  node._previewStep=step;
  const head=el("div","peek-head");
  const range=step||p;
  const when=p?.decision&&!p.live&&p.start===p.end?shortTime(p.start):
    range?shortTime(range.started??range.start)+" – "+(p.live?"现在":shortTime(range.ended??range.end)):t?duration(t):"";
  head.append(face(t?indexOf(t.id):-1,24),el("b","clip",t?.id||"一休决策"),el("span","",when));
  peek.classList.add("time-peek");peek.style.setProperty("--accent",row.style.getPropertyValue("--accent"));
  peek.replaceChildren(head);
  if(d){
    peek.append(el("p","peek-step",excerpt(d.reason||(p?.live?"正在审查交付":"本轮决策"),150)));
  }else if(t){
    const events=t.events||[],last=events.findLast(e=>e.tool!=="receive");
    const sent=(p?.steps||events).filter(e=>e.message?.sender===t.id);
    if(step){
      peek.append(el("p","peek-step",excerpt(actionText(step),104)));
      if(step.message?.sender===t.id)appendMail(step.message);
      const n=p.steps.length;
      peek.append(el("small","",[step.round?"第 "+step.round+" 次交互":"",n>1?"本段 "+(p.steps.indexOf(step)+1)+" / "+n+" 步":"",sent.length?"本段发出 "+sent.length+" 条":""].filter(Boolean).join(" · ")));
    }else if(p?.live&&t.turn_started&&data.team){
      peek.append(el("p","peek-step",summary(t)),el("small","",excerpt(t.task,68)));
    }else{
      peek.append(el("p","peek-goal",excerpt(t.task,86)));
      const result=t.answer&&!t.sandbox?t.answer:actionText(last)||summary(t);
      if(result&&(!last?.message||t.answer&&!t.sandbox))peek.append(el("p","peek-step",excerpt(result,100)));
      if(sent.length)appendMail(sent.at(-1).message);
      peek.append(el("small","",[sent.length?"共发出 "+sent.length+" 条":"",t.validation?testSummary(t.validation):summary(t)].filter(Boolean).join(" · ")));
    }
  }
  placePeek(node);
}
function preview(node){
  if(!node.isConnected||node!==peekTarget)return;
  const row=node.closest(".time-row");
  if(row){timePreview(node,row);return}
  if(node._pair&&node.isConnected&&node===peekTarget){
    const {ids,messages}=node._pair,last=messages.at(-1);
    const count=id=>messages.filter(m=>m.sender===id).length;
    peek.replaceChildren(el("strong","peek-head",last.sender+" → "+last.to),
      el("p","peek-goal",excerpt(last.text,130)),
      el("small","",ids.map(id=>id+" 发出 "+count(id)+" 条").join(" · ")));
    placePeek(node);return;
  }
  const ctx=node._context,t=ctx?.t||taskById(node.dataset.card||node.dataset.time||node.dataset.id);
  if(ctx?.i===-3&&node.isConnected&&node===peekTarget){
    const {index,decision,orders,tasks}=ctx.round;
    const names=[...new Set(orders.map(m=>m.to))];
    const reason=decision?.reason||node.dataset.review;
    peek.replaceChildren(el("strong","peek-head","第 "+(index+1)+" 轮 · 一休决策"),el("p","peek-goal",excerpt(reason,150)));
    const next=names.length?" · 下一轮交给 "+names.slice(0,3).join("、")+(names.length>3?" 等 "+names.length+" 人":""):"";
    peek.append(el("small","","本轮 "+tasks.filter(t=>t.status==="done").length+" 份交付"+next));
    placePeek(node);return;
  }
  if(!t||!node.isConnected||node!==peekTarget)return;
  const head=el("div","peek-head");
  head.append(face(ctx?.i??indexOf(t.id),24),el("b","clip",ctx?.members?ctx.label+" · "+ctx.members.length+" 项":t.id),
    el("span","clip",ctx?.members?nameOf(t):t.validation?bucket(t):summary(t)));
  peek.replaceChildren(head);
  if(ctx?.members){
    for(const m of ctx.members.slice(0,3)){
      const row=el("p","peek-item");
      const info=ctx.round?memberGoal(m,ctx.round)+" · "+memberResult(m,ctx.round):m.task;
      row.append(el("strong","",m.id+"  "),document.createTextNode(excerpt(info,60)));peek.append(row);
    }
    peek.append(el("small","",ctx.round?"点击查看 "+ctx.members.length+" 名成员的工作":"点击展开全部 "+ctx.members.length+" 项"));
  }else if(ctx?.round||node.classList.contains("task-brief")){
    const result=memberResult(t,ctx?.round);
    peek.append(el("p","peek-goal",memberGoal(t,ctx?.round)),el("p","peek-result",result));
    const last=ctx?.round?ctx.round.messages.findLast(m=>m.sender===t.id):t.events?.findLast(e=>e.message?.sender===t.id)?.message;
    if(last&&!result.startsWith("发给 "))appendMail(last);
    peek.append(el("small","",[ctx?.round?"第 "+(ctx.round.index+1)+" 轮":t.validation?testSummary(t.validation):"",bucket(t)].filter(Boolean).join(" · ")));
  }else{
    peek.append(el("p","peek-goal",excerpt(t.task,125)));
    const v=t.validation,last=t.events?.at(-1);
    if(v){
      const lines=(v.diff||"").split("\n").filter(s=>!/^(\+\+\+|---) /.test(s));
      const adds=lines.filter(s=>s.startsWith("+")).length,dels=lines.filter(s=>s.startsWith("-")).length;
      const file=t.sandbox?.file||(v.files?.length?v.files.length+" 个文件":"改动");
      const changes=v.diff?file+"  +"+adds+"  −"+dels+"   ·   ":"";
      peek.append(el("p","peek-result",changes+testSummary(v)));
    }else if(last){
      peek.append(el("p","peek-result","最近一步  "+(tools[last.tool]||last.tool)+"  "+excerpt(last.subject,58)));
    }else if(t.answer&&!t.sandbox){
      peek.append(el("p","peek-result",excerpt(t.answer,140)));
    }else if(t.status==="pending"&&t.needs.length){
      peek.append(el("p","peek-result","等待上游  "+t.needs.join("、")));
    }
    peek.append(el("small","",[(ctx?.batch?"第 "+ctx.batch+" 批":""),ctx?.round?"第 "+(ctx.round.index+1)+" 轮":"",nameOf(t),models[t.model]||t.model,t.started&&!ctx?.round?.past?duration(t):""].filter(Boolean).join("  ·  ")));
  }
  placePeek(node);
}
function placePeek(node){
  node.setAttribute("aria-describedby","peek");peek.hidden=false;
  const a=node.getBoundingClientRect(),w=peek.offsetWidth,h=peek.offsetHeight;
  const clampX=x=>Math.max(10,Math.min(innerWidth-w-10,x));
  const side=a.right+w+20<innerWidth?a.right+12:a.left-w-12;
  const timed=node.closest(".time-row"),wideRow=timed||a.width>320;
  const y=wideRow?(a.top>h+16?a.top-h-10:a.bottom+10):a.top+(a.height-h)/2;
  peek.style.left=clampX(timed&&peekX!==null?peekX-w*.4:wideRow?a.left+84:side)+"px";
  peek.style.top=Math.max(10,Math.min(innerHeight-h-10,y))+"px";
}
const peekSelector=".talk-link,.agent,.cluster,.owner-node,.time-row,.time-row .bar,.card,.task-brief,.evidence-row,[data-peer-task],[data-peer-cluster]";
$("timeline").addEventListener("pointermove",e=>{
  if(!peekTarget||!peekTarget.contains(e.target)||e.buttons)return;
  peekX=e.clientX;
  if(peekTarget._period&&!peek.hidden&&activityAt(peekTarget)!==peekTarget._previewStep)preview(peekTarget);
});
for(const evt of ["pointerover","focusin"]){
  document.addEventListener(evt,e=>{
    const node=e.target.closest(peekSelector);
    if(!node||node===peekTarget||e.buttons||e.pointerType==="touch"||evt==="focusin"&&!node.matches(":focus-visible"))return;
    hidePeek();peekTarget=node;peekX=e.clientX??null;
    peekTimer=setTimeout(()=>preview(node),240);
  });
}
for(const evt of ["pointerout","focusout"]){
  document.addEventListener(evt,e=>{if(peekTarget?.contains(e.target)&&!peekTarget.contains(e.relatedTarget))hidePeek()});
}
for(const evt of ["resize","blur","pointerdown","keydown","scroll","wheel"])window.addEventListener(evt,hidePeek,{capture:true,passive:true});

let generation=0;
async function get(path){
  const resp=await fetch(path,{cache:"no-store",signal:AbortSignal.timeout(7000)});
  if(!resp.ok)throw new Error(String(resp.status));
  const stamp=Date.parse(resp.headers.get("Date"));
  if(Number.isFinite(stamp))serverOffset=(stamp+500-Date.now())/1000;
  return resp.json();
}
let collaborationLoading=false, collaborationStamp="", collaborationBatchView="";
const leadConversation=$("leadConversation"), leadLink=$("leadConversationOpen");
let leadThread=null, threadRequest=0;
const collaborationKey=run=>run?.collaboration_id?run.scope+"/"+run.collaboration_id+(run.lead_chat_enabled?"/chat":""):"";
function collaborationMembers(run){
  if(!run?.collaboration_id)return [];
  return runs.filter(item=>collaborationKey(item)===collaborationKey(run))
    .sort((a,b)=>a.created-b.created||a.id.localeCompare(b.id));
}
function leadState(run){
  if(run.closure)return run.closure.action==="terminate"?"已终止":"已验收";
  if(run.paused)return "已暂停";
  if(run.team.state==="blocked")return run.team.decision?.action==="wait"?"等待证据":run.active?"负责人处理中":"待负责人处理";
  if(run.team.decision?.action==="handoff")return "待一休验收";
  if(run.active)return run.team.decision?.action==="reviewing"?ownerLabel(run):"研发中";
  if(run.team.decision?.action==="error")return "决策失败";
  if(run.team.state==="budget")return "预算已用完";
  return run.team.calls?"等待证据":"待派工";
}
function useCollaboration(run){
  const key=collaborationKey(run);
  return mode==="graph"&&!batchFocus&&!!key&&key!==collaborationBatchView&&collaborationMembers(run).length>1;
}
function syncCollaborationView(run){
  const visible=useCollaboration(run);
  $("collaboration").hidden=!visible;
  $("batchStage").hidden=visible;
  const toggle=$("collaborationOpen");
  toggle.hidden=mode!=="graph"||!!batchFocus||collaborationMembers(run).length<2;
  toggle.textContent=visible?"切到单批次图":"返回协作图";
  toggle.setAttribute("aria-pressed",String(visible));
  if(leadConversation.open&&(!visible||leadThread?.key!==collaborationKey(run)))leadConversation.close();
  if(visible)void updateCollaboration();
}
function syncLeadLink(key,items,teams){
  const chat=teams[0]?.lead_chat,other=teams[1]?.lead_chat;
  const paired=items.length===2&&(chat?.peer===items[1].id||other?.peer===items[0].id);
  leadLink.hidden=!paired;
  $("collaborationGraph").classList.toggle("has-lead-link",paired);
  if(!paired){leadThread=null;return}
  const count=Math.max(chat?.count||0,other?.count||0);
  const sent=chat?.count===count?chat.sent:count-other.sent;
  const arrow=!count||sent&&sent<count?"↔":sent?"→":"←";
  leadLink.replaceChildren(el("span","lead-link-name","Astra 对话"),el("span","",arrow+" "+count));
  leadLink.setAttribute("aria-label","查看 Astra 1 与 Astra 2 的对话，共 "+count+" 条");
  const changed=leadThread?.key!==key||leadThread.count!==count;
  leadThread={key,items,count};
  if(changed&&leadConversation.open)void loadLeadDialogue();
}
async function loadLeadDialogue(){
  const thread=leadThread,request=++threadRequest,list=$("leadConversationMessages"),status=$("leadConversationStatus");
  try{
    const messages=await get("/api/lead-chat/"+thread.items[0].id);
    if(request!==threadRequest||!leadConversation.open)return;
    const names=new Map(thread.items.map((item,i)=>[item.id,"Astra "+(i+1)]));
    const known=new Set(Array.from(list.children,item=>item.dataset.message));
    for(const m of messages){
      if(known.has(m.id))continue;
      const row=el("li","lead-message"),head=el("div","lead-message-head");
      row.dataset.message=m.id;row.dataset.direction=m.sender===thread.items[0].id?"out":"back";
      head.append(el("strong","",names.get(m.sender)+" → "+names.get(m.to)),el("time","",date(m.at)));
      row.append(head,el("p","",m.text));
      list.append(row);
    }
    status.textContent=messages.length?messages.length+" 条消息":"两位 Astra 暂无消息。";
  }catch(e){
    if(request!==threadRequest||!leadConversation.open)return;
    console.warn("Astra conversation unavailable",e);
    status.textContent="暂时无法读取对话，请关闭后重试。";
  }
}
leadLink.onclick=()=>{
  if(!leadThread)return;
  $("leadConversationMessages").replaceChildren();
  $("leadConversationStatus").textContent="正在读取对话…";
  leadConversation.showModal();
  void loadLeadDialogue();
};
$("leadConversationClose").onclick=()=>leadConversation.close();
leadConversation.onclose=()=>{threadRequest++;if(!leadLink.hidden)leadLink.focus({preventScroll:true})};
function inspectCollaboration(run,taskId,source){
  if(commandBusy)return;
  if(data?.id!==run.id){
    generation++;
    selected=run.id;
    setFollow(false);
    history.replaceState(null,"","#run="+run.id);
    renderHistory();
    show(run);
    showNewRuns();
  }
  source.focus({preventScroll:true});
  openTask(taskId,taskId===outputId?"overview":undefined,true);
}
function collaborationBranch(item,run,index){
  const card=el("article","collaboration-branch"),name="Astra "+(index+1);
  card.dataset.run=item.id;
  const lead=button("collaboration-lead",name+"，查看团队目标与交付",()=>inspectCollaboration(run,outputId,lead));
  const avatar=el("span","lead-avatar");
  avatar.innerHTML=sprite(6+index%2,34);
  avatar.setAttribute("aria-hidden","true");
  const label=el("span","collaboration-label");
  label.append(el("strong","",name),el("small","","团队目标"));
  lead.append(avatar,label,el("span","collaboration-state",run?leadState(run):"记录暂不可用"));
  lead.disabled=!run;
  if(run?.closure?.action==="complete")lead.lastChild.dataset.status="done";
  const goal=el("p","collaboration-goal",run?.team.goal||item.title);
  goal.title=goal.textContent;
  card.append(lead,goal);
  if(!run)return card;
  const compact=run.tasks.length>6;
  if(compact){
    const done=run.tasks.filter(t=>t.status==="done").length;
    const issues=run.tasks.filter(t=>group(t)===2).length;
    card.append(el("p","collaboration-summary",done+" / "+run.tasks.length+" 项已交付"+(issues?" · "+issues+" 项需处理":"")));
  }
  const list=el("ul","collaboration-members"+(compact?" compact-members":""));
  run.tasks.forEach((task,i)=>{
    const row=el("li"),v=task.validation;
    const member=button("collaboration-member","查看 "+name+" 的 "+task.id,()=>inspectCollaboration(run,task.id,member));
    member.dataset.task=task.id;
    member.title=task.id+" · "+task.task;
    if(compact)member.setAttribute("aria-description",task.task);
    const label=el("span","collaboration-label");
    const objective=el("small","collaboration-objective",task.task);
    objective.title=task.task;
    label.append(el("strong","",task.id),objective);
    member.append(face(i,compact?22:30),label,el("span","collaboration-state",v?.total?(compact?"":"测试 ")+v.passed+"/"+v.total:stateNames[task.status]));
    if(task.status==="done")member.lastChild.dataset.status="done";
    row.append(member);
    list.append(row);
  });
  card.append(list);
  return card;
}
async function updateCollaboration(){
  if(!useCollaboration(data)||collaborationLoading)return;
  const key=collaborationKey(data),items=collaborationMembers(data);
  collaborationLoading=true;
  try{
    const results=await Promise.allSettled(items.map(item=>item.id===data.id?data:get("/api/run/"+item.id)));
    if(!useCollaboration(data)||key!==collaborationKey(data))return;
    const teams=results.map((result,i)=>{
      if(result.status==="fulfilled")return result.value;
      console.warn("Collaboration branch unavailable",items[i].id,result.reason);
      return null;
    });
    syncLeadLink(key,items,teams);
    const stamp=JSON.stringify([key,items.map((item,i)=>{
      const run=teams[i];
      return [item.id,item.title,run&&leadState(run),run?.tasks.map(t=>[t.id,t.task,t.status,t.validation?.passed,t.validation?.total])];
    })]);
    if(stamp===collaborationStamp)return;
    collaborationStamp=stamp;
    const branches=$("collaborationBranches");
    const focused=document.activeElement.closest(".collaboration-branch");
    const focusedId=focused?.dataset.run,taskId=document.activeElement.dataset.task;
    const cards=items.map((item,i)=>collaborationBranch(item,teams[i],i));
    branches.replaceChildren(...cards);
    const focusedCard=cards.find(card=>card.dataset.run===focusedId);
    const focus=taskId?Array.from(focusedCard?.querySelectorAll("[data-task]")||[]).find(n=>n.dataset.task===taskId):focusedCard?.querySelector("button");
    focus?.focus({preventScroll:true});
    const stopped=teams.filter(run=>run?.closure?.action==="terminate").length;
    $("collaborationStatus").textContent=teams.filter(run=>run?.closure?.action==="complete").length+" / "+items.length+" 支团队已验收"+(stopped?" · "+stopped+" 支已终止":"");
  }finally{
    collaborationLoading=false;
    if(useCollaboration(data)&&key!==collaborationKey(data))void updateCollaboration();
  }
}
const collaborationRoot=$("collaborationRoot");
collaborationRoot.append(face(-1,42),el("strong","","一休"),el("span","","主 Agent"));
collaborationRoot.onclick=()=>openTask(outputId,"decision:"+priorRounds(data).length,true);
$("collaborationOpen").onclick=()=>{
  collaborationBatchView=useCollaboration(data)?collaborationKey(data):"";
  drawStage();
};
async function refresh(){
  if(drag?.moved){drag.refreshAfter=true;return}
  if(busy){again=true;return}
  busy=true;
  const request=++generation;
  try{
    const list=await get("/api/runs");
    if(request!==generation)return;
    if(drag?.moved){drag.refreshAfter=true;return}
    runs=list;
    const followNew=following&&!drawer.open&&!leadConversation.open&&!commandBusy;
    if(!following&&selected&&!runs.some(r=>r.id===selected)){
      renderHistory();show(null);$("blank").textContent="该运行记录不可用，请从历史记录中选择任务。";return;
    }
    const id=followNew||!selected?runs[0]?.id||"":selected;
    const run=id?await get("/api/run/"+id):null;
    if(request!==generation)return;
    if(drag?.moved){drag.refreshAfter=true;return}
    // A user can pin the current task while the next run is still loading.
    if(data&&id!==data.id&&(drawer.open||commandBusy))return;
    selected=id;
    const recovering=!$("notice").hidden;
    renderHistory();show(run);showNewRuns();
    void updateCollaboration();
    $("notice").hidden=true;
    if(recovering)effects.layout();
    $("state").className="live";$("state").textContent="已连接";
  }catch(err){
    if(request!==generation)return;
    console.warn("Board refresh failed",err.name,err.message);
    cancelRetry();$("state").className="lost";$("state").textContent="重连中";
    $("notice").textContent="暂时无法连接本机服务。已保留上次结果，将自动重试。";$("notice").hidden=false;effects.layout();
  }finally{busy=false;if(again){again=false;refresh()}}
}

// Narrow, text-only Markdown subset. No embedded HTML, links or remote resources.
function inlineText(parent,text){
  for(const piece of text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g)){
    if(piece.startsWith("**")&&piece.endsWith("**")&&piece.length>4)
      parent.append(el("strong","",piece.slice(2,-2)));
    else if(piece.startsWith("`")&&piece.endsWith("`")&&piece.length>2)
      parent.append(el("code","",piece.slice(1,-1)));
    else parent.append(document.createTextNode(piece));
  }
}
function formatAnswer(pre,text){
  const groups=text.split(/(^```[^\n]*\n[\s\S]*?^```[ \t]*$)/gm);
  groups.forEach((group,i)=>{
    if(i%2){
      const start=group.indexOf("\n"),end=group.lastIndexOf("```");
      pre.append(el("code","source-block",group.slice(start+1,end).replace(/\n$/,"")));
      return;
    }
    for(const line of group.trimEnd().split("\n")){
      const item=line.match(/^\s*(\d{1,3}[.、)]|[-*])\s+(.+)/);
      const title=line.match(/^#{1,5}\s+(.+)/);
      if(!line.trim())continue;
      const section=el("span",item?"text-item":title?"text-title":"text-line");
      if(item)section.append(el("span","bullet",item[1].length===1?"•":item[1]));
      const body=el("span");
      inlineText(body,item?.[2]||title?.[1]||line);
      section.append(body);pre.append(section);
    }
  });
}
let replyOpen=false;
function renderReply(box,text){
  const row=el("div","reading-head"),pre=el("pre","response");
  row.append(el("h3","","完整回复"));
  box.append(row,pre);
  const long=text.length>145||text.split("\n").length>5;
  const more=button("reply-more","展开完整回复",()=>{
    replyOpen=!replyOpen;
    clamp();
    if(!replyOpen)row.scrollIntoView({block:"nearest"});
  });
  function clamp(){
    const expanded=replyOpen||rawAnswer;
    pre.classList.toggle("folded",long&&!expanded);
    more.hidden=rawAnswer;
    more.setAttribute("aria-expanded",expanded);
    const label=expanded?"收起回复":"展开完整回复";
    more.setAttribute("aria-label",label);
    more.replaceChildren(label,icon(expanded?"up":"down"));
  }
  if(long){box.append(more);clamp()}
  if(text.length>80000||!/(^\s*(?:#{1,5}|[-*]|\d{1,3}[.、)])\s+|\*\*|`)/m.test(text)){
    pre.textContent=text;return;
  }
  const toggle=button("link raw","切换回复原文",()=>{rawAnswer=!rawAnswer;render()});
  function render(){
    toggle.textContent=rawAnswer?"排版":"原文";
    toggle.setAttribute("aria-pressed",rawAnswer);
    toggle.title=rawAnswer?"按段落阅读":"显示未经排版的完整回复";
    pre.replaceChildren();
    if(rawAnswer)pre.textContent=text;else formatAnswer(pre,text);
    if(long)clamp();
  }
  row.append(toggle);render();
}
let promptOpen=false;
function renderInstruction(box,text){
  const row=el("div","reading-head"),pre=el("pre","instruction",text);
  row.append(el("h3","","任务指令"));
  box.append(row,pre);
  if(text.length<=64&&text.split("\n").length<=2)return;
  const toggle=button("link prompt-toggle","展开任务指令",()=>{promptOpen=!promptOpen;render()});
  function render(){
    pre.classList.toggle("excerpt",!promptOpen);
    toggle.replaceChildren(promptOpen?"收起":"展开",icon(promptOpen?"up":"down"));
    toggle.setAttribute("aria-expanded",promptOpen);
    toggle.setAttribute("aria-label",promptOpen?"收起任务指令":"展开任务指令");
  }
  row.append(toggle);render();
}
function traceBranch(id,context){
  // A timeline or summary row refers to a member across the batch. Prefer
  // that member's latest visible round. A node always refers to its own round.
  const actor=context?.round&&!context.members?(context.t?.id||outputId):id;
  const member=map?.byTask.has(id);
  if(!context&&member&&map.visible){
    const visible=onStage(map).layers.flat().findLast(n=>n.t?.id===id||n.members?.some(t=>t.id===id));
    id=visible?nodeKey(visible):"";
  }
  for(const n of document.querySelectorAll(".time-row,.task-brief,.lane .card,.rows .card")){
    n.classList.toggle("traced",!!actor&&(n.dataset.card||n.dataset.time||n.dataset.id)===actor);
  }
  for(const n of $("cards").querySelectorAll(".node.agent")){
    n.classList.toggle("traced",!!id&&(n._context?.key||n.dataset.card)===id);
  }
  if(!map||map.outside)return;
  const key=map.byTask.has(id)?nodeKey(map.byTask.get(id)):id;
  const detail=$("detail").open?focusedId:"";
  const picked=detail&&roundView();
  const scope=picked&&map.traffic?.find(tr=>tr.round.index===Number(picked[2]));
  const person=picked?.[1]==="member";
  const decision=picked?.[1]==="decision"&&scope?.round.hasDecision;
  const target=key||(person?(scope?.byTask.has(detail)?nodeKey(scope.byTask.get(detail)):""):
    scope?nodeKey(map.layers[scope.round.layer+(decision?2:1)][0]):detail);
  const overview=map.traffic&&target===outputId;
  $("cards").classList.toggle("tracing",!!target&&!overview);
  const visible=new Set([target]);
  if(scope&&!key&&!person){
    for(const n of map.layers.slice(scope.round.layer,scope.round.layer+3).flat())visible.add(nodeKey(n));
  }
  for(const tr of map.traffic||[]){
    tr.frame.classList.toggle("inspecting",tr===scope);
    if(!tr.talk)continue;
    chooseThread(tr,id?.split("/").at(-1));
    const related=tr.pair.ids.map(t=>nodeKey(tr.byTask.get(t)));
    const trace=related.includes(target)||(!key&&!person&&tr===scope);
    if(trace)related.forEach(k=>visible.add(k));
    tr.talk.classList.toggle("selected",trace);
  }
  for(const {path} of onStage(map).links){
    const {from,to}=path.dataset;
    const active=!!target&&(from===target||to===target);
    path.classList.toggle("traced",active);
    if(active){visible.add(from);visible.add(to)}
  }
  for(const n of onStage(map).layers.flat()){
    const key=nodeKey(n);
    n.node.classList.toggle("muted",!!target&&!overview&&!visible.has(key));
    n.node.classList.toggle("spot",key===target||(!target&&n.node.classList.contains("primary")));
  }
  effects.routes(key);
}
for(const region of [$("cards"),$("timeline"),$("briefRows")]){
  for(const event of ["pointerover","focusin"]){
    region.addEventListener(event,e=>{
      const node=e.target.closest(".card,.agent,.cluster,.time-row,.inbox,.owner-node,.delivery,.task-brief");
      if(!node||node.contains(e.relatedTarget))return;
      traceBranch(node._context?.key||node.dataset.cluster||node.dataset.card||node.dataset.time||node.dataset.id||outputId,node._context);
    });
  }
  for(const event of ["pointerout","focusout"]){
    region.addEventListener(event,e=>{
      const node=e.target.closest(".card,.agent,.cluster,.time-row,.inbox,.owner-node,.delivery,.task-brief");
      if(node&&!node.contains(e.relatedTarget))traceBranch("");
    });
  }
}
function metaPart(symbol,text){
  const item=el("span","meta-part");item.append(icon(symbol),el("span","",text));return item;
}
function modelLabel(t){
  const known={"deepseek-v4.1-flash":"DeepSeek V4.1 Flash","gpt-6.2-sol":"GPT-6.2 Sol","gpt-6.1-terra":"GPT-6.1 Terra"};
  return known[t.actual_model]||t.actual_model||models[t.model]||t.model;
}

// The canvas never participates in sizing. All graph geometry belongs to place().
const effects=(()=>{
  const box=$("viewport"),canvas=el("canvas"),toggle=button("motion","粒子动效",toggleMotion);
  canvas.id="particles";canvas.setAttribute("aria-hidden","true");box.before(canvas);
  toggle.id="motion";toggle.append(icon("spark"));
  $("graphTools").querySelector(".zoom").prepend(toggle);
  const ctx=canvas.getContext("2d"),reduce=matchMedia("(prefers-reduced-motion: reduce)");
  // Only the animation clock is scaled. Keep frame pacing and input in real time.
  const rate=Number(getComputedStyle(document.documentElement).getPropertyValue("--motion-rate"))||1;
  const motionNow=()=>performance.now()*rate;
  let optedOut=false,visible=true,frame=0,width=0,height=0,previous=0;
  let beams=[],lights=[],traced="",nowFocus=0,celebrate=-Infinity;
  const arrived=new Map();
  function transitions(before,after){
    const now=motionNow();
    if(!before||!canMove()||document.hidden){
      arrived.clear();celebrate=-Infinity;traced="";return;
    }
    for(const [id,start] of arrived)if(now-start>1500)arrived.delete(id);
    const old=new Map(before.tasks.map(t=>[t.id,t.status]));
    for(const t of after.tasks){
      if(t.status==="done"&&old.has(t.id)&&old.get(t.id)!=="done")arrived.set(t.id,now);
      if(t.status!=="done")arrived.delete(t.id);
    }
    if(after.tasks.length&&after.tasks.every(t=>t.status==="done")&&before.tasks.some(t=>t.status!=="done"))celebrate=now;
  }
  try{optedOut=localStorage.getItem("swarm.motion")==="off"}
  catch(error){console.warn("Motion preference unavailable",error.name)}
  // Reusable sprites keep the paint work proportional to the visible area.
  const sprites=new Map();
  function glow(color){
    if(!sprites.has(color)){
      const tile=el("canvas");tile.width=tile.height=128;
      const c=tile.getContext("2d"),g=c.createRadialGradient(64,64,0,64,64,64);
      for(const [at,a] of [[0,"ff"],[.19,"a6"],[.5,"3a"],[1,"00"]])g.addColorStop(at,color+a);
      c.fillStyle=g;c.fillRect(0,0,128,128);sprites.set(color,tile);
    }
    return sprites.get(color);
  }
  function shine(x,y,r,color,alpha){
    ctx.globalAlpha=alpha;ctx.drawImage(glow(color),x-r,y-r,r*2,r*2);
  }
  let seed=14591;
  const random=()=>((seed=seed*16807%2147483647)/2147483647);
  const dust=Array.from({length:200},()=>[random(),random(),random(),random()*Math.PI*2]);
  const canMove=()=>!optedOut&&!reduce.matches;
  // One animation clock for both surfaces. Only layout/hover changes read the DOM.
  const strip=$("timeLights"),ink=strip.getContext("2d"),timeline=$("timeline");
  let plot=null,dirty=true;
  function timelineLayout(){dirty=true}
  function measurePlot(){
    dirty=false;plot=null;
    const track=timeline.querySelector(".track");
    if(!ink||timeline.hidden||!track)return;
    const area=timeline.parentNode.getBoundingClientRect(),axis=timeline.querySelector(".axis").getBoundingClientRect();
    const {left,width}=track.getBoundingClientRect(),top=axis.bottom;
    const height=timeline.getBoundingClientRect().bottom-top;
    if(width<1||height<1)return;
    const scale=Math.min(devicePixelRatio||1,1.5);
    if(strip.width!==Math.ceil(width*scale)||strip.height!==Math.ceil(height*scale)){
      strip.width=Math.ceil(width*scale);strip.height=Math.ceil(height*scale);
    }
    Object.assign(strip.style,{left:left-area.left+"px",top:top-area.top-1+"px",width:width+"px",height:height+"px"});
    ink.setTransform(scale,0,0,scale,0,0);
    const marks=[];
    for(const b of timeline.querySelectorAll(".bar.active,.bar:hover")){
      const r=b.getBoundingClientRect();
      if(r.top>=top+height||r.bottom<=top)continue;
      const color=b.classList.contains("problem")?"#ffa99d":b.closest(".time-row").style.getPropertyValue("--accent");
      marks.push({x:r.left-left,y:r.top-top+r.height/2,w:r.width,color,live:b.classList.contains("active")});
    }
    plot={width,height,marks};
  }
  function paintTimeline(t){
    if(dirty)measurePlot();
    if(!plot)return;
    const {width:w,height:h,marks}=plot;
    ink.clearRect(0,0,w,h);
    const count=Math.min(dust.length,Math.ceil(w*h/3600));
    for(let i=0;i<count;i++){
      const [u,v,r,p]=dust[dust.length-1-i],x=u*w+9*Math.sin(p+t*.23),y=v*h+4*Math.cos(p+t*.27);
      ink.globalAlpha=(.17+r*.42)*(.75+.25*Math.sin(p+t*.86));
      if(r>.81)ink.drawImage(glow("#98baff"),x-6,y-6,12,12);
      ink.fillStyle="#d7edff";ink.fillRect(x-.7,y-.7,.8+r,.8+r);
      if(r>.962){ink.fillRect(x-3,y,6,.8);ink.fillRect(x,y-3,.8,6)}
    }
    for(const {x,y,w,color,live} of marks){
      const phase=(t*.175+y*.014)%1,head=x+w*phase;
      const power=Math.min(phase*8,(1-phase)*8,1);
      if(live){
        ink.globalAlpha=.48+.16*Math.sin(t*1.6);
        ink.drawImage(glow(color),x+w-18,y-18,36,36);
      }
      ink.globalAlpha=.7*power;ink.drawImage(glow("#eaffff"),head-13,y-13,26,26);
      ink.fillStyle="#ffffff";
      for(let i=0;i<9;i++){
        const dx=i*Math.min(3,w/18);
        if(dx>head-x)break;
        ink.globalAlpha=power*(1-i/9);
        ink.beginPath();ink.arc(head-dx,y+Math.sin(i+t)*i*.42,2.3-i*.2,0,Math.PI*2);ink.fill();
      }
    }
    ink.globalAlpha=1;
  }
  new ResizeObserver(timelineLayout).observe(timeline);
  for(const event of ["scroll","pointerover","pointerout"])timeline.addEventListener(event,timelineLayout,{passive:true});
  function toggleMotion(){
    optedOut=!optedOut;
    try{localStorage.setItem("swarm.motion",optedOut?"off":"on")}
    catch(error){console.warn("Cannot persist motion preference",error.name)}
    layout();sync();
  }
  function sync(){
    timelineLayout();
    cancelAnimationFrame(frame);frame=0;
    const show=!!ctx&&mode==="graph"&&!!map&&!$("run").hidden;
    canvas.hidden=!show;
    toggle.disabled=reduce.matches||!ctx;
    toggle.title=reduce.matches?"系统已开启减少动态效果":canMove()?"关闭粒子动效":"开启粒子动效";
    toggle.setAttribute("aria-pressed",canMove());
    document.documentElement.classList.toggle("quiet",!canMove()||document.hidden||!visible||!show);
    $("memberMotion").disabled=toggle.disabled;
    $("memberMotion").title=toggle.title;
    $("memberMotion").setAttribute("aria-pressed",canMove());
    if(!show||!visible||document.hidden||memberWindow)return;
    if(!canMove()){ctx.clearRect(0,0,width,height);return}
    frame=requestAnimationFrame(paint);
  }
  function paint(frameTime){
    frame=requestAnimationFrame(paint);
    if(frameTime-previous<(beams.length?32:48))return;
    previous=frameTime;
    const ms=frameTime*rate;
    const t=ms/1000,sx=box.scrollLeft,sy=box.scrollTop;
    paintTimeline(t);
    ctx.clearRect(0,0,width,height);
    const count=Math.min(dust.length,Math.ceil(width*height/4300));
    // A dim, slowly drifting field remains after the run. It conveys no traffic.
    for(let i=0;i<count;i++){
      const [u,v,r,p]=dust[i];
      const x=width*u+Math.sin(p+t*.21)*11,y=height*v+Math.cos(p+t*.14)*8;
      const intensity=(.19+r*.43)*(.78+.22*Math.sin(t*(.52+r*.4)+p));
      if(r>.78)shine(x,y,5.8,"#9caaff",intensity*.50);
      ctx.globalAlpha=intensity;ctx.fillStyle="#d0ddff";
      const size=.75+r*1.28;
      ctx.fillRect(x,y,size,size);
      if(r>.962){ctx.fillRect(x-2,y+.5,6,.8);ctx.fillRect(x+.5,y-2,.8,6)}
    }
    const stageOpacity=map.segments?.find(s=>s.active)?.opacity??1;
    for(const n of lights){
      const opacity=stageOpacity*(n.round?.opacity??1);
      const x=n.x-sx,y=n.y-sy,r=n.radius*zoom;
      if(x< -120||y< -120||x>width+120||y>height+120)continue;
      const pulse=.5+.5*Math.sin(t*1.85+n.i);
      shine(x,y,r*2.85,n.tint,opacity*(n.busy ? .23+.12*pulse:.26));
      if(n.tile&&(n.busy||n.alert)){
        const rx=122*zoom,ry=31*zoom;
        for(let k=0;k<3;k++){
          const phase=(t*(n.tool ? .29:.13)+k/3)%1;
          const angle=phase*2*Math.PI;
          const px=x+rx*Math.sign(Math.cos(angle))*Math.abs(Math.cos(angle))**.26;
          const py=y+ry*Math.sign(Math.sin(angle))*Math.abs(Math.sin(angle))**.26;
          shine(px,py,7,n.tint,.72*opacity);
          ctx.globalAlpha=.92*opacity;ctx.fillStyle=n.tint;ctx.fillRect(px-1.5,py-1.5,3,3);
        }
      }else if(n.alert||n.tool){
        const radius=n.tile?25:r+12,ox=n.tile?x-80*zoom:x;
        const c=n.alert?"#ffb176":"#89e6f2";
        if(n.alert)shine(ox,y,radius*1.75,c,opacity*(.18+.12*pulse));
        for(let k=0;k<3;k++){
          const u=t*(n.alert ? .38:1.35)+k*Math.PI*2/3;
          const px=ox+Math.cos(u)*radius,py=y+Math.sin(u)*radius;
          shine(px,py,8,c,.82*opacity);ctx.globalAlpha=.91*opacity;ctx.fillStyle=c;
          ctx.beginPath();ctx.arc(px,py,2,0,Math.PI*2);ctx.fill();
        }
      }
      if(n.tile)continue;
      if(!n.busy&&!n.inspect)continue;
      for(let k=0;k<10;k++){
        const phase=k*2.4+t*(.22+(k%4)*.051);
        const d=r+10+(k%5)*3.8,px=x+Math.cos(phase)*d,py=y+Math.sin(phase)*d;
        if(py>y+r+5)continue;
        shine(px,py,4,n.tint,.48*opacity);
        ctx.globalAlpha=opacity*(.58+.25*Math.sin(t+phase));ctx.fillStyle=n.tint;ctx.fillRect(px,py,2,2);
      }
    }
    for(const {edge,samples,color,live,offset,arrival} of beams){
      if(!edge.path||edge.path.style.display==="none")continue;
      const opacity=stageOpacity*(edge.b.round?.opacity??1)*(edge.a.round!==edge.b.round?edge.a.round?.opacity??1:1);
      const phase=arrival!==undefined?(ms-arrival)/980:live?(t*.36+offset)%1:(ms-nowFocus)/990;
      if(phase<0||phase>1)continue;
      for(let k=7;k>=0;k--){
        const at=(phase-k*.009)*64;
        if(at<0)continue;
        const left=Math.min(63,Math.floor(at)),f=at-left;
        const a=samples[left],b=samples[left+1],x=a.x+f*(b.x-a.x)-sx+edge.a.x-edge.originX,
          y=a.y+f*(b.y-a.y)-sy+edge.a.y-edge.originY;
        const alpha=opacity*(1-k/8)*Math.min(1,phase*12,(1-phase)*12);
        if(k===0)shine(x,y,16,color,.8*alpha);
        ctx.globalAlpha=alpha;ctx.fillStyle=k===0?"#f7fbff":color;
        ctx.beginPath();ctx.arc(x,y,k===0?2.9:1.95-k*.2,0,Math.PI*2);ctx.fill();
      }
    }
    const burst=(ms-celebrate-800)/1100;
    if(burst>=0&&burst<1&&!map.outside){
      const sink=map.rounds?map.layers[map.rounds.at(-1).layer+1][0]:map.layers.at(-1)[0];
      const opacity=sink.node?.isConnected?stageOpacity*(sink.round?.opacity??1):0;
      for(let k=0;opacity&&k<28;k++){
        const theta=k*2.4,d=(40+burst*(33+(k%6)*8))*zoom;
        const x=sink.x-sx+Math.cos(theta)*d,y=sink.y-sy+Math.sin(theta)*d;
        if(y>sink.y-sy+map.radius+4)continue;
        shine(x,y,6,hue(k),opacity*(1-burst));
        ctx.globalAlpha=opacity*(1-burst);ctx.fillStyle="#d6faff";ctx.fillRect(x-1,y-1,2,2);
      }
    }
    ctx.globalAlpha=1;
  }
  function routes(id){
    if(!map)return;
    if(id!==traced){traced=id;nowFocus=motionNow()}
    const selected=id||($("detail").open?focusedId:"");
    lights=[];beams=[];
    if(map.outside||map.segments?.find(s=>s.active)?.band.hidden)return;
    for(const n of onStage(map).layers.flat()){
      const key=nodeKey(n);
      n.inspect=key===selected;
      if(!n.inspect&&(!n.node.classList.contains("primary")||selected))continue;
      n.tint=group(n.t||{status:"done"})===2?"#ff9581":n.i<0?"#869dff":hue(n.i);
      n.busy=n.t?.status==="running"&&$("notice").hidden;
      n.radius=n.tile?32:map.radius;
      n.alert=n.t&&group(n.t)===2;
      n.tool=["testing","checking","baseline","replay"].includes(n.t?.phase);
      if(n.alert)n.tint="#ffb176";
      if(lights.length<12)lights.push(n);
    }
    const x=box.scrollLeft,y=box.scrollTop;
    for(const edge of onStage(map).links){
      const {path,a,b}=edge;
      if(!a.node||!b.node)continue;
      if(path.style.display==="none"||Math.max(a.x,b.x)<x||Math.min(a.x,b.x)>x+width||
         Math.max(a.y,b.y)<y||Math.min(a.y,b.y)>y+height)continue;
      const live=path.classList.contains("flowing")&&$("notice").hidden;
      const tracedPath=id&&path.classList.contains("traced")&&path.classList.contains("linked");
      const arrival=b.i===-2&&!b.round?.past?(a.members||[a.t]).map(t=>arrived.get(t.id)).find(at=>at!==undefined&&motionNow()-at<1000):undefined;
      if(!live&&!tracedPath&&arrival===undefined)continue;
      if(selected&&path.dataset.from!==selected&&path.dataset.to!==selected)continue;
      const d=path.getAttribute("d");
      if(!d||!canMove())continue;
      // Reuse curve samples through a pan, and resample if row spacing changes.
      const key=map.segments?[zoom,map.spacing,b.x-a.x,b.y-a.y,a.halfWidth,b.halfWidth].join(":"):d;
      if(key!==edge.sampleKey){
        const len=path.getTotalLength();
        edge.samples=Array.from({length:65},(_,i)=>path.getPointAtLength(i*len/64));
        edge.sampleKey=key;edge.originX=a.x;edge.originY=a.y;
      }
      beams.push({edge,samples:edge.samples,color:arrival!==undefined?"#83ffe0":b.i>=0?hue(b.i):"#aabbff",live,arrival,offset:(beams.length*.38197)%1});
      if(beams.length>=12)break;
    }
  }
  function layout(){
    if(!ctx||mode!=="graph"||!map)return;
    const w=box.clientWidth,h=box.clientHeight;
    if(w!==width||h!==height){
      width=w;height=h;
      const scale=Math.min(devicePixelRatio||1,1.5,Math.sqrt(2400000/Math.max(1,w*h)));
      canvas.width=Math.ceil(w*scale);canvas.height=Math.ceil(h*scale);
      canvas.style.width=w+"px";canvas.style.height=h+"px";
      ctx.setTransform(scale,0,0,scale,0,0);
    }
    routes(traced);
  }
  new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;sync()}).observe(box);
  reduce.addEventListener("change",()=>{layout();sync()});
  document.addEventListener("visibilitychange",sync);
  return {layout,routes,sync,transitions,timelineLayout};
})();

$("teamLog").onclick=()=>openTask(outputId,"messages",true);
function ownerHistory(panel,team){
  if(!team.decisions?.length)return;
  const labels={dispatch:"Astra 派工",message:"发给同轮 Astra",handoff:"交回一休验收",continue:"继续研发",complete:"验收通过",wait:"等待新证据",superseded:"未执行",error:"决策失败",reviewing:"正在复核"};
  const history=el("div","owner-history");
  history.append(el("h3","",team.lead?"Astra 派工与一休验收":"一休的决策"));
  for(const [i,item] of team.decisions.toReversed().entries()){
    const row=el("details","owner-entry"),header=el("summary");
    row.open=i===0;row.dataset.action=item.action;
    const label=item.action==="reviewing"?(i>0||team.decision?.action!=="reviewing"?"复核中断":ownerLabel(data)):labels[item.action];
    header.append(el("strong","",label+(item.action==="continue"?" → "+item.to:"")),
      el("time","",date(item.at)));
    row.append(header);
    if(item.reason)row.append(el("p","",item.reason));
    if(item.action==="dispatch")for(const a of item.assignments){
      row.append(el("p","owner-request",a.to+" · "+a.text),el("small","","验收要求 · "+a.acceptance));
    }
    if(item.action==="continue")row.append(el("p","owner-request",item.text));
    if(item.action==="dispatch"||item.action==="wait")for(const c of item.controls||[]){
      row.append(el("p","owner-request",c.to+" · "+({limit:"调整活动上限",sleep:"休眠",wake:"唤醒",end:"结束"})[c.action]+(c.seconds?" · "+seconds(c.seconds):"")));
    }
    const tests=item.combined_tests;
    row.append(el("small","",[item.source==="main"?"主 Agent":"OpenAI Astra",item.effort,tests?"组合复验 "+tests.passed+"/"+tests.total:""].filter(Boolean).join(" · ")));
    history.append(row);
  }
  if(team.decision_count>team.decisions.length)history.append(el("small","","显示最近 "+team.decisions.length+" 次决策"));
  panel.append(history);
}
function roundView(key=view){return key?.match(/^(round|thread|mail|decision|member|roundcontact):(\d+)(?::(.+))?$/)}
function memberView(key=view){
  const scope=roundView(key);
  return scope?.[1]==="member"?{index:Number(scope[2]),tab:scope[3]}:null;
}
function openRoundMember(index,id,tab="overview"){
  openTask(id,"member:"+index+":"+tab,true);
}
// Prefer the actual finish in this interval. A later checkpoint may belong
// to the very same member but contain an entirely different assignment.
function roundWork(t,round){
  const mail=round.messages.filter(m=>m.sender===t.id||m.to===t.id);
  const events=t.events||[];
  const edits=new Set(),reads=new Set();
  for(const e of events){
    if(!e.ok||!e.subject)continue;
    if(["apply_patch","create_file"].includes(e.tool))edits.add(e.subject);
    if(e.tool==="read_file")reads.add(e.subject);
  }
  const test=events.findLast(e=>["run_tests","auto_tests"].includes(e.tool)&&e.total>0);
  const facts=[];
  if(edits.size)facts.push("修改 "+(edits.size===1?[...edits][0].split("/").at(-1):edits.size+" 个文件"));
  else if(reads.size)facts.push("阅读 "+reads.size+" 个文件");
  if(test)facts.push("本轮最近测试 "+test.passed+"/"+test.total+" 通过");
  const finish=events.findLast(e=>e.tool==="finish"&&e.ok);
  const answer=t.status==="done"?(finish?.summary||t.answer||""):"";
  const lines=answer.match(/^工作[：:]\s*([^\n]+)\r?\n结论[：:]\s*([^\n]+)/);
  const brief=answer&&answer===t.answer&&t.brief;
  const work=brief?.work||lines?.[1];
  const finding=brief?.finding||lines?.[2];
  const assignment=mail.findLast(m=>m.sender==="astra")?.text;
  // Keep a full sentence and distinguish an instruction from observed work.
  const request=assignment?.split(/(?<=[。！？])|\n/).map(s=>s.trim())
    .findLast(s=>s&&!/^限\s*\d+\s*字/.test(s))||(round.index===0?t.task.split(/[。！？\n]/,1)[0]:"");
  // Older unstructured reports can supply a verbatim observation, not a
  // newly inferred verdict. Keep the whole report one click away.
  let quote="";
  if(!finding&&answer.length>180){
    const sentences=answer.split(/(?<=[。！？])|\n/).map(s=>s.trim()).filter(s=>s&&s.length<=135);
    quote=sentences.find(s=>/^(?:[ *#]*[^，。；：]{0,8}结论[：:]|这(?:证明|说明|表明)|因此|综上|建议|不建议)/.test(s))||
      sentences.find(s=>/(?:不足以|不支持|不能|尚未|未达|符合要求|同意验收|已通过)/.test(s));
  }
  return {mail,work:work||facts.join(" · "),finding,answer,quote,request,proof:work?facts.join(" · "):""};
}
function renderRoundMember(panel,member){
  const round=teamRounds(data)[member.index];
  const pos=round?.tasks.findIndex(t=>t.id===focusedId)??-1;
  const t=round?.tasks[pos],i=indexOf(focusedId);
  $("detailMeta").replaceChildren();
  $("avatar").replaceChildren(face(i,42));
  $("avatar").style.setProperty("--hue",hue(i));
  $("detailTitle").replaceChildren(el("span","role-name",focusedId),el("span","task-id","第 "+(member.index+1)+" 轮"));
  $("detailRole").removeAttribute("title");
  $("previous").hidden=$("next").hidden=!t||round.tasks.length<2;
  $("ordinal").textContent=t?(pos+1)+" / "+round.tasks.length:"";
  if(!t){
    $("detailRole").textContent="本轮没有该成员的记录";
    $("taskTools").hidden=true;
    return;
  }
  $("previous").disabled=pos===0;
  $("next").disabled=pos===round.tasks.length-1;
  const {mail,work,finding,answer,request,proof,quote}=roundWork(t,round);
  const sent=mail.filter(m=>m.sender===t.id).length;
  const status=el("strong","",t.status==="done"?"已交付":bucket(t));
  status.dataset.status=t.status;
  $("detailRole").replaceChildren(status,el("span","","收到 "+(mail.length-sent)+" 条 · 发出 "+sent+" 条"));
  taskTools(t);
  if(member.tab==="events")return renderEvents(panel,t,round);
  const facts=el("dl","round-facts");
  const fact=(key,value)=>facts.append(el("dt","",key),el("dd","",value));
  if(work)fact("工作",work);
  else if(request)fact("任务",request);
  if(proof)fact("记录",proof);
  if(finding)fact("结论",finding);
  else if(quote)fact("摘录",quote);
  else if(answer&&answer.length<=180)fact("交付",answer);
  else if(!answer){
    const last=t.events?.findLast(e=>e.ok&&e.tool!=="receive"&&e.tool!=="finish");
    fact("进展",t.error||last?.summary||actionText(last)||"本轮尚未交付");
  }
  panel.append(facts);
  if(mail.length)renderSignals(panel.appendChild(el("div","signal-host")),mail,4);
  else panel.append(el("p","verdict","本轮没有收发消息。"));
  if(answer&&(finding||answer.length>180)){
    const original=el("details","material round-original");
    original.open=!finding&&!quote;
    original.append(el("summary","","本轮交付原文"),el("pre","team-text",answer));
    panel.append(original);
  }
}
// Fold only a verbatim, sentence-aligned prefix. The original assignment is
// always the shared text followed by the member's own, unmodified instructions.
function sharedInstructions(orders){
  if(orders.length<2)return "";
  const first=orders[0].text;
  let end=first.length;
  for(const m of orders.slice(1)){
    let i=0;
    while(i<end&&first[i]===m.text[i])i++;
    end=i;
  }
  while(end>0&&!/[。！？\n]/.test(first[end-1]))end--;
  return end>=60&&orders.every(m=>m.text.slice(end).trim())?first.slice(0,end):"";
}
function renderDecision(panel,round){
  const {index,decision:d,past,orders}=round;
  const terminated=!past&&data.closure?.action==="terminate";
  const completed=!past&&!terminated&&(data.closure||d?.action==="complete");
  const state=past?"继续研发":terminated?"已终止":data.closure?"主 Agent 已结束":completed?"验收通过":ownerLabel(data);
  $("detailTitle").textContent="第 "+(index+1)+" 轮 · "+(past&&data.team.lead?"Astra 决策":decisionName(data));
  $("avatar").style.setProperty("--hue","#ffa477");
  $("avatar").replaceChildren(face(-1,42));
  const badge=el("strong","",state),when=d?.ended||d?.at||past?.reason.at;
  badge.dataset.status=completed?"done":past?"running":"pending";
  $("detailRole").replaceChildren(badge);
  if(when)$("detailRole").append(el("time","",date(when)));
  const tests=d?.combined_tests;
  if(tests?.total)$("detailRole").append(el("span","","组合复验 "+tests.passed+"/"+tests.total));
  const block=el("div","decision-body");
  panel.append(block);
  const heading=(label,count)=>{
    const title=el("h3","",label);
    if(count)title.append(el("span","",count));
    block.append(title);
  };
  const entry=(id,which,kind)=>{
    const row=el("div",kind),btn=button("round-person","查看第 "+(which+1)+" 轮 "+id+" 的记录",()=>openRoundMember(which,id));
    row.dataset.actor=id;
    btn.append(face(indexOf(id),22),el("b","",id),icon("right"));
    row.append(btn);
    return row;
  };
  if(d?.reason||past){
    heading("决策依据");
    const reason=d?.reason||(past.reason.id.startsWith("astra:auto_")?
      "当前记录中没有这轮的决策理由。":"这轮续派未单独记录理由，可查看下方派工原文。");
    block.append(el("p","decision-reason"+(d?.reason?"":" muted"),reason));
  }
  if(data.closure&&data.team.lead&&!past){
    const returned=data.team.decisions?.findLast(item=>item.action==="handoff");
    if(returned){heading("Astra 交回的结论");block.append(el("p","decision-reason",returned.reason))}
  }
  const reports=round.tasks.filter(t=>t.status==="done");
  heading("本轮结论",reports.length+" / "+round.tasks.length+" 人已交付");
  if(!reports.length)block.append(el("p","muted","本轮尚未收到交付。"));
  const fold=reports.length>3?el("details","decision-more"):null;
  if(fold)fold.append(el("summary","","其余 "+(reports.length-2)+" 份结论"));
  for(const [i,t] of reports.entries()){
    const row=entry(t.id,index,"decision-input");
    const {finding,quote,answer}=roundWork(t,round);
    const text=el("span","finding");
    if(quote)text.append(el("small","","摘录"));
    text.append(document.createTextNode(finding||quote||answer||"未记录交付原文"));
    row.append(text);
    (fold&&i>=2?fold:block).append(row);
  }
  if(fold)block.append(fold);
  if(!orders.length){
    if(!completed&&d?.action==="continue"&&d.to&&d.text){
      heading("待派工",d.to);
      block.append(el("p","decision-proposed",d.text));
    }else{
      block.append(el("p","decision-end",completed?"已完成，没有后续派工。":"尚未派发下一轮任务。"));
    }
    return;
  }
  heading("第 "+(index+2)+" 轮派工",new Set(orders.map(m=>m.to)).size+" 人");
  const common=sharedInstructions(orders);
  if(common){
    const shared=el("details","decision-context");
    shared.append(el("summary","","共同背景"),el("pre","",common));
    block.append(shared);
  }
  for(const m of orders){
    const row=entry(m.to,index+1,"decision-order");
    const received=taskById(m.to)?.events?.some(e=>e.tool==="receive"&&e.id===m.id);
    if(!received)row.append(el("small","","待接收"));
    row.append(el("p","assignment",m.text.slice(common.length)));
    block.append(row);
  }
}
function teamDetail(panel){
  const team=data.team;
  const scoped=roundView();
  const round=scoped?teamRounds(data)[Number(scoped[2])]:null;
  if(scoped&&!round){
    $("detailTitle").textContent="本轮记录暂不可用";
    panel.append(el("p","verdict","请从协作图重新选择轮次。"));
    return true;
  }
  const focusMember=scoped?.[1]==="roundcontact"?scoped[3]:view.startsWith("contact:")?view.slice(8):"";
  const focusState=memberWindow?.pinned===focusMember?memberWindow:null;
  const allMail=round?round.messages:teamMail(data);
  const mail=focusMember?allMail.filter(m=>(m.sender===focusMember||m.to===focusMember)&&
    (focusMember==="astra"||!focusState||focusState.withOwner||(m.sender!=="astra"&&m.to!=="astra"))):allMail;
  const pairs=peerThreads(data,mail,!!focusMember);
  const pairId=scoped?.[1]==="thread"?scoped[3]:view.startsWith("pair:")?view.slice(5):"";
  const pair=pairId&&(pairId.split("/").includes("astra")?peerThreads(data,mail,true):pairs).find(p=>p.key===pairId);
  const pinned=pair&&memberWindow?.pinned&&memberWindow.round===round?.index&&pair.ids.includes(memberWindow.pinned);
  const mailKey=focusMember?view:pinned?contactMailKey():round?"mail:"+round.index:"messages";
  const conversation=!!pair||view===mailKey;
  $("avatar").style.removeProperty("--hue");
  $("avatar").replaceChildren(icon(conversation?"discuss":"report"));
  $("detailTitle").textContent=(round?"第 "+(round.index+1)+" 轮 · ":"")+
    (pair?peerLabel(pair):focusMember?memberName(focusMember)+" 的对话":conversation?"团队通信":"交付汇总");
  const peerCount=pairs.reduce((total,p)=>total+p.messages.length,0);
  const ownerCount=team.messages-peerCount;
  $("detailRole").textContent=pair?pair.ids.map(id=>memberName(id)+" 发出 "+pair.messages.filter(m=>m.sender===id).length+" 条").join(" · "):
    focusMember?pairs.length+" 位联系人 · "+mail.length+" 条消息":
    round?round.tasks.length+" 位成员 · 本轮 "+mail.length+" 条消息":
    conversation?"成员互发 "+peerCount+" 条 · "+(team.lead?"派工与补充 ":"一休补充 ")+ownerCount+" 条":
      $("ratio").textContent+" 已交付"+(team.state==="submitted"||team.decision?" · "+ownerLabel(data):"");
  const change=key=>{
    view=key;drawDetail();body.scrollTop=0;highlight();
    if(key===mailKey&&pair){
      const saved=mailState(key);
      body.scrollTop=saved.top||0;restoreMail(saved.anchor);
    }
    panel.querySelector(".team-switch [aria-pressed=true]")?.focus({preventScroll:true});
  };
  const nav=el("div","detail-tabs team-switch");
  const sections=focusMember?[]:pinned?[[mailKey,memberName(memberWindow.pinned)+" 的对话"]]:
    round?[[mailKey,"本轮通信"],["round:"+round.index,"本轮交付"]]:
    [["overview","交付汇总"],["messages",pair?"全部消息":"团队通信"]];
  if(!focusMember&&!pair&&(round?.hasDecision||scoped?.[1]==="decision"))sections.push(["decision:"+round.index,round.past&&team.lead?"Astra 决策":decisionName(data)]);
  for(const [key,label] of sections){
    const b=button("",label,()=>change(key));b.textContent=label;
    b.setAttribute("aria-pressed",key===view);
    nav.append(b);
  }
  if(pair){
    const b=button("","当前对话",()=>change(view));
    b.textContent="两人对话";b.setAttribute("aria-pressed","true");nav.append(b);
  }
  if(nav.childElementCount)panel.append(nav);
  if(round&&scoped[1]==="decision"){
    renderDecision(panel,round);
    return true;
  }
  if(round&&!conversation){
    for(const t of round.tasks){
      const heading=el("h3"),person=button("round-person","查看 "+t.id+" 的本轮记录",()=>openRoundMember(round.index,t.id));
      person.append(face(indexOf(t.id),22),el("span","",t.id),icon("right"));
      heading.append(person);
      panel.append(heading,el("pre","team-text",t.answer||summary(t)));
    }
    if(!round.past&&round.decision?.reason)panel.append(el("p","verdict",decisionName(data)+" · "+round.decision.reason));
    return true;
  }
  if(!conversation){
    ownerHistory(panel,team);
    panel.append(el("h3","","团队目标"),el("p","verdict",team.goal),
      el("h3","","验收条件"),el("p","verdict",team.acceptance));
    const all=teamRounds(data),rounds=all.slice(0,-1);
    for(const [i,round] of rounds.entries()){
      const history=el("details","past-round");
      history.append(el("summary","","第 "+(i+1)+" 轮交付 · "+round.tasks.length+" 人"));
      for(const t of round.tasks){
        history.append(el("b","",t.id),el("pre","team-text",t.answer||"未提交"));
      }
      if(i<rounds.length-1&&!round.past.reason.decision)history.append(el("b","","一休补充给 "+round.past.reason.to),el("pre","team-text",round.past.reason.text));
      panel.append(history);
    }
    const last=mail.filter(m=>m.sender==="astra").at(-1);
    if(last&&!last.decision&&!last.id.startsWith("astra:auto_"))panel.append(el("h3","","一休补充给 "+last.to),el("p","verdict",last.text));
    panel.append(el("h3","",(rounds.length?"第 "+(rounds.length+1)+" 轮 · ":"")+"成员交付"));
    if(rounds.length)panel.append(el("small","verdict","本轮参与者  "+all.at(-1).tasks.map(t=>t.id).join("、")));
    return false;
  }
  renderMail(panel,pair?.messages||mail,pair,pairs,change,round,focusMember);
  return true;
}
// Per-thread filters and reading positions survive background polling.
const mailViews=new Map();
function mailState(key=view){
  if(!mailViews.has(key))mailViews.set(key,{member:"",query:"",oldest:key!=="messages",open:new Set(),limit:50});
  return mailViews.get(key);
}
function mailAnchor(){
  const top=body.querySelector(".mail-tools")?.getBoundingClientRect().bottom;
  if(!top||body.scrollTop<2)return null;
  const row=Array.from(body.querySelectorAll("[data-mail]")).find(n=>n.getBoundingClientRect().bottom>top+1);
  return row?{id:row.dataset.mail,y:row.getBoundingClientRect().top}:null;
}
function restoreMail(anchor){
  if(!anchor)return;
  const row=Array.from(body.querySelectorAll("[data-mail]")).find(n=>n.dataset.mail===anchor.id);
  if(row)body.scrollTop+=row.getBoundingClientRect().top-anchor.y;
}
function mailText(text,needle){
  const node=el("pre","team-text");
  if(!needle){node.textContent=text;return node}
  const at=text.toLowerCase().indexOf(needle);
  if(at>=0){
    const end=at+needle.length;
    node.append(document.createTextNode(text.slice(0,at)),el("mark","",text.slice(at,end)));
    text=text.slice(end);
  }
  node.append(document.createTextNode(text));return node;
}
const memberMail=t=>teamMail(data).filter(m=>m.sender===t.id||m.to===t.id);
// A replay is derived from actual message IDs. It never fabricates a reply
// or treats a historical transfer as a live connection.
function renderSignals(panel,mail,limit,options={}){
  panel.replaceChildren();
  if(!mail.length)return;
  const state=mailState("signals/"+focusedId+"/"+view);
  const root=el("section","signals"),head=el("div","signals-head"),lanes=el("div","signal-lanes");
  const person=memberName;
  const peer=mail.filter(m=>m.sender!=="astra"&&m.to!=="astra");
  const hasChoice=peer.length>0&&peer.length<mail.length;
  const peersOnly=hasChoice&&!(state.all??(view.startsWith("mail:")||!!memberView()));
  const ordered=peersOnly?peer:mail.slice();
  if(!options.oldest)ordered.reverse();
  const index=state.start?ordered.findIndex(m=>m.id===state.start):0;
  let start=Math.max(0,index);
  if(state.read){
    const i=ordered.findIndex(m=>m.id===state.read);
    if(i>=0&&(i<start||i>=start+limit))start=i;
  }
  root.append(head,lanes);panel.append(root);
  const nav=(key,label,delta)=>{
    const btn=button("signal-nav",label,()=>{
      const next=delta===0?0:Math.max(0,start+delta);
      state.read=null;state.start=next?ordered[next].id:null;start=next;draw();
    });
    btn.append(icon(key));btn.title=label;return btn;
  };
  const previous=nav("left","上一组交流",-limit),next=nav("right","下一组交流",limit);
  const range=el("span","signal-range");
  head.append(icon("discuss"),el("b","","交流回放"));
  if(hasChoice){
    const scope=el("select","signal-scope");
    scope.setAttribute("aria-label","回放范围");
    scope.add(new Option("成员互发","peer"));scope.add(new Option("全部消息","all"));
    scope.value=peersOnly?"peer":"all";
    scope.onchange=()=>{
      state.all=scope.value==="all";state.start=state.read=null;
      renderSignals(panel,mail,limit,options);panel.querySelector(".signal-scope").focus({preventScroll:true});
    };
    head.append(scope);
  }
  head.append(range,previous,next);
  const node=id=>{
    const piece=el("span","signal-person");
    piece.append(face(indexOf(id),27),el("span","clip",person(id)));
    return piece;
  };
  function draw(){
    previous.disabled=start===0;next.disabled=start+limit>=ordered.length;
    range.textContent=(start+1)+"–"+Math.min(start+limit,ordered.length)+" / "+ordered.length;
    lanes.replaceChildren();
    ordered.slice(start,start+limit).forEach((m,i)=>{
      const when=shortTime(m.at),label=person(m.sender)+" → "+person(m.to);
      const row=button("signal-route",when+" "+label+"，查看消息",()=>{
        state.read=state.read===m.id?null:m.id;
        lanes.querySelector(".signal-body")?.remove();
        for(const route of lanes.querySelectorAll(".signal-route"))route.setAttribute("aria-expanded",route.dataset.message===state.read);
        if(state.read)showText();
      });
      function showText(){
        const content=el("div","signal-body");
        content.append(el("pre","",m.text));
        if(m.tests)content.append(el("small",m.tests.passed===m.tests.total?"plus":"minus","随附测试 "+m.tests.passed+"/"+m.tests.total));
        const author=m.sender==="astra"?m.to:m.sender;
        const task=options.round?.tasks.find(t=>t.id===author&&t.status==="done"&&t.answer);
        if(task){
          const result=el("details","signal-answer");
          result.append(el("summary","","查看 "+author+" 的本轮交付"),el("pre","",task.answer));
          content.append(result);
        }
        row.after(content);
      }
      row.dataset.message=m.id;row.title=date(m.at)+" · "+label;
      row.setAttribute("aria-expanded",state.read===m.id);
      row.style.setProperty("--ink",m.sender==="astra"?"#ffb276":hue(indexOf(m.sender)));
      row.style.setProperty("--receiver",m.to==="astra"?"#ffb276":hue(indexOf(m.to)));
      row.style.setProperty("--order",i);
      const trail=el("span","signal-trail"),packet=el("i","packet");
      trail.append(packet,icon("right"));
      row.append(node(m.sender),trail,node(m.to),el("time","",when),icon("down"));
      lanes.append(row);
      if(state.read===m.id)showText();
    });
  }
  draw();
}
function renderMail(panel,mail,pair,pairs,change,round,focusMember){
  const state=mailState(),toolbar=el("div","mail-tools"),thread=el("div","agent-track team-mail"+(pair?" paired":""));
  const count=el("div","mail-count"),order=button("mail-order","切换消息顺序",()=>{state.oldest=!state.oldest;filter()});
  const person=memberName;
  const peers=new Set(pairs.map(p=>p.key));
  if(!pair&&!focusMember){
    const picker=el("select");picker.id="mailMember";picker.setAttribute("aria-label","筛选收发成员");
    picker.add(new Option("全部成员",""));
    const ids=new Set(mail.flatMap(m=>[m.sender,m.to]));
    for(const id of Array.from(ids).sort())picker.add(new Option(person(id),id));
    picker.value=state.member;
    picker.onchange=()=>{state.member=picker.value;filter()};
    toolbar.append(picker);
  }
  const query=el("input");query.type="search";query.id="mailQuery";query.placeholder="搜索消息或成员";
  query.value=state.query;query.setAttribute("aria-label",query.placeholder);
  query.oninput=e=>{if(!e.isComposing){state.query=query.value;filter()}};
  query.oncompositionend=()=>{state.query=query.value;filter()};
  const signals=el("div","signal-host");
  toolbar.append(query,order);panel.append(signals,toolbar,count,thread);
  function filter(){
    const routes=mailState("signals/"+focusedId+"/"+view);
    routes.read=null;routes.start=null;
    state.limit=50;draw();body.scrollTop=0;
  }
  function draw(){
    const needle=state.query.trim().toLowerCase();
    const list=mail.filter(m=>(!state.member||m.sender===state.member||m.to===state.member)&&
      (!needle||[person(m.sender),person(m.to),m.text].some(v=>v.toLowerCase().includes(needle))));
    renderSignals(signals,needle?[]:list,4,{oldest:state.oldest,round});
    if(!state.oldest)list.reverse();
    order.textContent=state.oldest?"最早在前":"最新在前";
    count.textContent=(needle||state.member?"匹配 "+list.length+" / ":"")+mail.length+" 条消息";
    thread.replaceChildren();
    for(const m of list.slice(0,state.limit)){
      const line=el("div","agent-step"),title=el("div","step-title"),actions=el("div","mail-actions");
      line.dataset.mail=m.id;
      const i=indexOf(m.sender),who=person(m.sender)+" → "+person(m.to);
      if(m.sender==="astra")line.classList.add("owner-mail");
      line.style.setProperty("--sender",i<0?"#ffbd8c":hue(i));
      const canOpen=!pair&&peers.has(pairKey(m));
      const people=canOpen?button("mail-people","查看对话 "+who,()=>{
        state.anchor=mailAnchor();state.top=body.scrollTop;
        const target=(round?"thread:"+round.index+":":"pair:")+pairKey(m);
        const dest=mailState(target);
        dest.query="";dest.limit=Math.max(50,pairs.find(p=>p.key===pairKey(m)).messages.length);
        change(target);
        const selected=Array.from(panel.querySelectorAll("[data-mail]")).find(n=>n.dataset.mail===m.id);
        if(selected){
          body.scrollTop+=selected.getBoundingClientRect().top-panel.querySelector(".mail-tools").getBoundingClientRect().bottom;
        }
      }):el("div","mail-people");
      people.append(face(i,28),el("b","clip",person(m.sender)),el("em",""," → "),el("b","clip",person(m.to)));
      if(canOpen)people.append(icon("right"));
      const time=el("time","",shortTime(m.at));time.title=date(m.at);
      title.append(people,time);
      const content=mailText(m.text,needle);
      line.append(title,content,actions);thread.append(line);
      if(!needle&&(m.text.length>90||m.text.split("\n").length>4)){
        const toggle=button("mail-fold","展开消息",()=>{
          if(state.open.has(m.id))state.open.delete(m.id);else state.open.add(m.id);
          update();
        });
        function update(){
          const open=state.open.has(m.id);
          content.classList.toggle("folded",!open);
          toggle.textContent=open?"收起":"展开全文";
          toggle.setAttribute("aria-label",toggle.textContent);toggle.setAttribute("aria-expanded",open);
        }
        actions.append(toggle);update();
      }
      if(m.tests)actions.append(el("small","mail-tests"+(m.tests.passed<m.tests.total?" issue":""),
        "随附测试 "+m.tests.passed+"/"+m.tests.total+(m.tests.replayed?" · 已复验":" · 本轮测试")));
    }
    if(!list.length)thread.append(el("p","verdict",mail.length?"没有匹配的消息":round?"本轮暂无消息。":"团队尚未发送消息。"));
    requestAnimationFrame(sizeMailToggles);
    if(list.length>state.limit){
      const more=button("mail-more","显示更多消息",()=>{state.limit+=50;draw()});
      more.textContent="再看 "+Math.min(50,list.length-state.limit)+" 条";thread.append(more);
    }
  }
  draw();
}
function sizeMailToggles(){
  const rows=Array.from(body.querySelectorAll(".team-mail .team-text.folded"));
  const clipped=rows.map(n=>n.clientHeight&&n.scrollHeight>n.clientHeight+1);
  rows.forEach((n,i)=>{n.parentNode.querySelector(".mail-fold").hidden=!clipped[i]});
}
function drawDetail(){
  const panel=$("detailContent"),neighbors=$("related");
  const task=taskById(focusedId),i=indexOf(focusedId);
  const inbox=focusedId===outputId;
  if(!task&&!inbox)return;
  const member=memberView();
  if(member){
    panel.replaceChildren();neighbors.replaceChildren();monitor(null);
    renderRoundMember(panel,member);
    return;
  }
  $("ordinal").textContent=inbox?"":(i+1)+" / "+data.tasks.length;
  $("previous").hidden=$("next").hidden=inbox||data.tasks.length<2;
  $("previous").disabled=i<=0;$("next").disabled=i<0||i+1>=data.tasks.length;
  $("avatar").replaceChildren(inbox?icon("inbox"):face(i,42));
  neighbors.replaceChildren();panel.replaceChildren();
  monitor(data.team?null:task);
  if(inbox){
    $("detailTitle").textContent="任务回复";
    $("detailRole").textContent=$("ratio").textContent+" 已返回";
    $("detailMeta").textContent="";$("taskTools").hidden=true;
    if(data.team&&teamDetail(panel))return;
    const tested=data.tasks.filter(t=>t.validation&&!t.validation.stale);
    const passed=tested.filter(t=>t.validation.total>0&&!t.validation.error&&t.validation.passed===t.validation.total);
    const pending=data.tasks.filter(t=>t.status==="pending").length;
    const counts=[problems().length?problems().length+" 项需处理":"",pending?pending+" 项等待":"",
      tested.length?passed.length+" / "+tested.length+" 项测试全部通过":""].filter(Boolean);
    if(counts.length)panel.append(el("p","inbox-summary",counts.join(" · ")));
    for(const t of problems()){
      const review=button("inbox-issue","处理 "+t.id,()=>openTask(t.id,t.validation?"tests":"overview"));
      review.append(el("span","clip",t.id),el("span","clip",summary(t)),icon("right"));panel.append(review);
    }
    const answers=data.team?teamRounds(data).at(-1).tasks:data.tasks;
    answers.forEach(t=>{
      const i=indexOf(t.id);
      const section=el("details","answer"),head=el("summary");
      head.append(face(i,26),el("b","",t.id),el("span","",stateNames[t.status]));
      if(data.team&&data.tasks.length<=3&&t.status==="done")section.open=true;
      section.append(head,el("pre","",t.answer||(t.status==="done"?"没有回复正文":detailText(t))));
      panel.append(section);
    });
    return;
  }
  $("detailTitle").replaceChildren(el("span","role-name",nameOf(task)),el("span","task-id",task.id));
  $("avatar").style.setProperty("--hue",hue(i));
  $("detailRole").textContent=modelLabel(task);
  $("detailRole").title=task.actual_model||task.model;
  if(task.effort)$("detailRole").append(el("span","effort",task.effort));
  const spent=el("span","",duration(task));spent.dataset.duration=task.id;
  const state=el("strong","",summary(task));state.dataset.status=task.status;
  state.prepend(icon(task.status==="done"?"verified":task.status==="running"?"clock":task.status));
  const timer=el("span","meta-part");timer.append(icon("clock"),spent);
  $("detailMeta").replaceChildren(state,timer,metaPart("loop","尝试 "+task.attempts+" 次"));
  if(task.auto_repairs)$("detailMeta").append(el("span","","Flash 自动修复 "+task.auto_repairs+" / "+task.repair_limit+" 次"));
  if(task.validation?.normalized_function)$("detailMeta").append(el("span","","已校验同名 function 字段"));
  if(data.team){
    $("detailTitle").replaceChildren(el("span","role-name",task.id),el("span","task-id",nameOf(task)));
    const validated=task.validation;
    const status=task.status==="done"&&validated?.fixed?.total&&!validated.stale?
      "验收 "+validated.fixed.passed+"/"+validated.fixed.total:summary(task);
    state.textContent=status;
    $("detailRole").replaceChildren(state,timer);
    $("detailMeta").replaceChildren();
  }
  taskTools(task);
  for(const [name,items] of [["上游任务",task.needs.map(taskById).filter(Boolean)],["下游任务",data.tasks.filter(t=>t.needs.includes(task.id))]]){
    if(!items.length)continue;
    neighbors.append(el("h3","",name));
    for(const other of items){
      const btn=button("neighbor","查看 "+other.id,()=>openTask(other.id));
      btn.append(face(indexOf(other.id),23),el("span","clip",other.id),icon("right"));neighbors.append(btn);
    }
  }
  fillTask(panel,task);
}
function fillTask(box,t){
  if(view==="events")return renderEvents(box,t);
  if(view==="diff")return renderDiff(box,t.validation);
  if(view==="tests")return renderTests(box,t.validation,t.sandbox,t.status);
  function block(label,text){
    const section=el("details","material");
    section.append(el("summary","",label),el("pre","",text));box.append(section);
  }
  if(!data.team&&t.status!=="done")box.append(el("p",group(t)===2?"status-line minus":"status-line",detailText(t)));
  if(data.team){
    const overview=box;
    overview.append(el("p","task-goal",memberGoal(t)));
    if(group(t)===2)overview.append(el("p","minus",detailText(t)));
    if(t.status==="running"){
      const last=t.events?.at(-1);
      const live=el("div","activity-line");
      live.append(el("span","clip",last?"上一步 · "+actionText(last):"已派工"),clockText("recent",t));
      overview.append(live);
    }
    if(t.answer)renderReply(overview,t.answer);
    const routes=el("div","signal-host");
    renderSignals(routes,memberMail(t),3);
    box=el("details","material task-context");
    box.append(el("summary","","任务指令与运行参数"),el("p","verdict",[modelLabel(t),t.effort,"尝试 "+t.attempts+" 次"].filter(Boolean).join(" · ")));
    overview.append(routes,box);
    if(t.project)box.append(clockText("budget",t));
    block("团队目标与验收",data.team.goal+"\n"+data.team.acceptance);
  }
  renderInstruction(box,t.task);
  if(t.project){
    block("允许修改",[...t.project.write,...t.project.create].join("\n"));
    block("固定测试",[...t.project.tests,...Object.keys(t.project.acceptance||{})].join("\n"));
  }
  if(t.sandbox)block("原始代码 · "+t.sandbox.file,t.sandbox.source);
  if(t.hard_reason)block("难度判断",t.hard_reason);
  for(const id of t.needs)block("上游材料 · "+id,taskById(id)?.answer||"尚未返回");
  if(!data.team&&t.answer)renderReply(box,t.answer);
}
const drawer=$("detail"),body=drawer.querySelector(".drawer-body");
new ResizeObserver(sizeMailToggles).observe(body);
function openTask(id,tab,inPlace=false){
  hidePeek();
  const t=taskById(id);
  if(!t&&id!==outputId)return;
  if(id!==(focusedId||reviewMemory?.id)){filterFile="";rawAnswer=false;promptOpen=false;replyOpen=false}
  if(!drawer.contains(document.activeElement))returnFocus=document.activeElement;
  view=tab||"overview";
  cancelRetry();message("taskNotice","");focusedId=id;
  if(mode==="graph"&&!memberWindow&&!memberView()&&map?.byTask.get(id)?.members){
    anchorId=id;drawStage();
  }
  drawDetail();
  if(!drawer.open){
    $("dock").hidden=$("reviewPane").hidden=false;drawer.show();
  }
  syncRail();issueLink();showNewRuns();alignTimeline(id);
  $("close").focus({preventScroll:true});
  body.scrollTop=0;highlight();
  if(mode==="graph")requestAnimationFrame(()=>{
    if(!drawer.open||id!==focusedId||mode!=="graph")return;
    if(memberWindow||memberView()||id===outputId&&data.team&&inPlace)return;
    if(!inPlace&&!map?.segments)locate();
    else keepTaskVisible(id);
  });
}
function closeTask(restore=true){
  if(!drawer.open)return;
  const id=focusedId;
  if(restore)reviewMemory={id,view,y:body.scrollTop,folds:Array.from(body.querySelectorAll("details"),d=>d.open)};
  drawer.close();$("reviewPane").hidden=true;focusedId="";cancelRetry();syncRail();issueLink();showNewRuns();
  if(restore){
    const railTarget=returnFocus?.dataset?.task&&Array.from($("evidence").querySelectorAll("button")).find(n=>n.dataset.task===returnFocus.dataset.task&&n.dataset.view===returnFocus.dataset.view);
    const origin=returnFocus?.isConnected?returnFocus:railTarget||inspectedNode(id)?.node||
      Array.from($("cards").querySelectorAll("[data-card]")).find(el=>el.dataset.card===id);
    const target=memberWindow&&(!origin||origin===document.body||origin.closest("[inert],[hidden]"))?$("memberClose"):origin;
    (target||$(mode)).focus({preventScroll:true});
    requestAnimationFrame(()=>{if(!memberWindow&&!drawer.open&&reviewMemory?.id===id&&!(id===outputId&&data?.team))keepTaskVisible(id)});
    refresh();
  }
  returnFocus=null;highlight();
}
$("widen").onclick=()=>{
  const expanded=drawer.classList.toggle("wide");
  const control=$("widen");
  control.setAttribute("aria-pressed",expanded);
  control.title=expanded?"收窄审查台":"展开审查台";
  control.setAttribute("aria-label",control.title);
  control.replaceChildren(icon(expanded?"narrow":"widen"));
  requestAnimationFrame(()=>{if(!memberWindow&&drawer.open)keepTaskVisible(focusedId)});
};
drawer.oncancel=e=>{e.preventDefault();closeTask()};
$("close").onclick=()=>closeTask();
for(const [key,delta] of [["previous",-1],["next",1]]){
  $(key).onclick=()=>{
    const member=memberView();
    const list=member?teamRounds(data)[member.index]?.tasks:data.tasks;
    const next=list?.[list.findIndex(t=>t.id===focusedId)+delta];
    if(!next)return;
    if(member)openRoundMember(member.index,next.id,member.tab);
    else openTask(next.id);
    if(!$(key).disabled)$(key).focus({preventScroll:true});
  };
}
wide.addEventListener("change",syncRail);
function refreshDetail(){
  const pos=body.scrollTop;
  const anchor=mailAnchor();
  const expanded=Array.from(body.querySelectorAll("details"),n=>n.open);
  const active=document.activeElement;
  const input=active.id==="mailQuery"?[active.selectionStart,active.selectionEnd]:null;
  const details=Array.from(body.querySelectorAll("summary")).indexOf(active);
  drawDetail();
  body.querySelectorAll("details").forEach((n,i)=>{if(i<expanded.length)n.open=expanded[i]});
  if(details>=0)body.querySelectorAll("summary")[details]?.focus({preventScroll:true});
  body.scrollTop=pos;
  restoreMail(anchor);
  if(input&&$("mailQuery")){
    $("mailQuery").focus({preventScroll:true});$("mailQuery").setSelectionRange(...input);
  }else if(active.id==="mailMember")$("mailMember")?.focus({preventScroll:true});
}
function show(run){
  $("blank").hidden=!!run;$("run").hidden=!run;
  if(!run){$("collaborationOpen").hidden=true;leadConversation.close()}
  if(!run){hidePeek();closeMembers(false);records.clear();nextFetch.clear();camera=null;closeTask(false);data=null;$("newRun").hidden=true;$("follow").hidden=false;map=null;effects.sync();signature="";$("blank").textContent="暂无协作记录。下一次 TAL 派工将在这里出现。";return}
  const items=sequences.get(run.id)?.items;
  if(items?.length>1){
    if(mode!=="graph")records.clear();
    else if(!map?.segments||map.segments.some(s=>s.item.id===run.id))records.set(run.id,run);
  }else{records.clear();nextFetch.clear()}
  // A clock checkpoint must not rebuild the graph while the user is dragging
  // or reading a thread. Crossing zero still updates all dispatch controls.
  const snapshot=run.team?{...run,team:{...run.team,elapsed_seconds:undefined,
    remaining_seconds:undefined,expired:teamExpired(run.team)}}:run;
  const stamp=JSON.stringify([snapshot,items?.map(r=>[r.id,r.total,r.title]),collaborationMembers(run).map(r=>r.id)]);
  if(stamp===signature){
    if(run.team){data.team=run.team;showTeamTime(data)}
    hydrateSeries();return;
  }
  const changed=data?.id!==run.id;
  const previousTask=taskById(focusedId);
  if(changed){
    closeMembers(false);
    mailViews.clear();
    if(!batchFocus&&(!data||!items?.some(item=>item.id===data.id))){
      autoFit=requestedZoom===null;zoom=requestedZoom??1;
    }
    requestedZoom=null;
    reviewMemory=null;listTab="tasksTab";
    closeTask(false);message("opNotice","");
    expandedIds.clear();expandAll=false;reading=false;anchorId="";issueOnly=false;
    $("evidence").scrollTop=0;
    $("viewport").scrollTo(0,0);$("timeline").scrollTop=0;
  }
  const previous=data;
  const oldPriority=data&&priority()?.id;
  const oldPos=!changed&&map?.byTask.get(focusedId)?.node?.getBoundingClientRect();
  if(collaborationKey(data)!==collaborationKey(run)){
    collaborationBatchView="";
    collaborationStamp="";
    $("collaborationBranches").replaceChildren();
    $("collaborationStatus").textContent="正在读取团队状态…";
  }
  signature=stamp;data=run;
  const advancing=run.team&&map?.rounds&&(teamRounds(run).length>map.rounds.length||
    run.team.state==="submitted"&&previous?.team?.state!=="submitted");
  const auto=changed||(!reading&&!drawer.open&&(advancing||oldPriority!==priority()?.id&&problems().length));
  effects.transitions(changed?null:previous,run);
  $("meta").replaceChildren(metaPart("folder",run.project),metaPart("clock",date(run.created)),metaPart("hash",run.id.slice(0,8)));
  $("title").textContent=run.title;$("title").title=run.title;
  const done=run.tasks.filter(t=>t.status==="done").length;
  $("ratio").textContent=done+" / "+run.total;
  $("progress").max=run.total||1;$("progress").value=done;
  renderControls();
  if(drawer.open){
    if(focusedId!==outputId&&!taskById(focusedId))closeTask(false);
    else if(focusedId===outputId||memberView()||JSON.stringify(previousTask)!==JSON.stringify(taskById(focusedId))||view==="overview")refreshDetail();
    else taskTools(taskById(focusedId));
  }
  timeline();drawStage();
  if(memberWindow)renderMembers();
  if(mode==="graph"&&auto){
    if(!map?.segments)locate();
    else if(advancing&&!changed&&!map.outside&&map.rounds.length>roundLimit){
      const stage=map.segments.find(s=>s.active);
      camera.x=roundMid(stage,map.rounds.length-roundLimit);
      placeSeries();
    }
  }
  if(auto)alignTimeline(priority()?.id);
  if(oldPos&&drawer.open&&!map?.segments&&map?.byTask.has(focusedId)){
    const pos=map.byTask.get(focusedId).node.getBoundingClientRect();
    $("viewport").scrollBy(pos.left-oldPos.left,pos.top-oldPos.top);
  }
}
function archive(open){
  $("archive").hidden=!open;$("recent").setAttribute("aria-expanded",open);
  if(open){renderHistory();$("search").focus()}
  else $("recent").focus({preventScroll:true});
}
$("recent").onclick=()=>archive($("archive").hidden);
$("dismiss").onclick=()=>archive(false);
document.addEventListener("pointerdown",e=>{
  if(!$("archive").hidden&&!e.target.closest("#archive,#recent"))archive(false);
});
document.addEventListener("keydown",e=>{
  if(e.key!=="Escape")return;
  if(batchDetails.matches(":popover-open"))return;
  if(activityOnly&&!drawer.open){e.preventDefault();setActivityOnly(false);$("activityOnly").focus();return}
  if(!$("archive").hidden){e.preventDefault();archive(false);return}
  if(memberWindow&&(!drawer.open||!$("dock").contains(document.activeElement))){e.preventDefault();closeMembers();return}
  if(drawer.open){e.preventDefault();closeTask()}
  else if(map&&(expandAll||expandedIds.size)){toggleGroups(true);$("groupToggle").focus({preventScroll:true})}
  else if(railVisible())$("railClose").click();
});
function choose(id){
  if(!id)return;
  archive(false);
  history.replaceState(null,"","#run="+id);followLocation();
}
function followLocation(){
  generation++;
  if(batchFocus){batchFocus=null;camera=null}
  const pinned=/^#run=([0-9a-f]{32})$/.exec(location.hash);
  closeTask(false);
  selected=pinned?.[1]||"";setFollow(!pinned);historySig="";signature="";
  if(data?.id===selected){renderHistory();showNewRuns();refresh();return}
  const sameSeries=!!selected&&currentSeries()?.some(r=>r.id===selected);
  requestedZoom=sameSeries&&!autoFit?zoom:null;
  const cached=sameSeries?records.get(selected):null;
  if(cached&&camera)camera.key=null;
  if(cached){renderHistory();show(cached);showNewRuns()}
  else if(data){show(null);$("blank").textContent="正在读取运行记录…"}
  refresh();
}
window.addEventListener("hashchange",followLocation);
$("follow").onclick=()=>{
  if(!following){history.replaceState(null,"",location.pathname);followLocation()}
  else if(selected){generation++;selected=data?.id||selected;setFollow(false);history.replaceState(null,"","#run="+selected)}
};
$("refresh").onclick=refresh;$("search").oninput=renderHistory;
$("expand").onclick=()=>{
  const box=$("timeline");box.hidden=!box.hidden;$("expand").setAttribute("aria-expanded",!box.hidden);
  $("expand").replaceChildren(box.hidden?"展开":"收起",icon(box.hidden?"up":"down"));
  timeline();highlight();alignTimeline(focusedId||priority()?.id);
};
$("expand").append(icon("down"));
document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh()});
setInterval(()=>{if(!document.hidden)refresh()},2000);
setInterval(()=>{
  if(!data?.active||document.hidden||!$("notice").hidden)return;
  updateTime();tickClocks();
  document.querySelectorAll("[data-duration]").forEach(n=>{const t=taskById(n.dataset.duration);if(t)n.textContent=duration(t)});
},1000);
followLocation();
