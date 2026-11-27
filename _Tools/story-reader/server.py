"""Story Reader: serve the active stories of an Obsidian fiction vault as a
Kindle-like, page-at-a-time book to an e-reader browser on the same network.

Read-only by design: every request re-reads the chapter files, so the page
always shows the version currently saved in the vault, and nothing is ever
written back. Standard library only, so it runs on any Python 3.8+ (Windows,
macOS, Linux) with nothing to install.

Usage: python3 server.py [<vault path>] [--port 8765]
The vault defaults to the one this file sits in (_Tools/story-reader/).
"""

import argparse
import html
import re
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote

HERE = Path(__file__).resolve().parent
VAULT = HERE.parents[1]  # <vault>/_Tools/story-reader/server.py
FONTS = {"Gelasio.ttf", "Gelasio-Italic.ttf"}
# Shared with /story-kdp-export, read live so the reader never drifts from
# the ebook styling contract.
EBOOK_CSS = Path(".claude/skills/story-kdp-export/assets/kindle-classic.css")

FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.S)
# The working chapters use bare `---` lines as scene breaks; a Markdown
# library would read `---` under a text line as a setext heading, which is
# why this file converts the prose itself.
SCENE_BREAK = re.compile(r"^\s*(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
COMMENTS = re.compile(r"%%.*?%%|<!--.*?-->", re.S)


def read_text(path):
    return path.read_text(encoding="utf-8-sig")


def frontmatter(text):
    """Return (fields, body). Only flat `key: value` lines are needed here."""
    m = FRONTMATTER.match(text)
    if not m:
        return {}, text
    fields = {}
    for line in m.group(1).splitlines():
        kv = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if kv:
            fields[kv.group(1)] = kv.group(2).strip().strip("\"'")
    return fields, text[m.end():]


def active_stories(vault):
    """Story folders whose _Index.md says `status: active`, by title."""
    stories = []
    for d in vault.iterdir():
        if not d.is_dir() or d.name.startswith((".", "_")):
            continue
        index = d / "_Index.md"
        if not index.is_file() or not (d / "Chapters").is_dir():
            continue
        fields, _ = frontmatter(read_text(index))
        if fields.get("status", "").lower() == "active":
            stories.append((d.name, fields.get("title") or d.name))
    return sorted(stories, key=lambda s: s[1].lower())


def natural_key(path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path.stem)]


def inline(text):
    text = html.escape(text, quote=False)
    # Bold italic first, so its tags nest instead of interleaving.
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"<strong><em>\1</em></strong>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__(.+?)__", r"<strong>\1</strong>", text)
    text = re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)
    text = re.sub(r"(?<!\w)_(.+?)_(?!\w)", r"<em>\1</em>", text)
    return text


def render_chapter(path, number):
    """One chapter as a <section>. Each non-empty line is a paragraph (the
    vault's soft-break prose); a blank line between two prose lines is a
    deliberate beat gap, mirroring build-epub.sh --paragraphs."""
    fields, body = frontmatter(read_text(path))
    lines = COMMENTS.sub("", body).splitlines()

    # An H1 right after the frontmatter is the chapter title, as in the KDP
    # export; otherwise fall back to the frontmatter title, then a number.
    first = next((i for i, l in enumerate(lines) if l.strip()), None)
    title = None
    if first is not None:
        h = HEADING.match(lines[first])
        if h and len(h.group(1)) == 1:
            title = h.group(2)
            lines = lines[first + 1:]
    title = title or fields.get("title") or f"Chapter {fields.get('chapter', number)}"

    out = [f"<h1>{inline(title)}</h1>"]
    para = 0
    blank = started = prev_structural = False
    for line in lines:
        if not line.strip():
            blank = True
            continue
        scene = SCENE_BREAK.match(line)
        h = HEADING.match(line)
        structural = bool(scene or h)
        if blank and started and not structural and not prev_structural:
            out.append('<p class="gap">&#160;</p>')
        blank, started, prev_structural = False, True, structural
        if scene:
            out.append('<p class="scene-break">* * *</p>')
        elif h:
            level = min(len(h.group(1)) + 1, 6)
            out.append(f"<h{level}>{inline(h.group(2))}</h{level}>")
        else:
            # data-k anchors the resume position to a paragraph within its own
            # chapter, so edits in other chapters do not shift it.
            out.append(f'<p data-k="{html.escape(path.stem)}:{para}">{inline(line.strip())}</p>')
            para += 1
    return '<section class="chapter">' + "\n".join(out) + "</section>"


