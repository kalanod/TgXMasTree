import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main

from app.services.video import prepare_video


def frame_values(video: Path) -> bytes:
    return subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(video), "-vf", "scale=1:1",
        "-pix_fmt", "gray", "-f", "rawvideo", "-",
    ])


class BoomerangTest(TestCase):
    def test_reverse_leg_does_not_duplicate_the_endpoints(self):
        for shades in ((45,), (48, 196), (30, 75, 120, 166, 218)):
            with self.subTest(shades=shades), TemporaryDirectory() as work:
                root = Path(work)
                raw = root / "input.rgb"
                raw.write_bytes(b"".join(bytes([shade]) * (64 * 64 * 3) for shade in shades))
                source = root / "source.mp4"
                subprocess.run([
                    "ffmpeg", "-v", "error", "-f", "rawvideo", "-pixel_format", "rgb24",
                    "-video_size", "64x64", "-framerate", "24", "-i", str(raw), "-pix_fmt", "yuv420p",
                    "-c:v", "libx264", str(source),
                ], check=True)
                forward, loop, poster = prepare_video(source)
                samples = frame_values(forward)
                expected = samples + samples[1:-1][::-1]
                actual = frame_values(loop)
                self.assertEqual(len(samples), len(shades))
                self.assertEqual(len(actual), len(expected))
                self.assertTrue(all(abs(a - b) <= 3 for a, b in zip(actual, expected)), (actual, expected))
                self.assertTrue(poster.stat().st_size)


if __name__ == "__main__":
    main()
