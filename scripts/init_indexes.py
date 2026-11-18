"""创建 MongoDB 索引（幂等，可重复执行）。"""

from campus_api.config import settings
from pymongo import ASCENDING, DESCENDING, MongoClient

INDEXES: dict[str, list[tuple[list[tuple[str, int]], dict]]] = {
    "users": [
        ([("external_id", ASCENDING)], {"unique": True, "name": "uniq_external_id"}),
    ],
    "sessions": [
        ([("user_id", ASCENDING), ("updated_at", DESCENDING)], {"name": "user_updated"}),
    ],
    "messages": [
        (
            [("session_id", ASCENDING), ("seq", ASCENDING)],
            {"unique": True, "name": "session_seq"},
        ),
    ],
    "files": [
        (
            [("session_id", ASCENDING), ("created_at", DESCENDING)],
            {"name": "session_created"},
        ),
    ],
    "articles": [
        ([("article_id", ASCENDING)], {"unique": True, "name": "uniq_article"}),
        (
            [("account", ASCENDING), ("publish_time", DESCENDING)],
            {"name": "account_publish"},
        ),
    ],
}


def main() -> None:
    client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000)
    database = client[settings.mongo_db]
    for collection, indexes in INDEXES.items():
        for keys, options in indexes:
            name = database[collection].create_index(keys, **options)
            print(f"{settings.mongo_db}.{collection}: {name}")
    client.close()


if __name__ == "__main__":
    main()
