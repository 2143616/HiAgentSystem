import logging
from typing import List, Optional, Dict, Any

import requests


class HttpEmbeddingClient:
    def __init__(self, service_url: str, timeout_sec: float = 20.0):
        self.service_url = str(service_url or "").rstrip("/")
        self.endpoint = f"{self.service_url}/embeddings"
        self.timeout_sec = float(timeout_sec or 20.0)
        self.logger = logging.getLogger(self.__class__.__name__)

    def embed_query(self, text: str) -> List[float]:
        return self.embed_documents([text])[0]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        resp = requests.post(
            self.endpoint,
            json={"texts": list(texts or [])},
            timeout=self.timeout_sec,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["vectors"]


class HttpRerankClient:
    def __init__(self, service_url: str, timeout_sec: float = 20.0):
        self.service_url = str(service_url or "").rstrip("/")
        self.endpoint = f"{self.service_url}/rerank"
        self.timeout_sec = float(timeout_sec or 20.0)
        self.logger = logging.getLogger(self.__class__.__name__)

    def rerank(self, query: str, candidates: List[str], top_k: Optional[int] = None) -> List[Dict[str, Any]]:
        payload: Dict[str, Any] = {"query": query, "candidates": list(candidates or [])}
        if isinstance(top_k, int):
            payload["top_k"] = top_k
        resp = requests.post(self.endpoint, json=payload, timeout=self.timeout_sec)
        resp.raise_for_status()
        data = resp.json()
        return data["order"]
