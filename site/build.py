#!/usr/bin/env python3
"""构建静态站点数据：CSV 招生数据 + 阳光高考院校详情 Markdown -> site/public/"""
import csv
import json
import os
import re
import sys
from collections import defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "public")
UPLOADS = "/Users/yinweijun/.trae-cn/attachments"
SCHOOLS_CSV = "/Users/yinweijun/Code/toudang/sources/schools.csv"
GROUPS_CSV = os.path.join(UPLOADS, "ec41940f-8e09-46e4-b663-338451ca91e6_groups.csv")
MAJORS_CSV = os.path.join(UPLOADS, "73f32455-96f9-4186-ae4c-ef06d38814e9_majors.csv")
MD_DIR = "/Users/yinweijun/Code/toudang/data/chsi_schools"
INSIGHT_DIR = "/Users/yinweijun/Code/toudang/data/industry_insides"
BAOYAN_CSV = "/Users/yinweijun/Code/toudang/sources/baoyan_rate.csv"

# 行业观察：文件名序号 -> 文末「查相关专业的投档线」预填搜索词
# 改动前先核对：关键词必须在 majors.csv 专业名称里有命中（build 时会强校验）
INSIGHT_KEYWORDS = {
    "1": "飞行器",        # 低空经济
    "2": "航天",          # 商业航天
    "3": "生物工程",      # 生物制造
    "4": "机器人",        # 具身智能
    "5": "量子",          # 量子科技
    "6": "生物医学工程",  # 脑机接口
    "7": "通信工程",      # 6G
    "8": "氢能",          # 氢能与核聚变能
    "9": "车辆工程",      # 自动驾驶
    "10": "人工智能",     # 人工智能
    "11": "物联网",       # 物联网
    "12": "储能",         # 储能
    "13": "药学",         # 生物医药
    "14": "电子科学与技术",  # 柔性电子
    "15": "测控技术与仪器",  # 光刻机（光学工程专业招生目录未收录，用稿内对口仪器类）
    "16": "微电子",       # 半导体
}

# 详情页保留的章节（其余章节噪音较大或时效性差）
KEEP_SECTIONS = [
    "学校简介", "院系设置", "专业介绍", "录取规则", "奖学金设置",
    "食宿条件", "基础设施", "收费项目", "体检要求", "联系办法",
    "毕业生就业", "其他",
]


