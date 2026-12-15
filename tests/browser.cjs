const { chromium } = require('playwright');
const path = require('node:path');
const fs = require('node:fs/promises');
const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');

async function verify(browser, file) {
  const p = await browser.newPage({offline:true, viewport:{width:1366,height:768}});
  const errors = [];
  p.on('pageerror',e=>errors.push(String(e)));
  p.on('request',r=>{if (/^https?:/.test(r.url())) errors.push(r.url())});
  const click = id => p.click('#'+id);
  const seek = q => p.evaluate(q=>{opSeek(q);render()},q);
  const read = id => p.textContent('#'+id);
  const download = async id => {
    const [d]=await Promise.all([p.waitForEvent('download'),click(id)]);
    return JSON.parse(await fs.readFile(await d.path(),'utf8'));
  };
  p.setDefaultTimeout(12000);
  await p.goto(pathToFileURL(path.resolve('dist',file)).href);
  await p.waitForSelector('#loading',{state:'hidden'});
  assert.equal(await p.getAttribute('html','lang'), 'en');
  assert.equal(await read('labBtn'), 'Control room');
  assert.equal(await p.evaluate(()=>stations.some(s=>/\p{Script=Han}/u.test(s.name+s.kind))), false);
  assert.deepEqual(await p.evaluate(()=>[stations.length,doorIDs.length,data.leds.length,
    sides.map(s=>s.events.length),sides.map(s=>s.end)]),[204,110,99,[1000,1000],[444.08,283.7]]);
  const phaseTimes=[[0,'IDLE'],[22,'DETECTION'],[22.5,'RECOGNITION'],[23,'RESPONSE'],
    [23.5,'TREATMENT'],[283.7,'IDLE']];
  for(const [q,phase] of phaseTimes) {
    await seek(q);
    assert.equal(await read('phaseBadge'),phase);
  }
  for(const [q,exit] of [[49.5,'E2'],[51,null],[59.5,'E1']]) {
    await seek(q);
    assert.equal(await p.evaluate(()=>lab.commands[66][2]),exit);
  }
  await p.click('[data-block=E1]');
  assert.equal(await p.evaluate(()=>lab.commands.some(r=>r[2]==='E1')),false);
  assert.equal(await p.evaluate(()=>lab.commands[66][2]),'E2');
  for (const e of ['E2','E3','E4']) await p.click('[data-block='+e+']');
  assert.equal(await p.evaluate(()=>lab.commands.some(r=>r[0]===1)),false);
  await click('clearLab');
  await click('cutProbe');
  assert.equal(await p.evaluate(()=>lab.commands[66][3]),'MISSING');
  await click('cutProbe');
  await click('loseAck');
  assert.equal(await read('phaseBadge'),'FAIL_SAFE');
  assert.equal(await p.evaluate(()=>lab.commands.every(r=>!r[0])),true);
  await click('logBtn');
  const snap=await download('exportFrame');
  assert.equal(snap.projected.ack,'TIMEOUT');
  assert.equal(snap.projected.segments[66].sent[2],'E1');
  assert.equal(snap.projected.segments[66].simulatedOutput[0],0);
  assert.equal(snap.present.sensors.length,204);
  assert.ok(snap.present.sensors.every(x=>x.stamp<=snap.time));
  await click('closeHub');
  await click('clearLab');
  await click('abort');
  assert.equal(await read('phaseBadge'),'IDLE');
  assert.equal(await p.evaluate(()=>signal(66)[2]),'E2');
  await click('abort');
  await click('archiveBtn');
  for(const key of ['A','D3','D4']) {
    await p.selectOption('#runPick',key);
    assert.ok((await read('sampleLabel')).startsWith(key+' '));
  }
  assert.equal((await download('train')).status,'NOT_SUBMITTED');
  await click('closeHub');
  await click('systemBtn');
  assert.equal(await p.locator('.layer').count(),5);
  await p.click('[data-link=sensors]');
  for(const f of ['A','S','P']) await p.click('[data-family='+f+']');
  await click('adviceBtn'); await click('advChange');
  assert.deepEqual(await p.evaluate(()=>[adviceFrame(49.5).final[66][2],adviceFrame(51).final[66][0],
    adviceFrame(59.5).final[66][2]]),['E2',0,'E1']);
  await click('advReturn'); await click('buildingBtn');
  await seek(23); await click('ackFire'); await click('floorBtn');
  await click('opInspect');
  for (const n of [0,2,3]) await p.click('[data-tab="'+n+'"]');
  await click('returnOps'); await click('labBtn'); await seek(59.5);
  await p.setViewportSize({width:390,height:844});
  await p.waitForTimeout(200);
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
  await p.close();
  console.log('PASS', file);
}



(async()=>{
  const b=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined});
  try {for (const file of ['index.html','en.html']) await verify(b,file)}
  finally {await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
