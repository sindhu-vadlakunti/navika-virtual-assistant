"""Builds NAVIKA's dark theme: web/assets/dark-theme.css for the site and
screen_copy_web/cast/dark-theme.css for the Screen Cast panel.

Run from the project root after changing any stylesheet:
    python scripts/make_dark_theme.py

How it works. Every stylesheet the site loads is read in the same order as
web/index.html loads it. Every declaration that carries a colour (background,
border, colour, shadow, fill, colour tokens, ...) is replayed under
html[data-theme="dark"] with its colour converted to the dark palette from
DARK-THEME-GUIDE.md. Replaying all of them, in the original order and with
the original !important flags, keeps the site's cascade exactly as it is:
whichever rule wins in the light theme also wins in the dark one.

What is left alone: brand-coloured surfaces (mid-tone blues, status colours),
white text, images, the login screen and the start-up screen (see SKIP_*).
Hand-written fixes live in scripts/dark_theme_fixes.css and are appended last.
"""

import colorsys
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
OUT = WEB / "assets" / "dark-theme.css"
# The Screen Cast page shows the cast panel in a frame: a separate document
# with its own styles, so it gets its own dark stylesheet.
CAST = ROOT / "screen_copy_web" / "cast"
CAST_OUT = CAST / "dark-theme.css"
DARK = 'html[data-theme="dark"]'

# Selectors never themed: the login screen is already a dark video scene and
# the start-up screen must match the launcher's copy of it (which cannot know
# the theme). Their own stylesheets are skipped entirely.
SKIP_FILES = {"login.css", "splash.css"}
SKIP_SELECTOR = re.compile(r"#auth-screen|\.login-|#loading-screen|\.sp-|\.splash-")

# A light island: the Home welcome card (video panel, "Something wrong? Get the
# next step." and the "What do you need help with?" form) keeps its light look
# in the dark theme. Its rules are replayed with their light values, and the
# card resets the colour tokens to their light values (see light_island_tokens).
LIGHT_ISLAND_ROOT = "#hub-screen .hub-overview-layout"
LIGHT_ISLAND_MARK = re.compile(r"hub-overview-layout|hub-navika|home-navika|hub-welcome|home-conversation|"
                               r"home-prompt|home-quick|home-start-chat|home-video-sound|role-option|"
                               # The sidebar is white on blue in both themes: it keeps its whole light
                               # design (see the --sb-* tokens in dark_theme_fixes.css for its deeper blue).
                               r"#app-sidebar|\.side-(nav|brand|footer|usb|theme|library|status|role)|#sidebar-toggle")

# Every background, border and outline declaration is replayed, not only the
# colour ones: a replayed "background" shorthand resets background-clip, size
# and position, so those must be replayed after it in the same order too.
COLOUR_PROPS = re.compile(
    r"^(background(-[a-z-]+)?|-webkit-background-clip|border(-top|-right|-bottom|-left|-block|-inline)?(-color|-style|-width)?|"
    r"outline(-color|-style|-width|-offset)?|color|box-shadow|text-shadow|fill|stroke|caret-color|column-rule(-color)?|"
    r"text-decoration(-color)?|accent-color|scrollbar-color|-webkit-text-stroke(-color)?|"
    r"-webkit-text-fill-color|--[\w-]+)$")

HEX = r"#[0-9a-fA-F]{3,8}\b"
FUNC = r"rgba?\([^)]*\)|hsla?\([^)]*\)"
NAMED = {"white": "#ffffff", "black": "#000000", "whitesmoke": "#f5f5f5", "aliceblue": "#f0f8ff",
         "ghostwhite": "#f8f8ff", "snow": "#fffafa", "ivory": "#fffff0", "gainsboro": "#dcdcdc",
         "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3", "silver": "#c0c0c0", "gray": "#808080", "grey": "#808080"}
COLOUR = re.compile(rf"({HEX}|{FUNC}|\b(?:{'|'.join(NAMED)})\b)", re.I)


