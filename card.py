"""Render a post as a 1080x1350 PNG card (Hebrew, RTL) with Playwright."""
import base64
import html
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

FONTS = Path(__file__).parent / "assets" / "fonts"
WIDTH, HEIGHT = 1080, 1350
CHANNEL = "t.me/ai_ivrit"


def _font_faces() -> str:
    rules = []
    for weight in (400, 700, 800):
        for subset, rng in (
            ("hebrew", "U+0307-0308, U+0590-05FF, U+200C-2010, U+20AA, U+25CC, U+FB1D-FB4F"),
            ("latin", "U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+2000-206F, U+2122, U+2212"),
        ):
            data = base64.b64encode((FONTS / f"heebo-{subset}-{weight}-normal.woff2").read_bytes()).decode()
            src = f"data:font/woff2;base64,{data}"
            rules.append(
                f"@font-face{{font-family:Heebo;font-weight:{weight};"
                f"src:url('{src}') format('woff2');unicode-range:{rng};}}"
            )
    return "\n".join(rules)


TEMPLATE = """<!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><style>
{fonts}
*{{box-sizing:border-box;margin:0;padding:0}}
html{{font-size:{base}px}}
body{{width:{w}px;height:{h}px;font-family:Heebo,sans-serif;color:#F4F6FB;
  background:#0B1020;overflow:hidden;position:relative}}
.bg{{position:absolute;inset:0;overflow:hidden}}
.glow1{{position:absolute;width:900px;height:900px;border-radius:50%;
  background:radial-gradient(circle,rgba(124,92,255,.35),transparent 65%);top:-380px;left:-300px}}
.glow2{{position:absolute;width:800px;height:800px;border-radius:50%;
  background:radial-gradient(circle,rgba(34,211,238,.22),transparent 65%);bottom:-380px;right:-280px}}
.wrap{{position:relative;height:100%;padding:80px 84px 70px;display:flex;flex-direction:column}}
.top{{display:flex;justify-content:space-between;align-items:center}}
.pill{{font-size:1.6rem;font-weight:700;padding:.5rem 1.4rem;border-radius:999px;
  background:rgba(124,92,255,.18);border:2px solid rgba(124,92,255,.55);color:#C9BEFF}}
.logo{{font-size:2.4rem;font-weight:800;letter-spacing:.02em;direction:ltr;
  background:linear-gradient(90deg,#22D3EE,#7C5CFF);-webkit-background-clip:text;color:transparent}}
h1{{font-size:4.6rem;font-weight:800;line-height:1.15;margin-top:3.2rem}}
.sub{{font-size:2.25rem;font-weight:400;line-height:1.45;color:#B7C0D8;margin-top:1.4rem}}
.points{{margin-top:3rem;display:flex;flex-direction:column;gap:1.3rem}}
.pt{{display:flex;gap:1.4rem;align-items:flex-start;background:rgba(255,255,255,.05);
  border:1.5px solid rgba(255,255,255,.09);border-radius:26px;padding:1.5rem 1.7rem}}
.num{{flex:none;width:3.2rem;height:3.2rem;border-radius:50%;display:grid;place-items:center;
  font-size:1.7rem;font-weight:800;color:#0B1020;background:linear-gradient(135deg,#22D3EE,#7C5CFF)}}
.pt p{{font-size:2.1rem;line-height:1.4;font-weight:400;padding-top:.15rem}}
.tip{{margin-top:auto;border-radius:28px;padding:1.8rem 2rem;
  background:linear-gradient(135deg,rgba(34,211,238,.16),rgba(124,92,255,.16));
  border:2px solid rgba(34,211,238,.45)}}
.tip b{{display:block;font-size:1.7rem;font-weight:800;color:#67E8F9;margin-bottom:.5rem}}
.tip p{{font-size:2.1rem;line-height:1.4}}
.foot{{margin-top:2rem;display:flex;justify-content:space-between;align-items:center;
  font-size:1.6rem;color:#8A94B0}}
.foot span:first-child{{direction:ltr}}
</style></head><body>
<div class="bg"><div class="glow1"></div><div class="glow2"></div></div>
<div class="wrap">
  <div class="top"><div class="pill">{label}</div><div class="logo">AI</div></div>
  <h1>{title}</h1>
  <div class="sub">{subtitle}</div>
  <div class="points">{points}</div>
  <div class="tip"><b>{tip_label}</b><p>{tip}</p></div>
  <div class="foot"><span>{channel}</span><span>כל יום פוסט חדש</span></div>
</div></body></html>"""


LATIN_RUN = re.compile(r"[A-Za-z][A-Za-z0-9.+#_]*[A-Za-z0-9+#]|[A-Za-z]")


def e(text: str) -> str:
    """HTML-escape and isolate English words so mixed Hebrew/English keeps its order."""
    out, last = [], 0
    for m in LATIN_RUN.finditer(text):
        out.append(html.escape(text[last:m.start()]))
        out.append(f'<bdi dir="ltr">{html.escape(m.group())}</bdi>')
        last = m.end()
    out.append(html.escape(text[last:]))
    return "".join(out)


def build_html(data: dict, base: int = 16) -> str:
    points = "".join(
        f'<div class="pt"><div class="num">{i}</div><p>{e(p)}</p></div>'
        for i, p in enumerate(data["points"][:3], 1)
    )
    return TEMPLATE.format(
        fonts=_font_faces(), base=base, w=WIDTH, h=HEIGHT,
        label=e(data.get("label", "AI למתחילים")),
        title=e(data["title"]), subtitle=e(data["subtitle"]),
        points=points, tip=e(data["tip"]), channel=CHANNEL,
        tip_label=e(data.get("tip_label", "הטיפ להיום")),
    )


def render_card(data: dict, out_path: str) -> str:
    """Render to PNG, shrinking the base font until the content fits."""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1)
        for base in (16, 15, 14, 13, 12):
            page.set_content(build_html(data, base), wait_until="load")
            page.evaluate("document.fonts.ready")
            fits = page.evaluate(
                "() => { const w=document.querySelector('.wrap');"
                " const t=document.querySelector('.tip'), pts=document.querySelector('.points');"
                " return w.scrollHeight <= w.clientHeight + 1 &&"
                " pts.getBoundingClientRect().bottom + 24 <= t.getBoundingClientRect().top; }"
            )
            if fits:
                break
        page.screenshot(path=out_path, full_page=False, clip={"x": 0, "y": 0, "width": WIDTH, "height": HEIGHT})
        browser.close()
    return out_path


if __name__ == "__main__":
    sample = {
        "title": "מה זה פרומפט, ואיך כותבים אחד טוב?",
        "subtitle": "פרומפט הוא ההוראה שאתם כותבים לבינה המלאכותית. ככל שהיא ברורה יותר, התשובה טובה יותר",
        "points": [
            "תגידו מה אתם רוצים לקבל, לא רק על מה לדבר",
            "תוסיפו פרטים חשובים כמו כמות, אורך או קהל יעד",
            "לא אהבתם את התשובה? תבקשו לתקן, זה חלק מהשיחה",
        ],
        "tip": "במקום ״תן לי רעיון לארוחת ערב״ נסו ״תן לי 3 רעיונות לארוחה מהירה לארבעה, בלי בשר, עד 20 דקות״",
    }
    print(render_card(sample, "sample_card.png"))
