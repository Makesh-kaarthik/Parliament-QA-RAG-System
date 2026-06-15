# mongo/client.py
#
# MongoDB Atlas client singleton for parliament_rag database.
# Loads MONGO_URI from environment and provides get_db().

import os
import sys
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from dotenv import load_dotenv

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI")

if not MONGO_URI:
    print("WARNING: MONGO_URI not found in environment variables - MongoDB disabled")
    MONGO_URI = None  # Allow graceful fallback


def _create_client() -> MongoClient:
    """Create and verify MongoDB client connection."""
    client = MongoClient(
        MONGO_URI,
        serverSelectionTimeoutMS=10000
    )

    # Verify connection
    client.admin.command("ping")

    return client


# Singleton client - created on first call
_client: MongoClient | None = None


def get_client() -> MongoClient:
    """Get the singleton MongoClient instance."""
    global _client
    if _client is None:
        if MONGO_URI is None:
            # MongoDB not configured - return a dummy client for graceful degradation
            # The actual commands will fail, but won't block import.
            raise RuntimeError("MongoDB not configured: MONGO_URI not set")
        _client = _create_client()
    return _client


def get_db():
    """
    Get the parliament_rag database instance.

    Returns:
        Database: The parliament_rag database

    Raises:
        RuntimeError: If MongoDB is not configured
    """
    if MONGO_URI is None:
        raise RuntimeError("MongoDB not configured: MONGO_URI not set")
    client = get_client()
    return client["parliament_rag"]


def ping_db() -> bool:
    """
    Ping MongoDB to verify connection is alive.

    Returns:
        bool: True if ping succeeds, False otherwise
    """
    try:
        client = get_client()
        client.admin.command("ping")
        return True
    except Exception:
        return False


# Only run connection test when executed directly
if __name__ == "__main__":
    if MONGO_URI is None:
        print("WARNING: MONGO_URI not set - cannot test connection")
        print("Set MONGO_URI in .env to enable MongoDB.")
    else:
        try:
            print("Testing MongoDB connection...")
            db = get_db()
            print(f"Connected to database: {db.name}")
            print("SUCCESS: MongoDB client ready")
        except PyMongoError as e:
            print(f"ERROR: {e}")
            sys.exit(1)