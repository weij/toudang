"""下载模块：把抖音分享链接解析成视频文件；也支持导入本地视频兜底。"""
import http.cookiejar
import json
import shutil
import time
from pathlib import Path

import requests
import yt_dlp

from config import WORKS_DIR

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
COOKIE_FILE = WORKS_DIR / ".cookies.txt"
COOKIE_TTL = 6 * 3600  # 匿名 Cookie 有效期，过期重新预热


def _warm_cookies(link: str) -> Path:
    """预热抖音匿名 Cookie（__ac_nonce + ttwid），写成 Netscape 格式供 yt-dlp 使用。

    抖音要求带 Cookie 访问（未登录即可）。先访问主页拿 __ac_nonce，
    再跟随分享链接重定向拿 ttwid；Cookie 文件未过期时直接复用。
    """
    WORKS_DIR.mkdir(parents=True, exist_ok=True)
    if COOKIE_FILE.exists() and time.time() - COOKIE_FILE.stat().st_mtime < COOKIE_TTL:
        return COOKIE_FILE
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Referer": "https://www.douyin.com/"})
    s.get("https://www.douyin.com/", timeout=20)
    s.get(link, timeout=20)
    jar = http.cookiejar.MozillaCookieJar(COOKIE_FILE)
    for c in s.cookies:
        c.expires = time.time() + COOKIE_TTL
        jar.set_cookie(c)
    jar.save(ignore_discard=True, ignore_expires=True)
    return COOKIE_FILE


def _ydl_opts(link: str, workdir: Path) -> dict:
    return {
        "outtmpl": str(workdir / "video.%(ext)s"),
        "format": "mp4/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 3,
        "cookiefile": str(_warm_cookies(link)),
        "http_headers": {"User-Agent": UA, "Referer": "https://www.douyin.com/"},
    }


def _resolve_workdir(link: str, workdir: Path | None, opts: dict) -> Path:
    if workdir is not None:
        return workdir
    # 先探测视频 ID，用作 works/ 下的目录名
    probe = {k: v for k, v in opts.items() if k != "outtmpl"}
    with yt_dlp.YoutubeDL(probe) as ydl:
        info = ydl.extract_info(link, download=False)
    video_id = info.get("id") or "unknown"
    return WORKS_DIR / video_id


def download(link: str, workdir: Path | None = None):
    """下载视频并写 meta.json，返回 (workdir, meta)。"""
    workdir = _resolve_workdir(link, workdir, _ydl_opts(link, Path("_")))
    workdir.mkdir(parents=True, exist_ok=True)
    opts = _ydl_opts(link, workdir)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(link, download=True)

    video_path = workdir / f"video.{info.get('ext') or 'mp4'}"
    if not video_path.exists():
        candidates = sorted(workdir.glob("video.*"))
        if not candidates:
            raise FileNotFoundError(f"下载完成但未找到视频文件：{workdir}")
        video_path = candidates[0]

    meta = {
        "video_id": info.get("id"),
        "title": info.get("title") or "",
        "uploader": info.get("uploader") or info.get("creator") or info.get("channel") or "",
        "url": info.get("webpage_url") or link,
        "duration": info.get("duration"),
        "video_path": video_path.name,
    }
    (workdir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return workdir, meta


def import_local(file: str, work_id: str):
    """把本地视频文件复制进 works/<work_id>/ 作为流水线输入（下载失败时的兜底）。"""
    src = Path(file)
    if not src.exists():
        raise FileNotFoundError(f"本地视频不存在：{src}")
    workdir = WORKS_DIR / work_id
    workdir.mkdir(parents=True, exist_ok=True)
    dest = workdir / f"video{src.suffix.lower() or '.mp4'}"
    shutil.copyfile(src, dest)
    meta = {
        "video_id": work_id,
        "title": src.stem,
        "uploader": "",
        "url": "",
        "video_path": dest.name,
    }
    (workdir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return workdir, meta
