#!/usr/bin/env python3
"""렌트드림 Journal 빌드 스크립트

_journal/queue.json 순서대로 글을 공개한다.
  python3 _tools/journal.py build     공개된 글만 다시 만든다
  python3 _tools/journal.py publish   다음 글 1편을 오늘 날짜로 공개하고 다시 만든다
  python3 _tools/journal.py indexnow [all]   오늘 공개한 글(또는 사이트맵 전체) 주소를 IndexNow로 네이버·빙 등에 알린다

글 원고는 _journal/posts/<slug>.txt (밑줄로 시작하는 폴더라 사이트에는 올라가지 않음)
"""
import datetime
import html
import json
import os
import re
import sys
import urllib.request
from email.utils import format_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "_journal")
OUT = os.path.join(ROOT, "journal")
SITE = "https://rentdream.kr"
KST = datetime.timezone(datetime.timedelta(hours=9))
# 키워드 전용 페이지. 원고 머리의 pages: 줄로 글과 연결하고, 빌드 때 페이지 하단 관련 글을 갱신한다
KW_PAGES = ["/supercar/", "/import-car/", "/lamborghini/", "/ferrari/", "/porsche/", "/bentley/", "/range-rover/", "/g63/"]
KW_BASE = "2026-12-28"  # 키워드 페이지 본문을 마지막으로 고친 날
INDEXNOW_KEY = "3842f6a6c15f60deb6018b233eac45ee"
INDEXNOW_ENDPOINTS = ["https://searchadvisor.naver.com/indexnow", "https://api.indexnow.org/indexnow"]


def today():
    return datetime.datetime.now(KST).date().isoformat()


def load_queue():
    with open(os.path.join(SRC, "queue.json"), encoding="utf-8") as f:
        return json.load(f)


def save_queue(q):
    with open(os.path.join(SRC, "queue.json"), "w", encoding="utf-8") as f:
        json.dump(q, f, ensure_ascii=False, indent=2)
        f.write("\n")


def parse_post(slug):
    with open(os.path.join(SRC, "posts", slug + ".txt"), encoding="utf-8") as f:
        raw = f.read()
    head, body = raw.split("\n---\n", 1)
    meta = {}
    for line in head.strip().splitlines():
        k, v = line.split(":", 1)
        meta[k.strip()] = v.strip()
    meta["slug"] = slug
    meta["body"] = body.strip()
    return meta


def inline(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"\[\[(.+?)\|(.+?)\]\]", r'<a href="\2">\1</a>', t)
    return t


def render_body(body):
    """간단한 원고 문법
    ## 소제목 / 문단 / - 목록 / ![img/x.jpg|설명] / Q: 질문 + A: 답변 / [[글자|링크]]"""
    out, faq, lst = [], [], []
    num = 0

    def flush():
        if lst:
            out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in lst) + "</ul>")
            lst.clear()

    blocks = [b.strip() for b in re.split(r"\n\s*\n", body) if b.strip()]
    for b in blocks:
        lines = b.splitlines()
        if all(l.startswith("- ") for l in lines):
            lst.extend(l[2:] for l in lines)
            continue
        flush()
        if b.startswith("## "):
            num += 1
            out.append(f'<h2><span>{num:02d}</span>{inline(b[3:])}</h2>')
        elif b.startswith("### "):
            out.append(f"<h3>{inline(b[4:])}</h3>")
        elif b.startswith("!["):
            src, alt = b[2:-1].split("|", 1)
            out.append(f'<figure><img src="/{src}" alt="{html.escape(alt)}" width="960" height="527" loading="lazy"><figcaption>{html.escape(alt)}</figcaption></figure>')
        elif b.startswith("Q: "):
            q = lines[0][3:]
            a = " ".join(l[3:] if l.startswith("A: ") else l for l in lines[1:])
            faq.append((q, a))
        else:
            out.append(f"<p>{inline(' '.join(lines))}</p>")
    flush()
    if faq:
        out.append('<h2 class="fq"><span>FAQ</span>자주 묻는 질문</h2><div class="faq">')
        for q, a in faq:
            out.append(f"<details><summary>{inline(q)}</summary><p>{inline(a)}</p></details>")
        out.append("</div>")
    return "\n".join(out), faq


