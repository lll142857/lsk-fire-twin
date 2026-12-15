let operating=true,sceneMode='auto',showFloor=false,highlightLamp=false,overviewState,opView={i:1},opYaw=-26,opPitch=24,opZoom=1,opX=0,opY=0;
const blend=(a,b,k)=>a+(b-a)*k,ease=(a,b,x)=>{let k=clamp((x-a)/(b-a),0,1);return k*k*(3-2*k)};
function writeOp(id,value){if($(id).textContent!==value)$(id).textContent=value}
function opHTML(id,value){if($(id)._html!==value){$(id)._html=value;$(id).innerHTML=value}}
function framing(w,h,heading,pitch,scale,x,y){
 const ca=Math.cos(heading*deg),sa=Math.sin(heading*deg),ce=Math.cos(pitch*deg),se=Math.sin(pitch*deg),s=scale;
 const a=s*ca,b=-s*sa*se,c=-s*sa,d=-s*ca*se,up=ce*s;
 return {x,y,ca,sa,ce,se,a,b,c,d,up,s,pt:(u,v,z)=>[x+a*(u-166)+c*(v-63),y+b*(u-166)+d*(v-63)-up*z]}
}
function opGround(m,c,w,h){
 const bg=c.createRadialGradient(w*.49,h*.49,0,w*.49,h*.49,Math.max(w*.71,h*.9));
 bg.addColorStop(0,'#1c4760');bg.addColorStop(.56,'#0c253b');bg.addColorStop(1,'#05101f');c.fillStyle=bg;c.fillRect(0,0,w,h);
 c.save();c.transform(m.a,m.b,m.c,m.d,m.x,m.y+m.up*5.72);
 for(let stride of [5,25]){
  c.beginPath();for(let j=-400;j<=400;j+=stride){c.moveTo(-400,j);c.lineTo(400,j);c.moveTo(j,-400);c.lineTo(j,400)}
  c.strokeStyle=stride===5?'#5595bd36':'#67bada52';c.lineWidth=(stride===5?.73:1.1)/m.s;c.stroke()
 }
 for(let r of [67,68,78]){
  c.beginPath();c.arc(-4,-1,r,0,Math.PI*2);c.setLineDash(r===78?[.5,1]:[]);c.strokeStyle='#69d5ed50';c.lineWidth=1.25/m.s;c.stroke()
 }
 c.setLineDash([]);
 for(let j=0;j<120;j++){let a=j*Math.PI/60;c.beginPath();c.moveTo(-4+68*Math.cos(a),-1+68*Math.sin(a));let r=j%5?68.55:69.7;c.lineTo(-4+r*Math.cos(a),-1+r*Math.sin(a));c.stroke()}
 c.restore();
 c.save();c.transform(m.a,m.b,m.c,m.d,m.x-m.a*166-m.c*63,m.y-m.b*166-m.d*63+m.up*5.7);
 c.fillStyle='#040d18a8';c.shadowBlur=22;c.shadowColor='#010a15';c.fill(podium,'evenodd');c.restore()
}
function alarmTag(c,m,w,h,alpha,cut){
 let [x,y]=m.pt(fireX,fireY,3.4),r=10+(t*1.6%5)*3.2;
 // The alert view is transparent. Anchor the callout to the actual fire position.
 c.save();c.globalAlpha=alpha;c.strokeStyle='#ff9158';c.fillStyle='#ff6b3859';c.beginPath();c.arc(x,y,r,0,2*Math.PI);c.fill();c.stroke();
 c.shadowBlur=14;c.shadowColor='#ff6334';c.fillStyle='#ff693a';c.beginPath();c.arc(x,y,7,0,2*Math.PI);c.fill();c.strokeStyle='white';c.lineWidth=1.5;c.stroke();
 let xx=clamp(x+52,10,w-159),yy=clamp(y-121,62,h-80);
 c.shadowBlur=0;c.strokeStyle='#ffac78';c.beginPath();c.moveTo(x,y-8);c.lineTo(x,yy+39);c.lineTo(xx,yy+18);c.stroke();
 c.fillStyle='#371f22f5';c.beginPath();c.roundRect(xx,yy,148,37,7);c.fill();c.stroke();c.fillStyle='#ffcb9f';c.font='bold 13px "Microsoft YaHei"';c.fillText('1F · N of 1003',xx+11,yy+23);c.restore()
}

