"""Public Instagram embed reader and local media verification for Insta Thozhan."""
import asyncio
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import ig_public
import instagram
import config


class EmbedUnavailable(Exception):
    """Instagram explicitly withheld playback from this embed."""


def parse_embed(html, shortcode):
    decoder = json.JSONDecoder()
    for match in re.finditer(r'"contextJSON"\s*:\s*', html):
        try:
            encoded, _ = decoder.raw_decode(html, match.end())
            data = json.loads(encoded) if isinstance(encoded, str) else encoded
            context = data.get("context") or {}
            item = (data.get("gql_data") or {}).get("shortcode_media") or {}
            if (item.get("shortcode") or context.get("shortcode")) != shortcode:
                continue
            if context.get("shortcode", shortcode) != shortcode:
                continue
            if context.get("copyright_blocked") is True:
                raise EmbedUnavailable()
            if not item.get("is_video") or not item.get("video_url"):
                continue
            return item
        except (ValueError, TypeError, AttributeError):
            continue


async def read_embed(client, code):
    url = f"https://www.instagram.com/p/{code}/embed/captioned/"
    async with client.get(url, headers={"User-Agent": "Mozilla/5.0"},
                          timeout=10, allow_redirects=False) as response:
        if response.status != 200:
            return None
        body = bytearray()
        async for chunk in response.content.iter_chunked(65536):
            body.extend(chunk)
            if len(body) > 4 * 1024 * 1024:
                return None
        return parse_embed(body.decode("utf8", "replace"), code)


async def verified(path):
    """Require a decodable video and at least one audio frame, not just a file extension."""
    code, _, _ = await instagram._run(
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file,pipe",
        "-i", str(path), "-map", "0:v:0", "-map", "0:a:0", "-t", "2",
        "-abort_on", "empty_output_stream", "-f", "null", "-", timeout=25,
    )
    return code == 0


async def download(url, folder, progress=None, *, allow_silent=False):
    if "/share/" in url:
        url = await asyncio.to_thread(instagram._resolve_share, url)
    match = re.fullmatch(r"/(?:[\w.]+/)?reels?/([\w-]+)/?", urlsplit(url).path)
    if not match or allow_silent:
        return await instagram.download(url, folder, progress, allow_silent=allow_silent)

    code = match[1]
    media = folder / "media"
    media.mkdir(exist_ok=True)
    try:
        async with ig_public.session() as client:
            node = await read_embed(client, code)
            if node:
                path = media / "reel.mp4"
                await ig_public.save(client, node["video_url"], path, config.MAX_FILE_SIZE,
                                     progress, "📥 ரீலைப் பதிவிறக்குகிறேன்")
                if await verified(path):
                    edges = (node.get("edge_media_to_caption") or {}).get("edges") or []
                    meta = {"username": (node.get("owner") or {}).get("username"),
                            "description": edges[0]["node"].get("text") if edges else "",
                            "likes": (node.get("edge_liked_by") or {}).get("count"),
                            "comments": (node.get("edge_media_to_comment") or {}).get("count")}
                    (media / "post.json").write_text(json.dumps(meta), encoding="utf8")
                    print("Reel: embedded MP4 audio and video decoded")
                    return [path]
    except EmbedUnavailable:
        raise instagram.DownloadError(
            "இந்த ரீலின் வெளிப்புறப் பிளேபேக்கை Instagram பதிப்புரிமை காரணமாகக் கட்டுப்படுத்தியுள்ளது. "
            "அசல் வீடியோ உங்களிடம் இருந்தால் தனிப்பட்ட அரட்டையில் /fix பயன்படுத்துங்கள். "
            "தனி ஆடியோ இருந்தால் /merge பயன்படுத்துங்கள்."
        ) from None
    except Exception as exc:
        print(f"Embed unavailable: {type(exc).__name__}")

    files = await instagram.download(url, folder, progress)
    if len(files) == 1 and files[0].suffix.lower() in instagram.VIDEO_EXT:
        if not await verified(files[0]):
            raise instagram.DownloadError("வீடியோ அல்லது ஆடியோவை இயக்க முடியவில்லை. அசல் கோப்புடன் /fix பயன்படுத்துங்கள்.")
    return files


async def prepare_upload(video: Path, audio: Path | None, output: Path):
    """Convert an explicitly supplied local file or pair. Never use remote inputs."""
    limits = ["-protocol_whitelist", "file,pipe", "-format_whitelist",
              "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mp3,aac,wav,ogg,flac"]
    args = ["ffmpeg", "-nostdin", "-v", "error", "-y", *limits, "-i", str(video)]
    if audio:
        args.extend([*limits, "-i", str(audio)])
    args += ["-map", "0:v:0", "-map", "1:a:0" if audio else "0:a:0",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-map_metadata", "-1"]
    if audio:
        args += ["-af", "apad", "-shortest"]
    _, codec, _ = await instagram._run(
        "ffprobe", "-v", "error", *limits, "-select_streams", "v:0", "-show_entries",
        "stream=codec_name", "-of", "csv=p=0", str(video), timeout=20,
    )
    options_list = [["-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]]
    if codec.strip() == "h264":
        options_list.insert(0, ["-c:v", "copy"])
    for options in options_list:
        code, _, err = await instagram._run(*args, *options, str(output), timeout=240)
        if code == 0 and await verified(output):
            return
        if "matches no streams" in err:
            break
    raise instagram.DownloadError("வீடியோவும் ஆடியோவும் தேவை. தனி ஆடியோவைச் சேர்க்க /merge பயன்படுத்துங்கள்.")
