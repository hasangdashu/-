import os
import time
import datetime
import calendar
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, quote_plus
from zoneinfo import ZoneInfo
import requests
import cloudscraper
import feedparser
from bs4 import BeautifulSoup
from openai import OpenAI, APIConnectionError, APITimeoutError

BEIRUT_TZ = ZoneInfo("Asia/Beirut")
ITEMS_PER_SOURCE = 12       # 每个网站抓取候选条数
MAX_AGE_HOURS = 24          # 严格限制只抓取最近 24 小时内的新闻
MODEL_NAME = "deepseek-chat"

# 覆盖 17 个中东/黎巴嫩新闻源 + 1 个中东涉华专题定向检索源
NEWS_SOURCES = [
    {
        "name": "NNA 黎巴嫩国家通讯社",
        "rss": "https://nna-leb.gov.lb/en/rss",
        "url": "https://nna-leb.gov.lb/en",
        "base": "https://nna-leb.gov.lb",
        "domain": "nna-leb.gov.lb",
    },
    {
        "name": "Naharnet",
        "url": "https://www.naharnet.com/",
        "base": "https://www.naharnet.com",
        "domain": "naharnet.com",
    },
    {
        "name": "Al Arabiya English",
        "rss": "https://english.alarabiya.net/feed/rss2/en.xml",
        "url": "https://english.alarabiya.net/",
        "base": "https://english.alarabiya.net",
        "domain": "english.alarabiya.net",
    },
    {
        "name": "L'Orient Today",
        "url": "https://today.lorientlejour.com/",
        "base": "https://today.lorientlejour.com",
        "domain": "today.lorientlejour.com",
    },
    {
        "name": "Haaretz 中东新闻",
        "rss": "https://www.haaretz.com/srv/middle-east-news-rss",
        "url": "https://www.haaretz.com/middle-east-news",
        "base": "https://www.haaretz.com",
        "domain": "haaretz.com",
    },
    {
        "name": "Al-Akhbar 黎巴嫩消息报",
        "url": "https://www.al-akhbar.com/",
        "base": "https://www.al-akhbar.com",
        "domain": "al-akhbar.com",
    },
    {
        "name": "LBCI 黎巴嫩广播公司",
        "rss": "https://www.lbcgroup.tv/rss/en",
        "url": "https://www.lbcgroup.tv/",
        "base": "https://www.lbcgroup.tv",
        "domain": "lbcgroup.tv",
    },
    {
        "name": "The Beiruter",
        "url": "https://www.thebeiruter.com/",
        "base": "https://www.thebeiruter.com",
        "domain": "thebeiruter.com",
    },
    {
        "name": "Al Mayadeen English",
        "rss": "https://english.almayadeen.net/feed",
        "url": "https://english.almayadeen.net/",
        "base": "https://english.almayadeen.net",
        "domain": "english.almayadeen.net",
    },
    {
        "name": "Reuters 路透社中东",
        "url": "https://www.reuters.com/world/middle-east/",
        "base": "https://www.reuters.com",
        "domain": "reuters.com/world/middle-east",
    },
    {
        "name": "The National 中东新闻",
        "rss": "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/mena/?outputType=xml",
        "url": "https://www.thenationalnews.com/mena/",
        "base": "https://www.thenationalnews.com",
        "domain": "thenationalnews.com",
    },
    {
        "name": "Middle East Monitor",
        "rss": "https://www.middleeastmonitor.com/feed/",
        "url": "https://www.middleeastmonitor.com/",
        "base": "https://www.middleeastmonitor.com",
        "domain": "middleeastmonitor.com",
    },
    {
        "name": "Arab Center Washington DC",
        "rss": "https://arabcenterdc.org/feed/",
        "url": "https://arabcenterdc.org/",
        "base": "https://arabcenterdc.org",
        "domain": "arabcenterdc.org",
    },
    {
        "name": "The Washington Institute",
        "rss": "https://www.washingtoninstitute.org/policy-analysis/feed",
        "url": "https://www.washingtoninstitute.org/",
        "base": "https://www.washingtoninstitute.org",
        "domain": "washingtoninstitute.org",
    },
    {
        "name": "DW 中东新闻",
        "rss": "https://rss.dw.com/rdf/rss-en-middle-east",
        "url": "https://www.dw.com/en/middle-east/s-14207",
        "base": "https://www.dw.com",
        "domain": "dw.com/en/middle-east",
    },
    {
        "name": "Lebanon24",
        "url": "https://www.lebanon24.com/",
        "base": "https://www.lebanon24.com",
        "domain": "lebanon24.com",
    },
    {
        "name": "Al Jazeera 半岛电视台",
        "rss": "https://www.aljazeera.com/xml/rss/all.xml",
        "url": "https://www.aljazeera.com/",
        "base": "https://www.aljazeera.com",
        "domain": "aljazeera.com",
    },
    {
        "name": "中东及黎巴嫩涉华专题检索",
        "rss": "https://news.google.com/rss/search?q=(China+OR+Chinese+OR+Beijing)+(Lebanon+OR+%22Middle+East%22+OR+Syria+OR+Iran+OR+Gaza+OR+Saudi+OR+UAE)+when:1d&hl=en-US&gl=US&ceid=US:en",
        "url": "",
        "base": "",
        "domain": "",
    },
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
}

