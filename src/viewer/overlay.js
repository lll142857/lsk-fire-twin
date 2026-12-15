const wireSource=__TOWER_EDGES__,doorIDs=Object.keys(data.doors),doorLog=Object.fromEntries(doorIDs.map(id=>[id,[]]));
const dc=['#ff9e61','#60c5ff'],dn=['Closed','Open'];
let towerLines=[],doorSegments=[],pickedDoor='E4',hoverDoor='',accessOpen=false,advPin=-1,advTargets=[],accessKey='';
const doorStatus=(id,q=t)=>{let log=doorLog[id];return log[index(log,q,x=>x[0])]||[0,id,0]};
async function setupOverlay(){
 towerLines=await Promise.all(wireSource.map(p=>unpack(p,Int16Array)));
 for(const row of sides[1].door)doorLog[row[1]].push(row);
 $('live').insertAdjacentHTML('afterend','<canvas id="ghost"></canvas>');
 $('eventClock').insertAdjacentHTML('beforebegin','<button id="alertSource">Alert log</button>');
 $('alertSource').onclick=alarmHistory;
 $('theatre').insertAdjacentHTML('beforeend','<div id="accessHud" hidden><div id="doorCard" hidden><div class="opline"><b>FDS door feedback</b><button id="hideDoor" aria-label="Close panel">✕</button></div><div class="opline"><select id="whichDoor" aria-label="Door ID"></select><button id="findDoor">Locate door</button></div><div id="doorTime"></div><div id="doorEvents"></div><small id="doorFoot"></small></div><div id="accessRow"><input id="showDoors" type="checkbox" checked aria-label="Show door states"><button id="showHistory" title="Inspect doors"></button></div></div>');
 $('floorTools').insertAdjacentHTML('beforeend','<select id="sensorScope" aria-label="Sensor overlay" hidden><option value="linked">Linked sensors</option><option value="all">All sensors</option><option value="off">Hide sensors</option></select>');
 $('whichDoor').innerHTML=[...doorIDs].sort((a,b)=>b.startsWith('E')-a.startsWith('E')||a.localeCompare(b)).map(id=>'<option>'+id+'</option>').join('');
 $('whichDoor').value=pickedDoor;
 $('showHistory').onclick=()=>inspectDoor(accessOpen?'':pickedDoor);
 $('hideDoor').onclick=()=>inspectDoor('');
 $('whichDoor').onchange=e=>inspectDoor(e.target.value);
 $('findDoor').onclick=()=>{const [x,y]=data.doors[pickedDoor];sceneMode='floor';manualProjection=opFlat;setCam(x,y,3.6);$('quickView').value='free';requestDraw()};
 $('showDoors').onchange=()=>{if(!$('showDoors').checked)inspectDoor('');requestDraw()};
 $('sensorScope').onchange=()=>{advPin=-1;hoverNode=-1;$('pinTip').hidden=true;requestDraw()};
 $('advMeasures').onclick=e=>{
  let row=e.target.closest('[data-sid]');if(!row)return;
  advPin=+row.dataset.sid;const n=stations[advPin];if($('sensorScope').value==='off')$('sensorScope').value='linked';
  setCam(n.x,n.y,3.0);$('quickView').value='free';requestDraw()
 };
 $('stage').addEventListener('pointerleave',()=>{$('pinTip').hidden=true;hoverDoor='';hoverNode=-1})
}
function alarmHistory(){
 const i=stations.findIndex(n=>n.id==='S001'),g=networks.S,clock=sootData.sides[1].times;
 const values=clock.map((_,k)=>net.soot[(k*g.count+stations[i].slot)*2]);
 const events=[[0,'Fire location'+' · '+'North of 1003'],[22,'Floor 1 alert and LED activation'],[25,'Movement starts']];
 for(const [limit,name] of [[1,'First watch'],[5,'First high smoke']]){
  const k=values.findIndex(v=>v>=limit);
  if(k>=0)events.push([clock[k],'S001 · '+name+' · '+fixed(values[k],2)+'%'])
 }
 const table=events.sort((a,b)=>a[0]-b[0]).map(([q,text])=>'<button class="logentry" data-clock="'+q+'"><b>'+fixed(q,2)+' s</b><span>'+text+'</span> ↗</button>').join('');
 dialog('Alert timeline and smoke readings','<p>The scenario triggers the alert at 22 s. Movement starts at 25 s. Acknowledgement only records the time.</p>'+table+'<p>Ceiling sensors report a relative smoke index. Watch starts at 1% and High smoke at 5%. Neither status triggers the scheduled alert in this run.</p><h3>Proposed deployment</h3><p>A smoke anomaly would prompt a cross-check against nearby air readings and an independent fire alarm. After confirmation, a model would use recent sensor readings and door states to forecast fire conditions for routing. This demo extrapolates recent trends. It has no trained deep learning model.</p>');
 all('.logentry').forEach(b=>b.onclick=()=>{$('dialog').close();opScene('auto');opSeek(+b.dataset.clock)})
}
function inspectDoor(id){
 accessOpen=!!id;accessKey='';$('doorCard').hidden=!accessOpen;$('pinTip').hidden=true;
 if(id){pickedDoor=id;$('whichDoor').value=id;$('showDoors').checked=true;sceneMode='floor';manualProjection=opFlat}
 requestDraw()
}
function towerProjection(m,s){
 const {x,y,a,b,c,d,up,ca,sa,se,ce}=m,tx=x-166*a-63*c,ty=y-166*b-63*d;
 return {...m,s,tx,ty,project:(x,y,z=0)=>[tx+x*a+y*c,ty+x*b+y*d-z*up],
 plane:(g,z=0)=>g.transform(a,b,c,d,tx,ty-up*z),
 invert:(x,y)=>[(ca*(x-tx)-sa*(y-ty)/se)/s,(-sa*(x-tx)-ca*(y-ty)/se)/s]}
}
function paintGhost(m,w,h,cap){
 const [c]=surface($('ghost'));
 const {a,b,c:d,d:f,up,x,y}=m;
 c.lineJoin='round';
 towerLines.forEach((ar,k)=>{
  c.strokeStyle=['#8ac8ed38','#85c5ef47','#a9e3ffab','#aafaff69'][k];c.lineWidth=[.55,.64,1.02,.7][k];
  c.beginPath();
  for(let j=0;j<ar.length;j+=6){
   let u=ar[j]/400,v=ar[j+1]/400,z=ar[j+2]/400,U=ar[j+3]/400,V=ar[j+4]/400,Z=ar[j+5]/400;
   if(Math.min(z,Z)>cap)continue;
   if(z>cap){let q=(cap-Z)/(z-Z);u=U+q*(u-U);v=V+q*(v-V);z=cap}
   if(Z>cap){let q=(cap-z)/(Z-z);U=u+q*(U-u);V=v+q*(V-v);Z=cap}
   c.moveTo(x+a*u+d*v,y+b*u+f*v-up*z);c.lineTo(x+a*U+d*V,y+b*U+f*V-up*Z)
  }
  c.stroke()
 })
}
function renderAccess(c,w,h){
 const active=showFloor&&t<=sides[1].times.at(-1);
 $('accessHud').hidden=!active;$('sensorScope').hidden=!advising;doorSegments=[];
 if(!active){hoverDoor='';return}
 let shown=$('showDoors').checked;
 const key=[index(sides[1].door,t,x=>x[0]),pickedDoor,accessOpen,advising].join('/');
 if(key!==accessKey){
  accessKey=key;
  const n=doorIDs.reduce((sum,id)=>sum+doorStatus(id)[2],0);
  opHTML('showHistory','<b>Doors</b><span style="color:'+dc[1]+'">Open '+n+'</span><span style="color:'+dc[0]+'">Closed '+(doorIDs.length-n)+'</span> '+(accessOpen?'⌄':'›'));
  if(accessOpen){
   const [q,id,a]=doorStatus(pickedDoor),history=doorLog[id].filter(r=>r[0]<=t);
   opHTML('doorTime','<b style="color:'+dc[a]+'">'+dn[a]+'</b> · '+(q?'Last change'+' '+fixed(q,2)+' s':'Initially closed'));
   opHTML('doorEvents',history.slice(-4).map(([time,_,st])=>'<span style="color:'+dc[st]+'">'+fixed(time,2)+' s '+dn[st]+'</span>').join(''));
   writeOp('doorFoot',advising?'Recorded door states. The advisor assumes doors can open.':'FDS · '+id+' · '+fixed(data.doors[id][4],2)+' m')
  }
 }
 if(!shown)return;
 const m=opView.mat,P=m.project;
 c.save();c.lineCap='round';
 for(let id of doorIDs){
  const [x,y,dx,dy,width]=data.doors[id],st=doorStatus(id)[2],picked=accessOpen&&pickedDoor===id;
  const [x1,y1]=P(x-dx*width/2,y-dy*width/2),[x2,y2]=P(x+dx*width/2,y+dy*width/2);
  const ux=x2-x1,uy=y2-y1,L=Math.hypot(ux,uy)||1;
  if(x1<-50||x1>w+50||y1<-50||y1>h+50)continue;
  doorSegments.push([x1,y1,x2,y2,id]);
  const thick=clamp(m.s*.16,1.9,4.3);
  c.globalAlpha=picked?1:advising?.77:.94;
  c.beginPath();
  if(!st){c.moveTo(x1,y1);c.lineTo(x2,y2)}
  else{
   for(let k of [0,1]){
    let X=x1+k*ux,Y=y1+k*uy,d=(1-2*k)*.19;
    c.moveTo(X+d*ux,Y+d*uy);c.lineTo(X,Y);c.lineTo(X-uy/L*thick*1.35,Y+ux/L*thick*1.35)
   }
  }
  c.strokeStyle='#081422';c.lineWidth=thick+1.8;c.stroke();c.strokeStyle=dc[st];c.lineWidth=thick;c.stroke();
  if(!opFlat&&!st&&m.s>12){
   const rise=m.up*2.1;c.beginPath();c.moveTo(x1,y1);c.lineTo(x1,y1-rise);c.lineTo(x2,y2-rise);c.lineTo(x2,y2);c.fillStyle='#ff99423a';c.fill();c.lineWidth=1;c.strokeStyle='#ffae6280';c.stroke()
  }
  if(picked){
   let xx=(x1+x2)*.5,yy=(y1+y2)*.5;
   c.strokeStyle='#fff';c.lineWidth=1.5;c.beginPath();c.arc(xx,yy,Math.max(10,L/2+3),0,Math.PI*2);c.stroke();
   const str=id+'  '+dn[st];c.font='bold 13px Segoe UI, Microsoft YaHei';c.textAlign='center';c.strokeStyle='#041326';c.lineWidth=5;
   c.strokeText(str,xx,yy-16);c.fillStyle=dc[st];c.fillText(str,xx,yy-16)
  }
 }
 c.restore()
}
function doorHit(e){
 const b=$('stage').getBoundingClientRect(),x=e.clientX-b.left,y=e.clientY-b.top;
 let best=e.pointerType==='touch'?10:4.6,hit='';
 for(let [a,c,u,v,id] of doorSegments){
  let dx=u-a,dy=v-c,r=clamp(((x-a)*dx+(y-c)*dy)/(dx*dx+dy*dy||1),0,1);
  const dist=Math.hypot(x-a-r*dx,y-c-r*dy);
  if(dist<best){best=dist;hit=id}
 }
 return hit
}
function hoverAccess(e){
 hoverDoor=doorHit(e);
 if(!hoverDoor||sensorAt(e)>=0){hoverDoor='';sensorHover(e);return}
 hoverNode=-1;const b=$('stage').getBoundingClientRect(),tip=$('pinTip');
 tip.hidden=false;tip.style.left=clamp(e.clientX-b.left+10,3,b.width-226)+'px';tip.style.top=Math.max(4,e.clientY-b.top-62)+'px';refreshDoorTip()
}
function refreshDoorTip(){
 if(!hoverDoor||$('pinTip').hidden)return;
 let [q,id,st]=doorStatus(hoverDoor);
 opHTML('pinTip','<b style="color:'+dc[st]+'">'+id+' · '+dn[st]+'</b><br>FDS · '+(q?fixed(q,2)+' s':'Initially closed'))
}