# ---------------------------------------------------------------- colour maths
def parse(text):
    t = text.lower()
    if t in NAMED:
        t = NAMED[t]
    if t.startswith("#"):
        h = t[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return r, g, b, a
    m = re.match(r"rgba?\(([^)]*)\)", t)
    if m:
        parts = [p for p in re.split(r"[\s,/]+", m.group(1).strip()) if p]
        if len(parts) < 3 or any("var(" in p for p in parts):
            return None
        def channel(p):
            return float(p[:-1]) * 2.55 if p.endswith("%") else float(p)
        r, g, b = (channel(p) for p in parts[:3])
        a = float(parts[3][:-1]) / 100 if len(parts) > 3 and parts[3].endswith("%") else float(parts[3]) if len(parts) > 3 else 1.0
        return r, g, b, a
    return None  # hsl() etc.: left as written


def fmt(r, g, b, a=1.0):
    r, g, b = (max(0, min(255, round(v))) for v in (r, g, b))
    if a >= 0.999:
        return f"#{r:02x}{g:02x}{b:02x}"
    return f"rgba({r},{g},{b},{round(a, 3)})"


def hls(r, g, b):
    return colorsys.rgb_to_hls(r / 255, g / 255, b / 255)


def from_hls(h, l, s, a=1.0):
    r, g, b = colorsys.hls_to_rgb(h, max(0, min(1, l)), max(0, min(1, s)))
    return fmt(r * 255, g * 255, b * 255, a)


def lum(r, g, b):
    def c(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * c(r) + 0.7152 * c(g) + 0.0722 * c(b)


# Exact palette from DARK-THEME-GUIDE.md, by role.
EXACT = {
    "bg": {"#ffffff": "#101a2c", "#fefefe": "#101a2c", "#fbfdff": "#101a2c", "#fcfdff": "#101a2c",
           "#f8fbff": "#131f33", "#f6faff": "#131f33", "#f7faff": "#131f33", "#f9fbff": "#131f33",
           "#f4f9ff": "#16243a", "#f5f9ff": "#16243a", "#f3f8ff": "#16243a", "#f2f7ff": "#0b1424",
           "#eef5ff": "#16243a", "#eaf2ff": "#1a2a44", "#eaf3ff": "#1a2a44", "#e9f1fc": "#0b1424",
           "#e6effb": "#1a2a44", "#e3efff": "#1b2d46", "#e4f0ff": "#1b2e46", "#edf2f8": "#1a2a44"},
    "text": {"#0d2a5c": "#e6eefc", "#082e75": "#cfe1ff", "#0a3a8f": "#cfe1ff", "#0b2a5b": "#e6eefc",
             "#5b7094": "#9db0cf", "#6b7fa3": "#8fa4c6", "#7b8fb0": "#8fa4c6", "#7d90b2": "#8fa4c6",
             "#8b9cb8": "#8fa4c6", "#0f62d8": "#63a4ff", "#2a8bff": "#6aaeff", "#0a56cf": "#63a4ff",
             "#15935f": "#4be0a0", "#e07b12": "#ffb35c", "#b45f06": "#f8b977", "#b86a00": "#f8c177",
             "#d02a22": "#ff8f88", "#e5342d": "#ff8f88", "#d64545": "#ff8f88", "#7a5bd0": "#b79bff"},
    "border": {"#dbe7f7": "#26384f", "#e8f0fb": "#26384f", "#c9dcf5": "#324967", "#cfe0f7": "#2f496a",
               "#a9c8f3": "#3d5a80", "#b8d3f6": "#2f496a", "#d6e4f5": "#26384f", "#e2ecf8": "#26384f",
               "#b9c9dc": "#324967", "#c7dcf3": "#324967"},
}
BRAND_KEEP = {"#0f62d8", "#2a8bff", "#0a56cf", "#1b7cf0", "#0f5fcf", "#3a96ff", "#0b5bd3"}


def map_bg(r, g, b, a):
    key = fmt(r, g, b)
    if a >= 0.999 and key in EXACT["bg"]:
        return EXACT["bg"][key]
    h, l, s = hls(r, g, b)
    if l >= 0.97 and s < 0.15 or (r >= 250 and g >= 250 and b >= 250):     # white glass / white
        return fmt(16, 26, 44, a) if a < 0.999 else "#101a2c"
    if l >= 0.86:                                                            # light tint
        blueish = 0.52 <= h <= 0.7 or s < 0.25
        if blueish:                                                          # neutral or blue tint: slate surfaces
            target = 0.12 + (1 - l) * 0.55                                   # 1.0->12%, 0.86->19.7%
            return from_hls(0.6, min(target, 0.2), 0.45, a)
        return from_hls(h, 0.19, min(s, 0.45) * 0.6, a)                      # coloured tint: same hue, dark
    if a < 0.999 and l < 0.2:                                                # dark scrim / glass: keep
        return fmt(r, g, b, a)
    return fmt(r, g, b, a)                                                   # brand and status fills: keep


def map_text(r, g, b, a):
    key = fmt(r, g, b)
    if key in EXACT["text"]:
        return EXACT["text"][key] if a >= 0.999 else fmt(*parse(EXACT["text"][key])[:3], a)
    h, l, s = hls(r, g, b)
    if l >= 0.8:                                                             # light text stays light
        return fmt(r, g, b, a)
    if l < 0.35:                                                             # dark ink -> light ink
        return ("#cfe1ff" if (0.55 <= h <= 0.7 and s > 0.6) else "#e6eefc") if a >= 0.999 else fmt(230, 238, 252, a)
    if s < 0.35:                                                             # greys -> light greys
        return from_hls(0.6, max(0.68, 1.15 - l), 0.3, a)
    return from_hls(h, max(l, 0.7), min(s, 0.9), a)                          # coloured text: lift for contrast


def map_border(r, g, b, a):
    key = fmt(r, g, b)
    if a >= 0.999 and key in EXACT["border"]:
        return EXACT["border"][key]
    h, l, s = hls(r, g, b)
    if l >= 0.97 and a < 0.999:                                              # white hairlines on glass
        return fmt(255, 255, 255, min(a, 0.12))
    if l >= 0.75:
        tinted = s > 0.4 and not (0.52 <= h <= 0.7)
        if tinted:
            return from_hls(h, 0.3, min(s, 0.5) * 0.6, a)
        return fmt(38, 56, 79, a) if l >= 0.86 else fmt(50, 73, 103, a)
    if l < 0.3 and s < 0.5:                                                  # dark borders -> light-ish lines
        return fmt(61, 90, 128, a)
    return fmt(r, g, b, a)


def map_shadow_colour(r, g, b, a, ring):
    h, l, s = hls(r, g, b)
    if ring:                                                                 # focus / outline rings keep their hue
        return fmt(r, g, b, min(0.5, a * 2)) if l < 0.97 else fmt(255, 255, 255, min(a, 0.12))
    if l >= 0.97:                                                            # white highlights / insets
        return fmt(255, 255, 255, min(a, 0.06))
    return fmt(0, 0, 0, min(0.85, max(0.45, a * 1.6)))                       # drop shadows -> black


def map_colour(text, role, ring=False):
    c = parse(text)
    if c is None:
        return text
    r, g, b, a = c
    if role == "keep":
        return text
    if role == "bg":
        return map_bg(r, g, b, a)
    if role == "text":
        return map_text(r, g, b, a)
    if role == "border":
        return map_border(r, g, b, a)
    if role == "shadow":
        return map_shadow_colour(r, g, b, a, ring)
    return text


def role_for(prop, value):
    p = prop.lower()
    if p.startswith("--"):
        n = p
        if re.search(r"ink|text|fg|title|heading|muted|label|navy", n):
            return "text"
        if re.search(r"line|border|outline|rule|divider|stroke", n):
            return "border"
        if re.search(r"shadow|glow", n):
            return "shadow"
        c = COLOUR.search(value)
        if not c:
            return None
        rgb = parse(c.group(0))
        if not rgb:
            return None
        l = hls(*rgb[:3])[1]
        return "bg" if l >= 0.75 else "text"  # dark and mid-tone (accent) tokens: lifted like text
    if p.startswith("background"):
        return "bg"
    if p.startswith(("border", "outline", "column-rule")):
        return "border"
    if p in ("box-shadow", "text-shadow"):
        return "shadow"
    if p == "scrollbar-color":
        return "scroll"
    return "text"   # color, fill, stroke, caret, decoration, text-stroke, accent


# Light values of accent tokens (dark and mid-tone colours such as --wp-blue,
# --wp-ink). In dark
# they are lifted for use as text; a fill (background) that uses one gets its
# original light value written out, so buttons and badges keep their brand
# colour behind white text.
ACCENTS = {}
ALIASES = {}  # --ss-blue: var(--wp-blue) -> resolved to --wp-blue's light value
DEFINITIONS = {}  # token -> [(page_wide, value), ...] in cascade order
PAGE_WIDE = re.compile(r"^(:root|html|body)(:is\([^)]*\))?$")


def collect_accents(css):
    for prelude, body in parse_blocks(css):
        if prelude.startswith("@media") or prelude.startswith("@supports"):
            collect_accents(body)
            continue
        if prelude.startswith("@"):
            continue
        page_wide = all(PAGE_WIDE.match(s.strip()) for s in split_top(prelude, ","))
        for prop, value in declarations(body):
            if prop.startswith("--"):
                DEFINITIONS.setdefault(prop, []).append((page_wide, re.sub(r"\s*!important$", "", value, flags=re.I)))


def token_light_value(defs):
    """The token's light value if it has exactly one, else None. Page-wide
    tokens take their last page-wide definition (the light one in effect);
    a token also set per element to something else has no single value (e.g.
    --c, green on one card and red on the next), so it is left to the mapping."""
    page = [v for g, v in defs if g]
    local = {v for g, v in defs if not g}
    if page:
        value = page[-1]
        return value if local <= {value} else None
    return next(iter(local)) if len(local) == 1 else None


def resolve_aliases():
    for name, defs in DEFINITIONS.items():
        value = token_light_value(defs)
        if value is None:
            continue
        rgb = parse(value) if COLOUR.fullmatch(value) else None
        alias = re.fullmatch(r"var\((--[\w-]+)\)", value)
        if rgb and rgb[3] >= 0.999 and hls(*rgb[:3])[1] < 0.75:  # dark and mid-tone colours
            ACCENTS[name] = value
        elif alias:
            ALIASES[name] = alias.group(1)
    for _ in range(5):  # aliases of aliases
        for name, target in ALIASES.items():
            if target in ACCENTS:
                ACCENTS[name] = ACCENTS[target]


def keep_accent_fills(value):
    return re.sub(r"var\((--[\w-]+)\)", lambda m: ACCENTS.get(m.group(1), m.group(0)), value)


URL = re.compile(r"url\((?:\"[^\"]*\"|'[^']*'|[^)]*)\)", re.I)


def map_value(prop, value):
    """Maps the colours in a value, never inside an image: url(...) contents
    (e.g. an icon drawn as an inline SVG with stroke='black') are held aside,
    since a '#' written into a data URL would break the image."""
    held = []

    def hold(m):
        held.append(m.group(0))
        return f"\0{len(held) - 1}\0"
    mapped = map_value_outside_urls(prop, URL.sub(hold, value))
    return re.sub(r"\0(\d+)\0", lambda m: held[int(m.group(1))], mapped)


def map_value_outside_urls(prop, value):
    role = role_for(prop, value)
    if role == "bg" and not prop.startswith("--"):
        value = keep_accent_fills(value)
    if role is None:
        return value
    if role == "scroll":
        return "#2a3d5a transparent"
    if role == "shadow":
        out = []
        for part in split_top(value, ","):
            nums = re.findall(r"-?[\d.]+px|\b0\b", part)
            ring = "inset" not in part and len(nums) >= 4 and all(float(n.replace("px", "")) == 0 for n in nums[:3])
            out.append(COLOUR.sub(lambda m: map_colour(m.group(0), "shadow", ring), part))
        return ",".join(out)
    return COLOUR.sub(lambda m: map_colour(m.group(0), role), value)


def split_top(text, sep):
    depth, cur, out = 0, "", []
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


# ---------------------------------------------------------------- CSS parsing
def strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def parse_blocks(css):
    """Yields (prelude, body) pairs at one nesting level."""
    i, n = 0, len(css)
    while i < n:
        j = css.find("{", i)
        if j < 0:
            return
        prelude = css[i:j].strip()
        depth, k = 1, j + 1
        while k < n and depth:
            if css[k] == "{":
                depth += 1
            elif css[k] == "}":
                depth -= 1
            k += 1
        yield prelude.split(";")[-1].strip(), css[j + 1:k - 1]
        i = k


def declarations(body):
    for decl in split_top(body, ";"):
        if ":" not in decl:
            continue
        prop, value = decl.split(":", 1)
        prop, value = prop.strip(), value.strip()
        if prop and value:
            yield prop, value


def dark_selector(sel):
    sel = sel.strip()
    if SKIP_SELECTOR.search(sel):
        return None
    m = re.match(r"^(:root|html)\b", sel)
    if m:
        return DARK + sel[m.end():]
    return DARK + " " + sel


def convert(css, out, indent=""):
    for prelude, body in parse_blocks(css):
        if prelude.startswith("@media") or prelude.startswith("@supports"):
            inner = []
            convert(body, inner, indent + " ")
            if inner:
                out.append(f"{indent}{prelude}{{\n" + "\n".join(inner) + f"\n{indent}}}")
            continue
        if prelude.startswith("@"):
            continue  # @keyframes, @font-face: left as they are
        parts = [s.strip() for s in split_top(prelude, ",")]
        # Rules about the light island are replayed too, at the same place in
        # the cascade, but with their light values.
        for group, keep_light in (([s for s in parts if not LIGHT_ISLAND_MARK.search(s)], False),
                                  ([s for s in parts if LIGHT_ISLAND_MARK.search(s)], True)):
            selectors = [s for s in (dark_selector(s) for s in group) if s]
            if not selectors:
                continue
            decls = []
            # A fill from a per-element token (no single light value, e.g. --c)
            # is lifted to a light shade in dark, so white text on it turns dark.
            fill = next((v for p, v in declarations(body) if p.lower() in ("background", "background-color")), "")
            per_element_fill = not keep_light and any(
                len({v for g, v in DEFINITIONS.get(t, []) if not g}) > 1 for t in re.findall(r"var\((--[\w-]+)\)", fill))
            for prop, value in declarations(body):
                if not COLOUR_PROPS.match(prop.lower()):
                    continue
                important = value.lower().endswith("!important")
                raw = re.sub(r"\s*!important$", "", value, flags=re.I)
                new = raw if keep_light else map_value(prop, raw)
                if per_element_fill and prop.lower() == "color" and raw.lower() in ("#fff", "#ffffff", "white"):
                    new = "#0b1424"
                decls.append(f"{prop}:{new}{' !important' if important else ''}")
            if decls:
                out.append(f"{indent}{','.join(selectors)}{{{';'.join(decls)}}}")


def cast_sources():
    html = (CAST / "index.html").read_text(encoding="utf-8")
    yield "screen_copy_web/cast/index.html <style>", re.search(r"<style>(.*?)</style>", html, re.S).group(1)


def sources():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    style = re.search(r"<style>(.*?)</style>", html, re.S)
    yield "index.html <style>", style.group(1)
    for href in re.findall(r'<link rel="stylesheet" href="/static/([^"?]+\.css)', html):
        if Path(href).name in SKIP_FILES or href.endswith("dark-theme.css"):
            continue
        yield href, (WEB / href).read_text(encoding="utf-8")


HEADER = """/* NAVIKA dark theme. GENERATED by scripts/make_dark_theme.py from the
   site's own stylesheets: do not edit by hand. Put fixes in
   scripts/dark_theme_fixes.css (or change the light stylesheets) and run
   python scripts/make_dark_theme.py
   Active only when <html data-theme="dark">; the light theme is unaffected. */
"""

TOKENS = """
/* ---- Tokens (DARK-THEME-GUIDE.md) ---- */
html[data-theme="dark"]{color-scheme:dark;
 --surface-0:#0a1322;--surface-1:#101a2c;--surface-2:#131f33;--surface-3:#16243a;--surface-4:#1a2a44;
 --dk-ink:#e6eefc;--dk-muted:#9db0cf;--dk-line:#26384f;--dk-navy:#cfe1ff;--dk-blue:#3d8bfd;--dk-blue-2:#4aa0ff;
 --chart-empty:#26384f}
html[data-theme="dark"] ::placeholder{color:#6f84a8}
html[data-theme="dark"] ::selection{background:rgba(61,139,253,.4)}
html[data-theme="dark"] *{scrollbar-color:#2a3d5a transparent}
"""


def light_island_tokens(source_list):
    """The light values of the page-wide colour tokens, set on the island root
    so everything inside it that uses a token gets its light colour."""
    scope = re.compile(r"^(:root|html|body)(:is\([^)]*\))?$|^#hub-screen$")
    tokens = {}

    def walk(css):
        for prelude, body in parse_blocks(css):
            if prelude.startswith("@"):
                continue  # media-dependent token values are not reset
            if any(scope.match(s.strip()) for s in split_top(prelude, ",")):
                for prop, value in declarations(body):
                    if prop.startswith("--") and COLOUR.search(value) or prop.startswith("--") and "var(" in value:
                        tokens[prop] = re.sub(r"\s*!important$", "", value, flags=re.I)

    for _, css in source_list():
        walk(strip_comments(css))
    body = ";".join(f"{k}:{v}" for k, v in tokens.items())
    # The card's base text colour is inherited from a page-wide rule; pin its light value.
    return f"{DARK} {LIGHT_ISLAND_ROOT}{{color-scheme:light;color:#101828;{body}}}"


def build(source_list, out_path, fixes_name):
    ACCENTS.clear()
    ALIASES.clear()
    DEFINITIONS.clear()
    for _, css in source_list():
        collect_accents(strip_comments(css))
    resolve_aliases()
    out = [HEADER, TOKENS]
    for name, css in source_list():
        rules = []
        convert(strip_comments(css), rules)
        out.append(f"\n/* ==== from {name} ({len(rules)} rules) ==== */")
        out.extend(rules)
    if source_list is sources:
        out.append("\n/* ==== light island: the Home welcome card keeps its light look ==== */")
        out.append(light_island_tokens(source_list))
    fixes = Path(__file__).with_name(fixes_name)
    if fixes.exists():
        out.append(f"\n/* ==== hand-written fixes: scripts/{fixes_name} ==== */")
        out.append(fixes.read_text(encoding="utf-8"))
    out_path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out_path.relative_to(ROOT)} ({out_path.stat().st_size // 1024} KB)")


def main():
    build(sources, OUT, "dark_theme_fixes.css")
    build(cast_sources, CAST_OUT, "dark_theme_cast_fixes.css")


if __name__ == "__main__":
    sys.exit(main())
