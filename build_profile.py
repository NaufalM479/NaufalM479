#!/usr/bin/env python3
"""
Builds the GitHub profile visuals:
  dark_mode.svg / light_mode.svg  neofetch-style card (avatar on the left, info on the right)
  gallery.svg                     square grid from every image in gallery/

    pip install pillow
    python build_profile.py               # local build; stats come from stats_cache.json
    python build_profile.py --shuffle     # gallery in random order
In GitHub Actions the token is set, so live GitHub stats are pulled too.

Edit INFO / THEMES below to change the card.
"""
import base64
import io
import json
import math
import os
import random
import sys
import urllib.request
from html import escape
from pathlib import Path

from PIL import Image, ImageOps

USER = "NaufalM479"
HERE = Path(__file__).parent
CACHE = HERE / "stats_cache.json"
AVATAR = next((p for p in sorted(HERE.glob("avatar.*")) if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}), None)
GALLERY_DIR = HERE / "gallery"
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

# ─────────────────────────── info panel ──────────────────────────────────────
# ("header", text) | ("kv", key, value) | ("blank",) | ("stats",)
INFO = [
    ("header", "bandarnft@naufalm"),
    ("kv", "OS", "Arch Linux btw, Windows 11"),
    ("kv", "Host", "Universitas Gadjah Mada"),
    ("kv", "Kernel", "Electronics & Instrumentation"),
    ("kv", "WM", "Hyprland (daily), Sway (focus)"),
    ("kv", "Shell", "fish"),
    ("blank",),
    ("kv", "Currently", "Deep RL for AV control @ MetaDrive"),
    ("kv", "Teams", "Gamaforce UAV, Elins Aeromodelling"),
    ("kv", "Trophies", "KRTI national wins, 1 granted patent"),
    ("blank",),
    ("kv", "Languages.Programming", "C, C++, Python"),
    ("kv", "Languages.Hardware", "Arduino, ESP32, Raspberry Pi"),
    ("kv", "Languages.Real", "Indonesian, English"),
    ("blank",),
    ("kv", "Hobbies.Software", "local LLMs, ricing Quickshell"),
    ("kv", "Hobbies.Creative", "music by ear, illustration"),
    ("blank",),
    ("header", "Contact"),
    ("kv", "LinkedIn", "naufal-musyaffa"),
    ("kv", "X", "@musyaffa_n48877"),
    ("kv", "Behance", "naufalm"),
    ("blank",),
    ("header", "GitHub Stats"),
    ("stats",),
]

PANEL_CHARS = 60      # width of the info column in characters
AVATAR_PX = 380       # avatar size on the card
GALLERY_COLS = 3
TILE_PX = 300         # each gallery tile (source images are scaled to this, whatever their size)
TILE_GAP = 12

THEMES = {  # pink, both ways
    "dark": dict(bg="#1e141c", border="#4a2c42", key="#ff8fc8", val="#f7d6e8",
                 dot="#7d5470", head="#ffb3dc", frame="#ff8fc8"),
    "light": dict(bg="#fff4f9", border="#f5c2da", key="#d6337a", val="#4b2a3c",
                  dot="#e3a6c3", head="#c2185b", frame="#f48fb1"),
}

# ─────────────────────────── GitHub stats ────────────────────────────────────
def gql(token, query, variables=None):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables or {}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        out = json.load(r)
    if "errors" in out:
        raise RuntimeError(out["errors"])
    return out["data"]


def fetch_stats(token):
    d = gql(token, """
    query($login:String!){ user(login:$login){
      followers{ totalCount }
      repositories(ownerAffiliations:OWNER, first:100, isFork:false){
        totalCount nodes{ stargazerCount } }
      contributionsCollection{ contributionYears }
    }}""", {"login": USER})["user"]
    stars = sum(n["stargazerCount"] for n in d["repositories"]["nodes"])
    commits = 0
    for y in d["contributionsCollection"]["contributionYears"]:
        c = gql(token, """
        query($login:String!,$from:DateTime!,$to:DateTime!){ user(login:$login){
          contributionsCollection(from:$from,to:$to){
            totalCommitContributions restrictedContributionsCount } } }""",
            {"login": USER, "from": f"{y}-01-01T00:00:00Z", "to": f"{y}-12-31T23:59:59Z"})
        cc = c["user"]["contributionsCollection"]
        commits += cc["totalCommitContributions"] + cc["restrictedContributionsCount"]
    return {"repos": d["repositories"]["totalCount"], "stars": stars,
            "followers": d["followers"]["totalCount"], "commits": commits}


