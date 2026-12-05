import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import httpx

from src.cli import load_config, main
from src.minimax_h3 import MiniMaxH3
from src.pipeline import Pipeline
from src.storage import read_json, write_json


class LocalH3Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        self.submissions = []
        self.finished = False
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                owner.submissions.append(payload)
                self.reply({"prompt_id": payload["prompt_id"]})

            def do_GET(self):
                if self.path.startswith("/history/"):
                    prompt_id = self.path.rsplit("/", 1)[-1]
                    self.reply({prompt_id: {"status": {"completed": True}, "outputs": {
                        "save": {"images": [{"type": "output", "filename": "local.mp4", "subfolder": "video"}]}
                    }}} if owner.finished else {})
                elif self.path == "/queue":
                    self.reply({"queue_running": [[0, owner.submissions[-1]["prompt_id"]]], "queue_pending": []})
                elif self.path.startswith("/view?"):
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"local-test-video-bytes")
                else:
                    self.send_error(404)

            def reply(self, data):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(data).encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.client = MiniMaxH3({"base_url": f"http://127.0.0.1:{self.server.server_port}", "timeout_seconds": 0})

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_native_http_resume_download_and_reuse_without_resubmitting(self):
        job = self.client.run("brass robot waves", self.out, "robot", 8)
        self.assertEqual(job["gen_status"], "querying")
        self.assertEqual(job["length"], 56)
        self.assertEqual(job["requested_duration"], 8)
        self.assertEqual(self.submissions[0]["prompt"]["condition"]["inputs"]["prompt"], "brass robot waves")
        self.assertIn("decode_audio", self.submissions[0]["prompt"])
        self.finished = True
        job = self.client.query(self.out)
        self.assertTrue(job["downloaded"])
        self.assertEqual(Path(job["videos"][0]).read_bytes(), b"local-test-video-bytes")
        with patch.object(self.client, "_request", side_effect=AssertionError("Completed work must survive server restart")):
            self.client.run("brass robot waves", self.out, "robot", 8)
        self.assertEqual(len(self.submissions), 1)
        with self.assertRaisesRegex(ValueError, "another request"):
            self.client.run("different robot", self.out, "robot", 8)
        self.assertEqual(len(self.submissions), 1)

    def test_lost_submit_response_keeps_id_and_does_not_submit_again(self):
        real_request = self.client._request

        def lose_response(method, endpoint, **kwargs):
            result = real_request(method, endpoint, **kwargs)
            if method == "POST":
                raise httpx.ReadTimeout("lost response")
            return result

        with patch.object(self.client, "_request", side_effect=lose_response):
            with self.assertRaises(httpx.ReadTimeout):
                self.client.run("robot", self.out, "robot", 2)
        saved = read_json(self.out / "job.json")
        self.assertEqual(saved["submit_id"], self.submissions[0]["prompt_id"])
        self.client.run("robot", self.out, "robot", 2)
        self.assertEqual(len(self.submissions), 1)

    def test_execution_error_is_saved(self):
        self.client.run("robot", self.out, "robot", 2)
        with patch.object(self.client, "_request", return_value={self.submissions[0]["prompt_id"]: {
            "status": {"completed": False, "messages": [["execution_error", {"exception_message": "OOM"}]]}}}):
            job = self.client.query(self.out)
        self.assertEqual(job["gen_status"], "failed")
        self.assertEqual(job["error"][0]["exception_message"], "OOM")


class ProviderTests(unittest.TestCase):
    def test_selection_plan_render_source_and_dry_run(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            config = load_config(root / "config.example.json")
            config["output_dir"] = folder
            pipeline = Pipeline(root / "projects/minimax-h3-local/project.json", config)
            self.assertEqual(pipeline.video_provider, "minimax_h3")
            with patch("httpx.Client") as http:
                pipeline.plan()
                plan = read_json(Path(folder) / "plan.json")["minimax_h3_tasks"][0]
                self.assertEqual((plan["backend"], plan["request"]["frames"]), ("tela", 56))
                http.assert_not_called()
            video = Path(folder) / "test.mp4"
            video.write_bytes(b"local output")
            scene = pipeline.project.scenes[0]
            write_json(Path(folder) / "minimax_h3/robot/job.json", {
                "gen_status": "success", "prompt": scene.visual, "videos": [str(video)]})
            self.assertEqual(pipeline.video("robot"), video)
            config["video_provider_override"] = "dreamina"
            self.assertEqual(pipeline.video_provider, "dreamina")
            with self.assertRaisesRegex(RuntimeError, "No dreamina"):
                pipeline.video("robot")
            config_file = Path(folder) / "config.json"
            write_json(config_file, config)
            for command in ("video", "image", "minimax", "poll", "run", "render"):
                with patch("sys.argv", ["cli", command, str(root / "projects/minimax-h3-local/project.json"),
                                        "--config", str(config_file), "--video-provider", "minimax_h3", "--dry-run"]):
                    with patch("httpx.Client") as http:
                        self.assertEqual(main(), 0)
                        http.assert_not_called()

    def test_reference_changes_and_invalid_inputs_fail_before_submission(self):
        with self.assertRaises(ValueError):
            MiniMaxH3({"base_url": "https://example.com"})
        with self.assertRaises(ValueError):
            MiniMaxH3({"width": 513}).plan("robot", Path("."), "r")
        with self.assertRaises(ValueError):
            MiniMaxH3({}).plan("robot", Path("."), "r", audio="voice.wav")
        with self.assertRaises(ValueError):
            MiniMaxH3({"last_frame": "last.png"}).plan("robot", Path("."), "r")


if __name__ == "__main__":
    unittest.main()
