import os
import datetime
import feedparser
from openai import OpenAI

# 1. 配置你关注的 RSS 新闻源（可自行增减）
RSS_FEEDS = [
    "https://feeds.bbci.co.uk/news/world/rss.xml",       # BBC 国际新闻
    "https://techcrunch.com/feed/",                      # TechCrunch 科技
    "https://news.ycombinator.com/rss"                   # Hacker News
    "http://nna-leb.gov.lb/en"
     "https://www.naharnet.com/"
 " https://english.alarabiya.net/"
]

def fetch_news():
    articles = []
    for url in RSS_FEEDS:
        feed = feedparser.parse(url)
        # 每个源抓取最新的 10 条
        for entry in feed.entries[:5]:
            title = entry.get("title", "")
            summary = entry.get("summary", "")[:300] # 截取部分摘要节省 Token
            link = entry.get("link", "")
            articles.append(f"标题: {title}\n摘要: {summary}\n链接: {link}")
    return "\n---\n".join(articles)

def summarize_and_translate(raw_news):
    client = OpenAI(
        api_key=os.environ.get("LLM_API_KEY"),
        base_url=os.environ.get("LLM_BASE_URL")
    )
    
    prompt = f"""
    你是一个专业的个人新闻秘书。请将以下英文新闻抓取结果进行筛选、翻译为流畅的简体中文，并整理成一份结构清晰的每日简报。
    要求：
    1. 按【黎巴嫩内政】、【黎巴嫩外交】【黎巴嫩美国互动】【黎以关系】【美伊冲突】【土耳其及中东各国动态】【地区反恐】等类别分类。
    2. 每条新闻包含：加粗的中文标题、2-3句话的核心内容提炼、以及原链接（用 HTML 的 <a href="链接" target="_blank">阅读原文</a> 格式）。
    3. 直接输出 HTML 片段（使用 <h3>、<ul>、<li>、<p> 等标签美化排版），不要包含 ```html 代码块标记。

    新闻素材：
    {raw_news}
    """
     "gpt-4o-mini"
    # 如果用 DeepSeek，model 填 "deepseek-chat"；如果用 OpenAI，填 "gpt-4o-mini"
    response = client.chat.completions.create(
        model="gemini-2.5-flash", 
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3
    )
    return response.choices[0].message.content

def generate_html(content):
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    html_template = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>每日智能新闻简报 ({today})</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; line-height: 1.6; max-width: 800px; margin: 0 auto; padding: 20px; background: #f4f5f7; color: #333; }}
        .container {{ background: #fff; padding: 30px; border-radius: 12px; box-shadow: 0 2px 10px rgba(0,0,0,0.05); }}
        h1 {{ border-bottom: 2px solid #0066cc; padding-bottom: 10px; color: #111; }}
        h3 {{ color: #0066cc; margin-top: 25px; }}
        li {{ margin-bottom: 15px; }}
        a {{ color: #0066cc; text-decoration: none; font-size: 0.9em; }}
        a:hover {{ text-decoration: underline; }}
        .footer {{ text-align: center; margin-top: 30px; font-size: 0.85em; color: #888; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>📰 每日智能新闻简报</h1>
        <p style="color: #666;">更新时间：{today} (UTC)</p>
        {content}
    </div>
    <div class="footer">由个人 AI 助手自动生成</div>
</body>
</html>"""
    
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html_template)

if __name__ == "__main__":
    print("正在抓取新闻...")
    news = fetch_news()
    print("正在翻译与总结...")
    briefing = summarize_and_translate(news)
    print("正在生成网页...")
    generate_html(briefing)
    print("完成！")
