from fastapi import FastAPI

app = FastAPI(title="Literature Monitoring API")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
