"""Optional streaming SDR enhancement using the NVIDIA VFX SDK behind ComfyUI's nodes."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import time

from .media import probe, require_ffmpeg, run


def video_spec(info: dict) -> tuple[int, int, Fraction]:
    stream = next((item for item in info.get("streams", []) if item.get("codec_type") == "video"), None)
    if not stream or stream.get("color_transfer") in ("smpte2084", "arib-std-b67"):
        raise ValueError("Enhancement requires an SDR video; HDR needs a separate color-managed workflow")
    width, height = int(stream["width"]), int(stream["height"])
    fps = Fraction(stream.get("avg_frame_rate", "0/1"))
    nominal = Fraction(stream.get("r_frame_rate", str(fps)))
    if width < 8 or height < 8 or fps <= 0 or fps > 240 or abs(float(fps - nominal)) > 0.01:
        raise ValueError("Use an explicitly normalized constant-frame-rate source (1–240 fps)")
    if int(stream.get("tags", {}).get("rotate", 0)) or any(item.get("rotation", 0) for item in stream.get("side_data_list", [])):
        raise ValueError("Normalize display rotation before enhancement")
    return width, height, fps


def read_frame(pipe, size: int) -> bytes | None:
    result = bytearray()
    while len(result) < size:
        chunk = pipe.read(size - len(result))
        if not chunk:
            if result:
                raise RuntimeError("Truncated decoded video frame")
            return None
        result.extend(chunk)
    return bytes(result)


def check_decode_timing(lines, fps: Fraction, frames: int):
    time_base = None
    previous = None
    count = 0
    for line in lines:
        base = re.search(r"config in time_base:\s*(\d+/\d+)", line)
        if base:
            time_base = Fraction(base.group(1))
        stamp = re.search(r"\bn:\s*\d+\s+pts:\s*(-?\d+)", line)
        if not stamp:
            continue
        if not time_base:
            raise ValueError("Cannot verify source frame timestamps")
        current = int(stamp.group(1))
        period = 1 / fps / time_base
        if previous is None and abs(current) > 1 or previous is not None and abs(current - previous - period) > 1:
            raise ValueError("Normalize variable frame timing or nonzero video start before enhancement")
        previous = current
        count += 1
    if count != frames or not count:
        raise ValueError("Decoded frame count differs from timestamp evidence")


def enhance_video(source: Path, output: Path, *, width: int = 1920, height: int = 1080,
                  quality: str = "ULTRA", denoise: float = 0, deblur: float = 0,
                  max_frames: int = 0, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe") -> dict:
    source, output = source.resolve(), output.resolve()
    if source == output or output.exists() or output.suffix.lower() != ".mp4":
        raise ValueError("Choose a new MP4 output; original media is never overwritten")
    if any(not isinstance(value, int) or value < 64 or value > 8192 or value % 8 for value in (width, height)):
        raise ValueError("Output dimensions must be multiples of 8 between 64 and 8192")
    if any(not math.isfinite(value) or not 0 <= value <= 1 for value in (denoise, deblur)) or max_frames < 0:
        raise ValueError("Strengths must be 0–1 and max_frames must be nonnegative")
    if quality not in ("ULTRA", "HIGH", "HIGHBITRATE_ULTRA", "STREAMING_ULTRA"):
        raise ValueError("Unsupported upscale quality")
    ffmpeg, ffprobe = require_ffmpeg(ffmpeg), require_ffmpeg(ffprobe)
    in_w, in_h, fps = video_spec(probe(source, ffprobe))
    if width < in_w or height < in_h or width / in_w > 4 or height / in_h > 4 or abs(width / height - in_w / in_h) > 0.01:
        raise ValueError("Preserve aspect ratio and use an upscale factor between 1 and 4")
    # Optional dependencies are loaded only for this command, never by the core pipeline.
    import numpy as np
    import torch
    import nvvfx

    if not torch.cuda.is_available() or not torch.version.cuda or int(torch.version.cuda.split(".")[0]) < 13:
        raise RuntimeError("Use a dedicated CUDA 13+ PyTorch environment with nvidia-vfx installed")
    started = time.perf_counter()
    output.parent.mkdir(parents=True, exist_ok=True)
    frame_count = 0
    gpu_seconds = 0.0
    with tempfile.TemporaryDirectory(prefix="vfx-", dir=output.parent) as temporary, ExitStack() as stack:
        temporary = Path(temporary)
        effects = []
        for mode, strength, target_w, target_h in (
                ("DENOISE_MEDIUM", denoise, in_w, in_h), ("DEBLUR_LOW", deblur, in_w, in_h),
                (quality, 1, width, height)):
            if not strength:
                continue
            effect = stack.enter_context(nvvfx.VideoSuperRes(quality=nvvfx.QualityLevel[mode], strength=strength,
                                                            device=0, image_encoding=nvvfx.ImageEncoding.RGB8))
            effect.output_width, effect.output_height = target_w, target_h
            effect.load()
            effects.append(effect)
        setup_seconds = time.perf_counter() - started
        decode_args = [ffmpeg, "-v", "info", "-hide_banner", "-nostats", "-noautorotate", "-i", str(source),
                       "-map", "0:v:0", "-an", "-vf", "showinfo", "-fps_mode", "passthrough"]
        if max_frames:
            decode_args += ["-frames:v", str(max_frames)]
        decode_args += ["-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
        with (temporary / "decode.log").open("wb") as decode_log, (temporary / "encode.log").open("wb") as encode_log:
            decoder = subprocess.Popen(decode_args, stdout=subprocess.PIPE, stderr=decode_log)
            encoder = None
            try:
                encoder = subprocess.Popen([ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                            "-s", f"{width}x{height}", "-r", str(fps), "-i", "pipe:0", "-an",
                                            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                                            str(temporary / "video.mp4")], stdin=subprocess.PIPE, stderr=encode_log)
                while True:
                    raw = read_frame(decoder.stdout, in_w * in_h * 3)
                    if raw is None:
                        break
                    frame = torch.from_numpy(np.frombuffer(raw, dtype=np.uint8).copy().reshape(in_h, in_w, 3))
                    frame = frame.to("cuda", dtype=torch.float32).permute(2, 0, 1).contiguous() / 255
                    torch.cuda.synchronize()
                    inference = time.perf_counter()
                    for effect in effects:
                        # SDK output storage is reused on the next call; clone before that call.
                        frame = torch.from_dlpack(effect.run(frame).image).clone()
                    torch.cuda.synchronize()
                    gpu_seconds += time.perf_counter() - inference
                    image = frame.clamp(0, 1).mul(255).round().byte().permute(1, 2, 0).contiguous().cpu().numpy()
                    encoder.stdin.write(image.tobytes())
                    frame_count += 1
                encoder.stdin.close()
                decode_code, encode_code = decoder.wait(), encoder.wait()
                if decode_code or encode_code or not frame_count:
                    raise RuntimeError("FFmpeg failed or no frames decoded; no final output published")
            finally:
                for process in (decoder, encoder):
                    if process is not None and process.poll() is None:
                        process.kill()
                        process.wait()
                decoder.stdout.close()
                if encoder and not encoder.stdin.closed:
                    encoder.stdin.close()
        with (temporary / "decode.log").open(encoding="utf-8", errors="replace") as timing:
            check_decode_timing(timing, fps, frame_count)
        muxed = temporary / "final.mp4"
        run([ffmpeg, "-y", "-v", "error", "-i", str(temporary / "video.mp4"), "-i", str(source),
             "-map", "0:v:0", "-map", "1:a?", "-c", "copy", "-t", str(float(frame_count / fps)),
             "-movflags", "+faststart", str(muxed)])
        actual = probe(muxed, ffprobe)
        actual_w, actual_h, actual_fps = video_spec(actual)
        if (actual_w, actual_h, actual_fps) != (width, height, fps):
            raise RuntimeError("Encoded dimensions or frame rate differ from the enhancement plan")
        video_stream = next(item for item in actual["streams"] if item["codec_type"] == "video")
        if int(video_stream.get("nb_frames", 0)) != frame_count:
            raise RuntimeError("Encoded frame count differs from the enhancement plan")
        # Fail if a competing run created the same destination while we were processing.
        if output.exists():
            raise FileExistsError(output)
        muxed.rename(output)
    report = {"source": str(source), "output": str(output), "frames": frame_count, "fps": str(fps),
              "input_size": [in_w, in_h], "output_size": [width, height], "quality": quality,
              "denoise": denoise, "deblur": deblur, "sdk": nvvfx.__version__, "torch": torch.__version__,
              "gpu": torch.cuda.get_device_name(), "setup_seconds": setup_seconds,
              "gpu_seconds": gpu_seconds, "total_seconds": time.perf_counter() - started}
    output.with_suffix(".vfx.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--quality", choices=["ULTRA", "HIGH", "HIGHBITRATE_ULTRA", "STREAMING_ULTRA"], default="ULTRA")
    parser.add_argument("--denoise", type=float, default=0)
    parser.add_argument("--deblur", type=float, default=0)
    parser.add_argument("--max-frames", type=int, default=0, help="0 processes all frames; positive values make a preview")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args(argv)
    print(json.dumps(enhance_video(args.input, args.output, width=args.width, height=args.height, quality=args.quality,
                                  denoise=args.denoise, deblur=args.deblur, max_frames=args.max_frames,
                                  ffmpeg=args.ffmpeg, ffprobe=args.ffprobe), ensure_ascii=False))


if __name__ == "__main__":
    main()
