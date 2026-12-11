#!/usr/bin/env python3
"""抓取阳光高考院校库（双一流）院校页面，并保存为 Markdown。

入口:
    https://gaokao.chsi.com.cn/sch/search.do?searchType=1&xlcc=&zgsxList%5B0%5D=syl

站点使用瑞数（动态 JS）反爬，直接 requests 会返回 412。本脚本用真实 Chrome
执行页面 JS 获取并保持 Cookie，再以较低频率逐页抓取。

依赖:
    python3 -m pip install "playwright==1.40.0" beautifulsoup4
    # 使用本机已安装的 Google Chrome，无需 playwright install
    # 注：macOS 12 请使用 playwright 1.40.x；更高版本的 driver 依赖较新的 libc++。
    # 如果本机没有 Chrome，可执行 playwright install chromium 使用自带浏览器。

用法:
    python3 scripts/crawl_chsi_schools.py                 # 全量
    python3 scripts/crawl_chsi_schools.py --limit 2       # 只抓前 2 个院校（试跑）
    python3 scripts/crawl_chsi_schools.py --headed        # 显示浏览器窗口

每份 Markdown 包含：基本信息、学校首页（新媒体 / 院校满意度 / 专业推荐 /
考生咨询）、学校简介、院系设置、专业介绍、录取规则、奖学金设置、食宿条件、
联系办法、答考生问、收费项目、毕业生就业、基础设施、公示栏、体检要求、
录取结果公示、其他。

外部链接（官网、招生网、招生章程、专业详情页、院系官网等）只保存原始 URL
字符串，不会下载或展开。
"""

from __future__ import annotations

import argparse
import logging
import random
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Comment, NavigableString
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

ENTRY_URL = (
    "https://gaokao.chsi.com.cn/sch/search.do"
    "?searchType=1&xlcc=&zgsxList%5B0%5D=syl"
)
BASE_URL = "https://gaokao.chsi.com.cn"
ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = ROOT_DIR / "data" / "chsi_schools"

log = logging.getLogger("chsi")


class FetchError(RuntimeError):
    """页面在重试后仍未取得目标内容。"""


# ---------------------------------------------------------------------------
# 文本 / Markdown 转换
# ---------------------------------------------------------------------------

def clean_text(value: str) -> str:
    value = value.replace("\u00a0", " ").replace("\u3000", " ")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n[ \t]+", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def table_to_markdown(table) -> str:
    rows: List[List[str]] = []
    for tr in table.find_all("tr"):
        cells = []
        for cell in tr.find_all(["td", "th"]):
            text = clean_text(cell.get_text(" ", strip=True)).replace("|", r"\|")
            cells.append(text)
        if cells:
            rows.append(cells)
    if not rows:
        return ""

    width = max(len(row) for row in rows)
    if width == 2 and all(len(row) == 2 for row in rows):
        return "\n".join(f"- {row[0]}：{row[1]}" for row in rows)

    rows = [row + [""] * (width - len(row)) for row in rows]
    lines = [
        "| " + " | ".join(rows[0]) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows[1:])
    return "\n".join(lines)


def safe_url(base: str, href: str) -> str:
    """清洗页面里的 URL。

    站点数据可能把备注拼进链接（如 "www.xxx.edu.cn（网络实名：xxx）"），
    只取首个合法片段；裸域名自动补协议头；解析失败时退回清洗后的字符串。
    """
    href = (href or "").strip()
    if not href or href.startswith(("#", "javascript")):
        return ""
    candidate = re.split(r"[\s（〔【〈<＜]", href)[0]
    if re.fullmatch(r"(www\.)?[a-z0-9-]+(\.[a-z0-9-]+)+(/[^\s]*)?", candidate, re.I):
        candidate = "http://" + candidate
    try:
        return urljoin(base, candidate)
    except ValueError:
        return candidate


