"""Instagram media downloader - sirf public post/reel (yt-dlp + gallery-dl + ffmpeg)."""
import asyncio
import base64
import json
import re
import shutil
import sys
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlsplit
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
        # Prefer explicit separate streams over a video-only URL marked as muxed.
        "-f", "bv+ba" if shutil.which("ffmpeg") else "b",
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
    commands = [ytdlp]
    if "/reel" in url and shutil.which("ffmpeg"):
        # Some Instagram responses omit the audio rendition on one address family.
        commands.insert(0, ytdlp[:-1] + ["--force-ipv4", url])
    if shutil.which("ffmpeg"):
        combined = ytdlp.copy()
        combined[combined.index("-f") + 1] = "b[ext=mp4]/b"
        commands.append(combined)
    # gallery-dl can also request Instagram's progressive MP4 instead of DASH.
    merged = gallery[:-1] + ["-o", "extractor.instagram.videos=merged", url]
    return [gallery, merged, *commands] if "/p/" in url else [*commands, gallery, merged]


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


def _resolve_share(url: str) -> str:
    """Resolve only Instagram's first redirect; never fetch an arbitrary target."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    try:
        opener = urllib.request.build_opener(NoRedirect)
        with opener.open(url, timeout=10):
            return url
    except urllib.error.HTTPError as response:
        with response:
            target = urlsplit(response.headers.get("Location", ""))
        if target.scheme == "https" and target.hostname in ("www.instagram.com", "instagram.com"):
            match = re.fullmatch(r"/(?:[\w.]+/)?(reels?|p|tv)/([\w-]+)/?", target.path)
            if match:
                return f"https://www.instagram.com/{match[1]}/{match[2]}/"
    except (OSError, ValueError):
        pass
    return url


def _page_audio(url: str, track: str, *, simulate=False):
    """Use the public post HTML when the normal API response omits DASH audio."""
    from yt_dlp import YoutubeDL
    from yt_dlp.extractor.instagram import InstagramIE

    # Keep this extractor isolated from other downloads and the default client.
    class PublicPageIE(InstagramIE):
        _can_impersonate = False

    options = {
        "format": "ba[acodec^=mp4a]/ba/b[ext=mp4]",
        "outtmpl": track, "noplaylist": True, "quiet": True,
        "socket_timeout": 15, "retries": 1, "simulate": simulate,
    }
    with YoutubeDL(options, auto_init=False) as ydl:
        ydl.add_info_extractor(PublicPageIE())
        return ydl.extract_info(url, download=not simulate)


def _failure_reason(err: str) -> str:
    # Log categories only. CDN URLs and query strings can contain credentials.
    for reason in ("HTTP Error 403", "HTTP Error 429", "Requested format is not available",
                   "login page", "empty media response", "timed out", "No such file",
                   "Unable to download", "SSL", "ffmpeg"):
        if reason.lower() in err.lower():
            return reason
    return "unclassified"


def _alternate_formats(video: Path, url: str):
    """Try distinct renditions from this Reel's saved metadata, not a fresh post lookup."""
    infos = list(video.parent.glob("*.info.json"))
    if len(infos) != 1:
        return
    try:
        info = json.loads(infos[0].read_text(encoding="utf8"))
    except (OSError, ValueError):
        return
    if info.get("id") != urlsplit(url).path.rstrip("/").split("/")[-1]:
        return

    choices = []
    seen = set()
    for fmt in info.get("formats") or []:
        source = fmt.get("url")
        fid = str(fmt.get("format_id", ""))
        if not source or source == info.get("url") or fid == str(info.get("format_id")):
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", fid) or fmt.get("ext") not in ("mp4", "m4a"):
            continue
        parts = urlsplit(source)
        if parts.path in seen or fmt.get("acodec") == "none":
            continue
        # Some Instagram video_versions have no codec fields, even for bare DASH.
        tag = ""
        try:
            encoded = parse_qs(parts.query).get("efg", [""])[0]
            tag = json.loads(base64.urlsafe_b64decode(encoded + "===")).get("vencode_tag") or ""
        except (ValueError, AttributeError):
            pass
        if fmt.get("vcodec") == "none" or fmt.get("ext") == "m4a" or "audio" in tag:
            rank = 0
        elif "progressive" in tag or fmt.get("acodec"):
            rank = 1
        elif fid.startswith("dash-") or ".dash_" in tag:
            continue
        else:
            rank = 2
        choices.append((rank, fid))
        seen.add(parts.path)
    print(f"Distinct alternate Reel formats: {len(choices)}")
    for _, fid in sorted(choices)[:3]:
        yield ["--load-info-json", str(infos[0]), "-f", fid]


