const building=__BUILDING__,xyz3=Float64Array.from(building.xyz,x=>x*.001),mapped=new Float64Array(xyz3.length),deg=Math.PI/180;
let solid=true,azimuth=-24,elevation=37,glass=88,edgeOn=true,deskOn=true,panMode=false,spinning=false,spinFrame=0;
const podium=new Path2D(),seatDeck=new Path2D(),shellCache=[],avatars=new Map();
for(let r of building.rings){r.forEach(([x,y],k)=>k?podium.lineTo(x,y):podium.moveTo(x,y));podium.closePath()}
for(let a of building.seats){seatDeck.moveTo(a[0],a[1]);for(let j=2;j<8;j+=2)seatDeck.lineTo(a[j],a[j+1]);seatDeck.closePath()}
let bounds3=null;
function camera3(w,h,cam){
 const ca=Math.cos(azimuth*deg),sa=Math.sin(azimuth*deg),se=Math.sin(elevation*deg),ce=Math.cos(elevation*deg);
 if(!bounds3||bounds3.azimuth!==azimuth||bounds3.elevation!==elevation){
  let l=Infinity,r=-Infinity,b=Infinity,top=-Infinity;
  const extend=(x,y,z)=>{x-=166;y-=62.9;let u=x*ca-y*sa,v=(x*sa+y*ca)*se+z*ce;l=Math.min(l,u);r=Math.max(r,u);b=Math.min(b,v);top=Math.max(top,v)};
  for(let [x,y] of building.hull){extend(x,y,-1);extend(x,y,0)}
  for(let j=0;j<xyz3.length;j+=3)extend(xyz3[j],xyz3[j+1],xyz3[j+2]);
  bounds3={l,r,b,top,azimuth,elevation}
 }
 const {l,r,b,top}=bounds3;
 let fit=Math.min((w-32)/(r-l+1),(h-38)/(top-b+1)),s=fit*cam.z,up=s*ce;
 let a=s*ca,c=-s*sa,d=-s*se*ca,bb=-s*se*sa,tx=w/2-a*cam.x-c*cam.y-fit*(l+r)/2,ty=h/2-bb*cam.x-d*cam.y+fit*(top+b)/2;
 const delta=(x,y)=>[(ca*x-sa*y/se)/s,(-sa*x-ca*y/se)/s];
 return {s,up,a,b:bb,c,d,tx,ty,se,ce,ca,sa,delta,invert:(x,y)=>delta(x-tx,y-ty),project:(x,y,z=0)=>[a*x+c*y+tx,bb*x+d*y+ty-up*z],plane:(ctx,z=0)=>ctx.transform(a,bb,c,d,tx,ty-up*z)}
}
function ground(v,x,y){return solid&&v.mat?v.mat.invert(x,y):[v.cx+(x-v.w/2)/v.s,v.cy-(y-v.h/2)/v.s]}
function zoom3(v,ratio,x,y){
 if(!v.mat)return;spin(false);$('viewPreset').value='free';
 const cam=cams[v.i],z=clamp(cam.z*ratio,.72,15),[u,k]=v.mat.invert(x,y);
 if(follow){manualCam=true;cams.forEach(c=>c.z=z);requestDraw();return}
 const [u1,k1]=camera3(v.w,v.h,{...cam,z}).invert(x,y);setCam(cam.x+u-u1,cam.y+k-k1,z)
}
function drag3(d,x,y){
 if(!d.mat)return;$('viewPreset').value='free';
 if(d.pan){follow=false;let [a,b]=d.mat.delta(x,y);setCam(d.cx-a,d.cy-b,cams[0].z)}
 else{azimuth=d.az-x*.38;elevation=clamp(d.el+y*.3,14,86);requestDraw()}
}
function spin(on){
 cancelAnimationFrame(spinFrame);spinning=on;$('tour').setAttribute('aria-pressed',on);$('tour').innerHTML=ico('refresh')+(on?'Stop':'Tour');
 if(!on)return;
 $('viewPreset').value='free';let start=performance.now();
 function orbit(now){if(!spinning)return;if(now-start>=38){azimuth=(azimuth+Math.min(now-start,160)*.009)%360;start=now;requestDraw()}spinFrame=requestAnimationFrame(orbit)}
 spinFrame=requestAnimationFrame(orbit)
}
function preset3(key){
 spin(false);follow=false;
 let [a,e,...cam]=({iso:[-24,37],high:[0,72],hall:[-10,44,188,42.5,3.1],flame:[22,46,fireX,fireY,3.6],gate:[-29,34,197,40.6,4.7]})[key];
 azimuth=a;elevation=e;setCam(...cam);$('viewPreset').value=key
}

