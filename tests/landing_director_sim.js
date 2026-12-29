// Run the separate effect director without CS2. The only inputs are numbers.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const template = fs.readFileSync(path.join(__dirname, '../povforge/landing_director.js'), 'utf8');
const pose = n => ({x:50+n,y:-1700,z:141,rX:16,rY:-43,rZ:0,fov:83});
const clips = [{cam:'landing',view:pose(1),id:'smoke',start:100,end:127},
               {cam:'landing',view:pose(2),id:'flash',start:109,end:143}];
const job = {clips, outDir:'shots', demo:'x.dem', setup:[], frameStage:12, tickrate:64,
  seekRetryFrames:50, prerollTicks:20, finishFrames:2, bootFrames:3, loadTimeoutFrames:100, quitWhenDone:true};

function replay(options={}) {
  let notify, onView, tick=-1, playing=false, recording=false, quit=false, current, active;
  const log=[], commands=[], observed=[];
  const events = {clientFrameStageNotify:{on:(_,cb)=>{notify=cb;}}};
  if(!options.unsupported) events.cViewRenderSetupView={on:(_,cb)=>{onView=cb;}};
  const mirv = {
    events, message:m=>log.push(m), isPlayingDemo:()=>playing, getDemoTick:()=>tick,
    getDemoTime:()=>((options.frozenTime && recording ? 100 : tick)+(options.bias||0))/64, isDemoPaused:()=>false,
    exec:cmd=>{
      commands.push(cmd);
      if(cmd.startsWith('playdemo ')){playing=true;tick=1;}
      if(cmd.startsWith('demo_gototick '))tick=Number(cmd.split(' ')[1]);
      if(cmd.startsWith('mirv_streams record name'))active=cmd.split('/').at(-1).replace('"','');
      if(cmd==='mirv_streams record start'){assert.ok(current);recording=true;}
      if(cmd==='mirv_streams record end')recording=false;
      if(cmd==='quit')quit=true;
    }
  };
  new Function('mirv',template.replace('__POVFORGE_JOB__',JSON.stringify({...job,...options.job})))(mirv);
  for(let n=0;n<500 && !quit;n++) {
    if(playing && !(options.stall && recording))tick++;
    if(onView && !options.missing && !(options.loss && recording)) current=onView({});
    notify({curStage:12,isBefore:false});
    if(recording)observed.push([active,tick,current]);
  }
  assert.ok(quit,'release the game even after an unavailable camera');
  assert.ok(!recording);
  return {observed,commands,log:log.join('')};
}

const ok=replay();
assert.equal(ok.observed.length,27+34);
for(const clip of clips){
  const frames=ok.observed.filter(([active])=>active===clip.id);
  assert.equal(frames.length,clip.end-clip.start);
  assert.deepEqual(frames.map(r=>r[1]),Array.from({length:frames.length},(_,i)=>clip.start+i));
  assert.ok(frames.every(r=>JSON.stringify(r[2])===JSON.stringify(clip.view)));
}
assert.equal(ok.commands.filter(c=>c==='spec_mode 4').length,2);
assert.ok(ok.commands.includes('cl_drawhud_force_radar -1'));
assert.ok(!ok.commands.some(c=>c.startsWith('spec_player')));
assert.match(ok.log,/END flash tick=143.000 why=end_tick/);
for (const test of [{unsupported:true},{missing:true},{job:{clips:[{...clips[0],cam:'pov'}]}}]){
  const failure=replay(test);
  assert.equal(failure.observed.length,0);
  assert.match(failure.log,/ERROR landing/);
}
// The integer frame clock can be slightly ahead of the recorded demo time.
const fractional=replay({bias:-.25});
assert.match(fractional.log,/END smoke tick=127[.]750 why=end_tick/);
const early=replay({job:{clips:[{...clips[0],start:1,end:42},clips[1]]}});
assert.match(early.log,/END smoke tick=42[.]000 why=end_tick/);
assert.match(early.log,/END flash tick=143[.]000 why=end_tick/);
const lost=replay({loss:true});
assert.match(lost.log,/why=camera_error/);
assert.doesNotMatch(lost.log,/why=end_tick/);
for(const options of [{stall:true},{frozenTime:true}]){
  const stalled=replay(options);
  assert.match(stalled.log,/why=camera_error/);
  assert.match(stalled.log,/ERROR landing .*stalled/);
  assert.doesNotMatch(stalled.log,/why=end_tick/);
}
console.log('Landing director: overlapping seeks, exact clocks, observer changes and failure paths passed.');