def node_to_markdown(node) -> str:
    """把内容区 HTML 转成轻量 Markdown（保留链接、图片、表格）。"""
    if isinstance(node, Comment):
        return ""
    if isinstance(node, NavigableString):
        return str(node)

    tag = node.name
    if tag in ("script", "style", "input", "noscript"):
        return ""
    if tag == "br":
        return "\n"
    if tag == "img":
        src = (node.get("src") or "").strip()
        alt = node.get("alt") or ""
        return f"![{alt}]({src})" if src else ""
    if tag == "a":
        href = safe_url(BASE_URL, node.get("href") or "")
        text = clean_text(node.get_text(" ", strip=True))
        if href and text:
            return f"[{text}]({href})"
        return text
    if tag == "table":
        return "\n\n" + table_to_markdown(node) + "\n\n"

    inner = "".join(node_to_markdown(child) for child in node.children)
    if tag in ("p", "div", "section", "article", "li", "tr"):
        return "\n" + inner + "\n"
    if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        return "\n\n" + "#" * int(tag[1]) + " " + clean_text(inner) + "\n\n"
    return inner


def content_box_to_markdown(box) -> Tuple[str, str]:
    """转换 .yxk-nav-box，返回 (更新时间, 正文 Markdown)。"""
    update = ""
    update_el = box.select_one(".yxk-update-time")
    if update_el:
        update = clean_text(update_el.get_text(" ", strip=True))

    parts: List[str] = []
    for child in box.find_all(recursive=False):
        classes = " ".join(child.get("class") or [])
        if "yxk-nav-title" in classes:
            continue
        if child.name == "h4":
            parts.append("\n### " + clean_text(child.get_text(" ", strip=True)) + "\n")
        else:
            parts.append(node_to_markdown(child))
    return update, clean_text("\n".join(parts))


# ---------------------------------------------------------------------------
# 页面解析
# ---------------------------------------------------------------------------

def parse_school_header(page: Page) -> Tuple[Dict[str, str], Dict[str, str], List[Tuple[str, str]]]:
    soup = BeautifulSoup(page.content(), "html.parser")
    header = soup.select_one(".yxxx-header-wrapper")
    if header is None:
        raise FetchError("未找到院校页头部信息")

    def text_of(selector: str) -> str:
        el = header.select_one(selector)
        return clean_text(el.get_text(" ", strip=True)) if el else ""

    def href_of(selector: str) -> str:
        el = header.select_one(selector)
        return safe_url(BASE_URL, el.get("href")) if el else ""

    traits = []
    for el in header.select(".content-introduction-item-other"):
        if "display: none" in (el.get("style") or ""):
            continue
        value = clean_text(el.get_text(" ", strip=True))
        if value and value not in traits:
            traits.append(value)

    logo_el = header.select_one(".yxxx-header-img img")
    logo = (logo_el.get("src") or "").strip() if logo_el else ""

    info = {
        "name": text_of("a.name"),
        "logo": logo if logo else "",
        "attention": text_of(".followCount"),
        "department": text_of(".zgbmmc"),
        "traits": "、".join(traits),
        "location": text_of(".yxszd"),
        "address": text_of(".txdz"),
        "website": href_of("a.gfwz"),
        "admission_website": href_of("a.zswz"),
        "phone": text_of(".gfdh"),
    }

    external_links: Dict[str, str] = {}
    for a in header.select(".yxxx-header-right a.right-btn"):
        title = clean_text(a.get_text(" ", strip=True))
        href = safe_url(BASE_URL, a.get("href"))
        if title and href and not title.startswith("直播"):
            external_links[title] = href

    tabs: List[Tuple[str, str]] = []
    seen = set()
    for a in soup.select(".yxxx-nav-box .nav-wrapper a"):
        title = clean_text(a.get_text(" ", strip=True))
        href = safe_url(BASE_URL, a.get("href"))
        if not title or not href or "schId" not in href:
            continue
        if title == "学校首页" or href in seen:
            continue
        seen.add(href)
        tabs.append((title, href))
    return info, external_links, tabs