SCRAPER = cloudscraper.create_scraper(
    browser={"browser": "chrome", "platform": "windows", "mobile": False}
)


def is_within_24_hours(entry) -> bool:
    """检查 RSS 条目发布时间是否在最近 24 小时内；无明确时间戳的默认保留交由模型二次核验"""
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    cutoff = now_utc - datetime.timedelta(hours=MAX_AGE_HOURS)

    parsed_struct = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed_struct:
        try:
            pub_dt = datetime.datetime.fromtimestamp(
                calendar.timegm(parsed_struct), tz=datetime.timezone.utc
            )
            return pub_dt >= cutoff
        except Exception:
            pass

    raw_date = entry.get("published") or entry.get("updated") or ""
    if raw_date:
        try:
            pub_dt = parsedate_to_datetime(raw_date)
            if pub_dt.tzinfo is None:
                pub_dt = pub_dt.replace(tzinfo=datetime.timezone.utc)
            return pub_dt >= cutoff
        except Exception:
            pass

    return True


def smart_get(url: str, timeout: int = 18):
    try:
        resp = SCRAPER.get(url, headers=HEADERS, timeout=timeout)
        if resp.status_code == 200 and len(resp.text) > 500:
            return resp
    except Exception:
        pass
    return requests.get(url, headers=HEADERS, timeout=timeout)


def parse_rss(url: str, source_name: str) -> list[str]:
    if not url:
        return []
    items = []
    try:
        resp = smart_get(url, timeout=15)
        feed = feedparser.parse(resp.content)
        for entry in feed.entries:
            if not is_within_24_hours(entry):
                continue
            title = entry.get("title", "").strip()
            summary = BeautifulSoup(entry.get("summary", ""), "html.parser").get_text(" ", strip=True)[:280]
            link = entry.get("link", "").strip()
            pub_str = entry.get("published") or entry.get("updated") or "最近24小时内"
            if title and link:
                items.append(f"[{source_name}] 时间: {pub_str}\n标题: {title}\n摘要: {summary}\n链接: {link}")
            if len(items) >= ITEMS_PER_SOURCE:
                break
    except Exception as e:
        print(f"RSS 抓取异常 ({source_name}): {e}")
    return items


