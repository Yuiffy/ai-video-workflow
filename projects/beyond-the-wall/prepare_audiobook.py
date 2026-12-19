"""Prepare local voice references for the private audiobook review."""
from pathlib import Path
import hashlib
import json
import subprocess

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/beyond-the-wall-audiobook-v1'
BANK = Path('D:/workspace/myrepo/danmaku-to-summary-ts')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    refs = OUT / 'references'
    refs.mkdir(exist_ok=True)
    settings = json.loads((ROOT / 'outputs/voice-studio/settings.json').read_text(encoding='utf-8-sig'))
    cast = {
        '岁己': dict(reference=settings['cosy_reference_audio'], text=settings['cosy_reference_text'], status='previously_selected'),
        '栞栞': dict(reference=str(ROOT / 'outputs/shunlu-episode02-v5-20261023/revision03/shiori-episode02-native-reference.wav'),
                    text='今天还等谁？我没看见。', status='existing_generated_male_reference'),
        '七海': dict(reference=str(ROOT / 'outputs/sui-ai-gym-20261012/nanami-voice-repair/reference-clean-trimmed.wav'),
                    text='不过之前我刚把升降桌降回来，我刚刚吃完饭了之后给桌子升了一会儿。', status='existing_clean_reference'),
    }
    # Excerpts stay within one continuous source segment; do not concatenate enrollment chunks.
    source_map = {
        '犬绒': ('mofu_official_chat', 4.88, 14.85, '我以前，我小时候躺在床上玩一个玩具，我就抠那个玩具的电池。我把那个玩具那个电池的那个盖子抠下来了。'),
        '弥月': ('mizuki', 0., 6.8, '哎呀，我要哭了。要哭了，我开始要哭了，咋这样。'),
        '米汀': ('miting', 8., 12.65, '观众可以注意一下。'),
        '瑞娅': ('rhea', 3.45, 7.8, '今天上午所有有空的时候，全部都贡献出去了。'),
        '花礼': ('harei', 3.5, 7.95, '为了做个奥术，留那么长的指甲，多感人啊，我说。'),
    }
    catalog = json.loads((BANK / 'data/asr_speaker_refs/manifest.json').read_text(encoding='utf-8-sig'))
    from faster_whisper import WhisperModel
    model = WhisperModel('deepdml/faster-whisper-large-v3-turbo-ct2', device='cpu', compute_type='int8',
                         cpu_threads=6, local_files_only=True)
    for label, (key, start, end, reference_text) in source_map.items():
        item = next(r for r in catalog if r['key'] == key)
        source = BANK / item['audio_path']
        target = refs / f'{key}-selected.wav'
        if not target.exists():
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(start), '-i', str(source), '-t', str(end-start),
                            '-ac', '1', '-ar', '24000', str(target)], check=True)
        asr = target.with_suffix('.asr.json')
        if asr.exists():
            observed = json.loads(asr.read_text(encoding='utf-8'))
        else:
            segments, _ = model.transcribe(str(target), language='zh', beam_size=5, vad_filter=False,
                                            condition_on_previous_text=False, word_timestamps=True)
            segments = [dict(start=s.start, end=s.end, text=s.text,
                             words=[dict(start=w.start, end=w.end, word=w.word) for w in (s.words or [])]) for s in segments]
            observed = dict(text=''.join(s['text'] for s in segments).strip(), segments=segments)
            asr.write_text(json.dumps(observed, ensure_ascii=False, indent=2), encoding='utf-8')
        cast[label] = dict(reference=str(target), text=reference_text, asr_text=observed['text'],
                           status='provisional_contiguous_excerpt_asr_transcript',
                           source=str(source), source_excerpt=[start, end],
                           source_catalog_key=key, human_listening_review=False)
        print(json.dumps(dict(speaker=label, transcript=observed['text']), ensure_ascii=False), flush=True)
    for voice in cast.values():
        p = Path(voice['reference'])
        if not p.exists():
            raise FileNotFoundError(p)
        voice['sha256'] = hashlib.sha256(p.read_bytes()).hexdigest()
    (OUT / 'cast.json').write_text(json.dumps(cast, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Prepared eight local voice references.', flush=True)


if __name__ == '__main__':
    main()
