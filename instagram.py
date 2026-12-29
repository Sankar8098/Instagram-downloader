"""Instagram media downloader - sirf public post/reel (yt-dlp + gallery-dl + ffmpeg)."""
import asyncio
import json
import re
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

import config

LINK_RE = re.compile(
    r"https?://(?:www\.)?instagram\.com/"
    r"(?:(?:[\w.]+/)?(?:p|reel|reels|tv)/[\w-]+"
    r"|share/(?:(?:p|reel)/)?[\w-]+)",
    re.IGNORECASE,
)

VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic"}


class DownloadError(Exception):
    pass


def find_link(text: str) -> str | None:
    match = LINK_RE.search(text or "")
    if not match:
        return None
    # Telegram text me URL ke baad punctuation aa sakti hai; extractor ko
    # canonical URL do taaki /p/<id>/media/ fallback consistently chale.
    return match.group(0).rstrip(".,!?;:)") + "/"


async def _run(*cmd: str, timeout: int, on_line=None) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )

    async def read_stdout() -> str:
        lines = []
        async for raw in proc.stdout:
            line = raw.decode(errors="ignore")
            if on_line and line.startswith("PROG|"):
                await on_line(line.strip())
            else:
                lines.append(line)
        return "".join(lines)

    try:
        out, err, _ = await asyncio.wait_for(
            asyncio.gather(read_stdout(), proc.stderr.read(), proc.wait()), timeout
        )
    except (asyncio.TimeoutError, asyncio.CancelledError):
        proc.kill()
        await proc.wait()
        raise
    return proc.returncode, out, err.decode(errors="ignore")


def _number(value: str) -> float:
    try:
        return float(value)
    except ValueError:
        return 0


def _commands(url: str, media: Path) -> list[list[str]]:
    ytdlp = [
        sys.executable, "-m", "yt_dlp", "--ignore-config",
        # pre-merged mp4 aksar 720p hota hai, isliye video + audio alag le kar merge
        # ffmpeg na ho to merge nahi hota (video bina audio = GIF), tab pre-merged file lo
        "-f", "bv*+ba/b" if shutil.which("ffmpeg") else "b",
        "-S", "res,vcodec:h264,br",
        "--merge-output-format", "mp4",
        "--newline",
        "--write-info-json", "--no-write-playlist-metafiles",
        "--progress-template",
        "download:PROG|%(info.vcodec)s|%(progress.downloaded_bytes)s|"
        "%(progress.total_bytes,progress.total_bytes_estimate)s|"
        "%(progress.speed)s|%(progress.eta)s",
        "-I", f"1:{config.MAX_FILES}",
        "-o", str(media / "%(autonumber)03d_%(id)s.%(ext)s"),
        url,
    ]
    gallery = [
        sys.executable, "-m", "gallery_dl", "--config-ignore",
        "-D", str(media),
        "--write-metadata",
        "-f", "{num:>03}_{media_id}.{extension}",
        "--range", f"1-{config.MAX_FILES}",
        url,
    ]
    # /p/ me photos/carousel ho sakte hain (yt-dlp photo download nahi karta)
    return [gallery, ytdlp] if "/p/" in url else [ytdlp, gallery]


def _post_media_url(url: str) -> str:
    """Public photo post ka original media redirect endpoint."""
    match = re.search(r"instagram\.com/(?:p|reel|reels)/([\w-]+)", url, re.I)
    if not match:
        raise ValueError("Instagram post shortcode nahi mila")
    return f"https://www.instagram.com/p/{match.group(1)}/media/?size=l"


async def _download_public_post_media(url: str, media: Path) -> list[Path]:
    """gallery-dl ke 401 hone par public post ke saare carousel items laaye."""
    def get_urls() -> list[tuple[int, str, bool]]:
        # Instaloader Instagram ke current GraphQL response ko parse karta hai
        # aur anonymous public carousel me bhi sidecar ke 14 items de sakta hai.
        import instaloader

        shortcode = re.search(r"/(?:p|reel|reels)/([\w-]+)", url, re.I).group(1)
        loader = instaloader.Instaloader(
            download_pictures=False, download_videos=False, quiet=True
        )
        post = instaloader.Post.from_shortcode(loader.context, shortcode)
        try:  # caption ke liye details; na mile to download na ruke
            details = {"username": post.owner_username, "description": post.caption,
                       "likes": post.likes, "comments": post.comments}
            (media / "post.json").write_text(json.dumps(details), encoding="utf-8")
        except Exception as error:
            print(f"post details failed: {error}")
        if post.typename == "GraphSidecar":
            nodes = list(post.get_sidecar_nodes())[:config.MAX_FILES]
        else:
            nodes = [post]
        return [
            (i, node.video_url if node.is_video else node.display_url, node.is_video)
            for i, node in enumerate(nodes, 1)
        ]

    def fetch(item: tuple[int, str, bool]) -> Path | None:
        number, media_url, is_video = item
        try:
            request = urllib.request.Request(
                media_url,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; InstagramDownloader/1.0)",
                    "Accept": "video/*,image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                },
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                content_type = response.headers.get_content_type()
                if is_video or content_type.startswith("video/"):
                    extension = ".mp4"
                else:
                    extension = {
                        "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
                    }.get(content_type, ".jpg")
                target = media / f"{number:03d}_carousel{extension}"
                target.write_bytes(response.read(200 * 1024 * 1024))
                return target
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return None

    try:
        items = await asyncio.to_thread(get_urls)
        # CDN downloads parallel rakhe gaye hain, lekin Instagram metadata call
        # sirf ek baar hota hai. Output number ke order me return hoga.
        files = await asyncio.gather(*(asyncio.to_thread(fetch, item) for item in items))
        return [path for path in files if path is not None]
    except Exception as error:
        print(f"public carousel fallback failed: {error}")
        return []


