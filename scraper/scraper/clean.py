"""Markdown of a web page without its menus and other chrome. The original HTML is stored as it
is, so nothing is lost for good; when in doubt text is kept: a missed case costs more than noise."""

from typing import Any

# Only what HTML itself marks as not being the content. "form" and "header" are not listed: some
# sites wrap the whole page in a form, and article titles live in a header element.
EXCLUDED_TAGS = ["nav", "footer", "aside"]
EXCLUDED_SELECTOR = ",".join(
    f"[role={role}]"
    for role in ("banner", "navigation", "complementary", "contentinfo", "search", "dialog")
)
MAIN_SELECTORS = ["main", "[role=main]"]
# The main element is trusted only if it holds at least this share of the cleaned page.
MIN_MAIN_SHARE = 0.5


def choose(main: str, page: str) -> str:
    main, page = main.strip(), page.strip()
    return main if main and len(main) >= MIN_MAIN_SHARE * len(page) else page


async def to_markdown(crawler: Any, html: str) -> str:
    """crawler: a running crawl4ai AsyncWebCrawler. The HTML is processed locally, no request."""
    # Imported here: only the container has crawl4ai.
    from crawl4ai import CacheMode, CrawlerRunConfig, DefaultMarkdownGenerator

    async def convert(**target: Any) -> str:
        config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            excluded_tags=EXCLUDED_TAGS,
            excluded_selector=EXCLUDED_SELECTOR,
            markdown_generator=DefaultMarkdownGenerator(
                options={"ignore_links": True, "ignore_images": True}
            ),
            verbose=False,
            **target,
        )
        result = await crawler.arun(url="raw:" + html, config=config)
        return str(result.markdown) if result.success else ""

    return choose(await convert(target_elements=MAIN_SELECTORS), await convert())
