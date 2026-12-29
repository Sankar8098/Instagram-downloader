"""Offline tests for the public Reel and carousel paths."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
from tempfile import TemporaryDirectory

os.environ.setdefault("API_ID", "1")
import ig_public
import instagram
import riad_azz


class ReelTests(unittest.IsolatedAsyncioTestCase):
    url = "https://www.instagram.com/reel/abc/"

    async def test_original_query_and_alternate_path(self):
        post = {"shortcode": "abc", "is_video": True, "video_url": "video",
                "edge_media_to_caption": {"edges": [{"node": {"text": "caption"}}]}}
        with patch.object(riad_azz, "_graphql_query", AsyncMock(side_effect=[
            {}, {"data": {"xdt_shortcode_media": post}}
        ])) as query:
            items, meta = await ig_public.lookup(None, self.url, "abc", 10)
        self.assertEqual([c.args[2] for c in query.await_args_list], ["reel", "p"])
        self.assertEqual(items, [("video", ["video"], None)])
        self.assertEqual(meta["description"], "caption")

    async def test_manifest_and_post_identity(self):
        post = {"code": "abc", "media_type": 2, "video_versions": [{"url": "video"}],
                "video_dash_manifest": '<MPD><Period><AdaptationSet contentType="audio">'
                '<Representation><BaseURL>track</BaseURL></Representation>'
                '</AdaptationSet></Period></MPD>'}
        payload = {"data": {"xdt_api__v1__media__shortcode__web_info": {"items": [post]}}}
        with patch.object(riad_azz, "_graphql_query", AsyncMock(return_value=payload)):
            items, _ = await ig_public.lookup(None, self.url, "abc", 10)
            self.assertEqual(items, [("video", ["video"], "track")])
            self.assertIsNone(await ig_public.lookup(None, self.url, "other", 10))

    async def test_unauthorized_falls_back_to_ipv4(self):
        from aiohttp import ClientResponseError
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def mock_run(*cmd, **kwargs):
                self.assertIn("--force-ipv4", cmd)
                self.assertIn("bv+ba", cmd)
                (root / "media" / "clip.mp4").touch()
                return 0, "", ""
            with patch.object(riad_azz, "_graphql_query", AsyncMock(side_effect=ClientResponseError(None, (), status=401))) as query, \
                 patch.object(instagram, "_run", AsyncMock(side_effect=mock_run)), \
                 patch.object(instagram, "_audio_codec", AsyncMock(return_value="aac")):
                files = await instagram.download(self.url, root)
                self.assertEqual(files[0].name, "clip.mp4")
                query.assert_awaited_once()

    async def test_silent_is_opt_in(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            async def direct(url, folder, progress):
                file = folder / "video.mp4"
                file.touch()
                return [file]
            with patch.object(instagram, "_graphql_download", direct), \
                 patch.object(instagram, "_audio_codec", AsyncMock(return_value="")), \
                 patch.object(instagram, "_commands", return_value=[]):
                with self.assertRaises(instagram.DownloadError):
                    await instagram.download(self.url, root)
                files = await instagram.download(self.url, root, allow_silent=True)
                self.assertTrue(files[0].exists())
