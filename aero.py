"""Seven-channel AeroHand telemetry. Demo and report use the standard library."""
import argparse
import csv
import json
import math
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import fmean

IDS = range(7)
HEADER = ["source", "frame", "utc_start", "current_s", "temperature_s", "id",
          "current_mA", "current_state", "temperature_C", "temperature_state"]
STATES = {"ok", "missing", "no_frame", "invalid"}


def decode(raw):
    """Keep transport failure separate from a missing servo and a valid zero."""
    if raw is None:
        return [(None, "no_frame")] * 7
    if not isinstance(raw, (list, tuple)) or len(raw) != 7:
        return [(None, "invalid")] * 7
    out = []
    for value in raw:
        if value is None:
            out.append((None, "missing"))
        elif type(value) in (int, float) and abs(value) <= sys.float_info.max:
            out.append((value, "ok"))
        else:
            out.append((None, "invalid"))
    return out


def write_frame(writer, source, index, stamp, ti, tt, currents, temperatures):
    ci, ct = decode(currents), decode(temperatures)
    for k in IDS:
        writer.writerow([source, index, stamp, round(ti, 6), round(tt, 6), k,
                         *ci[k], *ct[k]])


def simulate(path, variant):
    rng = random.Random(105 + variant)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        for i in range(601):
            t = i / 5
            current, temp = [], []
            for k in IDS:
                phase = (t + 0.16 * k) % 10
                load = max(0, min(1, phase, 5 - phase))
                scale = (1.0 if k == 0 else 0.56 + k / 30) * (1 - 0.17 * variant)
                signal = 52 + scale * (325 * load + 140 * math.exp(-((phase-1)/0.35)**2))
                current.append(round(signal + rng.gauss(0, 9), 1))
                rise = 29 * scale * (1 - math.exp(-t / 61))
                temp.append(round(26 + rise + 0.3 * math.sin(t/4) + rng.gauss(0, .08), 1))
            if 180 <= i < 205:
                current[0] = temp[0] = None
            if 400 <= i < 410 and variant == 1:
                temp = None
            if i == 10:
                current[6] = 0
            write_frame(writer, "simulated", i, "", t, t + .008, current, temp)


def record(hand, file, count, hz, clock=time.monotonic, sleep=time.sleep):
    writer = csv.writer(file)
    writer.writerow(HEADER)
    start = clock()
    for i in range(count):
        tick = clock()
        stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        currents = hand.get_actuator_currents()
        ti = clock() - start
        temps = hand.get_actuator_temperatures()
        tt = clock() - start
        write_frame(writer, "sdk", i, stamp, ti, tt, currents, temps)
        file.flush()
        if i % max(1, int(hz)) == 0 or i == count - 1:
            def display(raw):
                return " ".join("-" if v is None else f"{v:g}" for v, _ in decode(raw))
            print(f"{tt:7.3f}s  mA [{display(currents)}]  C [{display(temps)}]")
        if i < count - 1:
            sleep(max(0, tick + 1 / hz - clock()))


def capture(path, port, count, hz, factory=None):
    if path.exists():
        raise FileExistsError(f"已有同名文件，请换一个文件名 {path}")
    if factory is None:
        from aero_open_sdk.aero_hand import AeroHand
        factory = AeroHand
    hand = factory(port=port)
    try:
        with path.open("x", newline="", encoding="utf-8") as file:
            record(hand, file, count, hz)
    finally:
        hand.close()


def numeric(value):
    n = float(value)
    if not math.isfinite(n):
        raise ValueError("数值非有限")
    return n


def reading(value, state):
    if state not in STATES or (state == "ok") != bool(value):
        raise ValueError("读数与有效状态不一致")
    return numeric(value) if value else None