def parse_section_content(page: Page) -> Tuple[str, str]:
    """返回 (更新时间, 内容 Markdown)。"""
    soup = BeautifulSoup(page.content(), "html.parser")
    box = soup.select_one(".yxk-nav-box")
    if box is None:
        return "", ""

    # 专业介绍是「门类 -> 专业链接」的 tab 结构
    major_tabs = box.select(".tab-container.yxk-zyjs-tab")
    if major_tabs:
        parts: List[str] = []
        for tab in major_tabs:
            title_el = tab.select_one(".tab-item")
            title = clean_text(title_el.get_text(" ", strip=True)) if title_el else ""
            items = []
            for a in tab.select("li a[href]"):
                name = clean_text(a.get_text(" ", strip=True))
                href = safe_url(BASE_URL, a.get("href"))
                if name and href:
                    items.append(f"- [{name}]({href})")
            if items:
                parts.append(f"### {title}\n\n" + "\n".join(items))
        return "", "\n\n".join(parts)

    return content_box_to_markdown(box)


def _content_title_info(title_el) -> Tuple[str, str, str]:
    """解析内容块标题，返回 (标题, 说明文字, 「更多」链接)。"""
    direct = "".join(title_el.find_all(string=True, recursive=False))
    title = re.sub(r"\s*更多$", "", clean_text(direct))
    tip = title_el.select_one(".tip-con")
    tip_text = clean_text(tip.get_text(" ", strip=True)) if tip else ""
    more = title_el.select_one("a.content-title-more")
    more_href = safe_url(BASE_URL, more.get("href")) if more else ""
    return title, tip_text, more_href


def _satisfaction_list_to_markdown(part) -> str:
    lines = []
    for li in part.select("li"):
        name_el = li.select_one(".yxk-myd-name")
        if name_el is None:
            continue
        line = clean_text(name_el.get_text(strip=True))
        num_el = li.select_one(".yxk-myd-num")
        if num_el:
            line += "：" + clean_text(num_el.get_text(" ", strip=True))
        lines.append(f"- {line}")
    return "\n".join(lines)


def _major_rank_to_markdown(part) -> str:
    lines = []
    for item in part.select(".zy-part-item"):
        idx_el = item.select_one(".index")
        idx = clean_text(idx_el.get_text(strip=True)) if idx_el else ""
        name_el = item.select_one(".name")
        if name_el is None:
            continue
        name = clean_text(name_el.get_text(" ", strip=True))
        name_href = safe_url(BASE_URL, name_el.get("href"))
        if name_href:
            name = f"[{name}]({name_href})"
        rank_el = item.select_one(".rank")
        total_el = item.select_one(".total")
        rank = clean_text(rank_el.get_text(strip=True)) if rank_el else ""
        total = clean_text(total_el.get_text(" ", strip=True)) if total_el else ""
        seg = f"{idx}. {name}"
        if rank:
            seg += f"：{rank}"
        if total:
            seg += total
        lines.append(seg)
    return "\n".join(lines)


def _qa_list_to_markdown(qa) -> str:
    blocks = []
    for item in qa.select(".qa-item"):
        lines = []
        topic = item.select_one(".q-title-text")
        if topic:
            lines.append(f"**{clean_text(topic.get_text(strip=True))}**")
        question = item.select_one(".q-text")
        if question:
            lines.append("问：" + clean_text(question.get_text(" ", strip=True)))
        info = item.select_one(".q-info")
        if info:
            lines.append(clean_text(info.get_text(" ", strip=True)))
        answer = item.select_one(".a-content")
        if answer:
            lines.append("答：" + clean_text(answer.get_text(" ", strip=True)))
        if lines:
            blocks.append("\n\n".join(lines))
    return "\n\n".join(blocks)