async def _stream_duration(path: Path, stream: str) -> float:
    code, out, _ = await _run(
        "ffprobe", "-v", "error", "-select_streams", stream,
        "-show_entries", "stream=duration", "-of", "csv=p=0", str(path), timeout=20,
    )
    return _number(out.strip()) if not code else 0


async def _graphql_download(url, media, progress):
    import ig_public
    code = urlsplit(url).path.rstrip("/").split("/")[-1]
    files = []
    async with ig_public.session() as client:
        result = await ig_public.lookup(client, url, code, config.MAX_FILES)
        if not result:
            return []
        items, meta = result
        for index, (kind, urls, audio) in enumerate(items, 1):
            image = kind == "photo"
            target = media / (f"{index:03d}.jpg" if image else f"{index:03d}.mp4")
            label = f"📥 பதிவிறக்குகிறேன் {index}/{len(items)}"
            if image:
                await ig_public.save(client, urls[0], target, config.MAX_FILE_SIZE, progress, label)
                files.append(target)
                continue
            selected = None
            for option, src in enumerate(urls[:3]):
                candidate = media / f"{index:03d}_{option}.mp4"
                try:
                    await ig_public.save(client, src, candidate, config.MAX_FILE_SIZE, progress, label)
                    if not await _stream_duration(candidate, "v:0"):
                        continue
                    if await _audio_codec(candidate):
                        selected = candidate
                        break
                    if not target.exists():
                        candidate.replace(target)
                    if audio and target.exists() and option == 0:
                        track = media / f"{index:03d}.m4a"
                        await ig_public.save(client, audio, track, config.MAX_FILE_SIZE, progress,
                                             "📥 ஆடியோவைப் பதிவிறக்குகிறேன்")
                        muxed = media / f"{index:03d}_merged.mp4"
                        if await _mux_track(target, track, muxed):
                            selected = muxed
                            break
                except (OSError, ValueError, ig_public.aiohttp.ClientError):
                    continue
            if not selected and not target.exists():
                return []
            files.append(selected or target)
        (media / "post.json").write_text(json.dumps(meta), encoding="utf8")
        print(f"GraphQL: {len(files)} media files")
        return files


async def _mux_track(video, track, output):
    codec = await _audio_codec(track)
    if not codec:
        return False
    length = await _stream_duration(video, "v:0")
    duration = await _stream_duration(track, "a:0")
    if length and duration and abs(length - duration) > 0.75:
        return False
    code, _, _ = await _run(
        "ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(video), "-i", str(track),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a",
        "copy" if codec == "aac" else "aac", "-movflags", "+faststart", str(output), timeout=120,
    )
    return not code and await _audio_codec(output) == "aac"


async def _recover_reel(url: str, video: Path, folder: Path, on_line) -> Path | None:
    """Use only the audio rendition from this same single Reel."""
    track = folder / "source.m4a"
    output = video.with_name("recovered.mp4")
    try:
        attempts = [
            [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
             "--no-part", "--no-progress", "--retries", "1", "--socket-timeout", "12",
             "-o", str(track), *selector]
            for selector in _alternate_formats(video, url)
        ]
        attempts += [
            [sys.executable, str(Path(__file__).resolve()), "--page-audio", url, str(track)],
            [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
             "--force-ipv4", "-f", "ba", "-o", str(track), url],
            [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
             "-f", "ba", "-o", str(track), url],
        ]
        length = await _stream_duration(video, "v:0")
        for cmd in attempts:
            track.unlink(missing_ok=True)
            track.with_suffix(".m4a.part").unlink(missing_ok=True)
            try:
                code, _, err = await _run(*cmd, timeout=config.DOWNLOAD_TIMEOUT, on_line=on_line)
            except asyncio.TimeoutError:
                continue
            if not code and track.is_file() and await _audio_codec(track):
                audio_length = await _stream_duration(track, "a:0")
                if length and audio_length and abs(length - audio_length) > 0.75:
                    print("Skipping mismatched Reel audio duration")
                    continue
                break
            reason = _failure_reason(err) if code else "no usable audio stream"
            print(f"Reel audio attempt failed: {reason}")
        else:
            return None
        if await _mux_track(video, track, output):
            print("Recovered Reel audio and verified AAC")
            return output
    except (OSError, asyncio.TimeoutError):
        pass
    return None


