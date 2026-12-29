'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const {internal,visiblePage} = require('../swarm-visibility.cjs');
const run = path.resolve(__dirname,'../tal-swarm-runs','a'.repeat(32));
const actor={cwd:run+'/.team/A_metrics'};
const regular={cwd:path.resolve(run,'../../../..'),name:'A_metrics'};
for(const suffix of ['/.team/A_metrics','/.team/a@repair','/.owner'])assert(internal({cwd:run+suffix}));
for(const t of [regular,{}, {cwd:run},{cwd:run+'/.team'},{cwd:run+'/.owner/research'}, {cwd:run+'/foo'}])assert(!internal(t));
(async()=>{
  const seen=[];
  const r=await visiblePage(async cursor=>cursor?{data:[actor,regular],nextCursor:'second'}:{data:[actor],nextCursor:'first'},null,t=>seen.push(t));
  assert.deepEqual(r.data,[regular]);
  assert.equal(r.nextCursor,'second');
  assert.equal(seen.length,3);
  console.log('worker directories, normal chats, routing and cursor checks passed');
})();
