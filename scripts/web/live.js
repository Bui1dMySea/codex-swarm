// A series owns the navigation entry. Only explicitly paired runs share a canvas.
export function catalog(rows){
 const groups=new Map(),batches=new Map();
 for(const r of [...rows].sort((a,b)=>b.created-a.created)){
  const pair=r.collaboration_id&&[r.scope,r.collaboration_id,!!r.lead_chat_enabled];
  const key=JSON.stringify(pair||[r.id]);
  const series=JSON.stringify([r.scope,r.series||key]);
  if(!groups.has(series))groups.set(series,{id:series,name:r.series||r.title,project:r.project,batches:[]});
  const group=groups.get(series);
  if(!batches.has(key)||batches.get(key).runs.length>=(r.lead_count||2)){
   const b={id:r.id,runs:[],group};
   batches.set(key,b);group.batches.push(b)
  }
  const b=batches.get(key);
  if(b.group!==group){
   group.batches.push({id:r.id,runs:[r],group});continue
  }
  b.runs.push(r)
 }
 for(const group of groups.values()){
  for(const b of group.batches){
   b.runs.sort((a,b)=>a.created-b.created||a.id.localeCompare(b.id));
   b.created=b.runs.at(-1).created;
   b.active=b.runs.some(r=>r.active);b.end=b.runs.every(r=>r.closed);
   b.terminated=b.runs.every(r=>r.terminated);
   b.total=b.runs.reduce((n,r)=>n+r.total,0);
   b.title=b.runs.map(shortTitle).join(' · ');
  }
  group.current=group.batches.find(b=>b.active)||group.batches[0];
  group.active=group.batches.some(b=>b.active);
  group.created=group.batches[0].created;
 }
 return [...groups.values()]
}
const shortTitle=r=>r.title.split('｜').at(-1);
export async function readJSON(path,headers={},cancel){
 const timeout=AbortSignal.timeout(10000);
 const signal=cancel&&AbortSignal.any?AbortSignal.any([timeout,cancel]):timeout;
 const res=await fetch(path,{headers,signal});
 if(!res.ok)throw Error(path+' HTTP '+res.status);
 return res.json()
}
// Only a sealed run is safe to show immediately without checking for new work.
const snapshots=new Map();
export function cachedRuns(batch){
 const runs=batch.runs.map(meta=>snapshots.get(meta.id));
 if(!batch.end||runs.some((r,i)=>!r||r.scope!==batch.runs[i].scope||r.collaboration_id!==batch.runs[i].collaboration_id))return null;
 for(const r of runs){snapshots.delete(r.id);snapshots.set(r.id,r)}
 return runs
}
export async function loadRuns(batch,previous=[],cancel){
 const filling=previous.some(r=>r.preview);
 return Promise.all(batch.runs.map(async meta=>{
  const old=previous.find(r=>r.id===meta.id);
  if(filling&&old&&!old.preview)return old;
  const headers=old&&!old.preview?{'X-Mail-Cursor':old.cursor,'X-Scene-Revision':old.revision}:
   !old&&batch.end?{'X-Scene-Preview':'1'}:{};
  const data=await readJSON('/api/scene/'+meta.id,headers,cancel);
  if(data.unchanged&&old)return old;
  if(data.id!==meta.id||data.scope!==meta.scope||data.collaboration_id!==meta.collaboration_id||data.offset&&data.offset!==old?.messages.length)throw Error('运行或消息范围已变化');
  if(data.offset)data.messages=old.messages.concat(data.messages);
  if(data.closed&&!cancel?.aborted){
   snapshots.set(data.id,data);
   if(snapshots.size>12)snapshots.delete(snapshots.keys().next().value)
  }
  return data
 }))
}
// Stable routing IDs stay separate from the user-facing assignment.
function assignmentName(t){
 const task=(t.task||'').trim();
 const explicit=task.match(/^【([^【】\n]{2,8})】/u);
 if(explicit)return explicit[1];
 if(!/^[A-E]\d+$/.test(t.id))return '';
 const roles=[[/抽样偏差与再加权/,'抽样校准'],[/跨日切分与学情穿越/,'时序审计'],
  [/分片恢复、幂等/,'断点恢复'],[/候选改进的归因/,'收益归因'],
  [/训练目标与基线可比性/,'基线复核'],[/排序改进方法与消融/,'排序优化']];
 return roles.find(([pattern])=>pattern.test(task.split('。')[0]))?.[1]||'';
}
const aliases={panel:'样本审核',groups:'数据分组',metrics:'指标验证',stats:'统计分析',audit:'数据审核',publish:'发布检查',render:'特征处理',arch:'模型结构',supervision:'训练样本',trainer:'模型训练',scorer:'模型打分',decision:'版本评估',builder:'开发',checker:'独立核验',reviewer:'复核'};
// A lead can take over the work while the original attempt remains failed.
function takeover(run,task){
 if(task.mode!=='alert'||task.status!=='failed'||run.team.lead!=='astra')return;
 const order=run.decisions.filter(d=>d.to.includes(task.id)).at(-1);
 if(!order)return;
 for(const d of [...run.decisions].reverse()){
  if(d.number<=order.number)break;
  if(d.source!=='lead'||!d.reason)continue;
  const ids=run.tasks.filter(t=>d.reason.split(/[^A-Za-z0-9_-]+/).includes(t.id));
  if(ids.length!==1||ids[0].id!==task.id)continue;
  if(/(?:^|[。；，、\s])(?:(?:训练|任务|实验|工作|评估)?由(?:我|负责人)(?:亲自)?(?:执行|接手|接管|承担)|(?:我|负责人)(?:已|亲自|已亲自)?(?:接手|接管))/.test(d.reason))
   return {at:d.at,reason:d.reason}
 }
}
function leadMode(r,members){
 if(r.lead_mode!=='ready'||r.team.lead!=='astra')return r.lead_mode;
 const last=r.decisions.at(-1), scheduler=r.team.research_status?.scheduler;
 if(last?.action==='handoff')return 'submitted';
 if(last?.action==='wait'&&scheduler?.number===last.number){
  if(scheduler.state==='blocked')return 'alert';
  if(scheduler.state==='waiting')return scheduler.kind==='data'?'dataWait':'waiting';
 }
 if(members.some(m=>m.mode==='active'))return 'delegated';
 if(members.some(m=>m.mode==='alert'))return 'alert';
 return r.lead_mode;
}
const discussionLabel=k=>({idea:'想法',challenge:'质疑',evidence:'补证',response:'回应'})[k]||'';
function poolScene(batch,r){
 const entries=Object.entries(r.agents), leads=entries.filter(([,a])=>!a.owner);
 const ids=new Map([['root','root']]);
 leads.forEach(([id],i)=>ids.set(id,'L'+i));
 for(const [id,a] of entries)if(a.owner)ids.set(id,ids.get(a.owner)+'.'+id);
 const name=id=>r.agents[id]?.name||id;
 const mode=a=>a.state==='retired'?'retired':r.closed?'end':r.paused&&a.state!=='running'?'paused':
   ({running:'active',handoff:'submitted',wait:'waiting',blocked:'alert',uncertain:'alert'})[a.state]||a.state;
 const teams=leads.map(([key,a])=>{
   const id=ids.get(key);
   const members=entries.filter(([,b])=>b.owner===key).map(([mid,b])=>{
     const requests=Object.values(r.requests).filter(x=>x.to===mid);
     return {id:ids.get(mid),group:id,name:b.name,owner:a.name,ownerId:key,work:b.goal,task:b.goal,activity:r.activity?.[mid],tests:{total:0},
       requested:requests.map(x=>name(x.src)+' · '+x.text),meter:r.sessions[mid],mode:mode(b),finding:b.result,
       progress:b.waiting?'等待 '+name(b.waiting):'',error:typeof b.feedback==='string'?b.feedback:'',
       status:b.state==='uncertain'?'uncertain':b.result?'done':b.state,
       membership:b.state==='retired'?{released:true,reason:b.handover}:null}
   });
   return {id,key:r.id,leadName:a.name,mode:mode(a),meter:r.sessions[key],title:a.goal,goal:a.goal,members,activity:r.activity?.[key],
     dispatch:[],closed:r.closed,terminated:r.terminated,state:a.state,active:a.state==='running',conclusion:a.result}
 });
 const receipt=m=>m.delivered?'已交付':m.executing?'已开工':m.accepted?'已接单':m.received?'已送达':m.queued?'已发送':'';
 const messages=r.messages.map(m=>[r.id+':'+m.id,ids.get(m.sender),ids.get(m.to),m.at,m.text,
   [discussionLabel(m.kind)||({request:'协作请求',hire:'创建成员',decline:'拒绝',resolve:'裁决',finish:'交付',handoff:'研究结论',block:'阻塞'})[m.kind],receipt(m)].filter(Boolean).join(' · '),m.kind==='hire']);
 // Project the original public plan without changing the mailbox cursor or study references.
 for(const [key,a] of leads){
   const text=[...new Set([r.goal,a.goal].filter(Boolean))].join('\n\n');
   messages.push([r.id+':dispatch:'+key,'root',ids.get(key),r.created,text,'创建负责人',true]);
 }
 const isLead=id=>r.agents[id]?.owner===null;
 const peerCount=r.messages.filter(m=>isLead(m.sender)&&isLead(m.to)).length;
 const deliveries=r.messages.filter(m=>m.kind==='handoff').length;
 const revisions=(r.study?.history||[]).map(v=>{
   const source=v.note?r.notes[v.note-1]:r.messages[Number(v.message)-1];
   const mark=r.study.withdrawals?.[v.number];
   const text=(mark?'原作者已标记失效 · '+mark.reason+'\n\n':'')+(source?.text||'');
   return {...v,name:name(v.author),current:r.study[v.field].includes(v.number),text}
 });
 return {pool:true,consumption:r.consumption,materials:r.materials,workflow:r.workflow,revisions,peerCount,deliveries,capacity:r.capacity??50,notes:(r.notes||[]).map(n=>({...n,author:ids.get(n.sender)})),preview:r.preview,title:batch.group.name,name:batch.title,teams,messages,end:r.closed,active:r.active,
  terminated:r.terminated,pauseLabel:r.paused&&!r.closed?'已暂停':'',goal:r.goal,findings:teams.filter(t=>t.conclusion).map(t=>t.leadName+' · '+t.conclusion)}
}
export function normalize(batch,runs){
 if(runs[0]?.pool)return poolScene(batch,runs[0]);
 const teams=[],messages=new Map(),byRun=new Map(),findings=[];
 const allNames=runs.flatMap(r=>r.tasks.map(t=>t.id));
 const twin=runs.length>1;
 for(const [i,r] of runs.entries()){
  const group=String.fromCharCode(65+i),lead=r.team.lead==='astra'?group:'root';
  byRun.set(r.id,lead);
  const member=id=>group+'.'+id;
  const who=id=>id==='@owner'?'root':id==='astra'||id==='@lead'?lead:member(id);
  // Stable IDs own permissions and history. Only a lead or the member can set its label.
  const profiles=new Map();
  const decode=text=>/^【([\p{L}\p{N}·_-]{2,10})】([^\n]{1,160})/u.exec(text||'');
  for(const m of r.messages){
   const key=m.sender==='astra'?m.to:m.sender;
   const match=decode(m.text);
   if(match&&m.at>=(profiles.get(key)?.at||0))profiles.set(key,{name:match[1],goal:match[2],at:m.at});
  }
  for(const t of r.tasks){
   const match=(t.progress||"").split("\n").map(decode).find(Boolean);
   if(match)profiles.set(t.id,{name:match[1],goal:match[2]});
  }
  const labels=r.tasks.map(t=>profiles.get(t.id)?.name||assignmentName(t));
  const members=r.tasks.map((t,index)=>{
   const duplicate=allNames.indexOf(t.id)!==allNames.lastIndexOf(t.id);
   const role=labels[index];
   const label=role?(labels.indexOf(role)!==labels.lastIndexOf(role)?role+' · '+t.id:role):duplicate?group+' · '+t.id:t.id;
   const transfer=t.membership?.released||t.mode==='end'?null:takeover(r,t);
   return {...t,transfer,mode:t.membership?.released?'retired':transfer?'ready':t.mode,group:lead,id:member(t.id),name:label,roleName:role?'':aliases[t.id.replace(/^[AB]_/,'')]||'',
     finding:t.brief?.finding,work:profiles.get(t.id)?.goal||[...r.messages].reverse().find(m=>m.sender==='astra'&&m.to===t.id&&m.id?.startsWith('astra:lead_'))?.text.split('\n')[0]||t.brief?.work||t.task,slow:r.team.slow_replies?.[t.id]}
  });
  const dispatch=r.decisions.map(d=>({...d,id:d.number,to:d.to.map(member)}));
  const title=shortTitle(r);
  const leadName=r.team.goal?.match(/^【([^【】\n]{2,12})】/u)?.[1]||
   r.team.goal?.match(/^你是([\p{Script=Han}]{2,8})[。。，,]/u)?.[1]||
   (/真实增量和飞轮|真实日更与飞轮交付/.test(title)?'星河':/日内排序自主研究|突破User GAUC/.test(title)?'知衡':(r.team.meter?.model?.endsWith('-luna')?'Luna ':['sol','gpt-6.2-sol'].includes(r.team.lead_model)?'Sol ':'Astra ')+group);
  const agenda=r.team.agenda;
  for(const n of agenda?.discussion||[]){
   if(n.to)continue;
   const id=r.id+':topic:'+n.member+':'+n.number;
   messages.set(id,[id,member(n.member),lead,n.at,n.text,discussionLabel(n.kind)])
  }
  teams.push({id:lead,key:r.id,meter:r.team.meter,agenda,title,leadName,mode:leadMode(r,members),goal:r.team.goal||title,acceptance:r.team.acceptance,
    roster:r.team.roster,study:r.team.research_status,latest:r.team.latest_report,members,dispatch,closed:r.closed,terminated:r.terminated,active:r.active,state:r.team.state,conclusion:r.conclusion});
  if(r.conclusion&&!r.terminated)findings.push((twin?leadName+' · ':'')+r.conclusion);
  for(const m of r.messages){
   const id=r.id+':'+m.id;
   const action=m.discussion?discussionLabel(m.discussion):m.agreement_kind?'提议':m.agreement_reply==='accepted'?'已接受':m.agreement_reply==='declined'?'已拒绝':'';
   messages.set(id,[id,who(m.sender),who(m.to),m.at,m.text,action])
  }
 }
 for(const r of runs)for(const m of r.dialogue){
  const a=byRun.get(m.sender),b=byRun.get(m.to),id='lead:'+m.id;
  if(a&&b&&a!==b)messages.set(id,[id,a,b,m.at,m.text,discussionLabel(m.discussion)||'Astra'])
 }
 for(const g of teams){
  if(g.agenda)g.debate=[...messages.values()].filter(m=>['想法','质疑','补证','回应'].includes(m[5])&&([m[1],m[2]].includes(g.id)||m[1].startsWith(g.id+'.'))).sort((a,b)=>b[3]-a[3])
 }
 const end=runs.every(r=>r.closed);
 const open=runs.filter(r=>!r.closed);
 const paused=open.filter(r=>r.paused);
 const pauseLabel=!paused.length?'':paused.length<open.length?'部分暂停':
   paused.some(r=>r.active)?'已暂停派工 · 收尾中':'已暂停';
 return {preview:runs.some(r=>r.preview),title:batch.group.name,name:batch.title,teams,messages:[...messages.values()],end,pauseLabel,terminated:runs.every(r=>r.terminated),
   active:runs.some(r=>r.active),findings,goal:twin?batch.title:teams[0].goal,
   review:teams.some(t=>(t.id==='root'&&t.mode==='active')||t.study?.notification?.state==='started')}
}
