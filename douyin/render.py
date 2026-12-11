"""渲染模块：把 summary.json 渲染成人工审核用的 Markdown。"""
import json
from pathlib import Path


def render(workdir: Path) -> Path:
    summary = json.loads((workdir / "summary.json").read_text(encoding="utf-8"))
    meta_path = workdir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else summary.get("_meta", {})

    lines = [f"# {meta.get('title') or '（无标题）'}", ""]
    lines.append(f"- 播主：{meta.get('uploader') or '未知'}")
    lines.append(f"- 来源：{meta.get('url') or '未知'}")
    lines.append(f"- 视频ID：{meta.get('video_id')}")
    lines.append("")
    lines.append(f"**总体摘要**：{summary.get('video_summary', '')}")
    lines.append("")
    lines.append("## 院校 / 专业观点")
    for i, vp in enumerate(summary.get("viewpoints") or [], 1):
        subject = "、".join(x for x in [vp.get("school"), vp.get("major")] if x) or "（未指明院校/专业）"
        lines.append(
            f"{i}. **{subject}**（{vp.get('source_time', '时间未知')}，置信度 {vp.get('confidence', '未知')}）"
        )
        lines.append(f"   - 观点：{vp.get('claim', '')}")
        if vp.get("evidence"):
            lines.append(f"   - 依据：{vp.get('evidence')}")
        tags = vp.get("tags") or []
        if tags:
            lines.append(f"   - 标签：{'、'.join(tags)}")
    lines.append("")
    lines.append("## 冲突 / 避坑观点")
    conflicts = summary.get("conflicts") or []
    if conflicts:
        lines.extend(f"- **{c.get('topic', '')}**：{c.get('note', '')}" for c in conflicts)
    else:
        lines.append("（无）")
    lines.append("")
    lines.append("## 对广东家长的要点")
    actionable = summary.get("actionable") or []
    if actionable:
        lines.extend(f"- {a}" for a in actionable)
    else:
        lines.append("（无）")
    lines.append("")
    lines.append("---")
    lines.append("完整口播见同目录 transcript.txt；本稿为 AI 提炼草稿，发布前需人工核对原文。")

    out = workdir / "summary.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out
