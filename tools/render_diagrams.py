"""Render docs/diagrams/*.mmd to docs/images/*.svg and *.png with Mermaid in headless Chromium.

    pip install playwright && playwright install chromium
    python tools/render_diagrams.py                      # uses Mermaid from the jsDelivr CDN
    python tools/render_diagrams.py --mermaid-js path/to/mermaid.min.js   # offline
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "docs" / "diagrams", ROOT / "docs" / "images"
CDN = "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"
THEME = {"theme": "base", "themeVariables": {
    "fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "fontSize": "15px",
    "primaryColor": "#f8fafc", "primaryBorderColor": "#94a3b8", "primaryTextColor": "#0f172a",
    "lineColor": "#64748b", "clusterBkg": "#fbfcfd", "clusterBorder": "#cbd5e1",
    "actorBkg": "#e8f4ee", "actorBorder": "#0b6e4f", "noteBkgColor": "#fffaeb", "noteBorderColor": "#b54708"},
    "flowchart": {"curve": "basis", "padding": 12}, "securityLevel": "strict"}


async def main(js: str | None) -> None:
    from playwright.async_api import async_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    script = f"<script>{Path(js).read_text(encoding='utf-8')}</script>" if js else f'<script src="{CDN}"></script>'
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(device_scale_factor=2, viewport={"width": 2400, "height": 1400})
        await page.set_content(f"<html><body style='margin:0;background:#fff'>{script}<div id='c'></div></body></html>")
        await page.evaluate(f"mermaid.initialize(Object.assign({json.dumps(THEME)}, {{startOnLoad:false}}))")
        for f in sorted(SRC.glob("*.mmd")):
            svg = await page.evaluate("async (src) => (await mermaid.render('d' + Date.now(), src)).svg", f.read_text(encoding="utf-8"))
            (OUT / f"{f.stem}.svg").write_text(svg, encoding="utf-8")
            await page.evaluate("""(s) => {
                const c = document.getElementById('c'); c.innerHTML = s; c.style.padding = '24px'; c.style.display = 'inline-block';
                const el = c.querySelector('svg'); const mw = parseFloat(el.style.maxWidth || el.getAttribute('width'));
                el.style.maxWidth = 'none'; el.setAttribute('width', mw); el.style.width = mw + 'px';
            }""", svg)
            await page.locator("#c").screenshot(path=str(OUT / f"{f.stem}.png"))
            print("rendered", f.stem)
        await browser.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mermaid-js")
    asyncio.run(main(ap.parse_args().mermaid_js))