PAGE_CSS = """
@font-face { font-family: "Gelasio"; src: url("/fonts/Gelasio.ttf") format("truetype"); font-weight: 400 700; font-style: normal; }
@font-face { font-family: "Gelasio"; src: url("/fonts/Gelasio-Italic.ttf") format("truetype"); font-weight: 400 700; font-style: italic; }
html { background: #fff; color: #000; }
body { font-family: "Gelasio", Georgia, serif; font-size: 18px; }
"""

# Reader-only rules layered on top of the ebook CSS: the book is one
# multi-column strip, one screen-wide column per page, shifted sideways by
# whole pages. No transitions: e-ink redraws badly mid-animation.
READER_CSS = """
html, body { height: 100%; overflow: hidden; }
body { touch-action: manipulation; -webkit-user-select: none; user-select: none; }
#pager { position: fixed; overflow: hidden; }
#book { height: 100%; column-fill: auto; }
#book p { hyphens: auto; -webkit-hyphens: auto; }
section.chapter, section.titlepage { break-before: column; }
section.titlepage { padding-top: 30%; }
"""

READER_JS = """
(function () {
  var KEY = 'story-reader:' + document.body.dataset.story;
  var pager = document.getElementById('pager');
  var book = document.getElementById('book');
  var page = 0, pages = 1, step = 0;

  function store(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function load(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }

  function layout() {
    var w = window.innerWidth, h = window.innerHeight;
    var padX = Math.round(Math.max(16, w * 0.06)), padY = Math.round(Math.max(16, h * 0.04));
    var inner = w - 2 * padX;
    pager.style.left = padX + 'px'; pager.style.top = padY + 'px';
    pager.style.width = inner + 'px'; pager.style.height = (h - 2 * padY) + 'px';
    book.style.width = inner + 'px';
    book.style.columnWidth = inner + 'px';
    book.style.columnGap = (2 * padX) + 'px';
    step = inner + 2 * padX;
    book.style.transform = 'none';
    pages = Math.max(1, Math.round((book.scrollWidth + 2 * padX) / step));
  }

  function show(n) {
    page = Math.max(0, Math.min(pages - 1, n));
    book.style.transform = 'translateX(' + (-page * step) + 'px)';
  }

  // The first paragraph that starts on the visible page or, when the page
  // only continues a long paragraph, that paragraph. Columns run left to
  // right in document order, so the scan stops at the first one past it.
  function anchor() {
    var L = pager.getBoundingClientRect().left, R = L + pager.clientWidth;
    var ps = book.querySelectorAll('p[data-k]'), last = null;
    for (var i = 0; i < ps.length; i++) {
      var r = ps[i].getClientRects()[0];
      if (!r) continue;
      if (r.left >= R) break;
      if (r.left >= L - 1) return ps[i].dataset.k;
      last = ps[i];
    }
    return last && last.dataset.k;
  }

  function pageOf(key) {
    var el = key && book.querySelector('p[data-k="' + CSS.escape(key) + '"]');
    if (!el) return 0;
    return Math.floor((el.getClientRects()[0].left - book.getBoundingClientRect().left) / step + 0.01);
  }

  function go(n) {
    show(n);
    var k = anchor();
    if (k) store(KEY, k);
  }

  function restore(key) { layout(); show(pageOf(key)); }

  document.addEventListener('click', function (e) {
    go(page + (e.clientX < window.innerWidth / 2 ? -1 : 1));
  });
  // Arrow and page keys: desktop testing, and e-reader page-turn buttons
  // where the browser maps them to key presses.
  document.addEventListener('keydown', function (e) {
    if (e.key === 'ArrowRight' || e.key === 'PageDown' || e.key === ' ') { e.preventDefault(); go(page + 1); }
    if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); go(page - 1); }
  });
  var timer;
  window.addEventListener('resize', function () {
    var k = anchor() || load(KEY);
    clearTimeout(timer);
    timer = setTimeout(function () { restore(k); }, 150);
  });

  var start = function () { restore(load(KEY)); };
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(start); else window.addEventListener('load', start);
})();
"""