const planAt=68;
let opFlat=false,manualProjection=null;
function floorDimension(flat){
 if(flat!==opFlat&&sceneMode==='auto'&&t>62&&t<planAt){azimuth=-26;elevation=38}
 manualProjection=opFlat=flat;sceneMode='floor';requestDraw()
}
function planScale(w,h){return Math.max(.1,Math.min((w-34)/100,(h-148)/66))}
function drawOpPlan(v,p,c,w,h,dpi,cam){
 const s=planScale(w,h)*cam.z;
 const tx=w*.5-cam.x*s,ty=h*.5+29+cam.y*s;
 const X=x=>tx+x*s,Y=y=>ty-y*s;
 const mat={s,a:s,b:0,c:0,d:-s,ca:1,sa:0,ce:0,se:1,tx,ty,up:0,
  project:(x,y)=>[X(x),Y(y)],invert:(x,y)=>[(x-tx)/s,(ty-y)/s],delta:(x,y)=>[x/s,-y/s]};
 Object.assign(v,{X,Y,s,mat,canvas:$('live'),segments:[]});
 if(!v.bg)v.bg=document.createElement('canvas');
 const bg=c.createRadialGradient(w/2,h/2,0,w/2,h/2,Math.max(w,h)*.68);
 bg.addColorStop(0,'#14324a');bg.addColorStop(1,'#071522');c.fillStyle=bg;c.fillRect(0,0,w,h);
 drawPlan(1,v,p,c,w,h,dpi,mat);
 if(flags.lights)data.leds.forEach(({a,b},j)=>v.segments.push([...mat.project(...a),...mat.project(...b),'lamp',j]))
}
function dispatchRender(){
 const auto=sceneMode==='auto',whole=sceneMode==='tower',alarm=t>=22;
 let mix=whole?0:auto?ease(29,33,t):1,flight=auto?ease(25,33,t):0,cut=auto?ease(25,30,t):0;
 showFloor=mix>=.5;
 if(auto){opFlat=t>=planAt;manualProjection=null;highlightLamp=false}
 $('theatre').classList.toggle('planMode',showFloor&&opFlat);
 $('opPlan').setAttribute('aria-pressed',String(opFlat));$('opSolid').setAttribute('aria-pressed',String(!opFlat));
 const live=$('live'),hud=$('marks3'),w=hud.clientWidth,h=hud.clientHeight;
 if(!w||!h)return;
 let [ctx,,,dpi]=surface(hud);
 if(auto){
  let zoom=ease(33,39,t)*(1-ease(44,55,t));
  const tilt=ease(62,planAt,t);
  azimuth=(-26+zoom*34)*(1-tilt);elevation=blend(38+zoom*7,90,tilt);
  if(opFlat){azimuth=-26;elevation=38}
  Object.assign(cams[1],{x:blend(166,fireX,zoom),y:blend(62.9,fireY,zoom),z:1+zoom*1.86});
  if(tilt>0&&!opFlat){
   // Bring the 3D ground plane to the same scale and origin as the plan.
   const cam=cams[1],m=camera3(w,h,cam),[x,y]=m.project(166,62.9);
   cam.z=blend(1,planScale(w,h)/m.s,tilt);
   const [dx,dy]=m.delta(x-w*.5,y-h*.5-29);
   cam.x+=tilt*dx/cam.z;cam.y+=tilt*dy/cam.z
  }
  Object.assign(cams[0],cams[1]);$('quickView').value=zoom?'free':'iso'
 }
 let overlayProjection=null;
 if(mix<1){
  const a=auto?-26:opYaw,el=auto?24:opPitch;
  let s=(auto?1:opZoom)*Math.min((w-46)/112,(h-84)/76);
  const floorMat=camera3(w,h,cams[1]),[xf,yf]=floorMat.project(166,63);
  let m=framing(w,h,a,blend(el,38,flight),blend(s,floorMat.s,flight),blend(w*.5+s*4+(auto?0:opX),xf,flight),blend(h*.51+s*12.8+(auto?0:opY),yf,flight));
  const key=[w,h,a,el,flight,cut,s,m.x,m.y,alarm].join('/');
  if(towerKey!==key){
   towerKey=key;
   if(alarm){paintGhost(m,w,h,blend(34,4.01,cut));towerPaint(m,w,h,blend(34,4.01,cut),1)}
   else{opGround(m,surface($('ground3'))[0],w,h);towerPaint(m,w,h,34,0)}
  }
  if(alarm){overlayProjection=towerProjection(m,blend(s,floorMat.s,flight));alarmTag(ctx,m,w,h,1-mix,cut)}
 }
 $('ghost').style.opacity=alarm?.53*(1-mix):0;
 $('facade').style.opacity=alarm?.17*(1-mix):1-mix;$('ground3').style.opacity=alarm||mix===1?0:1;live.style.opacity=alarm?1:mix;
 if(mix>0||overlayProjection){
  const cv=surface(live),p=sides[1];
  let k=index(p.times,t);$('stamp1').textContent='FDS '+fixed(p.times[k])+' s';
  Object.assign(opView,{w,h,cx:cams[1].x,cy:cams[1].y});
  const savedFlags={...flags};flags.doors=false;
  if(lab.active)lab.update();
  if(advising){advice=adviceFrame(t);flags.people=flags.trails=false}
  if(opFlat&&!overlayProjection)drawOpPlan(opView,p,...cv,cams[1]);
  else drawScene(1,opView,p,...cv,cams[1],overlayProjection);
  Object.assign(flags,savedFlags);
  if(highlightLamp){
   let lamp=data.leds[selected],[x,y]=opView.mat.project((lamp.a[0]+lamp.b[0])/2,(lamp.a[1]+lamp.b[1])/2);
   ctx.strokeStyle='#ffda66';ctx.lineWidth=2;ctx.beginPath();ctx.arc(x,y,13,0,Math.PI*2);ctx.stroke();
   ctx.font='bold 14px Consolas';ctx.fillStyle='#fff9ad';ctx.textAlign='center';ctx.strokeStyle='#082036';ctx.lineWidth=3;ctx.strokeText(lamp.id,x,y-21);ctx.fillText(lamp.id,x,y-21)
  }
 }
 $('floorTools').hidden=!showFloor;
 $('startAuto').classList.toggle('active',auto);$('buildingBtn').classList.toggle('active',!showFloor);$('floorBtn').classList.toggle('active',showFloor);
 writeOp('locTag',showFloor?'LSK   /   1F   ·   +5.20 m':'LSK   /   BIM   ·   GF — 7F / RF');
 writeOp('viewName',showFloor?(auto&&t<52?'North of 1003':highlightLamp?data.leds[selected].id:opFlat?'1F evacuation plan':'1F evacuation'):alarm?'1F fire location':'Building overview');
 writeOp('sceneNote',showFloor?$('stamp1').textContent+(mode===0?' · CO slice':''):'IFC model · Simulation on 1F only');
 opHTML('opLegend',showFloor?'<i style="background:#5ff49b"></i>Go<i style="background:#ff6068"></i>Stop<i style="background:#54ece4"></i>People':'<i style="background:'+(alarm?'#ff8153':'#47ebd9')+'"></i>1F elevation +5.20 m');
 if(overlayProjection&&!showFloor)writeOp('viewName','Building cutaway'+' · 1F');
 opPanel();renderAccess(ctx,w,h);refreshDoorTip();renderSensors(ctx,w,h);
 if(lab.active)lab.draw(ctx);
 if(advising){renderAdvice(ctx,w,h);renderAdviceSensors(ctx,w,h)}
}
const monitor=__MONITOR__;
let signedAt=null;
function lampList(state){
 const records=data.leds.map((l,i)=>({l,i,s:signal(i)})).filter(r=>r.s[0]===state);
 dialog('1F · '+['Off','Go','Stop'][state]+' LEDs · '+records.length+' total','<p>Simulation time '+fixed(t,1)+' s · Select a segment to locate it on floor 1</p><div class="lampList">'+(records.length?records.map(({l,i,s})=>'<button data-track="'+i+'"><b>'+l.id+'</b><span>'+label(s)+(s[2]?' → '+s[2]:'')+'</span><small>'+reasons[s[3]]+'</small></button>').join(''):'No segments in this state')+'</div>');
 all('[data-track]').forEach(b=>b.onclick=()=>{$('dialog').close();locateOpLamp(+b.dataset.track,true)})
}
function opPanel(){
 const p=sides[1],j=control(),k=index(p.times,t),n=timeIndex(p.events,t)+1;
 const phase=t<22?0:t<25?1:t<DONE?2:3;
 $('incident').classList.toggle('alarm',phase===1||phase===2);
 if(t<22)signedAt=null;
 $('ackFire').hidden=t<22;
 $('ackFire').disabled=signedAt!==null&&signedAt<=t;
 writeOp('ackFire',$('ackFire').disabled?fixed(signedAt,1)+' s acknowledged':'Acknowledge');
 writeOp('statusTitle',['Monitoring','1F fire alert','1F evacuation','Floor evacuated'][phase]);
 writeOp('eventClock','T + '+fixed(t,1)+' s');
 writeOp('statusDesc',phase===0?'1F · '+fixed(t,1)+' s since ignition · Monitoring':phase===3?'All 1,000 people reached the stairs':'North of 1003 · LED control active');
 all('#sequence span').forEach((x,i)=>x.classList.toggle('past',i<=phase));
 writeOp('envClock','FDS  '+fixed(p.times[k])+' s');
 if(overviewState!==k){
  opHTML('env',monitor[k].map((v,i)=>'<div>'+['Peak CO','Peak temp','Min. visibility'][i]+'<b>'+fixed(v,1)+'<small>'+['ppm','°C','m'][i]+'</small></b></div>').join(''));overviewState=k
 }
 let counts=[0,0,0];for(let i=0;i<data.leds.length;i++)counts[signal(i)[0]]++;
 opHTML('lampStats',[1,2,0].map(a=>'<button data-state="'+a+'" title="View segments by state"><b style="color:'+['#96aec5','#53eda5','#ff7e75'][a]+'">'+counts[a]+'</b>'+['Off','Go','Stop'][a]+'</button>').join(''));
 writeOp('cmdTime',j<0?(phase===3?'Final state':'99 segments · Standby'):'Command '+fixed(data.signals[j][0],1)+' s');
 const sig=signal(selected);
 writeOp('opReason',label(sig)+' · '+reasons[sig[3]]+(sig[2]?' → '+sig[2]:''));
 opHTML('reached','<span><b>'+n.toLocaleString('en-US')+'</b>  / 1,000</span><span>Remaining: '+(1000-n)+' people</span><strong>'+fixed(n/10,1)+'%</strong>');
 pick('#flowbar div').style.width=n/10+'%';
 E.forEach((e,i)=>{
  let q=j>=0?data.queues[j*4+i]:null,button=$('op'+e);
  opHTML(button.id,'<b>'+e+'</b><span>'+(index(p.exitTimes[i],t)+1)+'</span><span class="'+(q?.[7]?'busy':'')+'">'+(q?q[3]:'—')+'</span><span>'+(q?fixed(q[6],1)+' s':'—')+'</span>')
 });
 $('elapsed').value=t;writeOp('opTime',fixed(t,1)+' s');opHTML('opPlay',ico(playing?'pause':'play'));
 all('#eventMarks button').forEach(b=>b.classList.toggle('done',+b.dataset.at<=t))
}

