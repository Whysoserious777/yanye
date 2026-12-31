import json
import os
from functools import lru_cache

from .embedding import DIGEST, DIM

NAME = "thesis_chunks_v1"


class IncompleteIndex(ValueError):
    """向量条数和关系库中的断点不一致。"""


@lru_cache(maxsize=1)
def client():
    from pymilvus import MilvusClient

    return MilvusClient(
        uri=os.getenv("MILVUS_URI", "http://127.0.0.1:19530"),
        token=os.getenv("MILVUS_TOKEN", ""),
        timeout=8,
    )


def ensure():
    from pymilvus import DataType, Function, FunctionType

    db = client()
    if not db.has_collection(NAME, timeout=10):
        schema = db.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("child_id", DataType.VARCHAR, max_length=64, is_primary=True)
        for field in ("owner_id", "version_id", "run_id", "model_digest"):
            schema.add_field(field, DataType.VARCHAR, max_length=64)
        schema.add_field(
            "body",
            DataType.VARCHAR,
            max_length=4096,
            enable_analyzer=True,
            analyzer_params={"tokenizer": "jieba", "filter": ["lowercase"]},
        )
        schema.add_field("dense", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
        schema.add_function(
            Function(
                name="lexical",
                function_type=FunctionType.BM25,
                input_field_names=["body"],
                output_field_names=["sparse"],
            )
        )
        indexes = db.prepare_index_params()
        indexes.add_index(
            field_name="dense", index_type="AUTOINDEX", metric_type="COSINE"
        )
        indexes.add_index(
            field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25"
        )
        db.create_collection(
            NAME,
            schema=schema,
            index_params=indexes,
            consistency_level="Strong",
            timeout=40,
        )
    db.load_collection(NAME, timeout=30)


def scope(owner, versions, runs):
    return (
        f'owner_id == "{owner}" and model_digest == "{DIGEST}" '
        f"and version_id in {json.dumps(versions)} and run_id in {json.dumps(runs)}"
    )


def write(owner, version, run, rows, vectors):
    data = [
        {
            "child_id": f"{run}:{seq}",
            "owner_id": owner,
            "version_id": version,
            "run_id": run,
            "model_digest": DIGEST,
            "body": body,
            "dense": v,
        }
        for (seq, body), v in zip(rows, vectors, strict=True)
    ]
    client().upsert(NAME, data, timeout=30)


def search(expr, vector, query=None, limit=20, *, routes=None):
    scores = {}
    for field, value in [("dense", vector), ("sparse", query)]:
        if value is None:
            continue
        try:
            hits = client().search(
                NAME,
                data=[value],
                anns_field=field,
                filter=expr,
                limit=limit,
                consistency_level="Strong",
                timeout=15,
            )[0]
            keys = []
            for hit in hits:
                # 部分 SDK 版本按集合主键名返回，旧版使用统一的 id 字段。
                key = hit.get("child_id") or hit["id"]
                keys.append(key)
        except Exception:  # 仅允许显式展示降级状态的调用方继续
            if routes is None:
                raise
            continue
        if routes is not None:
            routes.append(field)
        for rank, key in enumerate(keys, 1):
            scores[key] = scores.get(key, 0) + 1 / (60 + rank)
    return sorted(scores, key=scores.get, reverse=True)


def verify(owner, version, run, total, vector):
    expr = scope(owner, [version], [run])
    count = client().query(
        NAME,
        filter=expr,
        output_fields=["count(*)"],
        consistency_level="Strong",
        timeout=15,
    )
    if count[0]["count(*)"] != total:
        raise IncompleteIndex("向量数量不符")
    if not search(expr, vector, limit=1):
        raise ValueError("索引校验失败")


def remove(run):
    if client().has_collection(NAME, timeout=10):
        client().delete(NAME, filter=f'run_id == "{run}"', timeout=15)
