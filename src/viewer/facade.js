const packedTower='__TOWER__';
let towerPaint,towerKey='',frontEdges=[];
async function loadTower(){
 const src=await unpack(packedTower,Int16Array),arr=new Int16Array(src.length/10*12);
 for(let j=0,k=0;j<src.length;j+=10){
  for(let d=0;d<9;d+=3){arr[k++]=src[j+d];arr[k++]=src[j+d+1];arr[k++]=src[j+d+2];arr[k++]=src[j+9]}
  // Locate the visible 1F facade on the vertical plane through the incident.
  let hit=[];
  for(let i=0;i<9;i+=3){
   let a=j+i,b=j+(i+3)%9,u=src[a+2],v=src[b+2];
   if((u>800)===(v>800))continue;
   let q=(800-u)/(v-u);
   hit.push((src[a]+q*(src[b]-src[a]))/400+166,(src[a+1]+q*(src[b+1]-src[a+1]))/400+63)
  }
  if(hit.length===4)frontEdges.push(hit)
 }
 try{towerPaint=glTower($('facade'),arr)}
 catch(err){console.warn(err);let copy=$('facade').cloneNode();$('facade').replaceWith(copy);towerPaint=cpuTower(copy,arr)}
}
function glTower(el,arr){
 let gl=el.getContext('webgl2',{antialias:true,alpha:true,preserveDrawingBuffer:true,premultipliedAlpha:false});
 if(!gl)throw Error('Using software rasterization');
 function shader(type,src){
  let sh=gl.createShader(type);gl.shaderSource(sh,'#version 300 es\nprecision highp float;\n'+src);gl.compileShader(sh);
  if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));return sh
 }
 const program=gl.createProgram();
 gl.attachShader(program,shader(gl.VERTEX_SHADER,`
 layout(location=0) in vec4 a;
 uniform vec4 viewX,viewY,viewZ;
 out vec3 world;
 out vec3 sun;
 flat out vec2 material;
 void main(){
   world=a.xyz*.0025;
   vec4 p=vec4(world,1.);
   gl_Position=vec4(dot(p,viewX),dot(p,viewY),dot(p,viewZ),1.);
   sun=vec3(dot(world,vec3(.6,-.8,0.)),dot(world,vec3(.64,.48,.6)),dot(world,vec3(.48,.36,-.8)))/vec3(160.,160.,240.)+.5;
   material=vec2(mod(a.w,256.),mod(floor(a.w/256.),256.)/255.);
 }`));
 gl.attachShader(program,shader(gl.FRAGMENT_SHADER,`
 uniform float cap,alert;
 uniform bool depthPass;
 uniform highp sampler2DShadow depthTex;
 in vec3 world;
 in vec3 sun;
 flat in vec2 material;
 out vec4 outColor;
 void main(){
   if(depthPass){outColor=vec4(1.);return;}
   if(world.z>cap)discard;
   int kind=int(material.x+.5);
   float value=material.y;
   float shade=0.;
   for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)
    shade+=texture(depthTex,vec3(sun.xy+vec2(float(x),float(y))*.00039,sun.z-.00065))/9.;
   vec3 color=vec3(.76,.83,.89);
   if(kind==2)color=vec3(.69,.78,.86);
   if(kind==5)color=vec3(.58,.75,.84);
   if(kind==6||kind==4){
    float ref=sin(world.x*.16+world.y*.22+world.z*.38);
    color=mix(vec3(.075,.24,.36),vec3(.26,.57,.72),.43+.2*ref+.32*value);
    value=.55+.22*value;
   }
   color*=.48+.63*value;
   color*=mix(vec3(.4,.54,.69),vec3(1.08,1.065,1.03),shade);
   color*=.8+.2*smoothstep(-5.5,14.,world.z);
   color+=vec3(.018,.043,.071);
   if(world.z>=-.2&&world.z<4.2){
    float rim=1.-smoothstep(0.,.22,min(abs(world.z+.14),abs(world.z-4.08)));
    color=mix(color,mix(vec3(.02,.89,.94),vec3(1.,.35,.11),alert),.24+.35*alert+.32*rim);
   }
   outColor=vec4(color,1.);
 }`));
 gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
 gl.useProgram(program);
 let buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.bufferData(gl.ARRAY_BUFFER,arr,gl.STATIC_DRAW);
 gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,4,gl.SHORT,false,0,0);
 const U=n=>gl.getUniformLocation(program,n),axes=(x,y,z)=>{gl.uniform4fv(U('viewX'),x);gl.uniform4fv(U('viewY'),y);gl.uniform4fv(U('viewZ'),z)};
 gl.enable(gl.DEPTH_TEST);
 const tex=gl.createTexture(),fb=gl.createFramebuffer(),S=Math.min(3072,gl.getParameter(gl.MAX_TEXTURE_SIZE));
 gl.bindTexture(gl.TEXTURE_2D,tex);gl.texImage2D(gl.TEXTURE_2D,0,gl.DEPTH_COMPONENT24,S,S,0,gl.DEPTH_COMPONENT,gl.UNSIGNED_INT,null);
 for(let [k,v] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_COMPARE_MODE,gl.COMPARE_REF_TO_TEXTURE],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]])gl.texParameteri(gl.TEXTURE_2D,k,v);
 gl.bindFramebuffer(gl.FRAMEBUFFER,fb);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,tex,0);gl.drawBuffers([gl.NONE]);gl.readBuffer(gl.NONE);
 if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw Error('Depth buffer');
 gl.bindTexture(gl.TEXTURE_2D,null);gl.viewport(0,0,S,S);gl.clear(gl.DEPTH_BUFFER_BIT);
 gl.uniform1i(U('depthPass'),1);axes([.6/80,-.8/80,0,0],[.64/80,.48/80,.6/80,0],[.48/120,.36/120,-.8/120,0]);
 gl.drawArrays(gl.TRIANGLES,0,arr.length/4);gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.bindTexture(gl.TEXTURE_2D,tex);
 gl.uniform1i(U('depthPass'),0);
 return (m,w,h,cap,alert)=>{
  let r=Math.max(1.35,Math.min(2,devicePixelRatio)),W=Math.round(w*r),H=Math.round(h*r);
  if(el.width!==W||el.height!==H){el.width=W;el.height=H}
  gl.viewport(0,0,W,H);gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  axes([2*m.a/w,2*m.c/w,0,2*m.x/w-1],[-2*m.b/h,-2*m.d/h,2*m.up/h,1-2*m.y/h],[m.ce*m.sa/120,m.ce*m.ca/120,-m.se/120,0]);
  gl.uniform1f(U('cap'),cap);gl.uniform1f(U('alert'),alert);gl.drawArrays(gl.TRIANGLES,0,arr.length/4)
 }
}
// Depth-buffered fallback for local browsers without WebGL2.
function cpuTower(el,arr){
 const c=el.getContext('2d'),pts=new Float32Array(12);
 return (m,w,h,cap,alarm)=>{
  const scale=1.25,W=el.width=Math.round(w*scale),H=el.height=Math.round(h*scale),im=c.createImageData(W,H),pixels=new Uint32Array(im.data.buffer),depth=new Float32Array(W*H).fill(Infinity);
  for(let j=0;j<arr.length;j+=12){
   for(let k=0;k<12;k+=4){
    let x=arr[j+k]/400,y=arr[j+k+1]/400,z=arr[j+k+2]/400;
    pts[k]=(m.x+m.a*x+m.c*y)*scale;pts[k+1]=(m.y+m.b*x+m.d*y-m.up*z)*scale;
    pts[k+2]=(m.sa*x+m.ca*y)*m.ce-m.se*z;pts[k+3]=z
   }
   let x=pts[0],y=pts[1],u=pts[4]-x,v=pts[5]-y,p=pts[8]-x,q=pts[9]-y,det=u*q-v*p;if(Math.abs(det)<.05)continue;
   let x0=Math.max(0,Math.ceil(x+Math.min(0,u,p))),x1=Math.min(W-1,x+Math.max(0,u,p)),y0=Math.max(0,Math.ceil(y+Math.min(0,v,q))),y1=Math.min(H-1,y+Math.max(0,v,q));
   let type=arr[j+3]&255,tone=.32+((arr[j+3]>>8)&255)/300;
   let col=type===6||type===4?[45,114,151]:type===5?[145,180,202]:[193,214,229];
   let rgba=(r,g,b)=>0xff000000|(Math.min(255,b*tone)<<16)|(Math.min(255,g*tone)<<8)|Math.min(255,r*tone);
   let value=rgba(...col),floor=alarm?rgba(255,124,71):rgba(69,197,212);
   for(let b=y0;b<=y1;b++)for(let a=x0;a<=x1;a++){
    let i=((a-x)*q-(b-y)*p)/det,k=((b-y)*u-(a-x)*v)/det;
    if(i<0||k<0||i+k>1)continue;
    let z=(1-i-k)*pts[3]+i*pts[7]+k*pts[11];if(z>cap)continue;
    let d=(1-i-k)*pts[2]+i*pts[6]+k*pts[10],at=b*W+a;
    if(d<depth[at]){depth[at]=d;pixels[at]=z>=-.2&&z<4.2?floor:value}
   }
  }
  c.putImageData(im,0,0)
 }
}