function opScene(kind){
 if(kind!=='floor')lab.leave();
 if(kind==='tower'||kind==='auto'){adviceMode(false);networkMode(false);if(accessOpen)inspectDoor('')}
 sceneMode=kind;highlightLamp=false;
 if(kind==='auto')manualProjection=null;
 if(kind==='tower'){opYaw=-26;opPitch=24;opZoom=1;opX=opY=0}
 if(kind==='floor'){preset3('iso');$('quickView').value='iso'}
 requestDraw()
}
function opSeek(at,run=false){
 stop();t=clamp(+at,0,DONE);
 if(run||sceneMode==='auto'&&!network&&!advising&&!accessOpen)opScene('auto');
 else if(sceneMode==='tower')opScene('tower');
 else{sceneMode='floor';opFlat=manualProjection??opFlat}
 if(run)play();requestDraw()
}
function reviewOps(n){
 lab.leave();
 adviceMode(false);
 networkMode(false);
 stop();spin(false);operating=false;document.body.classList.remove('dispatch');switchTab(n);
 if(n===1)focusLed(selected)
}
function backToOps(){
 stop();spin(false);hideTip();probe=null;mode=0;lead=0;$('lead').value='0';
 all('[data-layer]').forEach(b=>b.classList.toggle('chosen',+b.dataset.layer===0));
 for(let k of ['lights','people','zone']){flags[k]=true;$('opt'+k).checked=true}
 if(!solid)$('solidBtn').click();
 switchTab(0);operating=true;document.body.classList.add('dispatch');t=Math.min(t,DONE);$('opSpeed').value=$('speed').value;
 if(!$('opSpeed').value){$('speed').value='4';$('opSpeed').value='4'}
 $('opLamp').value=selected;$('clouds').checked=showSmoke;$('fadeCloud').value=smokeTransparency;syncFade();
 opScene(t<22?'tower':'floor');window.scrollTo(0,0)
}
function syncFade(){
 $('fadeCloud').disabled=!$('clouds').checked;$('opacityOp').textContent=$('fadeCloud').value+'%';
 $('mist').value=$('fadeCloud').value;$('mist').dispatchEvent(new Event('input'));
 $('smokeOn').checked=$('clouds').checked;$('smokeOn').dispatchEvent(new Event('change'))
}
function locateOpLamp(i,focus){
 selected=i;$('opLamp').value=i;sceneMode='floor';highlightLamp=true;$('quickView').value='free';
 if(focus){const {a,b}=data.leds[i];azimuth=-16;elevation=49;setCam((a[0]+b[0])/2,(a[1]+b[1])/2,3.85)}requestDraw()
}
async function startDispatch(){
 $('loadtext').textContent='Loading building BIM and floor 1 records';
 await Promise.all([loadTower(),setupSensors(),setupOverlay()]);setupAdvice();
 $('statusDesc').outerHTML='<div class="opline"><div id="statusDesc"></div><button id="ackFire" hidden title="Demo only. No change to LED commands.">Acknowledge</button></div>';
 $('ackFire').onclick=()=>{signedAt=t;requestDraw()};
 $('lampStats').onclick=e=>{let b=e.target.closest('[data-state]');if(b)lampList(+b.dataset.state)};
 t=0;mode=0;selected=0;
 for(let [id,name] of Object.entries({opHelp:'help',opFull:'expand',home3:'fit',zoomIn:'plus',zoomOut:'minus',replay:'refresh'}))$(id).innerHTML=ico(icons[name]?name:'grid');
 $('opLamp').innerHTML=data.leds.map(({id},j)=>'<option value="'+j+'">'+id+'</option>').join('');
 $('opLamp').onchange=e=>locateOpLamp(+e.target.value,true);$('opLocate').onclick=()=>locateOpLamp(selected,true);
 $('opInspect').onclick=()=>reviewOps(1);$('reviewBtn').onclick=()=>reviewOps(0);$('returnOps').onclick=backToOps;
 $('buildingBtn').onclick=()=>opScene('tower');$('floorBtn').onclick=()=>{lab.leave();adviceMode(false);networkMode(false);opScene('floor')};
 $('opPlan').onclick=()=>floorDimension(true);$('opSolid').onclick=()=>floorDimension(false);
 $('startAuto').onclick=()=>{if(t>=DONE)opSeek(0,true);else{opScene('auto');if(!playing)play()}};
 $('opPlay').onclick=()=>{play();requestDraw()};$('replay').onclick=()=>lab.active?lab.restart():opSeek(0,true);
 $('opSpeed').onchange=e=>$('speed').value=e.target.value;
 $('alarmNow').onclick=()=>opSeek(22,!advising&&!lab.active);
 $('elapsed').oninput=e=>opSeek(e.target.value);
 $('clouds').onchange=syncFade;$('fadeCloud').oninput=syncFade;
 $('quickView').onchange=e=>{sceneMode='floor';highlightLamp=false;preset3(e.target.value)};
 $('home3').onclick=()=>opScene(showFloor?'floor':'tower');
 $('opFull').onclick=()=>$('full').click();
 $('opHelp').onclick=()=>dialog('Building fire simulation','<h3>Offline simulation</h3><p>The building uses LSKfull.ifc with model-relative elevations. Only floor 1 has FDS, crowd and LED data. The simulation does not connect to real detectors or controllers.</p><h3>Auto tour</h3><p>The alert starts at 22 s and movement begins at 25 s. The camera reveals floor 1, focuses north of room 1003, returns to the 3D floor and switches to plan at 68 s. Choose 3D or Plan to lock the view. Drag to pan in plan. Restart replays the full sequence. Space pauses and 1× plays in real time. Manual controls override the camera. Select Auto tour to resume.</p><h3>Monitoring and review</h3><p>Drag to rotate, right-drag to pan and scroll to zoom. Select a segment on the map or in the list. Details shows the direction, block reason and predicted queue clearance time. Compare runs shows both scenarios and individual tracks.</p><p>The panel reports extremes from valid slice cells within 4 m of the fire center. Different cells can supply different values. The FDS slice is about 1.42 m above the floor. Select an LED count to filter by state. Acknowledging the alert does not change commands. The ground map shows CO and smoke uses 3D soot data. Other floors show geometry only. Reaching the stair entrance completes the trip.</p>');
 $('eventMarks').innerHTML=[[0,'Ignition'],[22,'Alert'],[planAt,'Plan'],[100,'100 s'],[180,'180 s'],[240,'240 s'],[DONE,'Finish']].map(([a,l])=>'<button data-at="'+a+'" style="left:'+100*a/DONE+'%">'+l+'</button>').join('');
 all('#eventMarks button').forEach(b=>b.onclick=()=>opSeek(b.dataset.at));
 $('opExits').innerHTML=E.map(e=>'<button id="op'+e+'" title="Locate '+e+'"></button>').join('');
 E.forEach(e=>$('op'+e).onclick=()=>{opScene('floor');focusExit(e);$('quickView').value='free'});
 const el=$('stage');let drag;
 function manual(){
  if(sceneMode==='auto'&&!showFloor)opScene('tower');
  if(showFloor){sceneMode='floor';Object.assign(cams[0],cams[1]);$('quickView').value='free'}
 }
 function magnify(scale,x,y){
  manual();if(showFloor&&opView.mat&&opFlat){
   const cam=cams[1],z=clamp(cam.z*scale,.72,15),[a,b]=opView.mat.invert(x??opView.w/2,y??opView.h/2+29);
   setCam(a+(cam.x-a)*cam.z/z,b+(cam.y-b)*cam.z/z,z)
  }else if(showFloor&&opView.mat)zoom3(opView,scale,x??opView.w/2,y??opView.h/2);
  else opZoom=clamp(opZoom*scale,.5,4);requestDraw()
 }
 $('zoomIn').onclick=()=>magnify(1.3);$('zoomOut').onclick=()=>magnify(1/1.3);
 el.onwheel=e=>{e.preventDefault();let b=el.getBoundingClientRect();magnify(Math.exp(-clamp(e.deltaY,-200,200)*.0018),e.clientX-b.left,e.clientY-b.top)};
 el.oncontextmenu=e=>e.preventDefault();
 el.onpointerdown=e=>{if(!e.isPrimary)return;el.setPointerCapture(e.pointerId);
 drag={x:e.clientX,y:e.clientY,px:opX,py:opY,az:showFloor?azimuth:opYaw,el:showFloor?elevation:opPitch,pan:e.button!==0||e.shiftKey,mat:opView.mat,cx:cams[1].x,cy:cams[1].y,moved:false}};
 el.onpointermove=e=>{
  if(!drag){hoverAccess(e);return} $('pinTip').hidden=true;let x=e.clientX-drag.x,y=e.clientY-drag.y;if(!drag.moved&&Math.hypot(x,y)<4)return;
  drag.moved=true;manual();
  if(showFloor){if(opFlat)drag.pan=true;drag3(drag,x,y);return}
  if(drag.pan){opX=drag.px+x;opY=drag.py+y}else{opYaw=drag.az-x*.36;opPitch=clamp(drag.el+y*.26,6,82)}requestDraw()
 };
 el.onpointerup=e=>{
  if(!drag)return;let click=!drag.moved;drag=null;if(!click||!showFloor)return;
  let b=el.getBoundingClientRect(),hit=findAt({...opView,points:[]},e.clientX-b.left,e.clientY-b.top);
  const sensor=sensorAt(e),door=doorHit(e);
  if(advising&&sensor>=0&&(!hit||advisorHit(e)>=0)){
   advPin=advPin===sensor?-1:sensor;hoverAccess(e);requestDraw();return
  }
  if(door&&(!hit||accessOpen||e.altKey)&&(!network||sensor<0)){inspectDoor(door);return}
  if(!advising&&sensor>=0&&(network||!hit)){openSensor(sensor);return}
  if(hit?.[0]==='lamp')lab.active?lab.select(hit[1]):advising?setAdvLamp(hit[1]):locateOpLamp(hit[1],false)
 };
 el.onpointercancel=()=>drag=null;
 document.addEventListener('keydown',e=>{
  if(!operating||$('dialog').open||$('hub').open||['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return;
  if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.stopImmediatePropagation();e.preventDefault();opSeek(t+(e.key==='ArrowRight'?.5:-.5))}
 },true);
 new ResizeObserver(requestDraw).observe(el)
}