def read_csv(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def parse_tuition(text):
    if not text:
        return None
    m = re.search(r"(\d+)(?:\.\d+)?\s*元", text)
    return int(m.group(1)) if m else None


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def review_to_html(text):
    """点评富文本：转义 + **加粗** + 列表符号 + 换行。"""
    out = []
    for line in text.splitlines():
        st = line.strip()
        if st.startswith("- "):
            st = "• " + st[2:]
        st = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", esc(st))
        out.append(st)
    return "<br>".join(out)


def inline_md(s):
    s = esc(s)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    return s


def md_to_html(text):
    """轻量 Markdown 行级转换，足够渲染抓取的详情章节。"""
    out = []
    ul, ol, quote = [], [], []

    def flush():
        if ul:
            out.append("<ul>" + "".join("<li>" + i + "</li>" for i in ul) + "</ul>")
            ul.clear()
        if ol:
            out.append("<ol>" + "".join("<li>" + i + "</li>" for i in ol) + "</ol>")
            ol.clear()
        if quote:
            out.append("<blockquote>" + "".join("<p>" + i + "</p>" for i in quote) + "</blockquote>")
            quote.clear()

    for raw in text.splitlines():
        line = raw.rstrip()
        st = line.strip()
        if not st:
            flush()
            continue
        if st.startswith("### "):
            flush()
            out.append("<h4>" + inline_md(st[4:]) + "</h4>")
        elif st.startswith("#### "):
            flush()
            out.append("<h5>" + inline_md(st[5:]) + "</h5>")
        elif st.startswith("- "):
            flush()
            ul.append(inline_md(st[2:]))
        elif re.match(r"^\d+[.、]\s*", st):
            flush()
            ol.append(inline_md(re.sub(r"^\d+[.、]\s*", "", st)))
        elif st.startswith("> "):
            if ul or ol:
                flush()
            quote.append(inline_md(st[2:]))
        elif st.startswith("|"):
            flush()  # 表格数据极少，按普通文本丢入段落
            out.append("<p>" + inline_md(st) + "</p>")
        else:
            flush()
            out.append("<p>" + inline_md(st) + "</p>")
    flush()
    return "\n".join(out)


def insight_inline(s):
    s = esc(s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    # 目录锚点链接（#开头）不带 target=_blank，外部链接才新开页
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: '<a href="%s"%s>%s</a>' % (
        m.group(2), "" if m.group(2).startswith("#") else ' target="_blank" rel="noopener"', m.group(1)), s)
    return s


def insight_md_to_html(text):
    """行业观察稿件渲染：支持 h1-h4、表格、有序/无序列表、加粗、链接。"""
    out, ul, ol, table = [], [], [], []

    def flush_lists():
        if ul:
            out.append("<ul>" + "".join("<li>" + i + "</li>" for i in ul) + "</ul>")
            ul.clear()
        if ol:
            out.append("<ol>" + "".join("<li>" + i + "</li>" for i in ol) + "</ol>")
            ol.clear()

    def flush_table():
        if not table:
            return
        rows = [r for r in table if not re.match(r"^[\s|:\-]+$", r)]
        cells = lambda r: [c.strip() for c in r.strip().strip("|").split("|")]
        th = "".join("<th>" + insight_inline(c) + "</th>" for c in cells(rows[0]))
        tb = "".join("<tr>" + "".join("<td>" + insight_inline(c) + "</td>" for c in cells(r)) + "</tr>"
                     for r in rows[1:])
        out.append('<div class="tbl"><table><thead><tr>' + th + "</tr></thead><tbody>"
                   + tb + "</tbody></table></div>")
        table.clear()

    for raw in text.splitlines():
        st = raw.strip()
        if st.startswith("|"):
            flush_lists()
            table.append(st)
            continue
        flush_table()
        if not st:
            flush_lists()
            continue
        if st.startswith("## "):
            flush_lists()
            t = st[3:].strip()
            out.append('<h2 id="%s">%s</h2>' % (t, insight_inline(t)))
        elif st.startswith("### "):
            flush_lists()
            out.append("<h3>" + insight_inline(st[4:]) + "</h3>")
        elif st.startswith("#### "):
            flush_lists()
            out.append("<h4>" + insight_inline(st[5:]) + "</h4>")
        elif st.startswith("- "):
            if ol:
                flush_lists()
            ul.append(insight_inline(st[2:]))
        elif re.match(r"^\d+[.、]\s*", st):
            if ul:
                flush_lists()
            ol.append(insight_inline(re.sub(r"^\d+[.、]\s*", "", st)))
        else:
            flush_lists()
            out.append("<p>" + insight_inline(st) + "</p>")
    flush_table()
    flush_lists()
    return "\n".join(out)


def parse_insight(text):
    """取头部元信息（标题/副题/日期/受众行），正文从第一个 ## 开始。"""
    title = sub = date = aud = ""
    body_start = len(text.splitlines())
    for i, ln in enumerate(text.splitlines()):
        st = ln.strip()
        if st.startswith("## "):
            body_start = i
            break
        if st.startswith("# ") and not title:
            title = st[2:].strip()
        elif st.startswith("**") and st.endswith("**") and len(st) > 4 and not sub:
            sub = st[2:-2].strip()
        elif re.match(r"^\d{4}\s*年", st):
            date = st
        elif st.startswith("写给"):
            aud = st
    body = "\n".join(text.splitlines()[body_start:])
    return title, sub, date, aud, body


def main():
    os.makedirs(OUT, exist_ok=True)
    schools = read_csv(SCHOOLS_CSV)
    groups = read_csv(GROUPS_CSV)
    majors = read_csv(MAJORS_CSV)

    # ---- 院校 ----
    school_list = []
    school_by_code = {}
    for r in schools:
        tags = []
        if r["is_985"] == "1":
            tags.append("985")
        if r["is_211"] == "1":
            tags.append("211")
        if r["is_double_first_class"] == "1":
            tags.append("双一流")
        for t, key in (("中外合作", "sino_foreign_tag"), ("港澳台", "hk_school_tag")):
            if r.get(key) == "1":
                tags.append(t)
        s = {
            "c": r["school_code"],
            "n": r["school_name"],
            "p": r["province"] or "",
            "t": tags,
            "auth": r["education_authority"] or "",
            "addr": r["school_address"] or "",
            "web": r["official_website"] or "",
            "zsw": r["admissions_website"] or "",
            "tel": r["official_phone"] or "",
            "zc": r["admissions_charter_url"] or "",
            "xk": r["subject_requirements_url"] or "",
            "chsi": r["profile_source_url"] or "",
        }
        school_list.append(s)
        school_by_code[s["c"]] = s

    # 专业组里出现的院校若不在 schools.csv，补一条最小记录
    for r in groups:
        if r["school_code"] not in school_by_code:
            s = {"c": r["school_code"], "n": r["school_name"], "p": "", "t": [],
                 "auth": "", "addr": "", "web": "", "zsw": "", "tel": "", "zc": "", "xk": "", "chsi": ""}
            school_list.append(s)
            school_by_code[s["c"]] = s

    # ---- 专业组 ----
    majors_by_group = defaultdict(list)
    fee_by_group = defaultdict(list)
    for r in majors:
        fee = parse_tuition(r["fee"])
        m = {
            "s": r["school_code"], "g": r["group_code"],
            "mc": r["major_code"], "n": r["major_name"],
            "plan": r["major_plan"], "yr": r["years"],
            "fee": fee, "note": r["note"], "ord": int(r["major_order"] or 0),
        }
        majors_by_group[(r["school_code"], r["group_code"])].append(m)
        if fee:
            fee_by_group[(r["school_code"], r["group_code"])].append(fee)

    group_list = []
    for r in groups:
        key = (r["school_code"], r["group_code"])
        tuition = parse_tuition(r["tuition_note"])
        if tuition is None and fee_by_group.get(key):
            tuition = min(fee_by_group[key])
        group_list.append({
            "s": r["school_code"], "g": r["group_code"],
            "plan": r["plan_cnt"], "admit": r["admit_cnt"],
            "score": int(r["min_score"]) if r["min_score"] else None,
            "rank": int(r["min_rank"]) if r["min_rank"] else None,
            "subj": r["subject_req"] or "",
            "tags": r["group_type_tags"] or "",
            "note": r["group_note"] or "",
            "campus": r["campus_note"] or "",
            "dur": r["duration_note"] or "",
            "fee": tuition,
            "dorm": r["dorm_fee_note"] or "",
            "lang": r["foreign_language_note"] or "",
            "elig": r["eligibility_note"] or "",
            "scoreReq": r["score_requirement_note"] or "",
            "check": r["plan_check"] or "",
        })

    # schId -> 院校代码 映射（来自 schools.csv 的阳光高考链接），院校名称兜底
    schid2code = {}
    name2code = {}
    for s in school_list:
        m2 = re.search(r"schId-(\d+)", s.get("chsi") or "")
        if m2:
            schid2code[m2.group(1)] = s["c"]
        name2code[s["n"]] = s["c"]

    # ---- 详情页 ----
    detail_index = {}
    detail_chunks = []
    cur = {}
    logo_by_code = {}
    unresolved = []
    for fn in sorted(os.listdir(MD_DIR)):
        if not fn.endswith(".md"):
            continue
        text = open(os.path.join(MD_DIR, fn), encoding="utf-8").read()
        m2 = re.search(r"schoolInfoMain--schId-(\d+)", text)
        code = schid2code.get(m2.group(1)) if m2 else None
        if code is None:
            base = fn[:-3]
            nm = base.split("_", 1)[1] if "_" in base else base
            code = name2code.get(nm) or name2code.get(nm + "(中外合作办学)") or name2code.get(nm + "(高校专项计划)")
        if code is None:
            unresolved.append(fn)
            continue
        logo_m = re.search(r"- 院校Logo：(\S+)", text)
        if logo_m:
            logo_by_code[code] = logo_m.group(1)
        # 按 ## 切章节
        parts = []
        cur_sec, start = "__head__", 0
        for m in re.finditer(r"^## (.*)$", text, re.M):
            parts.append((cur_sec, text[start:m.start()]))
            cur_sec = m.group(1).strip()
            start = m.end()
        parts.append((cur_sec, text[start:]))
        secs = {}
        for title, body in parts:
            if title in KEEP_SECTIONS and title not in secs:
                secs[title] = md_to_html(body)
        if not secs:
            continue
        if len(cur) >= 60:
            detail_chunks.append(cur)
            cur = {}
        cur[code] = {"secs": secs}
        detail_index[code] = len(detail_chunks)
    if cur:
        detail_chunks.append(cur)

    # logo 写进院校记录
    for c, url in logo_by_code.items():
        if c in school_by_code:
            school_by_code[c]["logo"] = url

    # 小金点评：标签(flag=1)与点评内容
    REV_COLS = [
        ("电子信息性价比", "电子信息性价比", "小金点评"),
        ("强势电气", "强势电气", "电气小金点评"),
        ("211高性价比", "211高性价比", "211小金点评"),
    ]
    reviews_csv = "/Users/yinweijun/Code/toudang/sources/schools_tags_reviews.csv"
    rev_count = 0
    if os.path.exists(reviews_csv):
        for r in read_csv(reviews_csv):
            s = school_by_code.get(r["school_code"])
            if not s:
                continue
            rt, rv = [], {}
            for tag, flag_col, com_col in REV_COLS:
                if r.get(flag_col) == "1" and r.get(com_col, "").strip():
                    rt.append(tag)
                    rv[tag] = review_to_html(r[com_col].strip())
            if rt:
                s["rt"] = rt
                s["reviews"] = rv
                rev_count += 1

    # 保研率（院校级，来源：鲸鱼数据库）：只认显式 school_code，空 code 行跳过
    baoyan_count = 0
    baoyan_skipped = []
    seen_by_codes = set()
    if not os.path.exists(BAOYAN_CSV):
        raise SystemExit("baoyan: 缺少数据文件 %s" % BAOYAN_CSV)
    for r in read_csv(BAOYAN_CSV):
        code = (r.get("school_code") or "").strip()
        if not code:
            baoyan_skipped.append(r.get("院校名称") or "")
            continue
        if code in seen_by_codes:
            raise SystemExit("baoyan: school_code 重复 %s（%s）" % (code, r.get("院校名称", "")))
        if code not in school_by_code:
            raise SystemExit("baoyan: school_code %s（%s）在 schools.csv 中不存在" % (code, r.get("院校名称", "")))
        raw = (r.get("保研率") or "").strip()
        m = re.match(r"^约?\s*(\d+(?:\.\d+)?)\s*%$", raw)
        if not m:
            raise SystemExit("baoyan: 保研率无法解析 %r（%s）" % (raw, r.get("院校名称", "")))
        tier = (r.get("保研率档位") or "").strip()
        if not tier:
            raise SystemExit("baoyan: 保研率档位为空（%s）" % r.get("院校名称", ""))
        rec = {"y": (r.get("年份") or "").strip(), "p": float(m.group(1)), "r": raw, "d": tier}
        note = (r.get("备注") or "").strip()
        if note:
            rec["n"] = note
        school_by_code[code]["by"] = rec
        seen_by_codes.add(code)
        baoyan_count += 1
    if baoyan_skipped:
        print("warning: baoyan 跳过 %d 行（空 school_code，不在本站院校库）：%s" % (
            len(baoyan_skipped), "、".join(baoyan_skipped)))

    data = {
        "meta": {"generated": "2026-12-06", "province_hint": "普通类本科批投档数据"},
        "schools": school_list,
        "groups": group_list,
        "majors": list(majors_by_group and [m for v in majors_by_group.values() for m in v]),
        "detailIndex": detail_index,
        "detailChunkCount": len(detail_chunks),
    }

    with open(os.path.join(OUT, "data.js"), "w", encoding="utf-8") as f:
        f.write("window.SITE_DATA=")
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";")

    for i, chunk in enumerate(detail_chunks):
        with open(os.path.join(OUT, "details_%d.js" % i), "w", encoding="utf-8") as f:
            f.write("window.SITE_DETAILS=window.SITE_DETAILS||{};window.SITE_DETAILS[%d]=" % i)
            json.dump(chunk, f, ensure_ascii=False, separators=(",", ":"))
            f.write(";")

    # ---- 行业观察 ----
    insights = []
    if os.path.isdir(INSIGHT_DIR):
        ins_files = sorted(
            (f for f in os.listdir(INSIGHT_DIR) if f.endswith(".md")),
            key=lambda f: int(f.split(".", 1)[0]))
        major_names = " ".join(m["n"] for m in data["majors"])
        for fn in ins_files:
            text = open(os.path.join(INSIGHT_DIR, fn), encoding="utf-8").read()
            title, sub, date, aud, body = parse_insight(text)
            num = fn.split(".", 1)[0]
            kw = INSIGHT_KEYWORDS.get(num)
            if not kw:
                raise SystemExit("insights: 文件 %s 未配置搜索关键词（INSIGHT_KEYWORDS）" % fn)
            if kw not in major_names:
                raise SystemExit("insights: 关键词「%s」（%s）在专业数据中无命中，文末跳转会查不到结果" % (kw, fn))
            insights.append({
                "id": int(num), "title": title, "sub": sub,
                "date": date, "aud": aud, "kw": kw,
                "html": insight_md_to_html(body),
            })
    else:
        print("warning: 行业观察目录不存在，跳过 insights 打包")

    with open(os.path.join(OUT, "insights.js"), "w", encoding="utf-8") as f:
        f.write("window.SITE_INSIGHTS=")
        json.dump(insights, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";")

    print("schools=%d groups=%d majors=%d detail_chunks=%d review_schools=%d baoyan=%d baoyan_skipped=%d unresolved_md=%s insights=%d" % (
        len(school_list), len(group_list), len(data["majors"]), len(detail_chunks), rev_count,
        baoyan_count, len(baoyan_skipped), unresolved or 0, len(insights)))
    for fn in sorted(os.listdir(OUT)):
        print("%s %.1f KB" % (fn, os.path.getsize(os.path.join(OUT, fn)) / 1024))


if __name__ == "__main__":
    main()