function setup3(){
 setupVolume();
 function toggle(id,on){$(id).classList.toggle('chosen',on);$(id).setAttribute('aria-pressed',on)}
 function view(on){solid=on;spin(false);hideTip();document.body.classList.toggle('solid',on);toggle('flatBtn',!on);toggle('solidBtn',on);$('levelName').textContent=on?'Floor 1':'Floor 1 plan';mapLayout()}
 $('flatBtn').onclick=()=>view(false);$('solidBtn').onclick=()=>view(true);
 for(let id of ['orbitTool','panTool'])$(id).onclick=()=>{spin(false);panMode=id==='panTool';toggle('panTool',panMode);toggle('orbitTool',!panMode)};
 $('tour').onclick=()=>spin(!spinning);$('viewPreset').onchange=e=>preset3(e.target.value);
 $('glass').oninput=e=>{glass=+e.target.value;$('opacityOut').textContent=glass+'%';requestDraw()};
 $('edges').onchange=e=>{edgeOn=e.target.checked;requestDraw()};$('desks').onchange=e=>{deskOn=e.target.checked;requestDraw()};view(true)
}
function drawDeck(c,m,w,h){
 let bg=c.createRadialGradient(w*.48,h*.45,0,w*.48,h*.45,w*.69);bg.addColorStop(0,'#133955');bg.addColorStop(.7,'#0b1c30');bg.addColorStop(1,'#060f1d');c.fillStyle=bg;c.fillRect(0,0,w,h);
 const s=m.s; c.save();m.plane(c,-1);c.lineWidth=.7/s;
 let q=s<12?5:s<35?2:1;
 for(let j=0;j<2;j++){
  c.beginPath();for(let i=-250;i<=450;i+=q){if((i%(5*q)===0)!==!!j)continue;c.moveTo(i,-250);c.lineTo(i,450);c.moveTo(-250,i);c.lineTo(450,i)}
  c.strokeStyle=j?'#578cb13d':'#508db320';c.stroke()
 }c.restore();
 function deck(z,col,stroke,thick){c.save();m.plane(c,z);c.fillStyle=col;c.strokeStyle=stroke;c.lineWidth=thick/s;c.lineJoin='round';c.fill(podium,'evenodd');c.stroke(podium);c.restore()}
 deck(-.85,'#071525','#368eb9',1.4);deck(-.55,'#103859','#1986af',1);deck(-.35,'#174768','#3286a5',1.2);
 deck(0,'#142c44','#71c7e3',1.1);
 c.save();m.plane(c);c.fillStyle='#28455c';c.fill(floor,'evenodd');c.restore();
 if(deskOn){
  c.save();m.plane(c,.1);c.fillStyle='#0e2136';c.fill(seatDeck);c.restore();
  c.save();m.plane(c,.55);c.fillStyle='#294865';c.fill(seatDeck);c.strokeStyle='#7ba8c582';c.lineWidth=clamp(s*.07,.5,1.2)/s;c.stroke(seatDeck);c.restore()
 }
}
function drawArchitecture(c,m){
 const {a,b,c:k,d,tx,ty,up,s}=m;
 for(let j=0;j<xyz3.length;j+=3){let x=xyz3[j],y=xyz3[j+1];mapped[j]=a*x+k*y+tx;mapped[j+1]=b*x+d*y+ty-up*xyz3[j+2]}
 const mat={face:['#96cfff',1],side:['#50b7ff',1.25],cap:['#d0f5ff',2.5],glass:['#47d6e9',.7],column:['#82dafa',1.45],stair:['#86aec9',1.25]};
 for(let name of ['glass','face','side','stair','column','cap']){
  const arr=building.faces[name];c.fillStyle=mat[name][0];c.globalAlpha=Math.min(1,(1-glass*.01)*mat[name][1]);
  c.beginPath();
  for(let j=0;j<arr.length;j+=3){
   let x=arr[j]*3,y=arr[j+1]*3,z=arr[j+2]*3;
   if((mapped[y]-mapped[x])*(mapped[z+1]-mapped[x+1])<(mapped[y+1]-mapped[x+1])*(mapped[z]-mapped[x]))[y,z]=[z,y];
   c.moveTo(mapped[x],mapped[x+1]);c.lineTo(mapped[y],mapped[y+1]);c.lineTo(mapped[z],mapped[z+1]);c.closePath()
  }c.fill()
 }
 c.globalAlpha=1;if(!edgeOn)return;
 for(let [name,arr] of Object.entries(building.edges)){
  c.beginPath();for(let j=0;j<arr.length;j+=2){let x=arr[j]*3,y=arr[j+1]*3;c.moveTo(mapped[x],mapped[x+1]);c.lineTo(mapped[y],mapped[y+1])}
  c.strokeStyle=({wall:'#a2dcfe83',column:'#9fe6ff8a',glass:'#4abdda66',stair:'#97bcdf6b'})[name];c.lineWidth=clamp(.055*s,.61,1.08);c.stroke()
 }
}
function scenery(m,w,h,dpi){
 const id=[m.a,m.b,m.d,m.tx,m.ty,w,h,dpi,glass,edgeOn,deskOn].join('/');
 let cache=shellCache.find(r=>r.id===id);if(cache)return cache;
 cache=shellCache.length>=2?shellCache.shift():{deck:document.createElement('canvas'),wire:document.createElement('canvas')};
 for(let k of ['deck','wire']){let canvas=cache[k];if(canvas.width!==Math.round(w*dpi)||canvas.height!==Math.round(h*dpi)){canvas.width=Math.round(w*dpi);canvas.height=Math.round(h*dpi)}
  let c=canvas.getContext('2d');c.setTransform(dpi,0,0,dpi,0,0);c.clearRect(0,0,w,h);(k==='deck'?drawDeck:drawArchitecture)(c,m,w,h)}
 cache.id=id;shellCache.push(cache);return cache
}
function avatar(i,m){
 const key=[i,Math.round(m.s*2),Math.round(m.ce*60)].join('/');if(avatars.has(key))return avatars.get(key);
 const W=clamp(m.s*.49,3.35,40),H=Math.max(W*1.05,1.57*m.up+W*.36),w=W*1.8,h=H+.58*W;
 let canvas=document.createElement('canvas');canvas.width=Math.ceil(w*2);canvas.height=Math.ceil(h*2);
 let c=canvas.getContext('2d');c.scale(2,2);c.translate(w*.5,H+.13*W);
 function ellipse(x,y,rx,ry,color,stroke){c.beginPath();c.ellipse(x,y,rx,ry,0,0,2*Math.PI);c.fillStyle=color;c.fill();if(stroke){c.strokeStyle=stroke;c.lineWidth=Math.max(.49,W*.046);c.stroke()}}
 const dark=i?'#087a85':'#b34f22',mid=i?'#30edda':'#ffaf4f',bright=i?'#deffff':'#fff2c4';
 ellipse(0,0,.61*W,W*.32,'#0312219c');
 let y=-H+.78*W;
 c.lineCap='round';for(let k of [-1,1]){
  c.strokeStyle=dark;c.lineWidth=W*.29;c.beginPath();c.moveTo(k*.14*W,y*.56);c.lineTo(k*.2*W,-W*.07);c.stroke()
 }
 let f=c.createLinearGradient(-W*.5,0,W*.5,0);f.addColorStop(0,dark);f.addColorStop(.39,mid);f.addColorStop(1,dark);
 c.fillStyle=f;c.beginPath();c.roundRect(-.48*W,y-.35*W,.96*W,Math.max(.6*W,-y*.66),.38*W);c.fill();c.strokeStyle='#031929bb';c.lineWidth=Math.max(.53,W*.045);c.stroke();
 if(H>W*2.2)for(let k of [-1,1]){c.strokeStyle=mid;c.lineWidth=.16*W;c.beginPath();c.moveTo(.38*W*k,y);c.lineTo(.45*W*k,y*.49);c.stroke()}
 let g=c.createRadialGradient(-.1*W,-H+.24*W,0,0,-H+.38*W,.41*W);g.addColorStop(0,'white');g.addColorStop(.52,bright);g.addColorStop(1,mid);
 ellipse(0,-H+.36*W,.375*W,.383*W,g,'#052333');
 let a={canvas,w,h,offset:H+.13*W,head:H-.36*W};if(avatars.size>40)avatars.clear();avatars.set(key,a);return a
}
function drawScene(i,v,p,c,w,h,dpi,camera,projection=null){
 const m=projection||camera3(w,h,camera),{s,project:P}=m;
 Object.assign(v,{mat:m,s,points:[],segments:[]});
 let units3=[.2,.5,1,2,5,10,20,50].filter(k=>k*s<(w<460?43:76)).at(-1)||.2;
 $('scale'+i).style.width=units3*s+'px';$('scale'+i).textContent=units3+' m';
 let base=scenery(m,w,h,dpi);c.drawImage(base.deck,0,0,w,h);
 let H=heat(p);if(H){c.save();m.plane(c,.012);c.imageSmoothingEnabled=false;c.drawImage(H,...data.origin,data.nx*.405,data.ny*.405);c.restore()}
 c.drawImage(base.wire,0,0,w,h);
 drawVolume(c,m,w,h,i);
 c.save();c.lineJoin='round';c.lineCap='round';c.textAlign='center';c.textBaseline='middle';
 function tag(str,x,y,color,size=11){c.font='600 '+size+'px "Segoe UI", "Microsoft YaHei", sans-serif';c.lineWidth=2.5;c.strokeStyle='#081622dc';c.strokeText(str,x,y);c.fillStyle=color;c.fillText(str,x,y)}
 function line(ax,ay,bx,by,color,thick){c.strokeStyle=color;c.lineWidth=thick;c.beginPath();c.moveTo(ax,ay);c.lineTo(bx,by);c.stroke()}
 if(flags.rooms)for(let [room,xy] of Object.entries(data.labels)){
   if(s<13&&!['1001','1003','1011','1014','1036','1034','1032','1027'].includes(room))continue;
   if(s<5.3&&!['1003','1011','1034'].includes(room))continue;
   tag(room,...P(...xy),s<10?'#a2bdd2':'#c2d5eb',clamp(8+s*.23,9,15))
 }
 if(flags.zone){
  const [x0,x1,y0,y1]=data.fire;
  c.save();m.plane(c,.05);c.setLineDash([4/s,4/s]);c.strokeStyle='#ff9462';c.lineWidth=1.4/s;c.fillStyle='#ff593029';c.beginPath();c.roundRect(x0-4,y0-4,x1-x0+8,y1-y0+8,4);c.fill();c.stroke();c.restore()
 }
 const [fx,fy]=P(fireX,fireY),lift=clamp(m.up*3.4,12,75),rad=clamp(.9*s,8.5,22);
 let fire=c.createLinearGradient(fx,fy,fx,fy-lift);fire.addColorStop(0,'#ff7435dd');fire.addColorStop(1,'#ff481629');
 c.fillStyle=fire;c.fillRect(fx-rad*.62,fy-lift,1.24*rad,lift);
 if(flags.doors||probe?.door){
  p.open={};if(t<=p.times.at(-1)){
   for(let [dt,id,st] of p.door){if(dt>t)break;p.open[id]=st}
   if(flags.doors)for(let [id,[x,y,dx,dy,b]] of Object.entries(data.doors)){
    let [a1,b1]=P(x-dx*b/2,y-dy*b/2),[a2,b2]=P(x+dx*b/2,y+dy*b/2),col=p.open[id]?'#55baff':'#fa9560';
    c.beginPath();c.moveTo(a1,b1);c.lineTo(a2,b2);c.lineTo(a2,b2-m.up*2.1);c.lineTo(a1,b1-m.up*2.1);c.closePath();c.fillStyle=col+'32';c.fill();
    line(a1,b1,a2,b2,col,clamp(s*.19,1.5,4));v.segments.push([a1,b1,a2,b2,'door',id])
   }
  }
 }
 if(flags.trails||tab===2)for(let j=0;j<1000;j++){
  let chosen=tab===2&&j===uid,stop=Math.min(t,p.exits[j][0]),begin=chosen?25:Math.max(25,stop-3);
  if(stop<begin||!chosen&&(!flags.trails||t>stop))continue;
  c.beginPath();for(let at=begin;at<stop;at+=chosen?.2:.5){let xy=loc(p,j,at);if(xy)c.lineTo(...P(...xy))}
  c.lineTo(...P(...(loc(p,j,stop)||p.exits[j].slice(3))));c.lineWidth=chosen?2:1;c.strokeStyle=cols[i]+(chosen?'ff':'66');c.stroke()
 }
 if(i&&flags.lights)for(let j=0;j<data.leds.length;j++){
  let {a,b}=data.leds[j],[state,dir]=previewSignal(j);if(dir<0)[a,b]=[b,a];
  let [x,y]=P(...a),[u,r]=P(...b),len=Math.hypot(u-x,r-y);
  if(Math.max(x,u)<-15||Math.min(x,u)>w+15||Math.max(y,r)<-15||Math.min(y,r)>h+15)continue;
  v.segments.push([x,y,u,r,'lamp',j]);
  c.save();c.translate(x,y);c.rotate(Math.atan2(r-y,u-x));
  const width=clamp(s*.23,2.3,7),col=['#94a9bc80','#45ff8f','#ff415b'][state];
  if(tab===1&&j===selected)line(0,0,len,0,'#ffdf68',width+5);
  if(state){for(let k of [10,5,2])line(0,0,len,0,col+(k===10?'18':k===5?'34':'66'),width+k)}
  line(0,0,len,0,col,state===2?width+2:state?width:Math.max(1,width*.4));
  if(state===1&&len>3){
   let step=clamp(s*1.4,17,35),sz=Math.min(len*.36,clamp(width,2.6,5.2));
   c.lineWidth=clamp(s*.1,1.35,2.8);c.strokeStyle='#fff';
   for(let k=len<step?len*.68:(t*13)%step;k<=len;k+=step){if(k<sz)continue;c.beginPath();c.moveTo(k-sz,-sz);c.lineTo(k,0);c.lineTo(k-sz,sz);c.stroke()}
  }else if(state===2&&len>5)line(len/2,-2,len/2,2,'white',1.8);
  c.restore()
 }
 let sprite=avatar(i,m);
 if(flags.people){
  let crowd=[];
  for(let j=0;j<1000;j++){
   let xy=loc(p,j);if(!xy)continue;let [x,y]=P(...xy);if(x<-sprite.w||x>w+sprite.w||y<-5||y>h+sprite.h)continue;crowd.push([x,y,j])
  }
  crowd.sort((a,b)=>a[1]-b[1]);
  for(let [x,y,j] of crowd){c.drawImage(sprite.canvas,x-sprite.w*.5,y-sprite.offset,sprite.w,sprite.h);v.points.push([x,y-sprite.head,j]);if(sprite.head>12)v.points.push([x,y-sprite.head*.57,j])}
 }
 c.save();c.translate(fx,fy-lift);let halo=c.createRadialGradient(0,0,0,0,0,rad*2.65);halo.addColorStop(0,'#ff5728cc');halo.addColorStop(1,'#ff5d2200');c.fillStyle=halo;c.fillRect(-3*rad,-3*rad,6*rad,6*rad);c.beginPath();c.arc(0,0,rad,0,Math.PI*2);c.fillStyle='#f25a30';c.fill();c.strokeStyle='#ffbb8b';c.lineWidth=1;c.stroke();c.scale(rad/13,rad/13);c.translate(-12,-12);c.fillStyle='#fff4db';c.fill(new Path2D(icons.fire),'evenodd');c.restore();
 for(let [name,xy] of Object.entries(data.goals)){
  let [x,y]=P(...xy),ty=Math.max(12,y-clamp(3.6*m.up,17,58));if(y<-5||x<-10||x>w+10)continue;
  line(x,y,x,ty,'#8addfa',1.2);c.fillStyle='#baf1ff';c.beginPath();c.arc(x,y,2,0,Math.PI*2);c.fill();
  c.fillStyle='#0a2136';c.strokeStyle='#8cdbfa';c.lineWidth=1;c.beginPath();c.roundRect(x-13,ty-8,26,16,4);c.fill();c.stroke();tag(name,x,ty,'#edffff')
 }
 if(probe){let [x,y]=P(probe.x,probe.y);plotProbe(c,()=>x,()=>y)}
 function ring(x,y,str){let r=clamp(s*.42,8,24);c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.strokeStyle='#ffe586';c.lineWidth=2.1;c.stroke();tag(str,x,y-r-10,'#fff1a3',12)}
 if(tab===1){let {a,b}=data.leds[selected];ring(...P((a[0]+b[0])/2,(a[1]+b[1])/2),pad(selected+1))}
 if(tab===2){let xy=loc(p,uid),[x,y]=P(...(xy||p.exits[uid].slice(3)));ring(x,y-(xy&&flags.people?sprite.head:0),'#'+(uid+1)+(xy?'':' Arrived'))}
 if(w>455&&h>260){
  c.save();c.translate(w-45,h-58);
  for(let [name,x,y,col] of [['X',23*m.ca,-23*m.sa*m.se,'#73e0da'],['Y',-23*m.sa,-23*m.ca*m.se,'#68acff'],['Z',0,-23*m.ce,'#cfeaff']]){
   line(0,0,x,y,col,1.45);tag(name,x*1.38,y*1.38,col,9)
  }c.restore()
 }
 c.restore()
}
