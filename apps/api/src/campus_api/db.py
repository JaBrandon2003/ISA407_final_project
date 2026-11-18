"""外部资源客户端：MongoDB / Milvus / S3（懒加载，进程内复用）。"""

from pymilvus import MilvusClient
from pymongo import AsyncMongoClient

from campus_api.config import settings

_mongo: AsyncMongoClient | None = None
_milvus: MilvusClient | None = None
_s3 = None


def get_mongo() -> AsyncMongoClient:
    global _mongo
    if _mongo is None:
        _mongo = AsyncMongoClient(settings.mongo_uri, serverSelectionTimeoutMS=3000)
    return _mongo


def get_db():
    return get_mongo()[settings.mongo_db]


def get_milvus() -> MilvusClient:
    global _milvus
    if _milvus is None:
        _milvus = MilvusClient(uri=settings.milvus_uri)
    return _milvus


def get_s3():
    global _s3
    if _s3 is None:
        import boto3
        from botocore.config import Config

        _s3 = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=Config(
                s3={"addressing_style": "path"},
                signature_version="s3v4",
                retries={"max_attempts": 2},
            ),
        )
    return _s3


async def ping_mongo() -> None:
    await get_mongo().admin.command("ping")


def ping_milvus() -> list[str]:
    return get_milvus().list_collections()


def ping_s3() -> None:
    get_s3().head_bucket(Bucket=settings.s3_bucket_files)


async def close_clients() -> None:
    global _mongo, _milvus, _s3
    if _mongo is not None:
        await _mongo.close()
        _mongo = None
    if _milvus is not None:
        _milvus.close()
        _milvus = None
    if _s3 is not None:
        _s3.close()
        _s3 = None
