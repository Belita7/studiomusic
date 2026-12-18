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


if __name__ == "__main__":
    unittest.main()
