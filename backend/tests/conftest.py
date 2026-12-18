"""I test usano SQLite e gli agenti finti: non servono ne' Docker ne' la chiave Gemini."""
import os
import tempfile

from cryptography.fernet import Fernet

_db = os.path.join(tempfile.mkdtemp(), "test.db")
# Per provare su PostgreSQL: TEST_DATABASE_URL=postgresql+psycopg://faircv:faircv@localhost:5432/faircv_test pytest
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_db}")
os.environ["GEMINI_API_KEY"] = ""
os.environ["CV_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
os.environ["JWT_SECRET"] = "test-secret-che-deve-essere-lungo-almeno-32-byte"
os.environ["SCHEDULER_INTERVAL_SECONDS"] = "0"