def parse_webpage(url: str, base_url: str, source_name: str) -> list[str]:
    if not url:
        return []
    items = []
    seen_links = set()
    try:
        resp = smart_get(url, timeout=18)
        if resp.status_code != 200:
            return []
        resp.encoding = resp.apparent_encoding or "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")

        candidates = []
        for tag in soup.find_all(["h1", "h2", "h3", "h4", "article"]):
            candidates.extend(tag.find_all("a", href=True))
        candidates.extend(soup.find_all("a", href=True))

        for a in candidates:
            title = a.get_text(" ", strip=True)
            href = a["href"].strip()
            if not title or len(title) < 12 or len(title) > 240:
                continue
            if href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue

            full_url = urljoin(base_url, href)
            if full_url in seen_links or full_url.rstrip("/") == base_url.rstrip("/"):
                continue

            lower_title = title.lower()
            if any(word in lower_title for word in [
                "subscribe", "sign in", "login", "privacy policy", "cookie",
                "contact us", "about us", "terms of use", "advertise"
            ]):
                continue

            seen_links.add(full_url)
            items.append(f"[{source_name}] 标题: {title}\n链接: {full_url}")
            if len(items) >= ITEMS_PER_SOURCE:
                break
    except Exception as e:
        print(f"网页抓取异常 ({source_name}): {e}")
    return items


def parse_site_rss_fallback(domain: str, source_name: str) -> list[str]:
    """当目标网站无法直接抓取时，通过限定最近 1 天(when:1d)的站内索引 RSS 获取最新文章"""
    if not domain:
        return []
    query = quote_plus(f"site:{domain} when:1d")
    rss_url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
    return parse_rss(rss_url, source_name)


def fetch_all_news() -> str:
    all_articles = []
    for src in NEWS_SOURCES:
        name = src["name"]
        items = parse_rss(src.get("rss", ""), name)
        if not items:
            items = parse_webpage(src.get("url", ""), src.get("base", ""), name)
        if not items:
            items = parse_site_rss_fallback(src.get("domain", ""), name)
        print(f"{name}: 成功获取最近24小时内新闻 {len(items)} 条")
        all_articles.extend(items)
    return "\n---\n".join(all_articles)


def normalize_base_url(raw_url: str) -> str:
    cleaned = (raw_url or "").strip().strip('"').strip("'")
    if not cleaned:
        return "https://api.deepseek.com"
    if not cleaned.startswith(("http://", "https://")):
        cleaned = "https://" + cleaned
    return cleaned.rstrip("/")


def summarize_and_translate(raw_news: str) -> str:
    api_key = (os.environ.get("LLM_API_KEY") or "").strip().strip('"').strip("'")
    base_url = normalize_base_url(os.environ.get("LLM_BASE_URL", ""))

    now_beirut_str = datetime.datetime.now(BEIRUT_TZ).strftime("%Y-%m-%d %H:%M")

    client = OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=90.0,
        max_retries=1,
    )

    prompt = f"""
    你是一位资深的驻黎巴嫩及中东新闻情报分析师。当前黎巴嫩时间为 {now_beirut_str}。
    请阅读以下从黎巴嫩及中东主流媒体、智库抓取的最新新闻条目，完成筛选、去重、翻译为专业流畅的简体中文，并严格按照以下 9 个固定板块进行归类整理：

    1. 【黎巴嫩内政】
    2. 【黎巴嫩外交】
    3. 【黎巴嫩美国互动】
    4. 【黎以关系】
    5. 【美伊冲突】
    6. 【叙利亚问题】（着重关注叙利亚内政、外交及反恐事务）
    7. 【土耳其及中东各国动态】
    8. 【地区反恐】
    9. 【中国新闻】（重点关注：所有涉及中国、中国外交、中企/经贸合作、中国对黎巴嫩及中东地区援助或表态的新闻，作为重点详尽推送）

    输出要求（必须严格遵守）：
    1. **严格时间过滤**：只允许收录最近 24 小时内（以当前时间 {now_beirut_str} 为准）发生或发布的最新新闻，如果发现明显属于 24 小时之前的旧闻，必须直接剔除！
    2. 本简报聚焦【黎巴嫩】及中东局势，严禁将“黎巴嫩”误写为“利比亚”！
    3. 必须且只能按上述 9 个板块依次列出，每个板块使用 <h3>【板块名称】</h3> 作为标题，严禁自行新增或修改板块名称。
    4. 在【叙利亚问题】板块中，优先筛选并着重呈现叙利亚内政动态、对外关系/外交动向以及反恐行动与安全局势相关内容。
    5. 在【中国新闻】板块中，务必全面筛选素材中所有与中国（China / Chinese / Beijing）相关的新闻动态（包括中国与黎巴嫩、叙利亚、伊朗、海湾国家及中东多边事务的互动），作为重点板块详尽呈现，不要遗漏。
    6. 如果某个板块在本轮 24 小时内的新闻中确实没有相关报道，请在该板块下写：<p style="color:#888;">本时段暂无相关重要动态。</p>，不要编造新闻。
    7. 每条新闻使用 <li> 标签，包含：<strong>中文标题</strong>（标注来源媒体，如 [L'Orient Today]）、2-3 句话的客观核心摘要，以及原链接（格式：<a href="链接" target="_blank">阅读原文</a>）。
    8. 若同一事件被多家媒体报道，请合并为一条并综合关键信息，保留最具代表性的原文链接。
    9. 直接输出 HTML 片段（仅包含 <h3>、<ul>、<li>、<p>、<strong>、<a> 等标签），严禁输出 ```html 代码块标记或多余开场白。

    原始新闻素材：
    {raw_news}
    """

    last_error = None
    for attempt in range(1, 4):
        try:
            print(f"正在调用 DeepSeek 模型: {MODEL_NAME} (第 {attempt} 次尝试) ...")
            response = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
            )
            print("模型生成成功！")
            text = (response.choices[0].message.content or "").strip()
            text = text.replace("```html", "").replace("```", "").strip()
            return text
        except (APIConnectionError, APITimeoutError) as e:
            print(f"网络连接/超时异常 (第 {attempt} 次): {e} | 底层原因: {repr(e.__cause__)}")
            last_error = e
            if attempt < 3:
                time.sleep(3)
        except Exception as e:
            print(f"接口调用异常: {type(e).__name__}: {e}")
            raise

    raise last_error


