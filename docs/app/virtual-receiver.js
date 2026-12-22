// Synthetic transport contract. These timing limits are test fixtures, not hardware specifications.
import { CaptureHealth } from "../try/health.js";

const BLOCK = 100, HISTORY = 64, INTERVAL = 100;
const good = new Int16Array(BLOCK).fill(1), zero = new Int16Array(BLOCK);
const clipped = good.slice(), invalid = good.slice();
clipped[0] = 2047;
invalid[0] = -2049;

export class VirtualReceiver {
  session = 0;
  online = false;
  state = "Offline";
  health = new CaptureHealth();
  history = new Float64Array(HISTORY);
  accepted = 0;

  reset(online) {
    this.online = online;
    if (online) this.session++;
    this.next = 0;
    this.clock = 0;
    this.last = null;
    this.history.fill(0);
    this.accepted = 0;
    this.health = new CaptureHealth();
    return this.fault(online ? "Starting" : "Offline");
  }

  fault(state) {
    this.streak = 0;
    this.last = null;
    return this.state = state;
  }

  tick(now) {
    if (!this.online) return this.state;
    if (!Number.isFinite(now) || now < this.clock) return this.fault("Clock fault");
    this.clock = now;
    if (this.last !== null && now - this.last >= 500) return this.fault("Stale");
    return this.state;
  }

  push({ session, seq, captured, now, i, q }) {
    if (!this.online) return this.fault("Offline");
    if (session !== this.session) return this.fault("Old session");
    if (!Number.isSafeInteger(seq) || seq < this.next) return this.fault("Out of order");
    const skipped = seq !== this.next;
    this.next = seq + 1;
    if (skipped) return this.fault("Missing block");
    if (!Number.isFinite(now) || !Number.isFinite(captured) || now < 0 || captured < 0 ||
        now < this.clock || Math.abs(now - captured) > 50)
      return this.fault("Clock fault");
    this.tick(now);
    if (!(i instanceof Int16Array) || !(q instanceof Int16Array) || i.length !== BLOCK || q.length !== BLOCK)
      return this.fault("Bad length");
    for (let k = 0; k < BLOCK; k++)
      if (i[k] < -2048 || i[k] > 2047 || q[k] < -2048 || q[k] > 2047) return this.fault("Bad value");
    const gaps = this.health.gaps, rails = this.health.overload;
    this.health.push(i,q);
    if (this.health.gaps > gaps) return this.fault("Blank");
    if (this.health.overload > rails) return this.fault("Overload");
    this.last = now;
    this.history[this.accepted++ % HISTORY] = now;
    this.streak = Math.min(2,this.streak+1);
    return this.state = this.streak === 2 ? "Ready" : "Checking";
  }
}

// Agreement describes the supplied reports only. It cannot identify an aircraft.
export function reviewReports(a,b) {
  if ([a,b].some(r => !r || !Number.isFinite(r.age) || r.age < 0 || r.age >= 500 ||
      !["seen","not seen"].includes(r.value))) return "Incomplete";
  return a.value === b.value ? "Consistent" : "Conflicting";
}

export async function runAcceptance(checkpoint = () => {}, blocks = 360000) {
  if (!Number.isInteger(blocks) || blocks < HISTORY || blocks > 360000) throw Error("Invalid soak length");
  const cases = [];
  function record(id, name, expected, observed, receiver) {
    const passed = expected.length === observed.length && expected.every((x,i)=>x===observed[i]);
    cases.push({id,name,expected,observed,passed,capture:receiver ? {...receiver.health} : undefined});
  }
  const frame = (seq, extra={}) => ({session:1,seq,i:good,q:zero,now:seq*INTERVAL,captured:seq*INTERVAL,...extra});
  const boot = ["Starting","Checking","Ready"];
  function trial(id,name,expected,steps) {
    const r = new VirtualReceiver();
    const observed = [r.reset(true),r.push(frame(0)),r.push(frame(1)),...steps(r)];
    record(id,name,[...boot,...expected],observed,r);
  }
  trial("start","Startup",[],()=>[]);
  trial("disconnect","Cable disconnected",["Offline","Offline","Starting","Checking","Ready"],
    r=>[r.reset(false),r.push(frame(2)),r.reset(true),r.push(frame(0,{session:2})),r.push(frame(1,{session:2}))]);
  trial("power","Power interrupted",["Offline","Starting","Old session","Checking","Ready"],
    r=>[r.reset(false),r.reset(true),r.push(frame(2)),r.push(frame(0,{session:2})),r.push(frame(1,{session:2}))]);
  trial("timeout","No fresh data",["Ready","Stale","Clock fault","Clock fault"],
    r=>[r.tick(599),r.tick(600),r.push(frame(2)),r.tick(NaN)]);
  trial("order","Duplicate block",["Out of order"],r=>[r.push(frame(1))]);
  trial("lost","Skipped block",["Missing block","Checking","Ready"],
    r=>[r.push(frame(3)),r.push(frame(4)),r.push(frame(5))]);
  trial("size","Missing or truncated channels",["Bad length","Bad length","Bad length","Checking","Ready"],
    r=>[r.push(frame(2,{q:zero.subarray(1)})),r.push(frame(3,{i:undefined})),
        r.push(frame(4,{q:undefined})),r.push(frame(5)),r.push(frame(6))]);
  for(const [id,name,extra,status] of [
    ["gap","Blank samples",{i:zero},"Blank"],
    ["overload","Converter at limit",{i:clipped},"Overload"],

    ["range","Out-of-range sample",{i:invalid},"Bad value"],
    ["clock","Clock skew",{captured:251},"Clock fault"],
    ["delay","Delayed block",{captured:149},"Clock fault"]
  ]) trial(id,name,[status],r=>[r.push(frame(2,extra))]);
  const a={age:10,value:"seen"};
  record("reports","Independent reports",["Consistent","Conflicting","Incomplete","Incomplete"],
    [a,{age:20,value:"not seen"},{age:500,value:"seen"},null].map(b=>reviewReports(a,b)));

  const r = new VirtualReceiver();
  r.reset(true);
  let unexpected = 0;
  for(let n=0;n<blocks;n++) {
    if (n % 16384 === 0) await checkpoint(n,blocks);
    if (r.push(frame(n)) !== (n ? "Ready" : "Checking")) unexpected++;
  }
  await checkpoint(blocks,blocks);
  const retained = Math.min(r.history.length,r.accepted);
  const ordered = r.history.every((_,j)=>r.history[(blocks+j)%HISTORY]===(blocks-HISTORY+j)*INTERVAL);
  record("soak","Continuous input",[blocks,0,HISTORY,true],[r.accepted,unexpected,retained,ordered],r);
  return {simulation:true, version:1, passed:cases.every(c=>c.passed), cases,
    soak:{blocks, simulatedSeconds:blocks*INTERVAL/1000, retained, historyBytes:r.history.byteLength}};
}
