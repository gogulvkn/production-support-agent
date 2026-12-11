import os
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///./test.db"
os.environ.setdefault("GROQ_API_KEY", "test")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
import store  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    store.reset_db()
