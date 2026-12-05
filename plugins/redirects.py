"""HTML redirect pages for moved URLs, from the REDIRECTS setting.

REDIRECTS (loaded from redirects.json in pelicanconf.py) maps an old path to
its new one, both relative to the site root:

    {"posts/old-slug/": "posts/new-slug/"}

Each old path gets an index.html with an instant meta refresh, a canonical
link to the new URL and `noindex`. This is the fallback that works on any
static host. The real 301 comes from nginx: the acelpb NixOS config reads the
same redirects.json (README "Moved URLs").
"""

import re
from html import escape
from pathlib import Path

from pelican import signals

HTML = """<!doctype html>
<html lang="{lang}">
<head>
  <meta charset="utf-8">
  <title>Moved: {target}</title>
  <meta name="robots" content="noindex">
  <link rel="canonical" href="{target}">
  <meta http-equiv="refresh" content="0; url={target}">
</head>
<body>
  <p>This page has moved to <a href="{target}">{target}</a>.</p>
</body>
</html>
"""

# The nginx config uses these paths verbatim, so keep them to plain URL
# characters (no spaces, quotes, braces or semicolons).
SAFE_PATH = re.compile(r"^[A-Za-z0-9._~/-]*$")


def write_redirects(pelican):
    settings = pelican.settings
    output = Path(settings["OUTPUT_PATH"])
    siteurl = settings.get("SITEURL", "")
    lang = settings.get("DEFAULT_LANG", "en")

    for old, new in settings.get("REDIRECTS", {}).items():
        for path in (old, new):
            if not SAFE_PATH.match(path):
                raise ValueError(f"REDIRECTS: unsupported characters in {path!r}")
        target = escape(f"{siteurl}/{new.lstrip('/')}")
        page = output / old.strip("/") / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(HTML.format(lang=lang, target=target), encoding="utf-8")


def register():
    signals.finalized.connect(write_redirects)
