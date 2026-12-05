"""Client for the local Tela Studio queue."""
from __future__ import annotations

import math
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from filelock import FileLock

from .storage import digest, file_digest, read_json, write_json


class Tela:
    def __init__(self, config: dict):
        self.config = config
        self.base = config.get("base_url", "http://127.0.0.1:8188").rstrip("/")
        url = urlsplit(self.base)
        if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost"} or
                url.username or url.password or url.path or url.query or url.fragment):
            raise ValueError("Tela Studio URL must be a loopback HTTP origin")

    def health(self) -> dict:
        try:
            with httpx.Client(base_url=self.base, timeout=4, trust_env=False) as client:
                response = client.get("/health")
                response.raise_for_status()
                result = response.json()
                if result.get("backend") != "tela":
                    raise ValueError("Service is not Tela Studio")
                return {"base_url": self.base, **result}
        except (httpx.HTTPError, ValueError) as exc:
            return {"base_url": self.base, "backend": "tela", "ready": False, "error": str(exc)}

    def plan(self, prompt: str, output_dir: Path, scene_id: str,
             duration: int | None = None, audio: str | None = None, *, still: bool = False) -> dict:
        cfg = self.config
        paths = {}
        if not still:
            paths = {k: str(Path(cfg[k]).resolve()) for k in ("first_frame", "last_frame") if cfg.get(k)}
        refs = cfg.get("references", [])
        references = [{"path": str(Path(item["path"]).resolve()), "size": item.get("size", "")}
                      for item in refs]
        if audio and not still:
            references.append({"path": str(Path(audio).resolve()), "size": ""})
        if references and paths:
            raise ValueError("Use either reference media or keyframes in a Tela shot")
        mode = "image" if still else "ref2va" if references else "fl2va"
        profile = "pdd" if still else cfg.get("profile", "base" if references else "turbo")
        if profile not in {"base", "turbo", "pdd"} or (mode == "ref2va" and profile != "base"):
            raise ValueError("Invalid Tela profile for the requested mode")
        seconds = min(duration or 2, float(cfg.get("duration", 2)))
        frames = 1 if still else math.ceil((math.ceil(seconds * 24) - 5) / 17) * 17 + 5
        request = dict(mode=mode, profile=profile, prompt=prompt,
                       width=int(cfg.get("width", 1024 if still else 512)),
                       height=int(cfg.get("height", 1024 if still else 288)),
                       frames=frames, seed=int(cfg.get("seed", 1785744058)),
                       steps=0 if still else int(cfg.get("steps", 8 if profile == "turbo" else 25)),
                       cfg=float(cfg.get("cfg", 1)), negative=cfg.get("negative", ""),
                       audio="none" if still else cfg.get("audio", "generate"),
                       crf=int(cfg.get("crf", 16)))
        return {"scene_id": scene_id, "prompt": prompt, "output_dir": str(output_dir.resolve()),
                "backend": "tela", "base_url": self.base, "request": request,
                "anchors": paths, "references": references}

    @staticmethod
    def _upload(client: httpx.Client, filename: str) -> str:
        path = Path(filename)
        with path.open("rb") as media:
            response = client.post("/api/media", params={"filename": path.name}, content=media,
                                   headers={"Content-Type": "application/octet-stream"})
        response.raise_for_status()
        return response.json()["id"]

    def _refresh(self, client: httpx.Client, directory: Path, job: dict) -> dict:
        if job["gen_status"] == "success" and all(Path(p).is_file() for p in job["videos"]):
            return job
        response = client.get(f"/api/jobs/{job['submit_id']}")
        if response.status_code == 404 and job["gen_status"] == "submitting":
            # The same ID and JSON are safe to resend after a lost submission response.
            response = client.post("/api/jobs", json=job["submitted"])
        if response.is_error:
            raise RuntimeError(f"Tela Studio HTTP {response.status_code}: {response.text}")
        result = response.json()
        state = result["status"]
        job["gen_status"] = state
        if state == "failed":
            job["error"] = result.get("error")
        if state == "success":
            filename = "image.png" if job["request"]["mode"] == "image" else "video.mp4"
            dest = directory / filename
            partial = dest.with_suffix(".part")
            with client.stream("GET", f"/api/jobs/{job['submit_id']}/output") as stream:
                stream.raise_for_status()
                with partial.open("wb") as output:
                    for chunk in stream.iter_bytes():
                        output.write(chunk)
            if not partial.stat().st_size:
                raise RuntimeError("Tela output is empty")
            partial.replace(dest)
            job.update(downloaded=True, videos=[str(dest.resolve())])
        write_json(directory / "job.json", job)
        return job

    def query(self, directory: Path) -> dict:
        with FileLock(str(directory / "job.lock"), timeout=0):
            job = read_json(directory / "job.json")
            if job["base_url"] != self.base:
                raise ValueError("Saved job uses another Tela Studio URL")
            with httpx.Client(base_url=self.base, timeout=60, trust_env=False) as client:
                return self._refresh(client, directory, job)

    def run(self, prompt, directory, scene_id, duration=None, audio=None, *, still=False):
        plan = self.plan(prompt, directory, scene_id, duration, audio, still=still)
        inputs = list(plan["anchors"].values()) + [item["path"] for item in plan["references"]]
        fingerprint = digest([plan, [file_digest(Path(p)) for p in inputs]])
        directory.mkdir(parents=True, exist_ok=True)
        record = directory / "job.json"
        with (FileLock(str(directory / "job.lock"), timeout=0),
              httpx.Client(base_url=self.base, timeout=60, trust_env=False) as client):
            if record.exists():
                job = read_json(record)
                if job["fingerprint"] != fingerprint:
                    raise ValueError("Saved Tela job uses another request. Choose a new scene or output directory.")
            else:
                submitted = {**plan["request"], "id": str(uuid4()),
                             **{k: self._upload(client, p) for k, p in plan["anchors"].items()},
                             "refs": [{"id": self._upload(client, item["path"]), "size": item["size"]}
                                      for item in plan["references"]]}
                job = {**plan, "submit_id": submitted["id"], "submitted": submitted,
                       "fingerprint": fingerprint, "gen_status": "submitting", "downloaded": False}
                write_json(record, job)
            deadline = time.monotonic() + self.config.get("timeout_seconds", 7200)
            while True:
                job = self._refresh(client, directory, job)
                if job["gen_status"] in {"success", "failed"} or time.monotonic() >= deadline:
                    return job
                time.sleep(self.config.get("poll_seconds", 3))