function renderAdviceSensors(c,w,h,review=null){
 nodePoints=[];advTargets=[];
 const lamp=review?selected:advLamp,scope=$('sensorScope').value,ids=planNet.stations[planNet.anchors[lamp]];
 if(scope==='off')return;
 const m=review?(solid?review.mat:{project:(x,y)=>[review.X(x),review.Y(y)],s:review.s}):opView.mat,P=m.project,led=data.leds[lamp];
 const readings=review?stations.map((_,i)=>nodeReading(i,...nodeIndices(t))):advice.sensors;
 const [ox,oy]=P((led.a[0]+led.b[0])/2,(led.a[1]+led.b[1])/2);
 const rows=all('#advMeasures>div');
 if(!review)for(let [k,id] of [ids[0],ids[0],ids[0],ids[1],ids[1],ids[2]].entries()){
  rows[k+1].dataset.sid=id;rows[k+1].classList.toggle('picked',advPin===id)
 }
 c.save();
 const allIds=scope==='all'?stations.map((_,i)=>i).filter(i=>!ids.includes(i)):[];
 const pins=[];
 for(let i of [...allIds,...ids]){
  const n=stations[i],r=readings[i],primary=ids.includes(i),focus=!review&&advPin===i;
  let [x,y]=P(n.x,n.y,n.z);
  if(x<1||x>w-1||y<1||y>h-1)continue;
  const radius=primary?5.2:focus?5:clamp(m.s*.21,2.5,4.4),color=r?nodeColors[r.state]:'#aab1c1';
  nodePoints.push([x,y,i]);
  if(primary){
   c.setLineDash([2,4]);c.strokeStyle='#d4edffad';c.lineWidth=1;c.beginPath();c.moveTo(ox,oy);c.lineTo(x,y);c.stroke();c.setLineDash([]);
  }
  c.globalAlpha=primary||focus||r?.state>=2?1:.65;
  c.beginPath();
  if(n.type==='A')c.rect(x-radius,y-radius,2*radius,2*radius);
  else if(n.type==='S')c.arc(x,y,radius,0,Math.PI*2);
  else{c.moveTo(x,y-radius*1.2);c.lineTo(x+radius*1.2,y);c.lineTo(x,y+radius*1.2);c.lineTo(x-radius*1.2,y);c.closePath()}
  c.strokeStyle='#04101b';c.lineWidth=3.5;c.stroke();c.fillStyle=primary||focus||r?.state>1?color:'#091929';c.fill();c.strokeStyle=primary?'#fff':color;c.lineWidth=1.4;c.stroke();c.globalAlpha=1;
  if(primary||focus)pins.push({x,y,i,color,focus})
 }
 // Keep labels away from the active route and stagger nearby sensor anchors.
 const boxes=[[ox-55,oy-34,110,52]];
 for(let j=0;!review&&j<currentAdvPath.length;j+=14){
  const [x,y]=P(...currentAdvPath[j]);boxes.push([x-6,y-6,12,12])
 }
 for(const {x,y,i,color,focus} of pins.sort((a,b)=>a.y-b.y)){
  const n=stations[i],r=readings[i],txt=n.id+' '+(r?networks[n.type].labels[r.state]:'Offline');
  c.font='600 12px Segoe UI,Microsoft YaHei';let tw=c.measureText(txt).width+16;
  let candidates=[];
  for(const sign of [1,-1])for(let dy of [-45,20,-72,47,-99,74,-10,-126,101]){
   let a=clamp(x+sign*38-(sign<0?tw:0),6,w-tw-6),b=clamp(y+dy,95,h-64);
   if(boxes.some(([l,t,u,v])=>a<l+u+3&&a+tw>l-3&&b<t+v+3&&b+22>t-3))continue;
   candidates.push([a,b,Math.hypot(x-clamp(x,a,a+tw),y-b-11)+(Math.sign(x-ox)===sign?0:10)])
  }
  if(!candidates.length)continue;
  const [a,b]=candidates.sort((p,q)=>p[2]-q[2])[0];
  boxes.push([a,b,tw,22]);advTargets.push([a,b,tw,i]);
  c.strokeStyle=color;c.lineWidth=1;c.beginPath();c.moveTo(x,y);c.lineTo(clamp(x,a,a+tw),b+11);c.stroke();
  c.beginPath();c.roundRect(a,b,tw,22,5);c.fillStyle='#06192df5';c.fill();c.strokeStyle=focus?'white':color;c.stroke();
  c.textAlign='left';c.textBaseline='middle';c.fillStyle=color;c.fillText(txt,a+8,b+11)
 }
 c.restore()
}
function advisorHit(e){
 const rect=$('stage').getBoundingClientRect(),x=e.clientX-rect.left,y=e.clientY-rect.top;
 for(const [a,b,w,i] of advTargets)if(x>=a&&x<=a+w&&y>=b&&y<=b+22)return i;
 return -1
}
function advSensorTip(i){
 const s=stations[i],r=advice.sensors[i],g=networks[s.type];
 opHTML('pinTip','<b style="color:'+(r?nodeColors[r.state]:'#ddd')+'">'+s.id+' · '+s.name+'</b><br>'+(r?g.fields.filter(f=>r.v[f]!=null).map(f=>metrics[f]+' '+fixed(r.v[f],precision[f])+' '+metricUnits[f]).join('<br>')+'<br>'+fixed(r.stamp,2)+' s':'Offline'))
}
