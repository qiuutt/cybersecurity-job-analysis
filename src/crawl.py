#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
合规采集脚本：智联招聘移动端（m.zhaopin.com）

合规要点（对应报告 2.1 节"爬虫规范"）：
1) 采集前读取并缓存 robots.txt，逐 URL 用 urllib.robotparser 校验；被禁止的 URL 直接跳过并记入日志。
2) 单线程、固定间隔（默认 1.5s/请求），不并发、不压站。
3) UA 明示研究用途与联系方式；仅采集公开可见的岗位页，不登录、不绕过任何验证。
4) 本地缓存原始 HTML（去重、可审计），记录 robots 快照 sha256 与抓取时间，保证可复现。
5) 仅用于课程研究，不商用、不再分发原始数据。

用法:
    python src/crawl.py --config config.yaml
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.robotparser
from dataclasses import dataclass, asdict
from datetime import datetime, timezone, timedelta
from typing import Iterable
from urllib.parse import urlparse, urljoin

import requests
import yaml
from bs4 import BeautifulSoup

CST = timezone(timedelta(hours=8))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def now_cst() -> str:
    return datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def md5_str(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()


@dataclass
class RobotsCache:
    host: str
    fetched_at: str
    status: int
    text: str
    sha256: str

    @property
    def parser(self) -> urllib.robotparser.RobotFileParser:
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(self.text.splitlines())
        return rp


class PoliteSession:
    """带限速、重试、robots 校验与本地缓存的最小爬虫会话。"""

    def __init__(self, cfg: dict, out_dir: str):
        self.cfg = cfg
        self.ua = cfg["crawler"]["user_agent"]
        self.delay = float(cfg["crawler"]["default_delay_seconds"])
        self.timeout = int(cfg["crawler"]["timeout_seconds"])
        self.max_retries = int(cfg["crawler"]["max_retries"])
        self.backoff = float(cfg["crawler"]["retry_backoff_seconds"])
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": self.ua,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "zh-CN,zh;q=0.9",
        })
        self.out_dir = out_dir
        self.cache_dir = os.path.join(out_dir, "raw", "html")
        self.robots_dir = os.path.join(out_dir, "raw", "robots")
        os.makedirs(self.cache_dir, exist_ok=True)
        os.makedirs(self.robots_dir, exist_ok=True)
        self._robots: dict[str, RobotsCache] = {}
        self._last_hit: dict[str, float] = {}
        self.stats = {"requests": 0, "cache_hit": 0, "robots_denied": 0, "errors": 0}

    # ---------- robots ----------
    def robots_for(self, url: str) -> RobotsCache:
        host = urlparse(url).netloc
        if host in self._robots:
            return self._robots[host]
        robots_url = f"https://{host}/robots.txt"
        try:
            r = self.s.get(robots_url, timeout=self.timeout)
            text = r.text
            status = r.status_code
        except Exception:
            # robots 不可达：按保守策略视为“未声明规则”，记日志由人工复核
            text, status = "", 0
        rc = RobotsCache(host=host, fetched_at=now_cst(), status=status,
                         text=text, sha256=sha256_bytes(text.encode("utf-8")))
        fn = os.path.join(self.robots_dir, f"{host}.txt")
        with open(fn, "w", encoding="utf-8") as f:
            f.write(f"# fetched_at: {rc.fetched_at}\n# status: {status}\n# sha256: {rc.sha256}\n")
            f.write(text)
        self._robots[host] = rc
        return rc

    def allowed(self, url: str) -> bool:
        if not self.cfg["crawler"]["respect_robots"]:
            return True
        rc = self.robots_for(url)
        if rc.status == 0 or not rc.text.strip():
            return True
        return rc.parser.can_fetch(self.ua, url)

    # ---------- 限速 ----------
    def _politeness(self, url: str):
        host = urlparse(url).netloc
        last = self._last_hit.get(host, 0.0)
        wait = self.delay - (time.time() - last)
        if wait > 0:
            time.sleep(wait + random.uniform(0, 0.3))
        self._last_hit[host] = time.time()

    # ---------- 抓取 ----------
    def get(self, url: str) -> tuple[str, int, bool]:
        """返回 (html, status, from_cache)"""
        key = md5_str(url)
        fn = os.path.join(self.cache_dir, f"{key}.html")
        if os.path.exists(fn):
            self.stats["cache_hit"] += 1
            with open(fn, encoding="utf-8", errors="ignore") as f:
                return f.read(), 200, True
        for attempt in range(self.max_retries + 1):
            self._politeness(url)
            self.stats["requests"] += 1
            try:
                r = self.s.get(url, timeout=self.timeout)
                if r.status_code == 200:
                    html = r.text
                    with open(fn, "w", encoding="utf-8") as f:
                        f.write(html)
                    return html, 200, False
                if r.status_code in (404, 403, 410):
                    return "", r.status_code, False
            except Exception as e:
                if attempt == self.max_retries:
                    self.stats["errors"] += 1
                    return "", -1, False
            time.sleep(self.backoff * (attempt + 1))
        return "", -1, False