async def download(url: str, folder: Path, progress=None, *, allow_silent=False) -> list[Path]:
    async def on_line(line: str):
        _, vcodec, *values = line.split("|")
        label = "ஆடியோவை" if vcodec == "none" else "வீடியோவை"
        if progress and len(values) == 4:
            await progress(f"📥 {label} பதிவிறக்குகிறேன்", *map(_number, values))

    if "/share/" in url:
        url = await asyncio.to_thread(_resolve_share, url)
    media = folder / "media"
    saved = folder / "fallback"
    best = None
    recovery_tried = False
    log = ""
    commands = ["graphql", *_commands(url, media)]
    if "/p/" in url:
        commands.append(None)  # Instaloader also handles mixed carousels.

    for cmd in commands:
        shutil.rmtree(media, ignore_errors=True)
        media.mkdir()
        if cmd == "graphql":
            try:
                files = await asyncio.wait_for(_graphql_download(url, media, progress), config.DOWNLOAD_TIMEOUT)
            except Exception as exc:
                print(f"GraphQL fallback: {type(exc).__name__}")
                continue
        elif cmd is None:
            files = await _download_public_post_media(url, media)
        else:
            try:
                code, _, err = await _run(*cmd, timeout=config.DOWNLOAD_TIMEOUT, on_line=on_line)
            except asyncio.TimeoutError:
                log += "\ntimeout"
                continue
            log += err[-1500:]
            if code:
                if "--force-ipv4" in cmd:
                    print("IPv4 Reel download failed:", _failure_reason(err))
                    continue
                print(f"{cmd[2]} failed (exit {code}): {_failure_reason(err)}")
                continue
            files = sorted(
                f for f in media.iterdir() if f.suffix.lower() in VIDEO_EXT | IMAGE_EXT
            )
        if not files:
            continue

        # Keep the whole post and its metadata together. yt-dlp may omit photos.
        videos = [f for f in files if f.suffix.lower() in VIDEO_EXT]
        with_audio = sum(bool(codec) for codec in await asyncio.gather(
            *(_audio_codec(f) for f in videos)
        ))
        if allow_silent and len(files) == 1 and videos and not with_audio:
            return files
        score = (len(files), with_audio, len(videos))
        if with_audio == len(videos) and (best is None or score > best[0]):
            if videos:
                method = "IPv4" if cmd and "--force-ipv4" in cmd else "standard"
                print(f"Verified audio on {with_audio} video(s), method={method}")
            return files
        if cmd != "graphql" and not with_audio and videos and not recovery_tried and len(files) == 1 and "/reel" in url:
            recovery_tried = True
            recovered = await _recover_reel(url, files[0], folder, on_line)
            if recovered:
                return [recovered]
        if best is not None and score <= best[0]:
            continue
        print("Missing audio stream, trying another Instagram format")
        shutil.rmtree(saved, ignore_errors=True)
        media.rename(saved)
        best = (score, files)

    if best is not None:
        # Keep complete carousels. Never pair a soundtrack with an arbitrary slide.
        shutil.rmtree(media, ignore_errors=True)
        saved.rename(media)
        if not allow_silent and len(best[1]) == 1 and "/reel" in url:
            raise DownloadError("Instagram வழங்கிய வீடியோவில் ஆடியோ இல்லை. ஒலியில்லாத வீடியோவைப் பெற /silent என்று டைப் செய்து ரீல் இணைப்பைச் சேர்க்கவும்.")
        return best[1]

    print(f"Download attempts exhausted: {_failure_reason(log)}")
    raise DownloadError(
        "பதிவிறக்க முடியவில்லை. பதிவு தனிப்பட்டதாக இருக்கலாம் அல்லது நீக்கப்பட்டிருக்கலாம். "
        "Instagram உள்நுழையச் சொல்லலாம். சிறிது நேரம் கழித்து மீண்டும் முயற்சி செய்யுங்கள்."
    )


async def _audio_codec(path: Path) -> str:
    try:
        code, out, _ = await _run(
            "ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(path), timeout=30,
        )
    except (FileNotFoundError, asyncio.TimeoutError) as exc:
        raise DownloadError("ஆடியோவைச் சரிபார்க்க முடியவில்லை. நிர்வாகி FFmpeg மற்றும் ffprobe அமைப்புகளைச் சரிபார்க்க வேண்டும்.") from exc
    return out.strip() if code == 0 else ""


async def ensure_audio(path: Path) -> Path:
    """Keep source audio, converting incompatible tracks to AAC for Telegram."""
    codec = await _audio_codec(path)
    if not codec or (codec == "aac" and path.suffix.lower() == ".mp4"):
        return path
    fixed = path.with_name(f"{path.stem}_audio.mp4")
    try:
        code, _, err = await _run(
            "ffmpeg", "-y", "-v", "error", "-i", str(path),
            "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy",
            "-c:a", "copy" if codec == "aac" else "aac",
            "-movflags", "+faststart", str(fixed), timeout=120,
        )
        if code == 0 and await _audio_codec(fixed) == "aac":
            return fixed
        print(f"Audio conversion failed: {err[-500:]}")
    except (FileNotFoundError, asyncio.TimeoutError) as exc:
        print(f"Audio conversion failed: {exc}")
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


if __name__ == "__main__" and len(sys.argv) == 4 and sys.argv[1] == "--page-audio":
    _page_audio(sys.argv[2], sys.argv[3])