def load(path):
    frames = []
    source = None
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        if next(reader, None) != HEADER:
            raise ValueError(f"{path} 不是工具生成的 CSV")
        rows = 0
        for row in reader:
            try:
                src, idx, stamp, ti, tt, channel, value, si, temp, st = row
                if src not in ("simulated", "sdk") or src != (source or src):
                    raise ValueError("数据来源不一致")
                source = src
                if int(idx) != rows // 7 or int(channel) != rows % 7:
                    raise ValueError("帧或 ID 顺序异常，需要完整的 0–6 通道")
                a, b = numeric(ti), numeric(tt)
                if a < 0 or b < a:
                    raise ValueError("时间戳异常")
                if rows % 7 == 0:
                    if frames and a < frames[-1][1]:
                        raise ValueError("时间倒退")
                    frames.append([a, b, [], [], [], []])
                    first_stamp = stamp
                frame = frames[-1]
                if frame[:2] != [a, b] or stamp != first_stamp:
                    raise ValueError("同一帧时间戳不一致")
                frame[2].append(reading(value, si))
                frame[3].append(reading(temp, st))
                frame[4].append(si)
                frame[5].append(st)
                if rows % 7 == 6:
                    for states in frame[4:]:
                        if "no_frame" in states and states.count("no_frame") != 7:
                            raise ValueError("同一次查询的 no_frame 必须覆盖七路")
                rows += 1
            except (ValueError, TypeError) as e:
                raise ValueError(f"{path} 第 {reader.line_num} 行异常，{e}") from e
        if not rows or rows % 7:
            raise ValueError(f"{path} 无数据或末帧不完整")
    return {"source": source, "frames": frames}


def summarize(run, channel):
    frames = run["frames"]
    amps = [abs(row[2][channel]) for row in frames if row[2][channel] is not None]
    temps = [row[3][channel] for row in frames if row[3][channel] is not None]
    return {
        "source": run["source"], "id": channel, "frames": len(frames),
        "current_valid": len(amps), "temperature_valid": len(temps),
        "peak_abs_mA": max(amps, default=None),
        "mean_abs_mA": round(fmean(amps), 3) if amps else None,
        "peak_C": max(temps, default=None),
        "last_minus_first_C": round(temps[-1] - temps[0], 3) if len(temps) > 1 else None,
    }