# ------------------------- 解析 -------------------------
def _clean(s: str) -> str:
    if not s:
        return ""
    s = s.replace("\u00a0", " ").replace("\u3000", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def parse_detail(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    rec: dict = {"url": url}

    title_el = soup.select_one(".position-detail__card-name")
    title = _clean(title_el.get_text(" ", strip=True)) if title_el else ""
    if not title:
        t_el = soup.select_one("title")
        if t_el:
            title = _clean(t_el.get_text()).split("招聘")[0]
    rec["title"] = title

    company = soup.select_one(".position-detail__card-company")
    rec["company_raw"] = _clean(company.get_text(" ", strip=True)) if company else ""

    salary = soup.select_one(".position-detail__card-salary")
    rec["salary_raw"] = _clean(salary.get_text(" ", strip=True)) if salary else ""

    metas = [_clean(x.get_text(" ", strip=True))
             for x in soup.select(".position-detail__card-interval")]
    rec["city_raw"] = metas[0] if len(metas) > 0 else ""
    rec["exp_raw"] = metas[1] if len(metas) > 1 else ""
    rec["edu_raw"] = metas[2] if len(metas) > 2 else ""
    rec["headcount_raw"] = metas[3] if len(metas) > 3 else ""

    ptime = soup.select_one(".position-detail__card-time")
    rec["publish_raw"] = _clean(ptime.get_text(" ", strip=True)) if ptime else ""

    addr = soup.select_one(".position-detail__address-content")
    rec["address_raw"] = _clean(addr.get_text(" ", strip=True)) if addr else ""

    desc = soup.select_one(".position-detail__desc-content")
    rec["jd_text"] = _clean(desc.get_text("\n", strip=True)) if desc else ""

    # 页面标题里的公司名（用于交叉校验）
    h1 = soup.select_one("h1") or soup.select_one("title")
    rec["page_title"] = _clean(h1.get_text(" ", strip=True)) if h1 else ""
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(ROOT, "config.yaml"))
    args = ap.parse_args()

    with open(args.config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    site = cfg["target"]["site"].rstrip("/")
    cities = cfg["target"]["cities"]
    roles = cfg["target"]["roles"]
    kw = [k.lower() for k in cfg["keyword_filter"]["title_keywords"]]
    min_chars = int(cfg["keyword_filter"]["min_text_chars"])
    max_list = int(cfg["crawler"]["max_listing_pages"])
    max_detail = int(cfg["crawler"]["max_detail_pages"])
    target_docs = int(cfg["crawler"]["target_keyword_docs"])

    ps = PoliteSession(cfg, os.path.join(ROOT, "data"))
    log_f = open(os.path.join(ROOT, "logs", "crawl_log.jsonl"), "a", encoding="utf-8")
    denied_f = open(os.path.join(ROOT, "logs", "robots_denied.csv"), "a", encoding="utf-8")

    def log(**kw_):
        kw_.update({"ts": now_cst()})
        log_f.write(json.dumps(kw_, ensure_ascii=False) + "\n")
        log_f.flush()

    # ---------- 1. 列表页发现 ----------
    listing_urls = []
    for c in cities:
        for r in roles:
            listing_urls.append(f"{site}/{c}/{r}/")
    listing_urls = listing_urls[:max_list]
    print(f"[1/2] 列表页 {len(listing_urls)} 个")

    candidates: list[tuple[str, str]] = []  # (job_url, discovered_from)
    seen_job = set()
    for i, lu in enumerate(listing_urls, 1):
        if not ps.allowed(lu):
            ps.stats["robots_denied"] += 1
            denied_f.write(f"{now_cst()},{lu},robots_disallow\n")
            log(event="robots_denied", url=lu)
            continue
        html, status, cached = ps.get(lu)
        log(event="listing", url=lu, status=status, cached=cached, i=i)
        if status != 200 or not html:
            continue
        for m in re.finditer(r'href="(https://m\.zhaopin\.com/jobs/[^"]+\.htm)"', html):
            u = m.group(1).split("?")[0]
            if u not in seen_job:
                seen_job.add(u)
                candidates.append((u, lu))
        print(f"  列表 {i}/{len(listing_urls)}: 累计候选 {len(candidates)}", end="\r")

    print(f"\n[1/2] 候选详情页 {len(candidates)} 个")

    # ---------- 2. 详情页抓取 + 关键词过滤 ----------
    out_path = os.path.join(ROOT, "data", "raw", "jd_raw.jsonl")
    kept = 0
    fetched = 0
    seen_text = set()
    with open(out_path, "w", encoding="utf-8") as fo:
        for job_url, from_url in candidates:
            if fetched >= max_detail or kept >= target_docs:
                break
            if not ps.allowed(job_url):
                ps.stats["robots_denied"] += 1
                denied_f.write(f"{now_cst()},{job_url},robots_disallow\n")
                log(event="robots_denied", url=job_url)
                continue
            html, status, cached = ps.get(job_url)
            fetched += 1
            log(event="detail", url=job_url, status=status, cached=cached)
            if status != 200 or not html:
                continue
            rec = parse_detail(html, job_url)
            if not rec["jd_text"] or len(rec["jd_text"]) < min_chars:
                continue
            t = rec["title"].lower()
            if not any(k in t for k in kw):
                continue
            fp = md5_str(rec["jd_text"][:300])
            if fp in seen_text:
                continue
            seen_text.add(fp)
            rec.update({
                "doc_id": md5_str(job_url),
                "source": "zhaopin_mobile",
                "source_url": job_url,
                "discovered_from": from_url,
                "fetched_at": now_cst(),
                "robots_allowed": True,
                "robots_snapshot_sha256": ps.robots_for(job_url).sha256,
                "crawl_delay_seconds": ps.delay,
                "user_agent": ps.ua,
            })
            fo.write(json.dumps(rec, ensure_ascii=False) + "\n")
            kept += 1
            if kept % 20 == 0:
                print(f"  已保留 {kept} 条 / 抓取 {fetched}")

    # ---------- 3. 采集元数据 ----------
    meta = {
        "generated_at": now_cst(),
        "target_site": site,
        "listing_pages_planned": len(listing_urls),
        "candidates": len(candidates),
        "detail_pages_fetched": fetched,
        "documents_kept": kept,
        "requests": ps.stats["requests"],
        "cache_hits": ps.stats["cache_hit"],
        "robots_denied": ps.stats["robots_denied"],
        "errors": ps.stats["errors"],
        "crawl_delay_seconds": ps.delay,
        "user_agent": ps.ua,
        "robots_snapshots": {h: {"fetched_at": v.fetched_at, "status": v.status, "sha256": v.sha256}
                             for h, v in ps._robots.items()},
    }
    with open(os.path.join(ROOT, "data", "raw", "collection_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    log_f.close(); denied_f.close()


if __name__ == "__main__":
    main()
