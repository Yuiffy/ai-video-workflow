from fractions import Fraction
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from src.video_enhance import check_decode_timing, enhance_video, read_frame, video_spec


class EnhancementTests(unittest.TestCase):
    def spec(self, **changes):
        return {"streams": [{"codec_type": "video", "width": 512, "height": 288,
                             "avg_frame_rate": "24000/1001", "r_frame_rate": "24000/1001", **changes}]}

    def test_preserves_rational_fps_and_rejects_hdr_vfr_or_rotated_inputs(self):
        self.assertEqual(video_spec(self.spec()), (512, 288, Fraction(24000, 1001)))
        for changes in ({"color_transfer": "smpte2084"}, {"color_transfer": "arib-std-b67"},
                        {"avg_frame_rate": "17/1"}, {"side_data_list": [{"rotation": -90}]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                video_spec(self.spec(**changes))

    def test_partial_pipe_reads_are_assembled_but_incomplete_frames_fail(self):
        class ShortPipe(BytesIO):
            def read(self, size):
                return super().read(min(2, size))
        pipe = ShortPipe(b"123456")
        self.assertEqual(read_frame(pipe, 6), b"123456")
        self.assertIsNone(read_frame(pipe, 6))
        with self.assertRaises(RuntimeError):
            read_frame(BytesIO(b"123"), 6)

    def test_packet_timestamps_detect_vfr_even_when_average_equals_nominal_fps(self):
        def lines(stamps):
            return ["config in time_base: 1/24000, frame_rate: 24/1", *[
                f"n: {index:5d} pts: {stamp:8d} pts_time:ignored" for index, stamp in enumerate(stamps)]]
        check_decode_timing(lines([0, 1000, 2000]), Fraction(24), 3)
        for stamps in ([0, 500, 2000], [1000, 2000, 3000]):
            with self.assertRaises(ValueError):
                check_decode_timing(lines(stamps), Fraction(24), 3)

    def test_original_existing_output_and_invalid_parameters_fail_before_gpu_import(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            source.write_bytes(b"preserve me")
            for output, options in ((source, {}), (Path(directory) / "out.mp4", {"width": 1919}),
                                    (Path(directory) / "out.mp4", {"denoise": float("nan")})):
                with self.subTest(options=options), self.assertRaises(ValueError):
                    enhance_video(source, output, **options)
            self.assertEqual(source.read_bytes(), b"preserve me")


if __name__ == "__main__":
    unittest.main()
