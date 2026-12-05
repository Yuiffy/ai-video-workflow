"""Local MiniMax H3 through ComfyUI's native HTTP API (no cloud credentials)."""
from __future__ import annotations

import math
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx
from filelock import FileLock

from .storage import digest, file_digest, read_json, write_json


class MiniMaxH3:
    def __init__(self, config: dict):
        self.config = config
        self.base_url = config.get("base_url", "http://127.0.0.1:8188").rstrip("/")
        if urlparse(self.base_url).hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("MiniMax H3 native API must use a local loopback address")

    def _request(self, method: str, endpoint: str, **kwargs):
        with httpx.Client(base_url=self.base_url, trust_env=False, timeout=60) as client:
            response = client.request(method, endpoint, **kwargs)
            response.raise_for_status()
            return response.json()

    def health(self) -> dict:
        try:
            stats = self._request("GET", "/system_stats")
            nodes = self._request("GET", "/object_info/MiniMaxH3ImageToVideo")
            return {"base_url": self.base_url, "ready": "MiniMaxH3ImageToVideo" in nodes,
                    "devices": stats.get("devices", [])}
        except (httpx.HTTPError, ValueError) as exc:
            return {"base_url": self.base_url, "ready": False, "error": str(exc)}

    def plan(self, prompt: str, output_dir: Path, scene_id: str,
             duration: int | None = None, audio: str | None = None) -> dict:
        if audio:
            raise ValueError("The local H3 adapter supports text/first/last frame; use Studio for audio references")
        width, height = int(self.config.get("width", 512)), int(self.config.get("height", 288))
        seconds = min(duration or 2, float(self.config.get("duration", 2)))
        steps = int(self.config.get("steps", 8))
        if width < 32 or height < 32 or width % 32 or height % 32:
            raise ValueError("H3 dimensions must be positive multiples of 32")
        if not 2 <= seconds <= 15 or not 4 <= steps <= 16:
            raise ValueError("H3 adapter supports 2–15 seconds and 4–16 steps")
        length = math.ceil((math.ceil(seconds * 24) - 5) / 17) * 17 + 5
        if width * height * length * steps > 2_100_000_000:
            raise ValueError("H3 workload too large; reduce duration, dimensions or steps")
        references = {key: str(Path(self.config[key]).resolve()) for key in ("first_frame", "last_frame")
                      if self.config.get(key)}
        if "last_frame" in references and "first_frame" not in references:
            raise ValueError("H3 last_frame requires first_frame")
        return {"provider": "minimax_h3", "scene_id": scene_id, "prompt": prompt,
                "base_url": self.base_url, "output_dir": str(output_dir.resolve()),
                "width": width, "height": height, "length": length, "duration": length / 24,
                "requested_duration": duration, "steps": steps,
                "seed": int(self.config.get("seed", 1785744058)), "references": references,
                "diffusion_model": self.config.get("diffusion_model", "minimax_h3_fl2va_pruned_int8_convrot.safetensors"),
                "video_vae": self.config.get("video_vae", "minimax_h3_video_vae_fp16.safetensors"),
                "turbo_lora": self.config.get("turbo_lora"),
                "shift_video": float(self.config.get("shift_video", 12)),
                "shift_audio": float(self.config.get("shift_audio", 3))}

    def _workflow(self, plan: dict, prompt_id: str, uploaded: dict) -> dict:
        def node(kind, **inputs):
            return {"class_type": kind, "inputs": inputs}

        workflow = {
            "model": node("UNETLoader", unet_name=plan["diffusion_model"], weight_dtype="default"),
            "text": node("CLIPLoader", clip_name="qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", type="minimax", device="default"),
            "vae": node("VAELoader", vae_name=plan["video_vae"]),
            "audio_vae": node("VAELoader", vae_name="minimax_h3_audio_vae_fp32.safetensors"),
            "condition": node("MiniMaxH3ImageToVideo", clip=["text", 0], vae=["vae", 0],
                              prompt=plan["prompt"], width=plan["width"], height=plan["height"], length=plan["length"]),
            "noise": node("RandomNoise", noise_seed=plan["seed"]),
            "guider": node("BasicGuider", model=["model", 0], conditioning=["condition", 0]),
            "sampler": node("KSamplerSelect", sampler_name="res_multistep"),
            "schedule": node("BasicScheduler", model=["model", 0], scheduler="simple", steps=plan["steps"], denoise=1.0),
            "sample": node("SamplerCustomAdvanced", noise=["noise", 0], guider=["guider", 0],
                           sampler=["sampler", 0], sigmas=["schedule", 0], latent_image=["condition", 1]),
            "decode": node("VAEDecode", samples=["sample", 0], vae=["vae", 0]),
            "decode_audio": node("VAEDecodeAudio", samples=["sample", 0], vae=["audio_vae", 0]),
            "video": node("CreateVideo", images=["decode", 0], audio=["decode_audio", 0], fps=24.0, bit_depth=8),
            "save": node("SaveVideo", video=["video", 0], filename_prefix=f"video/AIWorkflow_H3_{prompt_id}", format="mp4", codec="auto"),
        }
        if plan["turbo_lora"]:
            workflow["lora"] = node("LoraLoaderModelOnly", model=["model", 0], lora_name=plan["turbo_lora"], strength_model=1.0)
            workflow["shift"] = node("MiniMaxH3SigmaShift", model=["lora", 0],
                                     shift_video=plan["shift_video"], shift_audio=plan["shift_audio"])
            workflow["guider"]["inputs"]["model"] = ["shift", 0]
            workflow["schedule"]["inputs"]["model"] = ["shift", 0]
            workflow["sampler"]["inputs"]["sampler_name"] = "euler"
        for key, name in uploaded.items():
            workflow[key] = node("LoadImage", image=name)
            workflow["condition"]["inputs"][key] = [key, 0]
        return workflow

    def _refresh(self, output_dir: Path, job: dict) -> dict:
        if job.get("gen_status") == "success" and any(Path(p).is_file() and Path(p).stat().st_size for p in job.get("videos", [])):
            return job
        history = self._request("GET", "/history/" + job["submit_id"]).get(job["submit_id"])
        if history:
            write_json(output_dir / "history.json", history)
            status = history.get("status", {})
            errors = [m[1] for m in status.get("messages", []) if m[0] in {"execution_error", "execution_interrupted"}]
            if errors or status.get("status_str") == "error":
                job.update(gen_status="failed", error=errors or status)
            elif status.get("completed"):
                items = [item for value in history.get("outputs", {}).values()
                         for key in ("images", "videos") for item in value.get(key, [])
                         if item.get("type") == "output" and item.get("filename", "").lower().endswith((".mp4", ".webm", ".mov"))]
                if not items:
                    job.update(gen_status="failed", error="ComfyUI completed without a video")
                else:
                    target = output_dir / "video.mp4"
                    if not target.is_file() or not target.stat().st_size:
                        partial = target.with_suffix(".part")
                        with httpx.Client(base_url=self.base_url, trust_env=False, timeout=120) as client:
                            with client.stream("GET", "/view", params=items[0]) as response:
                                response.raise_for_status()
                                with partial.open("wb") as stream:
                                    for chunk in response.iter_bytes():
                                        stream.write(chunk)
                        if not partial.stat().st_size:
                            raise RuntimeError("ComfyUI returned an empty video")
                        partial.replace(target)
                    job.update(gen_status="success", downloaded=True, videos=[str(target.resolve())])
        else:
            queue = self._request("GET", "/queue")
            ids = {str(entry[1]) for key in ("queue_running", "queue_pending") for entry in queue.get(key, [])}
            job["gen_status"] = "querying" if job["submit_id"] in ids else "unknown"
        write_json(output_dir / "job.json", job)
        return job

    def query(self, output_dir: Path) -> dict:
        with FileLock(str(output_dir / "job.lock"), timeout=0):
            job = read_json(output_dir / "job.json")
            if job.get("base_url") != self.base_url:
                raise ValueError("Existing H3 job belongs to another server")
            return self._refresh(output_dir, job)

    def run(self, prompt: str, output_dir: Path, scene_id: str,
            duration: int | None = None, audio: str | None = None) -> dict:
        plan = self.plan(prompt, output_dir, scene_id, duration, audio)
        fingerprint = digest({**plan, "reference_hashes": {k: file_digest(Path(v)) for k, v in plan["references"].items()}})
        output_dir.mkdir(parents=True, exist_ok=True)
        with FileLock(str(output_dir / "job.lock"), timeout=0):
            path = output_dir / "job.json"
            if path.exists():
                job = read_json(path)
                if job.get("fingerprint") != fingerprint:
                    raise ValueError("Existing H3 job uses another request; choose a new scene/output directory")
            else:
                uploaded = {}
                for key, value in plan["references"].items():
                    with Path(value).open("rb") as stream:
                        result = self._request("POST", "/upload/image", files={"image": (Path(value).name, stream)},
                                               data={"type": "input", "overwrite": "false"})
                    uploaded[key] = "/".join(filter(None, [result.get("subfolder"), result["name"]]))
                prompt_id = str(uuid.uuid4())
                workflow = self._workflow(plan, prompt_id, uploaded)
                write_json(output_dir / "workflow.json", workflow)
                job = {**plan, "fingerprint": fingerprint, "submit_id": prompt_id,
                       "gen_status": "submitting", "downloaded": False}
                write_json(path, job)
                result = self._request("POST", "/prompt", json={"prompt": workflow, "prompt_id": prompt_id,
                                                                 "client_id": "ai-video-workflow"})
                if result.get("prompt_id") != prompt_id:
                    raise RuntimeError("ComfyUI returned a different prompt ID")
                job["gen_status"] = "querying"
                write_json(path, job)
            deadline = time.monotonic() + self.config.get("timeout_seconds", 7200)
            while True:
                job = self._refresh(output_dir, job)
                if job["gen_status"] in {"success", "failed", "unknown"} or time.monotonic() >= deadline:
                    return job
                time.sleep(self.config.get("poll_seconds", 5))
