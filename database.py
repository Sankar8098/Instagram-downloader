from pymongo import MongoClient, ASCENDING
import config

class DatabaseManager:
    def __init__(self):
        self.client = MongoClient(
            config.MONGODB_URI,
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=5000,
        )
        self.client.admin.command("ping")
        print("✅ MongoDB connected successfully")
        db = self.client[config.DATABASE_NAME]
        self.users = db[config.USERS_COLLECTION]
        self.users.create_index([("user_id", ASCENDING)], unique=True)

    def add_user(self, user_id: int, name: str) -> bool:
        try:
            old = self.users.find_one_and_update(
                {"user_id": user_id}, {"$set": {"name": name}}, upsert=True
            )
            return not old or "name" not in old
        except Exception as e:
            print(f"❌ Failed to add user: {e}")
            return False

    def add_download(self, user_id: int, files: int):
        self.users.update_one({"user_id": user_id}, {"$inc": {"downloads": files}}, upsert=True)

    def stats(self) -> tuple[int, int]:
        total = list(self.users.aggregate([{"$group": {"_id": None, "n": {"$sum": "$downloads"}}}]))
        return self.users.count_documents({}), (total[0]["n"] if total else 0)

    def broadcast_users(self) -> list[int]:
        query = {"name": {"$exists": True}}
        return [u["user_id"] for u in self.users.find(query, {"user_id": 1})]

    def delete_user(self, user_id: int):
        self.users.delete_one({"user_id": user_id})

    def close(self):
        self.client.close()


db_manager = DatabaseManager()
