"""抖音高报观点流水线 CLI。

用法示例（在仓库根目录执行）：
    python3 douyin/pipeline.py run "https://v.douyin.com/xxxx/"        # 全流程：下载→转写→总结→渲染
    python3 douyin/pipeline.py run --file /path/to/video.mp4 --id v01  # 用本地视频文件跑（下载失败时兜底）
    python3 douyin/pipeline.py list                                    # 查看已处理视频及进度
    python3 douyin/pipeline.py transcribe <video_id>                   # 单独跑某个阶段
"""
import argparse
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import asr  # noqa: E402
import download  # noqa: E402
import render  # noqa: E402
import summarize  # noqa: E402
from config import WORKS_DIR  # noqa: E402

URL_RE = re.compile(r"https?://[^\s，。、；；,;\"'`]+" )


def extract_url(text: str | None) -> str | None:
    """用户可能粘贴整段分享文本，从中抽出第一个 URL。"""
    if not text:
        return None
    m = URL_RE.search(text)
    return m.group(0) if m else text.strip()


def read_meta(workdir: Path) -> dict:
    meta_path = workdir / "meta.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"{workdir} 缺少 meta.json，请先跑 download 阶段")
    return json.loads(meta_path.read_text(encoding="utf-8"))


def cmd_run(args) -> None:
    if not args.link and not args.file:
        args.error("run 需要分享链接或 --file 本地视频")

    print("[1/4] 获取视频")
    if args.file:
        if not args.id:
            args.error("--file 需要 --id 指定工作目录名，例如 --id v01")
        workdir, meta = download.import_local(args.file, args.id)
    else:
        workdir, meta = download.download(extract_url(args.link))
    print(f"      {meta.get('title') or meta.get('video_id')} -> {workdir}")

    print("[2/4] 语音转文字（火山 ASR）")
    asr.transcribe_video(workdir)
    print("      已生成 transcript.txt")

    print("[3/4] LLM 结构化总结（火山方舟）")
    transcript = (workdir / "transcript.txt").read_text(encoding="utf-8")
    summary = summarize.summarize(transcript, meta)
    (workdir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("      已生成 summary.json")

    print("[4/4] 渲染 Markdown")
    out = render.render(workdir)
    print(f"完成，请人工审核后再发布：{out}")


def cmd_download(args) -> None:
    workdir, meta = download.download(extract_url(args.link))
    print(f"已下载到 {workdir}")
    print(json.dumps(meta, ensure_ascii=False, indent=2))


def cmd_transcribe(args) -> None:
    out = asr.transcribe_video(WORKS_DIR / args.work, force=args.force)
    print(f"已生成 {out}")


def cmd_summarize(args) -> None:
    workdir = WORKS_DIR / args.work
    meta = read_meta(workdir)
    transcript = (workdir / "transcript.txt").read_text(encoding="utf-8")
    summary = summarize.summarize(transcript, meta)
    out = workdir / "summary.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已生成 {out}")


def cmd_render(args) -> None:
    out = render.render(WORKS_DIR / args.work)
    print(f"已生成 {out}")


def cmd_list(args) -> None:
    if not WORKS_DIR.exists():
        print("（暂无，先跑 run 或 download）")
        return
    stages = ["meta.json", "transcript.txt", "summary.json", "summary.md"]
    for d in sorted(WORKS_DIR.iterdir()):
        if not d.is_dir():
            continue
        marks = "".join("✓" if (d / s).exists() else "·" for s in stages)
        title = ""
        meta_path = d / "meta.json"
        if meta_path.exists():
            try:
                title = json.loads(meta_path.read_text(encoding="utf-8")).get("title", "")
            except json.JSONDecodeError:
                pass
        print(f"{d.name}  [{marks}]  {title}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="抖音高报观点流水线：分享链接 → 口播转写 → 结构化观点总结",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="全流程：下载→转写→总结→渲染")
    p_run.add_argument("link", nargs="?", help="抖音分享链接（可直接粘贴整段分享文本）")
    p_run.add_argument("--file", help="本地视频文件路径（跳过下载）")
    p_run.add_argument("--id", help="工作目录名（--file 时必填）")
    p_run.set_defaults(func=cmd_run)

    p_dl = sub.add_parser("download", help="只下载视频")
    p_dl.add_argument("link", help="抖音分享链接")
    p_dl.set_defaults(func=cmd_download)

    p_tr = sub.add_parser("transcribe", help="只跑转写")
    p_tr.add_argument("work", help="works/ 下的目录名（视频ID）")
    p_tr.add_argument("--force", action="store_true", help="已有 transcript.txt 时强制重跑")
    p_tr.set_defaults(func=cmd_transcribe)

    p_su = sub.add_parser("summarize", help="只跑总结")
    p_su.add_argument("work", help="works/ 下的目录名")
    p_su.set_defaults(func=cmd_summarize)

    p_re = sub.add_parser("render", help="只跑渲染")
    p_re.add_argument("work", help="works/ 下的目录名")
    p_re.set_defaults(func=cmd_render)

    sub.add_parser("list", help="查看已处理视频及进度").set_defaults(func=cmd_list)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
