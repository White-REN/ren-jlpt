# -*- coding: utf-8 -*-
"""把 learnwithsubs.uk 的 JLPT N2 历年真题（2010-07 ～ 2026-07，共 32 回）整套下载到本地。

输出：n2-quiz/papers/N2/<考次>/{vocab.html,reading.html,listening.html,audio/*.mp3}
      n2-quiz/papers/N2/INDEX.md（索引）
用法：python scripts/fetch_papers.py [--only 2024-12,2025-07]  （可断点续传，已存在则跳过）
"""
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "papers", "N2")
BASE = "https://learnwithsubs.uk/tw/jlpt/n2"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
PARTS = [("", "vocab"), ("/reading", "reading"), ("/listening", "listening")]


def fetch(url, retries=4, timeout=45):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa
            if i == retries - 1:
                print("  FAIL", url, repr(e)[:120], flush=True)
                return None
            time.sleep(1.2 * (i + 1))


def write(path, data):
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def list_codes():
    html = fetch(BASE)
    if not html:
        print("无法读取索引页", flush=True)
        return []
    codes = sorted(set(re.findall(r"/tw/jlpt/n2/(\d{4}-\d{2})/", html.decode("utf-8", "ignore"))), reverse=True)
    return codes


def audio_urls(html):
    return sorted(set(re.findall(r'<audio[^>]+?src=["\'](https://media\.learnwithsubs\.uk/m/[^"\']+\.mp3)["\']', html)))


def main():
    only = None
    for i, a in enumerate(sys.argv):
        if a == "--only" and i + 1 < len(sys.argv):
            only = set(sys.argv[i + 1].split(","))

    codes = list_codes()
    if only:
        codes = [c for c in codes if c in only]
    print("考次:", len(codes), codes[:3], "...", codes[-1], flush=True)

    os.makedirs(OUT, exist_ok=True)
    meta = {}

    for code in codes:
        folder = os.path.join(OUT, code)
        os.makedirs(folder, exist_ok=True)
        counts = {}
        for part, name in PARTS:
            path = os.path.join(folder, name + ".html")
            url = BASE + "/" + code + "/" + part.lstrip("/")
            existing = os.path.exists(path) and os.path.getsize(path) > 20000
            if not existing:
                data = fetch(url)
                if not data:
                    counts[name] = "FAIL"
                    continue
                write(path, data)
            with open(path, encoding="utf-8", errors="ignore") as f:
                html = f.read()
            counts[name] = html.count('data-correct="1"')
        meta[code] = counts
        print(code, counts, flush=True)

        # 听力音频
        lpath = os.path.join(folder, "listening.html")
        if os.path.exists(lpath):
            html = open(lpath, encoding="utf-8", errors="ignore").read()
            urls = audio_urls(html)
            adir = os.path.join(folder, "audio")
            os.makedirs(adir, exist_ok=True)
            todo = [u for u in urls if not (os.path.exists(os.path.join(adir, os.path.basename(u)))
                                            and os.path.getsize(os.path.join(adir, os.path.basename(u))) > 5000)]

            def dl(u):
                try:
                    data = fetch(u, retries=3)
                    if data and len(data) > 5000:
                        write(os.path.join(adir, os.path.basename(u)), data)
                        return True
                    return False
                except Exception:
                    return False

            if todo:
                with ThreadPoolExecutor(max_workers=6) as ex:
                    list(ex.map(dl, todo))
            print("   audio", len(urls), "files, newly", len(todo), flush=True)

    write_index(meta)


def write_index(meta):
    total_audio = 0
    total_size = 0
    lines = ["# JLPT N2 历年真题 · 本地存档", "",
             "> 来源：https://learnwithsubs.uk/tw/jlpt/n2（2026-12-21 下载）",
             "> 每回：`vocab.html`（言語知識）/ `reading.html`（読解）/ `listening.html`（聴解）/ `audio/`（听力音频）",
             "> 数字为每题 `data-correct` 题数；个别旧卷题型数量与现行不同属正常。", "",
             "| 考次 | 言語知識 | 読解 | 聴解 | 音频 | 大小 |", "|---|---|---|---|---|---|"]
    for code in sorted(meta, reverse=True):
        folder = os.path.join(OUT, code)
        m = meta[code]
        n_audio = len(os.listdir(os.path.join(folder, "audio"))) if os.path.isdir(os.path.join(folder, "audio")) else 0
        sz = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(folder) for f in fs)
        total_audio += n_audio
        total_size += sz
        lines.append("| %s | %s | %s | %s | %d | %.1f MB |" % (
            code, m.get("vocab"), m.get("reading"), m.get("listening"), n_audio, sz / 1048576))
    lines += ["", "合计：%d 回，%d 个音频，%.0f MB" % (len(meta), total_audio, total_size / 1048576), ""]
    with open(os.path.join(OUT, "INDEX.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    main()
