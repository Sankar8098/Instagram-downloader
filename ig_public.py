"""Fetch public post metadata, with no Instagram account or user cookies."""
import asyncio
import json
import os
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

import aiohttp


def _urls(node):
    versions = sorted(node.get("video_versions") or [], key=lambda v: v.get("width") or 0, reverse=True)
    urls = [node.get("video_url"), *(v.get("url") for v in versions)]
    return list(dict.fromkeys(u for u in urls if u))


def _dash_audio(node):
    xml = node.get("video_dash_manifest") or (node.get("dash_info") or {}).get("video_dash_manifest")
    if not xml or len(xml) > 2_000_000 or "<!DOCTYPE" in xml:
        return None
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    for group in root.findall(".//{*}AdaptationSet"):
        for rep in group.findall("{*}Representation"):
            attrs = {**group.attrib, **rep.attrib}
            if attrs.get("mimeType") == "audio/mp4" or attrs.get("contentType") == "audio":
                return rep.findtext("{*}BaseURL")
    return None


def parse(payload, code, limit):
    data = payload.get("data") or {}
    items = (data.get("xdt_api__v1__media__shortcode__web_info") or {}).get("items") or []
    post = items[0] if items else data.get("xdt_shortcode_media")
    if not post or (post.get("shortcode") or post.get("code") or code) != code:
        return None
    edges = (post.get("edge_sidecar_to_children") or {}).get("edges") or []
    nodes = post.get("carousel_media") or [e["node"] for e in edges] or [post]
    media = []
    for node in nodes[:limit]:
        videos = _urls(node)
        if node.get("is_video") or node.get("media_type") == 2 or videos:
            if not videos:
                return None
            media.append(("video", videos, _dash_audio(node)))
        else:
            photos = (node.get("image_versions2") or {}).get("candidates") or []
            images = node.get("display_resources") or []
            photo = (photos[0]["url"] if photos else images[-1]["src"] if images else node.get("display_url"))
            if not photo:
                return None
            media.append(("photo", [photo], None))
    captions = (post.get("edge_media_to_caption") or {}).get("edges") or []
    meta = {
        "username": (post.get("owner") or post.get("user") or {}).get("username"),
        "description": captions[0]["node"]["text"] if captions else (post.get("caption") or {}).get("text"),
        "likes": post.get("like_count") or (post.get("edge_media_preview_like") or {}).get("count"),
        "comments": post.get("comment_count") or (post.get("edge_media_to_comment") or {}).get("count"),
    }
    return media, meta


def session():
    connector = None
    proxy = os.getenv("WARP_PROXY_URL")
    if proxy:
        from aiohttp_socks import ProxyConnector
        connector = ProxyConnector.from_url(proxy)
    return aiohttp.ClientSession(connector=connector, timeout=aiohttp.ClientTimeout(total=45),
                                 headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"})


async def lookup(client, url, code, limit):
    async with client.get(url, allow_redirects=False, timeout=7) as response:
        if response.status in (401, 403, 429):
            return None
        csrf = response.cookies.get("csrftoken")
    headers = {"Referer": url, "X-IG-App-ID": "1217981644879628"}
    if csrf:
        headers["X-CSRFToken"] = csrf.value
    for doc in ("27128499623469141", "8845758582119845"):
        variables = {"shortcode": code}
        if doc == "27128499623469141":
            variables["__relay_internal__pv__PolarisAIGMMediaWebLabelEnabledrelayprovider"] = False
        else:
            variables.update(fetch_tagged_user_count=None, hoisted_comment_id=None, hoisted_reply_id=None)
        params = {"doc_id": doc, "variables": json.dumps(variables, separators=(",", ":")), "server_timestamps": "true"}
        async with client.get("https://www.instagram.com/graphql/query", params=params, headers=headers,
                              allow_redirects=False, timeout=9) as response:
            if response.status in (401, 403, 429):
                print(f"GraphQL unavailable: HTTP {response.status}")
                return None
            if response.status != 200 or response.content_type != "application/json":
                continue
            result = parse(await response.json(), code, limit)
            if result:
                return result
    return None


async def save(client, url, target, limit, progress, label):
    for attempt in range(3):
        try:
            return await _save_once(client, url, target, limit, progress, label)
        except (aiohttp.ClientConnectionError, aiohttp.ClientPayloadError, asyncio.TimeoutError):
            if attempt == 2:
                raise
            await asyncio.sleep(attempt + 1)


async def _save_once(client, url, target, limit, progress, label):
    dest = urlsplit(url)
    if dest.scheme != "https" or not (dest.hostname or "").endswith((".cdninstagram.com", ".fbcdn.net", ".instagram.com")):
        raise ValueError("Unexpected media host")
    async with client.get(url, headers={"Referer": "https://www.instagram.com/"}, allow_redirects=False) as r:
        if r.status != 200 or (r.content_type.split("/")[0] not in ("video", "audio", "image") and r.content_type != "application/octet-stream"):
            raise ValueError("Invalid media response")
        total = r.content_length or 0
        if total > limit:
            raise ValueError("Oversize media")
        with target.open("wb") as out:
            async for block in r.content.iter_chunked(256 * 1024):
                if out.tell() + len(block) > limit:
                    raise ValueError("Oversize media")
                out.write(block)
                if progress and total:
                    await progress(label, out.tell(), total)
            if not out.tell():
                raise ValueError("Empty media")