def get_stats():
    token = os.environ.get("ACCESS_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        try:
            s = fetch_stats(token)
            CACHE.write_text(json.dumps(s, indent=2))
            return s
        except Exception as e:  # keep the last good numbers if the API hiccups
            print("stats fetch failed:", e)
    if CACHE.exists():
        return json.loads(CACHE.read_text())
    return {"repos": "-", "stars": "-", "followers": "-", "commits": "-"}

# ─────────────────────────── images ──────────────────────────────────────────
def square_data_uri(path, px, quality=86):
    """Centre-crop to 1:1, scale to px (2x for sharpness), return a JPEG data URI.
    Images have to be embedded: GitHub won't load external files from inside an SVG."""
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    im = ImageOps.fit(im, (px * 2, px * 2), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def rounded_image(uri, x, y, size, r, clip_id, frame=None, extra=""):
    s = (f'<clipPath id="{clip_id}"><rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{r}"/></clipPath>'
         f'<image href="{uri}" x="{x}" y="{y}" width="{size}" height="{size}" clip-path="url(#{clip_id})" {extra}/>')
    if frame:
        s += (f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{r}" fill="none" '
              f'stroke="{frame}" stroke-width="3"/>')
    return s

# ─────────────────────────── card ────────────────────────────────────────────
LINE_H, PAD, CH_W = 20, 28, 8.4


def t(text, color):
    return f'<tspan fill="{color}">{escape(text)}</tspan>'


def kv_line(key, val, c, width=PANEL_CHARS):
    dots = max(2, width - len(key) - len(val) - 5)
    return t(". ", c["dot"]) + t(key + ":", c["key"]) + t(" " + "." * dots + " ", c["dot"]) + t(val, c["val"])


def header_line(text, c, width=PANEL_CHARS):
    return t(text, c["head"]) + t(" " + "─" * max(2, width - len(text) - 1), c["dot"])


def stats_lines(s, c):
    def half(k, v, w):
        v = str(v)
        return t(k + ":", c["key"]) + t(" " + "." * max(2, w - len(k) - len(v) - 3) + " ", c["dot"]) + t(v, c["val"])

    def pair(k1, v1, k2, v2):  # 2 + 27 + 5 + 26 = 60 chars
        return t(". ", c["dot"]) + half(k1, v1, 27) + t("  |  ", c["dot"]) + half(k2, v2, 26)
    return [pair("Repos", s["repos"], "Stars", s["stars"]),
            pair("Commits", s["commits"], "Followers", s["followers"])]


def build_card(theme, stats, avatar_uri):
    c = THEMES[theme]
    lines = []
    for item in INFO:
        if item[0] == "header":
            lines.append(header_line(item[1], c))
        elif item[0] == "kv":
            lines.append(kv_line(item[1], item[2], c))
        elif item[0] == "blank":
            lines.append("")
        elif item[0] == "stats":
            lines.extend(stats_lines(stats, c))

    text_h = len(lines) * LINE_H
    height = int(PAD * 2 + max(text_h, AVATAR_PX))
    info_x = PAD + (AVATAR_PX + 36 if avatar_uri else 0)
    width = int(info_x + PANEL_CHARS * CH_W + PAD)
    text_y0 = PAD + (height - 2 * PAD - text_h) / 2 + 15
    av_y = (height - AVATAR_PX) / 2

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
           f'font-family="ui-monospace, SFMono-Regular, Consolas, \'Liberation Mono\', Menlo, monospace" font-size="14">',
           '<style>.p{white-space:pre} @keyframes f{from{opacity:0;transform:translateX(-6px)}to{opacity:1;transform:none}}'
           ' .l{animation:f .45s ease-out both} .av{animation:f .6s ease-out both}</style>',
           f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" fill="{c["bg"]}" stroke="{c["border"]}" stroke-width="2"/>']
    if avatar_uri:
        out.append(f'<g class="av">' + rounded_image(avatar_uri, PAD, av_y, AVATAR_PX, 14, "av", c["frame"]) + '</g>')
    out.append('<text class="p" xml:space="preserve">')
    for i, l in enumerate(lines):
        if l:
            out.append(f'<tspan class="l" style="animation-delay:{i * 0.035:.2f}s" x="{info_x}" '
                       f'y="{text_y0 + i * LINE_H:.0f}">{l}</tspan>')
    out.append('</text></svg>')
    return "\n".join(out)

# ─────────────────────────── gallery ─────────────────────────────────────────
def build_gallery(shuffle=False):
    files = sorted(p for p in GALLERY_DIR.glob("*") if p.suffix.lower() in IMG_EXT) if GALLERY_DIR.exists() else []
    if not files:
        return None, 0
    if shuffle:
        random.shuffle(files)
    cols = min(GALLERY_COLS, len(files))
    rows = math.ceil(len(files) / cols)
    w = cols * TILE_PX + (cols - 1) * TILE_GAP
    h = rows * TILE_PX + (rows - 1) * TILE_GAP
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
           '<style>@keyframes f{from{opacity:0}to{opacity:1}} .g{animation:f .5s ease-out both}</style>']
    for i, p in enumerate(files):
        r, col = divmod(i, cols)
        # last row centred if it isn't full
        n_in_row = min(cols, len(files) - r * cols)
        x0 = (w - (n_in_row * TILE_PX + (n_in_row - 1) * TILE_GAP)) / 2
        x = x0 + col * (TILE_PX + TILE_GAP)
        y = r * (TILE_PX + TILE_GAP)
        out.append(f'<g class="g" style="animation-delay:{i * 0.06:.2f}s">'
                   + rounded_image(square_data_uri(p, TILE_PX), x, y, TILE_PX, 12, f"g{i}", "#f48fb1")
                   + '</g>')
    out.append('</svg>')
    return "\n".join(out), len(files)


if __name__ == "__main__":
    stats = get_stats()
    avatar_uri = square_data_uri(AVATAR, AVATAR_PX) if AVATAR else None
    for theme in THEMES:
        (HERE / f"{theme}_mode.svg").write_text(build_card(theme, stats, avatar_uri), encoding="utf-8")
    gallery, n = build_gallery(shuffle="--shuffle" in sys.argv)
    if gallery:
        (HERE / "gallery.svg").write_text(gallery, encoding="utf-8")
    print(f"card built (stats {stats}); gallery: {n} image(s)")
