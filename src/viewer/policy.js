// Advisory logic uses the sensor archive up to the requested instant and a static map.
// Original lamp instructions are read only by the comparison UI, never the solver.
const planNet=__POLICY__,topology=planNet.xy,adjacent=topology.map(()=>[]);
for(let [u,v] of planNet.edges){
 let len=Math.hypot(topology[u][0]-topology[v][0],topology[u][1]-topology[v][1]);
 // Reverse search. Apply the eastbound constraint before allocating exits.
 const x=(topology[u][0]+topology[v][0])/2,y=(topology[u][1]+topology[v][1])/2;
 const east=x>175.5&&x<197.2&&y>39.8&&y<44.7;
 if(!east||topology[v][0]<=topology[u][0])adjacent[u].push([v,len]);
 if(!east||topology[u][0]<=topology[v][0])adjacent[v].push([u,len])
}
let advising=false,advice=null,advLamp=26,advHorizon=15,disabledProbe=-1,adviceCache=new Map(),eventKey='',currentAdvPath=[];
const adviceNames={PRE:'Waiting for alert',DONE:'Floor evacuated',FIRE:'Fire zone entrance blocked',MISSING:'Missing sensor data, green off',UNMAPPED:'Unverified LED mapping',TRANSVERSE:'LED and route misaligned',UNREACHABLE:'No confirmed path to an exit',BLOCK:'Limit exceeded, segment closed',FORECAST:'Limit forecast, guidance paused',SETTLE:'Waiting for a stable direction',HOLD:'East corridor is one-way',QUEUE:'Crowded downstream, route still open',RISK:'Downstream smoke raises route cost',GUIDE:'Clear route to exit'};
function advSensors(q,only=-1,config=null){
 const at=nodeIndices(q),L=net.limits;
 const history=Array.from({length:10},(_,k)=>nodeIndices(Math.max(0,q-k)));
 return stations.map((n,i)=>{
  if(i===(config?config.offline:disabledProbe)||only>=0&&only!==i)return null;
  let g=networks[n.type];
  if(history.some(h=>h[g.clock]<0))return null;
  let now=nodeReading(i,...at),v=now.values;
  let clock=[sides[1].times,sootData.sides[1].times,net.ct][g.clock],stamp=clock[at[g.clock]];
  if(!Number.isFinite(stamp)||stamp>q||q-stamp>1.5)return null;
  let trend=[],smooth=[],readings=history.map(h=>nodeReading(i,...h).values);
  for(let f of g.fields){
   const arr=readings.map(v=>v[f]);
   if(f===8){smooth[f]=v[f];continue}
   if(!arr.every(Number.isFinite))return null;
   let recent=(arr[0]+arr[1]+arr[2]+arr[3]+arr[4])/5,old=(arr[5]+arr[6]+arr[7]+arr[8]+arr[9])/5;
   smooth[f]=recent;
   const estimate=v[f]+(recent-old)/5*(config?config.horizon:advHorizon);
   trend[f]=clamp(estimate,0,f===1?30:(f===5||f===9)?100:1e6)
  }
  let risk=0,hard=false,pred=false;
  if(n.type==='A'){
   hard=v[2]>=L.co||v[0]>=L.heat||v[1]<=L.vis;
   pred=trend[2]>=L.co||trend[0]>=L.heat||trend[1]<=L.vis;
   risk=Math.max(v[2],trend[2])/L.co+Math.max(0,Math.max(v[0],trend[0])-20)/40+Math.max(0,1-Math.min(v[1],trend[1])/20)
  }else if(n.type==='S'){
   risk=Math.max(v[5],trend[5])/20+Math.max(v[9],trend[9])/10
  }else{
   risk=Math.max(0,smooth[7]-.7)*.33+(now.state===2?.5:0)
  }
  return {v,trend,smooth,risk,hard,pred,stamp,state:now.state,flags:now.flags}
 })
}
function solveAdvice(q,config){
 const sensors=advSensors(q,-1,config),N=topology.length;
 const cost=new Float64Array(N).fill(Infinity),parent=new Int32Array(N).fill(-1),goal=new Int8Array(N).fill(-1),rate=new Float64Array(N),closed=new Array(N);
 for(let i=0;i<N;i++){
  const ids=planNet.stations[i],a=sensors[ids[0]],s=sensors[ids[1]],p=sensors[ids[2]];
  if(a?.hard){closed[i]='BLOCK';continue}
  if(!a||!s||!p){closed[i]='MISSING';continue}
  if(a.pred){closed[i]='FORECAST';continue}
  rate[i]=(1+2.6*a.risk+1.2*s.risk+p.risk)/planNet.walk
 }
 const heap=[];
 function push(u,d){
  let i=heap.length;
  while(i){let p=(i-1)>>1;if(heap[p][1]<=d)break;heap[i]=heap[p];i=p}
  heap[i]=[u,d]
 }
 function pop(){
  let min=heap[0],end=heap.pop();
  if(heap.length){
   let j=0;while(2*j+1<heap.length){
    let a=2*j+1;if(a+1<heap.length&&heap[a+1][1]<heap[a][1])a++;
    if(heap[a][1]>=end[1])break;heap[j]=heap[a];j=a
   }heap[j]=end
  }return min
 }
 const wait=planNet.sinks.map((u,e)=>{
  if(closed[u]||config?.blocked.has(E[e]))return null;
  let p=sensors[planNet.stations[u][2]],delay=p.smooth[6]/planNet.cap[e];
  cost[u]=delay;goal[u]=e;push(u,delay);return delay
 });
 while(heap.length){
  const [u,d]=pop();if(d>cost[u])continue;
  for(let [v,len] of adjacent[u]){
   if(closed[v])continue;
   let next=d+len*(rate[u]+rate[v])*.5;
   if(next<cost[v]){parent[v]=u;cost[v]=next;goal[v]=goal[u];push(v,next)}
  }
 }
 const lamps=data.leds.map((lamp,i)=>{
  let n=planNet.anchors[i],e=goal[n],g=e>=0?E[e]:null;
  let no=(reason,state=0)=>[state,0,null,reason];
  if(q<22)return no('PRE');
  if(planNet.fixed.includes(i+1))return no('FIRE',2);
  if(q>=DONE)return no('DONE');
  if(n<0||planNet.invalid.includes(i+1))return no('UNMAPPED');
  if(closed[n])return no(closed[n],closed[n]==='BLOCK'?2:0);
  if(!g)return no('UNREACHABLE');
  let j=n;
  for(let k=0;k<16&&parent[j]>=0;k++)j=parent[j];
  let [x,y]=topology[n],u=topology[j][0]-x,v=topology[j][1]-y;
  let a=lamp.b[0]-lamp.a[0],b=lamp.b[1]-lamp.a[1],dot=(a*u+b*v)/(Math.hypot(a,b)*Math.hypot(u,v)||1);
  if(Math.abs(dot)<=.5)return no('TRANSVERSE');
  const sign=dot>0?1:-1;
  let crowded=false,smoky=false;
  for(let j=n;j!==-1;j=parent[j]){
   let [a,s,p]=planNet.stations[j];
   crowded||=sensors[p].state===2;
   smoky||=sensors[s].state>0||sensors[a].state===1
  }
  return [1,sign,g,crowded?'QUEUE':smoky?'RISK':'GUIDE']
 });
 return {lamps,parent,cost,closed,goal,wait,sensors,q}
}
function adviceFrame(q,config=null){
 const cache=config?.cache??adviceCache;
 let stamp=q>=DONE?DONE:Math.floor(q*2+1e-7)/2;
 function raw(a){
  if(!cache.has(a)){
   if(cache.size>=40)cache.delete(cache.keys().next().value);
   cache.set(a,solveAdvice(a,config))
  }
  return cache.get(a)
 }
 const r=raw(stamp);
 if(r.final)return r;
 let window=[];
 for(let j=1;j<=6&&stamp-j*.5>=22;j++)window.push(raw(stamp-j*.5));
 r.final=r.lamps.map((x,i)=>{
  if(x[0]!==1)return x;
  // Demand three seconds of stable suggestions after any change; never hold an unsafe green.
  if(window.some(o=>o.lamps[i][0]!==1||o.lamps[i][1]!==x[1]||o.lamps[i][2]!==x[2]))return [0,0,null,'SETTLE'];
  if(i>=26&&i<40&&x[1]!==1)return [0,0,null,'HOLD'];
  return x
 });
 return r
}
function previewSignal(i){return operating&&lab.active?lab.commands[i]:operating&&advising?advice.final[i]:signal(i)}

