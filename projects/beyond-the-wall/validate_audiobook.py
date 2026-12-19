"""Offline content checks, separate from human judgments of acting and voice likeness."""
from pathlib import Path
import argparse
import difflib
import hashlib
import json
import re
import sys
import time

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from synthesize_audiobook import OUT, manuscript


def normalized(text):
    return re.sub(r'[^a-z0-9\u4e00-\u9fff]', '', text.lower())


def distance(a, b):
    prev = list(range(len(b)+1))
    for i, x in enumerate(a, 1):
        now = [i]
        for j, y in enumerate(b, 1):
            now.append(min(now[-1]+1, prev[j]+1, prev[j-1]+(x != y)))
        prev = now
    return prev[-1]


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--watch', action='store_true')
    args=p.parse_args()
    from faster_whisper import WhisperModel
    model=WhisperModel('deepdml/faster-whisper-large-v3-turbo-ct2', device='cpu', compute_type='int8',
                       cpu_threads=4, local_files_only=True)
    expected = manuscript()
    directory = OUT / 'checks'
    directory.mkdir(exist_ok=True)
    while True:
        processed=0
        for row in expected:
            source=OUT/'segments'/f"{row['id']}.wav"
            if not source.exists() or not source.with_suffix('.json').exists():
                continue
            digest=hashlib.sha256(source.read_bytes()).hexdigest()
            dest=directory/f"{row['id']}.json"
            if dest.exists() and json.loads(dest.read_text(encoding='utf-8')).get('sha256')==digest:
                processed += 1
                continue
            wave, sr=sf.read(source,dtype='float32')
            segs,_=model.transcribe(str(source),language='zh',beam_size=5,vad_filter=False,
                                    condition_on_previous_text=False,word_timestamps=True)
            segments=[dict(start=s.start,end=s.end,text=s.text,
                           words=[dict(start=w.start,end=w.end,word=w.word) for w in (s.words or [])]) for s in segs]
            observed=''.join(s['text'] for s in segments)
            a,b=normalized(row['text']),normalized(observed)
            cer=distance(a,b)/max(1,len(a))
            coverage=sum(block.size for block in difflib.SequenceMatcher(None,a,b,autojunk=False).get_matching_blocks())/max(1,len(a))
            result=dict(id=row['id'],expected=row['text'],observed=observed,cer=round(cer,4),coverage=round(coverage,4),
                        seconds=len(wave)/sr,peak=float(np.abs(wave).max()),rms=float(np.sqrt(np.mean(wave**2))),
                        finite=bool(np.isfinite(wave).all()),sha256=digest,segments=segments,
                        needs_review=bool(cer>.22 or coverage<.8),human_listening_review=False)
            dest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({k:result[k] for k in ['id','cer','coverage','needs_review','observed']},ensure_ascii=False),flush=True)
            processed += 1
        checks=[json.loads(p.read_text(encoding='utf-8')) for p in directory.glob('*.json')]
        summary=dict(expected=len(expected),checked=processed,flagged=[c['id'] for c in checks if c['needs_review']],
                     all_finite=all(c['finite'] for c in checks),human_listening_review=False,
                     explanation='ASR checks omissions and repetitions. It does not establish naturalness or resemblance.')
        (OUT/'validation.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        if not args.watch or processed == len(expected):
            print(json.dumps(summary,ensure_ascii=False),flush=True)
            return
        time.sleep(10)


if __name__=='__main__':
    main()
