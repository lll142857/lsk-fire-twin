'use strict';

const lab = (() => {
  const gateway = createGateway(), library = window.f01Library;
  const phases = ['IDLE','DETECTION','RECOGNITION','RESPONSE','TREATMENT'];
  const names = ['Idle','Detect','Identify','Route','Actuate'];
  const colors = ['#9cb5c9','#5ce8b2','#ff8787'];
  const labels = ['Off','Guide','Stop'];
  const showNumber = n => n.toLocaleString('en-US');
  const button = (id, text) => '<button id="'+id+'">'+text+'</button>';
  let active = false, lamp = 66, state, painted, plottedLamp = -1, task;
  const stamp = () => fixed(t,2)+' s';
  const lampName = () => data.leds[lamp].id;
  const air = () => planNet.stations[planNet.anchors[lamp]][0];

  function mount() {
    pick('.opnav').insertAdjacentHTML('afterbegin', button('labBtn','Control room'));
    pick('.opactions span').outerHTML = button('systemBtn','System');
    $('systemBtn').innerHTML = ico('layers') + $('systemBtn').textContent;
    $('theatre').insertAdjacentHTML('afterend', `
      <div id="labMetrics" hidden></div>
      <aside id="labRail" hidden>
        <section class="unit gateway">
          <div class="pair"><b>Edge gateway</b><strong id="phaseBadge"></strong></div>
          <div id="steps">${names.map(s=>'<span>'+s+'</span>').join('')}</div>
          <div class="pair"><span>Read-only alarm · preset</span><b id="panelState"></b></div>
          <div class="pair"><span>Smoke peak · proxy</span><b id="peak"></b></div>
          <div id="proxyNote"></div>
        </section>
        <section class="unit">
          <div class="pair"><b>LED segments</b><span id="receipt"></span></div>
          <div class="pair"><select id="segment" aria-label="LED">${data.leds.map((l,i)=>'<option value="'+i+'">'+l.id+'</option>').join('')}</select>
          ${button('case67','067 reroute')}</div>
          <div class="pair" id="output"><b id="direction"></b><span id="compared"></span></div>
          <div id="ledStrip"></div>
          <div id="ledCaption"></div>
        </section>
        <section class="unit" id="override">
          <div class="pair"><b>Overrides</b>${button('clearLab','Reset')}</div>
          <span>Exclude stairs from routing</span>
          <div id="blocks">${E.map(e=>'<button data-block="'+e+'">'+e+'</button>').join('')}</div>
          <div id="faults">${button('cutProbe','')}${button('loseAck','')}</div>
          ${button('abort','')}
          <small>Simulated LEDs only. People, doors and smoke replay D4.</small>
        </section>
        <div id="labLinks">${button('archiveBtn','FDS library')}${button('logBtn','Event log')}</div>
      </aside>`);
    document.body.insertAdjacentHTML('beforeend', `
      <dialog id="hub">
        <div class="pair"><b>LSK / F01</b><button id="closeHub" aria-label="Close">${ico('close')}</button></div>
        <div id="hubTabs">${['Architecture','FDS library','Event log'].map((x,i)=>'<button data-hub="'+i+'">'+x+'</button>').join('')}</div>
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
    $('labBtn').title='Return to simulated gateway';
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
    writeOp('panelState',obs.alarm ? 'Alarm · 22 s' : 'Standby');
    writeOp('peak',located ? obs.peak.id+' · '+fixed(obs.peak.value,2)+'%' : '—');
    writeOp('proxyNote',aborted ? 'Output stopped. Recorded alarm unchanged.' :
      located ? obs.peak.name+'  /  '+'Smoke index, no CNN' : 'Awaiting alarm and sensor evidence');
    $('receipt').className = ack==='TIMEOUT' ? 'bad' : '';
    writeOp('receipt','ESP32 · '+'sim '+ack);
    const out = commands[lamp], orig = signal(lamp);
    writeOp('direction',label(out)+(out[2]?' → '+out[2]:''));
    $('direction').style.color = colors[out[0]];
    writeOp('compared','D4 · '+label(orig)+(orig[2]?' '+orig[2]:''));
    const reason = adviceNames[out[3]] || (ack==='TIMEOUT'?'ACK timeout, all outputs off':'Output idle');
    writeOp('ledCaption',reason);
    opHTML('ledStrip',commands.map((row,i)=>'<button data-channel="'+i+'" aria-label="'+data.leds[i].id+'" title="'+data.leds[i].id+' · '+label(row)+'" style="--led:'+colors[row[0]]+'" class="'+(i===lamp?'chosen':'')+'"></button>').join(''));
    all('[data-block]').forEach(b=>{
      const blocked=gateway.config.blocked.has(b.dataset.block);
      b.setAttribute('aria-pressed',blocked);
      b.textContent=(blocked?'× ':'')+b.dataset.block;
    });
    const off = gateway.config.offline;
    writeOp('cutProbe',off<0 ? 'Drop '+stations[air()].id : 'Restore '+stations[off].id);
    writeOp('loseAck',loss?'Restore ACK':'Drop ACK');
    writeOp('abort',aborted?'Resume simulation':'False alarm · reset to idle');
    for (const [id,flag] of [['cutProbe',off>=0],['loseAck',loss],['abort',aborted]])
      $(id).setAttribute('aria-pressed',flag);
    const arrived = timeIndex(sides[1].events,frame.q)+1;
    const metrics = [
      ['Sensors',obs.reporting,' / '+ns],
      ['At stairs · D4',showNumber(arrived),' / 1,000'],
      ...[1,2,0].map(i=>[labels[i],counts[i],'',colors[i]])
    ];
    opHTML('labMetrics',metrics.map(([k,v,u,c])=>'<div><span>'+k+'</span><b style="color:'+(c||'#e7f5fe')+'">'+v+'<small>'+u+'</small></b></div>').join(''));
  }

  function draw(ctx) {
    $('floorBtn').classList.remove('active');
    writeOp('locTag','SIMULATION / 1F');
    writeOp('viewName','Evacuation twin');
    writeOp('sceneNote','F01 · D4   /   '+'Replay + simulated LEDs');
    opHTML('opLegend','<i style="background:#ffdb74"></i>'+lampName()+'<i style="background:#54ece4"></i>'+'People');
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
      <b><em>0${id}</em>${title}</b><div>${body}</div><button data-link="${action}">${link} ↗</button>
      </section>`;
    const row=(a,b)=>'<p><span>'+a+'</span><strong>'+b+'</strong></p>';
    const guide=r.segments.filter(x=>x.simulatedOutput[0]===1).length;
    const lines=[
      card(5,'Human intervention',
        'Alarm reset, exit exclusions and local training requests',
        'Control room','control'),
      card(3,'Edge gateway',
        row('FSM',r.phase)+row('Fresh sensors',p.reporting+'/'+ns)+
        row('Crowd alerts',p.jammed)+row('Forecast','Trend +15 s'),
        'Route costs','policy'),
      card(1,'Digital twin hub',
        row('Static · IFC',showNumber(library.triangles)+' faces')+
        row('Present · alarm',p.alarm?'ON':'OFF')+
        row('Potential · smoke',f.candidate?.id??'—')+
        row('Projected · guide',guide+' / '+data.leds.length),
        'Snapshot','log'),
      card(2,'Offline computing',
        row('BIM → FDS',library.meshCount+' meshes')+
        row('Library','A / D3 / D4')+
        row('CNN','Unavailable')+
        row('Proxy','Peak sensor'),
        'Inspect runs','archive'),
      card(4,'Hardware simulation',
        'A × '+networks.A.count+' S × '+networks.S.count+' P × '+networks.P.count+' / '+doorIDs.length+' doors'+' / LED × '+data.leds.length+' · ESP32 '+r.ack,
        'Sensors','sensors')
    ];
    el.innerHTML='<div class="hubHint">'+'Simulated console snapshot'+' · '+fixed(s.time,2)+' s / '+
       'Signals → recognition → Dijkstra routing → simulated ACK'+'</div>'+
      '<div class="layers">'+lines.join('')+'</div><p>'+'Research replay. The 22 s event stands in for FACP. Messages and ACKs stay local. LED Advisor runs independently of overrides.'+'</p>';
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
      <div class="hubHint">F01 / Three runs at one ignition point · ${showNumber(library.cells)} cells</div>
      <div class="pair"><b>Heat release rate · kW</b><select id="runPick" aria-label="FDS"><option>D4</option><option>D3</option><option>A</option></select></div>
      <div id="plot"></div>
      <div class="pair"><b id="sampleLabel"></b><span id="sampleCount"></span></div>
      <input type="range" aria-label="FDS time" id="sampleTime" min="0" step="0.1">
      <table><thead><tr><th>Run</th><th>T50</th><th>T95</th><th>T100</th><th>FDS</th></tr></thead><tbody>
      ${Object.entries(runs).map(([key,r])=>'<tr id="run'+key+'"><td>'+key+' · '+(key==='A'?'No LED':'LED')+'</td>'+
        [r.arrivals[499],r.arrivals[949],r.arrivals[999],r.fdsEnd].map(v=>'<td>'+fixed(v,2)+' s</td>').join('')+'</tr>').join('')}
      </tbody></table>
      <p>Times are for 50%, 95% and 100% reaching the stairs. D3 supplies reference data. A and D4 have 3D replay. The separate 45-scenario, 85-detector study is not bundled.</p>
      <div class="pair">${button('train','Prepare retraining request')}<span id="jobState"></span></div>`;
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
      writeOp('sampleCount','Arrivals '+(index(run.arrivals,at)+1)+' / 1,000');
      for (const k in runs) $('run'+k).classList.toggle('chosen',key===k);
    }
    slider.max=END; slider.value=t;
    slider.oninput=plot; $('runPick').onchange=plot; plot();
    writeOp('jobState','Local JSON only. No cloud job.');
    $('train').onclick=()=>{
      task={kind:'local-request',dataset:'F01',referenceRuns:Object.keys(runs),
        target:'CNN localization',status:'NOT_SUBMITTED',created:new Date().toISOString(),
        missing:['multi-location training data','detector mapping','training service']};
      gateway.record(t,'RETRAIN_REQUEST',task);
      download('F01-request',task);
      writeOp('jobState','Request ready · no training');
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
    el.innerHTML=`<div class="pair"><b>${stamp()} / ${s.projected.phase}</b>${button('exportFrame','Export snapshot + log')}</div>
      <pre id="packet"></pre><p>Tuple order is state, direction, exit and reason. Log shows visited state changes in session order.</p>
      <table><thead><tr><th>#</th><th>s</th><th>Event</th><th>Details</th></tr></thead>
      <tbody>${s.log.slice(-50).reverse().map(r=>'<tr><td>'+r.seq+'</td><td>'+fixed(r.time,2)+'</td><td>'+r.event+'</td><td>'+JSON.stringify(r.detail)+'</td></tr>').join('')}</tbody></table>`;
    $('packet').textContent=Object.entries({...segment,ack:s.projected.ack}).map(([k,v])=>k.padEnd(16)+JSON.stringify(v)).join('\n');
    $('exportFrame').onclick=()=>download('F01-'+s.time+'s',s);
  }

  return {mount, leave, select, update, draw, restart,
          get active(){return active}, get commands(){return state.commands}};
})();
