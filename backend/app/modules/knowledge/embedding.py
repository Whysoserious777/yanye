import json
import math
import os
from urllib.request import ProxyHandler, Request, build_opener

MODEL = "qwen3-embedding:0.6b"
DIGEST = os.getenv(
    "EMBEDDING_DIGEST",
    "ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d",
)
URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
DIM = 1024
BATCH = 8


def request(path, body=None):
    req = Request(
        URL + "/api/" + path,
        data=json.dumps(body).encode() if body else None,
        headers={"Content-Type": "application/json"},
    )
    with build_opener(ProxyHandler({})).open(req, timeout=45) as reply:
        return json.load(reply)


def embed(texts):
    if not any(
        m["name"] == MODEL and m["digest"] == DIGEST for m in request("tags")["models"]
    ):
        raise ValueError("向量模型版本不匹配")
    vectors = request("embed", {"model": MODEL, "input": texts, "truncate": False})[
        "embeddings"
    ]
    if len(vectors) != len(texts):
        raise ValueError("向量数量错误")
    result = []
    for v in vectors:
        norm = math.hypot(*v)
        if len(v) != DIM or not math.isfinite(norm) or norm == 0:
            raise ValueError("向量无效")
        result.append([x / norm for x in v])
    return result


def rank(query, items):
    q = embed([query])[0]
    scores = []
    for i in range(0, len(items), BATCH):
        texts = [
            (hit.title + "\n" + (hit.abstract or ""))[:4000]
            for hit in items[i : i + BATCH]
        ]
        scores.extend(math.sumprod(q, v) for v in embed(texts))
    return sorted(range(len(items)), key=scores.__getitem__, reverse=True)
