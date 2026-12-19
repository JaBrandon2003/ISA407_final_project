"""Milvus 客户端封装：连接、建库、查询 collection 概况。"""

from __future__ import annotations

import os

from pymilvus import MilvusClient

from .schema import (
    DEFAULT_DIM,
    KNOWLEDGE_COLLECTION,
    build_knowledge_index_params,
    build_knowledge_schema,
)


def get_client(uri: str | None = None) -> MilvusClient:
    """创建 MilvusClient，默认读取环境变量 MILVUS_URI。"""
    return MilvusClient(uri=uri or os.getenv("MILVUS_URI", "http://127.0.0.1:19530"))


def collection_exists(client: MilvusClient, name: str) -> bool:
    return name in client.list_collections()


def describe(client: MilvusClient, name: str) -> dict:
    """返回 collection 的字段、维度、索引等概况。"""
    info = client.describe_collection(name)
    fields = {f["name"]: f for f in info.get("fields", [])}
    vector_field = fields.get("embedding", {})

    indexes = []
    for index_name in client.list_indexes(name):
        idx = client.describe_index(name, index_name)
        if isinstance(idx, dict):
            indexes.append(
                {
                    "field": idx.get("field_name"),
                    "type": idx.get("index_type"),
                    "metric": idx.get("metric_type"),
                }
            )
        else:
            indexes.append(
                {
                    "field": getattr(idx, "field_name", None),
                    "type": getattr(idx, "index_type", None),
                    "metric": getattr(idx, "metric_type", None),
                }
            )

    return {
        "name": name,
        "num_fields": len(fields),
        "fields": list(fields),
        "dim": (vector_field.get("params") or {}).get("dim"),
        "num_entities": client.get_collection_stats(name).get("row_count", 0),
        "indexes": indexes,
    }


def ensure_knowledge_collection(
    client: MilvusClient,
    name: str = KNOWLEDGE_COLLECTION,
    dim: int = DEFAULT_DIM,
) -> dict:
    """幂等创建 knowledge_chunks：不存在则建表+建索引，存在则原样返回概况。"""
    if collection_exists(client, name):
        info = describe(client, name)
        if info["dim"] is not None and int(info["dim"]) != dim:
            raise RuntimeError(
                f"已存在的 {name} 向量维度为 {info['dim']}，与配置的 {dim} 不一致；"
                "如需变更维度请先 drop 该 collection"
            )
        return {"created": False, **info}

    client.create_collection(
        collection_name=name,
        schema=build_knowledge_schema(dim),
        index_params=build_knowledge_index_params(),
        consistency_level="Bounded",
    )
    return {"created": True, **describe(client, name)}
