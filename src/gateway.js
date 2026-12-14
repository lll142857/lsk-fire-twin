'use strict';

// One independent experiment per console. Re-seeking uses the current scenario
// settings throughout the history window. The archived command stream is immutable.
function createGateway() {
  const config = {blocked: new Set(), offline: -1, horizon: 15, cache: new Map()};
  const log = [];
  let aborted = false, loss = false, current, seq = 0, lastState = '';
  const record = (time, event, detail) => log.push({seq: ++seq, time, event, detail});

  function change(time, action, value) {
    switch (action) {
      case 'exit':
        if (!E.includes(value)) throw new RangeError(value);
        if (config.blocked.has(value)) config.blocked.delete(value);
        else config.blocked.add(value);
        config.cache.clear();
        break;
      case 'probe':
        config.offline = value;
        config.cache.clear();
        break;
      case 'abort': aborted = value; break;
      case 'loss': loss = value; break;
      case 'reset':
        config.blocked.clear();
        config.offline = -1;
        aborted = loss = false;
        config.cache.clear();
        break;
      default: throw new RangeError(action);
    }
    record(time, action, {value, blocked: [...config.blocked]});
    current = null;
  }

  // The read-only alarm is the original 22 s scenario marker. Sensor evidence
  // corroborates the replay. A smoke peak is a proxy, never a CNN prediction.
  function observe(frame) {
    let peak = null, heat = null, reporting = 0, jammed = 0;
    frame.sensors.forEach((r, i) => {
      if (!r) return;
      reporting++;
      const n = stations[i];
      if (n.type === 'S' && (!peak || r.v[5] > peak.value))
        peak = {id:n.id, name:n.name, x:n.x, y:n.y, value:r.v[5], stamp:r.stamp};
      if (n.type === 'A' && (!heat || r.v[0] > heat.value))
        heat = {id:n.id, value:r.v[0], stamp:r.stamp};
      if (n.type === 'P' && r.state === 2) jammed++;
    });
    return {reporting, peak, heat, jammed, alarm: frame.q >= 22};
  }

  function step(time) {
    const frame = adviceFrame(time, config);
    if (current?.frame === frame) return current;
    const q = frame.q, obs = observe(frame);
    const evidence = obs.peak?.value >= 1 || obs.heat?.value >= 35;
    const located = obs.alarm && evidence && !!obs.peak?.value && !aborted && q >= 22.5;
    // Half-second demonstration stages, independent of wall clock / dropped frames.
    let phase = 'IDLE';
    if (!aborted && q < DONE && obs.alarm) {
      if (!evidence || q < 22.5) phase = 'DETECTION';
      else if (!located || q < 23) phase = 'RECOGNITION';
      else if (q < 23.5) phase = 'RESPONSE';
      else phase = loss ? 'FAIL_SAFE' : 'TREATMENT';
    }
    const sent = phase === 'TREATMENT' || phase === 'FAIL_SAFE';
    const ack = sent ? (loss ? 'TIMEOUT' : 'ACK') : '—';
    const commands = frame.final.map(row => phase === 'TREATMENT' ? row : [0,0,null,phase]);
    const counts = [0,0,0];
    commands.forEach(row => counts[row[0]]++);
    const stamp = [phase, ack, ...counts].join('/');
    if (stamp !== lastState) {
      record(q, phase, {ack, off:counts[0], green:counts[1], red:counts[2]});
      lastState = stamp;
    }
    current = {phase, ack, obs, located, frame, counts, commands, aborted, loss, sent};
    return current;
  }

  function snapshot(time) {
    const state = step(time);
    const {frame, commands, sent, phase, ack, obs, located} = state;
    const topic = 'sim/lsk/1f/';
    return {
      schema: 'lsk.replay.v1', simulationOnly:true, run:'F01/D4', time:frame.q,
      settings:{aborted, loss, blocked:[...config.blocked], offline:stations[config.offline]?.id ?? null,
                horizonSeconds:config.horizon},
      static:{stations:ns, doors:doorIDs.length, segments:data.leds.length, exits:E},
      present:{...obs, sensors:frame.sensors.map((r,i)=>({id:stations[i].id, stamp:r?.stamp,
               values:r?.v ?? null})), doors:Object.fromEntries(doorIDs.map(id=>[id,doorStatus(id,frame.q)[2]]))},
      potential:{method:'ceiling-smoke-peak', candidate:located ? obs.peak : null,
                 trends:frame.sensors.map((r,i)=>({id:stations[i].id, values:r?.trend ?? null}))},
      projected:{phase, ack, exitWait:frame.wait, segments:commands.map((row,i)=>({
        id:data.leds[i].id, topic:topic+'led/'+data.leds[i].id,
        proposed:frame.final[i], sent:sent ? frame.final[i] : null, simulatedOutput:row
      }))}, log:[...log]
    };
  }

  return {step, change, config, log, snapshot, record};
}
