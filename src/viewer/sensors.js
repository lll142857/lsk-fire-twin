const net=__SENSORS__,stations=net.nodes,ns=stations.length;
const nodeColors=['#64ccee','#ffcc65','#ff925d','#ff5a72'];
const networks={
 A:{name:'Air',title:'Air quality',unit:'CO / ppm',labels:['Normal','Watch','Limit exceeded'],fields:[2,0,1,3,4],symbol:'▣',clock:0},
 S:{name:'Smoke',title:'Smoke',unit:'Ceiling / %',labels:['Normal','Watch','High smoke'],fields:[5,9],symbol:'◎',clock:1},
 P:{name:'Crowd',title:'Crowd',unit:'people/m²',labels:['Normal','Dense','Congestion'],fields:[7,6,8],symbol:'◇',clock:2}
};
for(let [key,n] of Object.entries(networks)){
 n.ids=stations.map((s,i)=>s.type===key?i:-1).filter(i=>i>=0);n.count=n.ids.length;
 n.labels=[n.labels[0],n.labels[1],key==='P'?n.labels[2]:'',key!=='P'?n.labels[2]:''];
 n.states=key==='P'?[0,1,2]:[0,1,3]
}
const metrics=['Temperature','Visibility','CO','CO₂','O₂','Ceiling smoke index','People in zone','Density','Mean speed','Smoke at 1.5 m'],metricUnits=['°C','m','ppm','ppm','%','%','people','people/m²','m/s','%'],precision=[1,1,2,0,2,2,0,2,2,2];
let network=false,station=1,nodePoints=[],readingKey='',samplesNow=[],hoverNode=-1,family='A';
function nodeReading(i,k,j,l){
 const n=stations[i],L=net.limits,values=[],flags=[];let state=0;
 if(n.type==='A'){
  const at=(k*networks.A.count+n.slot)*5;
  values.push(...net.env.subarray(at,at+5));
  const [temp,vis,co]=values;
  flags[0]=temp>=L.heat?3:temp>=35?1:0;
  flags[1]=vis<=L.vis?3:vis<20?1:0;flags[2]=co>=L.co?3:co>=5?1:0;
  state=Math.max(...flags)
 }else if(n.type==='S'){
  const a=(j*networks.S.count+n.slot)*2;
  values[5]=net.soot[a];values[9]=net.soot[a+1];
  state=flags[5]=values[5]>=5?3:values[5]>=1?1:0
 }else{
  const a=(l*networks.P.count+n.slot)*2;
  const count=values[6]=net.crowd[a],density=values[7]=count/n.area,speed=values[8]=count?net.crowd[a+1]:null;
  const jam=net.ct[l]>=26&&count>=L.minPeople&&density>=L.dense&&speed<L.slow;
  state=flags[7]=jam?2:density>=L.dense?1:0;if(jam)flags[8]=2
 }
 return {values,flags,state}
}
function switchNetwork(key,preferred){
 const old=stations[station],group=networks[key];
 family=key;
 const distance=n=>Math.hypot(n.x-old.x,n.y-old.y)-(n.name===old.name?10:0);
 station=preferred??group.ids.reduce((a,b)=>distance(stations[a])<=distance(stations[b])?a:b);
 all('[data-family]').forEach(b=>{let n=networks[b.dataset.family];b.textContent=n.name+' '+n.count;b.setAttribute('aria-pressed',b.dataset.family===key)});
 $('sensorPick').innerHTML=group.ids.map(i=>'<option value="'+i+'">'+stations[i].id+' · '+stations[i].name+'</option>').join('');
 $('sensorPick').value=station;
 $('traceKind').innerHTML=group.fields.map(i=>'<option value="'+i+'">'+metrics[i]+'</option>').join('');
 $('nodeFilter').innerHTML='<option value="all">All states</option>'+group.states.map(a=>'<option value="'+a+'">'+group.labels[a]+'</option>').join('');
 $('nodeQuery').value='';writeOp('metricHead',group.unit);
 $('nodeList').innerHTML=group.ids.map(i=>'<button class="nodeLine" id="item'+i+'" data-node="'+i+'"></button>').join('');
 $('sensorReadings').style.setProperty('--cols',key==='S'?2:3);
 readingKey='';hoverNode=-1;$('pinTip').hidden=true;requestDraw()
}
function nodeIndices(time){
 return [index(sides[1].times,time),index(sootData.sides[1].times,time),index(net.ct,time)]
}
function networkMode(on){
 if(on)lab.leave();
 if(on&&advising)adviceMode(false);
 if(network===on)return;
 network=on;$('sensorRail').hidden=!on;$('rail').hidden=on;
 pick('.opbody').classList.toggle('network',on);
 $('networkBtn').classList.toggle('active',on);$('pinTip').hidden=true;hoverNode=-1;
 if(on){
  if(!showFloor){opScene('floor');opFlat=true}
  sceneMode='floor';manualProjection=opFlat;highlightLamp=false;
  readingKey=''
 }
 requestDraw()
}
function openSensor(i,zoom=false){
 networkMode(true);if(stations[i].type!==family)switchNetwork(stations[i].type,i);station=i;
 $('sensorPick').value=i;readingKey='';$('pinTip').hidden=true;
 if(zoom){
  const n=stations[i];sceneMode='floor';highlightLamp=false;
  setCam(n.x,n.y,3.35);$('quickView').value='free'
 }
 requestDraw()
}
function sensorAt(e){
 if(advising){const tag=advisorHit(e);if(tag>=0)return tag}
 const b=$('stage').getBoundingClientRect();let selected=-1,min=e.pointerType==='touch'?15:8;
 for(const [x,y,i] of nodePoints){const d=Math.hypot(e.clientX-b.left-x,e.clientY-b.top-y);if(d<min){selected=i;min=d}}
 return selected
}
function sensorHover(e){
 const j=sensorAt(e);hoverNode=j;
 $('pinTip').hidden=j<0;
 if(j<0)return;
 const b=$('stage').getBoundingClientRect();
 $('pinTip').style.left=clamp(e.clientX-b.left+10,3,b.width-228)+'px';
 $('pinTip').style.top=Math.max(2,e.clientY-b.top-63)+'px';
 sensorTip(j)
}

