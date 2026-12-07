"""Qdrant vector indexing and exact article comparison."""

from collections.abc import Iterator
from contextlib import contextmanager
from copy import copy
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
        self._read_http: httpx.Client | None = None
        self._collection: Collection = "articles"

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
        except (KeyError, TypeError, ValueError, OverflowError):
            raise QdrantError("qdrant_invalid_response") from None

    @contextmanager
    def reader(self, collection: Collection) -> Iterator["QdrantClient"]:
        with httpx.Client(
            base_url=self.url, timeout=5, transport=self.transport, trust_env=False
        ) as client:
            reader = copy(self)
            reader._read_http = client
            reader._collection = collection
            yield reader

    def article_reader(self):
        return self.reader("articles")

    def article_vector(self, point_id: int, revision: str) -> list[float]:
        return self.vector(point_id, revision)

    def vector(self, point_id: int, revision: str) -> list[float]:
        collection = self._read("get", "", None)
        try:
            vectors = collection["config"]["params"]["vectors"]
        except (KeyError, TypeError):
            raise QdrantError("qdrant_invalid_response") from None
        if not isinstance(vectors, dict) or (
            vectors.get("size") != self.dimensions or vectors.get("distance") != "Cosine"
        ):
            raise QdrantError("vector_profile_incompatible")
        point = self._read("get", f"/points/{point_id}?with_vector=true", None)
        if point is None:
            raise QdrantError("point_missing")
        if (
            not isinstance(point, dict)
            or type(point.get("id")) is not int
            or point["id"] != point_id
        ):
            raise QdrantError("qdrant_invalid_response")
        payload = point.get("payload")
        if not isinstance(payload, dict) or payload.get("vector_revision") != revision:
            raise QdrantError("point_revision_mismatch")
        vector = point.get("vector")
        if (
            not isinstance(vector, list)
            or len(vector) != self.dimensions
            or not all(
                type(value) in (float, int) and -1.000001 <= value <= 1.000001 for value in vector
            )
            or not any(vector)
        ):
            raise QdrantError("qdrant_invalid_response")
        return vector

    def article_scores(
        self, point_id: int, vector: list[float], targets: dict[int, str]
    ) -> tuple[dict[int, float], set[str]]:
        scores, anomalies = self.scores(point_id, vector, targets)
        return {key: max(-1.0, min(1.0, score)) for key, score in scores.items()}, anomalies

    def scores(
        self, point_id: int, vector: list[float], targets: dict[int, str]
    ) -> tuple[dict[int, float], set[str]]:
        result = self._read(
            "post",
            "/points/query",
            {
                "query": vector,
                "filter": {
                    "must": [{"has_id": list(targets)}],
                    "must_not": [{"has_id": [point_id]}],
                },
                "params": {"exact": True, "quantization": {"ignore": True}},
                "limit": len(targets),
                "with_payload": ["vector_revision"],
            },
        )
        if not isinstance(result, dict) or not isinstance(result.get("points"), list):
            raise QdrantError("qdrant_invalid_response")
        scores: dict[int, float] = {}
        anomalies: set[str] = set()
        seen: set[int] = set()
        for hit in result["points"]:
            if not isinstance(hit, dict):
                anomalies.add("qdrant_invalid_response")
                continue
            key, score, payload = hit.get("id"), hit.get("score"), hit.get("payload")
            if type(key) is not int or key == point_id or key not in targets:
                anomalies.add("qdrant_unexpected_point")
                continue
            if key in seen:
                anomalies.add("qdrant_unexpected_point")
                scores.pop(key, None)
                continue
            seen.add(key)
            if not isinstance(payload, dict) or payload.get("vector_revision") != targets[key]:
                anomalies.add("point_revision_mismatch")
            elif type(score) not in (int, float) or not -1.000001 <= score <= 1.000001:
                anomalies.add("qdrant_invalid_response")
            else:
                scores[key] = score
        if targets.keys() - seen:
            anomalies.add("point_missing")
        return scores, anomalies

    def _read(self, method: str, suffix: str, body: dict | None) -> object:
        if self._read_http is None:
            with self.reader(self._collection) as reader:
                return reader._read(method, suffix, body)
        try:
            response = self._read_http.request(
                method, f"/collections/{self._collection}{suffix}", json=body
            )
            if response.status_code == 404:
                raise QdrantError("point_missing")
            response.raise_for_status()
            result = response.json()
            if result["status"] != "ok":
                raise QdrantError("qdrant_invalid_response")
            return result["result"]
        except httpx.HTTPStatusError as error:
            raise QdrantError(f"qdrant_http_{error.response.status_code}") from None
        except (httpx.RequestError, httpx.InvalidURL):
            raise QdrantError("qdrant_unavailable") from None
        except (KeyError, TypeError, ValueError, OverflowError):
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
