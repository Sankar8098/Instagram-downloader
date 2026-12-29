import asyncio
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

os.environ.setdefault("API_ID", "1")
import reel_engine as engine
import instagram


def fixture(blocked):
    item = {"shortcode": "abc", "is_video": True, "video_url": "https://fake.cdninstagram.com/test"}
    data = {"context": {"shortcode": "abc", "copyright_blocked": blocked},
            "gql_data": {"shortcode_media": item}}
    return json.dumps({"contextJSON": json.dumps(data)})


class EngineTests(unittest.IsolatedAsyncioTestCase):
    def test_identity(self):
        self.assertIsNone(engine.parse_embed(fixture(False), "xyz"))
        self.assertTrue(engine.parse_embed(fixture(False), "abc")["is_video"])
        with self.assertRaises(engine.EmbedUnavailable):
            engine.parse_embed(fixture(True), "abc")

    async def test_local_pair_and_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video, audio, result = [root / name for name in ("test.mp4", "test.wav", "out.mp4")]
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=96x96:d=2",
                            "-c:v", "libx264", str(video)], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=0.5",
                            str(audio)], check=True)
            self.assertFalse(await engine.verified(video))
            await engine.prepare_upload(video, audio, result)
            self.assertTrue(await engine.verified(result))
            self.assertGreater(await instagram._stream_duration(result, "v:0"), 1.9)
            async def save(client, url, target, *args):
                target.write_bytes(result.read_bytes())
            with patch.object(engine, "read_embed", AsyncMock(return_value=engine.parse_embed(fixture(False), "abc"))), \
                 patch.object(engine.ig_public, "save", save):
                files = await engine.download("https://www.instagram.com/reel/abc/", root)
                self.assertEqual(await instagram._audio_codec(files[0]), "aac")