def generate_html(content: str):
    now_beirut = datetime.datetime.now(BEIRUT_TZ)
    timestamp_str = now_beirut.strftime("%Y-%m-%d %H:%M")
    period_label = "每日简报 (07:00)"

    html_template = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>黎巴嫩及中东局势简报 - {timestamp_str}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif; line-height: 1.7; max-width: 860px; margin: 0 auto; padding: 20px; background: #f4f5f7; color: #222; }}
        .container {{ background: #fff; padding: 32px; border-radius: 12px; box-shadow: 0 2px 12px rgba(0,0,0,0.06); }}
        h1 {{ border-bottom: 2px solid #0056b3; padding-bottom: 12px; color: #111; font-size: 1.6em; }}
        h3 {{ color: #0056b3; margin-top: 28px; padding-left: 10px; border-left: 4px solid #0056b3; background: #f8fafc; padding-top: 6px; padding-bottom: 6px; }}
        ul {{ padding-left: 20px; }}
        li {{ margin-bottom: 14px; }}
        a {{ color: #0056b3; text-decoration: none; font-size: 0.9em; margin-left: 6px; }}
        a:hover {{ text-decoration: underline; }}
        .meta {{ color: #666; font-size: 0.92em; margin-bottom: 20px; }}
        .footer {{ text-align: center; margin-top: 30px; font-size: 0.85em; color: #888; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>📰 黎巴嫩及中东局势简报 · {period_label}</h1>
        <p class="meta">更新时间：{timestamp_str}（黎巴嫩时间 Asia/Beirut） ｜ 覆盖 17 个重点媒体与智库 + 涉华专题检索（仅近 24 小时动态）</p>
        {content}
    </div>
    <div class="footer">由个人 AI 情报助手自动抓取并生成</div>
</body>
</html>"""

    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html_template)


if __name__ == "__main__":
    print("开始抓取最近 24 小时内的中东及涉华新闻...")
    news = fetch_all_news()
    if not news.strip():
        print("未抓取到任何新闻内容，终止生成。")
        raise SystemExit(1)

    print("正在使用大模型分类、翻译与总结...")
    briefing = summarize_and_translate(news)
    print("正在生成网页 index.html...")
    generate_html(briefing)
    print("简报生成完成！")
