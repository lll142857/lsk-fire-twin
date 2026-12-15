// Reconstruct the archived Smoke3D node data at the current fire time.
const sootData=window.sootArchive;
const planeN=sootData.nx*sootData.ny,volumeN=planeN*sootData.nz;
const extinction=Float32Array.from({length:256},(_,k)=>-Math.log(1-Math.min(k,254)/255));
let showSmoke=true,smokeTransparency=+$('mist').value;
function setupVolume(){
 for(let s of sootData.sides){
  s.cache=new Map();s.waiting=new Map();s.failed=new Set();s.canvas=document.createElement('canvas');
  s.density=new Float32Array(volumeN);s.key='';s.frame='';s.state='idle'
 }
 $('smokeOn').onchange=e=>{showSmoke=e.target.checked;$('mist').disabled=!showSmoke;requestDraw()};
 $('mist').oninput=e=>{smokeTransparency=+e.target.value;$('mistOut').textContent=smokeTransparency+'%';requestDraw()}
}
function smokeBlock(s,b){
 if(b<0||b>=s.blocks.length||s.cache.has(b)||s.waiting.has(b)||s.failed.has(b))return;
 s.waiting.set(b,unpack(s.blocks[b],Uint8Array).then(bytes=>{
  if(bytes.length!==Math.min(s.chunk,s.times.length-b*s.chunk)*volumeN)throw Error('Smoke3D block size');
  if(Math.abs(b-s.need)<=1){
   s.cache.set(b,bytes);
   for(let old of s.cache.keys())if(Math.abs(old-s.need)>1)s.cache.delete(old)
  }
 }).catch(()=>{s.failed.add(b)}).finally(()=>{s.waiting.delete(b);if(b===s.need||b===s.need2)requestDraw()}))
}
function smokeFrames(s,time){
 const j=index(s.times,time),k=Math.min(j+1,s.times.length-1),a=Math.floor(j/s.chunk),b=Math.floor(k/s.chunk);
 s.need=a;s.need2=b;smokeBlock(s,a);smokeBlock(s,b);
 if(s.failed.has(a)||s.failed.has(b))return 'error';
 if(!s.cache.has(a)||!s.cache.has(b))return 'loading';
 if(j%s.chunk>=s.chunk-4)smokeBlock(s,a+1);
 const f=k===j?0:(time-s.times[j])/(s.times[k]-s.times[j]);
 const key=j+':'+f;
 if(key===s.frame)return 'ready';
 let first=s.cache.get(a),second=s.cache.get(b),i0=j%s.chunk*volumeN,i1=k%s.chunk*volumeN;
 let {nx,ny}=sootData,minX=nx,maxX=-1,minY=ny,maxY=-1;
 let rho=s.density;
 for(let r=0;r<volumeN;r++){
  let v=first[i0+r],u=second[i1+r];if((v|u)===0){rho[r]=0;continue}
  let d=extinction[v]*(1-f)+extinction[u]*f;rho[r]=d;
  if(!d)continue;
  let x=r%nx,y=(r%planeN/nx)|0;
  if(x<minX)minX=x;if(x>maxX)maxX=x;if(y<minY)minY=y;if(y>maxY)maxY=y
 }
 s.frame=key;s.extent=[minX,maxX,minY,maxY];return 'ready'
}
function drawVolume(c,m,w,h,i){
 const s=sootData.sides[i],time=t+lead,stamp=$('stamp'+i);
 if(!showSmoke||smokeTransparency===100){s.state='hidden';return}
 s.state=time<s.times[0]||time>s.times.at(-1)?'end':smokeFrames(s,time);
 const status={loading:'Loading smoke',error:'Smoke unavailable',end:'End of smoke data',ready:'Smoke '+fixed(time,1)+' s'};
 stamp.textContent+='  ·  '+(lead&&mode<0?'Look-ahead +'+lead+' s  ':'')+status[s.state];
 if(s.state!=='ready'||s.extent[1]<0)return;
 const active=playing||spinning;
 const key=[s.frame,m.a,m.b,m.c,m.d,m.tx,m.ty,w,h,active].join('/');
 if(key!==s.key){
  s.rect=traceSoot(s,m,w,h,active);s.key=key
 }
 if(!s.rect)return;
 c.save();c.globalAlpha=1-smokeTransparency/100;c.imageSmoothingEnabled=true;c.drawImage(s.canvas,...s.rect);c.restore()
}
// Orthographic rays traverse the 10 vertical intervals. Each sample is interpolated
// in x, y and z. The optical transfer and cool grey shading are for display only.
function traceSoot(s,m,w,h,active){
 const {nx,ny,nz,step,origin:[ox,oy]}=sootData,[x0,x1,y0,y1]=s.extent;
 let l=w,r=0,top=h,bottom=0;
 for(let x of [x0-1,x1+1])for(let y of [y0-1,y1+1])for(let z of [0,nz-1]){
  let [u,v]=m.project(ox+x*step,oy+y*step,z*step);
  l=Math.min(l,u);r=Math.max(r,u);top=Math.min(top,v);bottom=Math.max(bottom,v)
 }
 l=Math.max(0,Math.floor(l)-2);r=Math.min(w,Math.ceil(r)+2);top=Math.max(0,Math.floor(top)-2);bottom=Math.min(h,Math.ceil(bottom)+2);
 let width=r-l,height=bottom-top;if(width<=0||height<=0)return null;
 let factor=Math.min(active?.79:1.2,Math.sqrt((active?76000:220000)/(width*height)),(active?9:15)/m.s);
 let W=Math.ceil(width*factor),H=Math.ceil(height*factor),canvas=s.canvas;
 if(canvas.width!==W||canvas.height!==H){canvas.width=W;canvas.height=H}
 const ctx=canvas.getContext('2d'),im=ctx.createImageData(W,H),buf=im.data;
 const [wx,wy]=m.invert(l+width/(2*W),top+height/(2*H));
 const ux=m.ca*width/(W*m.s*step),uy=-m.sa*width/(W*m.s*step);
 const vx=-m.sa*height/(H*m.s*m.se*step),vy=-m.ca*height/(H*m.s*m.se*step);
 const sub=Math.min(5,Math.ceil((active?.83:1.25)/m.se)),dz=1/sub,len=(nz-1)*sub;
 const rx=m.sa*m.ce/m.se,ry=m.ca*m.ce/m.se;
 let startX=(wx-ox)/step-(nz-1-dz*.5)*rx,startY=(wy-oy)/step-(nz-1-dz*.5)*ry;
 const sx=rx*dz,sy=ry*dz,ds=dz/m.se,rho=s.density;
 let zOffset=new Int32Array(len),zFrac=new Float32Array(len);
 for(let j=0;j<len;j++){let z=nz-1-(j+.5)*dz;zOffset[j]=Math.floor(z)*planeN;zFrac[j]=z-Math.floor(z)}
 for(let y=0,c=0;y<H;y++,startX+=vx,startY+=vy){
  let xg=startX,yg=startY;
  for(let x=0;x<W;x++,xg+=ux,yg+=uy,c+=4){
   let a=xg,b=yg,total=0,light=0,weight=0;
   for(let j=0;j<len;j++,a+=sx,b+=sy){
    if(a<0||b<0||a>=nx-1||b>=ny-1)continue;
    let ix=a|0,iy=b|0,p=zOffset[j]+iy*nx+ix,q=p+planeN;
    let lo=rho[p],hi=rho[q],l1=rho[p+1],h1=rho[q+1],l2=rho[p+nx],h2=rho[q+nx],l3=rho[p+nx+1],h3=rho[q+nx+1];
    if(!(lo+hi+l1+h1+l2+h2+l3+h3))continue;
    let f=a-ix,g=b-iy;
    let below=(lo+(l1-lo)*f)*(1-g)+(l2+(l3-l2)*f)*g;
    let above=(hi+(h1-hi)*f)*(1-g)+(h2+(h3-h2)*f)*g;
    let d=below+(above-below)*zFrac[j],tau=d*ds;
    // Light from above and one side. Shade gradients in the actual volume
    // so the leading edge remains legible without introducing random clouds.
    let strength=tau/((1+total)*(1+total+tau));
    let slope=(l1+h1-l2-h2)*.5;
    let normal=(below-above+slope)/(.038+d);
    light+=strength*(.23*(1-j/len)+.77/(1+12*d)+.36*clamp(normal,-.8,.8));
    weight+=strength;total+=tau
   }
   if(total<=.0001)continue;
   let shade=16+181*light/weight+48/(1+total*2);
   buf[c]=shade;buf[c+1]=shade+10;buf[c+2]=shade+19;
   buf[c+3]=255*(1-Math.exp(-2.8*total))
  }
 }
 ctx.putImageData(im,0,0);return [l,top,width,height]
}