function adviceMode(on){
 if(on)lab.leave();
 if(on===advising)return;
 advPin=-1;advTargets=[];
 if(on)networkMode(false);
 advising=on;
 $('policyRail').hidden=!on;$('rail').hidden=on;
 pick('.opbody').classList.toggle('advisory',on);
 $('adviceBtn').classList.toggle('active',on);
 $('pinTip').hidden=true;nodePoints=[];hoverNode=-1;
 if(on){
  if(!showFloor||sceneMode==='auto'){opScene('floor');opFlat=true}
  sceneMode='floor';manualProjection=opFlat;highlightLamp=false
 }else{
  selected=advLamp;$('opLamp').value=selected;readingKey=''
 }
 resetAdvice()
}
function resetAdvice(off=-1){
 disabledProbe=off;adviceCache.clear();eventKey='';requestDraw()
}
function setAdvLamp(i){
 advPin=-1;
 advLamp=i;$('advSelect').value=i;
 if(disabledProbe!==-1)resetAdvice();
 eventKey='';requestDraw()
}
function setupAdvice(){
 function example(i,q){
  advHorizon=15;$('horizon').value='15';setAdvLamp(i);resetAdvice();
  opSeek(q);floorDimension(true);preset3('iso');$('quickView').value='iso'
 }
 $('advExample').onclick=()=>example(3,116.5);
 $('advChange').onclick=()=>example(66,59.5);
 $('advVerify').onclick=()=>opSeek(advice.q+advHorizon);
 $('advSelect').innerHTML=data.leds.map(({id},j)=>'<option value="'+j+'">'+id+'</option>').join('');
 $('advSelect').value=advLamp;
 $('advSelect').onchange=e=>setAdvLamp(+e.target.value);
 $('advOpen').onclick=()=>{setAdvLamp(selected);adviceMode(true)};
 $('adviceBtn').onclick=()=>adviceMode(!advising);
 $('advReturn').onclick=()=>adviceMode(false);
 $('advFocus').onclick=()=>{let {a,b}=data.leds[advLamp];setCam((a[0]+b[0])/2,(a[1]+b[1])/2,3.2);$('quickView').value='free';requestDraw()};
 $('horizon').onchange=e=>{advHorizon=+e.target.value;resetAdvice(disabledProbe)};
 $('advFail').onclick=()=>resetAdvice(disabledProbe===-1?planNet.stations[planNet.anchors[advLamp]][0]:-1);
 $('advDiff').onclick=()=>{
  const z=advice.final;
  for(let k=1;k<=z.length;k++){
   let i=(advLamp+k)%z.length;
   if(different(i)){setAdvLamp(i);preset3('iso');$('quickView').value='iso';break}
  }
 };
 $('advRules').onclick=()=>{
 const L=net.limits;
 dialog('LED Advisor · Decision rules','<h3>01  Sensor playback</h3><p>The advisor reads available data every 0.5 s. Air, smoke and crowd sensors are matched along walkable corridors. Classroom sensors are for observation only. Wall sensors at 1.5 m use the FDS slice at about 1.42 m. Smoke comes from ceiling and 1.5 m indices. Crowds come from recorded tracks. Missing data or readings older than 1.5 s suspend affected guidance. A simulated outage ends when you switch segments or exit.</p>'+
 '<h3>02  Local trends</h3><p>Sample once per second. Subtract the preceding five-sample mean from the most recent five-sample mean and divide by 5 s. Add this rate times the forecast horizon to the current reading. The calculation does not use future records. Smoke is a relative index. Crowd cost uses recent mean density and current congestion.</p>'+
 '<h3>03  Routes and exits</h3><p>The model excludes a 4 m buffer around the fire and allows for body radius. A segment closes if CO ≥ '+L.co+' ppm, temperature ≥ '+L.heat+' °C or visibility ≤ '+L.vis+' m. A forecast breach turns green off early. The model assumes doors can open. It selects the lowest-cost route to a reachable exit. Walking time uses '+planNet.walk+' m/s and is weighted by air hazards, smoke and congestion. Exit delay is the mean nearby count divided by assumed throughput. It does not measure actual queue clearance. Reachable exits vary by location.</p>'+
 '<h3>04  Advice versus recorded commands</h3><p>The original alert and finish times apply. Fire entrances remain red. A green arrow requires a path to an exit and alignment with the LED segment. Segments 027–040 are eastbound only. After a change, direction and exit must stay stable for 3 s before green returns. Differences count color or direction only. Dashes show the selected path. Each LED is evaluated separately. The study uses recorded people and doors and has no field validation.</p>')
 }
}
function different(i){
 let x=advice.final[i],s=signal(i);return s[0]!==x[0]||x[0]===1&&s[1]!==x[1]
}
function updateDecision(){
 const r=advice,q=r.q,n=planNet.anchors[advLamp],ids=planNet.stations[n],a=r.final[advLamp],arch=signal(advLamp);
 let counts=[0,0,0],diff=0;
 r.final.forEach((x,i)=>{counts[x[0]]++;if(different(i))diff++});
 writeOp('advCounts','Green '+counts[1]+'  /  Red '+counts[2]+'  /  Off '+counts[0]);
 writeOp('advClock',fixed(q,1)+' s · Step 0.5 s');
 writeOp('advDiff','Changes vs. replay: '+diff+' ›');$('advDiff').disabled=!diff||disabledProbe!==-1;
 let rows='<div><span>Sensor</span><span>Metric</span><span>Current</span><span>'+(advHorizon?'+'+advHorizon+' s':'Current')+'</span></div>';
 for(let [k,f,title] of [[0,2,'CO ppm'],[0,0,'Temp °C'],[0,1,'Visibility m'],[1,5,'Ceiling smoke %'],[1,9,'Smoke at 1.5 m %'],[2,7,'People/m²']]){
  let id=ids[k],z=r.sensors[id];
  const cell=(v,alert)=>'<strong'+(alert?' style="color:#ff936e"':'')+'>'+(v==null?'—':fixed(v,precision[f]))+'</strong>';
  const L=net.limits,forecast=z?.trend[f];
  const alert=f===0?forecast>=L.heat:f===1?forecast<=L.vis:f===2?forecast>=L.co:f===5?forecast>=5:f===7?forecast>=L.dense:false;
  rows+='<div><span>'+stations[id].id+'</span><span>'+title+'</span>'+cell(z?.v[f],z?.flags[f]>=2)+cell(forecast,alert)+'</div>'
 }
 opHTML('advMeasures',rows);
 const p=r.sensors[ids[2]];
 writeOp('advSource',disabledProbe!==-1?stations[disabledProbe].id+' offline (test)':p?'Zone: '+p.v[6]+' people · '+networks.P.labels[p.state]:'Crowd data missing');
 writeOp('advFail',disabledProbe===-1?'Test sensor outage':'Reconnect');
 $('advFail').setAttribute('aria-pressed',disabledProbe!==-1);
 $('advVerify').hidden=!(advHorizon&&q+advHorizon<=DONE&&a[3]==='FORECAST');
 let check=advHorizon?'Gathering readings':'Forecast off';
 if(advHorizon&&q>=advHorizon+10){
  const earlier=advSensors(q-advHorizon,ids[0])[ids[0]],now=r.sensors[ids[0]];
  if(earlier&&now){
   const prior=earlier.trend[1],vis=now.v[1];
   const miss=prior<=net.limits.vis&&vis>net.limits.vis?' · False alarm':prior>net.limits.vis&&vis<=net.limits.vis?' · Miss':'';
   check='Visibility forecast '+advHorizon+' s ago: '+fixed(prior,1)+' m · Now '+fixed(vis,1)+' m'+miss
  }else check='Offline, no comparison'
 }
 writeOp('advBacktest',check);
 $('advBacktest').style.color=/False alarm|Miss/.test(check)?'#ffac71':'';
 currentAdvPath=[];
 let distance=0,e=a[0]===1?r.goal[n]:-1,jams=new Set(),worst=null;
 if(e>=0)for(let u=n;u>=0;u=r.parent[u]){
  let pt=topology[u],last=currentAdvPath.at(-1);
  if(last)distance+=Math.hypot(pt[0]-last[0],pt[1]-last[1]);
  currentAdvPath.push(pt);
  let [air,sm,flow]=planNet.stations[u];
  if(r.sensors[flow].state===2)jams.add(flow);
  for(let i of [air,sm])if(!worst||r.sensors[i].risk>worst.risk)worst={i,risk:r.sensors[i].risk}
 }
 writeOp('advCost',e>=0?E[e]+' · '+fixed(distance,1)+' m · Jam points: '+jams.size:'No direction');
 let risk=worst&&worst.risk>.01?'Watch '+stations[worst.i].id:'Low smoke';
 writeOp('advRoute',(e>=0?risk:adviceNames[a[3]])+' · Exit delay estimates');
 opHTML('advExits',r.wait.map((v,i)=>'<div class="'+(e===i?'chosen':'')+'"><small>'+E[i]+' </small><strong>'+(v==null?'Hold':fixed(v,1)+' s')+'</strong></div>').join(''));
 const tile=(name,s)=>'<div><small>'+name+'</small><strong style="color:'+['#bacede','#64e9ac','#ff8283'][s[0]]+'">'+label(s)+(s[2]?' '+s[2]:'')+'</strong></div>';
 opHTML('advDecision',tile('Original',arch)+tile('Advice',a));
 let why=adviceNames[a[3]];
 if(['FORECAST','BLOCK'].includes(a[3])){
  const L=net.limits,v=r.sensors[ids[0]][a[3]==='BLOCK'?'v':'trend'];
  why=stations[ids[0]].id+' '+(a[3]==='BLOCK'?'Current ':'Forecast: ')+(v[1]<=L.vis?'Visibility ≤ '+L.vis+' m':v[2]>=L.co?'CO ≥ '+L.co+' ppm':'Temp ≥ '+L.heat+' °C')+(a[3]==='BLOCK'?', blocked':', green off')
 }
 writeOp('advWhy',why);
 let history='';
 if(q>=32){
  const old=adviceFrame(q-10).final[advLamp];
  history='10 s ago: '+label(old)+(old[2]?' '+old[2]:'')+' · '
 }
 writeOp('advHistory',history+'Simulation only')
}
function renderAdvice(c,w,h){
 const key=[advice.q,advLamp,advHorizon,disabledProbe].join('/');
 if(eventKey!==key){eventKey=key;updateDecision()}
 $('floorBtn').classList.remove('active');
 writeOp('viewName','LED Advisor · '+data.leds[advLamp].id);
 writeOp('sceneNote','Offline replay · Select an LED to see the reasoning');
 opHTML('opLegend','<i style="background:#5ff49b"></i>Route<i style="background:#ff6068"></i>Stop<i style="background:#ffda66"></i>Selected path');
 const proj=opView.mat.project;
 c.save();
 c.lineJoin='round';c.strokeStyle='#ffda66';c.lineWidth=2.4;c.setLineDash([6,5]);
 c.beginPath();for(let pt of currentAdvPath)c.lineTo(...proj(...pt));c.stroke();c.setLineDash([]);
 const {a,b}=data.leds[advLamp], [x,y]=proj((a[0]+b[0])/2,(a[1]+b[1])/2);
 c.beginPath();c.arc(x,y,12,0,Math.PI*2);c.stroke();
 c.font='bold 13px Consolas';c.textAlign='center';c.lineWidth=4;c.strokeStyle='#041426';c.fillStyle='#ffdf75';
 c.strokeText(data.leds[advLamp].id,x,y-18);c.fillText(data.leds[advLamp].id,x,y-18);c.restore()
}
