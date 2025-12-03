#!/usr/bin/env python3
"""爬取 https://ssr1.scrape.center/ 前 10 頁的電影資訊並存成 movie.csv

欄位：片名,title；星級,rating；類別,category；地區,region；片長,duration；年份,year

用途：在命令列執行 `python scrape_movies.py`。
"""
import csv
import re
import time
from typing import Optional

import requests
from bs4 import BeautifulSoup


BASE = "https://ssr1.scrape.center"


def get_soup(url: str) -> BeautifulSoup:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/115.0 Safari/537.36"
    }
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "lxml")


def extract_with_regex(text: str, keys) -> Optional[str]:
    # keys: list of possible Chinese labels
    for key in keys:
        # try patterns like: Key: 值  or Key：值  or Key 值
        patterns = [rf"{key}\s*[:：]\s*(.*)", rf"{key}\s*(.*)"]
        for pat in patterns:
            m = re.search(pat, text)
            if m:
                value = m.group(1).strip()
                # strip trailing labels if present
                value = re.split(r"\s{2,}|\n", value)[0].strip()
                if value:
                    return value
    return None


def parse_detail(url: str) -> dict:
    soup = get_soup(url)
    text = soup.get_text(separator="\n")

    # title
    title_tag = soup.find("h2")
    title = title_tag.get_text(strip=True) if title_tag else extract_with_regex(text, ["片名", "名称", "片名："]) or ""

    # rating: prefer the .score element
    rating = ""
    score_tag = soup.select_one(".score")
    if score_tag:
        rating = score_tag.get_text(strip=True)
    else:
        m = re.search(r"(\d\.\d)", text)
        if m:
            rating = m.group(1)

    # categories: buttons under .categories
    categories = []
    for span in soup.select(".categories button span"):
        t = span.get_text(strip=True)
        if t:
            categories.append(t)
    category = ",".join(categories)

    # region and duration: often in the first .info block
    region = ""
    duration = ""
    info_blocks = soup.select(".info")
    if info_blocks:
        first_info = info_blocks[0]
        spans = [s.get_text(strip=True) for s in first_info.find_all("span")]
        # remove pure separators
        tokens = [s for s in spans if s and s != "/"]
        # tokens commonly: [region, ' / ', duration] or [region, duration]
        # Find duration by looking for '分钟' or '分' or digits + 'min'
        for t in tokens:
            if re.search(r"\d+\s*分钟|\d+\s*分|min", t):
                duration = t
            else:
                # if region not yet set, take as region
                if not region:
                    region = t

    # release date: prefer the second .info block (it often contains release info)
    year = ""
    release_text = ""
    if len(info_blocks) > 1:
        release_text = info_blocks[1].get_text(separator=" ", strip=True)
    if not release_text:
        release_text = text

    # search for a full date like 1993-07-26 or 1993年07月26日
    mdate = re.search(r"(19\d{2}|20\d{2})[-/年\.](0?[1-9]|1[0-2])[-/月\.](0?[1-9]|[12][0-9]|3[01])", release_text)
    if mdate:
        matched = mdate.group(0)
        # extract numeric parts and zero-pad
        nums = re.findall(r"(\d+)", matched)
        if len(nums) >= 3:
            y, mth, day = nums[0], nums[1].zfill(2), nums[2].zfill(2)
            year = f"{y}-{mth}-{day}"
        else:
            year = matched
    else:
        # fallback: find 4-digit year
        ym = re.search(r"(19\d{2}|20\d{2})", release_text)
        if ym:
            year = ym.group(1)

    return {
        "title": title,
        "rating": rating,
        "category": category,
        "region": region,
        "duration": duration,
        "year": year,
    }


def save_detail_html(detail_id: int, filename: str = "detail.html") -> None:
    """Save the HTML of a detail page (helpful for inspection)."""
    url = f"{BASE}/detail/{detail_id}"
    print(f"Fetching detail page {url} -> {filename}")
    resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    resp.raise_for_status()
    with open(filename, "w", encoding="utf-8") as f:
        f.write(resp.text)
    print(f"Wrote {filename}")


def main(pages: int = 10, out: str = "movie.csv"):
    results = []
    visited = set()

    for page in range(1, pages + 1):
        list_url = f"{BASE}/page/{page}"
        print(f"Fetching list page {page}: {list_url}")
        try:
            soup = get_soup(list_url)
        except Exception as e:
            print(f"Failed to fetch {list_url}: {e}")
            continue

        # Find links to detail pages; look for href like /detail/<id>
        links = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if re.match(r"/detail/\d+", href):
                full = BASE + href
                links.append(full)

        # dedupe while preserving order
        unique_links = []
        for l in links:
            if l not in visited:
                visited.add(l)
                unique_links.append(l)

        print(f"Found {len(unique_links)} new detail links on page {page}")

        for idx, link in enumerate(unique_links, 1):
            print(f"  [{page}] ({idx}/{len(unique_links)}) fetching detail {link}")
            try:
                info = parse_detail(link)
                results.append(info)
            except Exception as e:
                print(f"    failed to parse {link}: {e}")
            time.sleep(1)  # be polite

        time.sleep(1)

    # write CSV
    keys = ["title", "rating", "category", "region", "duration", "year"]
    try:
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=keys)
            writer.writeheader()
            for row in results:
                writer.writerow(row)
        print(f"Done. Wrote {len(results)} records to {out}")
    except PermissionError:
        # movie.csv may be open in another program (e.g., Excel). Fall back to a different filename.
        out2 = "movie_new.csv"
        with open(out2, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=keys)
            writer.writeheader()
            for row in results:
                writer.writerow(row)
        print(f"Warning: couldn't write to {out} (permission denied). Wrote {len(results)} records to {out2} instead.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Scrape movies from ssr1.scrape.center")
    parser.add_argument("--pages", type=int, default=10, help="number of list pages to scrape (default: 10)")
    parser.add_argument("--out", type=str, default="movie.csv", help="output CSV filename")
    parser.add_argument("--inspect", type=int, default=0, help="inspect a detail id and save its HTML (then exit)")
    args = parser.parse_args()

    if args.inspect and args.inspect > 0:
        save_detail_html(args.inspect, filename=f"detail_{args.inspect}.html")
    else:
        main(args.pages, args.out)