REPLAY_TEMPLATE = r'''<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AeroHand · 舵机回放</title>
<style>
*{box-sizing:border-box}
body{margin:auto;padding:24px clamp(14px,4vw,56px) 35px;max-width:1350px;background:#f5f6f6;color:#162c35;font:14px/1.55 system-ui,"Microsoft Yahei",sans-serif;font-variant-numeric:tabular-nums}
header,.controls,.legend,nav,footer,.heading{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
header{justify-content:space-between;border-bottom:1px solid #d4dcdc;padding-bottom:15px}
h1{font-size:23px;margin:0;letter-spacing:-.5px}h1 b{font-size:16px;font-weight:500;margin-left:13px}
#source{color:#804712;background:#f8ebd2;padding:4px 10px;border-radius:4px;font-weight:600}
nav{gap:6px}button,select{background:white;border:1px solid #ccd5d7;font:inherit;color:inherit;border-radius:5px;padding:6px 13px;cursor:pointer}
button:hover,select:hover{border-color:#385765}button[aria-pressed=true],#play{background:#193b48;color:white;border-color:#193b48}
.controls{justify-content:space-between;margin:20px 0 15px}
.legend{color:#596972;font-size:13px}.legend b{padding-left:10px;border-left:4px solid var(--color)}
section{background:white;border:1px solid #dce3e6;border-radius:8px;overflow:hidden;margin-bottom:16px}
.heading{justify-content:space-between;font-size:15px;margin:14px 20px 2px;font-weight:600}
.values{font-size:14px;display:flex;gap:17px;flex-wrap:wrap}
canvas{display:block;width:100%;height:175px;cursor:crosshair;touch-action:pan-y}
figure{margin:0;padding-bottom:3px}figure+figure{border-top:1px solid #e8eeef}
footer{border-top:1px solid #e0e7ea;padding:12px 18px;gap:12px;background:#f9fbfb}
#play{min-width:76px}input{flex:1;min-width:100px;accent-color:#193b48}
.table{overflow:auto}table{border-collapse:collapse;width:100%;text-align:right;white-space:nowrap}
th,td{padding:10px 15px;border-bottom:1px solid #e6ebed}th{font-size:13px;background:#f9fbfb;font-weight:500;color:#506570}
th:first-child,td:first-child{text-align:left}tr:last-child td{border:0}
p{color:#576b74;font-size:13px;margin:8px 0}#note{margin-left:auto}#clock{font-family:monospace;font-size:14px}
@media(max-width:650px){body{padding:12px}h1{font-size:20px}nav{gap:4px}nav button{padding:6px 8px}footer{gap:7px;padding:10px}#clock{width:100%;text-align:center;order:3}.values{gap:9px;font-size:12px}.heading{font-size:13px;margin:10px 12px 0}.legend{gap:9px}canvas{height:150px}.controls{margin:13px 0}}
</style>
<header><h1>AeroHand<b>舵机监测回放</b></h1><span id="source"></span></header>
<div class="controls">
<nav aria-label="选择舵机"></nav>
<div class="legend"></div>
</div>
<section>
<figure><div class="heading">温度 / °C<div class="values"></div></div><canvas aria-label="温度随时间变化"></canvas></figure>
<figure><div class="heading">电流 / mA<div class="values"></div></div><canvas aria-label="电流随时间变化"></canvas></figure>
<footer>
<button id="play">播放</button>
<input id="timeline" aria-label="回放时间" type="range" min="0" step="any" value="0">
<output id="clock"></output>
<select id="speed" aria-label="回放速度"><option value="1">1×</option><option value="2">2×</option><option value="5" selected>5×</option><option value="10">10×</option></select>
</footer>
</section>
<section class="table"><table>
<thead><tr><th>全程统计</th><th>峰值温度 °C</th><th>首末温差 °C</th><th>平均 |电流| mA</th><th>峰值 |电流| mA</th><th>温度有效帧</th><th>电流有效帧</th></tr></thead>
<tbody></tbody>
</table></section>
<p id="info"></p>
<p>按各次采集开始后的秒数对齐。光标显示最近一次已返回的读数，缺失处断线。温差为末个有效值减首个有效值。统计覆盖全程。</p>
<script>
const runs = __RUNS__;
const $ = s => document.querySelector(s);
const colors = ['#006d78','#c25827'];
const states = {missing:'单路缺失',no_frame:'无有效帧',invalid:'格式异常'};
const simulated = runs[0].source==='simulated';
const end = Math.max(...runs.map(r=>r.frames.at(-1)[1]));
const span = end || 1;
const timeline = $('#timeline');
timeline.max=end;
$('#source').textContent=simulated?'模拟数据 · 非实测':'SDK 采集';
$('.legend').innerHTML=runs.map((r,i)=>'<b style="--color:'+colors[i]+'">记录 '+r.label+'　'+r.frames.length+' 帧</b>').join('');
$('#info').textContent=simulated?'内置示例在 36–41 秒模拟 ID 0 单路缺失。模拟记录不能用于评价硬件改动。':'A 和 B 对应输入顺序。请自行核对舵机映射、负载、环境温度和动作节拍。旧固件可能没有单路有效标记。';
let channel=0, t=0, playing=false, last=0, raf;
const charts = [...document.querySelectorAll('canvas')];
const displays = [...document.querySelectorAll('.values')];
const buttons = Array.from({length:7},(_,i)=>{
  const b=document.createElement('button');
  b.textContent='ID '+i;
  b.onclick=()=>select(i);
  $('nav').append(b);
  return b;
});
const fmt = n => n==null?'—':n.toFixed(1);
function select(i){
  channel=i;
  buttons.forEach((b,k)=>b.setAttribute('aria-pressed',k===i));
  $('tbody').innerHTML=runs.map((r,k)=>{
    const s=r.stats[i];
    const vals=[fmt(s.peak_C),fmt(s.last_minus_first_C),fmt(s.mean_abs_mA),fmt(s.peak_abs_mA),
      s.temperature_valid+' / '+s.frames,s.current_valid+' / '+s.frames];
    return '<tr><td style="color:'+colors[k]+'"><b>'+r.label+'　ID '+i+'</b></td><td>'+vals.join('</td><td>')+'</td></tr>';
  }).join('');
  prepare();
}
const left=55, margin=23;
let plots=[];
function prepare(){
  plots=charts.map((canvas,idx)=>{
    const metric=1-idx, w=canvas.clientWidth, h=canvas.clientHeight, scale=window.devicePixelRatio||1;
    const base=document.createElement('canvas');
    canvas.width=base.width=w*scale;
    canvas.height=base.height=h*scale;
    const ctx=base.getContext('2d');
    ctx.scale(scale,scale);
    let lo=Infinity,hi=-Infinity;
    for (const run of runs) for (const row of run.frames) {
      let v=row[2+metric][channel];
      if(v!=null){lo=Math.min(lo,v);hi=Math.max(hi,v)}
    }
    const empty=lo===Infinity;
    if(empty){lo=0;hi=1}
    const pad=Math.max(.5,(hi-lo)*.12);
    lo=Math.floor(lo-pad);
    hi=lo+4*Math.ceil((hi+pad-lo)/4);
    const x=a=>left+a/span*(w-left-margin), y=v=>h-30-(v-lo)/(hi-lo)*(h-44);
    ctx.font='12px system-ui';ctx.fillStyle='#596f7b';ctx.strokeStyle='#e3eaed';ctx.textAlign='right';
    for(let i=0;i<=4;i++){
      const v=lo+(hi-lo)*i/4;
      ctx.beginPath();ctx.moveTo(left,y(v));ctx.lineTo(w-margin,y(v));ctx.stroke();
      ctx.fillText(+v.toFixed(1),left-9,y(v)+4);
    }
    ctx.textAlign='center';
    const ticks=w<620?4:8;
    for(let i=0;i<=ticks;i++){
      let sec=span*i/ticks;
      ctx.fillText(+sec.toFixed(span<1?3:1)+(i===ticks?' s':''),x(sec),h-8);
    }
    if(empty) ctx.fillText('无有效读数',w/2,h/2);
    runs.forEach((r,i)=>{
      ctx.strokeStyle=ctx.fillStyle=colors[i];ctx.lineWidth=1.8;ctx.lineJoin='round';
      ctx.beginPath();let pen=false;
      for(const row of r.frames){
        const v=row[2+metric][channel];
        if(v==null){pen=false;continue}
        if(!pen){ctx.moveTo(x(row[metric]),y(v));ctx.fillRect(x(row[metric])-1,y(v)-1,2,2)}
        else ctx.lineTo(x(row[metric]),y(v));
        pen=true;
      }
      ctx.stroke();
    });
    return {canvas,base,x,y,h,metric,scale};
  });
  draw();
}
function sample(rows,m){
  if(t>rows.at(-1)[1]+1e-7)return null;
  let l=0,h=rows.length;
  while(l<h){
    const mid=(l+h)>>1;
    if(rows[mid][m]<=t) l=mid+1;
    else h=mid;
  }
  return rows[l-1];
}
function draw(){
  timeline.value=t;
  $('#clock').textContent=t.toFixed(2)+' / '+end.toFixed(2)+' s';
  plots.forEach(({canvas,base,x,y,h,metric,scale},idx)=>{
    const ctx=canvas.getContext('2d');
    ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(base,0,0);
    ctx.save();ctx.scale(scale,scale);
    ctx.strokeStyle='#183d4a';ctx.setLineDash([4,3]);ctx.beginPath();
    ctx.moveTo(x(t),10);ctx.lineTo(x(t),h-29);ctx.stroke();
    displays[idx].innerHTML=runs.map((r,i)=>{
      const row=sample(r.frames,metric);
      const v=row?.[2+metric][channel];
      if(v!=null){
        ctx.fillStyle=colors[i];ctx.beginPath();ctx.arc(x(row[metric]),y(v),3.6,0,2*Math.PI);ctx.fill();
      }
      const label=row?(v==null?states[row[4+metric][channel]]:fmt(v)):'—';
      return '<span style="color:'+colors[i]+'">'+r.label+'　'+label+'</span>';
    }).join('');
    ctx.restore();
  });
}
function pause(){
  playing=false;cancelAnimationFrame(raf);$('#play').textContent='播放';
}
function advance(now){
  t=Math.min(end,t+(now-last)/1000*Number($('#speed').value));
  last=now;draw();
  if(t>=end)pause();else raf=requestAnimationFrame(advance);
}
$('#play').onclick=()=>{
  if(playing)return pause();
  if(t>=end)t=0;
  playing=true;last=performance.now();$('#play').textContent='暂停';
  raf=requestAnimationFrame(advance);
};
timeline.oninput=()=>{pause();t=Number(timeline.value);draw()};
for(const canvas of charts)canvas.onclick=e=>{
  pause();t=Math.min(end,Math.max(0,(e.offsetX-left)/(canvas.clientWidth-left-margin)*span));draw();
};
window.addEventListener('resize',prepare);
t=Math.min(end, end/4);
select(0);
</script>
</html>
'''