def parse_school_main(page: Page) -> str:
    """院校主页（schoolInfoMain）正文：新媒体、院校满意度、专业推荐、考生咨询。"""
    soup = BeautifulSoup(page.content(), "html.parser")
    container = soup.select_one(".main-wrapper .container")
    if container is None:
        return ""
    app = container.select_one("#app") or container
    parts: List[str] = []

    # 新媒体（微信 / 微博 / 百家号）
    msg = app.select_one(".yxk-yxmsg")
    if msg:
        lines = []
        for item in msg.select(".info-item"):
            title_el = item.select_one(".title")
            if title_el is None:
                continue
            fields = [
                clean_text(el.get_text(" ", strip=True))
                for el in item.select(".text, .yxxx-ellipsis")
            ]
            fields = [f for f in fields if f]
            if fields:
                lines.append(f"- {clean_text(title_el.get_text(strip=True))}：" + "；".join(fields))
        if lines:
            parts.append("### 新媒体\n\n" + "\n".join(lines))

    content = app.select_one(".yxxx-content")
    if content is None:
        return clean_text("\n\n".join(parts))

    # 左栏：院校满意度 / 专业满意度 / 专业推荐人数 / 专业推荐指数
    left = content.select_one(".yxxx-content-left")
    if left:
        children = left.find_all(recursive=False)
        i = 0
        while i < len(children):
            child = children[i]
            classes = " ".join(child.get("class") or [])
            if "content-title" not in classes:
                i += 1
                continue
            title, tip, more_href = _content_title_info(child)
            body = ""
            if i + 1 < len(children):
                nxt = children[i + 1]
                nxt_classes = " ".join(nxt.get("class") or [])
                if "left-part" in nxt_classes:
                    if nxt.select(".zy-part-item"):
                        body = _major_rank_to_markdown(nxt)
                    else:
                        body = _satisfaction_list_to_markdown(nxt)
                    i += 1
            segment = f"### {title}\n\n"
            if tip:
                segment += f"> {tip}\n\n"
            if body:
                segment += body + "\n"
            if more_href:
                segment += f"\n[更多]({more_href})\n"
            parts.append(segment.strip())
            i += 1

    # 右栏：考生咨询
    right = content.select_one(".yxxx-content-right")
    if right:
        title_el = right.select_one(".content-title")
        title, _, more_href = _content_title_info(title_el) if title_el else ("考生咨询", "", "")
        title = title or "考生咨询"
        qa = right.select_one(".qa-list")
        segment = f"### {title}\n\n"
        if qa:
            segment += _qa_list_to_markdown(qa) + "\n"
        if more_href:
            segment += f"\n[更多]({more_href})\n"
        parts.append(segment.strip())

    return clean_text("\n\n".join(parts))


# ---------------------------------------------------------------------------
# 浏览器 / 反爬
# ---------------------------------------------------------------------------

def detect_platform_ua(browser_version: str) -> str:
    major = browser_version.split(".")[0]
    if sys.platform == "darwin":
        platform = "Macintosh; Intel Mac OS X 10_15_7"
    elif sys.platform.startswith("win"):
        platform = "Windows NT 10.0; Win64; x64"
    else:
        platform = "X11; Linux x86_64"
    return (
        f"Mozilla/5.0 ({platform}) AppleWebKit/537.36 "
        f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
    )


