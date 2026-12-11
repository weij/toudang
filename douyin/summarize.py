"""总结模块：调用火山方舟 LLM，把转录稿提炼成结构化 JSON 观点。"""
import json
import re

import requests

from config import ark_config

SYSTEM_PROMPT = """你是高考志愿填报（高报）内容编辑，负责把抖音播主的口播转录稿提炼成结构化观点数据，面向广东家长读者。

要求：
- 只依据转录稿内容提炼，绝不编造转录稿里没有的院校、分数或观点。
- 每条观点必须给出 source_time（转录稿中该说法出现的时间段，形如 "02:35-03:10"，直接取转录稿里的时间段标注）。
- confidence 表示播主给出依据的可靠程度：给了具体分数/位次/招生数据为 high；仅经验判断为 medium；含糊或转述传闻为 low。
- 播主在同一主题上前后说法矛盾、或明确否定某个流行说法时，写入 conflicts。
- actionable 汇总对广东考生家长最有用的行动要点。
- 输出一个 JSON 对象，不要输出任何其他文字或代码块标记。

JSON 字段定义：
{
  "video_summary": "一句话概括本期视频内容",
  "viewpoints": [
    {
      "school": "院校名称，泛泛而谈时留空字符串",
      "major": "专业或专业方向，没有则留空字符串",
      "claim": "播主的核心观点（一两句话）",
      "evidence": "播主给出的依据（分数/位次/就业等），没有依据则留空字符串",
      "source_time": "出处时间段，形如 02:35-03:10",
      "confidence": "high | medium | low",
      "tags": ["如：院校推荐 / 专业点评 / 分数预测 / 报考策略 / 避坑提醒"]
    }
  ],
  "conflicts": [{"topic": "争议主题", "note": "矛盾或否定的内容"}],
  "actionable": ["对广东家长的行动要点"]
}"""


def _parse_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError(f"LLM 未返回 JSON：{text[:200]}")
    return json.loads(text[start:end + 1])


def summarize(transcript: str, meta: dict) -> dict:
    cfg = ark_config()
    user_content = (
        f"视频标题：{meta.get('title') or '未知'}\n"
        f"播主：{meta.get('uploader') or '未知'}\n\n"
        f"以下是带时间戳的口播转录稿：\n\n{transcript}"
    )
    resp = requests.post(
        f"{cfg['base_url']}/chat/completions",
        headers={"Authorization": f"Bearer {cfg['api_key']}"},
        json={
            "model": cfg["model"],
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            "temperature": 0.2,
        },
        timeout=300,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    summary = _parse_json(content)
    summary["_meta"] = {
        "video_id": meta.get("video_id"),
        "title": meta.get("title"),
        "uploader": meta.get("uploader"),
        "url": meta.get("url"),
    }
    return summary
