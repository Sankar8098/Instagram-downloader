import os

API_ID = int(os.getenv("API_ID", ""))
API_HASH = os.getenv("API_HASH", "")
BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# MongoDB Configuration
MONGODB_URI = os.getenv("MONGODB_URI", "")
DATABASE_NAME = "Cluster0"
USERS_COLLECTION = os.getenv("USERS_COLLECTION") or "instagram_downloader_users"

# Port
PORT = int(os.getenv("PORT", "10000"))

# Owner & Fsub & Logging & Auth FSUB Configuration
OWNER = int(os.getenv("OWNER") or os.getenv("OWNER_ID") or "0")
LOG_CHANNEL = int(os.getenv("LOG_CHANNEL", "0"))  # Set your Log Channel id
AUTH_CHANNELS = list(map(int, os.environ.get("AUTH_CHANNEL", "0").split()))

# Bot Settings
BOT_NAME = "@SteveInstaSaverBot"
BOT_VERSION = "3.0"

# Channel and Support Links
UPDATE_CHANNEL_URL = "https://t.me/SteveBotz"
SUPPORT_GROUP_URL = "https://t.me/SteveBotzSupport"

# Download Settings
MAX_CONCURRENT = int(os.getenv("MAX_CONCURRENT", "2"))   # ek saath kitne downloads
DOWNLOAD_TIMEOUT = int(os.getenv("DOWNLOAD_TIMEOUT", "300"))  # seconds
MAX_FILES = int(os.getenv("MAX_FILES", "20"))             # ek link se max files
MAX_FILE_SIZE = 2000 * 1024 * 1024                        # Telegram bot limit (~2GB)