def wait_for_selector(page: Page, selector: str, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if page.locator(selector).count() > 0:
                return True
        except PlaywrightError:
            pass
        time.sleep(0.5)
    return False


def wait_for_school_header(page: Page, timeout: float) -> str:
    """院校头部信息由 JS 填充，等到院校名出现再解析。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            name = clean_text(page.locator(".yxxx-header-wrapper a.yxmc").inner_text(timeout=1000))
            if name:
                return name
        except PlaywrightError:
            pass
        time.sleep(0.5)
    return ""


class Pacer:
    """请求间隔 + 周期性长休眠，避免请求过密。"""

    def __init__(self, delay_min: float, delay_max: float,
                 pause_every: int, pause_min: float, pause_max: float) -> None:
        self.delay_min = delay_min
        self.delay_max = delay_max
        self.pause_every = pause_every
        self.pause_min = pause_min
        self.pause_max = pause_max
        self.count = 0

    def sleep(self, reason: str = "") -> None:
        self.count += 1
        if self.pause_every and self.count % self.pause_every == 0:
            seconds = random.uniform(self.pause_min, self.pause_max)
            log.info("已请求 %d 次，长休眠 %.1f 秒（%s）", self.count, seconds, reason)
        else:
            seconds = random.uniform(self.delay_min, self.delay_max)
            log.debug("等待 %.1f 秒（%s）", seconds, reason)
        time.sleep(seconds)


class Crawler:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.out_dir = Path(args.out).expanduser().resolve()
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.out_dir / ".chsi_state.json"
        self.pacer = Pacer(
            args.delay_min, args.delay_max,
            args.pause_every, args.pause_min, args.pause_max,
        )
        self.failures: List[Tuple[str, str, str]] = []
        self.saved = 0
        self.skipped = 0
        self.context = None

    # -- 页面加载 ---------------------------------------------------------

    def goto(self, page: Page, url: str, selector: str) -> None:
        last_error = ""
        for attempt in range(1, self.args.retries + 1):
            try:
                page.goto(url, wait_until="commit", timeout=self.args.timeout * 1000)
                if wait_for_selector(page, selector, self.args.timeout):
                    return
                last_error = f"等待 {selector} 超时"
            except PlaywrightError as exc:
                last_error = str(exc).splitlines()[0]

            if attempt < self.args.retries:
                backoff = min(30.0, 3.0 * attempt) + random.uniform(0, 2)
                log.warning(
                    "加载失败（第 %d/%d 次）%s：%s，%.1f 秒后重试",
                    attempt, self.args.retries, url, last_error, backoff,
                )
                time.sleep(backoff)
                try:
                    page.reload(wait_until="commit", timeout=self.args.timeout * 1000)
                except PlaywrightError:
                    pass
        raise FetchError(f"{url}：{last_error}")

    # -- 搜索列表 ---------------------------------------------------------

    def next_page_url(self, page: Page) -> str:
        """读取分页器里的“下一页”链接。"""
        links = page.locator(".ch-page li.lip a")
        for index in range(links.count()):
            link = links.nth(index)
            classes = link.get_attribute("class") or ""
            if "changepage-icon" not in classes:
                continue
            # 分页器同时有「<」和「>」，只取向后翻页的箭头
            if clean_text(link.inner_text()) != ">":
                continue
            onclick = link.get_attribute("onclick") or ""
            match = re.search(r"handlePage\('([^']+)'\)", onclick)
            if match:
                # 站内分页 URL 含 [0] 这类字符，直接 goto 时需转义
                return match.group(1).replace("[", "%5B").replace("]", "%5D")
        return ""

    # -- 院校页 -----------------------------------------------------------

    def open_school_page(self, search_page: Page, index: int, expected_name: str) -> Page:
        last_error = ""
        for attempt in range(1, 3):
            school_page = None
            try:
                with search_page.context.expect_page(timeout=20_000) as popup_info:
                    search_page.locator(".sch-item .name").nth(index).click()
                school_page = popup_info.value
                if wait_for_selector(school_page, ".yxxx-header-wrapper", self.args.timeout):
                    actual = wait_for_school_header(school_page, self.args.timeout)
                    if not actual:
                        last_error = "院校头部信息未渲染"
                        school_page.close()
                    elif expected_name and expected_name not in actual and actual not in expected_name:
                        last_error = f"名称不匹配：期望 {expected_name}，实际 {actual}"
                        school_page.close()
                    else:
                        return school_page
                else:
                    last_error = "院校页加载超时"
                    school_page.close()
            except (PlaywrightError, FetchError) as exc:
                last_error = str(exc).splitlines()[0]
                if school_page is not None:
                    try:
                        school_page.close()
                    except PlaywrightError:
                        pass
            if attempt < 2:
                time.sleep(random.uniform(2, 4))
        raise FetchError(last_error or "打开院校页失败")

    def build_markdown(
        self,
        info: Dict[str, str],
        external_links: Dict[str, str],
        sections: Iterable[Tuple[str, str, str]],
        source_url: str,
    ) -> str:
        lines = [
            f"# {info['name']}",
            "",
            f"> 数据来源：{source_url}",
            f"> 抓取时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "## 基本信息",
            "",
        ]
        fields = [
            ("院校名称", info["name"]),
            ("院校Logo", info.get("logo", "")),
            ("教育行政主管部门", info["department"]),
            ("院校特性", info["traits"]),
            ("所在地", info["location"]),
            ("详细地址", info["address"]),
            ("官方网址", info["website"]),
            ("招生网址", info["admission_website"]),
            ("官方电话", info["phone"]),
            ("关注人数", info["attention"]),
        ]
        for label, value in fields:
            if value:
                lines.append(f"- {label}：{value}")
        for label, href in external_links.items():
            if href:
                lines.append(f"- {label}：{href}")
        lines.append("")

        for title, update, body in sections:
            if not body:
                continue
            lines.append(f"## {title}")
            lines.append("")
            if update:
                lines.append(f"> {update}")
                lines.append("")
            lines.append(body)
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def crawl_school(self, search_page: Page, index: int, list_name: str) -> None:
        school_page = self.open_school_page(search_page, index, list_name)
        try:
            info, external_links, tabs = parse_school_header(school_page)
            name = info["name"] or list_name
            info["name"] = name
            match = re.search(r"schId-(\d+)", school_page.url)
            sch_id = int(match.group(1)) if match else 0
            safe = re.sub(r'[\\/:*?"<>|]', "_", name).strip() or "unknown"
            filename = f"{sch_id:05d}_{safe}.md" if sch_id else f"{safe}.md"
            source_url = school_page.url
            log.info("[院校] %s (schId=%s) %s", name, sch_id or "?", source_url)

            sections: List[Tuple[str, str, str]] = []
            # 学校首页（schoolInfoMain）正文：新媒体、满意度、专业推荐、考生咨询
            # 考生咨询列表为懒加载，等待其渲染完成（超时不视为失败）
            wait_for_selector(school_page, ".qa-item", 15)
            main_body = parse_school_main(school_page)
            if main_body:
                sections.append(("学校首页", "", main_body))
                log.debug("  - 学校首页：%d 字", len(main_body))
            for title, url in tabs:
                self.goto(school_page, url, ".yxk-nav-box")
                update, body = parse_section_content(school_page)
                if body:
                    sections.append((title, update, body))
                    log.debug("  - %s：%d 字", title, len(body))
                else:
                    log.debug("  - %s：空", title)
                self.pacer.sleep(f"{name} / {title}")

            markdown = self.build_markdown(info, external_links, sections, source_url)
            path = self.out_dir / filename
            temp_path = path.with_name(path.name + ".tmp")
            temp_path.write_text(markdown, encoding="utf-8")
            temp_path.replace(path)
            self.saved += 1
            log.info("  已保存 %s（%d 个栏目）", path.name, len(sections))
        finally:
            school_page.close()
            self.save_state()

    # -- 状态 -------------------------------------------------------------

    def save_state(self) -> None:
        try:
            # 由 crawl 主流程注入 context
            self.context.storage_state(path=str(self.state_path))
        except Exception as exc:  # 状态保存失败不影响抓取
            log.debug("保存 Cookie 状态失败：%s", exc)

    def already_done(self, name: str) -> bool:
        safe = re.sub(r'[\\/:*?"<>|]', "_", name).strip()
        if not safe:
            return False
        suffix = f"_{safe}.md"
        return any(p.name.endswith(suffix) for p in self.out_dir.glob("*.md"))

    # -- 主流程 -----------------------------------------------------------

    def run(self) -> int:
        args = self.args
        with sync_playwright() as playwright:
            launch_kwargs = {
                "headless": not args.headed,
                "args": [
                    "--disable-blink-features=AutomationControlled",
                    "--disable-infobars",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--lang=zh-CN",
                ],
            }
            try:
                browser = playwright.chromium.launch(channel="chrome", **launch_kwargs)
            except PlaywrightError:
                log.warning("未找到系统 Chrome，改用 Playwright 自带 Chromium")
                browser = playwright.chromium.launch(**launch_kwargs)

            ua = detect_platform_ua(browser.version)
            context_kwargs = {
                "locale": "zh-CN",
                "timezone_id": "Asia/Shanghai",
                "viewport": {"width": 1366, "height": 900},
                "user_agent": ua,
                "java_script_enabled": True,
            }
            if self.state_path.exists():
                context_kwargs["storage_state"] = str(self.state_path)
            context = browser.new_context(**context_kwargs)
            self.context = context
            context.set_default_timeout(args.timeout * 1000)

            search_page = context.new_page()
            page_no = 0
            processed = 0
            visited_pages = {args.entry}

            try:
                self.goto(search_page, args.entry, ".sch-item")
                self.pacer.sleep("院校列表")
                log.info("入口页加载成功：%s", args.entry)

                while True:
                    page_no += 1
                    if page_no > args.max_pages:
                        log.warning("已达到 --max-pages=%d，停止翻页", args.max_pages)
                        break

                    names = search_page.locator(".sch-item .name").all_inner_texts()
                    names = [clean_text(n) for n in names]
                    log.info("第 %d 页，共 %d 个院校", page_no, len(names))
                    if not names:
                        log.info("列表为空，结束翻页")
                        break

                    for index, name in enumerate(names):
                        processed += 1
                        if self.already_done(name) and not args.overwrite:
                            self.skipped += 1
                            log.info("[跳过] %s（已存在）", name)
                            continue
                        try:
                            self.crawl_school(search_page, index, name)
                        except FetchError as exc:
                            self.failures.append((name, search_page.url, str(exc)))
                            log.error("[失败] %s：%s", name, exc)
                        except Exception as exc:
                            # 单所院校的意外错误不中断全局抓取
                            detail = f"{type(exc).__name__}: {exc}"
                            self.failures.append((name, search_page.url, detail))
                            log.error("[失败] %s：%s", name, detail)
                        if args.limit and processed >= args.limit:
                            log.info("已达到 --limit=%d，提前结束", args.limit)
                            return self.finish()
                        # 院校之间额外停顿，降低连续访问压力
                        self.pacer.sleep("院校间隔")

                    next_url = self.next_page_url(search_page)
                    if not next_url:
                        log.info("没有下一页，抓取结束")
                        break
                    if next_url in visited_pages:
                        log.warning("分页 URL 重复，停止翻页：%s", next_url)
                        break
                    visited_pages.add(next_url)
                    log.info("翻页 -> %s", next_url)
                    self.goto(search_page, next_url, ".sch-item")
                    self.pacer.sleep("翻页")
            finally:
                self.save_state()
                context.close()
                browser.close()

        return self.finish()

    def finish(self) -> int:
        log.info(
            "完成：新增 %d 个院校，跳过 %d 个，失败 %d 个；产物目录：%s",
            self.saved, self.skipped, len(self.failures), self.out_dir,
        )
        if self.failures:
            log.error("以下院校抓取失败，可重新运行脚本重试：")
            for name, url, error in self.failures:
                log.error("  - %s | %s | %s", name, url, error)
            return 1
        return 0


def setup_logging(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    log.setLevel(logging.DEBUG)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S")

    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(fmt)

    file_handler = logging.FileHandler(out_dir / "crawl.log", mode="w", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)

    log.handlers.clear()
    log.addHandler(console)
    log.addHandler(file_handler)


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="抓取阳光高考院校库（双一流）并保存为 Markdown",
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT_DIR), help="产物目录")
    parser.add_argument("--entry", default=ENTRY_URL, help="院校库入口 URL")
    parser.add_argument("--limit", type=int, default=0, help="最多抓取多少个院校（0=全部）")
    parser.add_argument("--max-pages", type=int, default=200, help="最多翻多少页")
    parser.add_argument("--retries", type=int, default=4, help="单个页面加载重试次数")
    parser.add_argument("--timeout", type=float, default=60, help="单页等待超时（秒）")
    parser.add_argument("--delay-min", type=float, default=1.2, help="请求最小间隔（秒）")
    parser.add_argument("--delay-max", type=float, default=2.8, help="请求最大间隔（秒）")
    parser.add_argument("--pause-every", type=int, default=50, help="每 N 次请求长休眠一次（0=关闭）")
    parser.add_argument("--pause-min", type=float, default=12, help="长休眠最小秒数")
    parser.add_argument("--pause-max", type=float, default=25, help="长休眠最大秒数")
    parser.add_argument("--headed", action="store_true", help="显示浏览器窗口")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已存在的 Markdown")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    out_dir = Path(args.out).expanduser().resolve()
    setup_logging(out_dir)
    log.info("入口：%s", args.entry)
    log.info("产物目录：%s", out_dir)
    try:
        return Crawler(args).run()
    except KeyboardInterrupt:
        log.warning("用户中断")
        return 130
    except Exception as exc:  # 未预期异常写日志，便于排查
        log.exception("运行异常：%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
