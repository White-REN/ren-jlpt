# -*- coding: utf-8 -*-
"""把 papers/N2/<考次>/ 三页（vocab/reading/listening）+ 音频，批量打包成
离线模拟考页：quiz/<考次>/index.html，并生成索引页 quiz/index.html。

用法：
  cd ren-jlpt
  python scripts/build_quiz.py            # 全部考次 + 索引
  python scripts/build_quiz.py 2024-12    # 只重建指定考次（同时刷新索引）

输入：
  papers/N2/<考次>/{vocab,reading,listening}.html
  papers/N2/<考次>/audio/*.mp3
  quiz/raw/{site.css,exam.css}
输出：
  quiz/<考次>/index.html
  quiz/index.html
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PAPERS = os.path.join(ROOT, "papers", "N2")
QUIZ = os.path.join(ROOT, "quiz")
RAW = os.path.join(QUIZ, "raw")


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


DARK_MEDIA = re.compile(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*\{", re.I)


def _split_top_rules(inner):
    """把一段 CSS 按顶层 `选择器{声明}` 拆开（花括号配对）。"""
    out, i, n = [], 0, len(inner)
    while i < n:
        while i < n and inner[i].isspace():
            i += 1
        if i >= n:
            break
        j = inner.find("{", i)
        if j < 0:
            break
        sel = inner[i:j].strip()
        depth, k = 1, j + 1
        while k < n and depth:
            if inner[k] == "{":
                depth += 1
            elif inner[k] == "}":
                depth -= 1
            k += 1
        out.append((sel, inner[j + 1:k - 1]))
        i = k
    return out


def _scope_selector(sel, scope='html[data-theme="dark"]'):
    parts = []
    for s in sel.split(","):
        s = s.strip()
        if not s:
            continue
        if s == ":root":
            parts.append(scope)
        else:
            parts.append(scope + " " + s)
    return ",".join(parts)


def split_css(css):
    """把 @media (prefers-color-scheme:dark){...} 从浅色基础样式里拆出来，
    转成 html[data-theme="dark"] 作用域的规则，交给页面上的深浅色切换按钮控制。"""
    light, dark, pos = [], [], 0
    while True:
        m = DARK_MEDIA.search(css, pos)
        if not m:
            light.append(css[pos:])
            break
        light.append(css[pos:m.start()])
        i, depth = m.end(), 1
        while i < len(css) and depth:
            if css[i] == "{":
                depth += 1
            elif css[i] == "}":
                depth -= 1
            i += 1
        inner = css[m.end():i - 1]
        for sel, body in _split_top_rules(inner):
            if not sel or sel.startswith("@"):
                continue
            dark.append("%s{%s}" % (_scope_selector(sel), body))
        pos = i
    return "".join(light), "\n".join(dark)


def read_css():
    site = read_text(os.path.join(RAW, "site.css"))
    exam = read_text(os.path.join(RAW, "exam.css"))
    light1, dark1 = split_css(site)
    light2, dark2 = split_css(exam)
    return light1 + "\n" + light2, dark1 + "\n" + dark2


def label_of(code):
    y, m = code.split("-")
    return "%s年%s月" % (y, int(m))


def extract_exam_sections(html):
    secs = re.findall(r'<section class="xgrp".*?</section>', html, flags=re.S)
    out = "\n".join(secs)
    out = re.sub(r"<script\b.*?</script>", "", out, flags=re.S)
    return out


def count_questions(html):
    return html.count('data-correct="1"')


def build_one(code, css, dark_css):
    src = os.path.join(PAPERS, code)
    if not os.path.isdir(src):
        raise SystemExit("找不到考次目录: " + src)

    vocab = extract_exam_sections(read_text(os.path.join(src, "vocab.html")))
    reading = extract_exam_sections(read_text(os.path.join(src, "reading.html")))
    listening_raw = read_text(os.path.join(src, "listening.html"))
    listening = extract_exam_sections(listening_raw)

    # 听力音频指向原始音频目录（相对 quiz/<code>/index.html）
    audio_rel = "../../papers/N2/%s/audio/%%s" % code

    def localize_audio(m):
        return 'src="%s"' % (audio_rel % os.path.basename(m.group(1)))

    listening = re.sub(r'src="(https://media\.learnwithsubs\.uk/m/[^"]+\.mp3)"', localize_audio, listening)

    # 音频引用缺失校验
    names = set(os.path.basename(u) for u in re.findall(r'src="(https://media\.learnwithsubs\.uk/m/[^"]+\.mp3)"', listening_raw))
    missing = [n for n in names if not os.path.exists(os.path.join(src, "audio", n))]
    if missing:
        raise SystemExit("[%s] 缺少音频: %s" % (code, missing[:5]))

    label = label_of(code)
    counts = {
        "vocab": count_questions(vocab),
        "reading": count_questions(reading),
        "listening": count_questions(listening),
    }

    html = TEMPLATE
    html = html.replace("__CSS__", css)
    html = html.replace("__DARK_CSS__", dark_css)
    html = html.replace("__VOCAB__", vocab).replace("__READING__", reading).replace("__LISTENING__", listening)
    # 有原版完整听力音频（papers/N2/<考次>/audio/full.mp3）时直接用它（含例题/指示/留白），否则退回播放列表
    full_attr = (' data-full="../../papers/N2/%s/audio/full.mp3"' % code) if os.path.exists(os.path.join(src, "audio", "full.mp3")) else ''
    html = html.replace("__FULL_ATTR__", full_attr)
    html = html.replace("__CODE__", code)
    html = html.replace("__LABEL__", label)
    html = html.replace("__TITLE__", "JLPT N2 · %s · 模拟考" % label)

    outdir = os.path.join(QUIZ, code)
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print("written %s  (%d chars, %d+%d+%d=%d 题)" % (
        os.path.relpath(out, ROOT), len(html),
        counts["vocab"], counts["reading"], counts["listening"],
        counts["vocab"] + counts["reading"] + counts["listening"]))
    return counts


def session_list():
    if not os.path.isdir(PAPERS):
        raise SystemExit("找不到真题目录: " + PAPERS)
    codes = [c for c in os.listdir(PAPERS) if re.match(r"^\d{4}-\d{2}$", c) and os.path.isdir(os.path.join(PAPERS, c))]
    return sorted(codes, reverse=True)


def build_levels():
    """N1 / N3 占位页（筹备中）：quiz/n1/index.html、quiz/n3/index.html，复用索引页模板与样式。"""
    for lv in ("N1", "N3"):
        h = HUB_TEMPLATE
        repl = [
            ("<title>JLPT N2 真题 · 模拟考合集</title>", "<title>JLPT %s 真题 · 筹备中</title>" % lv),
            ("  <div class=\"logo\">N2</div>", "  <div class=\"logo\">%s</div>" % lv),
            ("  <div class=\"brand\">真题模拟考 <small>2010–2026 · 本地离线</small>", "  <div class=\"brand\">真题模拟考 <small>%s · 筹备中</small>" % lv),
            ("      <h1><i>N2</i>历年真题 · 模拟考</h1>", "      <h1><i>%s</i>筹备中 · 暂未收录</h1>" % lv),
            ("      <p>每套都是独立页面：计时（Ⅰ 105 分 / Ⅱ 50 分）、自动存档、交卷计分、导出 JSON。音频已本地化，断网可做。<br>做题次数只统计「完整做完」的卷子：言語知識・読解・聴解 全部题目作答后交卷才计 1 次，并自动保存一份 JSON 到 <code>quiz/history</code>（首次交卷按提示选择并授权一次该文件夹，以后不再询问；取消或失败则自动下载）。</p>",
             "      <p>%s 的真题、音频与页面都还没接，先把位置留在这里——等有用户需求再考虑补齐。目前整套工具只做了 <b>N2</b>：32 回真题，计时 / 交卷存档 / 错题索引 / 看解析全都有。</p>" % lv),
            ("    <div class=\"legend\"><span>「旧题型」为 2019 年及以前的卷面结构（题数略多），语法题量不同但考点一致。</span></div>",
             "    <div class=\"legend\"><span>想催更 N1 / N3？去 <a href=\"https://github.com/White-REN/ren-jlpt/issues\" target=\"_blank\" rel=\"noopener\">GitHub 提 issue</a>，或在 <a href=\"https://ren.spirgen.com\" target=\"_blank\" rel=\"noopener\">ren.spirgen.com</a> 留言。</span></div>"),
            ("  <div class=\"grid\" id=\"grid\">\n__CARDS__\n  </div>",
             "  <div class=\"soonbox\">\n"
             "    <span class=\"soon-badge\">%s · 筹备中</span>\n"
             "    <h2>这里暂时只有一张饼</h2>\n"
             "    <p>N1 / N3 的题源、音频与页面都还没接；真要做，也是把 N2 这套流程再跑一遍，等有人真的需要再动手。<br>现在可以先做 <b>N2</b> —— 32 回真题、计时、交卷存档、错题索引、看解析与听力重听都已经能用。</p>\n"
             "    <div class=\"soon-actions\"><a class=\"soon-btn\" href=\"../index.html\">← 回到 N2 模拟考</a><a class=\"soon-ghost\" href=\"../../index.html\">返回级别选择</a></div>\n"
             "  </div>" % lv),
        ]
        for a, b in repl:
            assert h.count(a) == 1, (lv, a[:60], h.count(a))
            h = h.replace(a, b, 1)
        foot_old = '<footer>分数为「正确率 × 60」估算（官方为尺度得点）· 全部题目作答后交卷才计入 1 次并自动导出存档 · 建议先做 2024-12 摸底 · 历史与错题分析见「历史记录」 · <span class="by">BY</span> <a class="ren" href="https://ren.spirgen.com" target="_blank" rel="noopener" title="REN · ren.spirgen.com">REN</a> · <a class="ren-url" href="https://ren.spirgen.com" target="_blank" rel="noopener">ren.spirgen.com</a></footer>'
        assert h.count(foot_old) == 1
        h = h.replace(foot_old, '<footer>%s 目前为占位页（筹备中）· 仅 N2 可用 · <span class="by">BY</span> <a class="ren" href="https://ren.spirgen.com" target="_blank" rel="noopener" title="REN · ren.spirgen.com">REN</a> · <a class="ren-url" href="https://ren.spirgen.com" target="_blank" rel="noopener">ren.spirgen.com</a></footer>' % lv, 1)
        outdir = os.path.join(QUIZ, lv.lower())
        os.makedirs(outdir, exist_ok=True)
        with open(os.path.join(outdir, "index.html"), "w", encoding="utf-8") as f:
            f.write(h)
        print("written quiz/%s/index.html  (占位页)" % lv.lower())


def build_hub(css, info):
    cards = []
    for i, code in enumerate(info["codes"]):
        label = label_of(code)
        c = info["counts"].get(code) or {}
        total = c.get("vocab", 0) + c.get("reading", 0) + c.get("listening", 0)
        aud = info["audio"].get(code, 0)
        old = code < "2020-12"
        tags = []
        if code == info["codes"][0]:
            tags.append('<span class="tag new">最新</span>')
        if code == "2024-12":
            tags.append('<span class="tag rec">摸底推荐</span>')
        if old:
            tags.append('<span class="tag old">旧题型</span>')
        cards.append(
            '    <a class="card" href="%s/index.html" data-code="%s" data-total="%d">\n'
            '      <div class="c-top"><span class="c-date">%s</span>%s</div>\n'
            '      <div class="c-meta"><span>%d 题</span><span>%d 段音频</span></div>\n'
            '      <div class="c-state" data-state="%s">开始 →</div>\n'
            '    </a>' % (code, code, total, label, "".join(tags), total, aud, code)
        )
    cards_html = "\n".join(cards)

    html = HUB_TEMPLATE.replace("__CSS__", css).replace("__CARDS__", cards_html)
    out = os.path.join(QUIZ, "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print("written quiz/index.html  (%d 套卷)" % len(info["codes"]))


def build_history():
    outdir = os.path.join(QUIZ, "history")
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(HISTORY_TEMPLATE)
    print("written quiz/history/index.html  (%d chars)" % len(HISTORY_TEMPLATE))


def main():
    codes = session_list()
    args = sys.argv[1:]
    todo = codes
    if args:
        todo = [c for c in args if c in codes]
        if not todo:
            raise SystemExit("未知考次: %s（可选：%s）" % (" ".join(args), ", ".join(codes)))

    css, dark_css = read_css()
    counts = {}
    for code in todo:
        counts[code] = build_one(code, css, dark_css)

    # 索引需要所有考次的题数与音频数
    all_counts = {}
    audio = {}
    for code in codes:
        if code in counts:
            all_counts[code] = counts[code]
        else:
            try:
                v = extract_exam_sections(read_text(os.path.join(PAPERS, code, "vocab.html")))
                r = extract_exam_sections(read_text(os.path.join(PAPERS, code, "reading.html")))
                l = extract_exam_sections(read_text(os.path.join(PAPERS, code, "listening.html")))
                all_counts[code] = {
                    "vocab": count_questions(v),
                    "reading": count_questions(r),
                    "listening": count_questions(l),
                }
            except OSError:
                pass
        adir = os.path.join(PAPERS, code, "audio")
        audio[code] = len([f for f in os.listdir(adir) if f.endswith(".mp3")]) if os.path.isdir(adir) else 0

    build_hub(css, {"codes": codes, "counts": all_counts, "audio": audio})
    build_history()
    build_levels()


HUB_TEMPLATE = r'''<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>JLPT N2 真题 · 模拟考合集</title>
<script>try{if('onpagereveal' in window)document.documentElement.classList.add('vt')}catch(e){}</script>
<style>
:root{
  --red:#e60012; --red-soft:#ffe9ea;
  --bg:#eef0f3; --card:#ffffff; --soft:#f5f6f8;
  --text:#1d1d1f; --muted:#6f7078; --line:rgba(0,0,0,.08);
  --shadow:0 10px 30px rgba(20,20,30,.07);
  --radius:22px;
}
html[data-theme="dark"]{
  --red:#ff3b47; --red-soft:#3a2326;
  --bg:#16171a; --card:#202228; --soft:#2a2d34;
  --text:#e9eaee; --muted:#9a9fab; --line:rgba(255,255,255,.10);
  --shadow:0 10px 30px rgba(0,0,0,.35);
}
*{box-sizing:border-box}
/* 滚动条：与考卷页同一套风格（细、圆角、无箭头，悬停变红）；macOS 保留系统原生浮层滚动条 */
html:not([data-os="mac"])::-webkit-scrollbar,
html:not([data-os="mac"]) ::-webkit-scrollbar{width:10px;height:10px}
html:not([data-os="mac"]) ::-webkit-scrollbar-track{background:transparent}
html:not([data-os="mac"]) ::-webkit-scrollbar-thumb{background:var(--sb);border-radius:999px;border:2px solid transparent;background-clip:padding-box}
html:not([data-os="mac"]) ::-webkit-scrollbar-thumb:hover{background:var(--sb-hover);border:2px solid transparent;background-clip:padding-box}
html:not([data-os="mac"]) ::-webkit-scrollbar-thumb:active{background:var(--sb-hover);border:2px solid transparent;background-clip:padding-box}
html:not([data-os="mac"]) ::-webkit-scrollbar-button{display:none;width:0;height:0}
html:not([data-os="mac"]) ::-webkit-scrollbar-corner{background:transparent}
html:not([data-os="mac"]) .tblwrap::-webkit-scrollbar{width:8px;height:8px}
@supports not selector(::-webkit-scrollbar){
  html:not([data-os="mac"]) *{scrollbar-width:thin;scrollbar-color:var(--sb) transparent}
}
html,body{margin:0;padding:0}
body{
  background:var(--bg); color:var(--text);
  font-family:"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",system-ui,-apple-system,sans-serif;
  -webkit-font-smoothing:antialiased; transition:background .2s,color .2s;
}
header{
  position:sticky;top:0;z-index:50;height:58px;display:flex;align-items:center;gap:12px;
  padding:0 18px;background:var(--card);border-bottom:1px solid var(--line);
}
.logo{width:32px;height:32px;border-radius:10px;background:var(--red);color:#fff;font-weight:800;font-size:13px;display:grid;place-items:center;flex:none}
.brand{display:flex;align-items:baseline;gap:8px;font-weight:800;font-size:17px;letter-spacing:-.2px}
.brand small{font-weight:500;font-size:12px;color:var(--muted);letter-spacing:0}
.brand .by{font-weight:600;font-size:11.5px;letter-spacing:.04em;color:var(--muted);opacity:.9;margin-left:2px}
.brand .by a{color:var(--red);font-weight:800;letter-spacing:.14em;text-decoration:none;border-bottom:1px dotted transparent;transition:border-color .15s ease,opacity .15s ease}
.brand .by a:hover{border-color:var(--red);opacity:.85}
footer .by{font-weight:700;letter-spacing:.08em;color:var(--muted)}
footer a.ren{color:var(--red);font-weight:800;letter-spacing:.12em;text-decoration:none;border-bottom:1px dotted transparent;transition:border-color .15s ease,opacity .15s ease}
footer a.ren:hover{border-color:var(--red);opacity:.85}
footer a.ren-url{color:var(--muted);text-decoration:none;border-bottom:1px dotted var(--line)}
footer a.ren-url:hover{color:var(--red);border-color:var(--red)}
.spacer{flex:1}
.hbtn{
  border:1px solid var(--line);background:var(--soft);color:var(--text);font:inherit;font-size:13px;
  padding:8px 14px;border-radius:999px;cursor:pointer;transition:.15s;text-decoration:none;
  display:inline-flex;align-items:center;gap:4px;
}
.hbtn:hover{border-color:var(--red);color:var(--red)}
main{max-width:1060px;margin:0 auto;padding:26px 18px 70px}
.hero{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap;margin:6px 2px 18px}
.hero h1{font-size:26px;margin:0;letter-spacing:-.3px}
.hero h1 i{font-style:normal;background:var(--red);color:#fff;border-radius:8px;padding:2px 9px;font-size:15px;margin-right:8px;vertical-align:2px}
.hero p{margin:8px 0 0;color:var(--muted);font-size:13px;line-height:1.7}
.legend{display:flex;gap:8px;flex-wrap:wrap;font-size:12px;color:var(--muted)}
.legend a{color:var(--red);font-weight:700;text-decoration:none;border-bottom:1px dotted var(--red)}
.soonbox{margin-top:8px;background:var(--card);border:1px dashed var(--line);border-radius:22px;padding:38px 28px 36px;box-shadow:var(--shadow);text-align:center}
.soon-badge{display:inline-block;font-size:11px;font-weight:800;letter-spacing:.14em;color:var(--red);background:var(--red-soft);border-radius:999px;padding:4px 13px}
.soonbox h2{margin:16px 0 8px;font-size:21px;letter-spacing:-.2px}
.soonbox p{margin:0 auto;max-width:540px;color:var(--muted);font-size:13.5px;line-height:1.9}
.soonbox p b{color:var(--text)}
.soon-actions{margin-top:22px}
.soon-ghost{display:inline-block;margin-left:14px;color:var(--muted);font-size:13px;font-weight:700;text-decoration:none;border-bottom:1px dotted var(--line);vertical-align:middle}
.soon-ghost:hover{color:var(--red);border-color:var(--red)}
.soon-btn{display:inline-block;background:var(--red);color:#fff;text-decoration:none;font-size:14px;font-weight:700;padding:11px 22px;border-radius:999px;transition:opacity .15s ease,transform .1s ease}
.soon-btn:hover{opacity:.9}
.soon-btn:active{transform:scale(.98)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px}
.card{
  display:block;background:var(--card);border:1px solid var(--line);border-radius:18px;
  padding:16px 16px 14px;text-decoration:none;color:var(--text);box-shadow:var(--shadow);
  transition:transform .12s,border-color .12s;
}
.card:hover{transform:translateY(-2px);border-color:var(--red)}
.c-top{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:8px}
.c-date{font-size:18px;font-weight:800;letter-spacing:-.2px}
.tag{font-size:10px;font-weight:700;padding:2px 7px;border-radius:999px;background:var(--red-soft);color:var(--red)}
.tag.old{background:var(--soft);color:var(--muted)}
.c-meta{display:flex;gap:10px;font-size:12px;color:var(--muted);margin-bottom:12px}
.c-state{font-size:12.5px;font-weight:700;color:var(--red)}
.c-state.done{color:#1d7a46}
html[data-theme="dark"] .c-state.done{color:#63d18d}
.c-state b{font-variant-numeric:tabular-nums}
footer{text-align:center;color:var(--muted);font-size:12px;margin-top:28px;line-height:1.8}
@keyframes pageIn{from{opacity:0}to{opacity:1}}
main{animation:pageIn .3s cubic-bezier(.22,.8,.28,1) both}
.card:active{transform:translateY(0) scale(.985)}
@media (prefers-reduced-motion: reduce){
  *,*::before,*::after{animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important;transition-delay:0s!important}
}

/* ===== 移动端 / 平板适配（手机、iPad） ===== */
html{-webkit-text-size-adjust:100%;-webkit-tap-highlight-color:transparent}
a,button{touch-action:manipulation}
@media (max-width:700px){
  header{padding:0 12px;gap:8px;height:54px}
  .logo{width:28px;height:28px;border-radius:8px;font-size:12px}
  .brand{font-size:15px;white-space:nowrap;gap:5px;min-width:0}
  .brand small,.brand .by{display:none}
  .hbtn{padding:7px 11px;font-size:12.5px}
  main{padding:18px 12px 60px}
  .hero{margin:4px 0 14px;gap:10px}
  .hero h1{font-size:21px}
  .hero h1 i{font-size:13px;padding:2px 7px;margin-right:6px}
  .hero p{font-size:12.5px;line-height:1.75}
  .legend{font-size:11.5px}
  .grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
  .card{padding:13px 12px 12px;border-radius:15px}
  .c-date{font-size:16px}
  .c-top{gap:5px;margin-bottom:6px}
  .c-meta{font-size:11.5px;gap:8px;margin-bottom:9px}
  .c-state{font-size:12px}
  footer{font-size:11.5px;margin-top:20px}
  .soonbox{padding:28px 18px 26px;border-radius:18px}
  .soonbox h2{font-size:19px}
  .soonbox p{font-size:13px;line-height:1.85}
  .soon-ghost{margin-left:8px;font-size:12.5px}
}
@media (max-width:340px){
  .grid{grid-template-columns:1fr}
}
@media (hover:none), (pointer:coarse){
  .hbtn{min-height:38px}
  .soon-btn{min-height:44px}
  .card:active{transform:scale(.985)}
  .soon-btn:active{transform:scale(.97)}
  .hbtn:active{transform:scale(.97)}
}

/* ===== 跨页面切换动效（View Transitions）：主页 ↔ 试卷 ↔ 历史页 淡入滑出 ===== */
@view-transition{navigation:auto}
html.vt main{animation:none}
html.vt #main:not(.layout-swap){animation:none}
@keyframes pgVtOld{to{opacity:0;transform:translateY(-8px) scale(.995)}}
@keyframes pgVtNew{from{opacity:0;transform:translateY(10px) scale(.995)}to{opacity:1;transform:none}}
::view-transition{background:var(--bg)}
::view-transition-group(root){animation-duration:.34s;animation-timing-function:cubic-bezier(.22,.8,.28,1)}
::view-transition-old(root){animation:pgVtOld .15s ease both}
::view-transition-new(root){animation:pgVtNew .3s cubic-bezier(.22,.8,.28,1) .04s both}
@media (prefers-reduced-motion: reduce){
  ::view-transition-group(root),::view-transition-old(root),::view-transition-new(root){animation-duration:.001ms!important;animation-delay:0s!important}
}
</style>
</head>
<body>
<header>
  <div class="logo">N2</div>
  <div class="brand">真题模拟考 <small>2010–2026 · 本地离线</small><span class="by">by <a href="https://ren.spirgen.com" target="_blank" rel="noopener" title="REN · ren.spirgen.com">REN</a></span></div>
  <div class="spacer"></div>
  <a class="hbtn" href="history/index.html">历史记录 · 错题</a>
  <button class="hbtn" id="themeBtn">深色</button>
</header>
<main>
  <div class="hero">
    <div>
      <h1><i>N2</i>历年真题 · 模拟考</h1>
      <p>每套都是独立页面：计时（Ⅰ 105 分 / Ⅱ 50 分）、自动存档、交卷计分、导出 JSON。音频已本地化，断网可做。<br>做题次数只统计「完整做完」的卷子：言語知識・読解・聴解 全部题目作答后交卷才计 1 次，并自动保存一份 JSON 到 <code>quiz/history</code>（首次交卷按提示选择并授权一次该文件夹，以后不再询问；取消或失败则自动下载）。</p>
    </div>
    <div class="legend"><span>「旧题型」为 2019 年及以前的卷面结构（题数略多），语法题量不同但考点一致。</span></div>
  </div>
  <div class="grid" id="grid">
__CARDS__
  </div>
  <footer>分数为「正确率 × 60」估算（官方为尺度得点）· 全部题目作答后交卷才计入 1 次并自动导出存档 · 建议先做 2024-12 摸底 · 历史与错题分析见「历史记录」 · <span class="by">BY</span> <a class="ren" href="https://ren.spirgen.com" target="_blank" rel="noopener" title="REN · ren.spirgen.com">REN</a> · <a class="ren-url" href="https://ren.spirgen.com" target="_blank" rel="noopener">ren.spirgen.com</a></footer>
</main>
<script>
(function(){
  'use strict';
  try{ if(/Mac/i.test(navigator.platform||'')) document.documentElement.dataset.os = 'mac'; }catch(e){}
  var KEY = 'runjp-theme';
  function setTheme(t){
    document.documentElement.dataset.theme = t;
    document.getElementById('themeBtn').textContent = t === 'dark' ? '浅色' : '深色';
    localStorage.setItem(KEY, t);
  }
  document.getElementById('themeBtn').onclick = function(){
    setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  };
  setTheme(localStorage.getItem(KEY) || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
})();
</script>
</body>
</html>
'''

TEMPLATE = r'''<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<script>try{document.documentElement.dataset.theme=localStorage.getItem('runjp-theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');if(/Mac/i.test(navigator.platform||''))document.documentElement.dataset.os='mac';if('onpagereveal' in window)document.documentElement.classList.add('vt')}catch(e){}</script>
<style>
__CSS__
</style>
<style>
/* ===== 原站深色配色（已改为 html[data-theme="dark"] 作用域） ===== */
__DARK_CSS__
</style>
<style>
/* ===== 主题变量（浅 / 深） ===== */
:root{
  --pg-bg:#f3f4f6; --pg-text:#1d1d1f; --pg-card:#ffffff; --pg-card-line:rgba(0,0,0,.07);
  --pg-shadow:0 4px 18px rgba(0,0,0,.06); --pg-muted:#5b6069; --pg-dim:#8a8f98;
  --pg-line:#e2e2e6; --pg-opt-bg:#ffffff; --pg-opt-hover:#fff7f7; --pg-picked:#fff1f1; --pg-picked-line:#e60012;
  --pg-ok-bg:#e9f7ef; --pg-ok:#2e9d5b; --pg-ng-bg:#fdecec; --pg-ng:#e24b4a;
  --pg-blank:#fff3c4; --pg-chip:#1d1d1f;
  --pg-modal-bg:#ffffff; --pg-modal-line:#eeeeee;
  --pg-sb:#c6cad2; --pg-sb-hover:#e60012;
}
html[data-theme="dark"]{
  --pg-bg:#16171a; --pg-text:#e9eaee; --pg-card:#202228; --pg-card-line:rgba(255,255,255,.10);
  --pg-shadow:0 4px 18px rgba(0,0,0,.35); --pg-muted:#a7acb6; --pg-dim:#8f95a0;
  --pg-line:#343842; --pg-opt-bg:#272a31; --pg-opt-hover:#2b2e36; --pg-picked:#2f323a; --pg-picked-line:#ff4d5a;
  --pg-ok-bg:#1f3328; --pg-ok:#57c98a; --pg-ng-bg:#3a2326; --pg-ng:#ff7b7b;
  --pg-blank:#4a3f14; --pg-chip:#3a3d45;
  --pg-modal-bg:#202228; --pg-modal-line:#343842;
  --pg-sb:#4b505d; --pg-sb-hover:#ff4d5a;
}

/* ===== 滚动条：细、圆角、无箭头，悬停变主题红 =====
   macOS 保留系统原生的浮层滚动条（自动隐藏），不套这套经典样式；其它平台照旧 */
html:not([data-os="mac"])::-webkit-scrollbar,
html:not([data-os="mac"]) ::-webkit-scrollbar{width:10px;height:10px}
html:not([data-os="mac"]) ::-webkit-scrollbar-track{background:transparent}
html:not([data-os="mac"]) ::-webkit-scrollbar-thumb{background:var(--pg-sb);border-radius:999px;border:2px solid transparent;background-clip:padding-box}
html:not([data-os="mac"]) ::-webkit-scrollbar-thumb:hover{background:var(--pg-sb-hover);border:2px solid transparent;background-clip:padding-box}
html:not([data-os="mac"]) ::-webkit-scrollbar-thumb:active{background:var(--pg-sb-hover);border:2px solid transparent;background-clip:padding-box}
html:not([data-os="mac"]) ::-webkit-scrollbar-button{display:none;width:0;height:0}
html:not([data-os="mac"]) ::-webkit-scrollbar-corner{background:transparent}
/* 阅读/問題9 左侧文章栏、答题卡、记录表用稍细一点的滚动条 */
html:not([data-os="mac"]) .pmode::-webkit-scrollbar,
html:not([data-os="mac"]) .xs.xg>.gwrap:first-child:nth-last-child(2)::-webkit-scrollbar,
html:not([data-os="mac"]) #card::-webkit-scrollbar{width:8px;height:8px}
@supports not selector(::-webkit-scrollbar){
  html:not([data-os="mac"]) *{scrollbar-width:thin;scrollbar-color:var(--pg-sb) transparent}
}

/* ===== 覆盖：考试模式 ===== */
html,body{background:var(--pg-bg)!important;color:var(--pg-text)!important}
rt{display:none!important}
details,.xq-an,.ansbox,.ansline,.btns,.expbox,.filled,.clue,.opta,.ozh,.ores,.mini,.ozh2,
.xs.xg>.gwrap>.sec,.xs.xg>.gwrap>.src
{display:none!important}
.gloss,.fix,.res,.mark,.dist,.pzh,.pane-zh,.zs,.cn,.cn2,.zh,.taphint,.segmented,
.seg,.prompt+.seg,.askhint,.xq-an *{display:none!important}
.gloss,.fix,.dist{display:none!important}
body{padding-top:calc(var(--bar-h, 60px) + 14px)!important;margin:0!important}
body>header, body>nav, footer, .mainnav{display:none!important}

/* 顶栏 */
#n2bar{position:fixed;top:0;left:0;right:0;z-index:9999;background:#1d1d1f;color:#fff;
  display:flex;align-items:center;gap:10px;padding:10px 14px;font-family:"PingFang SC","Microsoft YaHei",sans-serif;
  box-shadow:0 2px 12px rgba(0,0,0,.25);flex-wrap:wrap}
#n2bar .brand{font-weight:800;letter-spacing:.3px;margin-right:6px;white-space:nowrap;color:#fff}
#n2bar .brand i{display:inline-block;background:#e60012;border-radius:6px;padding:2px 7px;font-style:normal;margin-right:6px}
#n2bar .lnk{color:#b8b8be;text-decoration:none;font-size:12px;white-space:nowrap}
#n2bar .lnk:hover{color:#fff}
#n2bar button{background:#2c2c2e;color:#fff;border:1px solid #3a3a3c;border-radius:999px;
  padding:7px 14px;font-size:13px;cursor:pointer;font-family:inherit;
  transition:background .18s ease,border-color .18s ease,color .18s ease,opacity .18s ease}
#n2bar button:hover{border-color:#e60012}
#n2bar button.on{background:#e60012;border-color:#e60012}
#n2bar button:disabled{opacity:.45;cursor:default}
#n2bar .sp{flex:1}
#n2bar .stat{font-size:12px;color:#b8b8be}
#n2bar #clock{font-variant-numeric:tabular-nums;font-weight:800;font-size:18px;min-width:84px;text-align:center}
#n2bar #clock.warn{color:#ff5b5b}
#n2bar #editor{display:none}
#n2bar #clock{
  background:#2c2c2e;border-radius:10px;padding:4px 10px}

/* 题目区 */
#main{max-width:900px;margin:0 auto;padding:0 14px 80px;animation:pageIn .32s cubic-bezier(.22,.8,.28,1) both}
.ren-foot{margin:26px 0 0;text-align:center;font-size:12px;color:var(--pg-dim);letter-spacing:.04em;line-height:1.8}
.ren-foot a.ren{color:var(--pg-picked-line);font-weight:800;letter-spacing:.16em;text-decoration:none;border-bottom:1px dotted transparent;transition:border-color .15s ease,opacity .15s ease}
.ren-foot a.ren:hover{border-color:currentColor;opacity:.85}
.ren-foot a.ren-url{color:var(--pg-dim);text-decoration:none;border-bottom:1px dotted var(--pg-line)}
.ren-foot a.ren-url:hover{color:var(--pg-picked-line);border-color:currentColor}
.tabpage{display:none}
.tabpage.show{display:block}
.tabpage.page-enter{animation:secIn .26s cubic-bezier(.22,.8,.28,1) both}
@keyframes pageIn{from{opacity:0}to{opacity:1}}
@keyframes secIn{from{opacity:0;transform:translateY(9px)}to{opacity:1;transform:none}}
.xq{background:var(--pg-card);color:var(--pg-text);border-radius:18px;padding:20px 24px;margin:18px 0;
  box-shadow:var(--pg-shadow);border:1px solid var(--pg-card-line)}
.xq h3{font-size:15px;margin:0 0 8px;color:var(--pg-muted)}
.xq .xq-no{color:#e60012;font-weight:800;text-decoration:none}
.xq .xq-kind{font-size:12px;color:var(--pg-dim);margin-left:8px}
.sentence,.qtext,.q-text,.para .pjp{font-size:19px;line-height:1.9;margin:8px 0;color:var(--pg-text)}
.headword{margin:6px 0}
.headword .w{font-size:26px;font-weight:800}
.headword .r{font-size:13px;color:var(--pg-dim)}
.xgh{font-size:20px;margin:34px 0 4px;font-weight:800;display:flex;align-items:center;gap:10px;color:var(--pg-text)}
.xgh .xgk{font-size:12px;color:var(--pg-dim);font-weight:400}
.xq-h{margin:0 0 6px}
.opts,.options,.qopts{list-style:none;padding:0;margin:10px 0 0}
.opts li,.options li,.options>.opt,.qopts>.qopt,.qopts>.opt{
  display:flex;gap:8px;align-items:flex-start;padding:9px 12px;border:1.5px solid var(--pg-line);
  border-radius:12px;margin:7px 0;cursor:pointer;font-size:17px;line-height:1.7;background:var(--pg-opt-bg);color:var(--pg-text);transition:.12s}
.opts li:hover,.options li:hover,.options>.opt:hover,.qopts>.qopt:hover,.qopts>.opt:hover{border-color:var(--pg-picked-line);background:var(--pg-opt-hover)}
.opts li.picked,.options li.picked,.options>.opt.picked,.qopts>.qopt.picked,.qopts>.opt.picked{
  border-color:var(--pg-picked-line);background:var(--pg-picked);font-weight:700;
  box-shadow:inset 0 0 0 1px var(--pg-picked-line)}
/* 选中的选项：序号变实心红胶囊 + 右侧「已选」标签，一眼可见 */
.opts li.picked .n,.options li.picked .no,.options li.picked .num,.qopts li.picked .num,.qopts li.picked .no{
  background:var(--pg-picked-line);color:#fff;border-radius:6px;padding:0 5px;min-width:18px;text-align:center}
.opts li.picked::after,.options li.picked::after,.options>.opt.picked::after,.qopts>.qopt.picked::after,.qopts>.opt.picked::after{
  content:'已选';flex:none;margin-left:auto;align-self:center;background:var(--pg-picked-line);color:#fff;
  font-size:11px;font-weight:700;line-height:1;padding:3px 8px;border-radius:999px;white-space:nowrap}
.n .no .num .onum,.onum{color:var(--pg-picked-line);font-weight:800;margin-right:4px;flex:none}
/* 听力概要理解/即時応答/統合理解：纯序号选项保持居中，选中时不加「已选」文字胶囊，只变红与实心序号 */
.options.numonly li{align-items:center}
.options.numonly li .mark{display:none}
.options.numonly li.picked::after{content:none;display:none}
.options.numonly li.picked .num{border-radius:50%;width:26px;height:26px;min-width:26px;padding:0;display:inline-flex;align-items:center;justify-content:center;line-height:1}

.options li>.num,.opt>.no,.opt>.n{flex:none}
.correct,.opt.correct{background:var(--pg-ok-bg)!important;border-color:var(--pg-ok)!important}
.wrong,.opt.wrong{background:var(--pg-ng-bg)!important;border-color:var(--pg-ng)!important}
/* 深色下内层题块不再单独铺底，避免白卡片里出现一条更深色的横带 */
html[data-theme="dark"] .xq .xv,html[data-theme="dark"] .xq .xg{background:transparent}

.qblock{margin:16px 0;padding-top:8px;border-top:1px dashed var(--pg-line)}
.qhead{font-size:17px;line-height:1.8;color:var(--pg-text)}
.qhead .qno{display:inline-block;background:#e60012;color:#fff;border-radius:8px;
  padding:1px 8px;font-weight:800;margin-right:6px;font-size:14px}

/* 阅读 */
.rwrap{margin:4px 0}
.paper{font-size:17px;line-height:2;color:var(--pg-text)}
.q{margin:22px 0 6px;font-size:17px;font-weight:600;line-height:1.8;color:var(--pg-text)}
.qmark{display:inline-block;background:var(--pg-chip);color:#fff;border-radius:6px;padding:1px 7px;
  font-size:12px;margin-right:6px;font-weight:700}

/* 听力 */
.anki-card .center{margin:6px 0 12px}
.audio-label{font-size:12px;color:var(--pg-dim);margin-right:8px}
.audio-label~audio{max-width:520px}
audio{height:38px}

/* 结果面板 */
#result{display:flex;position:fixed;inset:0;background:rgba(20,20,24,.55);z-index:10000;
  align-items:flex-start;justify-content:center;padding:60px 16px;overflow:auto;
  opacity:0;visibility:hidden;pointer-events:none;transition:opacity .2s ease,visibility 0s linear .22s}
#result.show{opacity:1;visibility:visible;pointer-events:auto;transition:opacity .2s ease,visibility 0s linear 0s}
#result .card{background:var(--pg-modal-bg);color:var(--pg-text);border-radius:22px;max-width:560px;width:100%;padding:26px 28px;
  box-shadow:0 20px 60px rgba(0,0,0,.3);font-family:"PingFang SC","Microsoft YaHei",sans-serif;
  transform:translateY(16px) scale(.97);opacity:.55;
  transition:transform .26s cubic-bezier(.22,.8,.28,1),opacity .2s ease}
#result.show .card{transform:none;opacity:1}
#result h2{margin:0 0 4px;font-size:22px;color:var(--pg-text)}
#result .sub{color:var(--pg-dim);font-size:13px;margin-bottom:14px}
#result table{width:100%;border-collapse:collapse;font-size:15px;margin:12px 0}
#result th,#result td{padding:9px 8px;border-bottom:1px solid var(--pg-modal-line);text-align:left}
#result th{color:var(--pg-dim);font-weight:600;font-size:12px}
#result td.num{text-align:right;font-variant-numeric:tabular-nums}
#result .total{font-size:34px;font-weight:800}
#result .verdict{display:inline-block;border-radius:8px;padding:3px 10px;font-weight:700;font-size:13px}
#result .ok{background:var(--pg-ok-bg);color:var(--pg-ok)}
#result .ng{background:var(--pg-ng-bg);color:var(--pg-ng)}
#result .tip{font-size:12px;color:var(--pg-dim);line-height:1.7;margin-top:10px}
#result .notice{margin-top:12px;padding:10px 12px;border-radius:10px;background:var(--pg-ng-bg);color:var(--pg-ng);
  font-size:13px;font-weight:600;line-height:1.7}
#result .notice.ok{background:var(--pg-ok-bg);color:var(--pg-ok)}
#result .tip.ok{color:var(--pg-ok)}
#result .row{display:flex;gap:8px;margin-top:14px;flex-wrap:wrap}
#result button{flex:1;min-width:120px;border-radius:10px;border:1px solid var(--pg-line);background:var(--pg-opt-bg);color:var(--pg-text);
  padding:11px 10px;cursor:pointer;font-family:inherit;font-size:14px}
#result button.red{background:#e60012;border-color:#e60012;color:#fff}
#result button:hover{opacity:.9}

/* 交卷 / 暂存 选择弹窗 */
#actionModal{display:flex;position:fixed;inset:0;background:rgba(20,20,24,.55);z-index:10001;
  align-items:flex-start;justify-content:center;padding:60px 16px;overflow:auto;
  opacity:0;visibility:hidden;pointer-events:none;transition:opacity .2s ease,visibility 0s linear .22s}
#actionModal.show{opacity:1;visibility:visible;pointer-events:auto;transition:opacity .2s ease,visibility 0s linear 0s}
#actionModal .card{background:var(--pg-modal-bg);color:var(--pg-text);border-radius:22px;max-width:520px;width:100%;padding:26px 28px;
  box-shadow:0 20px 60px rgba(0,0,0,.3);font-family:"PingFang SC","Microsoft YaHei",sans-serif;
  transform:translateY(16px) scale(.97);opacity:.55;
  transition:transform .26s cubic-bezier(.22,.8,.28,1),opacity .2s ease}
#actionModal.show .card{transform:none;opacity:1}
#actionModal h2{margin:0 0 6px;font-size:22px;color:var(--pg-text)}
#actionModal .sub{color:var(--pg-dim);font-size:13px;margin-bottom:6px;line-height:1.8}
#actionModal .tip{font-size:12px;color:var(--pg-dim);line-height:1.8;margin-top:14px}
#actionModal .tip code{background:var(--pg-opt-bg);border-radius:5px;padding:1px 5px;font-size:11.5px}
#actionModal .row{display:flex;gap:8px;margin-top:12px;flex-wrap:wrap}
#actionModal button{flex:1;min-width:120px;border-radius:10px;border:1px solid var(--pg-line);background:var(--pg-opt-bg);color:var(--pg-text);
  padding:11px 10px;cursor:pointer;font-family:inherit;font-size:14px}
#actionModal button.red{background:#e60012;border-color:#e60012;color:#fff}
#actionModal button:hover{opacity:.9}

/* ===== 完整听力（聴解最上方） ===== */
#fullListen{background:var(--pg-card);color:var(--pg-text);border:1px solid var(--pg-card-line);border-radius:18px;
  padding:14px 18px 12px;margin:18px 0 8px;box-shadow:var(--pg-shadow)}
#fullListen .fl-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px}
#fullListen .fl-title{font-weight:800;font-size:16px;display:inline-flex;align-items:center;gap:8px}
#fullListen .fl-title::before{content:"";width:4px;height:16px;border-radius:2px;background:#e60012;display:inline-block}
#fullListen .fl-sub{font-size:12px;color:var(--pg-dim)}
#fullListen .fl-pos{margin-left:auto;font-size:12px;font-weight:700;color:var(--pg-muted);font-variant-numeric:tabular-nums}
#fullListen .fl-bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
#fullListen .fl-play{width:40px;height:40px;border-radius:50%;border:0;background:#e60012;color:#fff;display:grid;place-items:center;
  cursor:pointer;flex:none;padding:0;transition:transform .1s,opacity .15s}
#fullListen .fl-play:hover{opacity:.9}
#fullListen .fl-play:active{transform:scale(.94)}
#fullListen .fl-play svg{width:18px;height:18px;fill:#fff;display:block}
#fullListen .fl-time{font-size:12px;color:var(--pg-muted);font-variant-numeric:tabular-nums;flex:none;min-width:38px;text-align:center}
#fullListen .fl-track{flex:1;height:8px;border-radius:999px;background:var(--pg-line);position:relative;cursor:pointer;min-width:120px;overflow:hidden;touch-action:none}
#fullListen .fl-fill{position:absolute;left:0;top:0;bottom:0;width:0;background:#e60012;border-radius:999px}
#fullListen .fl-skip{flex:none;background:var(--pg-opt-bg);color:var(--pg-text);border:1px solid var(--pg-line);border-radius:999px;
  padding:6px 12px;font-size:12px;font-weight:700;cursor:pointer;font-family:inherit;white-space:nowrap}
#fullListen .fl-skip:hover{border-color:#e60012;color:#e60012}
#fullListen .fl-skip:disabled{opacity:.4;cursor:default}
#fullListen .fl-rate{flex:none;background:var(--pg-opt-bg);color:var(--pg-text);border:1px solid var(--pg-line);border-radius:999px;
  padding:6px 11px;font-size:12px;font-weight:800;cursor:pointer;font-family:inherit;white-space:nowrap;font-variant-numeric:tabular-nums;min-width:50px}
#fullListen .fl-rate:hover{border-color:#e60012;color:#e60012}
#fullListen .fl-foot{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:10px}
#fullListen .fl-now{font-size:13.5px;font-weight:700;color:var(--pg-text)}
#fullListen .fl-gap{margin-left:auto;font-size:12px;color:var(--pg-muted);display:inline-flex;align-items:center;gap:5px;cursor:pointer;user-select:none}
#fullListen #flAudio{display:none}
#fullListen.fl-single .fl-skip,#fullListen.fl-single .fl-gap{display:none}

/* 聴解单题音频：自定义紧凑播放条（替换原生白色 audio） */
#sec-listening article.xq audio.qa-native{display:none}
#sec-listening .audio-label{display:none!important}
.qa-bar{display:flex;align-items:center;gap:8px;width:100%;max-width:360px;margin:4px auto 0;
  background:var(--pg-opt-bg);border:1px solid var(--pg-line);border-radius:999px;padding:5px 12px 5px 6px}
.qa-play{width:28px;height:28px;border-radius:50%;border:0;background:#e60012;color:#fff;display:grid;place-items:center;
  cursor:pointer;flex:none;padding:0;transition:transform .1s,opacity .15s}
.qa-play:hover{opacity:.9}
.qa-play:active{transform:scale(.94)}
.qa-play svg{width:14px;height:14px;fill:#fff;display:block}
.qa-time{font-size:11px;color:var(--pg-muted);font-variant-numeric:tabular-nums;flex:none;min-width:32px;text-align:center}
.qa-track{flex:1;height:6px;border-radius:999px;background:var(--pg-line);position:relative;cursor:pointer;min-width:60px;overflow:hidden;touch-action:none}
.qa-fill{position:absolute;left:0;top:0;bottom:0;width:0;background:#e60012;border-radius:999px}

/* ===== 单页 / 双页显示 =====
   双页 = 相邻两题左右并排（不是上下分栏）；読解 = 左文章、右问题与选项 */
body.layout-double #main{max-width:1340px}

/* 言語知識・聴解：同一题组内相邻两题左右并排 */
body.layout-double #sec-vocab .xgrp,
body.layout-double #sec-listening .xgrp{
  display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:22px;align-items:start}
body.layout-double #sec-vocab .xgrp>.xgh,
body.layout-double #sec-listening .xgrp>.xgh{grid-column:1/-1}
body.layout-double #sec-vocab .xgrp>.xq,
body.layout-double #sec-listening .xgrp>.xq{min-width:0}
/* 只有一题的题组（問題9 文章の文法）：整行，内部再做左文右题 */
body.layout-double #sec-vocab .xgrp>.xq:only-of-type,
body.layout-double #sec-listening .xgrp>.xq:only-of-type{grid-column:1/-1}

/* 問題9 文章の文法：左栏短文（吸顶，内部滚动），右栏 48–51 題 */
body.layout-double #sec-vocab .xs.xg:has(>.gwrap:first-child:nth-last-child(2)){
  display:grid;grid-template-columns:minmax(0,1.06fr) minmax(0,.94fr);column-gap:24px;align-items:start}
body.layout-double #sec-vocab .xs.xg>.gwrap:first-child:nth-last-child(2){
  grid-column:1;grid-row:1/span 12;align-self:start;position:sticky;
  top:calc(var(--bar-h) + 14px);max-height:calc(100vh - var(--bar-h) - 34px);max-height:calc(100dvh - var(--bar-h) - 34px);overflow-y:auto;overflow-x:hidden;
  overscroll-behavior:contain;padding-right:2px}
body.layout-double #sec-vocab .xs.xg>.gwrap:first-child:nth-last-child(2)+.gwrap{grid-column:2;min-width:0}

/* 読解：左栏文章（吸顶，内部滚动），右栏问题与选项（rwrap 内直接子级为 .pmode / .q / .optgrp） */
body.layout-double #sec-reading .xs.xr>.rwrap{
  display:grid;grid-template-columns:minmax(0,1.06fr) minmax(0,.94fr);column-gap:24px;align-items:start;
  max-width:none;margin:0;padding:16px 16px 30px;border-radius:12px}
body.layout-double #sec-reading .xs.xr>.rwrap>.segmented{grid-column:1/-1}
body.layout-double #sec-reading .xs.xr>.rwrap>.pmode{
  grid-column:1;grid-row:1/span 12;align-self:start;position:sticky;
  top:calc(var(--bar-h) + 14px);max-height:calc(100vh - var(--bar-h) - 34px);max-height:calc(100dvh - var(--bar-h) - 34px);overflow-y:auto;overflow-x:hidden;
  overscroll-behavior:contain;padding-right:2px}
body.layout-double #sec-reading .xs.xr>.rwrap>.q,
body.layout-double #sec-reading .xs.xr>.rwrap>.optgrp{grid-column:2;min-width:0}

@media (max-width:1000px){
  body.layout-double #main{max-width:900px}
  body.layout-double #sec-vocab .xgrp,
  body.layout-double #sec-listening .xgrp{grid-template-columns:1fr}
  body.layout-double #sec-vocab .xgrp>.xq,
  body.layout-double #sec-listening .xgrp>.xq{grid-column:auto}
  body.layout-double #sec-reading .xs.xr>.rwrap{display:block}
  body.layout-double #sec-reading .xs.xr>.rwrap>.pmode{position:static;max-height:none;overflow:visible;padding-right:0}
  body.layout-double #sec-vocab .xs.xg:has(>.gwrap:first-child:nth-last-child(2)){display:block}
  body.layout-double #sec-vocab .xs.xg>.gwrap:first-child:nth-last-child(2){position:static;max-height:none;overflow:visible;padding-right:0}
}

/* ===== 答题卡（右侧快速切题；浮在右侧，不影响正文居中） ===== */
#card{position:fixed;right:14px;top:118px;width:212px;max-height:calc(100vh - 134px);overflow:auto;
  background:var(--pg-card);color:var(--pg-text);border:1px solid var(--pg-card-line);border-radius:18px;
  box-shadow:var(--pg-shadow);padding:12px 12px 10px;z-index:9000;display:block;
  font-family:"PingFang SC","Microsoft YaHei",sans-serif;
  opacity:0;visibility:hidden;pointer-events:none;transform:translateX(14px);
  transition:opacity .18s ease,transform .24s cubic-bezier(.22,.8,.28,1),visibility 0s linear .24s}
body.card-open #card{opacity:1;visibility:visible;pointer-events:auto;transform:none;
  transition:opacity .18s ease,transform .24s cubic-bezier(.22,.8,.28,1),visibility 0s linear 0s}
.qc-head{display:flex;align-items:baseline;justify-content:space-between;gap:6px;margin-bottom:8px}
.qc-title{font-weight:800;font-size:14px}
.qc-prog{font-size:11.5px;color:var(--pg-muted);font-variant-numeric:tabular-nums}
.qc-sec{margin-bottom:10px}
.qc-sh{display:flex;justify-content:space-between;font-size:11.5px;color:var(--pg-muted);font-weight:700;margin:0 2px 5px}
.qc-cnt{font-variant-numeric:tabular-nums;font-weight:600}
.qc-grid{display:grid;grid-template-columns:repeat(6,1fr);gap:4px}
.qj{appearance:none;border:1.5px solid var(--pg-line);background:var(--pg-opt-bg);color:var(--pg-text);
  border-radius:8px;font:inherit;font-size:11.5px;font-weight:700;height:26px;padding:0;cursor:pointer;
  font-variant-numeric:tabular-nums;line-height:1;
  transition:background-color .15s ease,border-color .15s ease,color .15s ease,box-shadow .15s ease}
.qj:hover{border-color:var(--pg-picked-line)}
.qj.ans{background:var(--pg-picked-line);border-color:var(--pg-picked-line);color:#fff}
.qj.cur{box-shadow:0 0 0 2px var(--pg-card),0 0 0 4px var(--pg-picked-line)}
.qc-next{width:100%;margin-top:2px;border:1px solid var(--pg-line);background:var(--pg-opt-bg);color:var(--pg-text);
  border-radius:10px;padding:7px 8px;font:inherit;font-size:12px;font-weight:700;cursor:pointer}
.qc-next:hover{border-color:var(--pg-picked-line);color:var(--pg-picked-line)}
.qc-next:disabled{opacity:.45;cursor:default}

/* ===== 交卷后回看：逐题标对错 + 只看错题 ===== */
#n2bar #wrongBtn{display:none}
body.review-on #n2bar #wrongBtn{display:inline-block}
.rv-right{border-color:var(--pg-ok)!important;background:var(--pg-ok-bg)!important;box-shadow:inset 0 0 0 1px var(--pg-ok)!important}
.rv-wrong{border-color:var(--pg-ng)!important;background:var(--pg-ng-bg)!important;box-shadow:inset 0 0 0 1px var(--pg-ng)!important}
.rv-right.picked::after{background:var(--pg-ok)!important}
.rv-wrong.picked::after{background:var(--pg-ng)!important}
.rv-right.picked .n,.rv-right.picked .num,.rv-right.picked .no{background:var(--pg-ok)!important;color:#fff!important}
.rv-wrong.picked .n,.rv-wrong.picked .num,.rv-wrong.picked .no{background:var(--pg-ng)!important;color:#fff!important}
.rv-tag{display:inline-flex;align-items:center;margin:10px 0 2px;font-size:12.5px;font-weight:700;line-height:1;padding:5px 10px;border-radius:999px;white-space:nowrap}
.rv-an-btn{display:inline-flex;align-items:center;margin:10px 0 2px 8px;border:1px solid var(--pg-line);background:var(--pg-opt-bg);
  color:var(--pg-text);border-radius:999px;padding:5px 12px;font-size:12px;font-weight:700;line-height:1;cursor:pointer;font-family:inherit}
.rv-an-btn:hover{border-color:var(--pg-picked-line);color:var(--pg-picked-line)}
/* 交卷后「看解析」弹层：iframe 里用原站样式独立渲染题目 + 答案与解析 */
#anModal{display:flex;position:fixed;inset:0;z-index:10005;background:rgba(15,17,22,.6);
  align-items:flex-start;justify-content:center;padding:30px 14px;
  opacity:0;visibility:hidden;pointer-events:none;transition:opacity .2s ease,visibility 0s linear .24s}
#anModal.show{opacity:1;visibility:visible;pointer-events:auto;transition:opacity .2s ease,visibility 0s linear 0s}
#anModal .an-card{background:var(--pg-bg);border-radius:18px;max-width:920px;width:100%;
  height:min(900px, calc(100vh - 60px));max-height:calc(100vh - 60px);
  box-shadow:0 20px 60px rgba(0,0,0,.35);overflow:hidden;display:flex;flex-direction:column;
  transform:translateY(14px) scale(.985);opacity:.5;
  transition:transform .28s cubic-bezier(.22,.8,.28,1),opacity .22s ease}
#anModal.show .an-card{transform:none;opacity:1}
#anModal .an-head{display:flex;align-items:center;gap:10px;padding:10px 14px 10px 18px;border-bottom:1px solid var(--pg-modal-line);flex:none}
#anModal .an-title{flex:1;font-size:14px;font-weight:800;color:var(--pg-text)}
#anModal #anClose{flex:none;border:1px solid var(--pg-line);background:var(--pg-opt-bg);color:var(--pg-text);
  border-radius:999px;padding:5px 12px;font-size:12px;font-weight:700;cursor:pointer;font-family:inherit}
#anModal #anClose:hover{border-color:var(--pg-picked-line);color:var(--pg-picked-line)}
#anModal #anPlay{flex:none;border:1px solid var(--pg-line);background:var(--pg-opt-bg);color:var(--pg-text);
  border-radius:999px;padding:5px 12px;font-size:12px;font-weight:700;cursor:pointer;font-family:inherit}
#anModal #anPlay:hover{border-color:var(--pg-picked-line);color:var(--pg-picked-line)}
#anModal #anPlay[hidden]{display:none}
#anFrame{width:100%;flex:1 1 auto;min-height:0;border:0;display:block;background:transparent}
.qc-keys{font-size:10.5px;color:var(--pg-dim);line-height:1.5;margin-top:7px;text-align:center}
.rv-tag.ok{background:var(--pg-ok-bg);color:var(--pg-ok)}
.rv-tag.bad{background:var(--pg-ng-bg);color:var(--pg-ng)}
.rv-tag.miss{background:var(--pg-line);color:var(--pg-muted)}
#card .qj.ok{background:var(--pg-ok);border-color:var(--pg-ok);color:#fff}
#card .qj.bad{background:var(--pg-ng);border-color:var(--pg-ng);color:#fff}
#card .qj.miss{background:var(--pg-opt-bg);border-color:var(--pg-ng);color:var(--pg-ng);border-style:dashed}
body.only-wrong .xq.rv-ok{display:none!important}
#main article.xq,#main .optgrp,#main .q{scroll-margin-top:calc(var(--bar-h, 60px) + 18px)}
@media (max-width:1359px){
  #card{width:200px;top:104px;max-height:calc(100vh - 120px)}
}
/* 窄屏双页（并排放不下答题卡）：答题卡改为带遮罩的抽屉浮层，跳题 / 点遮罩 / Esc 后自动收起 */
#cardMask{display:block;position:fixed;inset:0;z-index:8990;background:rgba(15,17,22,.45);
  -webkit-backdrop-filter:blur(2px);backdrop-filter:blur(2px);
  opacity:0;visibility:hidden;pointer-events:none;transition:opacity .2s ease,visibility 0s linear .2s}
body.card-drawer #cardMask{opacity:1;visibility:visible;pointer-events:auto;transition:opacity .2s ease,visibility 0s linear 0s}
body.card-drawer #card{top:calc(var(--bar-h) + 12px);max-height:calc(100vh - var(--bar-h) - 26px);
  box-shadow:0 18px 50px rgba(0,0,0,.32)}

/* ===== 动效：布局切换淡入、按压反馈、减少动态效果 ===== */
@keyframes layoutSwap{from{opacity:.45}to{opacity:1}}
#main.layout-swap{animation:layoutSwap .2s ease both}
#result button:active,#actionModal button:active,#anModal #anClose:active,#anModal #anPlay:active,#submitBtn:active,#resetBtn:active,#startBtn:active,#cardBtn:active,#layoutBtn:active{transform:scale(.97)}
#result button,#actionModal button,#anModal #anClose,#anModal #anPlay{transition:opacity .15s ease,transform .1s ease,background-color .15s ease,border-color .15s ease,color .15s ease}
@media (prefers-reduced-motion: reduce){
  *,*::before,*::after{animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important;transition-delay:0s!important}
}

/* ===== 移动端 / 平板适配（手机、iPad） ===== */
html{-webkit-text-size-adjust:100%;-webkit-tap-highlight-color:transparent}
button,a,input,label,.qj,.opts li,.options li,.options>.opt,.qopts>.qopt,.qopts>.opt{touch-action:manipulation}
#n2bar #tab1 .ts{display:none}
@media (max-width:1000px){
  #n2bar #layoutBtn{display:none}
  #n2bar{gap:6px;padding:8px 10px;padding-top:calc(8px + env(safe-area-inset-top,0px))}
  #n2bar .brand{font-size:14px;margin-right:2px}
  #n2bar .brand i{font-size:12px;padding:1px 6px;margin-right:5px}
  #n2bar .lnk{font-size:11.5px}
  #n2bar button{padding:6px 11px;font-size:12.5px}
  #n2bar .stat{font-size:11.5px}
  #n2bar #clock{font-size:16px;min-width:70px;padding:3px 8px}
  #main{padding:0 12px 70px}
  .xq{padding:18px 18px;margin:14px 0}
  .xgh{font-size:19px;margin:28px 0 4px}
  .sentence,.qtext,.q-text,.para .pjp{font-size:18px;line-height:1.85}
  .paper{font-size:16.5px;line-height:1.95}
  .qhead,.q{font-size:16.5px}
  .headword .w{font-size:24px}
  .opts li,.options li,.options>.opt,.qopts>.qopt,.qopts>.opt{font-size:16.5px;line-height:1.65;padding:10px 12px;min-height:44px;margin:6px 0}
}
@media (max-width:760px){
  #n2bar{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:6px 4px;padding:8px 10px;padding-top:calc(8px + env(safe-area-inset-top,0px));align-items:center}
  #n2bar .sp{display:none}
  #n2bar .stat{display:none}
  #n2bar .brand{grid-column:1/span 5;grid-row:1;justify-self:start;margin:0}
  #n2bar .brand .bl{display:none}
  #n2bar .lnk{grid-column:6/span 3;grid-row:1;justify-self:start}
  #n2bar #themeBtn{grid-column:9/span 2;grid-row:1;padding:6px 0;font-size:12px}
  #n2bar #cardBtn{grid-column:11/span 2;grid-row:1;padding:6px 0;font-size:12px}
  #n2bar #tab1{grid-column:1/span 5;grid-row:2;padding:6px 2px;font-size:12px;white-space:nowrap}
  #n2bar #tab2{grid-column:6/span 3;grid-row:2;padding:6px 2px;font-size:12px;white-space:nowrap}
  #n2bar #tab1 .ts{display:inline}
  #n2bar #tab1 .tl{display:none}
  #n2bar #clock{grid-column:9/span 4;grid-row:2;min-width:0;padding:3px 4px;font-size:16px}
  #n2bar #startBtn{grid-column:1/span 4;grid-row:3;padding:6px 2px;font-size:12px;white-space:nowrap}
  #n2bar #resetBtn{grid-column:5/span 2;grid-row:3;padding:6px 2px;font-size:12px}
  #n2bar #submitBtn{grid-column:7/span 4;grid-row:3;padding:6px 2px;font-size:12px;white-space:nowrap}
  #n2bar #wrongBtn{grid-column:11/span 2;grid-row:3;padding:6px 0;font-size:11px;white-space:nowrap;letter-spacing:-.02em}
  #main{padding:0 10px 56px}
  #main article.xq,#main .optgrp,#main .q{scroll-margin-top:calc(var(--bar-h, 120px) + 12px)}
  .xq{padding:15px 13px;margin:12px 0;border-radius:14px}
  .xgh{font-size:17px;margin:22px 0 2px}
  .sentence,.qtext,.q-text,.para .pjp{font-size:16.5px;line-height:1.8}
  .paper{font-size:15.5px;line-height:1.9}
  .qhead,.q{font-size:16px}
  .headword .w{font-size:22px}
  .opts li,.options li,.options>.opt,.qopts>.qopt,.qopts>.opt{font-size:15.5px;padding:9px 10px;margin:5px 0}
  .ren-foot{margin-top:20px;font-size:11.5px}
  #main .xq{overflow-wrap:anywhere}
  #main .xq *{min-width:0}
  #main img{max-width:100%;height:auto}
  #main table{max-width:100%}
  #main .bh{flex-wrap:wrap}
  #fullListen{padding:12px 12px 10px;margin:12px 0 6px;border-radius:14px}
  #fullListen .fl-head{gap:6px;margin-bottom:8px}
  #fullListen .fl-title{font-size:15px}
  #fullListen .fl-sub{font-size:11.5px}
  #fullListen .fl-bar{gap:8px}
  #fullListen .fl-track{min-width:80px;height:10px}
  #fullListen .fl-skip,#fullListen .fl-rate{min-height:36px}
  .qa-bar{max-width:none}
  #result,#actionModal{padding:14px 10px 22px}
  #result .card,#actionModal .card{padding:18px 15px;border-radius:18px}
  #result h2,#actionModal h2{font-size:19px}
  #result .sub,#actionModal .sub{font-size:12.5px}
  #result .total{font-size:28px}
  #result table{font-size:14px}
  #result th,#result td{padding:8px 6px}
  #result button,#actionModal button{min-height:44px;padding:10px 8px}
  #result .row button{flex:1 1 42%;min-width:0}
  #anModal{padding:8px}
  #anModal .an-card{height:calc(100vh - 16px);height:calc(100dvh - 16px);max-height:calc(100vh - 16px);max-height:calc(100dvh - 16px);border-radius:14px}
  #anModal .an-head{padding:8px 10px 8px 13px;gap:8px}
  #anModal .an-title{font-size:13px}
  #anModal #anClose,#anModal #anPlay{min-height:36px;padding:6px 10px}
  body.card-drawer #card{right:0;top:calc(var(--bar-h, 120px) + 8px);width:min(300px,88vw);max-height:calc(100vh - var(--bar-h, 120px) - 12px);max-height:calc(100dvh - var(--bar-h, 120px) - 12px);border-radius:18px 0 0 18px;border-right:0;padding:12px 12px 14px}
}
@media (hover:none), (pointer:coarse){
  #n2bar button:hover{border-color:#3a3a3c}
  #n2bar button.on:hover{border-color:#e60012}
  #n2bar button{min-height:36px}
  #n2bar .lnk{display:inline-flex;align-items:center;min-height:36px}
  .qc-keys{display:none}
  .qj{height:36px;font-size:13px}
  .qc-grid{gap:6px}
  #card{width:min(300px,86vw)}
  .qc-next{padding:11px 8px;font-size:13.5px}
  .rv-an-btn{min-height:36px;padding:8px 14px}
  .rv-tag{font-size:12px;padding:6px 11px}
  .fl-play{width:44px;height:44px}
  .qa-play{width:34px;height:34px}
  .qa-bar{padding:5px 12px 5px 6px}
  .fl-track,.qa-track{height:12px}
}
@media (max-width:1000px){
  body.card-drawer #card{width:min(300px,86vw);box-shadow:-8px 18px 50px rgba(0,0,0,.35)}
}

/* ===== 跨页面切换动效（View Transitions）：主页 ↔ 试卷 ↔ 历史页 淡入滑出 ===== */
@view-transition{navigation:auto}
html.vt main{animation:none}
html.vt #main:not(.layout-swap){animation:none}
@keyframes pgVtOld{to{opacity:0;transform:translateY(-8px) scale(.995)}}
@keyframes pgVtNew{from{opacity:0;transform:translateY(10px) scale(.995)}to{opacity:1;transform:none}}
::view-transition{background:var(--pg-bg)}
::view-transition-group(root){animation-duration:.34s;animation-timing-function:cubic-bezier(.22,.8,.28,1)}
::view-transition-old(root){animation:pgVtOld .15s ease both}
::view-transition-new(root){animation:pgVtNew .3s cubic-bezier(.22,.8,.28,1) .04s both}
@media (prefers-reduced-motion: reduce){
  ::view-transition-group(root),::view-transition-old(root),::view-transition-new(root){animation-duration:.001ms!important;animation-delay:0s!important}
}
</style>
</head>
<body>

<div id="n2bar">
  <span class="brand"><i>N2</i><span class="bl">__LABEL__ </span>模拟考</span>
  <a class="lnk" href="../index.html" title="返回试卷列表">← 全部试卷</a>
  <button id="tab1" class="on" title="Ⅰ 言語知識（文字・語彙・文法）・読解"><span class="tl">Ⅰ 言語知識・読解</span><span class="ts">Ⅰ 知識読解</span></button>
  <button id="tab2" title="Ⅱ 聴解">Ⅱ 聴解</button>
  <span class="stat" id="stat"></span>
  <span class="sp"></span>
  <button id="cardBtn" title="显示 / 隐藏答题卡（快速跳题）">答题卡</button>
  <button id="layoutBtn" title="切换单页 / 双页（双页：相邻两题左右并排；読解左文右题）">双页</button>
  <button id="themeBtn" title="切换深浅色">深色</button>
  <span id="clock">--:--</span>
  <button id="startBtn">开始计时</button>
  <button id="resetBtn" title="重置计时并清空整张卷子的作答">重置</button>
  <button id="submitBtn" title="交卷（计分并保存）或暂存（保存进度稍后继续）">交卷 / 暂存</button>
  <button id="wrongBtn" title="交卷后回看：只看错题 / 显示全部">只看错题</button>
</div>
<script>try{if(localStorage.getItem('runjp-quiz-layout')==='double'){document.body.classList.add('layout-double');var _lb=document.getElementById('layoutBtn');if(_lb){_lb.textContent='单页';_lb.title='当前双页显示（相邻两题并排 / 読解左文右题），点击切换为单页';}}}catch(e){}</script>

<div id="main">
  <section class="tabpage show" id="page1">
    <div id="sec-vocab" data-key="vocab">__VOCAB__</div>
    <div id="sec-reading" data-key="reading">__READING__</div>
  </section>
  <section class="tabpage" id="page2">
    <div id="sec-listening" data-key="listening">
      <div id="fullListen"__FULL_ATTR__ aria-label="完整听力">
        <div class="fl-head">
          <span class="fl-title">完整听力</span>
          <span class="fl-sub" id="flSub">按考试顺序连续播放 · 直接点这里就行，不用逐题点下面的音频</span>
          <span class="fl-pos" id="flPos"></span>
        </div>
        <div class="fl-bar">
          <button type="button" id="flPlay" class="fl-play" aria-label="播放"></button>
          <span class="fl-time" id="flCur">00:00</span>
          <div class="fl-track" id="flTrack" role="slider" aria-label="播放进度"><div class="fl-fill" id="flFill"></div></div>
          <span class="fl-time" id="flDur">00:00</span>
          <button type="button" id="flPrev" class="fl-skip" title="上一段">← 上一段</button>
          <button type="button" id="flNext" class="fl-skip" title="下一段">下一段 →</button>
          <button type="button" id="flRate" class="fl-rate" title="播放速度（点击切换 0.75× / 1.0× / 1.25× / 1.5×）">1.0×</button>
        </div>
        <div class="fl-foot">
          <span class="fl-now" id="flNow"></span>
          <label class="fl-gap"><input type="checkbox" id="flGap" checked> 段间停顿 2 秒</label>
        </div>
        <audio id="flAudio" preload="none"></audio>
      </div>
      __LISTENING__
    </div>
  </section>
  <div class="ren-foot"><a class="ren" href="https://ren.spirgen.com" target="_blank" rel="noopener" title="REN · ren.spirgen.com">REN</a> · JLPT N2 真题模拟考 · <a class="ren-url" href="https://ren.spirgen.com" target="_blank" rel="noopener">ren.spirgen.com</a></div>
</div>

<div id="cardMask"></div>
<aside id="card" aria-label="答题卡">
  <div class="qc-head">
    <span class="qc-title">答题卡</span>
    <span class="qc-prog" id="qcProg">已答 0 / 0</span>
  </div>
  <div class="qc-body" id="qcBody"></div>
  <button class="qc-next" id="qcNext" type="button">跳到下一道未答题</button>
  <div class="qc-keys">键盘：1–4 选选项 · ←/→ 上一题 / 下一题</div>
</aside>

<div id="result"><div class="card">
  <h2>成绩单 · __LABEL__</h2>
  <div class="sub" id="rsub"></div>
  <div id="rtable"></div>
  <div class="row">
    <button id="againBtn">回看试卷</button>
    <button id="wrongBtn2">只看错题</button>
    <button id="expBtn" class="red">导出 JSON</button>
  </div>
  <div class="tip" id="autosave"></div>
  <div class="tip">※ 这里的分数是按「正确率 × 60」的估算，官方用項目反応理論（尺度得点），会与实考略有出入，看区间和短板即可。</div>
</div></div>

<div id="actionModal"><div class="card">
  <h2>交卷 / 暂存</h2>
  <div class="sub" id="amSub"></div>
  <div class="row">
    <button id="amSubmit" class="red">交卷</button>
    <button id="amDraft">暂存</button>
  </div>
  <div class="row"><button id="amCancel">取消</button></div>
  <div class="tip">交卷：按当前作答计分并保存一份到 <code>quiz/history</code>（三科全部作答才计入次数）。<br>暂存：保存当前作答和剩余时间到 <code>quiz/history</code>，不计分、不计次数；之后到「历史记录」页点「继续」接着做。</div>
</div></div>

<div id="anModal"><div class="an-card">
  <div class="an-head"><span class="an-title" id="anTitle">答案与解析</span><button type="button" id="anPlay" hidden>▶ 重听本题</button><button type="button" id="anClose">关闭 ✕</button></div>
  <iframe id="anFrame" title="答案与解析"></iframe>
</div></div>

<script>
(function(){
  'use strict';
  var CODE = '__CODE__';
  var KEY = 'runjp.n2.' + CODE + '.v1';
  var SECTIONS = {
    vocab:     {label:'言語知識（文字・語彙・文法）', tab:1},
    reading:   {label:'読解', tab:1},
    listening: {label:'聴解', tab:2}
  };
  var TIMER = {1: 105*60, 2: 50*60};

  // ---------- 交卷后「看解析」：清理前先留一份每道题的原始 HTML（题面 + 答案与解析） ----------
  // 考试页面上照旧把答案/解析/注音从 DOM 里删掉；原稿放在内存 ORIG 里，交卷回看时点「看解析」再放进 iframe 用原站样式显示
  var ORIG = {}, AN_CSS = '', AN_READY = false;
  (function captureOriginals(){
    try{
      var ss = document.querySelectorAll('style');
      AN_CSS = (ss[0] ? ss[0].textContent : '') + '\n' + (ss[1] ? ss[1].textContent : '');
    }catch(e){ AN_CSS = ''; }
    Array.prototype.forEach.call(document.querySelectorAll('#main article.xq'), function(art){
      if(!art.id || !art.querySelector('details')) return;
      var c = art.cloneNode(true);
      Array.prototype.forEach.call(c.querySelectorAll('script,audio,video,iframe,object,embed,link'), function(n){ n.remove(); });
      Array.prototype.forEach.call(c.querySelectorAll('details'), function(d){ d.setAttribute('open',''); });
      ORIG[art.id] = c.outerHTML;
    });
  })();

  // ---------- 清理残余答案节点 ----------
  ['details','rt','.ansbox','.ansline','.btns','.expbox','.filled','.clue','.opta','.mini',
   '.gloss','.dist','.fix','.mean','.ozh','.ores','.pzh','.zs','.pane-zh','.cn2','.cn','.zh',
   '.segmented','.seg','.taphint','.res','.mark'].forEach(function(sel){
    document.querySelectorAll(sel).forEach(function(n){ n.remove(); });
  });

  // ---------- 收集题目 ----------
  function cleanText(s){ return (s||'').replace(/\s+/g,' ').trim(); }
  // 题目标签：大题（問題N · 题型）+ 小题号，如「問題1 · 読み方 · 第1題」；阅读一文多问取「問58」
  function groupLabel(el){
    var head = '';
    var x = el.closest ? el.closest('section.xgrp,.xgrp') : null;
    var h = x ? x.querySelector('.xgh') : null;
    if(h){
      var c = h.cloneNode(true), k = c.querySelector('.xgk'), kt = k ? cleanText(k.textContent) : '';
      if(k) k.remove();
      head = cleanText(c.textContent) + (kt ? ' · ' + kt : '');
    }
    var no = '';
    var og = el.closest ? el.closest('.optgrp') : null;
    if(og && og.previousElementSibling && og.previousElementSibling.querySelector){
      var qm = og.previousElementSibling.querySelector('.qmark');
      if(qm){
        var qt = cleanText(qm.textContent);
        if(/[0-9０-９]/.test(qt)) no = qt;   // 只认带题号的（「問58」），旧卷的「問」不带号
      }
    }
    if(!no){
      var art = el.closest ? el.closest('article.xq') : null;
      if(art){ var n = art.querySelector('.xq-no'); if(n) no = cleanText(n.textContent); }
    }
    return head + (no ? (head ? ' · ' : '') + no : '');
  }

  var groups = [];   // {id, sec, el, opts:[], correct: idx, label}
  ['vocab','reading','listening'].forEach(function(sec){
    var root = document.getElementById('sec-'+sec);
    if(!root) return;
    var gs = Array.prototype.slice.call(root.querySelectorAll('.options,.opts,.qopts'));
    gs.forEach(function(g,i){
      var kids = Array.prototype.slice.call(g.children).filter(function(c){
        return c.querySelector ? (c.hasAttribute('data-correct') || c.hasAttribute('data-no') || c.classList.contains('opt') || c.classList.contains('qopt')) : false;
      });
      if(kids.length < 2) return;
      var correct = -1;
      kids.forEach(function(k,idx){ if(k.getAttribute('data-correct')==='1') correct = idx; });
      var id = sec+'-'+i;
      var qEl = (g.closest ? g.closest('article.xq') : null) || g;
      groups.push({id:id, sec:sec, el:g, opts:kids, correct:correct, label:groupLabel(g), qEl:qEl, tagEl:null});
      kids.forEach(function(k,idx){
        k.setAttribute('data-qid', id);
        k.setAttribute('data-idx', idx);
        k.setAttribute('role','button');
        k.setAttribute('tabindex','0');
      });
    });
  });
  var totalQ = groups.length;
  // 题目明细（紧凑数组）：[题号id, 正确答案下标, 题目标签]；写入导出/自动存档 JSON，供历史页做错题索引
  var ITEMS = groups.map(function(g){ return [g.id, g.correct, g.label]; });

  // ---------- 状态 ----------
  var state = {answers:{}, started:false, useMinutes:{}};
  try{ var saved = JSON.parse(localStorage.getItem(KEY)||'null'); if(saved && saved.answers) state = Object.assign(state, saved); }catch(e){}

  function save(){
    state.updatedAt = Date.now();
    try{ localStorage.setItem(KEY, JSON.stringify(state)); }catch(e){}
    // IndexedDB 备份
    try{
      var req = indexedDB.open('runJP', 1);
      req.onupgradeneeded = function(){ if(!req.result.objectStoreNames.contains('n2')) req.result.createObjectStore('n2'); };
      req.onsuccess = function(){ try{ req.result.transaction('n2','readwrite').objectStore('n2').put(JSON.parse(JSON.stringify(state)),'n2-'+CODE); }catch(e){} };
    }catch(e){}
  }

  // ---------- 选项点击 ----------
  document.addEventListener('click', function(ev){
    var el = ev.target.closest ? ev.target.closest('[data-qid]') : null;
    if(!el) return;
    ev.preventDefault();
    var qid = el.getAttribute('data-qid'), idx = +el.getAttribute('data-idx');
    var g = groups.find(function(x){ return x.id===qid; });
    if(!g) return;
    if(reviewSnap) exitReview();   // 回看状态下点选项 = 重新作答，退出回看
    state.answers[qid] = idx;
    g.opts.forEach(function(o){ o.classList.toggle('picked', +o.getAttribute('data-idx')===idx); });
    setCurrent(qid);
    save(); updateStat();
  });

  document.addEventListener('keydown', function(ev){
    if(ev.key!=='Enter' && ev.key!==' ') return;
    var el = ev.target.closest ? ev.target.closest('[data-qid]') : null;
    if(!el) return;
    ev.preventDefault(); el.click();
  });

  // 恢复已选
  groups.forEach(function(g){
    var a = state.answers[g.id];
    if(a!=null && g.opts[a]) g.opts[a].classList.add('picked');
  });

  // ---------- 进度 ----------
  function updateStat(){
    var done = Object.keys(state.answers).length;
    document.getElementById('stat').textContent = '已答 '+done+' / '+totalQ;
    updateCard();
  }

  // ---------- 答题卡（右侧快速切题） ----------
  var SEC_SHORT = {vocab:'言語知識', reading:'読解', listening:'聴解'};
  var curQid = null;
  function escAttr(s){
    return String(s==null?'':s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; });
  }
  function buildCard(){
    var html = '';
    ['vocab','reading','listening'].forEach(function(sec){
      var gs = groups.filter(function(g){ return g.sec===sec; });
      if(!gs.length) return;
      html += '<div class="qc-sec" data-sec="'+sec+'"><div class="qc-sh"><span>'+SEC_SHORT[sec]+
              '</span><span class="qc-cnt" data-cnt="'+sec+'">0/'+gs.length+'</span></div><div class="qc-grid">';
      gs.forEach(function(g, i){
        html += '<button type="button" class="qj" data-qj="'+g.id+'" title="'+escAttr(g.label || g.id)+'">'+(i+1)+'</button>';
      });
      html += '</div></div>';
    });
    document.getElementById('qcBody').innerHTML = html;
    Array.prototype.forEach.call(document.querySelectorAll('#qcBody .qj'), function(btn){
      btn.onclick = function(){ jumpTo(btn.getAttribute('data-qj')); };
    });
  }
  function updateCard(){
    var body = document.getElementById('qcBody');
    if(!body) return;
    var totalDone = 0, firstUn = null;
    groups.forEach(function(g){
      var done = state.answers[g.id] != null;
      if(done) totalDone++; else if(!firstUn) firstUn = g.id;
      var b = body.querySelector('.qj[data-qj="'+g.id+'"]');
      if(b) b.classList.toggle('ans', done);
    });
    ['vocab','reading','listening'].forEach(function(sec){
      var gs = groups.filter(function(g){ return g.sec===sec; });
      if(!gs.length) return;
      var d = gs.filter(function(g){ return state.answers[g.id] != null; }).length;
      var el = body.querySelector('.qc-cnt[data-cnt="'+sec+'"]');
      if(el) el.textContent = d + '/' + gs.length;
    });
    document.getElementById('qcProg').textContent = '已答 ' + totalDone + ' / ' + totalQ;
    var nb = document.getElementById('qcNext');
    nb.disabled = !firstUn;
    nb.setAttribute('data-next', firstUn || '');
  }
  function targetOf(g){
    var el = g.el;
    var og = el.closest ? el.closest('.optgrp') : null;
    if(og){
      var prev = og.previousElementSibling;
      if(prev && prev.classList && prev.classList.contains('q')) return prev;
      return og;
    }
    return (el.closest && el.closest('article.xq')) || el;
  }
  function setCurrent(qid){
    curQid = qid;
    Array.prototype.forEach.call(document.querySelectorAll('#qcBody .qj.cur'), function(b){ b.classList.remove('cur'); });
    if(qid){
      var b = document.querySelector('#qcBody .qj[data-qj="'+qid+'"]');
      if(b) b.classList.add('cur');
    }
  }
  var spyUntil = 0;
  var REDUCE_MOTION = false;
  try{ REDUCE_MOTION = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); }catch(e){}
  function replayAnim(el, cls){
    if(!el || REDUCE_MOTION) return;
    el.classList.remove(cls); void el.offsetWidth; el.classList.add(cls);
  }
  function jumpTo(qid){
    var g = groups.find(function(x){ return x.id===qid; });
    if(!g) return;
    // 「只看错题」下点到了被隐藏的答对题：先恢复显示全部再跳
    if(document.body.classList.contains('only-wrong') && reviewSnap && reviewStateOf(g, reviewSnap.answers || {}).ok) setOnlyWrong(false);
    spyUntil = Date.now() + 1200;
    var tab = SECTIONS[g.sec].tab, switched = tab !== curTab;
    if(switched) showTab(tab);
    var t = targetOf(g);
    // 同一科内跳题平滑滚动；跨科切换时直接落到目标题，避免从上一科记住的位置长距离滚过去
    try{ t.scrollIntoView({block:'start', behavior: (!REDUCE_MOTION && !switched) ? 'smooth' : 'auto'}); }
    catch(e){ try{ t.scrollIntoView({block:'start'}); }catch(e2){ t.scrollIntoView(); } }
    setCurrent(qid);
    if(document.body.classList.contains('card-drawer')) setCardOpen(false);
  }
  // 当前视野最上方的那道题（切单页/双页后用它把位置滚回来）
  function currentAnchor(){
    var vis = groups.filter(function(g){ return SECTIONS[g.sec].tab === curTab; });
    if(!vis.length) return null;
    var bar = document.getElementById('n2bar');
    var barH = (bar && bar.offsetHeight) || 60;
    var last = vis[0];
    for(var i=0;i<vis.length;i++){
      var r = targetOf(vis[i]).getBoundingClientRect();
      if(r.top >= barH + 16) return vis[i];   // 视野里第一道从顶部露出来的题
      last = vis[i];
    }
    return last;
  }
  // 切布局时优先锚定答题卡高亮的当前题（它还在视野里的话），这样题号不变、位置也不漂
  function visibleAnchor(){
    var g = curQid ? groups.find(function(x){ return x.id === curQid; }) : null;
    if(g && SECTIONS[g.sec].tab === curTab){
      var bar = document.getElementById('n2bar');
      var barH = (bar && bar.offsetHeight) || 60;
      var r = targetOf(g).getBoundingClientRect();
      if(r.bottom > barH + 10 && r.top < window.innerHeight - 80) return g;
    }
    return currentAnchor();
  }
  // 滚动时高亮当前看到的题（用定时器节流；跳题后 1 秒内不覆盖目标高亮）
  var spyTimer = null;
  function spy(){
    if(spyTimer) return;
    spyTimer = setTimeout(function(){
      spyTimer = null;
      if(Date.now() < spyUntil) return;
      var best = null;
      var vis = groups.filter(function(g){ return SECTIONS[g.sec].tab === curTab; });
      function shown(g){ var t = targetOf(g); return !!(t.getClientRects && t.getClientRects().length); }
      for(var i=0;i<vis.length;i++){
        if(!shown(vis[i])) continue;
        var r = targetOf(vis[i]).getBoundingClientRect();
        if(r.top <= 150) best = vis[i]; else break;
      }
      if(!best) best = vis.filter(shown)[0] || null;
      if(best && best.id !== curQid) setCurrent(best.id);
    }, 60);
  }
  window.addEventListener('scroll', spy, {passive:true});
  var cardBtn = document.getElementById('cardBtn');
  // 窄屏双页放不下并排的答题卡：此时答题卡作为带遮罩的抽屉打开，跳题 / 点遮罩 / Esc 后自动收起
  function isCardDrawer(){
    // 放不下并排答题卡时（双页 <1792、单页 <1360）一律用带遮罩的抽屉
    var dbl = document.body.classList.contains('layout-double');
    return window.innerWidth < (dbl ? 1792 : 1360);
  }
  function syncCardMode(){
    document.body.classList.toggle('card-drawer', isCardDrawer() && document.body.classList.contains('card-open'));
  }
  var cardAutoHidden = false, rszTimer = null;
  function setCardOpen(open){
    document.body.classList.toggle('card-open', open);
    if(cardBtn) cardBtn.classList.toggle('on', open);
    syncCardMode();
  }
  cardBtn.onclick = function(){
    cardAutoHidden = false;
    setCardOpen(!document.body.classList.contains('card-open'));
  };
  var cardMask = document.getElementById('cardMask');
  if(cardMask) cardMask.onclick = function(){ setCardOpen(false); };
  document.addEventListener('keydown', function(ev){
    if(ev.key === 'Escape' && document.body.classList.contains('card-drawer')) setCardOpen(false);
  });
  // 窗口缩放 / 分屏时重新判断答题卡该不该显示：太窄自动收起，再拉宽自动恢复
  function setBarH(){
    var bar = document.getElementById('n2bar');
    if(bar) document.documentElement.style.setProperty('--bar-h', bar.offsetHeight + 'px');
  }
  // 顶栏换行 / 出现「只看错题」等导致高度变化时，实时更新 --bar-h
  var barEl = document.getElementById('n2bar');
  if(barEl && window.ResizeObserver){ try{ new ResizeObserver(function(){ setBarH(); }).observe(barEl); }catch(e){} }
  window.addEventListener('orientationchange', function(){ setTimeout(fitCard, 200); });
  function fitCard(){
    setBarH();
    var dbl = document.body.classList.contains('layout-double');
    var need = window.innerWidth >= (dbl ? 1792 : 1360);
    var open = document.body.classList.contains('card-open');
    if(!need && open){ setCardOpen(false); cardAutoHidden = true; }
    else if(need && !open && cardAutoHidden){ setCardOpen(true); cardAutoHidden = false; }
    syncCardMode();
  }
  window.addEventListener('resize', function(){ clearTimeout(rszTimer); rszTimer = setTimeout(fitCard, 100); });
  document.getElementById('qcNext').onclick = function(){
    var id = this.getAttribute('data-next');
    if(id) jumpTo(id);
  };

  // ---------- 单页 / 双页切换 ----------
  var LAYOUT_KEY = 'runjp-quiz-layout';
  var layoutBtn = document.getElementById('layoutBtn');
  function setLayout(mode, save){
    var dbl = mode === 'double';
    document.body.classList.toggle('layout-double', dbl);
    layoutBtn.textContent = dbl ? '单页' : '双页';
    layoutBtn.title = dbl ? '当前双页显示（相邻两题并排 / 読解左文右题），点击切换为单页' : '当前单页显示，点击切换为双页';
    if(save){ try{ localStorage.setItem(LAYOUT_KEY, mode); }catch(e){} }
    // 双页模式更宽，窄屏放不下答题卡：进入双页时自动收起（仍可手动点「答题卡」抽屉打开）；切回放得下的布局时自动恢复
    fitCard();
    setTimeout(spy, 80);
  }
  layoutBtn.onclick = function(){
    var anchor = visibleAnchor();
    setLayout(document.body.classList.contains('layout-double') ? 'single' : 'double', true);
    replayAnim(document.getElementById('main'), 'layout-swap');
    // 布局变了页面高度也变了：把刚才在看的那道题滚回视野顶部，别让位置漂到别的题
    if(anchor){
      spyUntil = Date.now() + 900;
      try{ targetOf(anchor).scrollIntoView({block:'start'}); }catch(e){}
      setCurrent(anchor.id);
    }
  };
  var savedLayout = 'single';
  try{ savedLayout = localStorage.getItem(LAYOUT_KEY) || 'single'; }catch(e){}
  setLayout(savedLayout, false);

  buildCard();
  updateStat();
  setCardOpen(window.innerWidth >= (document.body.classList.contains('layout-double') ? 1792 : 1360));

  // ---------- 标签页 ----------
  var curTab = 1, tabScroll = {1:0, 2:0}, tabReady = false;
  function showTab(n){
    if(tabReady && n === curTab){ updateClock(); return; }
    if(tabReady) tabScroll[curTab] = window.scrollY;
    curTab = n;
    var p1 = document.getElementById('page1'), p2 = document.getElementById('page2');
    p1.classList.toggle('show', n===1);
    p2.classList.toggle('show', n===2);
    document.getElementById('tab1').classList.toggle('on', n===1);
    document.getElementById('tab2').classList.toggle('on', n===2);
    updateClock();
    if(tabReady){
      window.scrollTo(0, tabScroll[n] || 0);
      replayAnim(n===1 ? p1 : p2, 'page-enter');
    } else {
      window.scrollTo(0, 0);
    }
    tabReady = true;
    setTimeout(spy, 60);
  }
  document.getElementById('tab1').onclick = function(){ showTab(1); };
  document.getElementById('tab2').onclick = function(){ showTab(2); };

  // ---------- 计时 ----------
  // Ⅰ / Ⅱ 两科各自独立计时：内部记「截止时间戳 deadline」，剩余秒数按墙上时钟实时算。
  // 好处：切到另一个页签不会把这一科的计时偷偷停掉；合盖睡眠 / 切后台被节流也不会让倒计时变慢。
  var clock = {1:{left:TIMER[1], running:false, deadline:0}, 2:{left:TIMER[2], running:false, deadline:0}};
  // 从草稿/暂存恢复剩余时间（恢复后先暂停，点「继续」再走）
  if(state.clock){
    [1,2].forEach(function(k){
      var c = state.clock[k] || state.clock[String(k)];
      if(c && typeof c.left === 'number'){
        clock[k] = {left: Math.max(0, Math.min(TIMER[k], Math.floor(c.left))), running:false, deadline:0};
      }
    });
  }
  function clockLeft(k){
    var c = clock[k];
    if(c.running && c.deadline){
      c.left = Math.max(0, Math.ceil((c.deadline - Date.now()) / 1000));
      if(c.left <= 0){ c.left = 0; c.running = false; c.deadline = 0; }
    }
    return c.left;
  }
  function syncClockState(){
    state.clock = {1:{left:clockLeft(1), running:clock[1].running}, 2:{left:clockLeft(2), running:clock[2].running}};
  }
  function saveLight(){
    state.updatedAt = Date.now();
    try{ localStorage.setItem(KEY, JSON.stringify(state)); }catch(e){}
  }
  var tick = null;
  function fmt(s){ s=Math.max(0,s); var m=Math.floor(s/60), r=s%60; return (m<10?'0':'')+m+':'+(r<10?'0':'')+r; }
  function updateClock(){
    var left = clockLeft(curTab), running = clock[curTab].running;
    var e = document.getElementById('clock');
    e.textContent = fmt(left);
    e.classList.toggle('warn', left <= 300);
    document.getElementById('startBtn').textContent = running ? '暂停' : (left < TIMER[curTab] ? '继续' : '开始计时');
  }
  function tickFn(){
    var changed = false, expired = [];
    [1,2].forEach(function(k){
      var c = clock[k];
      if(!c.running) return;
      var prev = c.left;
      var left = clockLeft(k);
      if(left !== prev) changed = true;
      if(!c.running && left <= 0 && prev > 0) expired.push(k);
    });
    if(changed){ syncClockState(); saveLight(); updateClock(); }
    if(expired.length){
      alert('时间到！' + (expired.length === 1 ? (expired[0] === 1 ? '（Ⅰ 言語知識・読解）' : '（Ⅱ 聴解）') : ''));
      syncClockState(); saveLight(); updateClock();
    }
  }
  if(!tick){
    tick = setInterval(tickFn, 250);
    document.addEventListener('visibilitychange', function(){ if(!document.hidden) tickFn(); });
    window.addEventListener('focus', tickFn);
  }
  document.getElementById('startBtn').onclick = function(){
    var c = clock[curTab];
    if(c.running){
      c.left = clockLeft(curTab);
      c.running = false; c.deadline = 0;
    }else if(c.left > 0){
      c.deadline = Date.now() + c.left * 1000;
      c.running = true; state.started = true;
    }
    syncClockState(); saveLight();
    updateClock();
  };

  // ---------- 重置：时间 + 整张卷子（清空答案、草稿、成绩弹窗；不动 quiz/history 里的历史存档） ----------
  function clearDraftBackup(){
    try{
      var req = indexedDB.open('runJP', 1);
      req.onupgradeneeded = function(){ if(!req.result.objectStoreNames.contains('n2')) req.result.createObjectStore('n2'); };
      req.onsuccess = function(){
        try{ req.result.transaction('n2','readwrite').objectStore('n2').delete('n2-'+CODE); }catch(e){}
      };
    }catch(e){}
  }
  document.getElementById('resetBtn').onclick = function(){
    var done = Object.keys(state.answers).length;
    var msg = '重置整张卷子？\n\n' +
              (done ? '会清空已作答的 ' + done + ' 题答案，' : '') +
              '并把 Ⅰ / Ⅱ 的计时都恢复到 ' + fmt(TIMER[1]) + ' / ' + fmt(TIMER[2]) + '。\n' +
              '（浏览器里的作答草稿会删除；已保存到 quiz/history 的交卷记录不受影响）';
    if(!window.confirm(msg)) return;
    clock = {1:{left:TIMER[1], running:false, deadline:0}, 2:{left:TIMER[2], running:false, deadline:0}};
    state = {answers:{}, started:false, useMinutes:{}};
    groups.forEach(function(g){ g.opts.forEach(function(o){ o.classList.remove('picked'); }); });
    clearReviewMarks(); reviewSnap = null;
    try{ localStorage.removeItem(KEY); }catch(e){}
    clearDraftBackup();
    lastResult = null; lastNotice = null;
    var resEl = document.getElementById('result'); if(resEl) resEl.classList.remove('show');
    var au = document.getElementById('autosave'); if(au){ au.textContent = ''; au.classList.remove('ok'); }
    setCurrent(null);
    updateStat();
    showTab(1);
    tabScroll[1] = 0; tabScroll[2] = 0;
    updateClock();
    window.scrollTo(0,0);
  };

  // ---------- 交卷（计数规则：三科全部题目都作答、完整做完，才计入 1 次做题次数） ----------
  // 做题记录只存在 quiz/history 文件夹里（不再写 localStorage）；作答草稿仍自动保存在浏览器，方便续做。
  function answersSig(ans){
    return Object.keys(ans).sort().map(function(k){ return k+':'+ans[k]; }).join(',');
  }

  function computeResult(){
    var res = {sections:{}, totalEst:0, missing:{}};
    var answered = 0, missingAll = 0;
    ['vocab','reading','listening'].forEach(function(sec){
      var gs = groups.filter(function(g){ return g.sec===sec; });
      var right = 0, miss = 0;
      gs.forEach(function(g){
        if(state.answers[g.id]==null) miss++;
        else{
          answered++;
          if(g.correct>=0 && state.answers[g.id]===g.correct) right++;
        }
      });
      var est = gs.length ? Math.round(right / gs.length * 600) / 10 : 0; // 一位小数
      res.sections[sec] = {right:right, total:gs.length, est:est};
      res.missing[sec] = miss;
      missingAll += miss;
      res.totalEst += est;
    });
    res.totalEst = Math.round(res.totalEst*10)/10;
    res.passed = res.totalEst>=90 && ['vocab','reading','listening'].every(function(s){ return res.sections[s].est>=19; });
    res.answered = answered;
    res.total = totalQ;
    res.missingTotal = missingAll;
    res.complete = totalQ > 0 && missingAll === 0;
    res.ts = Date.now();
    return res;
  }

  // ---------- 存档文件夹：锁死 quiz/history（文件夹名必须是 history 且里面含 index.html） ----------
  // 完整交卷时自动保存一份：首次交卷弹授权（确认 → 选 quiz/history → 允许读写），句柄存 IndexedDB runJPfs / handles / historyWriteDir；
  // 以后交卷直接写入；取消/选错/失败/超时则回退为自动下载。
  var histWriteHandle = null;   // 已授权的写句柄
  var histHintHandle = null;    // 历史页只读打开过的 quiz/history，仅用于让选择器默认定位到它
  function fsGetHandleByKey(key){
    return new Promise(function(resolve){
      try{
        var req = indexedDB.open('runJPfs', 1);
        req.onupgradeneeded = function(){ if(!req.result.objectStoreNames.contains('handles')) req.result.createObjectStore('handles'); };
        req.onsuccess = function(){
          var db = req.result;
          if(!db.objectStoreNames.contains('handles')){ resolve(null); return; }
          try{
            var g = db.transaction('handles','readonly').objectStore('handles').get(key);
            g.onsuccess = function(){ resolve(g.result || null); };
            g.onerror = function(){ resolve(null); };
          }catch(e){ resolve(null); }
        };
        req.onerror = function(){ resolve(null); };
      }catch(e){ resolve(null); }
    });
  }
  function fsSetHandleByKey(key, h){
    return new Promise(function(resolve){
      try{
        var req = indexedDB.open('runJPfs', 1);
        req.onupgradeneeded = function(){ if(!req.result.objectStoreNames.contains('handles')) req.result.createObjectStore('handles'); };
        req.onsuccess = function(){
          try{
            var tx = req.result.transaction('handles','readwrite');
            tx.objectStore('handles').put(h, key);
            tx.oncomplete = function(){ resolve(true); };
            tx.onerror = function(){ resolve(false); };
            tx.onabort = function(){ resolve(false); };
          }catch(e){ resolve(false); }
        };
        req.onerror = function(){ resolve(false); };
      }catch(e){ resolve(false); }
    });
  }
  // 锁死校验：必须是 quiz/history（名字为 history 且含生成的 index.html）
  function isHistoryDir(h){
    if(!h || h.name !== 'history' || !h.getFileHandle) return Promise.resolve(false);
    return h.getFileHandle('index.html').then(function(){ return true; }).catch(function(){ return false; });
  }
  fsGetHandleByKey('historyWriteDir').then(function(h){ if(h) histWriteHandle = h; }).catch(function(){});
  fsGetHandleByKey('historyDir').then(function(h){ if(h) histHintHandle = h; }).catch(function(){});

  function downloadJSON(name, obj){
    var blob = new Blob([JSON.stringify(obj,null,2)], {type:'application/json'});
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a); a.click();
    setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 800);
  }
  function historyFileName(ts){
    var d = new Date(ts), p = function(n){ return (n<10?'0':'')+n; };
    return 'n2-' + CODE + '-' + d.getFullYear() + p(d.getMonth()+1) + p(d.getDate()) + '-' + p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds()) + '.json';
  }
  function setAutoSave(text, ok){
    var el = document.getElementById('autosave');
    if(!el) return;
    el.textContent = '自动存档：' + text;
    el.classList.toggle('ok', !!ok);
  }
  // 文件夹选择器的起始位置：已经授权过句柄就定位到句柄（也就是上次选的 quiz/history）；
  // 首次没有句柄时，浏览器出于安全不允许传任意路径，只能给「已知文件夹」关键字——
  // 这里按本页在磁盘上的位置推断项目放在 桌面 / 下载 / 文稿 里，尽量少翻几层。
  function pickerStartIn(){
    var p = '';
    try{ p = decodeURIComponent(location.pathname || ''); }catch(e){ p = location.pathname || ''; }
    if(/(^|[\\/])Downloads([\\/]|$)/i.test(p)) return 'downloads';
    if(/(^|[\\/])Desktop([\\/]|$)/i.test(p)) return 'desktop';
    if(/(^|[\\/])Documents([\\/]|$)/i.test(p)) return 'documents';
    return '';
  }
  function historyPathText(){
    try{
      var u = new URL('../../quiz/history/', location.href);
      if(u.protocol === 'file:') return decodeURIComponent(u.pathname);
    }catch(e){}
    return '';
  }
  function dirPickerOpts(mode){
    var opts = {id:'runjp-history', mode:mode};
    var hint = histWriteHandle || histHintHandle;
    if(hint && hint.kind === 'directory'){ opts.startIn = hint; }
    else { var s = pickerStartIn(); if(s) opts.startIn = s; }
    return opts;
  }
  // 扫描 quiz/history 里本卷已有的存档：{count: 完整做完的记录数, dup: 是否已存在相同作答（含未完整）}
  async function scanFolder(h, sig){
    var list = [];
    try{
      for await (var e of h.values()){
        if(e.kind !== 'file' || !/^n2-.*\.json$/i.test(e.name)) continue;
        try{
          var f = await e.getFile();
          var o = JSON.parse(await f.text());
          if(o && o.code === CODE && o.result) list.push(o);
        }catch(x){}
      }
    }catch(e){}
    var dup = false, count = 0;
    list.forEach(function(o){
      var isComplete = !(o.counted === false || o.result.complete === false);
      if(isComplete) count++;
      if(!sig || o.draft === true) return;
      if(o.sig === sig || (o.answers && answersSig(o.answers) === sig)) dup = true;
    });
    return {count:count, dup:dup};
  }

  // 删除本卷旧的暂存文件（一份卷只保留最新一份暂存；交卷成功后也会清理旧暂存）
  async function removeDrafts(h){
    try{
      var names = [];
      for await (var e of h.values()){
        if(e.kind !== 'file' || !/^n2-.*\.json$/i.test(e.name)) continue;
        try{
          var f = await e.getFile(); var o = JSON.parse(await f.text());
          if(o && o.code === CODE && o.draft === true) names.push(e.name);
        }catch(x){}
      }
      for(var i=0;i<names.length;i++){ try{ await h.removeEntry(names[i]); }catch(x){} }
    }catch(e){}
  }

  function autoArchive(res, sig){
    var payload = buildPayload(res, lastNotice || {counted:true, n:0});
    var name = historyFileName(res.ts), done = false;
    function finish(text, ok){ if(done) return; done = true; setAutoSave(text, ok); }
    function fallback(why){
      try{
        downloadJSON(name, payload);
        finish('已自动下载 ' + name + '（' + why + '）；把文件放进 quiz/history 文件夹，或下次交卷时再选择该文件夹', false);
      }catch(e){ finish('自动导出失败：' + (e && e.message ? e.message : e), false); }
    }
    function markDup(count){
      if(lastNotice){ lastNotice.dup = true; lastNotice.n = count; }
      var nt = document.querySelector('#rtable .notice');
      if(nt){
        nt.className = 'notice';
        nt.textContent = payload.counted ? '与已记录的完整作答完全相同，不重复计数、不重复导出。' : '与已记录的作答完全相同，不重复导出。';
      }
    }
    function saveTo(h){
      return h.queryPermission({mode:'readwrite'}).then(function(perm){
        if(perm === 'granted') return perm;
        return h.requestPermission ? h.requestPermission({mode:'readwrite'}) : 'denied';
      }).then(function(perm){
        if(perm !== 'granted') throw new Error('文件夹未授权');
        return scanFolder(h, sig).then(function(info){
          if(info.dup){
            markDup(info.count);
            finish(payload.counted
              ? ('与已记录的完整作答相同，不重复计数、未重复导出（累计 ' + info.count + ' 次）')
              : '与已记录的作答相同，未重复导出', false);
            return;
          }
          payload.attempts = info.count + (payload.counted ? 1 : 0);
          return h.getFileHandle(name, {create:true})
            .then(function(fh){ return fh.createWritable(); })
            .then(function(w){ return Promise.resolve(w.write(JSON.stringify(payload, null, 2))).then(function(){ return w.close(); }); })
            .then(function(){ return removeDrafts(h); })
            .then(function(){
              if(lastNotice){ lastNotice.n = payload.attempts; }
              finish('已保存到 quiz/history → ' + name + (payload.counted
                ? ('（累计 ' + payload.attempts + ' 次；到「历史记录」页点「重新读取」即可看到）')
                : '（未完整做完，不计入做题次数；到「历史记录」页点「重新读取」即可看到）'), !!payload.counted);
            });
        });
      });
    }
    // 首次（或句柄失效）：交卷时弹授权——确认 → 选 quiz/history → 允许读写
    function pickAndWrite(){
      if(!window.showDirectoryPicker){ fallback('当前浏览器不支持选择文件夹'); return; }
      var hp = historyPathText();
      var ok = window.confirm('交卷！\n\n要把本次成绩自动保存一份到 quiz/history 文件夹吗？\n（未完整做完也会保存，只是不计入做题次数）\n首次使用需要你选择一次该文件夹并允许访问，以后每次交卷都会自动保存，不再询问。\n\n点「确定」→ 选择 quiz/history 文件夹\n点「取消」→ 只自动下载 JSON' + (hp ? '\n\n本项目的 quiz/history 位置：\n' + hp + '\n（在选择窗口里按 ⌘⇧G 或 Ctrl+L 可直接粘贴这个路径）' : ''));
      if(!ok){ fallback('未选择存档文件夹'); return; }
      var opts = dirPickerOpts('readwrite');
      var pick = window.showDirectoryPicker(opts).catch(function(err){
        if(err && err.name === 'AbortError') throw err;
        if(opts.startIn){ delete opts.startIn; return window.showDirectoryPicker(opts); }
        throw err;
      });
      pick.then(function(h){
        return isHistoryDir(h).then(function(good){
          if(!good){
            alert('请选择 quiz/history 文件夹（当前选的是「' + (h && h.name || '?') + '」）。\n本次改为自动下载 JSON。');
            throw new Error('__wrongdir__');
          }
          histWriteHandle = h;
          fsSetHandleByKey('historyWriteDir', h);
          return saveTo(h);
        });
      }).catch(function(err){
        if(err && err.name === 'AbortError'){ fallback('已取消选择文件夹'); return; }
        if(err && err.message === '__wrongdir__'){ fallback('所选不是 quiz/history 文件夹'); return; }
        fallback('保存失败：' + (err && err.message ? err.message : err));
      });
    }
    if(!histWriteHandle){ pickAndWrite(); return; }
    // 不给授权等待设超时：Chrome 重新弹「允许此网站修改文件？」时，用户看多久都行；
    // 拒绝/取消会以 'denied' 正常返回并回退下载，避免「先超时下载、后又写入」的重复存档
    saveTo(histWriteHandle).catch(function(err){
      if(err && err.name === 'AbortError'){ fallback('未授权文件夹'); return; }
      if(err && err.name === 'NotFoundError'){ histWriteHandle = null; fallback('原文件夹已失效，请下次交卷时重新选择 quiz/history'); return; }
      fallback('写入 quiz/history 失败：' + (err && err.message ? err.message : err));
    });
  }

  function buildPayload(res, info){
    return {paper:'JLPT N2 '+CODE, code:CODE, ts:res.ts, answers:state.answers, result:res,
            counted:!!(info && info.counted), attempts:(info && info.n) || 0,
            sig:answersSig(state.answers), items:ITEMS,
            timer:{1:{left:clockLeft(1), running:false}, 2:{left:clockLeft(2), running:false}}};
  }

  var lastResult = null, lastNotice = null;
  // 顶栏「交卷 / 暂存」→ 弹窗二选一
  var actionModal = document.getElementById('actionModal');
  function closeAction(){ actionModal.classList.remove('show'); }
  document.getElementById('submitBtn').onclick = function(){
    syncClockState();
    var done = Object.keys(state.answers).length;
    document.getElementById('amSub').textContent =
      '已作答 ' + done + ' / ' + totalQ + ' 题 · Ⅰ 剩余 ' + fmt(clockLeft(1)) + ' · Ⅱ 剩余 ' + fmt(clockLeft(2));
    actionModal.classList.add('show');
  };
  document.getElementById('amCancel').onclick = closeAction;
  actionModal.addEventListener('click', function(ev){ if(ev.target === actionModal) closeAction(); });
  document.getElementById('amSubmit').onclick = function(){ closeAction(); doSubmit(); };
  document.getElementById('amDraft').onclick = function(){ closeAction(); saveDraft(); };

  function doSubmit(){
    var res = computeResult();
    var counted = res.complete;
    if(!counted){
      var miss = res.missing;
      var msg = '还有 ' + res.missingTotal + ' 题未答（言語知識 ' + miss.vocab + ' / 読解 ' + miss.reading + ' / 聴解 ' + miss.listening + '）。\n' +
                '未完整做完的卷子不计入做题次数。\n\n仍要交卷查看成绩吗？';
      if(!window.confirm(msg)) return;
    }
    syncClockState();
    lastResult = res;
    lastNotice = {counted:counted, dup:false, n:0};
    state.review = {answers: JSON.parse(JSON.stringify(state.answers)), ts: res.ts};
    save();
    applyReview(state.review);
    setAutoSave('准备中…', false);
    showResult(res, lastNotice);
    // 完整做完与未完整做完都保存一份到 quiz/history；区别只在 counted（是否计入次数/平均）
    autoArchive(res, answersSig(state.answers));
  }

  // ---------- 暂存：把当前作答 + 剩余时间存进 quiz/history（不计分、不计次数，可在历史页「继续」） ----------
  function draftFileName(ts){
    var d = new Date(ts), p = function(n){ return (n<10?'0':'')+n; };
    return 'n2-' + CODE + '-draft-' + d.getFullYear() + p(d.getMonth()+1) + p(d.getDate()) + '-' + p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds()) + '.json';
  }
  function saveDraft(){
    syncClockState();
    saveLight();
    var res = computeResult();
    var ts = Date.now();
    var payload = {
      paper:'JLPT N2 '+CODE, code:CODE, ts:ts, draft:true, counted:false,
      answers:state.answers, result:Object.assign({}, res, {complete:false, ts:ts}),
      attempts:0, sig:answersSig(state.answers), items:ITEMS,
      timer:{1:{left:clockLeft(1), running:false}, 2:{left:clockLeft(2), running:false}},
      tab:curTab
    };
    var name = draftFileName(ts), done = false;
    function finish(text, ok){ if(done) return; done = true; setAutoSave(text, ok); }
    function fallback(why){
      try{
        downloadJSON(name, payload);
        finish('已暂存并下载 ' + name + '（' + why + '）；把文件放进 quiz/history 文件夹，或在历史记录页导入', false);
      }catch(e){ finish('暂存失败：' + (e && e.message ? e.message : e), false); }
    }
    function writeTo(h){
      return h.queryPermission({mode:'readwrite'}).then(function(perm){
        if(perm === 'granted') return perm;
        return h.requestPermission ? h.requestPermission({mode:'readwrite'}) : 'denied';
      }).then(function(perm){
        if(perm !== 'granted') throw new Error('文件夹未授权');
        return removeDrafts(h);
      }).then(function(){
        return h.getFileHandle(name, {create:true});
      }).then(function(fh){ return fh.createWritable(); })
      .then(function(w){ return Promise.resolve(w.write(JSON.stringify(payload, null, 2))).then(function(){ return w.close(); }); })
      .then(function(){
        finish('已暂存到 quiz/history → ' + name + '（不计分、不计次数；到「历史记录」页点「继续」接着做）', true);
      });
    }
    function pickAndWrite(){
      if(!window.showDirectoryPicker){ fallback('当前浏览器不支持选择文件夹'); return; }
      var hp2 = historyPathText();
      var ok = window.confirm('暂存进度\n\n要把当前作答和剩余时间保存到 quiz/history 文件夹吗？\n首次使用需要你选择一次该文件夹并允许访问，以后会自动保存，不再询问。\n\n点「确定」→ 选择 quiz/history 文件夹\n点「取消」→ 只自动下载 JSON' + (hp2 ? '\n\n本项目的 quiz/history 位置：\n' + hp2 + '\n（在选择窗口里按 ⌘⇧G 或 Ctrl+L 可直接粘贴这个路径）' : ''));
      if(!ok){ fallback('未选择存档文件夹'); return; }
      var opts = dirPickerOpts('readwrite');
      var pick = window.showDirectoryPicker(opts).catch(function(err){
        if(err && err.name === 'AbortError') throw err;
        if(opts.startIn){ delete opts.startIn; return window.showDirectoryPicker(opts); }
        throw err;
      });
      pick.then(function(h){
        return isHistoryDir(h).then(function(good){
          if(!good){
            alert('请选择 quiz/history 文件夹（当前选的是「' + (h && h.name || '?') + '」）。\n本次改为自动下载 JSON。');
            throw new Error('__wrongdir__');
          }
          histWriteHandle = h;
          fsSetHandleByKey('historyWriteDir', h);
          return writeTo(h);
        });
      }).catch(function(err){
        if(err && err.name === 'AbortError'){ fallback('已取消选择文件夹'); return; }
        if(err && err.message === '__wrongdir__'){ fallback('所选不是 quiz/history 文件夹'); return; }
        fallback('保存失败：' + (err && err.message ? err.message : err));
      });
    }
    if(!histWriteHandle){ pickAndWrite(); return; }
    // 同交卷：不设授权超时，避免「先超时下载、后又写入」的重复暂存
    writeTo(histWriteHandle).catch(function(err){
      if(err && err.name === 'AbortError'){ fallback('未授权文件夹'); return; }
      if(err && err.name === 'NotFoundError'){ histWriteHandle = null; fallback('原文件夹已失效，请下次暂存时重新选择 quiz/history'); return; }
      fallback('写入 quiz/history 失败：' + (err && err.message ? err.message : err));
    });
  }

  function showResult(res, info){
    info = info || lastNotice || {counted:!!res.complete};
    document.getElementById('rsub').textContent = new Date(res.ts).toLocaleString() + ' ｜ 作答 '+res.answered+' / '+totalQ+' 题';
    var html = '<table><thead><tr><th>部分</th><th class="num">答对</th><th class="num">估算分(满分60)</th></tr></thead><tbody>';
    ['vocab','reading','listening'].forEach(function(sec){
      var s = res.sections[sec];
      html += '<tr><td>'+SECTIONS[sec].label+'</td><td class="num">'+s.right+' / '+s.total+'</td><td class="num">'+s.est+'</td></tr>';
    });
    html += '<tr><td><b>合计（估算）</b></td><td></td><td class="num"><b>'+res.totalEst+' / 180</b></td></tr></tbody></table>';
    html += '<div class="total">'+res.totalEst+' <span style="font-size:14px;color:#888">/ 180</span> '+
            '<span class="verdict '+(res.passed?'ok':'ng')+'">'+(res.passed?'达合格线（估算）':'未达合格线（估算）')+'</span></div>';
    if(info.counted){
      html += '<div class="notice ok">已完整做完，本次计入做题次数</div>';
    }else{
      var miss = res.missing || {};
      html += '<div class="notice">未完整做完：还有 ' + res.missingTotal + ' 题未答（言語知識 ' + (miss.vocab||0) +
              ' / 読解 ' + (miss.reading||0) + ' / 聴解 ' + (miss.listening||0) + '），本次不计入做题次数。</div>';
    }
    var wb2 = document.getElementById('wrongBtn2');
    if(wb2){
      var snapAns = (reviewSnap && reviewSnap.answers) || state.answers;
      var wn = 0, wnBad = 0, wnMiss = 0;
      groups.forEach(function(g){ var stt = reviewStateOf(g, snapAns); if(!stt.ok){ wn++; if(stt.miss) wnMiss++; else wnBad++; } });
      wb2.textContent = wn ? ('只看错题（' + wn + '）') : '全部答对';
      wb2.title = wn ? ('错选 ' + wnBad + ' 题 · 未作答 ' + wnMiss + ' 题') : '';
    }
    document.getElementById('rtable').innerHTML = html;
    document.getElementById('result').classList.add('show');
  }

  // ---------- 交卷后回看：逐题标对错 + 只看错题 ----------
  var reviewSnap = null;
  var wrongBtn = document.getElementById('wrongBtn');
  function reviewStateOf(g, answers){
    var my = answers ? answers[g.id] : null;
    if(my == null) return {my:null, ok:false, miss:true};
    return {my:my, ok:(g.correct >= 0 && my === g.correct), miss:false};
  }
  function clearReviewMarks(){
    groups.forEach(function(g){
      g.opts.forEach(function(o){ o.classList.remove('rv-right','rv-wrong'); });
      if(g.qEl) g.qEl.classList.remove('rv-ok','rv-bad','rv-miss');
      if(g.tagEl && g.tagEl.parentNode) g.tagEl.parentNode.removeChild(g.tagEl);
      g.tagEl = null;
      if(g.anBtn && g.anBtn.parentNode) g.anBtn.parentNode.removeChild(g.anBtn);
      g.anBtn = null;
    });
    document.body.classList.remove('review-on','only-wrong');
    if(wrongBtn){ wrongBtn.textContent = '只看错题'; wrongBtn.classList.remove('on'); }
    Array.prototype.forEach.call(document.querySelectorAll('#qcBody .qj'), function(b){ b.classList.remove('ok','bad','miss'); });
    closeAn();
  }
  function applyReview(snap){
    clearReviewMarks();
    reviewSnap = snap || null;
    if(!reviewSnap) return;
    document.body.classList.add('review-on');
    var ans = reviewSnap.answers || {};
    var qList = [], qStat = [];
    groups.forEach(function(g){
      var st = reviewStateOf(g, ans);
      g.opts.forEach(function(o, i){
        if(i === g.correct) o.classList.add('rv-right');
        if(!st.ok && !st.miss && i === st.my) o.classList.add('rv-wrong');
      });
      var tag = document.createElement('span');
      tag.className = 'rv-tag ' + (st.ok ? 'ok' : (st.miss ? 'miss' : 'bad'));
      tag.textContent = st.ok ? '✓ 答对了'
        : (st.miss ? ('－ 未作答' + (g.correct >= 0 ? ' · 正确答案 ' + (g.correct+1) : ''))
                   : ('✗ 你选了 ' + (st.my+1) + (g.correct >= 0 ? ' · 正确答案 ' + (g.correct+1) : '')));
      if(g.el.parentNode) g.el.parentNode.insertBefore(tag, g.el.nextSibling);
      g.tagEl = tag;
      // 「看解析」按钮：有原始解析的题才有；同一 article 只放一个（文章の文法一篇文章多个空共用一篇解析）
      if(g.qEl && ORIG[g.qEl.id]){
        var anBtn = g.qEl.querySelector('.rv-an-btn');
        if(!anBtn){
          anBtn = document.createElement('button');
          anBtn.type = 'button';
          anBtn.className = 'rv-an-btn';
          anBtn.textContent = '看解析';
          anBtn.title = '查看这道题的答案与解析（原题库解析）';
          anBtn.onclick = (function(grp){ return function(ev){ ev.preventDefault(); ev.stopPropagation(); openAn(grp); }; })(g);
          if(tag.parentNode) tag.parentNode.insertBefore(anBtn, tag.nextSibling);
        }
        g.anBtn = anBtn;
      }
      var b = document.querySelector('#qcBody .qj[data-qj="'+g.id+'"]');
      if(b) b.classList.add(st.ok ? 'ok' : (st.miss ? 'miss' : 'bad'));
      var qi = qList.indexOf(g.qEl);
      if(qi < 0){ qList.push(g.qEl); qStat.push({ok:true, miss:true}); qi = qList.length - 1; }
      if(!st.ok) qStat[qi].ok = false;
      if(!st.miss) qStat[qi].miss = false;
    });
    qList.forEach(function(q, i){
      q.classList.remove('rv-ok','rv-bad','rv-miss');
      q.classList.add(qStat[i].ok ? 'rv-ok' : (qStat[i].miss ? 'rv-miss' : 'rv-bad'));
    });
  }
  function exitReview(){
    if(!reviewSnap && !document.body.classList.contains('review-on')) return;
    reviewSnap = null;
    if(state.review) delete state.review;
    clearReviewMarks();
    try{ localStorage.setItem(KEY, JSON.stringify(state)); }catch(e){}
  }
  function setOnlyWrong(on, silent){
    if(on){
      if(!reviewSnap) return;
      var ans = reviewSnap.answers || {};
      var first = null;
      for(var i=0;i<groups.length;i++){ if(!reviewStateOf(groups[i], ans).ok){ first = groups[i]; break; } }
      if(!first){ if(!silent) alert('这张卷子全部答对，没有错题。'); return; }
      document.body.classList.add('only-wrong');
      if(wrongBtn){ wrongBtn.classList.add('on'); wrongBtn.textContent = '显示全部'; }
      jumpTo(first.id);
      return;
    }
    document.body.classList.remove('only-wrong');
    if(wrongBtn){ wrongBtn.classList.remove('on'); wrongBtn.textContent = '只看错题'; }
    // 去掉地址栏里的 ?wrong=1：刷新后不再强制只看错题
    try{ if(/[?&]wrong=1(&|$)/.test(location.search)) history.replaceState(null, '', location.pathname + location.hash); }catch(e){}
    setTimeout(spy, 80);
  }
  if(wrongBtn) wrongBtn.onclick = function(){ setOnlyWrong(!document.body.classList.contains('only-wrong')); };

  document.getElementById('againBtn').onclick = function(){
    document.getElementById('result').classList.remove('show');
    if(document.body.classList.contains('only-wrong')) setOnlyWrong(false);
  };
  document.getElementById('wrongBtn2').onclick = function(){
    document.getElementById('result').classList.remove('show');
    setOnlyWrong(true);
  };

  // ---------- 交卷后「看解析」：iframe 弹层（用原站 CSS 独立渲染整道题：题面 + 答案与解析） ----------
  var anModal = document.getElementById('anModal');
  var anFrame = document.getElementById('anFrame');
  var anTitleEl = document.getElementById('anTitle');
  var anPending = '';
  var anPlayBtn = document.getElementById('anPlay'), anAudioSrc = '';
  function stopAnAudio(){
    if(anAudio){ try{ anAudio.pause(); }catch(e){} anAudio = null; }
    if(anPlayBtn) anPlayBtn.textContent = '▶ 重听本题';
  }
  // 弹层内的附加样式：统一原站三套配色（词汇 .xv / 阅读 .xr / 听力 .xl）为当前主题的中性色 + 主红；译文不再模糊
  var AN_EXTRA = '\nhtml,body{background:var(--an-bg)!important;margin:0}' +
    '\nbody{padding:14px 16px 20px}' +
    '\n.blurcn,.masked{filter:none!important;opacity:1!important;cursor:auto!important}' +
    '\n:root{--an-bg:#f3f4f6;--an-card:#ffffff;--an-ink:#1d1d1f;--an-sub:#5b6069;--an-line:#e2e2e6;--an-soft:#fdecec;--an-red:#e60012;--focus:#e60012}' +
    '\nhtml[data-theme="dark"]{--an-bg:#16171a;--an-card:#202228;--an-ink:#e9eaee;--an-sub:#a7acb6;--an-line:#343842;--an-soft:#3a2326;--an-red:#ff4d5a;--focus:#ff4d5a}' +
    '\nhtml:not([data-theme="dark"]) .xv,html:not([data-theme="dark"]) .xg,html:not([data-theme="dark"]) .xr .rwrap,html:not([data-theme="dark"]) .xl,' +
    'html[data-theme="dark"] .xv,html[data-theme="dark"] .xg,html[data-theme="dark"] .xr .rwrap,html[data-theme="dark"] .xl{' +
      '--bg:var(--an-bg);--card:var(--an-card);--paper:var(--an-card);--ink:var(--an-ink);--sub:var(--an-sub);' +
      '--line:var(--an-line);--line2:var(--an-line);' +
      '--accent:var(--an-red);--accent-soft:var(--an-soft);--accent2:var(--an-red);--accent2-soft:var(--an-soft);' +
      '--blue:var(--an-red);--blue-soft:var(--an-soft);--purple:var(--an-red);--purple-soft:var(--an-soft);' +
      '--amber:var(--an-red);--amber-soft:var(--an-soft);' +
      '--warn:var(--an-red);--warn-soft:var(--an-soft);--mark:var(--an-soft);--basis:var(--an-soft);--flyer:var(--an-card);' +
      '--ok-soft:var(--an-soft);--ng-soft:var(--an-soft);--green-soft:var(--an-soft);--hover:var(--an-card)}' +
    '\narticle.xq{background:var(--an-card)!important;border:1px solid var(--an-line)!important;border-radius:16px!important;box-shadow:none!important}' +
    '\narticle.xq :is(div,li,ul,section,p,blockquote,details){background-color:transparent!important}' +
    '\narticle.xq .chip,article.xq .sig,article.xq .icon,article.xq .ansbadge{background-color:var(--an-soft)!important}' +
    '\narticle.xq .icon.i-blue,article.xq .icon.i-green{color:var(--an-red)!important}' +
    '\n.s-zh{display:block;margin:2px 0 8px;padding:5px 10px 5px 12px;border-left:3px solid var(--an-red);' +
      'color:var(--an-ink);background:var(--an-soft);border-radius:6px;font-size:.86em;line-height:1.7;font-family:inherit}' +
    '\n.audio-row,.audio-label,.xq-an .pbtn,.xq-an .toggle-all,.xq-an .replay-button{display:none!important}' +
    '\n.xq-an .v-tag{background:var(--an-red)!important;color:#fff!important}' +
    '\n::-webkit-scrollbar{width:10px;height:10px}::-webkit-scrollbar-track{background:transparent}' +
    '::-webkit-scrollbar-thumb{background:var(--an-line);border-radius:999px;border:2px solid transparent;background-clip:padding-box}' +
    '::-webkit-scrollbar-thumb:hover{background:var(--an-red)}::-webkit-scrollbar-button{display:none;width:0;height:0}::-webkit-scrollbar-corner{background:transparent}';
  // 弹层内的交互（原站脚本没带过来，这里补上）：阅读「原文 / 対照 / 翻訳」切换 + 原文里点句子显示/收起中文
  var AN_UI_JS = '<script>(function(){' +
    'document.addEventListener("click",function(e){' +
    'var s=e.target.closest?e.target.closest(".segmented .seg"):null;' +
    'if(s){var rw=s.closest(".rwrap");var pm=rw?rw.querySelector(".pmode"):null;var m=s.getAttribute("data-mode");' +
    'if(pm&&m){pm.classList.remove("mode-orig","mode-split","mode-trans");pm.classList.add("mode-"+m);' +
    'Array.prototype.forEach.call(s.parentNode.querySelectorAll(".seg"),function(x){x.classList.toggle("on",x===s);});}return;}' +
    'var t=e.target.closest?e.target.closest(".pane-jp .s"):null;' +
    'if(t){var zh=t.getAttribute("data-zh");if(!zh)return;var nx=t.nextElementSibling;' +
    'if(nx&&nx.classList&&nx.classList.contains("s-zh")){nx.parentNode.removeChild(nx);return;}' +
    'var d=document.createElement("span");d.className="s-zh";d.textContent=zh;t.parentNode.insertBefore(d,t.nextSibling);}' +
    '});})();<\/script>';
  function closeAn(){ if(anModal) anModal.classList.remove('show'); stopAnAudio(); }
  function paintAn(){
    if(!AN_READY || !anFrame) return;
    var d = null;
    try{ d = anFrame.contentDocument; }catch(e){}
    if(!d || !d.body) return;
    try{
      d.documentElement.dataset.theme = document.documentElement.dataset.theme || 'light';
      d.body.innerHTML = anPending || '';
      // 听力解析里「逐句原文」原本靠原站脚本展开/收起：内容已全部直出，把提示改成静态标题
      Array.prototype.forEach.call(d.body.querySelectorAll('.sec-title'), function(el){
        if(el.textContent.indexOf('逐句原文') >= 0) el.textContent = '逐句原文';
      });
      d.body.scrollTop = 0; d.documentElement.scrollTop = 0;
    }catch(e){}
  }
  function openAn(g){
    if(!g) return;
    var id = g.qEl && g.qEl.id;
    var html = id && ORIG[id];
    if(!html){ alert('这道题没有解析数据。'); return; }
    anPending = html;
    // 听力题：把本题的单题音频挂到弹层「重听本题」按钮
    stopAnAudio();
    var aSrc = '';
    if(g.sec === 'listening' && g.qEl){
      var qa = g.qEl.querySelector('audio');
      if(qa) aSrc = qa.getAttribute('src') || qa.src || '';
    }
    anAudioSrc = aSrc;
    if(anPlayBtn){
      if(aSrc){ anPlayBtn.hidden = false; anPlayBtn.textContent = '▶ 重听本题'; }
      else { anPlayBtn.hidden = true; }
    }
    var ttl = (g.label || '题目').replace(/\s*·\s*第\d+題$/, '');
    if(anTitleEl) anTitleEl.textContent = (ttl || '题目') + ' · 答案与解析';
    anModal.classList.add('show');
    if(!AN_READY){
      var doc = '<!DOCTYPE html><html data-theme="' + (document.documentElement.dataset.theme || 'light') +
        '"><head><meta charset="utf-8"><style>' + AN_CSS + AN_EXTRA + '</style></head><body>' + AN_UI_JS + '</body></html>';
      anFrame.onload = function(){ AN_READY = true; paintAn(); };
      anFrame.srcdoc = doc;
    }else{
      paintAn();
    }
  }
  if(anPlayBtn) anPlayBtn.onclick = function(){
    if(!anAudioSrc) return;
    if(anAudio && !anAudio.paused){ try{ anAudio.pause(); }catch(e){} return; }
    if(!anAudio){
      anAudio = new Audio(anAudioSrc);
      try{ anAudio.playbackRate = playRate; }catch(e){}
      anAudio.addEventListener('pause', function(){ if(anPlayBtn) anPlayBtn.textContent = '▶ 重听本题'; });
      anAudio.addEventListener('ended', function(){ if(anPlayBtn) anPlayBtn.textContent = '▶ 重听本题'; });
    }
    pauseOtherAudios(null);
    try{ var ap = anAudio.play(); if(ap && ap.catch) ap.catch(function(){}); }catch(e){}
    anPlayBtn.textContent = '⏸ 暂停';
  };
  if(anModal){
    anModal.addEventListener('click', function(ev){ if(ev.target === anModal) closeAn(); });
    document.getElementById('anClose').onclick = closeAn;
    document.addEventListener('keydown', function(ev){ if(ev.key === 'Escape' && anModal.classList.contains('show')) closeAn(); });
  }

  // ---------- 键盘快捷键：1–4 选当前题选项；←/→ 上一题/下一题（弹窗/输入框时不响应） ----------
  function anyModalOpen(){
    return document.getElementById('result').classList.contains('show') ||
           document.getElementById('actionModal').classList.contains('show') ||
           (anModal && anModal.classList.contains('show'));
  }
  function navList(){
    var vis = groups.filter(function(g){ return SECTIONS[g.sec].tab === curTab; });
    if(document.body.classList.contains('only-wrong') && reviewSnap){
      var ans = reviewSnap.answers || {};
      vis = vis.filter(function(g){ return !reviewStateOf(g, ans).ok; });
    }
    return vis;
  }
  document.addEventListener('keydown', function(ev){
    if(ev.defaultPrevented || ev.ctrlKey || ev.metaKey || ev.altKey || ev.isComposing) return;
    var t = ev.target;
    if(t && (/^(INPUT|TEXTAREA|SELECT|OPTION)$/.test(t.tagName || '') || t.isContentEditable)) return;
    if(anyModalOpen()) return;
    var k = ev.key;
    if(/^[1-4]$/.test(k)){
      var g = curQid ? groups.find(function(x){ return x.id === curQid; }) : null;
      if(!g || SECTIONS[g.sec].tab !== curTab) return;
      var el = g.opts && g.opts[+k - 1];
      if(el && el.click){ ev.preventDefault(); el.click(); }
      return;
    }
    if(k === 'ArrowLeft' || k === 'ArrowRight'){
      var list = navList(); if(!list.length) return;
      var i = -1;
      for(var j=0;j<list.length;j++){ if(list[j].id === curQid){ i = j; break; } }
      if(i < 0) i = 0;
      var n = k === 'ArrowRight' ? i + 1 : i - 1;
      if(n < 0 || n >= list.length) return;
      ev.preventDefault();
      jumpTo(list[n].id);
    }
  });

  // ---------- 手动导出（始终可用） ----------
  document.getElementById('expBtn').onclick = function(){
    var res = lastResult || computeResult();
    var info = lastNotice || {counted:!!res.complete, n:0};
    downloadJSON('n2-'+CODE+'-result.json', buildPayload(res, info));
  };

  // ---------- 深浅色 ----------
  var themeBtn = document.getElementById('themeBtn');
  function applyTheme(t){
    document.documentElement.dataset.theme = t;
    try{ localStorage.setItem('runjp-theme', t); }catch(e){}
    themeBtn.textContent = t === 'dark' ? '浅色' : '深色';
    themeBtn.title = t === 'dark' ? '切换到浅色' : '切换到深色';
  }
  themeBtn.onclick = function(){
    applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  };
  applyTheme(document.documentElement.dataset.theme || 'light');

  // ---------- 音频播放条公共：互斥播放（同一时间只响一个） ----------
  var qAudios = [];
  // 播放倍速：完整听力 / 单题播放条 / 看解析弹层重听 共用（点完整听力条的倍速按钮切换）
  var RATE_KEY = 'runjp-play-rate', PLAY_RATES = [0.75, 1, 1.25, 1.5], playRate = 1, anAudio = null;
  try{ var _pr = parseFloat(localStorage.getItem(RATE_KEY)); if(_pr && PLAY_RATES.indexOf(_pr) >= 0) playRate = _pr; }catch(e){}
  function rateLabel(r){ return (r === 1 ? '1.0' : String(r)) + '×'; }
  function applyRate(){
    Array.prototype.forEach.call(document.querySelectorAll('#sec-listening audio'), function(a){
      try{ a.defaultPlaybackRate = playRate; a.playbackRate = playRate; }catch(e){}
    });
    try{ if(anAudio){ anAudio.playbackRate = playRate; } }catch(e){}
    var b = document.getElementById('flRate');
    if(b) b.textContent = rateLabel(playRate);
  }
  function cycleRate(){
    var i = PLAY_RATES.indexOf(playRate);
    playRate = PLAY_RATES[(i < 0 ? 1 : i + 1) % PLAY_RATES.length];
    try{ localStorage.setItem(RATE_KEY, String(playRate)); }catch(e){}
    applyRate();
  }
  function pauseOtherAudios(except){
    qAudios.forEach(function(a){ if(a !== except && !a.paused){ try{ a.pause(); }catch(e){} } });
    var fa = document.getElementById('flAudio');
    if(fa && fa !== except && !fa.paused){ try{ fa.pause(); }catch(e){} }
    if(anAudio && anAudio !== except && !anAudio.paused){ try{ anAudio.pause(); }catch(e){} }
  }
  var ICON_PLAY = '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>';
  var ICON_PAUSE = '<svg viewBox="0 0 24 24"><path d="M7 5h4v14H7zM13 5h4v14h-4z"/></svg>';
  function fmtTime(sec){ sec = Math.max(0, Math.floor(sec || 0)); var m = Math.floor(sec/60), r = sec%60; return (m<10?'0':'')+m+':'+(r<10?'0':'')+r; }
  function bindSeek(track, audio, onSeek){
    var drag = false;
    function seekAt(cx){
      var d = audio.duration; if(!isFinite(d) || d <= 0) return;
      var r = track.getBoundingClientRect(); if(!r.width) return;
      var ratio = Math.max(0, Math.min(1, (cx - r.left) / r.width));
      try{ audio.currentTime = ratio * d; }catch(e){}
      if(onSeek) onSeek(ratio);
    }
    track.addEventListener('pointerdown', function(ev){ drag = true; try{ track.setPointerCapture(ev.pointerId); }catch(e){} seekAt(ev.clientX); ev.preventDefault(); });
    track.addEventListener('pointermove', function(ev){ if(drag) seekAt(ev.clientX); });
    track.addEventListener('pointerup', function(){ drag = false; });
    track.addEventListener('pointercancel', function(){ drag = false; });
  }

  // ---------- 聴解单题音频：替换成和主题一致的紧凑播放条 ----------
  function enhanceQuestionAudio(a){
    a.classList.add('qa-native');
    var bar = document.createElement('div');
    bar.className = 'qa-bar';
    bar.innerHTML = '<button type="button" class="qa-play" aria-label="播放"></button>' +
      '<span class="qa-time qa-cur">00:00</span>' +
      '<div class="qa-track"><div class="qa-fill"></div></div>' +
      '<span class="qa-time qa-dur">00:00</span>';
    a.parentNode.insertBefore(bar, a.nextSibling);
    var playB = bar.querySelector('.qa-play'), curEl = bar.querySelector('.qa-cur'), durEl = bar.querySelector('.qa-dur');
    var track = bar.querySelector('.qa-track'), fill = bar.querySelector('.qa-fill');
    function setIcon(p){ playB.innerHTML = p ? ICON_PAUSE : ICON_PLAY; playB.setAttribute('aria-label', p ? '暂停' : '播放'); }
    function paint(){
      curEl.textContent = fmtTime(a.currentTime);
      var d = a.duration;
      if(isFinite(d) && d > 0){ durEl.textContent = fmtTime(d); fill.style.width = Math.max(0, Math.min(100, a.currentTime / d * 100)) + '%'; }
    }
    playB.onclick = function(){
      if(a.paused){
        if(a.ended){ try{ a.currentTime = 0; }catch(e){} }
        pauseOtherAudios(a);
        try{ var pr = a.play(); if(pr && pr.catch) pr.catch(function(){}); }catch(e){}
      }else{ a.pause(); }
    };
    a.addEventListener('play', function(){ try{ a.playbackRate = playRate; }catch(e){} setIcon(true); pauseOtherAudios(a); paint(); });
    a.addEventListener('pause', function(){ setIcon(false); });
    a.addEventListener('ended', function(){ setIcon(false); paint(); });
    a.addEventListener('loadedmetadata', function(){ try{ a.playbackRate = playRate; }catch(e){} paint(); });
    a.addEventListener('durationchange', paint);
    a.addEventListener('timeupdate', paint);
    bindSeek(track, a, paint);
    setIcon(false);
    qAudios.push(a);
  }

  // ---------- 完整听力：有原版完整音频就直接用它；没有则按顺序连续播放单题音频 ----------
  (function initFullListen(){
    var box = document.getElementById('fullListen');
    if(!box) return;
    var fullSrc = box.getAttribute('data-full');
    var single = !!fullSrc;
    var list = [];
    if(single){
      list.push({src: fullSrc, label: '原版完整听力（含例题、读题指示与答题留白）'});
    }else{
      Array.prototype.forEach.call(document.querySelectorAll('#sec-listening article.xq'), function(art){
        var a = art.querySelector('audio');
        if(!a) return;
        var src = a.getAttribute('src');
        if(!src) return;
        var no = art.querySelector('.xq-no'), kind = art.querySelector('.xq-kind');
        var grp = art.closest ? art.closest('.xgrp') : null;
        var gh = grp ? grp.querySelector('.xgh') : null;
        var head = '';
        if(gh){
          var c = gh.cloneNode(true), k = c.querySelector('.xgk');
          if(k) k.remove();
          head = cleanText(c.textContent);
        }
        var parts = [head, kind ? cleanText(kind.textContent) : '', no ? cleanText(no.textContent) : ''].filter(Boolean);
        list.push({src:src, label:parts.join(' · ')});
      });
    }
    if(!list.length){ box.style.display = 'none'; return; }
    var au = document.getElementById('flAudio');
    var pos = document.getElementById('flPos'), now = document.getElementById('flNow');
    var gapCb = document.getElementById('flGap');
    var prevB = document.getElementById('flPrev'), nextB = document.getElementById('flNext');
    var playB = document.getElementById('flPlay');
    var curEl = document.getElementById('flCur'), durEl = document.getElementById('flDur');
    var track = document.getElementById('flTrack'), fill = document.getElementById('flFill');
    var sub = document.getElementById('flSub');
    if(single){
      box.classList.add('fl-single');
      if(sub) sub.textContent = '原版完整音频（含例题、读题指示与答题留白）· 直接点这里就行，不用逐题点下面的音频';
    }
    function setPlayIcon(playing){ playB.innerHTML = playing ? ICON_PAUSE : ICON_PLAY; playB.setAttribute('aria-label', playing ? '暂停' : '播放'); }
    var idx = 0, gapTimer = null;
    function stopGap(){ if(gapTimer){ clearTimeout(gapTimer); gapTimer = null; } }
    function render(){
      if(single){
        pos.textContent = '原版完整音频';
        now.textContent = list[0].label;
        return;
      }
      pos.textContent = '第 ' + (idx+1) + ' / ' + list.length + ' 段';
      now.textContent = list[idx].label || ('第 ' + (idx+1) + ' 段');
      prevB.disabled = idx <= 0;
      nextB.disabled = idx >= list.length - 1;
      box.setAttribute('data-idx', idx);
    }
    function resetProgress(){ curEl.textContent = '00:00'; durEl.textContent = '00:00'; fill.style.width = '0%'; }
    function load(i, play){
      stopGap();
      idx = Math.max(0, Math.min(list.length - 1, i));
      au.src = list[idx].src;
      try{ au.defaultPlaybackRate = playRate; au.playbackRate = playRate; }catch(e){}
      resetProgress();
      render();
      if(play){ pauseOtherAudios(au); try{ var pr = au.play(); if(pr && pr.catch) pr.catch(function(){}); }catch(e){} }
    }
    function playNext(){
      if(single || idx >= list.length - 1){ render(); return; }
      load(idx + 1, true);
    }
    playB.onclick = function(){
      if(au.paused){
        if(au.ended){
          if(single){ try{ au.currentTime = 0; }catch(e){} pauseOtherAudios(au); try{ var p0 = au.play(); if(p0 && p0.catch) p0.catch(function(){}); }catch(e){} return; }
          if(idx >= list.length - 1){ load(0, true); return; }
          load(idx + 1, true);
          return;
        }
        pauseOtherAudios(au);
        try{ var pr = au.play(); if(pr && pr.catch) pr.catch(function(){}); }catch(e){}
      }else{
        au.pause();
      }
    };
    au.addEventListener('play', function(){
      try{ au.playbackRate = playRate; }catch(e){}
      setPlayIcon(true);
      pauseOtherAudios(au);
    });
    au.addEventListener('pause', function(){ stopGap(); setPlayIcon(false); });
    au.addEventListener('ended', function(){
      setPlayIcon(false);
      if(single) return;
      if(idx >= list.length - 1) return;
      if(gapCb && gapCb.checked){ stopGap(); gapTimer = setTimeout(playNext, 2000); }
      else playNext();
    });
    function onMeta(){
      var d = au.duration;
      durEl.textContent = (isFinite(d) && d > 0) ? fmtTime(d) : '--:--';
    }
    au.addEventListener('loadedmetadata', function(){ try{ au.playbackRate = playRate; }catch(e){} onMeta(); });
    au.addEventListener('durationchange', onMeta);
    au.addEventListener('timeupdate', function(){
      var d = au.duration;
      curEl.textContent = fmtTime(au.currentTime);
      if(isFinite(d) && d > 0) fill.style.width = Math.max(0, Math.min(100, au.currentTime / d * 100)) + '%';
    });
    bindSeek(track, au, function(ratio){
      var d = au.duration;
      if(isFinite(d) && d > 0){
        fill.style.width = (ratio * 100) + '%';
        curEl.textContent = fmtTime(ratio * d);
      }
    });
    prevB.onclick = function(){ if(!single) load(idx - 1, true); };
    nextB.onclick = function(){ if(!single) load(idx + 1, true); };
    var rateB = document.getElementById('flRate');
    if(rateB) rateB.onclick = cycleRate;
    applyRate();
    load(0, false);
    setPlayIcon(false);
  })();

  // 给每个单题音频装上自定义播放条
  Array.prototype.forEach.call(document.querySelectorAll('#sec-listening article.xq audio'), enhanceQuestionAudio);
  // 交卷后刷新/重开页面：恢复回看对错标记
  if(state.review && state.review.answers) applyReview(state.review);
  // 从历史页「前往试卷（含纠错）」点进来：直接只看错题/空题并跳到第一题
  try{ if(reviewSnap && /[?&]wrong=1(&|$)/.test(location.search)) setOnlyWrong(true, true); }catch(e){}
  setBarH();
  showTab(1);
  updateClock();
})();
</script>
</body>
</html>
'''


HISTORY_TEMPLATE = r'''<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>JLPT N2 真题 · 历史记录与错题索引</title>
<script>try{document.documentElement.dataset.theme=localStorage.getItem('runjp-theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');if(/Mac/i.test(navigator.platform||''))document.documentElement.dataset.os='mac';if('onpagereveal' in window)document.documentElement.classList.add('vt')}catch(e){}</script>
<style>
:root{
  --red:#e60012; --red-soft:#ffe9ea;
  --bg:#eef0f3; --card:#ffffff; --soft:#f5f6f8;
  --text:#1d1d1f; --muted:#6f7078; --line:rgba(0,0,0,.08);
  --shadow:0 10px 30px rgba(20,20,30,.07);
  --ok:#1d7a46; --ok-bg:#e6f4ec; --warn:#9a5b00; --warn-bg:#fff2d9;
  --track:#e6e8ec;
  --c-vocab:#e60012; --c-reading:#e08a1e; --c-listening:#2f7fe0;
  --sb:#c6cad2; --sb-hover:#e60012;
}
html[data-theme="dark"]{
  --red:#ff3b47; --red-soft:#3a2326;
  --bg:#16171a; --card:#202228; --soft:#2a2d34;
  --text:#e9eaee; --muted:#9a9fab; --line:rgba(255,255,255,.10);
  --shadow:0 10px 30px rgba(0,0,0,.35);
  --ok:#63d18d; --ok-bg:#1f3328; --warn:#ffc266; --warn-bg:#3d3220;
  --track:#2e323a;
  --c-vocab:#ff3b47; --c-reading:#ffb454; --c-listening:#6aa9ff;
  --sb:#4b505d; --sb-hover:#ff4d5a;
}
*{box-sizing:border-box}
/* 滚动条：与考卷页同一套风格（细、圆角、无箭头，悬停变红）；macOS 保留系统原生浮层滚动条 */
html:not([data-os="mac"])::-webkit-scrollbar,
html:not([data-os="mac"]) ::-webkit-scrollbar{width:10px;height:10px}
html:not([data-os="mac"]) ::-webkit-scrollbar-track{background:transparent}
html:not([data-os="mac"]) ::-webkit-scrollbar-thumb{background:var(--sb);border-radius:999px;border:2px solid transparent;background-clip:padding-box}
html:not([data-os="mac"]) ::-webkit-scrollbar-thumb:hover{background:var(--sb-hover);border:2px solid transparent;background-clip:padding-box}
html:not([data-os="mac"]) ::-webkit-scrollbar-thumb:active{background:var(--sb-hover);border:2px solid transparent;background-clip:padding-box}
html:not([data-os="mac"]) ::-webkit-scrollbar-button{display:none;width:0;height:0}
html:not([data-os="mac"]) ::-webkit-scrollbar-corner{background:transparent}
html:not([data-os="mac"]) .tblwrap::-webkit-scrollbar{width:8px;height:8px}
@supports not selector(::-webkit-scrollbar){
  html:not([data-os="mac"]) *{scrollbar-width:thin;scrollbar-color:var(--sb) transparent}
}
html,body{margin:0;padding:0}
body{
  background:var(--bg); color:var(--text);
  font-family:"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",system-ui,-apple-system,sans-serif;
  -webkit-font-smoothing:antialiased; transition:background .2s,color .2s;
}
header{
  position:sticky;top:0;z-index:50;height:58px;display:flex;align-items:center;gap:12px;
  padding:0 18px;background:var(--card);border-bottom:1px solid var(--line);
}
.logo{width:32px;height:32px;border-radius:10px;background:var(--red);color:#fff;font-weight:800;font-size:13px;display:grid;place-items:center;flex:none}
.brand{display:flex;align-items:baseline;gap:8px;font-weight:800;font-size:17px;letter-spacing:-.2px}
.brand small{font-weight:500;font-size:12px;color:var(--muted);letter-spacing:0}
.brand .by{font-weight:600;font-size:11.5px;letter-spacing:.04em;color:var(--muted);opacity:.9;margin-left:2px}
.brand .by a{color:var(--red);font-weight:800;letter-spacing:.14em;text-decoration:none;border-bottom:1px dotted transparent;transition:border-color .15s ease,opacity .15s ease}
.brand .by a:hover{border-color:var(--red);opacity:.85}
footer .by{font-weight:700;letter-spacing:.08em;color:var(--muted)}
footer a.ren{color:var(--red);font-weight:800;letter-spacing:.12em;text-decoration:none;border-bottom:1px dotted transparent;transition:border-color .15s ease,opacity .15s ease}
footer a.ren:hover{border-color:var(--red);opacity:.85}
footer a.ren-url{color:var(--muted);text-decoration:none;border-bottom:1px dotted var(--line)}
footer a.ren-url:hover{color:var(--red);border-color:var(--red)}
.spacer{flex:1}
.hbtn{
  border:1px solid var(--line);background:var(--soft);color:var(--text);font:inherit;font-size:13px;
  padding:8px 14px;border-radius:999px;cursor:pointer;transition:.15s;text-decoration:none;
  display:inline-flex;align-items:center;gap:4px;white-space:nowrap;
}
.hbtn:hover{border-color:var(--red);color:var(--red)}
main{max-width:1120px;margin:0 auto;padding:26px 18px 70px}
.hero{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap;margin:6px 2px 18px}
.hero h1{font-size:26px;margin:0;letter-spacing:-.3px}
.hero h1 i{font-style:normal;background:var(--red);color:#fff;border-radius:8px;padding:2px 9px;font-size:15px;margin-right:8px;vertical-align:2px}
.hero p{margin:8px 0 0;color:var(--muted);font-size:13px;line-height:1.8;max-width:820px}
.hero code,.empty code{background:var(--soft);border:1px solid var(--line);border-radius:6px;padding:1px 5px;font-size:12px}
.srcbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:18px;padding:12px 14px;margin-bottom:14px;box-shadow:var(--shadow)}
.btn{border:1px solid var(--line);background:var(--soft);color:var(--text);font:inherit;font-size:13px;font-weight:600;padding:8px 14px;border-radius:999px;cursor:pointer;transition:.15s}
.btn:hover{border-color:var(--red);color:var(--red)}
.btn.red{background:var(--red);border-color:var(--red);color:#fff}
.btn.red:hover{color:#fff;opacity:.92}
.btn[hidden]{display:none}
.srcstat{font-size:12px;color:var(--muted);margin-left:auto;line-height:1.6}
.empty{background:var(--card);border:1px dashed var(--line);border-radius:20px;padding:26px 24px;color:var(--muted);font-size:13.5px;line-height:1.95;box-shadow:var(--shadow)}
.empty b{color:var(--text)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-bottom:14px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:14px 16px;box-shadow:var(--shadow)}
.st-k{font-size:12px;color:var(--muted);font-weight:600}
.st-v{font-size:22px;font-weight:800;letter-spacing:-.3px;margin:4px 0 2px;font-variant-numeric:tabular-nums}
.st-s{font-size:11.5px;color:var(--muted);line-height:1.5}
.panel-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media (max-width:860px){.panel-grid{grid-template-columns:1fr}}
.panel{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:18px 18px 16px;box-shadow:var(--shadow);margin-bottom:12px;min-width:0}
.panel.wide{grid-column:1/-1}
.panel h3{margin:0 0 10px;font-size:15px;font-weight:800}
.panel h3 small{font-weight:500;color:var(--muted);font-size:12px;margin-left:6px}
.panel h3.detail-h{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
#goPaper{flex:none;border:1px solid var(--red);background:var(--red);color:#fff;border-radius:999px;
  padding:9px 20px;font-size:14px;font-weight:800;line-height:1.3;cursor:pointer;font-family:inherit;white-space:nowrap;
  box-shadow:0 4px 14px rgba(230,0,18,.28);transition:opacity .12s,transform .1s}
#goPaper:hover{opacity:.9}
#goPaper:active{transform:scale(.97)}
.panel-sub{font-size:12px;color:var(--muted);margin-bottom:8px;line-height:1.6}
.hint{font-size:12px;color:var(--muted);line-height:1.7;margin-top:8px}
.hint.ok-hint{color:var(--ok);font-weight:600}
.donut-wrap{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
.donut{width:150px;height:150px;flex:none}
.d-track{fill:none;stroke:var(--track)}
.d-seg{fill:none}
.d-val{font-size:24px;font-weight:800;fill:var(--text);font-variant-numeric:tabular-nums}
.d-sub{font-size:10px;fill:var(--muted)}
.legend2{flex:1;min-width:150px;display:flex;flex-direction:column;gap:8px}
.lg{display:flex;align-items:center;gap:6px;font-size:13px;line-height:1.4;flex-wrap:wrap}
.lg .dot{width:10px;height:10px;border-radius:3px;flex:none}
.lg-l{min-width:52px;font-weight:600}
.lg b{font-variant-numeric:tabular-nums}
.lg-p{color:var(--muted);font-size:11.5px}
.bars{width:100%;height:auto;display:block}
.bars .grid{stroke:var(--track);stroke-width:1}
.bars .grid.goal{stroke:var(--red);stroke-dasharray:4 4;stroke-width:1.2;opacity:.7}
.bars .axis{font-size:10px;fill:var(--muted)}
.bars .goal-t{fill:var(--red)}
.bars .bar{fill:var(--red);opacity:.88}
.bars .bar.okb{fill:#2e9d5b}
.bars .barv{font-size:10px;fill:var(--text);font-weight:700}
.tblwrap{overflow:auto;max-height:430px;border:1px solid var(--line);border-radius:14px}
.tbl{width:100%;border-collapse:collapse;font-size:13px}
.tbl th{position:sticky;top:0;background:var(--soft);color:var(--muted);font-size:11.5px;font-weight:700;text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap;z-index:1}
.tbl td{padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:middle}
.tbl tr:last-child td{border-bottom:none}
.tbl .num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.tbl .sub{color:var(--muted);font-size:11px}
tr.rec{cursor:pointer}
tr.rec:hover td{background:var(--soft)}
tr.rec.sel td{background:var(--red);color:#fff}
tr.rec.sel td .sub{color:#fff}
tr.rec.sel td .pill{background:#fff;color:var(--red);border-color:#fff}
#recList .tblwrap{max-height:234px}
.del{font:inherit;font-size:11.5px;font-weight:700;padding:3px 10px;border-radius:999px;border:1px solid var(--line);background:var(--soft);color:var(--muted);cursor:pointer;white-space:nowrap}
.del:hover{border-color:var(--red);color:var(--red)}
tr.rec.sel td .del{background:#fff;color:var(--red);border-color:#fff}
.cont{font:inherit;font-size:11.5px;font-weight:700;padding:3px 10px;border-radius:999px;border:1px solid var(--red);background:var(--red);color:#fff;cursor:pointer;white-space:nowrap;margin-right:4px}
.cont:hover{opacity:.88}
tr.rec.sel td .cont{background:#fff;color:var(--red);border-color:#fff}
.chips{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin:8px 0}
.chips-k{font-size:12px;color:var(--muted);margin-right:2px}
.chip{border:1px solid var(--line);background:var(--soft);color:var(--text);font:inherit;font-size:12.5px;font-weight:600;padding:6px 12px;border-radius:999px;cursor:pointer}
.chip:hover{border-color:var(--red);color:var(--red)}
.chip.on{background:var(--red);border-color:var(--red);color:#fff}
.pill{display:inline-block;font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;border:1px solid transparent;white-space:nowrap}
.pill.ok{background:var(--ok-bg);color:var(--ok)}
.pill.off{background:var(--soft);color:var(--muted);border-color:var(--line)}
.pill.ng{background:var(--red-soft);color:var(--red)}
.pill.warn{background:var(--warn-bg);color:var(--warn)}
.blank{display:inline-block;background:var(--soft);border:1px dashed var(--muted);border-radius:6px;padding:0 6px;font-size:11.5px;color:var(--muted)}
.cnt{color:var(--red);font-variant-numeric:tabular-nums}
.meta-t{font-size:12.5px;color:var(--muted);margin-left:8px}
footer{text-align:center;color:var(--muted);font-size:12px;margin-top:28px;line-height:1.8}

/* ===== 题型正确率（薄弱项） ===== */
.tstats{display:flex;flex-direction:column;gap:8px}
.tst-top{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:2px}
.tst-row{display:grid;grid-template-columns:minmax(150px,1.5fr) 58px 1fr 92px;gap:10px;align-items:center;font-size:12.5px}
.tst-name{font-weight:700;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tst-sec{font-size:11px;color:var(--muted);font-weight:500}
.tst-bar{height:8px;border-radius:999px;background:var(--track);overflow:hidden}
.tst-bar i{display:block;height:100%;border-radius:999px}
.tst-num{text-align:right;font-variant-numeric:tabular-nums;color:var(--muted);white-space:nowrap}
.tst-num b{color:var(--text);font-weight:700}
@media (max-width:560px){.tst-row{grid-template-columns:1fr 58px 1fr}.tst-sec{display:none}}

/* ===== 动效：页面淡入、内容切换、悬停/按压过渡 ===== */
@keyframes pageIn{from{opacity:0}to{opacity:1}}
@keyframes softIn{from{opacity:.25;transform:translateY(5px)}to{opacity:1;transform:none}}
main{animation:pageIn .3s cubic-bezier(.22,.8,.28,1) both}
.swap{animation:softIn .2s cubic-bezier(.22,.8,.28,1) both}
.tbl td{transition:background-color .16s ease,color .16s ease}
.chip,.del,.cont,.btn,.hbtn{transition:background-color .15s ease,border-color .15s ease,color .15s ease,opacity .15s ease,transform .1s ease}
.chip:active,.del:active,.cont:active,.btn:active,.hbtn:active,#goPaper:active{transform:scale(.97)}
@media (prefers-reduced-motion: reduce){
  *,*::before,*::after{animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important;transition-delay:0s!important}
}

/* ===== 跨页面切换动效（View Transitions）：主页 ↔ 试卷 ↔ 历史页 淡入滑出 ===== */
@view-transition{navigation:auto}
html.vt main{animation:none}
html.vt #main:not(.layout-swap){animation:none}
@keyframes pgVtOld{to{opacity:0;transform:translateY(-8px) scale(.995)}}
@keyframes pgVtNew{from{opacity:0;transform:translateY(10px) scale(.995)}to{opacity:1;transform:none}}
::view-transition{background:var(--bg)}
::view-transition-group(root){animation-duration:.34s;animation-timing-function:cubic-bezier(.22,.8,.28,1)}
::view-transition-old(root){animation:pgVtOld .15s ease both}
::view-transition-new(root){animation:pgVtNew .3s cubic-bezier(.22,.8,.28,1) .04s both}
@media (prefers-reduced-motion: reduce){
  ::view-transition-group(root),::view-transition-old(root),::view-transition-new(root){animation-duration:.001ms!important;animation-delay:0s!important}
}
/* ===== 移动端 / 平板适配（手机、iPad） ===== */
html{-webkit-text-size-adjust:100%;-webkit-tap-highlight-color:transparent}
a,button{touch-action:manipulation}
@media (max-width:700px){
  header{padding:0 12px;gap:8px;height:54px}
  .logo{width:28px;height:28px;border-radius:8px;font-size:12px}
  .brand{font-size:15px;white-space:nowrap;gap:5px;min-width:0}
  .brand small,.brand .by{display:none}
  .hbtn{padding:7px 11px;font-size:12.5px}
  main{padding:16px 12px 56px}
  .hero{margin:2px 0 14px}
  .hero h1{font-size:21px}
  .hero h1 i{font-size:13px;padding:2px 7px;margin-right:6px}
  .hero p{font-size:12.5px;line-height:1.8}
  .srcbar{padding:10px 12px;border-radius:16px;gap:6px}
  .btn{padding:9px 14px;font-size:13px}
  .srcstat{margin-left:0;flex-basis:100%}
  .empty{padding:18px 15px;font-size:12.5px;line-height:1.85;border-radius:16px}
  .stats{gap:10px}
  .stat{padding:12px 13px;border-radius:15px}
  .st-v{font-size:20px}
  .panel{padding:15px 13px 13px;border-radius:16px}
  .panel h3{font-size:14px}
  .panel h3 small{font-size:11px;margin-left:4px}
  #goPaper{padding:8px 15px;font-size:13px}
  .donut-wrap{gap:12px}
  .donut{width:132px;height:132px}
  .tblwrap{border-radius:12px}
  .tbl{font-size:12.5px}
  .tbl th,.tbl td{padding:7px 8px}
  .del,.cont{padding:4px 9px;font-size:11px}
  .chips{gap:5px}
  .chip{padding:6px 10px;font-size:12px}
  .tst-row{grid-template-columns:minmax(120px,1.4fr) 54px 1fr 86px;gap:8px;font-size:12px}
  footer{font-size:11.5px;margin-top:20px}
}
@media (hover:none), (pointer:coarse){
  .hbtn,.btn{min-height:38px}
  .chip,.del,.cont{min-height:32px}
  #goPaper{min-height:40px}
  tr.rec td{padding-top:10px;padding-bottom:10px}
}

</style>
</head>
<body>
<header>
  <div class="logo">N2</div>
  <div class="brand">历史记录 <small>自动存档 · 错题索引</small><span class="by">by <a href="https://ren.spirgen.com" target="_blank" rel="noopener" title="REN · ren.spirgen.com">REN</a></span></div>
  <div class="spacer"></div>
  <a class="hbtn" href="../index.html">← 模拟考列表</a>
  <button class="hbtn" id="themeBtn">深色</button>
</header>
<main>
  <div class="hero">
    <div>
      <h1><i>N2</i>做题历史 · 错题索引</h1>
      <p>存档只放在 <code>quiz/history</code> 文件夹，不再存浏览器；记录与错题不按级别区分，统一一份。<b>打开的文件夹</b>里的成绩 JSON（只读，不会修改文件）与<b>手动拖入</b>的 JSON 自动去重合并。考卷页完整交卷时会自动保存一份 JSON 到 <code>quiz/history</code>，回到这里点「重新读取」即可看到；每条记录旁有「删除」按钮。</p>
    </div>
  </div>

  <div class="srcbar">
    <button class="btn red" id="openBtn" title="在新标签页打开 quiz/history 文件夹（查看里面的 JSON 文件）并刷新记录；首次需要选择一次该文件夹">打开文件夹</button>
    <button class="btn" id="reloadBtn">重新读取</button>
    <input type="file" id="dirInput" webkitdirectory multiple hidden>
    <span class="srcstat" id="srcstat"></span>
  </div>

  <div class="empty" id="empty">
    <b>还没有做题记录。</b><br>
    1. 在模拟考页点「<b>交卷 / 暂存</b>」→ 选「交卷」或「暂存」时，会提示选择一次 <code>quiz/history</code> 文件夹并允许访问——之后每次交卷 / 暂存都会自动保存一份 JSON 到这里。未完整做完或暂存的不计入做题次数 / 最高 / 平均 / 趋势 / 高频错题等统计；暂存和未完整的记录可以在本页点「<b>继续</b>」接着做（如果点了取消，则改为自动下载 JSON，把它放进 <code>quiz/history</code> 即可）。<br>
    2. 点上方「打开文件夹」：首次选一次 <code>quiz/history</code>（<b>只读</b>，不会改文件），之后会直接读取这个文件夹，不再弹选择器（浏览器若要求授权点「允许」即可）。<br>
    3. 也可以把 JSON 文件直接拖到本页。
  </div>

  <div id="dash" style="display:none">
    <div class="stats" id="stats"></div>

    <div class="panel-grid">
      <div class="panel">
        <h3>得分构成 <small>选中记录 · 三科估算分</small></h3>
        <div id="pieScore"></div>
      </div>
      <div class="panel">
        <h3>错题科目构成 <small>选中记录 · 错选 + 空题</small></h3>
        <div id="pieWrong"></div>
      </div>
      <div class="panel wide">
        <h3>历次总分趋势 <small>完整做完的记录 · 最近 12 次</small></h3>
        <div id="trend"></div>
      </div>
    </div>

    <div class="panel" id="recPanel">
      <h3>全部记录 <small>点击一行查看该次的扇形图与错题索引</small></h3>
      <div id="recList"></div>
    </div>

    <div class="panel" id="detailPanel">
      <h3 class="detail-h"><span>错题索引 <small id="detailTitle"></small></span><button type="button" id="goPaper" title="打开这套卷子并标出这次的对错（含纠错）">前往试卷（含纠错）→</button></h3>
      <div class="panel-sub" id="detailMeta"></div>
      <div id="wrongList"></div>
    </div>

    <div class="panel" id="typePanel">
      <h3>题型正确率 <small>全部完整记录 · 正确率最低的排最前</small></h3>
      <div id="typeStats"></div>
    </div>

    <div class="panel">
      <h3>高频错题汇总 <small>全部完整记录 · 按错次排序</small></h3>
      <div id="aggWrong"></div>
    </div>
  </div>

  <footer>全部数据只在本机浏览器里处理，不上传网络 · 估算分 = 正确率 × 60，官方为尺度得点 · <span class="by">BY</span> <a class="ren" href="https://ren.spirgen.com" target="_blank" rel="noopener" title="REN · ren.spirgen.com">REN</a> · <a class="ren-url" href="https://ren.spirgen.com" target="_blank" rel="noopener">ren.spirgen.com</a></footer>
</main>

<script>
(function(){
  'use strict';
  var SEC_LABEL = {vocab:'言語知識', reading:'読解', listening:'聴解'};
  var SEC_ORDER = ['vocab','reading','listening'];
  var FS_DB = 'runJPfs', FS_STORE = 'handles', FS_KEY = 'historyDir';

  var fileRecs = [];     // 手动拖入的 JSON（仅本次页面有效）
  var dirRecs = [];      // 「打开文件夹」读到的 JSON
  var records = [];      // 合并去重后的全部记录
  var selectedKey = null;
  var detailSec = 'all';
  var dirHandle = null;
  var srcInfo = {dir:'', files:0};

  function $(id){ return document.getElementById(id); }
  function esc(s){
    return String(s==null?'':s).replace(/[&<>"']/g, function(c){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
    });
  }
  function fmtTs(ts){
    if(!ts) return '—';
    var d = new Date(ts), p = function(n){ return (n<10?'0':'')+n; };
    return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+' '+p(d.getHours())+':'+p(d.getMinutes());
  }
  function fmtShort(ts){
    if(!ts) return '—';
    var d = new Date(ts), p = function(n){ return (n<10?'0':'')+n; };
    return p(d.getMonth()+1)+'-'+p(d.getDate());
  }
  function labelOf(code){
    var m = /^(\d{4})-(\d{2})$/.exec(code||'');
    return m ? (m[1]+'年'+parseInt(m[2],10)+'月') : (code||'未知');
  }
  function totalOf(rec){ return rec.result && typeof rec.result.totalEst === 'number' ? rec.result.totalEst : 0; }
  function sumSec(rec){
    var t = 0, s = rec.result.sections || {};
    SEC_ORDER.forEach(function(k){ t += (s[k] && s[k].total) || 0; });
    return t;
  }

  // ---------- 主题 ----------
  var themeKey = 'runjp-theme';
  function setTheme(t){
    document.documentElement.dataset.theme = t;
    $('themeBtn').textContent = t === 'dark' ? '浅色' : '深色';
    try{ localStorage.setItem(themeKey, t); }catch(e){}
  }
  $('themeBtn').onclick = function(){
    setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  };
  setTheme(document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));

  // ---------- 记录解析 ----------
  function parseRecord(obj, src){
    try{
      if(!obj || typeof obj !== 'object') return null;
      var r = obj.result;
      if(!r || !r.sections || !obj.answers) return null;
      var code = obj.code || (String(obj.paper||'').match(/\d{4}-\d{2}/)||[])[0] || '未知';
      var total = r.total || sumSec({result:r});
      var complete;
      if(obj.counted === true || r.complete === true) complete = true;
      else if(obj.counted === false || r.complete === false) complete = false;
      else complete = total > 0 && typeof r.answered === 'number' && r.answered >= total;
      var ts = obj.ts || r.ts || 0;
      return {code:code, ts:ts, answers:obj.answers, result:r,
              items:Array.isArray(obj.items) && obj.items.length ? obj.items : null,
              complete:complete, file:'', from:'',
              draft: obj.draft === true,
              timer: (obj.timer && typeof obj.timer === 'object') ? obj.timer : null};
    }catch(e){ return null; }
  }

  function loadFiles(files, src){
    var out = [];
    files.forEach(function(f){
      var rec = parseRecord(f.obj, src);
      if(rec){ rec.file = f.name || ''; rec.from = src; out.push(rec); }
    });
    return out;
  }

  function mergeAll(){
    var map = {};
    function put(list, pri){
      list.forEach(function(r){
        var k = r.code + '|' + r.ts, ex = map[k];
        var rr = {code:r.code, ts:r.ts, answers:r.answers, result:r.result, items:r.items,
                  complete:r.complete, file:r.file||'', from:r.from||'', draft:!!r.draft, timer:r.timer||null, _pri:pri};
        if(!ex){ map[k] = rr; return; }
        var better = (!ex.items && rr.items) || (!!ex.items === !!rr.items && pri > ex._pri);
        if(better){ rr._pri = pri; map[k] = rr; }
      });
    }
    put(fileRecs, 2); put(dirRecs, 3);
    records = Object.keys(map).map(function(k){ return map[k]; });
    records.sort(function(a,b){ return b.ts - a.ts; });
  }

  function findRec(key){
    for(var i=0;i<records.length;i++){ if(records[i].code+'|'+records[i].ts === key) return records[i]; }
    return null;
  }

  // ---------- 文件系统（File System Access API） ----------
  function fsOpen(){
    return new Promise(function(resolve){
      try{
        var req = indexedDB.open(FS_DB, 1);
        req.onupgradeneeded = function(){ if(!req.result.objectStoreNames.contains(FS_STORE)) req.result.createObjectStore(FS_STORE); };
        req.onsuccess = function(){ resolve(req.result); };
        req.onerror = function(){ resolve(null); };
      }catch(e){ resolve(null); }
    });
  }
  function fsGetHandle(){
    return fsOpen().then(function(db){
      return new Promise(function(resolve){
        if(!db || !db.objectStoreNames.contains(FS_STORE)){ resolve(null); return; }
        try{
          var g = db.transaction(FS_STORE,'readonly').objectStore(FS_STORE).get(FS_KEY);
          g.onsuccess = function(){ resolve(g.result || null); };
          g.onerror = function(){ resolve(null); };
        }catch(e){ resolve(null); }
      });
    });
  }
  function fsSetHandle(h){
    return fsOpen().then(function(db){
      return new Promise(function(resolve){
        if(!db){ resolve(false); return; }
        try{
          var tx = db.transaction(FS_STORE,'readwrite');
          tx.objectStore(FS_STORE).put(h, FS_KEY);
          tx.oncomplete = function(){ resolve(true); };
          tx.onerror = function(){ resolve(false); };
          tx.onabort = function(){ resolve(false); };
        }catch(e){ resolve(false); }
      });
    });
  }
  async function readDirHandle(handle){
    var files = [];
    for await (var entry of handle.values()){
      if(entry.kind === 'file' && /\.json$/i.test(entry.name)){
        try{
          var f = await entry.getFile();
          var txt = await f.text();
          files.push({name:entry.name, obj:JSON.parse(txt)});
        }catch(e){}
      }
    }
    return files;
  }
  // 打开已记住的文件夹：先确认/请求读取权限，再校验是不是 quiz/history，最后读取
  // 返回 'ok' | 'denied'（权限没给） | 'invalid'（句柄失效/不是 history 文件夹）
  async function openSavedDir(h){
    try{
      var perm = 'granted';
      if(h.queryPermission){
        try{ perm = await h.queryPermission({mode:'read'}); }catch(e){ perm = 'prompt'; }
      }
      if(perm !== 'granted'){
        if(!h.requestPermission) return 'denied';
        try{ perm = await h.requestPermission({mode:'read'}); }
        catch(e){ return (e && (e.name === 'NotFoundError' || e.name === 'TypeMismatchError')) ? 'invalid' : 'denied'; }
        if(perm !== 'granted') return 'denied';
      }
      if(!(await isHistoryDir(h))) return 'invalid';
      var files = await readDirHandle(h);
      dirRecs = loadFiles(files, 'dir');
      srcInfo.dir = ' · ' + files.length + ' 份 JSON';
      return 'ok';
    }catch(e){
      return (e && (e.name === 'NotFoundError' || e.name === 'TypeMismatchError')) ? 'invalid' : 'invalid';
    }
  }
  async function loadBoundDir(interactive){
    var h = dirHandle || await fsGetHandle();
    if(!h){ return false; }
    dirHandle = h;
    if(interactive) return (await openSavedDir(h)) === 'ok';
    // 非交互（页面打开时）：只查权限，不弹授权
    try{
      var perm = 'granted';
      if(h.queryPermission) perm = await h.queryPermission({mode:'read'});
      if(perm !== 'granted'){ srcInfo.dir = ' · 需点「打开文件夹」授权'; return false; }
      var files = await readDirHandle(h);
      dirRecs = loadFiles(files, 'dir');
      srcInfo.dir = ' · ' + files.length + ' 份 JSON';
      return true;
    }catch(e){ return false; }
  }

  // ---------- 统计 ----------
  function renderStats(){
    var counted = records.filter(function(r){ return r.complete; });
    var best = null, sum = 0, papers = {};
    counted.forEach(function(r){ var t = totalOf(r); if(best===null || t>best) best=t; sum+=t; papers[r.code]=1; });
    var avg = counted.length ? Math.round(sum/counted.length*10)/10 : null;
    var latest = records.length ? records[0] : null;
    var inc = records.length - counted.length;
    var tiles = [
      ['完整做完', counted.length + ' 次', inc>0 ? ('另有 '+inc+' 条未完整 / 暂存记录，不计次数') : '全部记录均为完整做完'],
      ['最高总分', best===null ? '—' : best + ' 分', '估算分 · 满分 180'],
      ['平均总分', avg===null ? '—' : avg + ' 分', counted.length ? ('按 '+counted.length+' 次完整记录') : ''],
      ['覆盖试卷', Object.keys(papers).length + ' 套', '同一套卷可多次刷'],
      ['最近一次', latest ? fmtShort(latest.ts) : '—', latest ? (labelOf(latest.code)+' · '+totalOf(latest)+' 分'+(latest.complete ? '' : (latest.draft ? '（暂存）' : '（未完整）'))) : '']
    ];
    $('stats').innerHTML = tiles.map(function(t){
      return '<div class="stat"><div class="st-k">'+esc(t[0])+'</div><div class="st-v">'+esc(t[1])+'</div><div class="st-s">'+esc(t[2])+'</div></div>';
    }).join('');
  }

  // ---------- 扇形图 ----------
  function donutSVG(segs, centerVal, centerSub){
    var r = 54, C = 2*Math.PI*r, total = 0;
    segs.forEach(function(s){ total += Math.max(0, s.value||0); });
    var svg = '<svg viewBox="0 0 140 140" class="donut" role="img">';
    svg += '<circle cx="70" cy="70" r="'+r+'" class="d-track" stroke-width="22"/>';
    if(total > 0){
      var off = 0;
      segs.forEach(function(s){
        var v = Math.max(0, s.value||0);
        if(v <= 0) return;
        var len = v/total*C;
        svg += '<circle cx="70" cy="70" r="'+r+'" class="d-seg" style="stroke:var('+s.colorVar+')" stroke-width="22" stroke-dasharray="'+
               len.toFixed(2)+' '+(C-len).toFixed(2)+'" stroke-dashoffset="'+(-off).toFixed(2)+'" transform="rotate(-90 70 70)"><title>'+
               esc(s.label)+' '+esc(s.value)+(s.unit||'')+'</title></circle>';
        off += len;
      });
    }
    svg += '<text x="70" y="66" text-anchor="middle" class="d-val">'+esc(centerVal)+'</text>';
    svg += '<text x="70" y="84" text-anchor="middle" class="d-sub">'+esc(centerSub)+'</text>';
    svg += '</svg>';
    var leg = segs.map(function(s){
      var v = Math.max(0, s.value||0);
      var pct = total > 0 ? Math.round(v/total*100) : 0;
      return '<div class="lg"><span class="dot" style="background:var('+s.colorVar+')"></span><span class="lg-l">'+esc(s.label)+
             '</span><b>'+esc(s.value)+(s.unit||'')+'</b><span class="lg-p">'+pct+'%'+(s.sub ? ' · '+esc(s.sub) : '')+'</span></div>';
    }).join('');
    return '<div class="donut-wrap">'+svg+'<div class="legend2">'+leg+'</div></div>';
  }

  function renderScoreDonut(rec){
    var secs = rec.result.sections || {};
    var segs = SEC_ORDER.map(function(s){
      var x = secs[s] || {right:0, total:0, est:0};
      return {label:SEC_LABEL[s], value:x.est||0, unit:' 分', colorVar:'--c-'+s, sub:(x.right||0)+'/'+(x.total||0)+' 题'};
    });
    $('pieScore').innerHTML = '<div class="panel-sub">'+esc(labelOf(rec.code))+' · '+esc(fmtTs(rec.ts))+(rec.complete?'':' · 未完整')+'</div>' +
      (rec.complete ? '' : '<div class="hint">'+(rec.draft?'该次为暂存（未交卷），':'该次未完整作答，')+'扇形图只反映已作答部分。</div>') +
      donutSVG(segs, String(totalOf(rec)), '/ 180 分');
  }

  // ---------- 错题 ----------
  function wrongItems(rec){
    if(!rec.items) return null;
    var out = [], right = 0, blank = 0, wrong = 0;
    rec.items.forEach(function(it){
      var id = it[0], correct = it[1], label = it[2] || id;
      var ans = rec.answers[id];
      var isBlank = (ans === undefined || ans === null);
      var isRight = !isBlank && ans === correct;
      if(isRight){ right++; return; }
      if(isBlank) blank++; else wrong++;
      out.push({id:id, sec:String(id).split('-')[0], label:label, your:isBlank?null:ans, correct:correct, blank:isBlank});
    });
    return {wrong:out, right:right, wrongN:wrong, blank:blank};
  }
  function headOf(label){
    var p = String(label||'').split(' · ');
    return p.length >= 2 ? p.slice(0,-1).join(' · ') : (label||'');
  }

  function renderWrongDonut(rec){
    var wa = wrongItems(rec);
    if(!wa){
      $('pieWrong').innerHTML = '<div class="hint">这条记录没有题目明细（旧版导出），无法统计错题。重新完整做完一次会自动带上明细。</div>';
      return;
    }
    var cnt = {vocab:0, reading:0, listening:0};
    wa.wrong.forEach(function(w){ if(cnt[w.sec] !== undefined) cnt[w.sec]++; });
    var segs = SEC_ORDER.map(function(s){
      var sec = (rec.result.sections||{})[s] || {total:0, right:0};
      return {label:SEC_LABEL[s], value:cnt[s], unit:' 题', colorVar:'--c-'+s, sub:'共 '+(sec.total||0)+' 题'};
    });
    $('pieWrong').innerHTML = '<div class="panel-sub">错选 '+wa.wrongN+' 题 · 空题 '+wa.blank+' 题 · 答对 '+wa.right+' 题</div>' +
      donutSVG(segs, String(wa.wrong.length), '错题');
  }

  function renderDetail(rec){
    if(!rec){ $('detailPanel').style.display = 'none'; return; }
    $('detailPanel').style.display = '';
    $('detailTitle').textContent = labelOf(rec.code) + ' · ' + fmtTs(rec.ts);
    var meta = '<span class="pill '+(rec.complete?'ok':(rec.draft?'warn':'off'))+'">'+(rec.complete?'完整做完 · 计入 1 次':(rec.draft?'暂存（未交卷）· 不计次数':'未完整作答 · 不计次数'))+'</span>' +
               '<span class="meta-t">总分 '+esc(totalOf(rec))+' / 180 · 作答 '+esc(rec.result.answered==null?'—':rec.result.answered)+' / '+esc(rec.result.total||sumSec(rec))+' 题</span>';
    var wa = wrongItems(rec);
    if(!wa){
      $('detailMeta').innerHTML = meta;
      $('wrongList').innerHTML = '<div class="hint">这条记录没有题目明细（items）。旧版导出的 JSON 或旧 localStorage 记录不含题目信息；重新在模拟考页完整做完一次就会带上。</div>';
      replayAnim($('wrongList'));
      return;
    }
    var cnt = {all:wa.wrong.length, vocab:0, reading:0, listening:0};
    wa.wrong.forEach(function(w){ if(cnt[w.sec] !== undefined) cnt[w.sec]++; });
    if(detailSec !== 'all' && !cnt[detailSec]) detailSec = 'all';
    var chips = ['all'].concat(SEC_ORDER).map(function(s){
      var name = s === 'all' ? '全部' : SEC_LABEL[s];
      return '<button class="chip'+(detailSec===s?' on':'')+'" data-sec="'+s+'">'+name+' '+cnt[s]+'</button>';
    }).join('');
    var byHead = {}, headTot = {};
    rec.items.forEach(function(it){ var h = headOf(it[2]); headTot[h] = (headTot[h]||0) + 1; });
    wa.wrong.forEach(function(w){ var h = headOf(w.label); byHead[h] = (byHead[h]||0) + 1; });
    var heads = Object.keys(byHead).map(function(h){ return {h:h, w:byHead[h], t:headTot[h]||0}; });
    heads.sort(function(a,b){ return b.w - a.w || a.h.localeCompare(b.h); });
    var headHtml = heads.length ? '<div class="chips"><span class="chips-k">错得最多的题型</span>' + heads.slice(0,8).map(function(x){
      return '<span class="pill warn">'+esc(x.h)+' 错 '+x.w+'/'+x.t+'</span>'; }).join('') + '</div>' : '';
    var rows = wa.wrong.filter(function(w){ return detailSec === 'all' || w.sec === detailSec; });
    var listHtml;
    if(!rows.length){
      listHtml = '<div class="hint ok-hint">没有错题' + (detailSec !== 'all' ? ('（'+SEC_LABEL[detailSec]+' 全对）') : '，本次全对') + '。</div>';
    }else{
      listHtml = '<div class="tblwrap"><table class="tbl"><thead><tr><th>科目</th><th>题号 / 题型</th><th class="num">你的答案</th><th class="num">正确答案</th><th>类型</th></tr></thead><tbody>' +
        rows.map(function(w){
          return '<tr><td>'+SEC_LABEL[w.sec]+'</td><td>'+esc(w.label)+'</td><td class="num">' +
                 (w.blank ? '<span class="blank">空</span>' : esc(w.your+1)) + '</td><td class="num">'+esc(w.correct+1)+'</td><td>' +
                 (w.blank ? '<span class="pill off">空题</span>' : '<span class="pill ng">错选</span>') + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    }
    $('detailMeta').innerHTML = meta;
    $('wrongList').innerHTML = '<div class="chips" id="secChips">'+chips+'</div>' + headHtml + listHtml;
    Array.prototype.forEach.call($('wrongList').querySelectorAll('.chip'), function(b){
      b.onclick = function(){
        detailSec = b.getAttribute('data-sec');
        renderDetail(findRec(selectedKey));
      };
    });
    replayAnim($('wrongList'));
  }

  // ---------- 趋势图 ----------
  function renderTrend(){
    var counted = records.filter(function(r){ return r.complete; }).slice(0,12).reverse();
    if(!counted.length){ $('trend').innerHTML = '<div class="hint">暂无完整做完的记录。</div>'; return; }
    var W = 720, H = 190, padL = 34, padR = 14, padT = 18, padB = 30;
    var maxV = 180, plotH = H - padT - padB, plotW = W - padL - padR;
    var n = counted.length, bw = Math.min(46, plotW/n*0.56), step = plotW/n;
    var y = function(v){ return padT + plotH*(1 - Math.min(v, maxV)/maxV); };
    var svg = '<svg viewBox="0 0 '+W+' '+H+'" class="bars" preserveAspectRatio="xMidYMid meet">';
    [0, 60, 90, 120, 180].forEach(function(t){
      var yy = y(t);
      svg += '<line x1="'+padL+'" y1="'+yy+'" x2="'+(W-padR)+'" y2="'+yy+'" class="'+(t===90?'grid goal':'grid')+'"/>';
      svg += '<text x="'+(padL-6)+'" y="'+(yy+4)+'" text-anchor="end" class="axis">'+t+'</text>';
    });
    svg += '<text x="'+(padL+4)+'" y="'+(y(90)-5)+'" text-anchor="start" class="axis goal-t">合格线 90</text>';
    counted.forEach(function(r, i){
      var v = totalOf(r);
      var x = padL + step*i + (step-bw)/2, yy = y(v), hh = Math.max(1, y(0)-yy);
      svg += '<rect x="'+x.toFixed(1)+'" y="'+yy.toFixed(1)+'" width="'+bw.toFixed(1)+'" height="'+hh.toFixed(1)+'" rx="5" class="'+(v>=90?'bar okb':'bar')+'"><title>'+
             esc(labelOf(r.code)+' '+fmtShort(r.ts)+' · '+v+' 分')+'</title></rect>';
      if(n <= 8 || i % Math.ceil(n/8) === 0)
        svg += '<text x="'+(x+bw/2).toFixed(1)+'" y="'+(yy-4).toFixed(1)+'" text-anchor="middle" class="barv">'+v+'</text>';
      if(n <= 12)
        svg += '<text x="'+(x+bw/2).toFixed(1)+'" y="'+(H-10)+'" text-anchor="middle" class="axis">'+esc(fmtShort(r.ts))+'</text>';
    });
    svg += '</svg>';
    $('trend').innerHTML = svg + '<div class="hint">只统计完整做完的记录（最多显示最近 12 次）；柱高为估算总分 / 180，绿色柱表示达到 90 分合格线。</div>';
  }

  // ---------- 记录表（最多显示 5 行，多的滚轮；每行带删除按钮） ----------
  function renderTable(){
    if(!records.length){ $('recPanel').style.display = 'none'; return; }
    $('recPanel').style.display = '';
    function cell(secs, s){
      var x = secs[s] || {};
      return '<td class="num">'+(x.est==null?'—':x.est)+' <span class="sub">'+(x.right==null?'':x.right+'/'+x.total)+'</span></td>';
    }
    var html = '<div class="tblwrap"><table class="tbl" id="recTable"><thead><tr><th>时间</th><th>试卷</th><th class="num">总分</th><th class="num">言語知識</th><th class="num">読解</th><th class="num">聴解</th><th>状态</th><th class="num">操作</th></tr></thead><tbody>';
    records.forEach(function(r){
      var secs = r.result.sections || {};
      var k = r.code + '|' + r.ts;
      html += '<tr class="rec'+(k===selectedKey?' sel':'')+'" data-key="'+esc(k)+'">' +
        '<td>'+esc(fmtTs(r.ts))+'</td><td>'+esc(labelOf(r.code))+'</td><td class="num"><b>'+esc(totalOf(r))+'</b></td>' +
        cell(secs,'vocab') + cell(secs,'reading') + cell(secs,'listening') +
        '<td>'+(r.draft?'<span class="pill warn">暂存</span>':(r.complete?'<span class="pill ok">完整</span>':'<span class="pill off">未完整</span>')) +
        (r.items?'':' <span class="pill off" title="旧记录没有题目明细">无明细</span>') + '</td>' +
        '<td class="num">' +
          (r.complete ? '' : '<button class="cont" data-key="'+esc(k)+'" title="把这条件作答恢复到考卷页继续做">继续</button>') +
          '<button class="del" data-key="'+esc(k)+'" title="'+(r.from==='dir'?'从 quiz/history 删除这份存档':'移除这条拖入的记录')+'">删除</button></td></tr>';
    });
    html += '</tbody></table></div><div class="hint">共 '+records.length+' 条记录（含未完整 / 暂存）· 最多显示 5 条，其余滚轮查看 · 点击一行切换上方扇形图与错题索引 · 「继续」会把这条件作答和剩余时间恢复到考卷页接着做 · 「删除」会删掉 quiz/history 里对应的 JSON 文件 · 按时间倒序。</div>';
    $('recList').innerHTML = html;
    Array.prototype.forEach.call($('recList').querySelectorAll('tr.rec'), function(tr){
      tr.onclick = function(){
        selectedKey = tr.getAttribute('data-key');
        detailSec = 'all';
        renderTable();
        renderSelected();
      };
    });
    Array.prototype.forEach.call($('recList').querySelectorAll('.del'), function(btn){
      btn.onclick = function(ev){
        ev.stopPropagation();
        deleteRec(btn.getAttribute('data-key'));
      };
    });
    Array.prototype.forEach.call($('recList').querySelectorAll('.cont'), function(btn){
      btn.onclick = function(ev){
        ev.stopPropagation();
        continueRec(btn.getAttribute('data-key'));
      };
    });
  }

  // 继续做卷：把该条记录的作答和剩余时间写进浏览器草稿，再跳到对应考卷页
  function continueRec(key){
    var rec = findRec(key);
    if(!rec) return;
    var st = {answers: rec.answers || {}, started: true, useMinutes: {}};
    if(rec.timer){
      var t = {};
      [1,2].forEach(function(k){
        var c = rec.timer[k] || rec.timer[String(k)];
        if(c && typeof c.left === 'number') t[k] = {left: Math.max(0, Math.floor(c.left)), running:false};
      });
      if(t[1] || t[2]) st.clock = t;
    }
    try{ localStorage.setItem('runjp.n2.' + rec.code + '.v1', JSON.stringify(st)); }catch(e){
      alert('无法写入浏览器草稿：' + (e && e.message ? e.message : e));
      return;
    }
    location.href = '../' + rec.code + '/index.html?resume=' + rec.ts;
  }

  // 前往试卷：打开这条记录的卷子；已交卷（含未完整）的记录直接带上对错回看，暂存记录恢复剩余时间继续做
  function openPaper(rec){
    if(!rec) return;
    var st = {answers: rec.answers || {}, started: true, useMinutes: {}};
    if(rec.draft){
      if(rec.timer){
        var t = {};
        [1,2].forEach(function(k){
          var c = rec.timer[k] || rec.timer[String(k)];
          if(c && typeof c.left === 'number') t[k] = {left: Math.max(0, Math.floor(c.left)), running:false};
        });
        if(t[1] || t[2]) st.clock = t;
      }
    }else if(rec.ts){
      st.review = {answers: rec.answers || {}, ts: rec.ts};
    }
    try{ localStorage.setItem('runjp.n2.' + rec.code + '.v1', JSON.stringify(st)); }catch(e){
      alert('无法写入浏览器草稿：' + (e && e.message ? e.message : e));
      return;
    }
    location.href = '../' + rec.code + '/index.html?view=' + rec.ts + (rec.draft ? '' : '&wrong=1');
  }
  $('goPaper').onclick = function(){ openPaper(findRec(selectedKey)); };

  // 删除一条记录：文件夹里的删对应 JSON 文件（需要写入权限），拖入的只从当前页面移除
  async function deleteRec(key){
    var rec = findRec(key);
    if(!rec) return;
    var label = labelOf(rec.code) + ' · ' + fmtTs(rec.ts);
    if(rec.from === 'dir'){
      if(!confirm('删除这条记录？\n\n' + label + '\n将删除 quiz/history 里的文件：' + (rec.file || '') + '\n删除后不可恢复。')) return;
      try{
        if(!dirHandle) throw new Error('文件夹未打开');
        var perm = 'granted';
        if(dirHandle.queryPermission) perm = await dirHandle.queryPermission({mode:'readwrite'});
        if(perm !== 'granted' && dirHandle.requestPermission) perm = await dirHandle.requestPermission({mode:'readwrite'});
        if(perm !== 'granted') throw new Error('未获得文件夹写入权限');
        await dirHandle.removeEntry(rec.file);
        dirRecs = dirRecs.filter(function(r){ return !(r.code===rec.code && r.ts===rec.ts && r.file===rec.file); });
        srcInfo.dir = ' · ' + dirRecs.length + ' 份 JSON';
        refreshAll();
      }catch(e){
        alert('删除失败：' + (e && e.message ? e.message : e) + '\n请再点一次「打开文件夹」并允许修改文件，或手动到 quiz/history 里删除该 JSON。');
      }
    }else{
      if(!confirm('移除这条拖入的记录？\n\n' + label + '\n（只从当前页面移除，不影响磁盘文件）')) return;
      fileRecs = fileRecs.filter(function(r){ return !(r.code===rec.code && r.ts===rec.ts && r.file===rec.file); });
      srcInfo.files = fileRecs.length;
      refreshAll();
    }
  }

  // ---------- 高频错题汇总 ----------
  function renderAgg(){
    var counted = records.filter(function(r){ return r.complete && r.items; });
    var map = {};
    counted.forEach(function(r){
      r.items.forEach(function(it){
        var id = it[0], correct = it[1], label = it[2] || id;
        var ans = r.answers[id];
        var isBlank = (ans === undefined || ans === null);
        var key = r.code + '|' + id;
        var o = map[key] || (map[key] = {code:r.code, id:id, label:label, seen:0, wrong:0, blank:0, lastTs:0});
        o.seen++;
        if(isBlank || ans !== correct){
          o.wrong++;
          if(isBlank) o.blank++;
          if(r.ts > o.lastTs) o.lastTs = r.ts;
        }
        o.label = label;
      });
    });
    var list = Object.keys(map).map(function(k){ return map[k]; }).filter(function(x){ return x.wrong > 0; });
    list.sort(function(a,b){ return b.wrong - a.wrong || b.lastTs - a.lastTs || a.label.localeCompare(b.label); });
    if(!list.length){
      $('aggWrong').innerHTML = '<div class="hint">' + (counted.length ? ('已统计 '+counted.length+' 次完整记录，暂时没有错题。') : '还没有带题目明细的完整记录；做完一套并完整交卷后这里会自动汇总。') + '</div>';
      return;
    }
    var html = '<div class="tblwrap"><table class="tbl"><thead><tr><th class="num">错次</th><th>题号 / 题型</th><th>试卷</th><th>最近做错</th></tr></thead><tbody>' +
      list.slice(0,120).map(function(x){
        return '<tr><td class="num"><b class="cnt">'+x.wrong+'</b> / '+x.seen+'</td><td>'+esc(x.label)+'</td><td>'+esc(labelOf(x.code))+'</td><td>'+esc(fmtShort(x.lastTs))+'</td></tr>';
      }).join('') + '</tbody></table></div>' +
      '<div class="hint">统计范围：'+counted.length+' 次完整做完且有题目明细的记录；「错次 / 见到」= 做错次数 / 这套卷里出现的次数。最多列前 120 条，按错次降序。</div>';
    $('aggWrong').innerHTML = html;
  }

  // ---------- 题型正确率（薄弱项）：全部完整记录按题型累计 ----------
  function renderTypeStats(){
    var box = $('typeStats');
    if(!box) return;
    var recs = records.filter(function(r){ return r.complete && r.items; });
    if(!recs.length){
      box.innerHTML = '<div class="hint">还没有「完整做完」且带题目明细的记录。完整交卷后这里会按题型（例如「問題1 · 読み方」）统计正确率，正确率最低的就是薄弱项。</div>';
      return;
    }
    var map = {};
    recs.forEach(function(r){
      r.items.forEach(function(it){
        var id = it[0], correct = it[1], label = it[2] || id;
        var sec = String(id).split('-')[0];
        var head = headOf(label) || label;
        var key = sec + '|' + head;
        var st = map[key] || (map[key] = {sec:sec, head:head, seen:0, right:0});
        st.seen++;
        if(r.answers[id] === correct) st.right++;
      });
    });
    var list = Object.keys(map).map(function(k){ return map[k]; });
    list.forEach(function(st){ st.acc = st.seen ? st.right / st.seen : 0; });
    list.sort(function(a,b){ return a.acc - b.acc || b.seen - a.seen; });
    var weak = list.slice(0,3).filter(function(st){ return st.acc < 1; });
    var top = weak.length ? '<div class="tst-top"><span class="chips-k" style="font-size:11px;color:var(--muted)">最薄弱</span>' +
      weak.map(function(st){ return '<span class="pill warn">'+esc(st.head)+' '+Math.round(st.acc*100)+'%</span>'; }).join('') + '</div>' : '';
    function secColor(sec){ return sec==='vocab' ? 'var(--c-vocab)' : (sec==='reading' ? 'var(--c-reading)' : 'var(--c-listening)'); }
    var rows = list.map(function(st){
      var pct = Math.round(st.acc*100);
      var barCol = st.acc < 0.6 ? 'var(--red)' : secColor(st.sec);
      return '<div class="tst-row">' +
        '<span class="tst-name" title="'+esc(st.head)+'">'+esc(st.head)+'</span>' +
        '<span class="tst-sec">'+esc(SEC_LABEL[st.sec]||st.sec)+'</span>' +
        '<span class="tst-bar"><i style="width:'+pct+'%;background:'+barCol+'"></i></span>' +
        '<span class="tst-num"><b>'+pct+'%</b> '+st.right+'/'+st.seen+'</span></div>';
    }).join('');
    box.innerHTML = top + '<div class="tstats">' + rows + '</div>' +
      '<div class="hint">统计范围：'+recs.length+' 次完整做完的记录；正确率 = 答对 / 出现次数（同题型跨卷累计）。正确率低于 60% 标红并排在前面 = 最该补的题型。</div>';
  }

  function replayAnim(el){
    if(!el) return;
    try{ if(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return; }catch(e){}
    el.classList.remove('swap'); void el.offsetWidth; el.classList.add('swap');
  }

  function renderSelected(){
    var rec = findRec(selectedKey);
    if(!rec) return;
    renderScoreDonut(rec);
    renderWrongDonut(rec);
    renderDetail(rec);
    replayAnim($('pieWrong'));
  }

  function srcText(){
    var parts = [];
    parts.push(dirHandle ? ('文件夹「'+dirHandle.name+'」'+(srcInfo.dir || ' · 未读取')) : '未打开文件夹');
    if(srcInfo.files) parts.push('拖入 '+srcInfo.files+' 份');
    return parts.join(' ｜ ') + ' → 合并后 '+records.length+' 条';
  }

  function refreshAll(){
    mergeAll();
    $('srcstat').textContent = srcText();
    var has = records.length > 0;
    $('empty').style.display = has ? 'none' : '';
    $('dash').style.display = has ? '' : 'none';
    if(!has){ selectedKey = null; return; }
    if(!selectedKey || !findRec(selectedKey)){
      var c = records.filter(function(r){ return r.complete; });
      var pick = c[0] || records[0];
      selectedKey = pick.code + '|' + pick.ts;
    }
    renderStats();
    renderTrend();
    renderTable();
    renderSelected();
    renderAgg();
    renderTypeStats();
  }

  // ---------- 交互 ----------
  // 「打开文件夹」：只读打开 quiz/history（锁死：文件夹名必须是 history 且含 index.html）。
  // Chrome / Edge 用 showDirectoryPicker(mode:'read')，默认定位到上次的文件夹（startIn + id 记忆）；
  // 不支持的浏览器退化为 webkitdirectory 选文件（同样会过滤只读的 .json）。
  function isHistoryDir(h){
    if(!h || h.name !== 'history' || !h.getFileHandle) return Promise.resolve(false);
    return h.getFileHandle('index.html').then(function(){ return true; }).catch(function(){ return false; });
  }
  // 找已记住的 quiz/history 句柄：当前 > 历史页只读句柄 historyDir > 考卷页授权过的写句柄 historyWriteDir
  async function findSavedDirHandle(){
    if(dirHandle) return dirHandle;
    var h = await fsGetHandle();
    if(h) return h;
    try{
      return await new Promise(function(resolve){
        try{
          var req = indexedDB.open(FS_DB, 1);
          req.onupgradeneeded = function(){ if(!req.result.objectStoreNames.contains(FS_STORE)) req.result.createObjectStore(FS_STORE); };
          req.onsuccess = function(){
            var db = req.result;
            if(!db.objectStoreNames.contains(FS_STORE)){ resolve(null); return; }
            try{
              var g = db.transaction(FS_STORE,'readonly').objectStore(FS_STORE).get('historyWriteDir');
              g.onsuccess = function(){ resolve(g.result || null); };
              g.onerror = function(){ resolve(null); };
            }catch(e){ resolve(null); }
          };
          req.onerror = function(){ resolve(null); };
        }catch(e){ resolve(null); }
      });
    }catch(e){ return null; }
  }

  $('openBtn').onclick = async function(){
    var btn = this, oldText = btn.textContent;
    function busy(t){ btn.disabled = !!t; btn.textContent = t ? '读取中…' : oldText; }
    // 1) 先同步在新标签页打开 quiz/history 文件夹（浏览器显示目录列表，能看到里面所有 JSON）
    var folderUrl = null;
    try{ if(location.protocol === 'file:') folderUrl = new URL('./', location.href).href; }catch(e){}
    if(folderUrl){
      try{ window.open(folderUrl, '_blank'); }catch(e){}
    }
    // 2) 刷新记录：复用已记住的句柄直接读取；没有句柄/句柄失效时才弹一次选择器
    try{
      busy(true);
      var h = await findSavedDirHandle();
      if(h){
        dirHandle = h;
        var res = await openSavedDir(h);
        if(res === 'ok'){
          fsSetHandle(h);   // 同步只读句柄，供下次使用（失败不影响本次读取）
          refreshAll();
          return;
        }
        if(res === 'denied'){
          alert('没有拿到 quiz/history 的读取权限。\n浏览器弹出「允许查看文件」提示时请点「允许」，然后再点一次「打开文件夹」。');
          return;
        }
        dirHandle = null;   // 句柄失效（文件夹被移动/删除）→ 走选择器
      }
      if(!window.showDirectoryPicker){ busy(false); $('dirInput').click(); return; }
      var picked;
      try{
        // 首次没有句柄：按本页所在位置推断「桌面 / 下载 / 文稿」作为起始目录（浏览器不允许首次直接指定任意路径）
        var o1 = {id:'runjp-history', mode:'read'};
        var lp = '';
        try{ lp = decodeURIComponent(location.pathname || ''); }catch(e){ lp = location.pathname || ''; }
        if(/(^|[\\/])Downloads([\\/]|$)/i.test(lp)) o1.startIn = 'downloads';
        else if(/(^|[\\/])Desktop([\\/]|$)/i.test(lp)) o1.startIn = 'desktop';
        else if(/(^|[\\/])Documents([\\/]|$)/i.test(lp)) o1.startIn = 'documents';
        picked = await window.showDirectoryPicker(o1);
      }catch(err){
        if(err && err.name === 'AbortError') throw err;
        picked = await window.showDirectoryPicker({mode:'read'});
      }
      var res2 = await openSavedDir(picked);
      if(res2 === 'invalid'){
        alert('请选择 quiz/history 文件夹（当前选的是「' + (picked && picked.name || '?') + '」）。');
        return;
      }
      if(res2 === 'denied'){
        alert('已选择文件夹，但没有拿到读取权限。请再点一次「打开文件夹」并允许访问。');
        return;
      }
      dirHandle = picked;
      fsSetHandle(picked);
      refreshAll();
    }catch(err){
      if(err && err.name === 'AbortError') return;
      alert('打开文件夹失败：'+(err && err.message ? err.message : err));
    }finally{
      busy(false);
    }
  };

  $('dirInput').onchange = function(){
    var fs = Array.prototype.slice.call(this.files || []).filter(function(f){ return /\.json$/i.test(f.name); });
    this.value = '';
    if(fs.length) importFiles(fs);
    else alert('这个文件夹里没有 JSON 文件。');
  };

  $('reloadBtn').onclick = function(){
    loadBoundDir(true).then(function(){ refreshAll(); });
  };

  async function importFiles(fs){
    var ok = 0, fail = 0;
    for(var i=0;i<fs.length;i++){
      try{
        var txt = await fs[i].text();
        var obj = JSON.parse(txt);
        var rec = parseRecord(obj, '拖入');
        if(rec){ rec.file = fs[i].name; rec.from = 'drag'; fileRecs.push(rec); ok++; } else fail++;
      }catch(e){ fail++; }
    }
    var seen = {};
    fileRecs = fileRecs.filter(function(r){ var k = r.code+'|'+r.ts; if(seen[k]) return false; seen[k] = 1; return true; });
    srcInfo.files = fileRecs.length;
    refreshAll();
    if(fail) alert('导入了 '+ok+' 份 JSON，另有 '+fail+' 个文件无法识别（需要模拟考页导出的结果 JSON）。');
  }

  document.addEventListener('dragover', function(e){ e.preventDefault(); });
  document.addEventListener('drop', function(e){
    e.preventDefault();
    var fs = (e.dataTransfer && e.dataTransfer.files) ? Array.prototype.slice.call(e.dataTransfer.files) : [];
    fs = fs.filter(function(f){ return /\.json$/i.test(f.name); });
    if(fs.length) importFiles(fs);
  });

  // ---------- 启动 ----------
  (function init(){
    refreshAll();
    (async function(){
      try{
        var h = await findSavedDirHandle();
        if(!h) return;
        dirHandle = h;
        await loadBoundDir(false);
        refreshAll();
      }catch(e){}
    })();
  })();
})();
</script>
</body>
</html>
'''


if __name__ == "__main__":
    main()