function sensorTip(j){
 if(advising){advSensorTip(j);return}
 const r=samplesNow[j],n=stations[j],g=networks[n.type],f=g.fields[0];
 opHTML('pinTip','<b style="color:'+nodeColors[r.state]+'">'+n.id+' '+n.name+'</b><br>'+g.labels[r.state]+' · '+metrics[f]+' '+fixed(r.values[f],precision[f])+' '+metricUnits[f])
}
function sensorMap(c,w,h){
 nodePoints=[];if(!showFloor||!opView.mat)return;
 const m=opView.mat,P=m.project;
 c.save();
 if(network){
  const n=stations[station],[mx,my]=P(n.x,n.y,n.z);
  if(n.type==='P'){
   c.beginPath();for(const poly of n.outline){poly.forEach(([a,b],k)=>k?c.lineTo(...P(a,b)):c.moveTo(...P(a,b)));c.closePath()}
   c.fillStyle='#7bdfff22';c.strokeStyle='#97ddffca';c.lineWidth=1.4;c.setLineDash([3,4]);c.fill('evenodd');c.stroke();c.setLineDash([]);
   if(!opFlat){c.strokeStyle='#90e9ff65';c.lineWidth=1;for(let a of [0,1,2,3]){let ring=n.outline[0],p=ring[Math.floor(ring.length*a/4)];c.beginPath();c.moveTo(mx,my);c.lineTo(...P(...p));c.stroke()}}
  }else{
   const [a,b]=P(n.sx,n.sy,n.probe);
   c.strokeStyle='#fff';c.lineWidth=1;c.beginPath();c.moveTo(mx,my);c.lineTo(a,b);c.stroke();
   if(n.type==='A'&&m.s>18){c.beginPath();c.arc(a,b,2.4,0,2*Math.PI);c.fillStyle='#fff';c.fill()}
   if(n.type==='S'&&!opFlat){c.setLineDash([3,3]);c.strokeStyle='#ffc785';c.beginPath();c.moveTo(a,b);c.lineTo(...P(n.x,n.y,1.5));c.stroke();c.setLineDash([])}
  }
 }
 for(let j=0;j<ns;j++){
  const i=network?(j===ns-1?station:j===station?ns-1:j):j,n=stations[i],r=samplesNow[i],chosen=network&&i===station;
  if(network?n.type!==family:r.state<2)continue;
  const [x,y]=P(n.x,n.y,n.z);
  if(x<-12||x>w+12||y<-12||y>h+12)continue;
  let a=clamp(m.s*.35,3.5,6.3)+(chosen?1.8:r.state>1?.8:0);
  nodePoints.push([x,y,i]);
  const color=nodeColors[r.state];
  c.globalAlpha=chosen||r.state>0?1:.88;
  if(!opFlat&&network){c.strokeStyle=color+(chosen?'b0':'68');c.lineWidth=1;c.beginPath();c.moveTo(x,y);c.lineTo(...P(n.x,n.y));c.stroke()}
  c.beginPath();
  if(n.type==='S')c.arc(x,y,a,0,2*Math.PI);
  else if(n.type==='A')c.roundRect(x-a,y-a,a*2,a*2,1.3);
  else{c.moveTo(x,y-a);c.lineTo(x+a,y);c.lineTo(x,y+a);c.lineTo(x-a,y);c.closePath()}
  c.lineWidth=2.8;c.strokeStyle='#021224';c.stroke();c.fillStyle=r.state>1?color:'#091d30';c.fill();c.lineWidth=1.45;c.strokeStyle=color;c.stroke();
  if(n.type==='S'||n.type==='A'&&m.s>16){c.fillStyle=r.state>1?'#48192f':color;c.beginPath();c.arc(x,y,a*.34,0,Math.PI*2);c.fill()}
  if(chosen||r.state>1){
   c.lineWidth=chosen?1.8:1;c.strokeStyle=chosen?'white':color+'be';
   c.beginPath();c.arc(x,y,a+3.3,0,Math.PI*2);c.stroke()
  }
  if(chosen||network&&m.s>=23){
   let tx=x+12,ty=y-16;
   c.textAlign='left';c.font='bold 11px Consolas';c.strokeStyle='#061622';c.lineWidth=3;c.strokeText(n.id,tx,ty);c.fillStyle=chosen?'white':color;c.fillText(n.id,tx,ty)
  }
 }
 c.restore()
}
function drawNodeTrace(i){
 const cv=surface($('nodeTrace'));if(!cv)return;
 const [c,w,h]=cv,metric=+$('traceKind').value;
 const start=Math.max(0,t-60),samples=[];
 for(let x=start;x<t;x+=.5)samples.push([x,nodeReading(i,...nodeIndices(x)).values[metric]]);
 samples.push([t,samplesNow[i].values[metric]]);
 const vals=samples.map(q=>q[1]).filter(x=>x!=null);
 let max=Math.max(.01,...vals),min=Math.min(...vals);
 if(!vals.length){writeOp('traceRange','No speed samples');return}
 if(max-min<.001)min=Math.max(0,max-1);
 writeOp('traceRange',fixed(start,0)+'–'+fixed(t,0)+' s · '+fixed(Math.min(...vals),precision[metric])+'–'+fixed(Math.max(...vals),precision[metric])+' '+metricUnits[metric]);
 c.strokeStyle='#274159';c.lineWidth=1;for(let j=0;j<=2;j++){c.beginPath();c.moveTo(0,3+(h-6)*j/2);c.lineTo(w,3+(h-6)*j/2);c.stroke()}
 c.strokeStyle='#60dedb';c.lineWidth=1.7;c.beginPath();let move=true;
 for(let [q,v] of samples){
  if(v===null){move=true;continue}
  const x=w*(q-start)/Math.max(1,t-start),y=h-4-(h-8)*(v-min)/(max-min);
  if(move)c.moveTo(x,y);else c.lineTo(x,y);move=false
 }
 c.stroke()
}
function updateList(){
 const s=$('nodeQuery').value.toLowerCase().trim(),filter=$('nodeFilter').value,g=networks[family],f=g.fields[0];let count=0;
 for(let i of g.ids){
  const n=stations[i],b=$('item'+i),r=samplesNow[i];
  b.hidden=!((filter==='all'||+filter===r.state)&&(n.id+' '+n.name+' '+n.kind+' '+n.host+' '+n.tag).toLowerCase().includes(s));
  if(b.hidden)continue;
  count++;b.classList.toggle('chosen',i===station);b.title=n.name+' · '+g.labels[r.state];
  opHTML(b.id,'<span><i style="background:'+nodeColors[r.state]+'"></i>'+n.id+' '+n.name+'</span><span>'+fixed(r.values[f],precision[f])+'</span><span style="color:'+nodeColors[r.state]+'">'+g.labels[r.state]+'</span>')
 }
 writeOp('resultCount',count+' / '+g.count+' sensors')
}
function renderSensors(c,w,h){
 const idx=nodeIndices(t),key=idx.join('/')+'|'+station,g=networks[family];
 if(key!==readingKey){
  readingKey=key;samplesNow=stations.map((_,i)=>nodeReading(i,...idx));
  let count=[0,0,0,0],air=0,smoke=0,jams=0;
  samplesNow.forEach((r,i)=>{
   const typ=stations[i].type;
   if(typ===family)count[r.state]++;
   if(r.state===3&&typ==='A')air++;if(r.state===3&&typ==='S')smoke++;if(r.state===2)jams++
  });
  const total=air+smoke+jams;
  writeOp('sensorBadge',total?'Alerts '+total:ns+' sensors');$('sensorBadge').classList.toggle('hot',total>0);
  opHTML('netSummary','<b>'+ns+' sensors</b><span>Air '+air+'</span><span style="color:#ff8795">Smoke '+smoke+'</span><span style="color:#ffb774">Jams '+jams+' ›</span>');
  if(network){
   opHTML('sensorTotals',g.states.map(j=>'<button data-level="'+j+'"><b style="color:'+nodeColors[j]+'">'+count[j]+'</b>'+g.labels[j]+'</button>').join(''));
   const n=stations[station],r=samplesNow[station];
   writeOp('stateName',g.labels[r.state]);$('stateName').style.color=nodeColors[r.state];
   writeOp('sensorCoord','XY '+fixed(n.x)+', '+fixed(n.y)+' m · Height '+fixed(n.z,3).replace(/0$/,'')+' m');
   const note={A:'Wall mount · Cell offset '+fixed(Math.hypot(n.x-n.sx,n.y-n.sy))+' m',S:'0.20 m below slab · Height '+fixed(n.probe,3).replace(/0$/,'')+' m',P:'Overhead · Area '+fixed(n.area,2)+' m²'};
   writeOp('deviceLine',note[family]);
   opHTML('sensorReadings',g.fields.map(j=>'<div>'+metrics[j]+' '+metricUnits[j]+'<b style="color:'+(r.flags[j]?nodeColors[r.flags[j]]:'#eaf5fc')+'">'+(r.values[j]==null?'—':fixed(r.values[j],precision[j]))+'</b></div>').join(''));
   let src=['FDS slice','Smoke3D','Tracks'][g.clock],time=[sides[1].times[idx[0]],sootData.sides[1].times[idx[1]],net.ct[idx[2]]][g.clock];
   writeOp('measureClock',src+' '+fixed(time,2)+' s · '+(family==='A'?'Cell at 1.4175 m':family==='S'?'By ceiling index':'1 s speed'));
   writeOp('nodeMeta',n.kind+' · '+(family==='A'?'Wall ':'Slab ')+n.host);
   updateList();drawNodeTrace(station)
  }
  if(hoverNode>=0&&!$('pinTip').hidden)sensorTip(hoverNode)
 }
 if(!advising)sensorMap(c,w,h);
 if(network){
  $('floorBtn').classList.remove('active');
  writeOp('viewName','1F '+g.title);
  writeOp('sceneNote',family==='A'?'Wall at 1.50 m · Cell at 1.4175 m':family==='S'?'0.20 m below slab · Reference at 1.50 m':'Overhead · Dashed area shows coverage');
  opHTML('opLegend',g.symbol+' '+g.name+' · '+g.count+' virtual sensors')
 }
}
async function setupSensors(){
 await Promise.all(['env','soot','crowd'].map(async k=>{net[k]=await unpack(net[k],Float32Array)}));
 if(net.env.length!==sides[1].times.length*networks.A.count*5||net.soot.length!==sootData.sides[1].times.length*networks.S.count*2||net.crowd.length!==net.ct.length*networks.P.count*2)throw Error('Sensor time alignment');
 switchNetwork('A',1);
 all('[data-family]').forEach(b=>b.onclick=()=>{switchNetwork(b.dataset.family);if(cams[1].z>1.5)openSensor(station,true)});
 $('traceKind').onchange=()=>drawNodeTrace(station);
 $('networkBtn').onclick=()=>networkMode(!network);$('netSummary').onclick=()=>networkMode(true);
 $('netClose').onclick=()=>networkMode(false);
 $('stage').onpointerleave=()=>{$('pinTip').hidden=true;hoverNode=-1};
 $('pinFit').onclick=()=>opScene('floor');
 $('pinLocate').onclick=()=>openSensor(station,true);
 $('sensorPick').onchange=e=>openSensor(+e.target.value,true);
 $('nodeList').onclick=e=>{let b=e.target.closest('button');if(b)openSensor(+b.dataset.node,true)};
 $('nodeQuery').oninput=updateList;$('nodeFilter').onchange=updateList;
 $('sensorTotals').onclick=e=>{
  let b=e.target.closest('button');if(!b)return;
  $('nodeFilter').value=$('nodeFilter').value===b.dataset.level?'all':b.dataset.level;
  $('nodeQuery').value='';updateList()
 };
 $('sensorInfo').onclick=()=>dialog('Virtual sensor networks','<p>The LED playback clock selects the latest available frame for each source. Locations come from the floor 1 IFC model. The ceiling refers to the underside of the slab. Suspended ceilings, vents and installation conditions have not been verified. Virtual sensors do not operate equipment or change the recorded commands.</p><h3>Wall-mounted air sensors</h3><p>Sensors sit 1.50 m above the floor on solid walls away from openings and glazing. Gas, temperature and visibility use adjacent FDS cells on the same side of the wall, spanning 1.215–1.620 m with centers at 1.4175 m. CO, CO₂ and O₂ are volume fractions. Visibility is capped at 30 m. Limits are CO ≥ 20 ppm, temperature ≥ 60 °C or visibility ≤ 3 m. Watch levels are CO ≥ 5 ppm, temperature ≥ 35 °C or visibility below 20 m.</p><h3>Ceiling smoke sensors</h3><p>The demo samples 0.20 m below the slab and at 1.50 m above the floor at the same XY position. Interpolation between 3D nodes gives a normalized Smoke3D soot opacity index. Ceiling values ≥ 1% trigger Watch and ≥ 5% indicate high smoke. The index measures relative intensity, not a detector alarm or mass concentration.</p><h3>Crowd</h3><p>Overhead sensors count people near doors, corridors and stair entrances every 0.5 s within a connected 2 m radius. Walls, rooms and walkable areas limit coverage. Density ≥ 2 people/m² means dense. One second after movement begins, congestion also requires at least four people and mean speed below 0.3 m/s. Speed is blank for empty areas. Zones can overlap, so do not add their counts.</p><p>Air limits follow project screening criteria. Other levels are demonstration assumptions. These thresholds are for simulation only.</p>');
 $('nodeCSV').onclick=()=>{
  const n=stations[station],g=networks[n.type],clock=[sides[1].times,sootData.sides[1].times,net.ct][g.clock];
  const rows=[['Sensor','Sensor networks','Location','Host_IFC_GUID','Mount_X_m','Mount_Y_m','Mount_height_m','Sample_X_m','Sample_Y_m','Sample_height_m','Area_m2','Source_time_s','Status',...g.fields.map(j=>metrics[j]+'_'+metricUnits[j])]];
  for(let q of clock){
   if(q>DONE)break;
   const r=nodeReading(station,...nodeIndices(q));
   rows.push([n.id,g.name,n.name,n.guid,n.x,n.y,n.z,n.sx,n.sy,n.probe,n.area??'',fixed(q,6),g.labels[r.state],...g.fields.map(j=>r.values[j]==null?'':fixed(r.values[j],5))])
  }
  toFile('1F_'+g.name+'_'+n.id,rows)
 };
 new ResizeObserver(()=>{if(network&&samplesNow.length)drawNodeTrace(station)}).observe($('nodeTrace'))
}