def tpl(name):
    with open(os.path.join(SRC, "templates", name), encoding="utf-8") as f:
        return f.read()


def fmt_date(d):
    return d.replace("-", ".")


def build(queue):
    published = [p for p in queue if p.get("date")]
    posts = [dict(parse_post(p["slug"]), date=p["date"]) for p in published]
    shell = tpl("shell.html")
    os.makedirs(OUT, exist_ok=True)

    # 공개 글이 아닌 폴더는 지운다
    keep = {p["slug"] for p in posts}
    for d in os.listdir(OUT):
        full = os.path.join(OUT, d)
        if os.path.isdir(full) and d not in keep:
            for fn in os.listdir(full):
                os.remove(os.path.join(full, fn))
            os.rmdir(full)

    for i, p in enumerate(posts):
        body, faq = render_body(p["body"])
        url = f"{SITE}/journal/{p['slug']}/"
        cover = p.get("cover", "")
        ld = [{
            "@context": "https://schema.org", "@type": "Article",
            "headline": p["title"], "description": p["description"],
            "datePublished": p["date"], "dateModified": p["date"],
            "author": {"@type": "Organization", "name": "렌트드림"},
            "publisher": {"@type": "Organization", "name": "렌트드림", "logo": {"@type": "ImageObject", "url": f"{SITE}/favicon-512.png"}},
            "mainEntityOfPage": url,
            **({"image": f"{SITE}/{cover}"} if cover else {}),
        }]
        if faq:
            ld.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"\[\[(.+?)\|.+?\]\]", r"\1", a)}} for q, a in faq]})
        others = [o for o in posts if o["slug"] != p["slug"]][-3:]
        rel = "".join(
            f'<a href="/journal/{o["slug"]}/"><small>{html.escape(o["cat"])}</small><b>{html.escape(o["h1"].replace("|", " "))}</b></a>' for o in others)
        cover_html = (f'<div class="cover"><img src="/{cover}" alt="{html.escape(p.get("cover_alt", ""))}" width="960" height="527"></div>'
                      if cover else "")
        art = tpl("post.html")
        art = (art.replace("{{CAT}}", html.escape(p["cat"]))
               .replace("{{H1}}", "<br>".join(html.escape(x.strip()) for x in p["h1"].split("|")))
               .replace("{{DATE}}", fmt_date(p["date"]))
               .replace("{{ISO}}", p["date"])
               .replace("{{READ}}", str(max(2, round(len(re.sub(r'\s', '', p['body'])) / 500))))
               .replace("{{COVER}}", cover_html)
               .replace("{{BODY}}", body)
               .replace("{{REL}}", f'<nav class="rel" aria-label="다른 글"><span>More Journal</span>{rel}</nav>' if rel else ""))
        page = (shell.replace("{{TITLE}}", html.escape(p["title"]))
                .replace("{{DESC}}", html.escape(p["description"]))
                .replace("{{URL}}", url)
                .replace("{{OGIMG}}", f"{SITE}/{cover}" if cover else f"{SITE}/og-image.jpg")
                .replace("{{OGTYPE}}", "article")
                .replace("{{LD}}", "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld))
                .replace("{{MAIN}}", art))
        d = os.path.join(OUT, p["slug"])
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
            f.write(page)

    # 목록 페이지
    cards = "".join(
        f'<a class="card" href="/journal/{p["slug"]}/">'
        + (f'<img src="/{p["cover"]}" alt="{html.escape(p.get("cover_alt") or p["h1"].replace("|"," ").strip())}" width="960" height="527" loading="lazy">' if p.get("cover") else f'<div class="ph"><span>{html.escape(p["cat"])}</span></div>')
        + f'<small>{html.escape(p["cat"])} · {fmt_date(p["date"])}</small><b>{html.escape(p["h1"].replace("|", " "))}</b><p>{html.escape(p["description"])}</p></a>'
        for p in reversed(posts))
    lst = tpl("list.html").replace("{{CARDS}}", cards)
    page = (shell.replace("{{TITLE}}", "Journal | 렌트드림 수입차·슈퍼카 렌트 가이드")
            .replace("{{DESC}}", "수입차·슈퍼카 렌트를 준비할 때 알아두면 좋은 차량별 안내와 이용 가이드. 렌트드림 Journal.")
            .replace("{{URL}}", f"{SITE}/journal/")
            .replace("{{OGIMG}}", f"{SITE}/og-image.jpg")
            .replace("{{OGTYPE}}", "website")
            .replace("{{LD}}", "")
            .replace("{{MAIN}}", lst))
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)

    # 사이트맵
    last = posts[-1]["date"] if posts else today()
    kw_mod = update_keyword_pages(posts)
    urls = [(f"{SITE}/", None, "1.0")] + [(f"{SITE}{pg}", kw_mod[pg], "0.9") for pg in KW_PAGES] + [(f"{SITE}/journal/", last, "0.6")]
    urls += [(f"{SITE}/journal/{p['slug']}/", p["date"], "0.8") for p in posts]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    old = open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8").read()
    home_mod = re.search(r"<loc>https://rentdream.kr/</loc>\s*<lastmod>([^<]+)</lastmod>", old)
    for loc, mod, pr in urls:
        mod = mod or (home_mod.group(1) if home_mod else today())
        sm.append(f"  <url>\n    <loc>{loc}</loc>\n    <lastmod>{mod}</lastmod>\n    <priority>{pr}</priority>\n  </url>")
    sm.append("</urlset>")
    with open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(sm) + "\n")
    write_rss(posts)
    update_home(posts)
    return posts


def write_rss(posts):
    """journal/rss.xml: 최신 글 20편, 본문 전체 포함 (네이버 서치어드바이저 RSS 제출용)"""
    esc = lambda s: html.escape(s, quote=False)
    items = []
    for p in list(reversed(posts))[:20]:
        url = f"{SITE}/journal/{p['slug']}/"
        d = datetime.datetime.fromisoformat(p["date"]).replace(hour=9, tzinfo=KST)
        body, _ = render_body(p["body"])
        body = body.replace('src="/', f'src="{SITE}/').replace('href="/', f'href="{SITE}/')
        cover = f'<p><img src="{SITE}/{p["cover"]}" alt="{html.escape(p.get("cover_alt", ""))}"></p>' if p.get("cover") else ""
        items.append(
            "  <item>\n"
            f"    <title>{esc(p['title'].replace(' | 렌트드림', ''))}</title>\n"
            f"    <link>{url}</link>\n"
            f"    <guid isPermaLink=\"true\">{url}</guid>\n"
            f"    <pubDate>{format_datetime(d)}</pubDate>\n"
            f"    <category>{esc(p['cat'])}</category>\n"
            f"    <description>{esc(p['description'])}</description>\n"
            f"    <content:encoded><![CDATA[{cover}{body}]]></content:encoded>\n"
            "  </item>")
    last = format_datetime(datetime.datetime.fromisoformat(posts[-1]["date"]).replace(hour=9, tzinfo=KST)) if posts else ""
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:atom="http://www.w3.org/2005/Atom">\n'
           '<channel>\n'
           '  <title>렌트드림 Journal</title>\n'
           f'  <link>{SITE}/journal/</link>\n'
           f'  <atom:link href="{SITE}/journal/rss.xml" rel="self" type="application/rss+xml"/>\n'
           '  <description>수입차·슈퍼카 렌트를 준비할 때 알아두면 좋은 차량별 안내와 이용 가이드</description>\n'
           '  <language>ko</language>\n'
           f'  <lastBuildDate>{last}</lastBuildDate>\n'
           + "\n".join(items) + "\n</channel>\n</rss>\n")
    with open(os.path.join(OUT, "rss.xml"), "w", encoding="utf-8") as f:
        f.write(xml)


def indexnow(urls):
    """IndexNow로 바뀐 주소를 알린다. 실패해도 발행에는 영향 없음"""
    if not urls:
        print("알릴 주소 없음")
        return
    data = json.dumps({"host": "rentdream.kr", "key": INDEXNOW_KEY,
                       "keyLocation": f"{SITE}/{INDEXNOW_KEY}.txt", "urlList": urls}).encode()
    for ep in INDEXNOW_ENDPOINTS:
        try:
            req = urllib.request.Request(ep, data=data, headers={"Content-Type": "application/json; charset=utf-8"})
            with urllib.request.urlopen(req, timeout=30) as r:
                print("IndexNow", ep, r.status, len(urls), "건")
        except Exception as e:
            print("IndexNow 실패", ep, e)


def update_keyword_pages(posts):
    """키워드 페이지 하단 '관련 글'을 pages: 로 연결된 공개 글로 갱신하고, 페이지별 lastmod를 돌려준다"""
    mods = {}
    for pg in KW_PAGES:
        tagged = [p for p in posts if pg in p.get("pages", "").split()]
        main = [p for p in tagged if p.get("pages", "").split()[0] == pg][:1]  # 그 페이지의 첫 총론 글
        rest = [p for p in reversed(tagged) if p not in main]  # 나머지는 최신순
        pick = (main + rest)[:4]
        mods[pg] = max([KW_BASE] + [p["date"] for p in pick])
        links = "".join(
            f'<a href="/journal/{p["slug"]}/"><span><small>{html.escape(p["cat"])}</small><b>{html.escape(p["h1"].replace("|", " "))}</b></span><i>›</i></a>'
            for p in pick)
        links += '<a href="/journal/"><span><small>Journal</small><b>렌트 가이드 전체 보기</b></span><i>›</i></a>'
        path = os.path.join(ROOT, pg.strip("/"), "index.html")
        with open(path, encoding="utf-8") as f:
            page = f.read()
        new = re.sub(r'(<nav class="rd" aria-label="관련 글">).*?(</nav>)', lambda m: m.group(1) + links + m.group(2), page, count=1, flags=re.S)
        if new != page:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new)
    return mods


def update_home(posts):
    """홈페이지(index.html)의 최신 저널 3편 칸을 갱신한다"""
    path = os.path.join(ROOT, "index.html")
    with open(path, encoding="utf-8") as f:
        page = f.read()
    a, b = "<!--JOURNAL:START-->", "<!--JOURNAL:END-->"
    if a not in page or b not in page:
        return
    cards = "".join(
        f'<a class="jc" href="/journal/{p["slug"]}/"><span class="ji">'
        + (f'<img src="/{p["cover"]}" alt="{html.escape(p.get("cover_alt") or p["h1"].replace("|"," ").strip())}" width="960" height="527" loading="lazy">' if p.get("cover") else "")
        + f'</span><span class="jt"><small>{html.escape(p["cat"])} · {fmt_date(p["date"])}</small><b>{" ".join("<span>" + html.escape(x.strip()) + "</span>" for x in p["h1"].split("|"))}</b></span></a>'
        for p in list(reversed(posts))[:3])
    new = page[:page.index(a) + len(a)] + cards + page[page.index(b):]
    if new != page:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    q = load_queue()
    if cmd == "publish":
        nxt = next((p for p in q if not p.get("date")), None)
        if not nxt:
            print("공개할 글이 없습니다")
            return
        if any(p.get("date") == today() for p in q):
            print("오늘 이미 공개함")
            return
        nxt["date"] = today()
        save_queue(q)
        print("공개:", nxt["slug"])
    if cmd == "indexnow":
        if len(sys.argv) > 2 and sys.argv[2] == "all":
            sm = open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8").read()
            urls = re.findall(r"<loc>([^<]+)</loc>", sm) + [f"{SITE}/journal/rss.xml"]
        else:
            urls = [f"{SITE}/journal/{p['slug']}/" for p in q if p.get("date") == today()]
            if urls:
                urls += [f"{SITE}/journal/", f"{SITE}/", f"{SITE}/journal/rss.xml"]
        indexnow(urls)
        return
    posts = build(q)
    print("공개된 글", len(posts), "편")


if __name__ == "__main__":
    main()
