"""Package the locally voiced novel as chapters, MP3, captions, MP4 and a review player."""
from pathlib import Path
import argparse
import html
import json
import re
import shutil
import subprocess
import sys

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from synthesize_audiobook import ROOT, OUT, manuscript

RATE = 24000


def run(args):
    return subprocess.run([str(x) for x in args], check=True, capture_output=True, encoding='utf-8', errors='replace')


def stamp(t, ass=False):
    units = round(t * (100 if ass else 1000))
    div = 100 if ass else 1000
    h, units = divmod(units, 3600 * div)
    m, units = divmod(units, 60 * div)
    s, f = divmod(units, div)
    return f'{h}:{m:02}:{s:02}.{f:02}' if ass else f'{h:02}:{m:02}:{s:02},{f:03}'


def caption_chunks(text):
    parts = re.findall(r'[^。！？；]+[。！？；]?|[。！？；]', text)
    chunks = []
    for part in parts:
        while len(part) > 40:
            boundaries = [i + 1 for i, c in enumerate(part[:40]) if c in '，、：']
            cut = boundaries[-1] if boundaries and boundaries[-1] > 12 else 36
            chunks.append(part[:cut])
            part = part[cut:]
        if part:
            chunks.append(part)
    return chunks


def assemble(preview=False):
    rows = manuscript()
    if preview:
        prefix = []
        for row in rows:
            if not (OUT / 'segments' / f"{row['id']}.wav").exists():
                break
            prefix.append(row)
        rows = prefix
        if not rows:
            raise RuntimeError('No audio available for the opening sample yet.')
    missing = [r['id'] for r in rows if not (OUT / 'segments' / f"{r['id']}.wav").exists()]
    if missing:
        raise RuntimeError(f'Missing {len(missing)} segments: {missing[:10]}')
    package_dir = OUT / 'opening-sample' if preview else OUT
    package_dir.mkdir(exist_ok=True)
    site = package_dir / 'site'
    site.mkdir(exist_ok=True)
    prepared = OUT / 'normalized'
    prepared.mkdir(exist_ok=True)
    all_audio = []
    timeline = []
    chapters = []
    seconds = 0.
    for row in rows:
        src = OUT / 'segments' / f"{row['id']}.wav"
        target = prepared / src.name
        if not target.exists() or target.stat().st_mtime < src.stat().st_mtime:
            run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-af', 'loudnorm=I=-18:TP=-2:LRA=9',
                 '-ar', str(RATE), '-ac', '1', target])
        wave, sr = sf.read(target, dtype='float32')
        assert sr == RATE and np.isfinite(wave).all()
        # Retain 180 ms before and 220 ms after the detectable speech, preserving consonants.
        active = np.flatnonzero(np.abs(wave) > max(.002, float(np.abs(wave).max()) * .012))
        if active.size:
            wave = wave[max(0, active[0] - int(.18 * RATE)):min(len(wave), active[-1] + int(.22 * RATE))]
        if not chapters or chapters[-1]['number'] != row['chapter']:
            if chapters:
                chapters[-1]['end'] = seconds
            gap = np.zeros(round(1.2 * RATE), dtype='float32')
            all_audio.append(gap)
            seconds += len(gap) / RATE
            chapters.append(dict(number=row['chapter'], title=row['chapter_title'], start=round(seconds, 4)))
        start = seconds
        all_audio.append(wave)
        seconds += len(wave) / RATE
        timeline.append(dict(row, start=round(start, 4), end=round(seconds, 4)))
        pause = .43 if row['speaker'] == '叙述' else .32
        if row['text'].endswith('？'):
            pause += .22
        gap = np.zeros(round(pause * RATE), dtype='float32')
        all_audio.append(gap)
        seconds += len(gap) / RATE
    chapters[-1]['end'] = seconds
    complete = np.concatenate(all_audio)
    # The complete edition ends with shutdown. A partial sample has a plain fade.
    end = round(timeline[-1]['end'] * RATE)
    complete = complete[:end]
    n = int(.13 * RATE)
    rng = np.random.default_rng(20261023)
    t = np.arange(n) / RATE
    click = (.06 * np.sin(2*np.pi*150*t) + .018*rng.standard_normal(n)) * np.exp(-t*38)
    if preview:
        fade=min(int(.1*RATE),len(complete))
        complete[-fade:]*=np.linspace(1,0,fade)
        complete=np.concatenate([complete,np.zeros(int(.5*RATE),dtype='float32')])
    else:
        complete = np.concatenate([complete, click.astype('float32'), np.zeros(int(1.6*RATE), dtype='float32')])
    chapters[-1]['end'] = len(complete) / RATE
    sf.write(package_dir / 'beyond-the-wall-audiobook-v1.wav', complete, RATE, subtype='PCM_16')
    run(['ffmpeg', '-v', 'error', '-y', '-i', package_dir / 'beyond-the-wall-audiobook-v1.wav',
         '-codec:a', 'libmp3lame', '-b:a', '80k', '-metadata', 'title=墙外有人·完整有声小说审稿版',
         package_dir / 'full.mp3'])
    # Keep the full-quality MP3 locally; the remote review uses a compact speech stream.
    run(['ffmpeg', '-v', 'error', '-y', '-i', package_dir / 'beyond-the-wall-audiobook-v1.wav',
         '-codec:a', 'libopus', '-b:a', '20k', '-application', 'voip', '-ac', '1', site / 'audio.webm'])
    chapter_dir = package_dir / 'chapters'
    chapter_dir.mkdir(exist_ok=True)
    for ch in chapters:
        path = chapter_dir / f"chapter-{ch['number']:02}.mp3"
        run(['ffmpeg', '-v', 'error', '-y', '-ss', str(ch['start']), '-i', package_dir / 'beyond-the-wall-audiobook-v1.wav',
             '-t', str(ch['end']-ch['start']), '-codec:a', 'libmp3lame', '-b:a', '80k', path])
    subtitles = []
    for row in timeline:
        chunks = caption_chunks(row['text'])
        total = sum(len(c) for c in chunks)
        at = row['start']
        for i, text in enumerate(chunks):
            end = row['end'] if i == len(chunks)-1 else at + (row['end']-row['start']) * len(text)/total
            subtitles.append(dict(start=at, end=end, speaker='岁己·叙述' if row['speaker']=='叙述' else row['speaker'], text=text))
            at = end
    srt = ''.join(f"{i}\n{stamp(s['start'])} --> {stamp(s['end'])}\n{s['speaker']}：{s['text']}\n\n" for i,s in enumerate(subtitles,1))
    (site / 'subtitles.srt').write_text(srt, encoding='utf-8')
    data = dict(title='墙外有人', edition='开场试音' if preview else '有声小说审稿版', partial=preview,
                audio_file='audio.webm', seconds=len(complete)/RATE,
                chapters=chapters, segments=timeline, captions=subtitles,
                engine='CosyVoice 3 · 本地离线', added_cloud_credits=0,
                caption_timing='Real segment durations; sentence subdivisions use proportional timing.',
                human_listening_review=False)
    (package_dir / 'timeline.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    (site / 'timeline.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    (site / 'novel.txt').write_text((ROOT / 'projects/beyond-the-wall/audiobook-v1.txt').read_text(encoding='utf-8'),encoding='utf-8')
    make_player(data, site)
    make_ass(data, package_dir / 'audiobook.ass')
    print(json.dumps(dict(seconds=data['seconds'], chapters=len(chapters), segments=len(rows), site=str(site)),ensure_ascii=False),flush=True)


def make_ass(data, path):
    head = '''[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Title,Microsoft YaHei,52,&H00F1ECE3,&H000000FF,&H00161210,&H00000000,0,0,0,0,100,100,4,0,1,0,0,8,80,80,135,1
Style: Chapter,Microsoft YaHei,27,&H0098AFC4,&H000000FF,&H00161210,&H00000000,0,0,0,0,100,100,1,0,1,0,0,8,80,80,225,1
Style: Speech,Microsoft YaHei,34,&H00F1ECE3,&H000000FF,&H00161210,&H00000000,0,0,0,0,100,100,0,0,1,1,0,5,115,115,0,1
Style: Label,Microsoft YaHei,23,&H0098AFC4,&H000000FF,&H00161210,&H00000000,0,0,0,0,100,100,1,0,1,0,0,8,80,80,302,1
Style: Note,Microsoft YaHei,20,&H007A7A7A,&H000000FF,&H00161210,&H00000000,0,0,0,0,100,100,0,0,1,0,0,2,80,80,90,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    total = data['seconds']
    lines = [head, f'Dialogue: 0,0:00:00.00,{stamp(total,True)},Title,,0,0,0,,墙外有人\n',
             f'Dialogue: 0,0:00:00.00,{stamp(total,True)},Note,,0,0,0,,有声小说审稿版 · 本地配音\n']
    for ch in data['chapters']:
        lines.append(f"Dialogue: 0,{stamp(ch['start'],True)},{stamp(ch['end'],True)},Chapter,,0,0,0,,{ch['number']:02}  {ch['title']}\n")
    for sub in data['captions']:
        text = sub['text'].replace('{','').replace('}','')
        lines.append(f"Dialogue: 1,{stamp(sub['start'],True)},{stamp(sub['end'],True)},Speech,,0,0,0,,{text}\n")
        lines.append(f"Dialogue: 1,{stamp(sub['start'],True)},{stamp(sub['end'],True)},Label,,0,0,0,,{sub['speaker']}\n")
    path.write_text(''.join(lines),encoding='utf-8-sig')


def make_player(data, site):
    chapter_buttons = ''.join(f'<button class="chapter" data-time="{c["start"]}"><span>{c["number"]:02}</span>{html.escape(c["title"])}</button>' for c in data['chapters'])
    transcript = ''
    for c in data['chapters']:
        transcript += f'<h3>{c["number"]:02}　{html.escape(c["title"])}</h3>'
        for s in data['segments']:
            if s['chapter'] == c['number']:
                role = '岁己·叙述' if s['speaker']=='叙述' else s['speaker']
                transcript += f'<p id="s{s["id"]}" data-time="{s["start"]}"><b>{html.escape(role)}</b>{html.escape(s["text"])}</p>'
    minutes = int(data['seconds']//60)
    payload = json.dumps(data,ensure_ascii=False).replace('</','<\\/')
    template = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>墙外有人｜有声小说审稿版</title>
<style>*{box-sizing:border-box}body{margin:0;background:#11151b;color:#eee9df;font-family:system-ui,"Microsoft YaHei",sans-serif;line-height:1.8}main{max-width:940px;margin:auto;padding:52px 24px 90px}.eyebrow{color:#bca07b;letter-spacing:.18em;font-size:12px}h1{font-weight:500;font-size:48px;letter-spacing:.12em;margin:12px 0}header p{color:#a6afb8}.player{position:sticky;top:0;padding:24px 0;background:#11151bf5;border-bottom:1px solid #343b45;z-index:2}audio{width:100%;height:44px}#current{min-height:116px;padding:18px 0 2px;white-space:pre-line;font-size:20px}#who{font-size:13px;color:#bca07b}.controls{display:flex;gap:10px;align-items:center;flex-wrap:wrap}button,select,.download{background:#202731;color:inherit;border:1px solid #414953;border-radius:5px;padding:8px 12px;font:inherit;font-size:14px;cursor:pointer}.download{text-decoration:none}button:hover,.chapter.active{border-color:#bca07b;background:#2b3038}nav{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:28px 0}.chapter{text-align:left}.chapter span{color:#bca07b;margin-right:12px;font-variant-numeric:tabular-nums}details{border-top:1px solid #343b45;margin-top:32px;padding-top:20px}summary{cursor:pointer;color:#bca07b}h3{font-weight:500;margin-top:38px}#transcript p{color:#b8bfc6;margin:10px 0;padding:8px 12px;border-left:2px solid transparent;cursor:pointer}#transcript p.active{background:#202731;border-color:#bca07b;color:#fff}#transcript b{display:block;font-size:12px;color:#bca07b;font-weight:400}.note{font-size:13px;color:#909aa6}footer{margin-top:40px;color:#909aa6;font-size:13px}@media(max-width:580px){main{padding:28px 18px 60px}h1{font-size:38px}#current{font-size:18px;min-height:136px}nav{grid-template-columns:1fr}.player{padding-top:14px}}@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto}}</style>
<main><header><div class="eyebrow">完整故事 · 十章 · 约__MINUTES__分钟</div><h1>墙外有人</h1><p>有声小说审稿版<br>她们完成任务，拿到旗。交货以后，没有人回来。</p></header>
<section class="player" aria-label="有声小说播放器"><audio id="audio" controls preload="metadata" src="full.mp3"></audio><div id="who">从第一章开始，或选择下方章节</div><div id="current" aria-live="off">按下播放，听她们醒来的那一刻。</div><div class="controls"><button id="back">后退15秒</button><button id="forward">前进15秒</button><label>倍速 <select id="speed" aria-label="播放倍速"><option value="0.75">0.75×</option><option value="0.85">0.85×</option><option value="1" selected>1×</option><option value="1.15">1.15×</option><option value="1.25">1.25×</option><option value="1.3">1.3×</option><option value="1.5">1.5×</option><option value="1.75">1.75×</option><option value="2">2×</option><option value="2.5">2.5×</option><option value="3">3×</option></select></label><button data-rate="1.5" aria-pressed="false">1.5×</button><button data-rate="2" aria-pressed="false">2×</button><button data-rate="3" aria-pressed="false">3×</button><a class="download" href="full.mp3" download>下载完整音频</a></div><div id="status" class="note">可点击文字跳转。播放进度会保存在本机浏览器。</div></section>
<nav aria-label="章节">__CHAPTERS__</nav><details><summary>展开全文，边听边看</summary><div id="transcript">__TRANSCRIPT__</div></details>
<details><summary>关于这一版</summary><p class="note">依据第四稿改编，使用岁己第一人称串联完整故事。本地 CosyVoice 3 配音，未调用付费生成服务。角色声线为审稿试配，尚未逐句人工听审；部分新增参考素材仅经过自动转写检查。句段起止对应实际音频，句内文字按长度估时。这一版用于判断故事、节奏与线索是否成立。</p><a class="download" href="novel.txt" download>下载小说稿</a> <a class="download" href="subtitles.srt" download>下载字幕</a></details><footer>原型角色出演的虚构故事 · 2026年10月23日</footer></main>
<script>const data=__DATA__;const audio=document.getElementById('audio');let last='',saved=0;const key='beyond-wall-audiobook-v1';try{saved=Number(localStorage.getItem(key)||0)}catch{}audio.addEventListener('loadedmetadata',()=>{if(saved>0&&saved<audio.duration-3){audio.currentTime=saved;document.getElementById('status').textContent='已恢复上次收听位置。可点击第一章重新开始。'}});function seek(t){last='';audio.currentTime=Math.max(0,Math.min(t,audio.duration||data.seconds));audio.play().catch(()=>{document.getElementById('status').textContent='请点击播放器中的播放按钮。'});}document.querySelectorAll('[data-time]').forEach(el=>el.addEventListener('click',()=>seek(Number(el.dataset.time))));document.getElementById('back').onclick=()=>{audio.currentTime=Math.max(0,audio.currentTime-15)};document.getElementById('forward').onclick=()=>{audio.currentTime=Math.min(audio.duration||data.seconds,audio.currentTime+15)};const speed=document.getElementById('speed');
const speedKey=key+'-speed';
const speedValues=Array.from(speed.options,o=>Number(o.value));
audio.preservesPitch=true;
function syncSpeed(){
 const rate=audio.playbackRate;
 speed.value=String(rate);
 document.querySelectorAll('[data-rate]').forEach(button=>{
  const active=Number(button.dataset.rate)===rate;
  button.setAttribute('aria-pressed',String(active));
  button.style.borderColor=active?'#bca07b':'';
 });
 try{localStorage.setItem(speedKey,String(rate))}catch{}
}
function setSpeed(value){
 const rate=Number(value);
 if(!speedValues.includes(rate))return;
 audio.defaultPlaybackRate=rate;
 audio.playbackRate=rate;
 syncSpeed();
}
let savedSpeed=1;
try{const value=Number(localStorage.getItem(speedKey));if(speedValues.includes(value))savedSpeed=value}catch{}
setSpeed(savedSpeed);
speed.onchange=e=>setSpeed(e.target.value);
document.querySelectorAll('[data-rate]').forEach(button=>button.addEventListener('click',()=>setSpeed(button.dataset.rate)));
audio.addEventListener('ratechange',syncSpeed);
audio.addEventListener('timeupdate',()=>{const t=audio.currentTime;try{localStorage.setItem(key,String(t))}catch{}const s=data.segments.find(s=>s.start<=t&&s.end>=t);const c=data.chapters.find(c=>c.start<=t&&c.end>=t);document.querySelectorAll('.chapter').forEach((el,i)=>el.classList.toggle('active',!!c&&i===c.number-1));if(s&&s.id!==last){last=s.id;document.getElementById('who').textContent=s.speaker==='叙述'?'岁己 · 叙述':s.speaker;document.getElementById('current').textContent=s.text;document.querySelectorAll('#transcript p').forEach(p=>p.classList.toggle('active',p.id==='s'+s.id));}});audio.addEventListener('seeking',()=>{last='';});audio.addEventListener('ended',()=>{last='';document.getElementById('who').textContent='';document.getElementById('current').textContent='记录已封存。';try{localStorage.removeItem(key)}catch{}});audio.addEventListener('error',()=>document.getElementById('status').textContent='音频加载失败，请刷新页面，或使用下载完整音频。');</script></html>'''
    template = template.replace('__MINUTES__',str(minutes)).replace('__CHAPTERS__',chapter_buttons).replace('__TRANSCRIPT__',transcript).replace('__DATA__',payload)
    template=template.replace('full.mp3',data.get('audio_file','full.mp3'))
    if data.get('partial'):
        template=template.replace('完整故事 · 十章', '开场试听 · 完整版合成中').replace('有声小说审稿版<br>', '开场试音<br>')
        template=template.replace('下载完整音频', '下载开场音频').replace("textContent='记录已封存。'", "textContent='开场试听结束。完整版仍在合成。'")
    (site / 'index.html').write_text(template,encoding='utf-8')
    (site / 'vercel.json').write_text(json.dumps(dict(headers=[dict(source='/(.*)',headers=[dict(key='X-Robots-Tag',value='noindex, nofollow')])])),encoding='utf-8')


def render():
    run(['ffmpeg','-hide_banner','-y','-f','lavfi','-i','color=c=0x11151b:s=1280x720:r=8',
         '-i','beyond-the-wall-audiobook-v1.wav','-vf','ass=audiobook.ass','-c:v','libx264','-preset','veryfast',
         '-crf','26','-pix_fmt','yuv420p','-c:a','aac','-b:a','96k','-shortest','-movflags','+faststart',
         'beyond-the-wall-audiobook-v1.mp4'])


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--render',action='store_true')
    p.add_argument('--preview',action='store_true')
    args=p.parse_args()
    if args.render:
        import os
        os.chdir(OUT)
        render()
    else:
        assemble(preview=args.preview)
