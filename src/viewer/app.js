'use strict';
const $=id=>document.getElementById(id),all=(q,e=document)=>Array.from(e.querySelectorAll(q)),pick=(q,e=document)=>e.querySelector(q);
const icons={cube:'M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10',orbit:'M20 9a8 8 0 1 0 0 6m-2-9 2 3 2-3M5 10c-7 4-1 7 7 6s12-4 9-6',move:'M12 2v20M2 12h20M9 5l3-3 3 3m4 4 3 3-3 3m-4 4-3 3-3-3m-4-4-3-3 3-3',refresh:'M20 11a8 8 0 1 0-1 5M20 4v7h-7',grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',bulb:'M9 18h6M10 21h4M8 15C8 12 5 12 5 8a7 7 0 1 1 14 0c0 4-3 4-3 7ZM12 15v-5m-2-2 2 2 2-2',person:'M4 21v-2a8 6 0 0 1 16 0v2M16.5 7a4.5 4.5 0 1 1-9 0 4.5 4.5 0 1 1 9 0',chart:'M3 3v18h18M8 16v-5m5 5V5m5 11V8',help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 4.5 2.6Q12 12.4 12 14m0 3h.01',download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',full:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',fire:'M12 2c1 6-5 6-4 11-2-1-2-3-2-4-7 12 11 18 13 6 1-6-4-9-7-13zM11 21q-3-4 2-8 4 6 0 8',layers:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',down:'M6 9l6 6 6-6',fit:'M8 4H4v4m12-4h4v4M4 16v4h4m8 0h4v-4M8 8h8v8H8z',start:'M5 5v14m14-14L8 12l11 7z',back:'M17 5 6 12l11 7z',play:'M7 4v16l13-8z',pause:'M6 4h4v16H6zM14 4h4v16h-4z',step:'M7 5l11 7-11 7z',close:'M6 6l12 12M6 18 18 6',plus:'M5 12h14M12 5v14',minus:'M5 12h14',expand:'M14 4h6v6m0-6-7 7M10 20H4v-6m0 6 7-7',flow:'M3 18l6-7 4 3 8-10M3 3v18h18',door:'M3 21h18M6 21V3h12v18M14 12h1',pulse:'M2 12h5l3-8 4 16 3-8h5',pin:'M12 22q8-8 8-13a8 8 0 1 0-16 0q0 5 8 13M15 9a3 3 0 1 1-6 0 3 3 0 1 1 6 0',cross:'M2 12h5m10 0h5M12 2v5m0 10v5M19 12a7 7 0 1 1-14 0 7 7 0 1 1 14 0'};
function ico(n){return '<i data-icon="'+n+'"><svg viewBox="0 0 24 24" fill="'+(['play','pause','step','back'].includes(n)?'currentColor':'none')+'" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+icons[n]+'"/></svg></i>'}
all('i[data-icon]').forEach(i=>i.outerHTML=ico(i.dataset.icon));
const data=window.f01Archive;
const sides=data.sides,team=['无 LED','有 LED'],cols=['#ffb766','#50e1d1'],END=sides[0].stats.end_s,DONE=sides[1].stats.end_s;
const clamp=(x,a,b)=>Math.min(b,Math.max(a,x)),fixed=(x,n=2)=>Number(x).toFixed(n),fmt=x=>x==null?'—':fixed(x)+' s',pad=x=>String(x).padStart(3,'0'),pct=(a,b)=>fixed(100*(a-b)/a,1)+'%';
const reasons={PRE:'尚未预警，全部熄灭',END:'疏散结束，撤销通行指示',TRANSVERSE:'方向投影不足或锚点偏远',UNKNOWN_MAPPING:'路径映射未确认，保持熄灭',FIRE_ENTRY:'已知禁行入口，保持红灯',ROUTE:'下游连通，正常推荐',KEEP_ROUTE:'下游拥堵，保留既定通行方向',NO_PATH:'无路可达',LIVE_BLOCK:'当前烟场屏蔽路径',UNKNOWN_HORIZON:'预测时域不足'};
const flags={people:true,lights:true,doors:true,rooms:true,zone:true,trails:false};
let t=100,tab=0,mode=0,lead=0,selected=26,uid=803,expanded=-1,playing=false,lastTick=0,ready=false,redraw=0,toastId=0,frame=0,follow=false,filterRoom='',manualCam=false;
const cams=[{},{}],views=[{},{}],floor=new Path2D(),E=['E1','E2','E3','E4'],N=data.nx*data.ny;
data.floor.forEach(r=>{r.forEach(([x,y],k)=>k?floor.lineTo(x,y):floor.moveTo(x,y));floor.closePath()});data.floor=null;
const contact=Array.from({length:1000},()=>[]);data.contacts.forEach(e=>contact[e[1]-1].push(e));
const onholds=new Map(data.holds.map(h=>[h.person_id-1,h]));
function index(a,q,f=x=>x){let l=0,h=a.length;while(l<h){let k=(l+h)>>1;if(f(a[k])<=q)l=k+1;else h=k}return l-1}
const timeIndex=(a,q)=>index(a,q,r=>r[0]),control=()=>t<22||t>=DONE?-1:timeIndex(data.signals,t);
function signal(j){if(t<22)return [0,0,null,'PRE',null];const c=data.signals[timeIndex(data.signals,t)][1][j];return t>=DONE&&c[0]!==2?[0,0,null,'END',null]:c}
function label(c){return c[0]===2?'红灯禁行':!c[0]?'熄灭':c[1]===1?'正向绿灯':'反向绿灯'}
const density=()=>Math.min(2,Math.max(1.5,devicePixelRatio));
async function unpack(s,C){let raw=atob(s),a=new Uint8Array(raw.length);for(let i=0;i<a.length;i++)a[i]=raw.charCodeAt(i);let ds=new Blob([a]).stream().pipeThrough(new DecompressionStream('gzip'));return new C(await new Response(ds).arrayBuffer())}
async function initSide(p,i){
 [p.pos,p.samples,p.who]=await Promise.all([unpack(p.pos,Int16Array),unpack(p.samples,Float32Array),unpack(p.who,Uint8Array)]);
 for(let j=2000;j<p.pos.length;j++)p.pos[j]+=p.pos[j-2000];
 p.end=p.stats.end_s;p.exits=[];p.exitTimes=E.map(()=>[]);p.events.forEach(e=>{p.exits[e[1]]=e;p.exitTimes[e[2]-1].push(e[0])});
 p.len=p.who.length;p.cum=[new Float64Array(p.len),new Float64Array(p.len)];
 for(let i=1000;i<p.len;i++){let j=i-1000,dt=clamp(p.exits[i%1000][0]-Math.floor(j/1000)/2,0,.5);
 for(let m=0;m<2;m++)p.cum[m][i]=p.cum[m][j]+Math.max(0,p.samples[m*p.len+j])*dt}
 p.layer=[];p.heat=document.createElement('canvas');p.heat.width=data.nx;p.heat.height=data.ny;p.heatKey='';p.cache=new Map();
 p.open={};p.firsts=p.first.filter(x=>x>=0).sort((a,b)=>a-b);
}
function fieldLoad(p,n){
 if(n<0||p.layer[n]||p.cache.has(n))return;
 const prom=unpack(p.fields[n],Uint8Array).then(v=>{p.layer[n]=v;p.fields[n]='';p.cache.delete(n);requestDraw()}).catch(()=>notify('烟场数据加载失败，请重新打开文件'));
 p.cache.set(n,prom)
}
function loc(p,i,q=t){
 let ev=p.exits[i];if(q>=ev[0])return null;
 let tick=Math.floor(q*10+1e-8),j=2000*tick+i*2,x=p.pos[j]/200,y=p.pos[j+1]/200;
 let last=(tick+1)/10>=ev[0],r=clamp((q-tick/10)/((last?ev[0]:(tick+1)/10)-tick/10),0,1);
 return [x+r*((last?ev[3]:p.pos[j+2000]/200)-x)+110*(1-(last?r:0)),y+r*((last?ev[4]:p.pos[j+2001]/200)-y)+25*(1-(last?r:0))]
}
function sample(p,i,q=t){
 let e=p.exits[i],at=Math.min(q,e[0]),k=Math.min(Math.floor(at*2),Math.ceil(e[0]*2)-1),j=k*1000+i,x=p.samples[j],y=p.samples[p.len+j],dt=at-k/2;
 return {co:x,temp:y+20,vis:p.samples[2*p.len+j],est:!!(p.who[j]&8),goal:(p.who[j]&7)||0,at:k/2,dc:p.cum[0][j]+dt*x,dh:p.cum[1][j]+dt*Math.max(0,y),done:q>=e[0]}
}
function stats(p,q=t){
 let n=timeIndex(p.events,q)+1,co=0,heat=0,peak=0,hot=0,seen=0;
 for(let j=0;j<1000;j++){let v=sample(p,j,q);co+=v.dc;heat+=v.dh;if(!v.done){peak=Math.max(peak,v.co);hot=Math.max(hot,v.temp);seen++}}
 return {n,co:co/1000,heat:heat/1000,peak:seen?peak:null,hot:seen?hot:null,inside:index(p.firsts,q)+1,ex:p.exitTimes.map(x=>index(x,q)+1)}
}
function notify(x){$('toast').hidden=false;$('toast').textContent=x;clearTimeout(toastId);toastId=setTimeout(()=>$('toast').hidden=true,3300)}
function requestDraw(){if(!ready||redraw)return;redraw=requestAnimationFrame(()=>{redraw=0;render()})}
function setTime(x,pause=true){if(!Number.isFinite(+x))return;if(pause)stop();t=clamp(+x,0,END);requestDraw()}
function stop(){playing=false;if(operating&&ready)requestDraw();cancelAnimationFrame(frame);$('play').innerHTML=ico('play')}
function play(){if(playing)return stop();if(t>=(operating?DONE:END)){t=0;if(operating&&!lab.active)opScene('auto')}playing=true;$('play').innerHTML=ico('pause');lastTick=performance.now();frame=requestAnimationFrame(tick)}
function tick(now){if(!playing)return;let dt=now-lastTick;if(dt>31){lastTick=now;t=Math.min(operating?DONE:END,t+Math.min(dt,200)*+$('speed').value/1000);render()}if(t>=(operating?DONE:END))stop();else frame=requestAnimationFrame(tick)}
function setCam(x=166,y=62.9,z=1){
 cams.forEach(c=>Object.assign(c,{x,y,z}));manualCam=false;
 $('viewPreset').value=x===166&&y===62.9&&z===1&&tab!==2?(azimuth===-24&&elevation===37?'iso':azimuth===0&&elevation===72?'high':'free'):'free';
 requestDraw()
}
function focusLed(i){selected=i;$('lamp').value=i;const l=data.leds[i];setCam((l.a[0]+l.b[0])/2,(l.a[1]+l.b[1])/2,clamp(45/Math.max(1,Math.hypot(l.b[0]-l.a[0],l.b[1]-l.a[1])),2.6,5.5))}
function focusExit(g){if(tab===3)switchTab(0);follow=false;let [x,y]=data.goals[g];setCam(x,g==='E4'?y+5:y,3.9)}
function locatePerson(){cams.forEach((c,i)=>{const p=sides[i],v=loc(p,uid)||p.exits[uid].slice(3);Object.assign(c,{x:v[0],y:v[1],z:manualCam?c.z:4})})}
function zoom(p,ratio,px=p.w/2,py=p.h/2){
 if(solid)return zoom3(p,ratio,px,py);
 if(!p.s)return;const c=cams[p.i],z=clamp(c.z*ratio,.72,15),dx=(px-p.w/2)*(1-c.z/z)/p.s,dy=(py-p.h/2)*(1-c.z/z)/p.s;
 if(follow){manualCam=true;cams.forEach(v=>v.z=z)}else setCam(c.x+dx,c.y-dy,z);requestDraw()
}
const fireX=(data.fire[0]+data.fire[1])/2,fireY=(data.fire[2]+data.fire[3])/2;
const names=['CO 浓度','温度','能见度'],units=['ppm','°C','m'],ends=['0 – 20+ ppm','20 – 60+ °C','30 – 0 m'];
const stops=[[0,38,72,106,0],[.07,46,133,183,118],[.21,45,173,169,166],[.48,247,197,73,202],[1,255,67,33,231]];
function heat(p){
 if(mode<0)return null;
 const a=t+lead;if(a>p.times.at(-1))return null;
 let k=index(p.times,a);if(k<0)return null;
 const key=mode+':'+k;
 if(!p.layer[mode]){fieldLoad(p,mode);return null}
 if(p.heatKey===key)return p.heat;
 const ctx=p.heat.getContext('2d'),im=ctx.createImageData(data.nx,data.ny),buf=im.data,L=p.layer[mode];
 for(let x=0;x<data.nx;x++)for(let y=0;y<data.ny;y++){
 const v=L[k*N+x*data.ny+y];if(v===255)continue;
 let r=clamp(mode===2?1-v/240:v/(mode?160:200),0,1);if(!r)continue;
 let j=1;while(stops[j][0]<r)j++;
 let a=stops[j-1],b=stops[j],q=(r-a[0])/(b[0]-a[0]),ix=(y*data.nx+x)*4;for(let u=0;u<4;u++)buf[ix+u]=a[u+1]+(b[u+1]-a[u+1])*q
 }
 ctx.putImageData(im,0,0);p.heatKey=key;return p.heat
}
function surface(canvas){
 let w=canvas.clientWidth,h=canvas.clientHeight,r=density();if(!w||!h)return;
 if(canvas.width!==Math.round(w*r)||canvas.height!==Math.round(h*r)){canvas.width=Math.round(w*r);canvas.height=Math.round(h*r)}
 let ctx=canvas.getContext('2d');ctx.setTransform(r,0,0,r,0,0);ctx.clearRect(0,0,w,h);return [ctx,w,h,r]
}

let probe=null;
function placeProbe(x,y,door=null){
 probe={x,y,door};for(let p of sides)for(let i=0;i<3;i++)fieldLoad(p,i);
 requestDraw()
}
function probeStatus(){
 const box=$('probe');box.hidden=!probe||tab===3;
 if(box.hidden)return;
 const {x,y,door}=probe;
 const ix=Math.floor((x-data.origin[0])/.405),iy=Math.floor((y-data.origin[1])/.405);
 let html='<div class="probetitle">'+ico('cross')+'<div><b>'+(door?'门 '+door:'火场测点')+'</b><small>XY '+fixed(x)+', '+fixed(y)+' m</small></div></div>';
 sides.forEach((p,i)=>{
  const time=t+lead,k=index(p.times,time);
  let reading='';let valid=ix>=0&&iy>=0&&ix<data.nx&&iy<data.ny;
  if(k<0||time>p.times.at(-1))reading='超出火场时域';
  else if(!p.layer[0]||!p.layer[1]||!p.layer[2])reading='正在读取切片…';
  else{
   let raw=p.layer.map(l=>l[k*N+ix*data.ny+iy]);
   if(!valid||raw.includes(255))reading='此处无有效烟场网格';
   else reading=raw.map((v,j)=>{
    const val=[v/10,20+v/4,v/8][j];
    let hot=[v>=200,v>=160,v<24][j],prefix=v===254?'≥':(j===1&&v===0?'≤':'≈');
    return '<span'+(hot?' class="warn"':'')+'>'+['CO','温度','能见度'][j]+' '+prefix+fixed(val,[1,2,3][j])+' '+units[j]+'</span>'
   }).join(' ')
  }
  let open='';
  if(door&&t<=p.times.at(-1)){open='已关';for(let [ts,id,s] of p.door){if(ts>t)break;if(door===id)open=s?'已开':'已关'}}
  html+='<div class="readout"><div><b class="'+(i?'b':'a')+'">'+team[i]+'</b> '+open+' <small>'+(time<=p.times.at(-1)?'切片 '+fmt(p.times[k]):'')+'</small></div>'+reading+'</div>'
 });
 box.innerHTML=html+'<button aria-label="移除测点" title="移除测点" id="removeProbe">'+ico('close')+'</button>'
}
function plotProbe(c,x,y){
 if(!probe)return;
 const px=x(probe.x),py=y(probe.y);
 c.save();c.translate(px,py);c.strokeStyle='#06111b';c.lineWidth=3.4;c.beginPath();c.arc(0,0,7,0,Math.PI*2);
 for(let d of [-1,1]){c.moveTo(3*d,0);c.lineTo(13*d,0);c.moveTo(0,3*d);c.lineTo(0,13*d)}
 c.stroke();c.strokeStyle='white';c.lineWidth=1.35;c.stroke();c.restore()
}
function mapView(i,a){
 const p=sides[i],v=views[i],camera=cams[i],card=$('map'+i);
 if(card.hidden)return;
 const u=surface(v.canvas);if(!u)return;
 const [c,w,h,dpi]=u,{x:cx,y:cy,z}=camera,s=Math.min((w-26)/100,(h-24)/66)*z;
 const X=x=>(x-cx)*s+w/2,Y=y=>(cy-y)*s+h/2;
 Object.assign(v,{w,h,s,X,Y,cx,cy});
 $('count'+i).textContent=a.n.toLocaleString('en-US');$('bar'+i).style.width=(a.n/10)+'%';$('pc'+i).textContent=fixed(a.n/10,1)+'%';
 $('badge'+i).textContent=t>=p.end?'已完成':t<25?'等待起步':'疏散中';
 let meters=[.2,.5,1,2,5,10,20,50].filter(x=>x*s<(w<460?43:76)).at(-1)||.2;
 $('scale'+i).style.width=meters*s+'px';$('scale'+i).textContent=meters+' m';
 let k=index(p.times,t+lead);
 $('stamp'+i).textContent=mode<0?'1F · 平面':t+lead>p.times.at(-1)?(t>=p.end?'该组场记录结束':'超出火场时域'):!p.layer[mode]?'加载场数据…':(lead?'前瞻 +'+lead+' s  ·  ':'')+'FDS  '+fixed(p.times[k])+' s';
 if(solid)drawScene(i,v,p,c,w,h,dpi,camera);
 else drawPlan(i,v,p,c,w,h,dpi);
 if(i&&tab===1&&t<=DONE&&typeof renderAdviceSensors==='function')renderAdviceSensors(c,w,h,v)
}
function drawPlan(i,v,p,c,w,h,dpi,overhead=null){
 const {X,Y,cx,cy,s}=v;
 const key=[w,h,s,cx,cy,dpi].join(':');
 if(v.bgkey!==key){
  v.bgkey=key;const bg=v.bg;bg.width=v.canvas.width;bg.height=v.canvas.height;
  const b=bg.getContext('2d');b.setTransform(dpi*s,0,0,-dpi*s,dpi*X(0),dpi*Y(0));b.lineJoin='round';
  b.fillStyle='#162434';b.strokeStyle='#35485b';b.lineWidth=1.4/s;
  b.save();b.translate(0,-Math.min(.42,2.4/s));b.fill(floor,'evenodd');b.stroke(floor);b.restore();
  const color=b.createLinearGradient(120,92,197,30);color.addColorStop(0,'#304358');color.addColorStop(.5,'#253b4d');color.addColorStop(1,'#2a4155');b.fillStyle=color;
  b.fill(floor,'evenodd');b.strokeStyle='#647f94';b.lineWidth=clamp(s*.09,.64,1.35)/s;b.stroke(floor);
 }
 c.drawImage(v.bg,0,0,w,h);
 let H=heat(p);
 if(H){c.save();c.translate(X(0),Y(0));c.scale(s,-s);c.imageSmoothingEnabled=false;c.drawImage(H,...data.origin,.405*data.nx,.405*data.ny);c.restore()}
 if(overhead)drawVolume(c,overhead,w,h,i);
 function text(str,x,y,color,size=11,weight=550){
 c.font=weight+' '+size+'px "Segoe UI","Microsoft YaHei",sans-serif';c.textAlign='center';c.textBaseline='middle';c.lineJoin='round';c.lineWidth=2.5;c.strokeStyle='#101d2bec';c.strokeText(str,x,y);c.fillStyle=color;c.fillText(str,x,y)}
 if(flags.rooms){
  for(let [room,[x,y]] of Object.entries(data.labels)){
   if(s<10&&!['1001','1003','1005','1007','1011','1014','1036','1034','1032','1027'].includes(room))continue;
   if(s<5&&!['1003','1011','1034'].includes(room))continue;
   if(X(x)<0||X(x)>w||Y(y)<0||Y(y)>h)continue;text(room,X(x),Y(y),s<9?'#a5b8c9':'#c6d6e2',clamp(8+s*.25,9,14))
  }
 }
 if(flags.zone){
  const [x0,x1,y0,y1]=data.fire;
  c.save();c.setLineDash([4,4]);c.strokeStyle='#ff8b63';c.lineWidth=1.25;c.fillStyle='#fb623c19';c.beginPath();c.roundRect(X(x0-4),Y(y1+4),(x1-x0+8)*s,(y1-y0+8)*s,4*s);c.fill();c.stroke();c.restore()
 }
 if(flags.doors||probe?.door){
  const open={};if(t<=p.times.at(-1)){for(let [dt,id,st] of p.door){if(dt>t)break;open[id]=st}
  if(flags.doors)for(let [id,[x,y,dx,dy,b]] of Object.entries(data.doors)){c.strokeStyle=open[id]?'#55baff':'#fa9560';c.lineWidth=clamp(s*.19,1.5,4);c.beginPath();c.moveTo(X(x-dx*b/2),Y(y-dy*b/2));c.lineTo(X(x+dx*b/2),Y(y+dy*b/2));c.stroke()}}p.open=open
 }
 let active=tab===2;
 if(flags.trails||active)for(let j=0;j<1000;j++){
  const chosen=active&&uid===j;if(!chosen&&(!flags.trails||t>p.exits[j][0]))continue;
  let stop=Math.min(t,p.exits[j][0]),begin=chosen?25:Math.max(25,stop-3);if(stop<begin)continue;
  c.beginPath();for(let at=begin;at<=stop;at+=chosen?.2:.5){let xy=loc(p,j,at);if(xy)c.lineTo(X(xy[0]),Y(xy[1]))}
  let end=loc(p,j,stop)||p.exits[j].slice(3);c.lineTo(X(end[0]),Y(end[1]));c.lineWidth=chosen?2:1;c.strokeStyle=cols[i]+(chosen?'ed':'59');c.stroke()
 }
 if(i&&flags.lights)for(let j=0;j<data.leds.length;j++){
  let {a,b}=data.leds[j],[state,dir]=previewSignal(j);if(dir<0)[a,b]=[b,a];
  let dx=X(b[0])-X(a[0]),dy=Y(b[1])-Y(a[1]),len=Math.hypot(dx,dy);
  if(Math.max(X(a[0]),X(b[0]))<-10||Math.min(X(a[0]),X(b[0]))>w+10||Math.max(Y(a[1]),Y(b[1]))<-10||Math.min(Y(a[1]),Y(b[1]))>h+10)continue;
  c.save();c.translate(X(a[0]),Y(a[1]));c.rotate(Math.atan2(dy,dx));c.lineCap='round';
  function strip(col,thick){c.strokeStyle=col;c.lineWidth=thick;c.beginPath();c.moveTo(0,0);c.lineTo(len,0);c.stroke()}
  const width=clamp(s*.24,2,6);
  if(tab===1&&selected===j)strip('#ffe486',width+5);
  if(state){strip(state===1?'#3bf2953d':'#ff5d6549',width+4)}
  strip(['#7790a58a','#51f6a1','#ff4e63'][state],state===2?width+2:state?width:Math.max(1,width*.38));
  if(state===1&&len>3.2){const step=clamp(s*1.7,17,38),size=Math.min(4.6,Math.max(2,width*.93),len*.3);
   c.lineWidth=clamp(s*.12,1.1,2.3);c.strokeStyle='#e4fff0';c.lineJoin='round';
   for(let x=len<step?len*.69:((t*14)%step);x<=len;x+=step){if(x<size)continue;c.beginPath();c.moveTo(x-size,-size);c.lineTo(x,0);c.lineTo(x-size,size);c.stroke()}
  }
  if(state===2&&len>6){c.fillStyle='white';c.fillRect(len/2-1,-2,2,4)}
  c.restore()
 }
 v.points=[];
 if(flags.people){
  c.save();c.fillStyle=cols[i];c.strokeStyle='#0b1924';c.lineWidth=.7;
  const radius=clamp(.2*s,1.63,16);
  for(let j=0;j<1000;j++){
   let xy=loc(p,j);if(!xy)continue;let x=X(xy[0]),y=Y(xy[1]);if(x<-16||x>w+16||y<-16||y>h+16)continue;
   v.points.push([x,y,j]);c.beginPath();c.arc(x,y,radius,0,Math.PI*2);c.fill();c.stroke()
  }
  c.restore()
 }
 const fx=X(fireX),fy=Y(fireY);
 if(fx>-40&&fx<w+40&&fy>-40&&fy<h+40){
  c.save();c.translate(fx,fy);const r=clamp(.8*s,9,21);let halo=c.createRadialGradient(0,0,0,0,0,r*2.4);halo.addColorStop(0,'#ff632eae');halo.addColorStop(1,'#ff672200');c.fillStyle=halo;c.fillRect(-r*2.4,-r*2.4,r*4.8,r*4.8);c.beginPath();c.arc(0,0,r,0,Math.PI*2);c.fillStyle='#f25a30';c.fill();c.strokeStyle='#ffbb8b';c.lineWidth=1;c.stroke();c.scale(r/13,r/13);c.translate(-12,-12);c.fillStyle='#fff4db';c.fill(new Path2D(icons.fire),'evenodd');c.restore()
 }
 for(let [n,[x,y]] of Object.entries(data.goals)){
  let ax=X(x),ay=Y(y)+clamp(1.7*s,10,19);c.fillStyle='#0b1d2e';c.strokeStyle='#8bb3d2';c.lineWidth=.9;c.beginPath();c.roundRect(ax-13,ay-8,26,16,4);c.fill();c.stroke();text(n,ax,ay,'#e1f2ff',11,700)
 }
 plotProbe(c,X,Y);
 function ring(x,y,tag){c.beginPath();c.arc(x,y,clamp(s*.32,8,20),0,Math.PI*2);c.strokeStyle='#ffe586';c.lineWidth=2.1;c.stroke();text(tag,x,y-clamp(s*.32,8,20)-10,'#fff1a3',12,700)}
 if(tab===1){let l=data.leds[selected];ring(X((l.a[0]+l.b[0])/2),Y((l.a[1]+l.b[1])/2),pad(selected+1))}
 if(active){const xy=loc(p,uid)||p.exits[uid].slice(3);ring(X(xy[0]),Y(xy[1]),'#'+(uid+1)+(p.exits[uid][0]<=t?' 已到达':''))}
}
function showTip(e,html){
 const el=$('tip');el.innerHTML=html;el.hidden=false;
 el.style.left=clamp(e.clientX+14,6,innerWidth-el.offsetWidth-8)+'px';el.style.top=clamp(e.clientY+16,6,innerHeight-el.offsetHeight-6)+'px'
}
function hideTip(){$('tip').hidden=true}
function findAt(v,x,y){
 let best=Math.max(7,.25*v.s),hit=null;
 function segment(ax,ay,bx,by,type,id){
  let dx=bx-ax,dy=by-ay,r=clamp(((x-ax)*dx+(y-ay)*dy)/(dx*dx+dy*dy||1),0,1),d=Math.hypot(x-ax-r*dx,y-ay-r*dy);
  if(d<best){best=d;hit=[type,id]}
 }
 if(solid)for(let r of v.segments)segment(...r);
 if(!solid&&flags.lights&&v.i)data.leds.forEach(({a,b},j)=>segment(v.X(a[0]),v.Y(a[1]),v.X(b[0]),v.Y(b[1]),'lamp',j));
 if(hit&&tab===1)return hit;
 if(!solid&&flags.doors&&t<=sides[v.i].times.at(-1))for(let [id,[a,b,dx,dy,w]] of Object.entries(data.doors))segment(v.X(a-dx*w/2),v.Y(b-dy*w/2),v.X(a+dx*w/2),v.Y(b+dy*w/2),'door',id);
 for(let [a,b,id] of v.points){let d=Math.hypot(a-x,b-y);if(d<best||(tab===2&&d<4&&hit?.[0]!=='user')){best=d;hit=['user',id]}}
 return hit
}
function bindMap(i){
 let v=views[i],p=sides[i],el=$('canvas'+i);Object.assign(v,{i,canvas:el,bg:document.createElement('canvas'),points:[]});
 el.oncontextmenu=e=>{if(solid)e.preventDefault()};
 const pos=e=>{let b=el.getBoundingClientRect();return [e.clientX-b.left,e.clientY-b.top]};
 el.onwheel=e=>{e.preventDefault();hideTip();zoom(v,Math.exp(-clamp(e.deltaY,-200,200)*.0018),...pos(e))};
 let drag=null;
 el.onpointerdown=e=>{if(!ready||!e.isPrimary)return;el.setPointerCapture(e.pointerId);drag={x:e.clientX,y:e.clientY,cx:v.cx,cy:v.cy,moved:false,pan:panMode||e.button!==0||e.shiftKey,az:azimuth,el:elevation,mat:v.mat};if(solid)spin(false);hideTip()};
 el.onpointermove=e=>{
  if(!ready||!v.s)return;
  if(drag){let dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(Math.hypot(dx,dy)>4||drag.moved){drag.moved=true;if(solid)return drag3(drag,dx,dy);follow=false;setCam(drag.cx-dx/v.s,drag.cy+dy/v.s,cams[i].z)}return}
  if(playing)return;
  let [x,y]=pos(e),hit=findAt(v,x,y);
  if(hit){el.style.cursor='pointer';let [kind,j]=hit;
   if(kind==='lamp'){let sig=signal(j);showTip(e,'<b>'+data.leds[j].id+' · '+label(sig)+'</b><br>'+reasons[sig[3]]+' '+(sig[2]||'')+'<br>点击查看决策')}
   if(kind==='user'){let r=sample(p,j);showTip(e,'<b>'+team[i]+'　#'+(j+1)+' · '+data.room[j]+'</b><br>目标 '+(r.goal?'E'+r.goal:'待定')+'　'+fixed(r.co)+' ppm　'+fixed(r.temp,1)+' °C<br>点击对比两组轨迹')}
   if(kind==='door')showTip(e,'<b>'+j+'</b>　'+(p.open[j]?'已开启':'已关闭'))
   return
  }
  el.style.cursor='grab';hideTip();
  if(mode>=0&&p.layer[mode]&&t+lead<=p.times.at(-1)){
   const coord=ground(v,x,y);
   let ix=Math.floor((coord[0]-data.origin[0])/.405),iy=Math.floor((coord[1]-data.origin[1])/.405);
   if(ix>=0&&iy>=0&&ix<data.nx&&iy<data.ny){let k=index(p.times,t+lead),val=p.layer[mode][k*N+ix*data.ny+iy];
    if(val<255)showTip(e,names[mode]+'　<b>'+(val===254?'≥':'≈')+fixed([val/10,20+val/4,val/8][mode],2)+' '+units[mode]+'</b><br>火场切片 '+fmt(p.times[k]))
   }
  }
 };
 el.onpointerup=e=>{
  if(!drag)return;let moved=drag.moved;drag=null;if(moved)return;
  let [mx,my]=pos(e),hit=e.shiftKey?null:findAt(v,mx,my);hideTip();
  if(!hit){placeProbe(...ground(v,mx,my));return}
  if(hit[0]==='door'){const [dx,dy]=data.doors[hit[1]];placeProbe(dx,dy,hit[1]);return}
  if(hit[0]==='lamp'){stop();switchTab(1);focusLed(hit[1])}
  if(hit[0]==='user'){stop();uid=hit[1];switchTab(2);follow=true;manualCam=false;requestDraw()}
 };
 el.onpointercancel=()=>drag=null;el.onpointerleave=hideTip
}

function cardTitle(icon,title,extra=''){return '<div class="cardtitle">'+ico(icon)+title+extra+'</div>'}
const pair='<div class="legendpair"><span class="a">无 LED</span><span class="b">有 LED</span></div>';
const table=(head,rows,cls='')=>'<table class="'+cls+'"><thead><tr>'+head.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
function mapHTML(i){
 return '<section class="card map '+(i?'led':'')+'" id="map'+i+'"><div class="head"><div class="caption"><span class="dot"></span>'+team[i]+'<span class="badge" id="badge'+i+'"></span></div><div class="progress"><span>已到达</span><strong id="count'+i+'"></strong><span>/ 1,000</span><div class="meter"><span id="bar'+i+'"></span></div><b id="pc'+i+'"></b></div><button data-expand="'+i+'" title="单图 / 双图" aria-label="'+team[i]+' 切换单图">'+ico('expand')+'</button></div><div class="viewport"><canvas class="plan" id="canvas'+i+'" aria-label="'+team[i]+' 人员与火场"></canvas><div class="maptools"><button data-zoom="1.35" title="放大" aria-label="放大">'+ico('plus')+'</button><button data-zoom=".74" title="缩小" aria-label="缩小">'+ico('minus')+'</button></div><div class="stamp" id="stamp'+i+'"></div><div class="scale" id="scale'+i+'"></div></div></section>'
}
function mapLayout(){
 $('workspace').hidden=tab===3;document.body.classList.toggle('analysing',tab===3);$('probe').hidden=!probe||tab===3;
 $('workspace').className=tab===1?'focused ledmode':tab===2?'focused':'';
 $('maps').classList.toggle('single',expanded>=0||tab===1);
 for(let i=0;i<2;i++){$('map'+i).hidden=tab===1?!i:expanded>=0&&i!==expanded;
 let b=pick('[data-expand]',$('map'+i));b.hidden=tab===1;b.innerHTML=ico(expanded>=0?'grid':'expand');b.title=expanded>=0?'恢复双组对照':'单图查看'}
 $('inspect').hidden=tab===0||tab===3;$('analysis').hidden=tab!==3;$('metrics').hidden=tab===3;
 pick('.toolbar').hidden=tab===3;pick('.mapstrip').hidden=tab===3;$('menu').hidden=true;
 $('modelbar').hidden=!solid||tab===3;
 $('hint').textContent=solid?'拖动旋转　右键平移　滚轮缩放　单击取点':tab===1?'点击灯带选择　·　滚轮缩放':tab===2?'黄色环标出同一人员　·　路线截至当前时刻':'滚轮缩放　拖动平移　点击人员、灯带或空白处测点';
 requestDraw()
}
function legend(){
 let r=[];
 if(mode>=0)r.push('<b class="bar"></b>'+names[mode]+' '+ends[mode]+(lead?' · 前瞻 '+lead+' s':''));
 if(flags.zone)r.push('<b class="flame"></b>火源及 4 m 禁行区');
 if(flags.people)r.push('<i style="background:'+cols[0]+';width:7px;height:7px;border-radius:50%"></i><i style="background:'+cols[1]+';width:7px;height:7px;border-radius:50%"></i>人员');
 if(flags.lights)r.push('<i style="background:#51f6a1"></i>通行','<i style="background:#ff4e63"></i>禁行','<i style="background:#7790a5"></i>熄灭');
 if(flags.doors)r.push('<i style="background:#55baff"></i>开门','<i style="background:#fa9560"></i>关门');
 $('legend').innerHTML=r.map(x=>'<span>'+x+'</span>').join('');
}
function lightUI(){
 $('inspect').innerHTML=cardTitle('bulb','灯带决策','<small id="lampclock"></small>')+
 '<div class="srow" id="lightTotals"></div><div class="search"><select id="lamp" aria-label="选择灯带">'+data.leds.map((l,j)=>'<option value="'+j+'">'+l.id+'　'+l.zone+'</option>').join('')+'</select><button id="lightFocus">定位</button></div>'+
 '<div class="toggles">'+[1,26,27,80,96].map(j=>'<button data-led="'+(j-1)+'">'+pad(j)+'</button>').join('')+'</div><div id="ldesc"></div><hr>'+cardTitle('door','有 LED · 出口队列')+'<div id="queues"></div><p class="checkline">队尾时刻按当前人流估计。灯段预计通过时刻还考虑从该灯段走到出口的时间。绿色表示方向，人员模型另行执行限流。</p>';
 $('lamp').value=selected;$('lamp').onchange=e=>focusLed(+e.target.value);$('lightFocus').onclick=()=>focusLed(selected)
}
const row=(k,v)=>'<div class="row"><span>'+k+'</span><b>'+v+'</b></div>';
function drawLight(){
 let j=control(),q=j<0?[]:data.queues.slice(j*4,j*4+4),[s,d,g,r,eta]=signal(selected),l=data.leds[selected],queue=q.find(x=>x[1]===g);
 $('lampclock').textContent=j>=0?'指令 '+fmt(data.signals[j][0]):t<22?'预警前':'结束状态';
 let counts=[0,0,0];data.leds.forEach((_,i)=>counts[signal(i)[0]]++);
 $('lightTotals').innerHTML='<span style="color:#57ee97">通行 <b>'+counts[1]+'</b></span><span class="warn">禁行 <b>'+counts[2]+'</b></span><span class="muted">熄灭 <b>'+counts[0]+'</b></span>';
 all('[data-led]').forEach(b=>b.classList.toggle('active',+b.dataset.led===selected));
 $('ldesc').innerHTML='<div class="status '+(s===0?'off':s===2?'red':'')+'"><strong>'+label([s,d])+'　'+(d>0?'起点 → 终点':d<0?'终点 → 起点':'')+'</strong>'+reasons[r]+'<br><small>'+r+'　('+s+', '+d+')</small></div>'+
 row('目标出口',g||'—')+row('灯段预计通过时刻',fmt(eta))+row('该出口预计队尾时刻',fmt(queue?.[6]))+
 '<div class="muted">起点　'+l.a.map(x=>fixed(x,3)).join(', ')+' m<br>终点　'+l.b.map(x=>fixed(x,3)).join(', ')+' m</div>';
 $('queues').innerHTML=q.length?'<table class="smalltable"><thead><tr><th>出口</th><th>近门</th><th>人/秒</th><th>暂缓</th><th>队尾 / s</th></tr></thead><tbody>'+q.map(x=>'<tr class="'+(g===x[1]?'selected':'')+'"><td><button data-exit="'+x[1]+'">'+x[1]+(x[7]?'<span class="warn"> 堵</span>':'')+'</button></td><td>'+x[3]+'</td><td>'+fixed(x[5])+'</td><td>'+x[8]+'</td><td>'+fixed(x[6],1)+'</td></tr>').join('')+'</tbody></table>':'<small>'+(t<22?'预警后开始记录队列':'人员已全部到达')+'</small>'
}
function personUI(){
 $('inspect').innerHTML=cardTitle('person','人员追踪','<small>同一人员 · 两组对照</small>')+
 '<form class="search" id="findform"><input id="pid" type="number" required min="1" max="1000" step="1" placeholder="输入编号 1–1000" aria-label="人员编号"><button type="submit">定位</button><button type="button" id="follow">跟随</button></form>'+
 '<div class="search"><select id="room" aria-label="出发房间"><option value="">全部房间</option>'+Array.from(new Set(data.room)).sort().map(x=>'<option>'+x+'</option>').join('')+'</select><select aria-label="选择人员" id="who"></select></div>'+
 '<div class="toggles"><button data-watch="859">859 · 无 LED</button><button data-watch="804">804 · 有 LED</button><button data-watch="266">266 · 门区</button></div><hr><div id="udesc"></div>';
 $('findform').onsubmit=e=>{e.preventDefault();pickUser(+$('pid').value-1)};
 $('follow').onclick=()=>{follow=!follow;manualCam=false;requestDraw()};
 $('room').onchange=e=>{filterRoom=e.target.value;pickUser(filterRoom?data.room.indexOf(filterRoom):uid)};
 $('who').onchange=e=>pickUser(+e.target.value);
 fillUsers()
}
function fillUsers(){
 if(filterRoom&&filterRoom!==data.room[uid])filterRoom='';
 $('room').value=filterRoom;$('who').innerHTML=data.room.map((room,i)=>!filterRoom||room===filterRoom?'<option value="'+i+'">#'+(i+1)+'　'+room+'</option>':'').join('');$('who').value=uid;$('pid').value=uid+1
}
function pickUser(n){if(!Number.isInteger(n)||n<0||n>999)return;uid=n;follow=true;manualCam=false;fillUsers();requestDraw()}
function drawUser(){
 $('follow').textContent=follow?'取消跟随':'跟随';$('follow').classList.toggle('active',follow);
 let values=sides.map(p=>sample(p,uid));
 const pairRow=(title,fn)=>[title,...values.map((v,i)=>fn(v,sides[i],i))];
 let link=contact[uid],k=timeIndex(link,t),h=onholds.get(uid);
 let text=k<0?'截至当前时刻尚未登记匹配灯段。':'最近匹配 '+pad(link[k][2])+' 号灯，目标 '+link[k][4]+'，登记于 '+fmt(link[k][0])+'。';
 if(h&&t>=h.start_s)text+=t<h.release_s?' 当前受限流控制。':' 限流暂停 '+fixed(h.wait_s,1)+' s。';
 $('udesc').innerHTML='<div class="flex"><b class="lightnumber">#'+(uid+1)+'</b><span class="badge">'+data.room[uid]+' 出发</span></div>'+
 table(['指标','无 LED','有 LED'],[
 pairRow('状态',(v,p)=>v.done?'已到达':t<25?'等待':'在场'),
 pairRow('目标 / 到达出口',(v,p)=>v.done?'E'+p.exits[uid][2]:v.goal?'E'+v.goal:'待定'),
 pairRow('采样时刻 / s',v=>v.done?'—':fixed(v.at,1)),
 pairRow('CO / ppm',v=>v.done?'—':fixed(v.co)+(v.est?'*':'')),
 pairRow('温度 / °C',v=>v.done?'—':fixed(v.temp,1)+(v.est?'*':'')),
 pairRow('能见度 / m',v=>v.done?'—':fixed(v.vis,1)+(v.est?'*':'')),
 pairRow('累计 CO / ppm·s',v=>fixed(v.dc)),
 pairRow('正温升 / °C·s',v=>fixed(v.dh)),
 pairRow('首次入 4 m 区',(v,p)=>p.first[uid]<0||p.first[uid]>t?'—':fmt(p.first[uid])),
 pairRow('到达时刻 / s',(v,p)=>'<button data-seek="'+p.exits[uid][0]+'">'+fixed(p.exits[uid][0])+'</button>')
 ],'smalltable')+'<div class="status"><strong>有 LED · 指引记录</strong>'+text+'</div><div class="muted">点击到达时刻跳转。到达时间来自完整记录，其余数据截至当前。* 为边界估算。人员已到达时标记停在楼梯入口。</div>'
}
function switchTab(n){
 spin(false);
 tab=n;expanded=-1;follow=false;manualCam=false;hideTip();all('[data-tab]').forEach(b=>b.classList.toggle('chosen',+b.dataset.tab===n));
 if(n===1){flags.lights=true;$('optlights').checked=true;lightUI()}
 if(n===2){flags.people=true;$('optpeople').checked=true;personUI();follow=true}
 if(n===3)showAnalysis();
 legend();mapLayout();setCam();window.scrollTo(0,0)
}
function chart(el,series,max,unit,step=1){
 const u=surface(el);if(!u)return;
 const [c,w,h]=u,base=h-23,x0=w<340?32:39,r=w-15,y0=12;
 const X=x=>x0+(r-x0)*x/END,Y=y=>base-(base-y0)*y/max;
 c.font='11px "Segoe UI",sans-serif';c.lineWidth=1;
 c.textBaseline='middle';c.fillStyle='#8fa6ba';
 for(let i=0;i<=4;i++){let y=Y(i*max/4);c.strokeStyle='#263647';c.beginPath();c.moveTo(x0,y);c.lineTo(r,y);c.stroke();c.textAlign='right';c.fillText(String(i*max/4),x0-6,y)}
 for(let x of [0,100,200,300,400]){c.textAlign='center';c.fillText(x+(x===400?' s':''),X(x),base+14)}
 for(let i=0;i<2;i++){
  const path=new Path2D();series[i].forEach((y,k)=>path.lineTo(X(Math.min(k*step,END)),Y(y)));
  c.save();c.strokeStyle=cols[i];c.lineWidth=1.8;c.globalAlpha=.48;c.setLineDash([4,4]);c.stroke(path);c.restore();
  c.save();c.beginPath();c.rect(x0,0,Math.max(0,X(t)-x0),h);c.clip();c.strokeStyle=cols[i];c.lineWidth=2.3;c.stroke(path);
  path.lineTo(r,base);path.lineTo(x0,base);path.closePath();let gradient=c.createLinearGradient(0,0,0,base);gradient.addColorStop(0,cols[i]+'30');gradient.addColorStop(1,cols[i]+'02');c.fillStyle=gradient;c.fill(path);c.restore();
 }
 c.strokeStyle='#bbd5df80';c.beginPath();c.moveTo(X(t),y0-3);c.lineTo(X(t),base);c.stroke();
 series.forEach((arr,i)=>{c.fillStyle=cols[i];c.beginPath();c.arc(X(t),Y(arr[Math.min(Math.round(t/step),arr.length-1)]),3.7,0,7);c.fill()});
 el.chart={series,unit,x0,r,step};
 if(!el.bound){
  el.bound=true;let at=e=>clamp((e.clientX-el.getBoundingClientRect().left-el.chart.x0)/(el.chart.r-el.chart.x0)*END,0,END);
  el.onpointermove=e=>{let {series,unit,step}=el.chart,q=at(e),k=Math.round(q/step);showTip(e,'<b>'+fmt(Math.min(k*step,END))+'</b><br>'+series.map((s,i)=>'<span class="'+(i?'b':'a')+'">'+team[i]+'　'+fixed(s[k],unit==='人'?0:2)+' '+unit+'</span>').join('<br>'))};
  el.onpointerleave=hideTip;el.onclick=e=>setTime(at(e))
 }
}
const axis=Array.from({length:Math.ceil(END*2)+1},(_,j)=>Math.min(j/2,END));
const series=sides.map(p=>axis.map(x=>timeIndex(p.events,x)+1));
let doses;
function drawMetrics(arr){
 chart($('trend'),series,1000,'人',.5);
 $('exits').innerHTML='<div class="exitrow"><span>出口</span><span></span><span class="a">无 LED</span><span class="b">有 LED</span></div>'+E.map((e,g)=>'<div class="exitrow"><button data-exit="'+e+'" title="定位 '+e+'">'+e+'</button><div>'+arr.map((a,i)=>'<div class="trackbar"><span style="width:'+100*a.ex[g]/400+'%;background:'+cols[i]+'"></span></div>').join('')+'</div><b class="a">'+arr[0].ex[g]+'</b><b class="b">'+arr[1].ex[g]+'</b></div>').join('');
 $('risk').innerHTML=table(['指标','无 LED','有 LED'],[['在场人数',...arr.map(a=>1000-a.n)],['人均 CO / ppm·s',...arr.map(a=>fixed(a.co))],['人均正温升 / °C·s',...arr.map(a=>fixed(a.heat))],['进入 4 m 区 / 人',...arr.map(a=>a.inside)]])
}
function showAnalysis(){
 const [a,b]=sides.map(p=>p.stats);
 if(!doses)doses=sides.map(p=>axis.map(q=>stats(p,q).co));
 let headline=(name,big,sub)=>'<div class="card headline"><div class="muted">'+name+'</div><strong>'+big+'</strong><small>'+sub+'</small></div>';
 $('analysis').innerHTML='<div class="flex pageheading"><div><h2>全程疏散结果</h2><small>相同初始人群与火源　·　各组独立联算　·　以下结果覆盖全程</small></div><button class="outline" id="overview">返回总览</button></div>'+
 '<div class="statsgrid">'+headline('全部到达时间缩短',fixed(a.end_s-b.end_s)+' s',fixed(a.end_s)+' s → '+fixed(b.end_s)+' s')+headline('人均累计 CO 降低',pct(a.co_ppm_s.mean,b.co_ppm_s.mean),fixed(a.co_ppm_s.mean)+' → '+fixed(b.co_ppm_s.mean)+' ppm·s')+headline('人均正温升积分降低',pct(a.heat_C_s.mean,b.heat_C_s.mean),fixed(a.heat_C_s.mean)+' → '+fixed(b.heat_C_s.mean)+' °C·s')+headline('进入火源 4 m 区人数','102 → 0','按人员中心点轨迹去重')+'</div>'+
 '<div class="dual"><section class="card">'+cardTitle('flow','累计到达人数',pair)+'<canvas class="spark bigchart" id="finishChart"></canvas></section><section class="card">'+cardTitle('pulse','人均累计 CO 暴露 · ppm·s',pair)+'<canvas class="spark bigchart" id="doseChart"></canvas></section></div>'+
 '<div class="dual"><section class="card">'+cardTitle('chart','全程指标')+table(['指标','无 LED','有 LED'],[
 ['到达人数','1,000','1,000'],...['t50','t95','t100'].map((k,i)=>[['50% 到达 / s','95% 到达 / s','全部到达 / s'][i],fixed(a[k]),fixed(b[k])]),
 ...[['co_ppm_s','累计 CO / ppm·s'],['heat_C_s','正温升积分 / °C·s']].flatMap(([k,n])=>[['mean','人均'],['p95','P95 '],['max','最大']].map(([v,m])=>[m+n,fixed(a[k][v]),fixed(b[k][v])])),
 ['更换出口 / 次',a.exit_changes,b.exit_changes],['折返 / 次',a.turns,b.turns],['近距离反向运动 / 人对·s',a.opposing_pair_s,b.opposing_pair_s]
 ],'compare')+'</section><section class="card">'+cardTitle('door','各出口到达情况')+
 table(['楼梯','无 LED / 人','有 LED / 人','无 LED 末人 / s','有 LED 末人 / s'],E.map((e,i)=>['<button data-exit="'+e+'">'+e+'</button>',a.stair_counts[e],b.stair_counts[e],...sides.map(p=>fixed(p.exitTimes[i].at(-1)))]),'compare')+
 '<hr><h3>重点复核</h3><p>有 LED 组人均累计 CO 较低，但 190 人的累计 CO 高于无 LED 组，413 人较低。其余人员的差值在 0.0001 ppm·s 以内。</p><div class="toggles" style="margin:12px 0"><button data-watch="804">804 号高暴露</button><button data-watch="266">266 号门口往返</button><button data-watch="859">859 号高暴露</button></div><p>有 LED 组使用预测分流、集中分配、队列控制并假设人员服从。该对比描述两种场景的总体差异，无法单独归因于灯具。近距离反向运动按 1.2 m 内、双方移动且夹角超过 120° 的人对累计，作为冲突代理指标。</p></section></div>';
 $('overview').onclick=()=>switchTab(0)
}

function render(){
 if(operating&&ready)return dispatchRender();
 if(!ready)return;
 if(document.activeElement!==$('time'))$('time').value=fixed(t);
 $('seek').value=t;$('seek').style.setProperty('--at',100*t/END+'%');
 $('phase').textContent=t<22?'预警前':t<25?'已预警':t<DONE?'疏散中':t<END?'有 LED 已完成':'全部完成';
 if(tab===3){chart($('finishChart'),series,1000,'人',.5);chart($('doseChart'),doses,80,'ppm·s',.5);return}
 if(tab===2&&follow)locatePerson();
 const values=sides.map(p=>stats(p));
 if(tab===1)drawLight();
 if(tab===2)drawUser();
 values.forEach((a,i)=>mapView(i,a));
 probeStatus();drawMetrics(values)
}
function dialog(title,body){spin(false);stop();hideTip();$('dtitle').textContent=title;$('dcontent').innerHTML=body;$('dialog').showModal()}
function toFile(name,rows){
 const csv=rows.map(row=>row.map(x=>'"'+String(x??'').replaceAll('"','""')+'"').join(',')).join('\r\n');
 let url=URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download='LSK_'+name+'.csv';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000)
}
function download(k){
 if(k===0){
 let rows=[['时刻_s','组别','到达人数','在场人数',...E,'累计进入4m区人数','人均累计CO_ppm_s','人均正温升积分_C_s']];
 for(let q of axis)sides.forEach((p,i)=>{let v=stats(p,q);rows.push([q,team[i],v.n,1000-v.n,...v.ex,v.inside,fixed(v.co,5),fixed(v.heat,5)])});
 toFile('双组时序',rows)}
 if(k===1){
 let rows=[['人员ID','出发房间',...team.flatMap(n=>['出口','到达_s','首次入4m区_s','累计CO_ppm_s','正温升积分_C_s'].map(x=>n+'_'+x))]];
 data.room.forEach((r,j)=>rows.push([j+1,r,...sides.flatMap(p=>{let v=sample(p,j,END);return ['E'+p.exits[j][2],p.exits[j][0],p.first[j]<0?'':fixed(p.first[j]),fixed(v.dc,5),fixed(v.dh,5)]})]));toFile('逐人全程对照',rows)}
 if(k===2){let rows=[['时刻_s','灯号','分区','显示状态','方向','目标出口','原因','灯段预计通过时刻_s']];for(let [t,row] of data.signals)row.forEach((c,i)=>rows.push([t,data.leds[i].id,data.leds[i].zone,...c]));toFile('灯控原始指令',rows)}
 if(k===3)toFile('有LED队列',[['时刻_s','出口','剩余人数','近门人数','近20秒去重人数','服务率_人每秒','出口预计队尾时刻_s','拥堵','暂停人数'],...data.queues]);
 if(k===4)toFile('人员'+(uid+1)+'轨迹',[['时刻_s','组别','人员ID','x_m','y_m','目标','CO_ppm','温度_C','能见度_m','边界估算'],...sides.flatMap((p,i)=>axis.filter(q=>q<p.exits[uid][0]).map(q=>{let v=sample(p,uid,q);return [q,team[i],uid+1,...loc(p,uid,q).map(x=>fixed(x,3)),v.goal?'E'+v.goal:'',fixed(v.co,5),fixed(v.temp,4),fixed(v.vis,4),v.est]}))]);
 $('dialog').close()
}
function setup(){
 $('maps').innerHTML=mapHTML(0)+mapHTML(1);[0,1].forEach(bindMap);
 $('metrics').innerHTML='<section class="card metric">'+cardTitle('flow','累计到达人数',pair)+'<canvas id="trend" class="spark" title="点击跳转，虚线为后续模拟记录"></canvas></section>'+
 '<section class="card metric">'+cardTitle('door','出口分布','<small>点击出口定位 · 人</small>')+'<div id="exits"></div></section>'+
 '<section class="card metric">'+cardTitle('pulse','暴露与风险','<button id="analysisLink">全程对比 ›</button>')+'<div id="risk"></div></section>';
 $('analysisLink').onclick=()=>switchTab(3);
 $('opts').innerHTML=Object.keys(flags).map((k,i)=>'<label>'+['人员','灯带与箭头','实际门状态','房间编号','4 m 禁行区','近 3 秒运动轨迹'][i]+'<input type="checkbox" id="opt'+k+'" data-opt="'+k+'" '+(flags[k]?'checked':'')+'></label>').join('');
 $('ticks').innerHTML=[0,60,120,180,240,300,360,END].map(n=>'<span style="left:'+100*n/END+'%">'+n+' s</span>').join('');
 $('marks').innerHTML=[[22,'预警'],[74.74,'首次入区'],[DONE,'有 LED 完成'],[END,'无 LED 完成']].map(([at,l])=>'<button data-seek="'+at+'" title="'+fmt(at)+'" style="left:'+100*at/END+'%">'+l+'</button>').join('');
 $('options').onclick=()=>$('menu').hidden=!$('menu').hidden;
 $('lead').onchange=e=>{lead=+e.target.value;legend();requestDraw()};
 all('[data-opt]').forEach(el=>el.onchange=()=>{flags[el.dataset.opt]=el.checked;legend();requestDraw()});
 $('reset').onclick=()=>{if(solid)preset3('iso');else{follow=false;setCam()}};
 setup3();
 document.addEventListener('pointerdown',e=>{if(playing&&e.target.closest('#probe button,#udesc button,#queues button,#exits button'))stop()},true);
 $('probe').onclick=e=>{if(e.target.closest('button')){probe=null;requestDraw()}};
 document.addEventListener('click',e=>{
 if(!e.target.closest('.popwrap'))$('menu').hidden=true;
 let b=e.target.closest('button');if(!b)return;let d=b.dataset;
 if(d.tab!=null)switchTab(+d.tab);
 if(d.layer!=null){mode=+d.layer;all('[data-layer]').forEach(m=>m.classList.toggle('chosen',m===b));legend();requestDraw()}
 if(d.zoom)zoom(views[+b.closest('.map').id.slice(-1)],+d.zoom);
 if(d.expand!=null){expanded=expanded===+d.expand?-1:+d.expand;mapLayout()}
 if(d.led!=null)focusLed(+d.led);
 if(d.exit)focusExit(d.exit);
 if(d.seek!=null)setTime(+d.seek);
 if(d.watch){flags.lights=true;$('optlights').checked=true;uid=+d.watch-1;filterRoom='';switchTab(2);setTime(({804:240.5,266:80,859:386.5})[d.watch])}
 if(d.download!=null)download(+d.download)
 });
 $('seek').oninput=e=>setTime(+e.target.value);$('time').onfocus=stop;$('time').onblur=()=>requestDraw();$('time').onchange=e=>{setTime(+e.target.value);e.target.value=fixed(t)};
 $('time').onkeydown=e=>{if(e.key==='Enter')e.target.blur()};
 $('jump').onchange=e=>{if(e.target.value!==''){let at=+e.target.value;e.target.value='';setTime(at);if(at===240.5){uid=803;filterRoom='';switchTab(2)}else if(at===74.74){switchTab(0);setCam(fireX,fireY,3.8)}else if(at===100){switchTab(0);setCam(182,43,2.5)}}};
 $('start').onclick=()=>setTime(0);$('back').onclick=()=>setTime(t-.5);$('step').onclick=()=>setTime(t+.5);$('play').onclick=()=>{hideTip();$('time').blur();play()};
 $('full').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen()}catch{notify('当前环境不支持全屏，请在浏览器使用 F11')}};
 $('close').onclick=()=>$('dialog').close();
 $('dialog').onclick=e=>{if(e.target===$('dialog')&&e.clientX<$('dialog').getBoundingClientRect().left)$('dialog').close()};
 $('help').onclick=()=>dialog('查看与核对模拟', '<h3>双组联动</h3><p>同一层、相同起始人群，每组 1,000 人。默认停在第 100 秒。拖动时间轴、输入秒数，或点击累计曲线跳转。曲线实线显示当前进度，虚线是后续存档。空格播放或暂停，方向键前后移动 0.5 秒。滚轮缩放，拖动平移，点击「全层」重置。点击空白处放置测点，Shift 加单击可在有人或灯带处强制取点。门状态图层开启时可点击门线查询两组开关状态。</p><h3>三维剖切</h3><p>按一层 IFC 墙柱和楼梯几何进行正交投影，保留门洞，玻璃、底板和人物为示意。拖动调整方位与俯仰，右键或切换平移工具移动视图。滚轮以光标为中心缩放。环视只改变镜头，播放键单独控制仿真。透明度调到 100% 时隐藏墙面，可单独保留线框。灯带与人员采用透视可见显示，颜色和运动来自原仿真记录。CO、温度和能见度来自水平切片，测点按底面坐标读取。</p><h3>三维烟雾</h3><p>两组分别读取 FDS 的 SOOT DENSITY 三维输出，覆盖地面以上 0 至 4.05 m，共 11 层。烟雾跟随火场前瞻，在相邻存档时刻之间插值，超出记录即隐藏。灰白色体积效果经增强以便观察，不能用亮度判读浓度或安全性。烟雾透明度调至 100% 可完全隐藏，调至 0% 显示最浓效果。人员、灯带和出口在烟雾上方绘制。选择「平面」可关闭地面热图，只看烟雾。</p><h3>图层与时钟</h3><p>橙色人员代表无 LED，青色人员代表有 LED。人员中心位置按 0.1 秒重采样，分辨率 5 mm，帧间插值。人员暴露按 0.5 秒样本积分，末段截到本人到达时刻，均值按各组初始 1,000 人计。近火区域按距火源矩形 4 m 判断，入区人数使用 0.02 秒原轨迹去重。</p><p>火场为各组 6.6175 m 标高的 FDS 切片，按不晚于指定时间取帧。前瞻仅移动火场取帧时刻，不移动人员、门或灯具。颜色标尺端点外饱和，空白区域可能无有效网格。测点从压缩显示层读取，分辨率为 CO 0.1 ppm、温度 0.25 °C、能见度 0.125 m，范围外显示上下界。人员暴露使用独立采样记录。门开启为蓝色，关闭为橙色。各组烟场结束后停止着色。</p><h3>灯控与疏散</h3><p>第 22 秒预警，25 秒人员起步。之后每 0.5 秒复核，99 段灯带的颜色与方向在疏散期保持稳定，队列和通过时刻持续更新。箭头移动表示通行方向。人员到达楼梯入口计为完成。有 LED 组 283.70 秒结束后仅保留禁行红灯。</p><h3>使用边界</h3><p>离线数字孪生回放，未连接实时传感器或实体设备。有 LED 组同时使用预报、集中分流和限流。CO 20 ppm、温度 60 °C、能见度 3 m 为本研究筛查参数。回放用于研究分析，不用于现场指挥。</p>');
 $('export').onclick=()=>dialog('导出数据','<p style="margin-top:12px">CSV 文件采用 UTF-8 编码。全程数据不受当前回放时刻影响。</p>'+[
 ['双组疏散时序','每 0.5 秒的到达、在场、入区与人均暴露'],['逐人全程对照','1,000 人的到达、入区和累计暴露'],['灯控指令','519 帧 · 99 段 · 51,381 条原始指令'],['有 LED 出口队列','实际通行率估计、队尾与暂缓人数'],['人员 #'+(uid+1)+' 的两组轨迹','每 0.5 秒的位置与环境采样']].map(([a,b],i)=>'<button class="download" data-download="'+i+'">'+ico('download')+'<div><strong>'+a+'</strong><small>'+b+'</small></div></button>').join(''));
 document.addEventListener('keydown',e=>{
 if($('dialog').open||!ready||['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return;
 if(e.key==='Escape'){$('menu').hidden=true;hideTip();expanded=-1;mapLayout()}
 if(e.code==='Space'&&!e.repeat&&e.target.tagName!=='BUTTON'){e.preventDefault();play()}
 if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();setTime(t+(e.key==='ArrowLeft'?-.5:.5))}
 });
 window.addEventListener('resize',requestDraw);document.addEventListener('visibilitychange',()=>{if(document.hidden){stop();spin(false)}});
 new ResizeObserver(requestDraw).observe($('workspace'));legend();setCam();mapLayout()
}
async function boot(){
 try{
 setup();await Promise.all(sides.map(initSide));
 $('loadtext').textContent='正在对齐火场与灯控时钟';
 await Promise.all(sides.map(p=>{fieldLoad(p,0);return p.cache.get(0)}));
 await startDispatch();lab.mount();ready=true;render();$('loading').hidden=true
 }catch(e){console.error(e);$('loadtext').textContent='数据读取失败，请用新版 Chrome 或 Edge 打开本地文件';pick('.spinner').hidden=true}
}
/*SCENE*/
