"""Generate selected IndexTTS 2.5 takes or mix existing takes into locked video."""

import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import sys

import numpy as np
import soundfile as sf

RATE = 48000


def take(line):
    mode = "act" if line["emotion"] else "normal"
    return f"{mode}_{line['id']}_{line['seed']}.wav"


def generate(plan, assets, out, engine):
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    sys.path.insert(0, str(engine))
    os.chdir(engine)
    import torch
    from indextts.infer_v2_5 import IndexTTS2

    model = IndexTTS2(
        cfg_path="checkpoints/config.yaml",
        model_dir="checkpoints",
        use_bf16=True,
        use_cuda_kernel=False,
        use_deepspeed=False,
        use_accel=False,
        use_torch_compile=False,
        use_qwen_emo=False,
    )
    for line in plan["lines"]:
        seed = line["seed"]
        random.seed(seed)
        np.random.seed(seed)
        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
        emotion = {}
        if line["emotion"]:
            emotion = dict(
                emo_audio_prompt=str(assets / line["emotion"]), emo_alpha=plan["alpha"]
            )
        model.infer(
            spk_audio_prompt=str(assets / plan["reference"]),
            text=line["text"],
            lang="ZH",
            output_path=str(out / take(line)),
            use_random=False,
            duration_factor=line["factor"],
            temperature=0.8,
            top_p=0.8,
            top_k=30,
            verbose=False,
            **emotion,
        )


def prepare(path, limit):
    from scipy.signal import resample_poly

    x, rate = sf.read(path)
    if x.ndim != 1 or not len(x) or not np.isfinite(x).all() or np.max(abs(x)) <= 0.01:
        raise ValueError(f"Expected audible mono take: {path}")
    active = np.flatnonzero(abs(x) > max(abs(x)) * 0.046)
    x = x[max(0, active[0] - int(0.045 * rate)) : active[-1] + int(0.065 * rate)]
    speed = max(1, len(x) / rate / limit)
    if speed > 1.10:
        raise ValueError(f"{path}: needs {speed:.3f}x. Retake or revise timing.")
    if speed > 1.01:
        raw = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "f32le",
                "-ar",
                str(rate),
                "-ac",
                "1",
                "-i",
                "pipe:0",
                "-af",
                f"atempo={speed:.5f}",
                "-ar",
                str(RATE),
                "-f",
                "f32le",
                "pipe:1",
            ],
            input=x.astype("<f4").tobytes(),
        )
        y = np.frombuffer(raw, dtype="<f4").copy()
    else:
        y = resample_poly(x, RATE, rate)
    voiced = y[abs(y) > 0.01]
    if len(y) < 960 or not len(voiced):
        raise ValueError(f"Empty or short take: {path}")
    y *= min(0.82 / max(abs(y)), 0.109 / np.sqrt(np.mean(voiced**2)))
    y[:240] *= np.linspace(0, 1, 240)
    y[-960:] *= np.linspace(1, 0, 960)
    return y


def mix(plan, assets, out, video, takes):
    speech, sr = sf.read(assets / "speech.wav")
    effects, er = sf.read(assets / "effects.wav")
    if (
        sr != RATE
        or er != RATE
        or speech.shape != effects.shape
        or speech.ndim != 2
        or speech.shape[1] != 2
    ):
        raise ValueError("Expected aligned stereo stems at 48 kHz with equal lengths")
    stem = np.zeros(len(speech))
    last_end = last_mute = 0
    for line in plan["lines"]:
        y = prepare(takes / take(line), line["limit"])
        a, b = [round(t * RATE) for t in line["mute"]]
        i = round(line["start"] * RATE)
        end = i + len(y)
        if not (last_mute <= a < b <= len(stem) and last_end <= i < end <= len(stem)):
            raise ValueError(f"Overlapping or out-of-range cue: {line['id']}")
        last_end, last_mute = end, b
        stem[i:end] = y
        speech[a:b] = 0
        left, right = min(a, 960), min(len(stem) - b, 960)
        speech[a - left : a] *= np.linspace(1, 0, left)[:, None]
        speech[b : b + right] *= np.linspace(0, 1, right)[:, None]
        print(take(line), round(i / RATE, 3), round(end / RATE, 3))
    sf.write(
        out / "mix.wav", speech + effects * 0.794 + stem[:, None], RATE, subtype="FLOAT"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-n",
            "-i",
            str(video),
            "-i",
            str(out / "mix.wav"),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c:v",
            "copy",
            "-af",
            "loudnorm=I=-16:TP=-1.6:LRA=11",
            "-ar",
            "48000",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-movflags",
            "+faststart",
            str(out / "review.mp4"),
        ],
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("assets", type=Path)
    parser.add_argument("out", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--engine", type=Path)
    mode.add_argument("--video", type=Path)
    parser.add_argument("--takes", type=Path, help="Override take directory for --video")
    args = parser.parse_args()
    if args.engine and args.takes:
        parser.error("--takes is only used with --video")
    plan = json.loads(args.plan.read_text(encoding="utf8"))
    names = [take(line) for line in plan["lines"]]
    if (
        not names
        or len(set(names)) != len(names)
        or any(Path(k).name != k for k in names)
    ):
        parser.error("Expected unique take filenames")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if args.engine:
        generate(plan, args.assets.resolve(), out, args.engine.resolve())
    else:
        mix(plan, args.assets, out, args.video, args.takes or args.assets)


if __name__ == "__main__":
    main()
