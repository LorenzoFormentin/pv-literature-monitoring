"""The small Qdrant REST surface used by T20."""

from math import isfinite
from typing import Literal

import httpx
from pydantic import JsonValue

Collection = Literal["articles", "cases"]


class QdrantError(Exception):
    """Fixed diagnostic codes safe to keep in the job and audit trail."""


class QdrantClient:
    def __init__(
        self, url: str, dimensions: int, *, transport: httpx.BaseTransport | None = None
    ) -> None:
        self.url = url
        self.dimensions = dimensions
        self.transport = transport

    def upsert(
        self,
        collection: Collection,
        point_id: int,
        vector: list[float],
        payload: dict[str, JsonValue],
    ) -> None:
        if len(vector) != self.dimensions or not all(isfinite(value) for value in vector):
            raise QdrantError("invalid_vector")
        if not any(vector):
            raise QdrantError("invalid_vector")
        path = f"/collections/{collection}"
        try:
            with httpx.Client(
                base_url=self.url, timeout=5, transport=self.transport, trust_env=False
            ) as client:
                self._ensure_collection(client, path)
                response = client.put(
                    f"{path}/points",
                    params={"wait": "true"},
                    json={"points": [{"id": point_id, "vector": vector, "payload": payload}]},
                )
                response.raise_for_status()
                result = response.json()
                if result["status"] != "ok" or result["result"]["status"] != "completed":
                    raise QdrantError("upsert_not_confirmed")
        except httpx.HTTPStatusError as error:
            raise QdrantError(f"qdrant_http_{error.response.status_code}") from None
        except (httpx.RequestError, httpx.InvalidURL):
            raise QdrantError("qdrant_unavailable") from None
        except (KeyError, TypeError, ValueError):
            raise QdrantError("qdrant_invalid_response") from None

    def _ensure_collection(self, client: httpx.Client, path: str) -> None:
        response = client.get(path)
        if response.status_code == 404:
            created = client.put(
                path, json={"vectors": {"size": self.dimensions, "distance": "Cosine"}}
            )
            # Other workers may create the same collection between GET and PUT.
            if created.status_code not in (400, 409):
                created.raise_for_status()
            response = client.get(path)
        response.raise_for_status()
        vectors = response.json()["result"]["config"]["params"]["vectors"]
        if not isinstance(vectors, dict) or (
            vectors.get("size") != self.dimensions or vectors.get("distance") != "Cosine"
        ):
            raise QdrantError("incompatible_collection")
