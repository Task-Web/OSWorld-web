import sys
from pathlib import Path

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.main import app
from app import mail


@pytest_asyncio.fixture
async def async_client(monkeypatch):
    # The deployed site has no demo inbox. Give API tests a thread of their own.
    def seed(user):
        return [mail.build_email(
            email_id=mail.generate_id(), thread_id=mail.generate_id(),
            from_contact={"name": "Sender", "email": "sender@example.com"},
            to=[user], subject="Test message", body="Original message",
        )]

    monkeypatch.setattr(mail, "build_seed_emails", seed)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://testserver", follow_redirects=True
    ) as client:
        yield client
