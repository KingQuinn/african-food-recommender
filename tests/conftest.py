import pytest

from app import create_app


@pytest.fixture(scope="session")
def app():
    # No API key: AI tips are disabled, everything else runs for real (embeddings included).
    import os
    os.environ.pop("GEMINI_API_KEY", None)
    app = create_app({"GEMINI_API_KEY": None, "TESTING": True})
    return app


@pytest.fixture()
def client(app):
    return app.test_client()