def page(title, body, head_extra=""):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>{html.escape(title)}</title>
{head_extra}</head>
{body}</html>"""


def index_page(stories):
    items = "\n".join(
        f'<li><a href="/read/{quote(folder)}">{html.escape(title)}</a></li>' for folder, title in stories
    ) or "<li>No active stories.</li>"
    css = PAGE_CSS + """
body { margin: 0; padding: 8% 8%; }
h1 { font-size: 1.4em; font-weight: normal; text-transform: uppercase; letter-spacing: 0.08em; margin: 0 0 1.5em; }
ul { list-style: none; margin: 0; padding: 0; }
li { border-top: 1px solid #000; }
li:last-child { border-bottom: 1px solid #000; }
a { display: block; padding: 1em 0; color: #000; text-decoration: none; font-size: 1.2em; }
"""
    return page("Story Reader", f'<body><h1>Stories</h1><ul>{items}</ul></body>', f"<style>{css}</style>")


def book_page(vault, folder, title):
    chapters = sorted((vault / folder / "Chapters").glob("*.md"), key=natural_key)
    sections = "\n".join(render_chapter(p, i) for i, p in enumerate(chapters, 1))
    css_path = vault / EBOOK_CSS
    ebook_css = read_text(css_path) if css_path.is_file() else ""
    head = f"<style>{ebook_css}</style>\n<style>{PAGE_CSS}{READER_CSS}</style>"
    body = (
        f'<body data-story="{html.escape(folder)}"><div id="pager"><div id="book">'
        f'<section class="titlepage"><h1 class="title">{html.escape(title)}</h1></section>'
        f"{sections}</div></div><script>{READER_JS}</script></body>"
    )
    return page(title, body, head)


class Handler(BaseHTTPRequestHandler):
    vault: Path

    def send(self, status, body, ctype="text/html; charset=utf-8", cache=False):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        # Pages must never be cached: a refresh has to show the saved draft.
        self.send_header("Cache-Control", "max-age=604800" if cache else "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = unquote(self.path.split("?", 1)[0])
        try:
            if path == "/":
                return self.send(200, index_page(active_stories(self.vault)))
            if path.startswith("/read/"):
                # Only folder names from the active list are accepted, so no
                # other part of the vault or disk can be requested.
                stories = dict(active_stories(self.vault))
                folder = path[len("/read/"):]
                if folder in stories:
                    return self.send(200, book_page(self.vault, folder, stories[folder]))
            if path.startswith("/fonts/") and path[len("/fonts/"):] in FONTS:
                return self.send(200, (HERE / "fonts" / path[len("/fonts/"):]).read_bytes(), "font/ttf", cache=True)
            self.send(404, page("Not found", "<body><p>Not found. <a href='/'>Stories</a></p></body>"))
        except Exception as e:  # show the error on the reader instead of a blank page
            self.send(500, page("Error", f"<body><pre>{html.escape(repr(e))}</pre></body>"))

    def log_message(self, fmt, *args):
        pass


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; picks the LAN interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("vault", type=Path, nargs="?", default=VAULT,
                    help="path to the vault (default: the vault this file is in)")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    if not args.vault.is_dir():
        sys.exit(f"Vault not found: {args.vault}")
    Handler.vault = args.vault
    server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    print(f"Story Reader is running. Open and bookmark on your e-reader or tablet:\n\n    http://{lan_ip()}:{args.port}/\n")
    print("Close this window to stop it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