def read_meta(media: Path) -> dict:
    """yt-dlp / gallery-dl ki JSON file se post ki details."""
    for file in sorted(media.glob("*.json")):
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            meta = {
                # yt-dlp me username "channel" hota hai, gallery-dl me "username"
                "username": data.get("username") or data.get("channel"),
                "text": data.get("description"),
                "likes": data.get("likes") or data.get("like_count"),
                "comments": data.get("comments") or data.get("comment_count"),
            }
            # comments kabhi list aati hai, sirf number lo
            for key in ("likes", "comments"):
                if not isinstance(meta[key], int):
                    meta[key] = 0
            if meta["username"] or meta["text"]:
                return meta
        except Exception as e:
            print(f"⚠️ metadata read failed: {e}")
    return {}


async def download(url: str, folder: Path, progress=None) -> list[Path]:
    async def on_line(line: str):
        _, vcodec, *values = line.split("|")
        label = "Audio" if vcodec == "none" else "Video"
        if progress and len(values) == 4:
            await progress(f"📥 Downloading {label}", *map(_number, values))

    media = folder / "media"
    log = ""
    for cmd in _commands(url, media):
        shutil.rmtree(media, ignore_errors=True)  # pichli adhuri files hatao
        media.mkdir()
        try:
            code, _, err = await _run(*cmd, timeout=config.DOWNLOAD_TIMEOUT, on_line=on_line)
        except asyncio.TimeoutError:
            log += "\ntimeout"
            continue
        log += err[-1500:]
        files = sorted(
            f for f in media.iterdir() if f.suffix.lower() in VIDEO_EXT | IMAGE_EXT
        )
        if files and code == 0:
            return files

    # Instagram ke anonymous API changes ki wajah se gallery-dl kabhi-kabhi
    # public photo post par 401 deta hai, jabki public media redirect available
    # rehta hai. Is fallback se single-image /p/ posts bhi download ho jaate hain.
    if "/p/" in url:
        shutil.rmtree(media, ignore_errors=True)
        media.mkdir()
        files = await _download_public_post_media(url, media)
        if files:
            return files

    print(f"download failed for {url}:\n{log}")
    raise DownloadError(
        "Download nahi ho paya. Post private/delete ho sakta hai, "
        "ya Instagram ne bina login access rok diya hai. Thodi der baad try karo."
    )


async def ensure_audio(path: Path) -> Path:
    """Bina audio wali video ko Telegram GIF bana deta hai, isliye silent audio jodo."""
    try:
        code, out, _ = await _run(
            "ffprobe", "-v", "error", "-select_streams", "a",
            "-show_entries", "stream=index", "-of", "csv=p=0", str(path), timeout=30,
        )
        if code != 0 or out.strip():
            return path
        fixed = path.with_name(f"{path.stem}_audio.mp4")
        code, _, err = await _run(
            "ffmpeg", "-y", "-v", "error", "-i", str(path),
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
            "-shortest", "-movflags", "+faststart", str(fixed), timeout=120,
        )
        if code == 0:
            return fixed
        print(f"⚠️ silent audio add failed: {err[-500:]}")
    except FileNotFoundError:
        print("⚠️ ffmpeg/ffprobe nahi mila - Docker runtime use karo")
    except Exception as e:
        print(f"⚠️ ensure_audio failed: {e}")
    return path


async def video_info(path: Path) -> dict:
    """width, height, duration aur thumbnail (ffprobe / ffmpeg)."""
    info = {}
    try:
        _, out, _ = await _run(
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height:format=duration",
            "-of", "json", str(path), timeout=30,
        )
        data = json.loads(out)
        stream = data["streams"][0]
        info = {
            "width": stream["width"],
            "height": stream["height"],
            "duration": int(float(data["format"].get("duration", 0))),
        }
        thumb = path.with_suffix(".thumb.jpg")
        await _run(
            "ffmpeg", "-y", "-v", "error", "-i", str(path), "-frames:v", "1",
            "-vf", "scale=320:320:force_original_aspect_ratio=decrease",
            str(thumb), timeout=30,
        )
        if thumb.exists():
            info["thumb"] = str(thumb)
    except Exception as e:
        print(f"⚠️ video info failed: {e}")
    return info
