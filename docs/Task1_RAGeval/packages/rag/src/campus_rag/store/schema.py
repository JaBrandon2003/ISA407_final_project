"""Milvus collection 结构定义。

对应 README「Milvus Collection 设计（单 collection + 分区/过滤）」一节：
    pk / doc_id / chunk_index / content / embedding /
    tenant_id / account / title / publish_time / meta
"""

from __future__ import annotations

from pymilvus import DataType, MilvusClient

KNOWLEDGE_COLLECTION = "knowledge_chunks"
MEMORY_COLLECTION = "user_memory"

TENANT_PUBLIC = "public"

DEFAULT_DIM = 1536

# 向量索引参数
HNSW_M = 16
HNSW_EF_CONSTRUCTION = 200
METRIC_TYPE = "COSINE"


def build_knowledge_schema(dim: int = DEFAULT_DIM):
    """构建 knowledge_chunks 的 schema（auto_id=False，主键由入库侧生成）。"""
    if dim <= 0:
        raise ValueError(f"embedding 维度必须为正整数，收到 {dim}")

    schema = MilvusClient.create_schema(
        auto_id=False,
        enable_dynamic_field=False,
    )
    schema.add_field(
        field_name="pk", datatype=DataType.VARCHAR, is_primary=True, max_length=64
    )
    schema.add_field(field_name="doc_id", datatype=DataType.VARCHAR, max_length=64)
    schema.add_field(field_name="chunk_index", datatype=DataType.INT32)
    schema.add_field(field_name="content", datatype=DataType.VARCHAR, max_length=8192)
    schema.add_field(field_name="embedding", datatype=DataType.FLOAT_VECTOR, dim=dim)
    schema.add_field(
        field_name="tenant_id", datatype=DataType.VARCHAR, max_length=64
    )
    schema.add_field(field_name="account", datatype=DataType.VARCHAR, max_length=128)
    schema.add_field(field_name="title", datatype=DataType.VARCHAR, max_length=512)
    schema.add_field(field_name="publish_time", datatype=DataType.INT64)
    schema.add_field(field_name="meta", datatype=DataType.JSON)
    return schema


def build_knowledge_index_params():
    """构建索引参数：向量 HNSW + account/publish_time 标量索引。"""
    index_params = MilvusClient.prepare_index_params()
    index_params.add_index(
        field_name="embedding",
        index_type="HNSW",
        metric_type=METRIC_TYPE,
        params={"M": HNSW_M, "efConstruction": HNSW_EF_CONSTRUCTION},
    )
    index_params.add_index(field_name="account", index_type="INVERTED")
    index_params.add_index(field_name="publish_time", index_type="INVERTED")
    return index_params
