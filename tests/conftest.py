import os
from pathlib import Path

import pytest


TEST_DATABASE = Path(__file__).resolve().parent.parent / "test_ecommerce.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DATABASE}"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin123"
if TEST_DATABASE.exists():
    TEST_DATABASE.unlink()


@pytest.fixture(scope="session", autouse=True)
def isolated_test_database():
    yield
    os.environ.pop("DATABASE_URL", None)
    try:
        from app.database import engine
        engine.dispose()
    except Exception:
        pass
    if TEST_DATABASE.exists():
        TEST_DATABASE.unlink()
