"""Optional real-browser acceptance of generated assets at GitHub-like widths.

Requires requirements-preview.txt and `playwright install --with-deps chromium`.
Serve the repository root locally before running this module.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]


async def main() -> None:
    async with async_playwright() as tool:
        browser = await tool.chromium.launch()
        results = []
        for width, theme in ((1100, "dark"), (1100, "light"), (390, "dark"), (390, "light"), (320, "light")):
            context = await browser.new_context(viewport={"width": width, "height": 900},
                                                 device_scale_factor=1, color_scheme=theme)
            page = await context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto("http://127.0.0.1:8765/preview/index.html", wait_until="networkidle")
            if width < 600:
                await page.get_by_role("button", name="Mobile", exact=True).click()
            if theme == "light":
                await page.get_by_role("button", name="Light", exact=True).click()
            await page.wait_for_load_state("networkidle")
            await page.locator("summary").click()
            await page.wait_for_load_state("networkidle")
            inspection = await page.evaluate('''() => ({
              width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth,
              broken:[...document.images].filter(i=>!i.complete||!i.naturalWidth).map(i=>i.getAttribute('src')),
              imageSources:[...document.images].map(i=>i.currentSrc),
              mainWidth:document.querySelector('main').getBoundingClientRect().width
            })''')
            assert inspection["width"] == width, inspection
            assert not inspection["overflow"], inspection
            assert not inspection["broken"], inspection
            assert any(f"dashboard-{theme}.webp" in url for url in inspection["imageSources"]), inspection
            assert any(f"assets/{theme}/hero{'-mobile' if width<600 else ''}.svg" in url
                       for url in inspection["imageSources"]), inspection
            # A paused SVG must stay a valid image, and never convert the WebP to SVG.
            await page.get_by_role("button", name="Pause motion", exact=True).click()
            await page.wait_for_function("[...document.querySelectorAll('picture img')].filter(i=>i.dataset.original.endsWith('.svg')).every(i=>i.currentSrc.startsWith('blob:')&&i.complete&&i.naturalWidth>0)")
            assert not await page.evaluate("[...document.images].some(i=>!i.complete||!i.naturalWidth)")
            filename = f"{'mobile' if width<600 else 'desktop'}-{theme}{'-320' if width==320 else ''}.png"
            await page.evaluate("window.scrollTo(0,0)")
            await page.screenshot(path=str(ROOT / "preview" / filename), full_page=True)
            await page.emulate_media(reduced_motion="reduce")
            # Check one SVG as a document: every actual text box stays inside the canvas.
            svg_page = await context.new_page()
            await svg_page.goto(f"http://127.0.0.1:8765/assets/{theme}/hero{'-mobile' if width<600 else ''}.svg")
            assert await svg_page.evaluate("getComputedStyle(document.querySelector('.signal')).animationName") == "travel"
            await svg_page.emulate_media(reduced_motion="reduce")
            svg_info = await svg_page.evaluate('''() => ({
              animation:getComputedStyle(document.querySelector('.signal')||document.documentElement).animationName,
              overflow:[...document.querySelectorAll('text')].filter(t=>{const b=t.getBBox(),v=document.documentElement.viewBox.baseVal;return b.x<0||b.x+b.width>v.width||b.y<0||b.y+b.height>v.height}).map(t=>t.textContent)
            })''')
            assert not svg_info["overflow"], svg_info
            assert svg_info["animation"] == "none", svg_info
            assert not errors, errors
            results.append({"viewport": width, "theme": theme, "horizontal_overflow": False,
                            "broken_images": 0, "console_errors": errors,
                            "screenshot": filename, "svg_text_overflow": svg_info["overflow"]})
            await context.close()
        await browser.close()
        (ROOT / "preview" / "review.json").write_text(json.dumps(results, indent=2) + "\n")
        print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
