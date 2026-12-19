"""Resumable offline CosyVoice audiobook synthesis; never calls a paid provider."""
from pathlib import Path
from functools import partial
import argparse
import hashlib
import json
import os
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/beyond-the-wall-audiobook-v1'
COSY = Path('D:/workspace/fun/CosyVoice3')


def manuscript():
    chapter = None
    rows = []
    for line in (ROOT / 'projects/beyond-the-wall/audiobook-v1.txt').read_text(encoding='utf-8').splitlines():
        if line.startswith('## '):
            number, title = line[3:].split(' ', 1)
            chapter = dict(number=int(number), title=title)
        elif '|' in line and not line.startswith('#'):
            speaker, text = line.split('|', 1)
            rows.append(dict(id=f'{len(rows)+1:03}', chapter=chapter['number'], chapter_title=chapter['title'],
                             speaker=speaker, voice='岁己' if speaker == '叙述' else speaker, text=text.strip()))
    return rows


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--device', choices=['cpu', 'cuda'], default='cpu')
    p.add_argument('--limit', type=int)
    p.add_argument('--only', nargs='*')
    p.add_argument('--threads', type=int, default=6)
    p.add_argument('--seed', type=int, default=20261023)
    args = p.parse_args()
    if args.device == 'cpu':
        os.environ['CUDA_VISIBLE_DEVICES'] = '-1'
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', PYTHONIOENCODING='utf-8',
                      OMP_NUM_THREADS=str(args.threads), MKL_NUM_THREADS=str(args.threads))
    os.chdir(COSY)
    sys.path.insert(0, str(COSY))
    sys.path.insert(0, str(COSY / 'third_party/Matcha-TTS'))
    import numpy as np
    import soundfile as sf
    import torch
    import wetext.wetext as wetext_impl
    torch.set_num_threads(args.threads)
    if args.device == 'cuda':
        torch.cuda.set_per_process_memory_fraction(.45)
    wetext_impl.snapshot_download = partial(wetext_impl.snapshot_download, local_files_only=True)
    from cosyvoice.cli.cosyvoice import AutoModel
    from cosyvoice.utils.common import set_all_random_seed
    cast = json.loads((OUT / 'cast.json').read_text(encoding='utf-8'))
    rows = manuscript()
    if args.only:
        rows = [r for r in rows if r['id'] in args.only]
    if args.limit:
        rows = rows[:args.limit]
    audio = OUT / 'segments'
    audio.mkdir(parents=True, exist_ok=True)
    pending = []
    for row in rows:
        # Keep the manuscript spelling while giving the local model a common homophone.
        # The rare character 栞 otherwise produces inconsistent spoken names.
        row['tts_text'] = row['text'].replace('栞栞', '刊刊')
        identity = dict(text=row['tts_text'], voice=row['voice'], reference_sha256=cast[row['voice']]['sha256'],
                        reference_text=cast[row['voice']]['text'], engine='CosyVoice3-2512', seed=args.seed,
                        speed=1.0, text_frontend=True, pipeline=1)
        fingerprint = hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        row['fingerprint'] = fingerprint
        wav = audio / f"{row['id']}.wav"
        meta = wav.with_suffix('.json')
        if wav.exists() and meta.exists() and json.loads(meta.read_text(encoding='utf-8')).get('fingerprint') == fingerprint:
            print(json.dumps(dict(cached=row['id']), ensure_ascii=False), flush=True)
        else:
            pending.append(row)
    if not pending:
        return
    began = time.monotonic()
    print(json.dumps(dict(event='loading', device=args.device, segments=len(pending))), flush=True)
    model = AutoModel(model_dir=str(COSY / 'pretrained_models/Fun-CosyVoice3-0.5B'), fp16=args.device == 'cuda',
                      load_trt=False, load_vllm=False)
    print(json.dumps(dict(event='model_ready', elapsed=round(time.monotonic()-began, 2))), flush=True)
    used = {row['voice'] for row in pending}
    for label in used:
        voice = cast[label]
        model.add_zero_shot_spk('You are a helpful assistant.<|endofprompt|>'+voice['text'],
                               voice['reference'], label)
    print(json.dumps(dict(event='voices_ready', count=len(used))), flush=True)
    for row in pending:
        if (OUT / 'stop-after-segment').exists():
            print(json.dumps(dict(event='stopped_between_segments', next_id=row['id'])), flush=True)
            return
        start = time.monotonic()
        voice = cast[row['voice']]
        set_all_random_seed(args.seed)
        print(json.dumps(dict(event='synthesizing', id=row['id'], speaker=row['speaker'], text=row['text']), ensure_ascii=False), flush=True)
        chunks = list(model.inference_zero_shot(row['tts_text'], '', '', zero_shot_spk_id=row['voice'],
                                               stream=False, speed=1.0, text_frontend=True))
        wave = torch.cat([c['tts_speech'].cpu() for c in chunks], dim=1).squeeze().numpy()
        if not np.isfinite(wave).all() or len(wave) < model.sample_rate * .25:
            raise RuntimeError(f"Invalid audio {row['id']}")
        if float(np.sqrt(np.mean(wave**2))) < .001:
            raise RuntimeError(f"Silent audio {row['id']}")
        peak = float(np.abs(wave).max())
        gain = min(1., .97/max(peak, 1e-8))
        target = audio / f"{row['id']}.wav"
        sf.write(target, wave*gain, model.sample_rate, subtype='PCM_16')
        meta = dict(row, seconds=len(wave)/model.sample_rate, sample_rate=model.sample_rate,
                    elapsed=round(time.monotonic()-start, 2), device=args.device, gain=gain, seed=args.seed,
                    reference_sha256=voice['sha256'], engine='Fun-CosyVoice3-0.5B-2512',
                    human_listening_review=False, added_cloud_credits=0,
                    sha256=hashlib.sha256(target.read_bytes()).hexdigest())
        target.with_suffix('.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(dict(event='complete', id=row['id'], seconds=round(meta['seconds'],2), elapsed=meta['elapsed'])), flush=True)
    print(json.dumps(dict(event='finished', total_elapsed=round(time.monotonic()-began,2))), flush=True)


if __name__ == '__main__':
    main()
