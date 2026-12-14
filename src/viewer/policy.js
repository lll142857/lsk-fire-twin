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
const adviceNames={PRE:'预警前待机',DONE:'本层疏散结束',FIRE:'火源入口禁行',MISSING:'关联测点缺失，撤销绿灯',UNMAPPED:'灯段映射未确认',TRANSVERSE:'走向与通道不符',UNREACHABLE:'没有已确认的下游路径',BLOCK:'实测超限，封闭该段',FORECAST:'预计越限，暂缓引导',SETTLE:'等待新方向稳定',HOLD:'东侧连续段不允许反向导流',QUEUE:'下游拥堵，维持可行线路',RISK:'下游烟气升高，计入路径代价',GUIDE:'下游连通，推荐通行'};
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
 dialog('灯控推演 · 计算规则','<h3>01　传感器回放</h3><p>每 0.5 秒读取截至此刻的虚拟测点。沿可走廊道分别匹配空气、烟感和人流点位，教室内部测点仅供监看。壁挂空气按 1.5 m 布置，使用 FDS 约 1.42 m 切片。烟感采用板下及 1.5 m 烟雾指数，人流来自原联算轨迹。点位超过 1.5 秒未更新或缺测会暂停相关引导。模拟掉线仅影响推演，切换灯段或退出即恢复。</p>'+
 '<h3>02　局部趋势</h3><p>每秒取一次最近读数。最近 5 次均值减前 5 次均值，除以 5 秒得变化率。当前值加变化率乘预测时长，得到局部外推值。未读取未来火场。烟雾指数是相对指标。人流代价用近 5 次密度均值及当前拥堵状态。</p>'+
 '<h3>03　通道与出口</h3><p>采用项目演示判据。火源外扩 4 m，并预留身体半径。CO ≥ '+L.co+' ppm、温度 ≥ '+L.heat+' °C 或能见度 ≤ '+L.vis+' m 时封闭对应区段，预计越限先撤绿。假定门可打开。按几何候选通道图寻找累计代价最小的出口。各段步行时间按 '+planNet.walk+' m/s 计算，再按空气风险、烟雾和拥堵加权。出口附加等待代价取附近平均人数除以预设通行率，不能视作实际队尾时间。不同区域的灯段可达出口不同。</p>'+
 '<h3>04　建议与原指令</h3><p>沿用原预警和结束时刻。火源入口保留红灯。仅连通到出口且与灯段方向相符才推荐绿灯。027–040 沿用东侧单向约束。预警后方向或出口发生变化需连续稳定 3 秒才恢复绿灯。差异只统计灯色或方向。虚线是选中灯段的计算路径，沿途灯具独立审核。以上为研究演示，未经现场校验，未重算人员及门状态。</p>')
 }
}
function different(i){
 let x=advice.final[i],s=signal(i);return s[0]!==x[0]||x[0]===1&&s[1]!==x[1]
}
function updateDecision(){
 const r=advice,q=r.q,n=planNet.anchors[advLamp],ids=planNet.stations[n],a=r.final[advLamp],arch=signal(advLamp);
 let counts=[0,0,0],diff=0;
 r.final.forEach((x,i)=>{counts[x[0]]++;if(different(i))diff++});
 writeOp('advCounts','绿 '+counts[1]+'　红 '+counts[2]+'　灭 '+counts[0]);
 writeOp('advClock',fixed(q,1)+' s · 每 0.5 s 更新');
 writeOp('advDiff','灯色或方向差异 '+diff+' ›');$('advDiff').disabled=!diff||disabledProbe!==-1;
 let rows='<div><span>测点</span><span>指标</span><span>当前</span><span>'+(advHorizon?'+'+advHorizon+' s':'当前')+'</span></div>';
 for(let [k,f,title] of [[0,2,'CO ppm'],[0,0,'温度 °C'],[0,1,'能见度 m'],[1,5,'顶下烟 %'],[1,9,'1.5m 烟 %'],[2,7,'密度 人/㎡']]){
  let id=ids[k],z=r.sensors[id];
  const cell=(v,alert)=>'<strong'+(alert?' style="color:#ff936e"':'')+'>'+(v==null?'—':fixed(v,precision[f]))+'</strong>';
  const L=net.limits,forecast=z?.trend[f];
  const alert=f===0?forecast>=L.heat:f===1?forecast<=L.vis:f===2?forecast>=L.co:f===5?forecast>=5:f===7?forecast>=L.dense:false;
  rows+='<div><span>'+stations[id].id+'</span><span>'+title+'</span>'+cell(z?.v[f],z?.flags[f]>=2)+cell(forecast,alert)+'</div>'
 }
 opHTML('advMeasures',rows);
 const p=r.sensors[ids[2]];
 writeOp('advSource',disabledProbe!==-1?stations[disabledProbe].id+' 模拟离线':p?'人流区 '+p.v[6]+' 人 · '+networks.P.labels[p.state]:'人流缺测');
 writeOp('advFail',disabledProbe===-1?'模拟空气点掉线':'恢复测点');
 $('advFail').setAttribute('aria-pressed',disabledProbe!==-1);
 $('advVerify').hidden=!(advHorizon&&q+advHorizon<=DONE&&a[3]==='FORECAST');
 let check=advHorizon?'等待历史样本':'当前模式未启用趋势预测';
 if(advHorizon&&q>=advHorizon+10){
  const earlier=advSensors(q-advHorizon,ids[0])[ids[0]],now=r.sensors[ids[0]];
  if(earlier&&now){
   const prior=earlier.trend[1],vis=now.v[1];
   const miss=prior<=net.limits.vis&&vis>net.limits.vis?' · 误报':prior>net.limits.vis&&vis<=net.limits.vis?' · 漏报':'';
   check=advHorizon+'s 前预测能见度 '+fixed(prior,1)+' m · 现值 '+fixed(vis,1)+' m'+miss
  }else check='测点离线，无法回测'
 }
 writeOp('advBacktest',check);
 $('advBacktest').style.color=/误报|漏报/.test(check)?'#ffac71':'';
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
 writeOp('advCost',e>=0?E[e]+' · '+fixed(distance,1)+' m · 拥堵点 '+jams.size:'无推荐方向');
 let risk=worst&&worst.risk>.01?'关注 '+stations[worst.i].id:'沿途烟气平稳';
 writeOp('advRoute',(e>=0?risk:adviceNames[a[3]])+'　·　出口等待估算');
 opHTML('advExits',r.wait.map((v,i)=>'<div class="'+(e===i?'chosen':'')+'"><small>'+E[i]+' </small><strong>'+(v==null?'暂停':fixed(v,1)+' s')+'</strong></div>').join(''));
 const tile=(name,s)=>'<div><small>'+name+'</small><strong style="color:'+['#bacede','#64e9ac','#ff8283'][s[0]]+'">'+label(s)+(s[2]?' '+s[2]:'')+'</strong></div>';
 opHTML('advDecision',tile('原指令',arch)+tile('建议',a));
 let why=adviceNames[a[3]];
 if(['FORECAST','BLOCK'].includes(a[3])){
  const L=net.limits,v=r.sensors[ids[0]][a[3]==='BLOCK'?'v':'trend'];
  why=stations[ids[0]].id+' '+(a[3]==='BLOCK'?'当前':'预计')+(v[1]<=L.vis?'能见度 ≤ '+L.vis+' m':v[2]>=L.co?'CO ≥ '+L.co+' ppm':'温度 ≥ '+L.heat+' °C')+(a[3]==='BLOCK'?'，禁行':'，撤绿')
 }
 writeOp('advWhy',why);
 let history='';
 if(q>=32){
  const old=adviceFrame(q-10).final[advLamp];
  history='10 秒前建议 '+label(old)+(old[2]?' '+old[2]:'')+'　·　'
 }
 writeOp('advHistory',history+'未驱动人员或设备')
}
function renderAdvice(c,w,h){
 const key=[advice.q,advLamp,advHorizon,disabledProbe].join('/');
 if(eventKey!==key){eventKey=key;updateDecision()}
 $('floorBtn').classList.remove('active');
 writeOp('viewName','灯控推演 · '+data.leds[advLamp].id);
 writeOp('sceneNote','离线推演　·　原火场回放　·　点击灯段查看依据');
 opHTML('opLegend','<i style="background:#5ff49b"></i>建议通行<i style="background:#ff6068"></i>禁行<i style="background:#ffda66"></i>选中路径');
 const proj=opView.mat.project;
 c.save();
 c.lineJoin='round';c.strokeStyle='#ffda66';c.lineWidth=2.4;c.setLineDash([6,5]);
 c.beginPath();for(let pt of currentAdvPath)c.lineTo(...proj(...pt));c.stroke();c.setLineDash([]);
 const {a,b}=data.leds[advLamp], [x,y]=proj((a[0]+b[0])/2,(a[1]+b[1])/2);
 c.beginPath();c.arc(x,y,12,0,Math.PI*2);c.stroke();
 c.font='bold 13px Consolas';c.textAlign='center';c.lineWidth=4;c.strokeStyle='#041426';c.fillStyle='#ffdf75';
 c.strokeText(data.leds[advLamp].id,x,y-18);c.fillText(data.leds[advLamp].id,x,y-18);c.restore()
}
