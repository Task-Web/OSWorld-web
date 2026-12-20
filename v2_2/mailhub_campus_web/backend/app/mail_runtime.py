"""Mailbox delivery behavior configured on one application instance."""

from fastapi import HTTPException

from . import dynamic_events, exchange
from .mail import InvalidRecipient, validate_outgoing_recipients


class MailRuntime:
    def now(self, data):
        return exchange.now(data)

    def stamp(self, data, email):
        if isinstance(data, dict) and data.get("clock"):
            email["timestamp"] = self.now(data).isoformat()

    def record_sent(self, data, email, *, authored_body=None):
        try:
            validate_outgoing_recipients(email)
        except InvalidRecipient as error:
            raise HTTPException(status_code=400, detail=str(error)) from None
        exchange.record_sent(data, email, authored_body=authored_body)

    async def after_send(self, identity, outgoing):
        await dynamic_events.check_action_triggers(identity, outgoing)
