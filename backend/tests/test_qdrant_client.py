import httpx
import pytest

from app.qdrant_client import QdrantClient, QdrantError


@pytest.mark.parametrize(
    ("size", "vector", "status", "error"),
    [
        (2, [1.0, 0.0], "acknowledged", "upsert_not_confirmed"),
        (3, [1.0, 0.0], "completed", "incompatible_collection"),
        (2, [float("nan"), 1.0], "completed", "invalid_vector"),
        (2, [1.0], "completed", "invalid_vector"),
    ],
)
def test_unconfirmed_or_invalid_point_is_rejected(
    size: int, vector: list[float], status: str, error: str
) -> None:
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request.method)
        if request.method == "GET":
            vectors = {"size": size, "distance": "Cosine"}
            return httpx.Response(
                200, json={"result": {"config": {"params": {"vectors": vectors}}}}
            )
        assert request.url.params["wait"] == "true"
        return httpx.Response(200, json={"status": "ok", "result": {"status": status}})

    client = QdrantClient("http://qdrant.test", 2, transport=httpx.MockTransport(respond))
    with pytest.raises(QdrantError, match=f"^{error}$"):
        client.upsert("articles", 1, vector, {})
    if error == "invalid_vector":
        assert requests == []
    elif error == "incompatible_collection":
        assert requests == ["GET"]
    else:
        assert requests == ["GET", "PUT"]
