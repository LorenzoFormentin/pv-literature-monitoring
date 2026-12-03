# The official Crawl4AI image brings Python 3.12, the headless browser, crawl4ai, FastAPI, uvicorn
# and httpx. pyproject.toml pins the same versions of the ones the tests need. Its own API server
# is not started.
FROM unclecode/crawl4ai:0.9.6

WORKDIR /srv
COPY scraper ./scraper
ENV PYTHONUNBUFFERED=1
ENTRYPOINT []
CMD ["uvicorn", "scraper.main:app", "--host", "0.0.0.0", "--port", "8001"]
