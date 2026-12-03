import os
import time
import datetime
from urllib.parse import urljoin, quote_plus
from zoneinfo import ZoneInfo
import requests
import cloudscraper
import feedparser
from bs4 import BeautifulSoup
from openai import OpenAI, APIConnectionError, APITimeoutError

BEIRUT_TZ = ZoneInfo("Asia/Beirut")
TARGET_HOURS = {7}          # 黎巴嫩当地时间每天早上 07:00 触发一次
MAX_DELAY_MINUTES = 180     # 放宽至 180 分钟，避免 GitHub 调度延迟导致被跳过
ITEMS_PER_SOURCE = 10       # 每个网站抓取 10 条新闻
MODEL_NAME = "deepseek-chat"

# 覆盖全部 17 个指定新闻源（含三重抓取机制：RSS -> 网页直抓 -> 站内 RSS 兜底）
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
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml
