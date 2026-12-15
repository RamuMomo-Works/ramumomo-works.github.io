"""
サイトを組み立てるプログラム（ふだんは編集しません）

js/site-data.js（内容）と js/i18n.js（固定文言）を読み込んで、
日本語のページ（サイト直下）と英語のページ（en フォルダ）を、
完成した HTML として _site フォルダに書き出します。

GitHub に site-data.js をアップロードすると、GitHub Actions がこれを自動で動かして公開します。
自分のパソコンで試すときは:  python build.py  →  _site/index.html を開く
"""

import html
import re
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"
BASE_URL = "https://ramumomo-works.github.io/"

LANGS = ["ja", "en"]
PAGES = ["home", "games", "tools", "assets", "about", "notes"]
FILES = {"home": "index.html", "games": "games.html", "tools": "tools.html", "assets": "assets.html",
         "about": "about.html", "notes": "notes.html"}
LANG_DIR = {"ja": "", "en": "en/"}
OG_LOCALE = {"ja": "ja_JP", "en": "en_US"}

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'none'; base-uri 'none'; form-action 'none'")


# ================================================================ site-data.js の読み込み

class JsDataError(Exception):
    pass


class JsReader:
    """site-data.js / i18n.js の中の { ... } を読み取る（JavaScript のうち、データの書き方だけ）"""

    def __init__(self, text, name):
        self.s, self.i, self.name = text, 0, name

    def error(self, msg):
        line = self.s.count("\n", 0, self.i) + 1
        raise JsDataError(f"{self.name} の {line} 行目あたり: {msg}")

    def skip(self):
        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if c in " \t\r\n﻿　":
                self.i += 1
            elif s.startswith("//", self.i):
                j = s.find("\n", self.i)
                self.i = len(s) if j < 0 else j
            elif s.startswith("/*", self.i):
                j = s.find("*/", self.i + 2)
                if j < 0:
                    self.error("「/*」で始まったメモが「*/」で閉じられていません。")
                self.i = j + 2
            else:
                break

    def peek(self):
        self.skip()
        return self.s[self.i] if self.i < len(self.s) else ""

    def value(self):
        c = self.peek()
        if c == "{":
            return self.obj()
        if c == "[":
            return self.arr()
        if c in "\"'":
            return self.string()
        m = re.compile(r"-?\d+(\.\d+)?").match(self.s, self.i)
        if m:
            self.i = m.end()
            return float(m.group()) if m.group(1) else int(m.group())
        for word, val in (("true", True), ("false", False), ("null", None)):
            if self.s.startswith(word, self.i):
                self.i += len(word)
                return val
        if not c:
            self.error("ファイルが途中で終わっています（「}」や「]」の閉じ忘れ？）。")
        self.error(f"「{c}」が読めません（引用符「\"」の抜けや、カンマの抜けがないか確認してください）。")

    def string(self):
        q = self.s[self.i]
        self.i += 1
        out = []
        while True:
            if self.i >= len(self.s):
                self.error("文字の引用符「\"」が閉じられていません。")
            c = self.s[self.i]
            if c == q:
                self.i += 1
                return "".join(out)
            if c == "\n":
                self.error("文字の引用符「\"」が閉じられていません（行の途中で終わっています）。")
            if c == "\\":
                n = self.s[self.i + 1: self.i + 2]
                self.i += 2
                if n == "u":
                    out.append(chr(int(self.s[self.i:self.i + 4], 16)))
                    self.i += 4
                else:
                    out.append({"n": "\n", "t": "\t", "r": ""}.get(n, n))
                continue
            out.append(c)
            self.i += 1

    def key(self):
        c = self.peek()
        if c in "\"'":
            return self.string()
        m = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*").match(self.s, self.i)
        if not m:
            self.error("項目の名前が読めません（カンマの付けすぎや、「{」「}」のずれがないか確認してください）。")
        self.i = m.end()
        return m.group()

    def obj(self):
        self.i += 1
        out = {}
        while True:
            if self.peek() == "}":
                self.i += 1
                return out
            k = self.key()
            if self.peek() != ":":
                self.error(f"「{k}」のあとに「:」がありません。")
            self.i += 1
            out[k] = self.value()
            c = self.peek()
            if c == ",":
                self.i += 1
            elif c != "}":
                self.error("カンマ「,」が抜けているようです。")

    def arr(self):
        self.i += 1
        out = []
        while True:
            if self.peek() == "]":
                self.i += 1
                return out
            out.append(self.value())
            c = self.peek()
            if c == ",":
                self.i += 1
            elif c != "]":
                self.error("カンマ「,」が抜けているようです。")


def read_js_data(path, var):
    text = path.read_text(encoding="utf-8")
    m = re.search(r"window\.%s\s*=\s*" % var, text)
    if not m:
        raise JsDataError(f"{path.name} に「window.{var} =」が見つかりません。")
    r = JsReader(text, path.name)
    r.i = m.end()
    if r.peek() != "{":
        r.error("「=」のあとは「{」で始めてください。")
    return r.value()


# ================================================================ 小さな道具

def esc(s):
    return html.escape(str(s), quote=True)


class Page:
    def __init__(self, D, U, lang, key):
        self.D, self.U, self.lang, self.key = D, U, lang, key
        self.up = "../" if LANG_DIR[lang] else ""   # サイト直下へ戻る道のり

    def tr(self, v):
        if v is None:
            return ""
        if isinstance(v, str):
            return v
        if isinstance(v, dict):
            if isinstance(v.get(self.lang), str) and v.get(self.lang) != "":
                return v[self.lang]
            if isinstance(v.get("ja"), str):
                return v["ja"]
        return ""

    def tr_list(self, v):
        if isinstance(v, list):
            return v
        if isinstance(v, dict):
            if isinstance(v.get(self.lang), list) and v[self.lang]:
                return v[self.lang]
            if isinstance(v.get("ja"), list):
                return v["ja"]
        return []

    def t(self, v):
        return esc(self.tr(v))

    # リンクとして使ってよいものだけを通す（https:// と、サイト内のページ）
    @staticmethod
    def safe_url(u):
        if not isinstance(u, str):
            return None
        u = u.strip()
        if not u:
            return None
        if re.fullmatch(r"https://[^\s\"'<>]+", u, re.I):
            return u
        if re.fullmatch(r"(\./)?[A-Za-z0-9_\-]+\.html?(#[A-Za-z0-9_\-]+)?", u):
            return u
        if re.fullmatch(r"#[A-Za-z0-9_\-]+", u):
            return u
        return None

    def safe_image(self, p):
        if not isinstance(p, str):
            return None
        p = p.strip()
        if re.fullmatch(r"images/[A-Za-z0-9_\-./]+", p) and ".." not in p:
            if not (ROOT / p).is_file():
                # 画像がまだ images フォルダに無いときは、頭文字の表示にする
                print(f"⚠ 画像「{p}」が見つからないので、頭文字を表示します。")
                return None
            return self.up + p
        return None

    @staticmethod
    def safe_id(s):
        return re.sub(r"[^A-Za-z0-9_\-]", "", "" if s is None else str(s))

    def fmt_date(self, s):
        m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", str(s or ""))
        if not m:
            return str(s or "")
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        if self.lang == "ja":
            return f"{y}年{mo}月{d}日"
        names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        return f"{names[mo - 1] if 1 <= mo <= 12 else mo} {d}, {y}"

    def time_el(self, s):
        ok = re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", str(s or ""))
        attr = f' datetime="{esc(s)}"' if ok else ""
        return f"<time{attr}>{esc(self.fmt_date(s))}</time>"

    # ------------------------------------------------ 部品
    def badge(self, status):
        st = self.U.get("status", {})
        if status not in st:
            return ""
        return f'<span class="badge badge-{esc(status)}">{self.t(st[status])}</span>'

    def thumb(self, it):
        src = self.safe_image(self.tr(it.get("image")))
        if src:
            return (f'<div class="thumb"><img src="{esc(src)}" alt="{self.t(it.get("imageAlt"))}" '
                    f'loading="lazy" decoding="async"></div>')
        initial = (self.tr(it.get("name")) or "?")[:1].upper()
        return f'<div class="thumb"><span class="thumb-initial" aria-hidden="true">{esc(initial)}</span></div>'

    def link_button(self, lnk, primary):
        lnk = lnk or {}
        label = self.t(lnk.get("label"))
        url = self.safe_url(lnk.get("url"))
        if not url:
            soon = self.t(self.U.get("soon"))
            soon = f"（{soon}）" if self.lang == "ja" else f"({soon})"
            return f'<span class="btn is-disabled" aria-disabled="true">{label}<small>{soon}</small></span>'
        cls = "btn btn-primary" if primary else "btn"
        ext = ' target="_blank" rel="noopener noreferrer"' if url.lower().startswith("https:") else ""
        return f'<a class="{cls}" href="{esc(url)}"{ext}>{label}</a>'

    def section(self, eyebrow, title, content):
        return (f'<section class="section"><div class="section-head">'
                f'<p class="eyebrow">{self.t(eyebrow)}</p><h2>{self.t(title)}</h2></div>{content}</section>')

    def page_head(self, key):
        p = self.U["pages"][key]
        return f'<div class="page-head"><h1>{esc(p["heading"])}</h1><p class="page-sub">{self.t(p.get("sub"))}</p></div>'

    def paragraphs(self, v):
        return "".join(f"<p>{esc(x)}</p>" for x in self.tr_list(v))

    # ------------------------------------------------ TOOLS / ASSETS
    def product(self, it):
        pid = self.safe_id(it.get("id"))
        feats = self.tr_list(it.get("features"))
        meta = ""
        if it.get("platforms"):
            tags = "".join(f"<li>{esc(p)}</li>" for p in it["platforms"])
            meta += f'<dt>{self.t(self.U.get("platforms"))}</dt><dd><ul class="tags">{tags}</ul></dd>'
        price = self.tr(it.get("price"))
        if price:
            meta += f'<dt>{self.t(self.U.get("price"))}</dt><dd>{esc(price)}</dd>'
        links = "".join(self.link_button(l, i == 0) for i, l in enumerate(it.get("links") or []))
        notice = self.tr(it.get("notice"))
        version = it.get("version")
        return "".join([
            f'<article class="product"{f" id={chr(34)}{pid}{chr(34)}" if pid else ""}>',
            self.thumb(it),
            '<div class="product-body"><div class="product-head">',
            f'<h2>{esc(it.get("name", ""))}</h2>', self.badge(it.get("status")),
            f'<span class="version">{esc(version)}</span>' if version else "",
            "</div>",
            f'<p class="tagline">{self.t(it.get("tagline"))}</p>',
            f'<p>{self.t(it.get("description"))}</p>',
            ('<ul class="features">' + "".join(f"<li>{esc(f)}</li>" for f in feats) + "</ul>") if feats else "",
            f'<dl class="meta">{meta}</dl>' if meta else "",
            f'<p class="notice">{esc(notice)}</p>' if notice else "",
            f'<div class="actions">{links}</div>' if links else "",
            "</div></article>",
        ])

    def card(self, it, kind):
        pid = self.safe_id(it.get("id"))
        href = FILES[{"asset": "assets", "game": "games"}.get(kind, "tools")] + (f"#{pid}" if pid else "")
        return "".join([
            '<article class="card">', self.thumb(it), '<div class="body"><div class="card-meta">',
            f'<span class="kind">{esc(self.U["kind"][kind])}</span>', self.badge(it.get("status")), "</div>",
            f'<h3>{self.t(it.get("name"))}</h3>',
            f'<p class="card-text">{self.t(it.get("tagline"))}</p>',
            f'<a class="more" href="{esc(href)}">{self.t(self.U.get("details"))}</a>',
            "</div></article>",
        ])

    # ------------------------------------------------ GAMES
    def picture(self, it, eager=False):
        """画像。動く画像（image）のほかに、止まった画像（still）があれば、
        「動きを減らす」設定の人には、止まったほうを見せる"""
        src = self.safe_image(self.tr(it.get("image")))
        if not src:
            return ""
        still = self.safe_image(self.tr(it.get("still"))) if it.get("still") else None
        source = f'<source srcset="{esc(still)}" media="(prefers-reduced-motion: reduce)">' if still else ""
        load = "" if eager else ' loading="lazy"'
        return (f'<picture>{source}<img src="{esc(src)}" alt="{self.t(it.get("alt"))}" '
                f'width="800" height="500"{load} decoding="async"></picture>')

    def game(self, it, first):
        ug = self.U["games"]
        pid = self.safe_id(it.get("id"))
        visual = self.picture(it.get("visual") or {}, eager=first)
        feats = "".join(f"<li>{esc(f)}</li>" for f in self.tr_list(it.get("features")))
        shots = ""
        for g in it.get("gallery") or []:
            pic = self.picture(g)
            if pic:
                shots += f'<figure>{pic}<figcaption>{self.t(g.get("caption"))}</figcaption></figure>'
        meta = ""
        if it.get("platforms"):
            tags = "".join(f"<li>{self.t(p)}</li>" for p in it["platforms"])
            meta += f'<dt>{self.t(self.U.get("platforms"))}</dt><dd><ul class="tags">{tags}</ul></dd>'
        price = self.tr(it.get("price"))
        if price:
            meta += f'<dt>{self.t(self.U.get("price"))}</dt><dd>{esc(price)}</dd>'
        notice = self.tr(it.get("notice"))
        links = "".join(self.link_button(l, i == 0) for i, l in enumerate(it.get("links") or []))
        return "".join([
            f'<article class="game"{f" id={chr(34)}{pid}{chr(34)}" if pid else ""}>',
            f'<div class="game-visual">{visual}</div>' if visual else "",
            '<div class="game-body"><div class="product-head">',
            f'<h2>{self.t(it.get("name"))}</h2>', self.badge(it.get("status")), "</div>",
            f'<p class="tagline">{self.t(it.get("tagline"))}</p>',
            f'<div class="game-story">{self.paragraphs(it.get("story"))}</div>',
            f'<p class="notice">{esc(notice)}</p>' if notice else "",
            f'<div class="actions">{links}</div>' if links else "",
            f'<h3>{self.t(ug.get("features"))}</h3><ul class="features">{feats}</ul>' if feats else "",
            f'<h3>{self.t(ug.get("gallery"))}</h3><div class="shots">{shots}</div>' if shots else "",
            f'<dl class="meta">{meta}</dl>' if meta else "",
            "</div></article>",
        ])

    def games_page(self):
        games = self.D.get("games") or []
        if not games:
            return self.page_head("games") + f'<p class="empty">{self.t(self.U.get("emptyGames"))}</p>'
        return self.page_head("games") + "".join(self.game(g, i == 0) for i, g in enumerate(games))

    # ------------------------------------------------ NOTES
    def sorted_notes(self):
        notes = list(enumerate(self.D.get("notes") or []))
        notes.sort(key=lambda x: (str(x[1].get("date") or ""), -x[0]), reverse=True)
        return [n for _, n in notes]

    @staticmethod
    def note_cat(n):
        return "guide" if n.get("category") == "guide" else "news"

    def note(self, n):
        nid = self.safe_id(n.get("id"))
        cat = self.note_cat(n)
        out = [f'<article class="note" data-category="{cat}"{f" id={chr(34)}{nid}{chr(34)}" if nid else ""}>',
               '<div class="note-meta">',
               f'<span class="badge badge-coming">{self.t(self.U["noteCategory"][cat])}</span>',
               self.time_el(n.get("date")), "</div>",
               f'<h2>{self.t(n.get("title"))}</h2>', self.paragraphs(n.get("body"))]
        if n.get("link"):
            out.append(f'<div class="actions">{self.link_button(n["link"], False)}</div>')
        out.append("</article>")
        return "".join(out)

    def notes_page(self):
        U = self.U
        chips = "".join(
            f'<button type="button" class="chip" data-filter="{k}" aria-pressed="{"true" if k == "all" else "false"}">'
            f'{self.t(U["noteFilter"][k])}</button>' for k in ("all", "news", "guide"))
        notes = self.sorted_notes()
        items = "".join(self.note(n) for n in notes)
        empty = f'<p class="empty"{"" if not notes else " hidden"}>{self.t(U.get("emptyNotes"))}</p>'
        return (self.page_head("notes")
                + f'<div class="chips" role="group" aria-label="{self.t(U["noteFilter"]["all"])}" hidden>{chips}</div>'
                + f'<div class="notes-list">{items}{empty}</div>')

    # ------------------------------------------------ 各ページ
    def home(self):
        D, U = self.D, self.U
        h = D.get("home") or {}
        uh = U["home"]
        out = [
            '<section class="hero">',
            f'<p class="eyebrow">{self.t(uh.get("eyebrow"))}</p>',
            f'<h1>{esc(D["site"]["name"])}</h1>',
            f'<p class="hero-tagline">{self.t(D["site"].get("tagline"))}</p>',
            f'<p class="hero-lead">{self.t(h.get("lead"))}</p>',
            '<div class="actions">',
            f'<a class="btn btn-primary" href="{FILES["tools"]}">{self.t(uh.get("viewTools"))}</a>',
            f'<a class="btn" href="{FILES["games"]}">{self.t(uh.get("viewGames"))}</a>',
            f'<a class="btn" href="{FILES["assets"]}">{self.t(uh.get("viewAssets"))}</a>',
            "</div></section>",
        ]
        items = [(g, "game") for g in D.get("games") or [] if g and g.get("featured") is True]
        items += [(t, "tool") for t in D.get("tools") or [] if t and t.get("featured") is True]
        items += [(a, "asset") for a in D.get("assets") or [] if a and a.get("featured") is True]
        content = (f'<div class="grid">{"".join(self.card(i, k) for i, k in items)}</div>' if items
                   else f'<p class="empty">{self.t(uh.get("emptyLatest"))}</p>')
        out.append(self.section(uh.get("latestEyebrow"), uh.get("latestTitle"), content))

        latest = self.sorted_notes()[:3]
        if latest:
            lis = "".join(
                f'<li>{self.time_el(n.get("date"))}'
                f'<a href="{FILES["notes"]}{("#" + self.safe_id(n.get("id"))) if self.safe_id(n.get("id")) else ""}">'
                f'{self.t(n.get("title"))}</a></li>' for n in latest)
            out.append(self.section(uh.get("newsEyebrow"), uh.get("newsTitle"),
                                    f'<ul class="news-list">{lis}</ul>'
                                    f'<p class="news-link"><a href="{FILES["notes"]}">{self.t(uh.get("allNews"))}</a></p>'))
        acts = h.get("activities") or []
        if acts:
            cards = "".join(f'<div class="card plain"><h3>{self.t(a.get("title"))}</h3><p>{self.t(a.get("text"))}</p></div>'
                            for a in acts)
            out.append(self.section(uh.get("activityEyebrow"), uh.get("activityTitle"), f'<div class="grid">{cards}</div>'))
        return "".join(out)

    def product_list(self, key, items, empty_msg):
        out = self.page_head(key)
        if items:
            return out + f'<div class="products">{"".join(self.product(i) for i in items)}</div>'
        return out + f'<p class="empty">{self.t(empty_msg)}</p>'

    def link_keys(self):
        links = self.D.get("links")
        if not isinstance(links, dict):
            return []
        return [k for k, v in links.items() if isinstance(v, dict)]

    def about(self):
        a = self.D.get("about") or {}
        ua = self.U["about"]
        links = "".join(
            f'<li>{self.link_button({"label": self.D["links"][k].get("label") or k, "url": self.D["links"][k].get("url")}, False)}</li>'
            for k in self.link_keys())
        usage = "".join(f"<li>{esc(x)}</li>" for x in self.tr_list(a.get("usage")))
        return "".join([
            self.page_head("about"), '<div class="prose">', self.paragraphs(a.get("paragraphs")),
            f'<section class="section"><div class="section-head"><h2>{self.t(ua.get("usageTitle"))}</h2></div><ul>{usage}</ul></section>',
            f'<section class="section"><div class="section-head"><h2>{self.t(ua.get("linksTitle"))}</h2></div>',
            f'<p>{self.t(ua.get("linksLead"))}</p><ul class="link-list">{links}</ul></section>',
            "</div>",
        ])

    def main(self):
        k, D, U = self.key, self.D, self.U
        if k == "games":
            return self.games_page()
        if k == "tools":
            return self.product_list("tools", D.get("tools"), U.get("emptyTools"))
        if k == "assets":
            return self.product_list("assets", D.get("assets"), U.get("emptyAssets"))
        if k == "about":
            return self.about()
        if k == "notes":
            return self.notes_page()
        return self.home()

    # ------------------------------------------------ ヘッダー・フッター
    def header(self):
        D, U = self.D, self.U
        other = "en" if self.lang == "ja" else "ja"
        other_href = ("en/" if other == "en" else "../") + FILES[self.key]
        nav = "".join(
            f'<li><a href="{FILES[k]}"{" aria-current=" + chr(34) + "page" + chr(34) if k == self.key else ""}>{esc(U["nav"][k])}</a></li>'
            for k in PAGES)
        theme = U["theme"]
        return "".join([
            '<header class="site-header"><div class="container header-top">',
            f'<a class="brand" href="{FILES["home"]}"><img src="{self.up}images/logo.svg" alt="" width="30" height="30">'
            f'<span>{esc(D["site"]["name"])}</span></a>',
            '<div class="controls">',
            f'<a class="pill lang-switch" href="{other_href}" hreflang="{other}" lang="{other}" '
            f'data-lang="{other}" aria-label="{self.t(U.get("langLabel"))}: {esc(U["langNames"][other])}">'
            f'{esc(U["langNames"][other])}</a>',
            f'<button type="button" class="pill" id="theme-btn" aria-label="{self.t(theme.get("label"))}" '
            f'data-to-dark="{self.t(theme.get("toDark"))}" data-to-light="{self.t(theme.get("toLight"))}" hidden>'
            f'{self.t(theme.get("toDark"))}</button>',
            "</div></div>",
            f'<div class="container"><nav aria-label="{self.t(U.get("navLabel"))}"><ul class="nav">{nav}</ul></nav></div>',
            "</header>",
        ])

    def lang_hint(self):
        # ブラウザの言語とページの言語が違う人にだけ、JavaScript で表示する案内
        if self.lang == "ja":
            text, href, to = "This site is also available in English.", "en/" + FILES[self.key], "en"
            label = "View in English"
        else:
            text, href, to = "このサイトは日本語でも読めます。", "../" + FILES[self.key], "ja"
            label = "日本語で見る"
        return (f'<div class="lang-hint" id="lang-hint" lang="{to}" hidden>'
                f'<div class="container"><span>{esc(text)}</span> '
                f'<a class="lang-switch" href="{href}" hreflang="{to}" data-lang="{to}">{esc(label)}</a></div></div>')

    def footer(self):
        links = []
        for k in self.link_keys():
            l = self.D["links"][k]
            url = self.safe_url(l.get("url"))
            if url:
                ext = ' target="_blank" rel="noopener noreferrer"' if url.lower().startswith("https:") else ""
                links.append(f'<li><a href="{esc(url)}"{ext}>{esc(self.tr(l.get("label")) or k)}</a></li>')
        year = date.today().year
        try:
            start = int(self.D["site"].get("startYear"))
        except (TypeError, ValueError):
            start = 0
        years = f"{start}–{year}" if start and start < year else str(year)
        name = esc(self.D["site"]["name"])
        return ('<footer class="site-footer"><div class="container footer-inner">'
                f'<p>© {years} {name}. {self.t(self.U["footer"].get("copyright"))}</p>'
                + (f'<ul class="footer-links">{"".join(links)}</ul>' if links else "")
                + "</div></footer>")

    # ------------------------------------------------ ページ全体
    def title(self):
        name = self.D["site"]["name"]
        games = self.D.get("games") or []
        if self.key == "games" and games:
            # 検索で見つかりやすいように、ゲームの名前をページのタイトルに入れる
            return " / ".join(self.tr(g.get("name")) for g in games) + f" | {name}"
        return name if self.key == "home" else f'{self.U["pages"][self.key]["heading"]} | {name}'

    def description(self):
        if self.key == "home":
            return f'{self.tr(self.D["site"].get("tagline"))} {self.tr((self.D.get("home") or {}).get("lead"))}'.strip()
        games = self.D.get("games") or []
        if self.key == "games" and games:
            return f'{self.tr(games[0].get("name"))}: {self.tr(games[0].get("tagline"))} {" ".join(self.tr_list(games[0].get("story")))}'
        return f'{self.tr(self.U["pages"][self.key].get("sub"))} | {self.D["site"]["name"]}'

    def render(self):
        alt = "".join(f'<link rel="alternate" hreflang="{l}" href="{page_url(l, self.key)}">\n' for l in LANGS)
        alt += f'<link rel="alternate" hreflang="x-default" href="{page_url("ja", self.key)}">\n'
        url = page_url(self.lang, self.key)
        title, desc = esc(self.title()), esc(self.description())
        og_img = self.D["site"].get("ogImage")
        games = self.D.get("games") or []
        if self.key == "games" and games and self.tr(games[0].get("image")):
            og_img = self.tr(games[0].get("image"))
        if self.safe_image(og_img):
            og = (f'<meta property="og:image" content="{esc(BASE_URL + og_img.strip())}">\n'
                  '<meta name="twitter:card" content="summary_large_image">')
        else:
            og = '<meta name="twitter:card" content="summary">'
        return f"""<!DOCTYPE html>
<!-- このファイルは build.py が自動で作ります。直接編集しても、次の更新で上書きされます。
     内容を変えるときは js/site-data.js を編集してください。 -->
<html lang="{self.lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="color-scheme" content="light dark">
<meta name="referrer" content="strict-origin-when-cross-origin">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{url}">
{alt}<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(self.D["site"]["name"])}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:locale" content="{OG_LOCALE[self.lang]}">
{og}
<link rel="icon" href="{self.up}images/logo.svg" type="image/svg+xml">
<link rel="stylesheet" href="{self.up}css/style.css">
<script src="{self.up}js/theme-init.js"></script>
</head>
<body data-page="{self.key}" data-lang="{self.lang}">
<a class="skip" href="#main">{self.t(self.U.get("skip"))}</a>
{self.lang_hint()}
{self.header()}
<main id="main" class="container" tabindex="-1">
{self.main()}
</main>
{self.footer()}
<script src="{self.up}js/site.js"></script>
</body>
</html>
"""


def page_url(lang, key):
    return BASE_URL + LANG_DIR[lang] + ("" if key == "home" else FILES[key])


def sitemap():
    rows = []
    for lang in LANGS:
        for key in PAGES:
            alts = "".join(f'\n    <xhtml:link rel="alternate" hreflang="{l}" href="{page_url(l, key)}"/>' for l in LANGS)
            alts += f'\n    <xhtml:link rel="alternate" hreflang="x-default" href="{page_url("ja", key)}"/>'
            rows.append(f"  <url>\n    <loc>{page_url(lang, key)}</loc>{alts}\n  </url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
            + "\n".join(rows) + "\n</urlset>\n")


def main():
    try:
        sys.stdout.reconfigure(errors="replace")  # Windows の画面でも記号で止まらないように
    except Exception:
        pass
    try:
        D =read_js_data(ROOT / "js" / "site-data.js", "SITE_DATA")
        U = read_js_data(ROOT / "js" / "i18n.js", "SITE_UI")
        if not isinstance(D.get("site"), dict) or not D["site"].get("name"):
            raise JsDataError("site-data.js の「site:」の「name:」（サイト名）が見つかりません。")
        pages = {(l, k): Page(D, U, l, k).render() for l in LANGS for k in PAGES}
    except JsDataError as e:
        print(f"✗ サイトを作れませんでした。\n  {e}\n  直前に編集した場所を確認するか、元に戻してください。"
              "（公開中のサイトは、前の状態のまま残っています）")
        sys.exit(1)

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    for folder in ("css", "images"):
        if (ROOT / folder).is_dir():
            shutil.copytree(ROOT / folder, OUT / folder)
    (OUT / "js").mkdir()
    for f in ("site.js", "theme-init.js"):
        shutil.copy2(ROOT / "js" / f, OUT / "js" / f)
    (OUT / "en").mkdir()
    for (lang, key), text in pages.items():
        (OUT / LANG_DIR[lang] / FILES[key]).write_text(text, encoding="utf-8")
    (OUT / "sitemap.xml").write_text(sitemap(), encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {BASE_URL}sitemap.xml\n", encoding="utf-8")
    print(f"✓ サイトを作りました（日本語 {len(PAGES)} ページ・英語 {len(PAGES)} ページ）→ {OUT}")


if __name__ == "__main__":
    main()
