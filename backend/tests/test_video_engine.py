"""Offline tests for the FFmpeg video assembly engine (no FFmpeg required)."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import video_engine


class VideoEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.image = self.root / "cover.jpg"
        self.audio = self.root / "song.mp3"
        self.image.write_bytes(b"fake-image")
        self.audio.write_bytes(b"fake-audio")

    def tearDown(self):
        self.temp.cleanup()

    def test_render_uses_one_still_frame_and_maps_original_audio(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if command[0] == "ffprobe":
                return subprocess.CompletedProcess(command, 0, stdout="2.0\n", stderr="")
            Path(command[-1]).write_bytes(b"fake-mp4")
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        output = self.root / "result.mp4"
        with patch.object(video_engine.shutil, "which", side_effect=lambda name: name), \
             patch.object(video_engine.subprocess, "run", side_effect=fake_run):
            result = video_engine.render_music_video(
                [self.image], self.audio, output, resolution="720p", style="cinematic"
            )

        self.assertEqual(result, output)
        self.assertTrue(output.is_file())
        ffmpeg = calls[1]
        image_input = ffmpeg.index(str(self.image))
        self.assertEqual(ffmpeg[image_input - 7:image_input],
                         ["-loop", "1", "-framerate", "1", "-t", "1", "-i"])
        self.assertIn("d=50", ffmpeg[ffmpeg.index("-filter_complex") + 1])
        audio_map = ffmpeg.index("-map")
        self.assertEqual(ffmpeg[audio_map + 1], "[vout]")
        self.assertEqual(ffmpeg[audio_map + 3], "1:a:0")
        self.assertIn("libx264", ffmpeg)

    def test_probe_duration_rejects_ffprobe_failure_as_domain_error(self):
        with patch.object(video_engine.shutil, "which", return_value="ffprobe"), \
             patch.object(video_engine.subprocess, "run",
                          side_effect=subprocess.CalledProcessError(1, ["ffprobe"])):
            with self.assertRaises(video_engine.VideoEngineError):
                video_engine.probe_duration(self.audio)

    def test_probe_duration_rejects_audio_over_five_minutes(self):
        completed = subprocess.CompletedProcess(["ffprobe"], 0, stdout="301", stderr="")
        with patch.object(video_engine.shutil, "which", return_value="ffprobe"), \
             patch.object(video_engine.subprocess, "run", return_value=completed):
            with self.assertRaises(video_engine.VideoEngineError):
                video_engine.probe_duration(self.audio)

    def test_rejects_unsupported_image(self):
        invalid = self.root / "cover.gif"
        invalid.write_bytes(b"fake")
        with self.assertRaises(video_engine.VideoEngineError):
            video_engine.validate_inputs([invalid], self.audio)

    @unittest.skipUnless(video_engine.shutil.which("ffmpeg") and video_engine.shutil.which("ffprobe"),
                         "FFmpeg/FFprobe not installed")
    def test_real_ffmpeg_output_keeps_audio_and_duration(self):
        image = self.root / "real-cover.jpg"
        audio = self.root / "real-song.mp3"
        output = self.root / "real-video.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=640x360:d=1",
            "-frames:v", "1", str(image)
        ], check=True, capture_output=True, timeout=30)
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:a", "libmp3lame", str(audio)
        ], check=True, capture_output=True, timeout=30)

        video_engine.render_music_video([image], audio, output, resolution="720p")
        probe = subprocess.run([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(output)
        ], check=True, capture_output=True, text=True, timeout=30)
        duration = float(probe.stdout.strip())
        streams = subprocess.run([
            "ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=codec_name", "-of", "default=noprint_wrappers=1:nokey=1",
            str(output)
        ], check=True, capture_output=True, text=True, timeout=30)
        self.assertGreaterEqual(duration, 1.8)
        self.assertLessEqual(duration, 2.2)
        self.assertEqual(streams.stdout.strip(), "aac")


if __name__ == "__main__":
    unittest.main()