def report(paths, out):
    if not 1 <= len(paths) <= 2:
        raise ValueError("回放支持一到两份文件")
    runs = [load(path) for path in paths]
    if len({r["source"] for r in runs}) > 1:
        raise ValueError("请分开查看模拟和 SDK 数据")
    for name, run in zip("AB", runs):
        run["label"] = name
        run["stats"] = [summarize(run, k) for k in IDS]
    page = REPLAY_TEMPLATE
    payload = json.dumps(runs, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    out.mkdir(parents=True, exist_ok=True)
    if any((out / name).resolve() in [p.resolve() for p in paths]
           for name in ("summary.csv", "replay.html")):
        raise ValueError("输出与输入路径冲突")
    with (out / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["run", *runs[0]["stats"][0]])
        writer.writeheader()
        for run in runs:
            for stats in run["stats"]:
                writer.writerow({"run": run["label"], **stats})
    page = page.replace("__RUNS__", payload)
    (out / "replay.html").write_text(page, encoding="utf-8")
    print((out / "replay.html").resolve())


def main():
    app = argparse.ArgumentParser(description="AeroHand 七路舵机监测与离线回放")
    commands = app.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="生成两组模拟数据并回放")
    demo.add_argument("--out", type=Path, default=Path("demo"))
    log = commands.add_parser("capture", help="通过上游 SDK 读取串口")
    log.add_argument("--port", required=True)
    log.add_argument("--frames", type=int, default=300)
    log.add_argument("--hz", type=float, default=5)
    log.add_argument("--csv", required=True, type=Path)
    render = commands.add_parser("report", help="回放或对比 CSV")
    render.add_argument("files", nargs="+", type=Path)
    render.add_argument("--out", type=Path, default=Path("report"))
    args = app.parse_args()
    if args.command == "demo":
        args.out.mkdir(parents=True, exist_ok=True)
        paths = [args.out / f"simulated_{name}.csv" for name in "AB"]
        for path in paths:
            if path.exists() and load(path)["source"] != "simulated":
                app.error(f"已有采集数据，请另选演示目录 {path}")
        for i, path in enumerate(paths):
            simulate(path, i)
        report(paths, args.out)
    elif args.command == "capture":
        if args.frames < 1 or not 0 < args.hz <= 20 or not args.port.strip():
            app.error("需指定端口、正整数帧数和 0 至 20 Hz 范围内的正采样率")
        capture(args.csv, args.port, args.frames, args.hz)
    else:
        report(args.files, args.out)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("已停止，已写入的完整帧保留在 CSV 中。")
    except ImportError as e:
        sys.exit(f"检查 aero_open_sdk 及依赖安装，{e}")
    except (ValueError, OSError, RuntimeError, csv.Error) as e:
        sys.exit(str(e))
