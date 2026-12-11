"""ASR 模块：视频抽音频 → 火山引擎大模型录音文件识别（极速版 flash 接口）。"""
import base64
import json
import subprocess
import uuid
from pathlib import Path

import requests

from config import asr_headers

ASR_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/recognize/flash"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 官方建议 base64 上传不超过 20MB


def extract_audio(video_path: Path, audio_path: Path) -> None:
    """ffmpeg 抽取 16kHz 单声道 mp3。"""
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(video_path), "-vn",
            "-ac", "1", "-ar", "16000", "-b:a", "64k",
            str(audio_path),
        ],
        check=True,
        capture_output=True,
    )


def _fmt(ms: int) -> str:
    total = ms // 1000
    return f"{total // 60:02d}:{total % 60:02d}"


def build_transcript(result: dict):
    """把识别结果整理成 (纯文本, 带时间戳文本)；每约 30 秒分一段便于 LLM 标注出处。"""
    utterances = (result or {}).get("utterances") or []
    plain_parts: list[str] = []
    ts_lines: list[str] = []
    seg_start: int | None = None
    seg_end = 0
    seg_texts: list[str] = []
    for utt in utterances:
        start = utt.get("start_time", 0)
        end = utt.get("end_time", 0)
        text = (utt.get("text") or "").strip()
        if not text:
            continue
        plain_parts.append(text)
        if seg_start is None:
            seg_start = start
        seg_end = end
        seg_texts.append(text)
        if end - seg_start >= 30_000:
            ts_lines.append(f"[{_fmt(seg_start)}-{_fmt(seg_end)}] {''.join(seg_texts)}")
            seg_start, seg_texts = None, []
    if seg_texts:
        ts_lines.append(f"[{_fmt(seg_start or 0)}-{_fmt(seg_end or 0)}] {''.join(seg_texts)}")
    return "".join(plain_parts), "\n".join(ts_lines)


def transcribe_audio(audio_path: Path) -> dict:
    """调火山极速版接口识别一个音频文件，返回完整响应 JSON。"""
    data = audio_path.read_bytes()
    if len(data) > MAX_UPLOAD_BYTES:
        raise RuntimeError(
            f"音频 {audio_path.name} 为 {len(data) / 1e6:.1f}MB，超过 base64 上传建议上限 20MB；"
            "请换更短的视频，或改用 audio.url 方式接入"
        )
    headers = asr_headers()
    headers["X-Api-Request-Id"] = str(uuid.uuid4())
    headers["X-Api-Sequence"] = "-1"
    payload = {
        "user": {"uid": headers.get("X-Api-Key") or headers.get("X-Api-App-Key") or "toudang"},
        "audio": {"data": base64.b64encode(data).decode("ascii")},
        "request": {
            "model_name": "bigmodel",
            "enable_itn": True,
            "enable_punc": True,
            "enable_ddc": True,
        },
    }
    resp = requests.post(ASR_URL, json=payload, headers=headers, timeout=600)
    code = resp.headers.get("X-Api-Status-Code")
    if code != "20000000":
        raise RuntimeError(
            f"火山 ASR 失败 code={code} msg={resp.headers.get('X-Api-Message')} "
            f"logid={resp.headers.get('X-Tt-Logid')}"
        )
    return resp.json()


def transcribe_video(workdir: Path, force: bool = False) -> Path:
    """对 workdir 里的视频跑完整转写，落盘 transcript.txt 与 asr_raw.json。"""
    videos = sorted(workdir.glob("video.*"))
    if not videos:
        raise FileNotFoundError(f"{workdir} 下没有 video.* 文件")
    transcript_path = workdir / "transcript.txt"
    if transcript_path.exists() and not force:
        return transcript_path

    audio_path = workdir / "audio.mp3"
    if not audio_path.exists():
        extract_audio(videos[0], audio_path)
    result = transcribe_audio(audio_path)
    (workdir / "asr_raw.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    plain, ts = build_transcript(result.get("result"))
    transcript_path.write_text(ts or plain, encoding="utf-8")
    return transcript_path
