'use strict';

const lab = (() => {
  const gateway = createGateway(), library = window.f01Library;
  const en = document.documentElement.lang === 'en';
  const tr = (zh, english) => en ? english : zh;
  const phases = ['IDLE','DETECTION','RECOGNITION','RESPONSE','TREATMENT'];
  const names = en ? ['Idle','Detect','Identify','Route','Actuate'] : ['待机','检测','识别','规划','执行'];
  const colors = ['#9cb5c9','#5ce8b2','#ff8787'];
  const labels = en ? ['Off','Guide','Stop'] : ['熄灭','引导','禁行'];
  const showNumber = n => n.toLocaleString('en-US');
  const button = (id, text) => '<button id="'+id+'">'+text+'</button>';
  let active = false, lamp = 66, state, painted, plottedLamp = -1, task;
  const stamp = () => fixed(t,2)+' s';
  const lampName = () => data.leds[lamp].id;
  const air = () => planNet.stations[planNet.anchors[lamp]][0];

  function mount() {
    pick('.opnav').insertAdjacentHTML('afterbegin', button('labBtn',tr('联动控制台','Control room')));
    pick('.opactions span').outerHTML = button('systemBtn',tr('系统架构','System')) +
      '<a id="locale" href="'+(en?'index':'en')+'.html">'+tr('EN','中文')+'</a>';
    $('systemBtn').innerHTML = ico('layers') + $('systemBtn').textContent;
    $('theatre').insertAdjacentHTML('afterend', `
      <div id="labMetrics" hidden></div>
      <aside id="labRail" hidden>
        <section class="unit gateway">
          <div class="pair"><b>${tr('边缘网关','Edge gateway')}</b><strong id="phaseBadge"></strong></div>
          <div id="steps">${names.map(s=>'<span>'+s+'</span>').join('')}</div>
          <div class="pair"><span>${tr('只读火警 · 预设','Read-only alarm · preset')}</span><b id="panelState"></b></div>
          <div class="pair"><span>${tr('烟感峰值定位 · 代理','Smoke peak · proxy')}</span><b id="peak"></b></div>
          <div id="proxyNote"></div>
        </section>
        <section class="unit">
          <div class="pair"><b>${tr('分段灯带','LED segments')}</b><span id="receipt"></span></div>
          <div class="pair"><select id="segment" aria-label="LED">${data.leds.map((l,i)=>'<option value="'+i+'">'+l.id+'</option>').join('')}</select>
          ${button('case67',tr('067 改向示例','067 reroute'))}</div>
          <div class="pair" id="output"><b id="direction"></b><span id="compared"></span></div>
          <div id="ledStrip"></div>
          <div id="ledCaption"></div>
        </section>
        <section class="unit" id="override">
          <div class="pair"><b>${tr('人工干预','Overrides')}</b>${button('clearLab',tr('恢复默认','Reset'))}</div>
          <span>${tr('封锁楼梯入口并重新规划','Exclude stairs from routing')}</span>
          <div id="blocks">${E.map(e=>'<button data-block="'+e+'">'+e+'</button>').join('')}</div>
          <div id="faults">${button('cutProbe','')}${button('loseAck','')}</div>
          ${button('abort','')}
          <small>${tr('仅影响模拟灯带。人员、门和烟气沿用 D4 记录。','Simulated LEDs only. People, doors and smoke replay D4.')}</small>
        </section>
        <div id="labLinks">${button('archiveBtn',tr('火场知识库','FDS library'))}${button('logBtn',tr('事件与导出','Event log'))}</div>
      </aside>`);
    document.body.insertAdjacentHTML('beforeend', `
      <dialog id="hub">
        <div class="pair"><b>LSK　/　F01</b><button id="closeHub" aria-label="Close">${ico('close')}</button></div>
        <div id="hubTabs">${[tr('系统架构','Architecture'),tr('火场知识库','FDS library'),tr('事件与导出','Event log')].map((x,i)=>'<button data-hub="'+i+'">'+x+'</button>').join('')}</div>
        <div id="hubPage"></div>
      </dialog>`);
    $('labBtn').onclick = enter;
    $('systemBtn').onclick = () => hub(0);
    $('archiveBtn').onclick = () => hub(1);
    $('logBtn').onclick = () => hub(2);
    $('closeHub').onclick = () => $('hub').close();
    all('[data-hub]').forEach(b=>b.onclick=()=>hub(+b.dataset.hub));
    $('hub').onkeydown = e => e.stopPropagation();
    all('[data-block]').forEach(b=>b.onclick=()=>change('exit', b.dataset.block));
    $('segment').onchange = e => select(+e.target.value);
    $('clearLab').onclick = () => change('reset');
    $('abort').onclick = () => change('abort',!state.aborted);
    $('cutProbe').onclick = () => change('probe',gateway.config.offline < 0 ? air() : -1);
    $('loseAck').onclick = () => change('loss',!state.loss);
    $('case67').onclick = () => {
      change('reset'); select(66); opSeek(49.5); floorDimension(true); preset3('iso');
      $('speed').value=$('opSpeed').value='1'; play();
    };
    $('labBtn').title=tr('回到模拟网关','Return to simulated gateway');
    $('ledStrip').onclick=e=>{const b=e.target.closest('[data-channel]');if(b)select(+b.dataset.channel)};
    $('elapsed').addEventListener('change',()=>active && gateway.record(t,'SEEK',{}));
    enter();
    opSeek(59.5);
  }

  function enter() {
    if (active) return;
    networkMode(false); adviceMode(false); opScene('floor'); floorDimension(false);
    if (accessOpen) inspectDoor('');
    active = true;
    $('rail').hidden = true;
    $('labRail').hidden = $('labMetrics').hidden = false;
    pick('.opbody').classList.add('experiment');
    $('labBtn').classList.add('active');
    $('startAuto').hidden = true;
    painted = null;
    select(lamp);
  }

  function leave() {
    if (!active) return;
    active = false;
    $('rail').hidden = false;
    $('labRail').hidden = $('labMetrics').hidden = true;
    pick('.opbody').classList.remove('experiment');
    $('labBtn').classList.remove('active');
    $('startAuto').hidden = false;
    requestDraw();
  }

  function restart() {
    change('reset'); opSeek(0); play();
  }

  function change(action,value) {
    gateway.change(t,action,value);
    update();
    requestDraw();
  }

  function select(i) {
    lamp = i;
    $('segment').value = i;
    requestDraw();
  }

  function update() {
    state = gateway.step(t);
    if (painted === state && plottedLamp === lamp) return;
    painted = state;
    plottedLamp = lamp;
    const {obs, phase, ack, counts, commands, frame, aborted, loss, located} = state;
    const phaseIndex = phase === 'FAIL_SAFE' ? 4 : phases.indexOf(phase);
    writeOp('phaseBadge',phase);
    $('phaseBadge').classList.toggle('bad',phase==='FAIL_SAFE');
    all('#steps span').forEach((el,i)=>el.classList.toggle('passed',i<=phaseIndex));
    writeOp('panelState',obs.alarm ? tr('预警 · 22 s','Alarm · 22 s') : tr('未预警','Standby'));
    writeOp('peak',located ? obs.peak.id+' · '+fixed(obs.peak.value,2)+'%' : '—');
    writeOp('proxyNote',aborted ? tr('已中止模拟输出，原始预警保持只读。','Output stopped. Recorded alarm unchanged.') :
      located ? obs.peak.name+'  /  '+tr('烟雾指数，未接入 CNN','Smoke index, no CNN') : tr('等待预警及传感证据','Awaiting alarm and sensor evidence'));
    $('receipt').className = ack==='TIMEOUT' ? 'bad' : '';
    writeOp('receipt','ESP32 · '+tr('模拟 ','sim ')+ack);
    const out = commands[lamp], orig = signal(lamp);
    writeOp('direction',label(out)+(out[2]?' → '+out[2]:''));
    $('direction').style.color = colors[out[0]];
    writeOp('compared','D4 · '+label(orig)+(orig[2]?' '+orig[2]:''));
    const reason = adviceNames[out[3]] || (ack==='TIMEOUT'?tr('回执超时，撤销全部输出','ACK timeout, all outputs off'):tr('模拟输出待机','Output idle'));
    writeOp('ledCaption',reason);
    opHTML('ledStrip',commands.map((row,i)=>'<button data-channel="'+i+'" aria-label="'+data.leds[i].id+'" title="'+data.leds[i].id+' · '+label(row)+'" style="--led:'+colors[row[0]]+'" class="'+(i===lamp?'chosen':'')+'"></button>').join(''));
    all('[data-block]').forEach(b=>{
      const blocked=gateway.config.blocked.has(b.dataset.block);
      b.setAttribute('aria-pressed',blocked);
      b.textContent=(blocked?'× ':'')+b.dataset.block;
    });
    const off = gateway.config.offline;
    writeOp('cutProbe',off<0 ? tr('断开 ','Drop ')+stations[air()].id : tr('恢复 ','Restore ')+stations[off].id);
    writeOp('loseAck',loss?tr('恢复 ACK','Restore ACK'):tr('模拟丢包','Drop ACK'));
    writeOp('abort',aborted?tr('恢复模拟响应','Resume simulation'):tr('误报中止 · 返回待机','False alarm · reset to idle'));
    for (const [id,flag] of [['cutProbe',off>=0],['loseAck',loss],['abort',aborted]])
      $(id).setAttribute('aria-pressed',flag);
    const arrived = timeIndex(sides[1].events,frame.q)+1;
    const metrics = [
      [tr('虚拟测点','Sensors'),obs.reporting,' / '+ns],
      [tr('已到楼梯 · D4','At stairs · D4'),showNumber(arrived),' / 1,000'],
      ...[1,2,0].map(i=>[labels[i],counts[i],'',colors[i]])
    ];
    opHTML('labMetrics',metrics.map(([k,v,u,c])=>'<div><span>'+k+'</span><b style="color:'+(c||'#e7f5fe')+'">'+v+'<small>'+u+'</small></b></div>').join(''));
  }

  function draw(ctx) {
    $('floorBtn').classList.remove('active');
    writeOp('locTag',tr('模拟推演　/　1F','SIMULATION　/　1F'));
    writeOp('viewName',tr('一层疏散联动','Evacuation twin'));
    writeOp('sceneNote','F01 · D4   /   '+tr('轨迹回放 + 模拟灯控','Replay + simulated LEDs'));
    opHTML('opLegend','<i style="background:#ffdb74"></i>'+lampName()+'<i style="background:#54ece4"></i>'+tr('人员','People'));
    const project = opView.mat.project;
    ctx.save();
    if (state.commands[lamp][0]===1) {
      ctx.beginPath();
      for(let u=planNet.anchors[lamp];u>=0;u=state.frame.parent[u])
        ctx.lineTo(...project(...topology[u]));
      ctx.strokeStyle='#ffda66';ctx.lineWidth=2.7;ctx.setLineDash([6,4]);ctx.stroke();ctx.setLineDash([]);
    }
    const {a,b}=data.leds[lamp];
    const [x,y]=project((a[0]+b[0])/2,(a[1]+b[1])/2);
    ctx.lineWidth=2.4;ctx.strokeStyle='#ffda66';
    ctx.beginPath();ctx.arc(x,y,11,0,Math.PI*2);ctx.stroke();
    ctx.font='bold 13px Consolas';ctx.textAlign='center';
    ctx.strokeStyle='#051320';ctx.lineWidth=4;ctx.fillStyle='#ffdd7b';
    ctx.strokeText(lampName(),x,y-17);ctx.fillText(lampName(),x,y-17);
    for (const exit of gateway.config.blocked) {
      const p=project(...data.goals[exit]);
      ctx.fillStyle='#ab383e';ctx.fillRect(p[0]-23,p[1]-12,46,23);
      ctx.fillStyle='white';ctx.fillText('× '+exit,p[0],p[1]+5);
    }
    ctx.restore();
  }

  function hub(page) {
    stop();
    if (!$('hub').open) $('hub').showModal();
    all('[data-hub]').forEach((b,i)=>b.classList.toggle('active',i===page));
    const el=$('hubPage');
    el.scrollTop=0;
    const snapshot=gateway.snapshot(t);
    if (page===0) architecture(el,snapshot);
    if (page===1) archive(el);
    if (page===2) events(el,snapshot);
  }

  function architecture(el,s) {
    const {present:p, projected:r, potential:f}=s;
    const card=(id,title,body,link,action)=>`<section class="layer layer${id}">
      <b><em>0${id}</em>${title}</b><div>${body}</div><button data-link="${action}">${link}　↗</button>
      </section>`;
    const row=(a,b)=>'<p><span>'+a+'</span><strong>'+b+'</strong></p>';
    const guide=r.segments.filter(x=>x.simulatedOutput[0]===1).length;
    const lines=[
      card(5,tr('人工干预','Human intervention'),
        tr('误报复位、入口封锁与本地训练请求','Alarm reset, exit exclusions and local training requests'),
        tr('进入控制台','Control room'),'control'),
      card(3,tr('边缘网关','Edge gateway'),
        row('FSM',r.phase)+row(tr('有效测点','Fresh sensors'),p.reporting+'/'+ns)+
        row(tr('人流拥堵点','Crowd alerts'),p.jammed)+row(tr('预测方式','Forecast'),tr('趋势 +15 s','Trend +15 s')),
        tr('查看路径代价','Route costs'),'policy'),
      card(1,tr('数字孪生数据中心','Digital twin hub'),
        row(tr('静态 · IFC','Static · IFC'),showNumber(library.triangles)+tr(' 面',' faces'))+
        row(tr('当前 · 只读预警','Present · alarm'),p.alarm?'ON':'OFF')+
        row(tr('潜在 · 烟感峰值','Potential · smoke'),f.candidate?.id??'—')+
        row(tr('推演 · 绿灯','Projected · guide'),guide+' / '+data.leds.length),
        tr('查看数据快照','Snapshot'),'log'),
      card(2,tr('离线计算','Offline computing'),
        row('BIM → FDS',library.meshCount+tr(' 网格块',' meshes'))+
        row(tr('知识库','Library'),'A / D3 / D4')+
        row('CNN',tr('无适配权重','Unavailable'))+
        row(tr('定位替代','Proxy'),tr('峰值测点','Peak sensor')),
        tr('查询联算记录','Inspect runs'),'archive'),
      card(4,tr('硬件模拟','Hardware simulation'),
        'A × '+networks.A.count+'　S × '+networks.S.count+'　P × '+networks.P.count+'　/　'+doorIDs.length+tr(' 扇门',' doors')+'　/　LED × '+data.leds.length+' · ESP32 '+r.ack,
        tr('虚拟传感网络','Sensors'),'sensors')
    ];
    el.innerHTML='<div class="hubHint">'+tr('控制台模拟快照','Simulated console snapshot')+' · '+fixed(s.time,2)+' s　/　'+
       tr('采集 → 识别 → Dijkstra 路径 → 模拟回执','Signals → recognition → Dijkstra routing → simulated ACK')+'</div>'+
      '<div class="layers">'+lines.join('')+'</div><p>'+tr('仅限研究演示。火警由 22 秒事件代替，消息和回执在浏览器内模拟。灯控推演页独立计算，可对照未干预的建议。','Research replay. The 22 s event stands in for FACP. Messages and ACKs stay local. LED Advisor runs independently of overrides.')+'</p>';
    all('[data-link]').forEach(b=>b.onclick=()=>{
      const to=b.dataset.link;
      if (to==='archive'||to==='log') return hub(to==='archive'?1:2);
      $('hub').close();
      if(to==='control') enter();
      if(to==='policy'){adviceMode(true);setAdvLamp(lamp)}
      if(to==='sensors') networkMode(true);
    });
  }

  function archive(el) {
    const runs=library.runs;
    el.innerHTML=`
      <div class="hubHint">F01　/　${tr('同一火源的三次联算','Three runs at one ignition point')}　·　${showNumber(library.cells)} ${tr('网格单元','cells')}</div>
      <div class="pair"><b>${tr('热释放速率','Heat release rate')} · kW</b><select id="runPick" aria-label="FDS"><option>D4</option><option>D3</option><option>A</option></select></div>
      <div id="plot"></div>
      <div class="pair"><b id="sampleLabel"></b><span id="sampleCount"></span></div>
      <input type="range" aria-label="FDS time" id="sampleTime" min="0" step="0.1">
      <table><thead><tr><th>${tr('组别','Run')}</th><th>T50</th><th>T95</th><th>T100</th><th>FDS</th></tr></thead><tbody>
      ${Object.entries(runs).map(([key,r])=>'<tr id="run'+key+'"><td>'+key+' · '+(key==='A'?tr('无灯','No LED'):'LED')+'</td>'+
        [r.arrivals[499],r.arrivals[949],r.arrivals[999],r.fdsEnd].map(v=>'<td>'+fixed(v,2)+' s</td>').join('')+'</tr>').join('')}
      </tbody></table>
      <p>${tr('T50 / T95 / T100 为相应比例人员到达本层楼梯入口的时刻。D3 提供预测参考，三维复盘展示 A 和 D4。组员的 45 个场景、85 个探测器数据集未包含在本包中。','Times are for 50%, 95% and 100% reaching the stairs. D3 supplies reference data. A and D4 have 3D replay. The separate 45-scenario, 85-detector study is not bundled.')}</p>
      <div class="pair">${button('train',tr('生成再训练请求','Prepare retraining request'))}<span id="jobState"></span></div>`;
    const slider=$('sampleTime');
    function plot() {
      const key=$('runPick').value, run=runs[key], series=run.hrr, end=series.at(-1)[0];
      const max=100*Math.ceil(Math.max(...series.map(d=>d[1]))/100);
      slider.max=end; slider.value=Math.min(+slider.value,end);
      const q=+slider.value, [at,value]=series[index(series,q,x=>x[0])];
      const x=v=>45+800*v/end, y=v=>132-115*v/max;
      const points=series.map(([a,b])=>x(a)+','+y(b)).join(' ');
      $('plot').innerHTML=`<svg viewBox="0 0 860 157" role="img" aria-label="HRR (kW)">
        ${[0,max/2,max].map(v=>'<path stroke="#284459" d="M45 '+y(v)+'h800"/><text x="3" y="'+(y(v)+4)+'">'+v+'</text>').join('')}
        <polygon fill="#40d9c41a" points="45,132 ${points} 845,132"/>
        <polyline fill="none" stroke="#58e5d0" stroke-width="2" points="${points}"/>
        <path stroke="#ffb865" stroke-dasharray="4 3" d="M${x(at)} 10V132"/>
        <circle fill="#ffb865" cx="${x(at)}" cy="${y(value)}" r="4"/>
        <text x="44" y="153">0 s</text><text x="845" y="153" text-anchor="end">${fixed(end,1)} s</text></svg>`;
      writeOp('sampleLabel',key+'  /  '+fixed(at,2)+' s · '+fixed(value,1)+' kW');
      writeOp('sampleCount',tr('到达 ','Arrivals ')+(index(run.arrivals,at)+1)+' / 1,000');
      for (const k in runs) $('run'+k).classList.toggle('chosen',key===k);
    }
    slider.max=END; slider.value=t;
    slider.oninput=plot; $('runPick').onchange=plot; plot();
    writeOp('jobState',tr('仅生成本地 JSON，未提交云端','Local JSON only. No cloud job.'));
    $('train').onclick=()=>{
      task={kind:'local-request',dataset:'F01',referenceRuns:Object.keys(runs),
        target:'CNN localization',status:'NOT_SUBMITTED',created:new Date().toISOString(),
        missing:['multi-location training data','detector mapping','training service']};
      gateway.record(t,'RETRAIN_REQUEST',task);
      download('F01-request',task);
      writeOp('jobState',tr('请求已生成 · 未训练','Request ready · no training'));
    };
  }

  function download(name,obj) {
    const url=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)],{type:'application/json'}));
    const a=document.createElement('a');
    a.href=url;a.download=name+'.json';a.click();
    setTimeout(()=>URL.revokeObjectURL(url),3000);
  }

  function events(el,s) {
    const segment=s.projected.segments[lamp];
    el.innerHTML=`<div class="pair"><b>${stamp()}　/　${s.projected.phase}</b>${button('exportFrame',tr('导出快照与日志','Export snapshot + log'))}</div>
      <pre id="packet"></pre><p>${tr('顺序为状态、方向、出口、原因。日志按本次操作顺序排列，仅记录已访问的控制台状态变化。','Tuple order is state, direction, exit and reason. Log shows visited state changes in session order.')}</p>
      <table><thead><tr><th>#</th><th>s</th><th>${tr('事件','Event')}</th><th>${tr('详情','Details')}</th></tr></thead>
      <tbody>${s.log.slice(-50).reverse().map(r=>'<tr><td>'+r.seq+'</td><td>'+fixed(r.time,2)+'</td><td>'+r.event+'</td><td>'+JSON.stringify(r.detail)+'</td></tr>').join('')}</tbody></table>`;
    $('packet').textContent=Object.entries({...segment,ack:s.projected.ack}).map(([k,v])=>k.padEnd(16)+JSON.stringify(v)).join('\n');
    $('exportFrame').onclick=()=>download('F01-'+s.time+'s',s);
  }

  return {mount, leave, select, update, draw, restart,
          get active(){return active}, get commands(){return state.commands}};
})();
