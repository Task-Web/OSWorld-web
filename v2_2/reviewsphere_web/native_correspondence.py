"""Import real author sends from MailHub and TeamChat's existing event APIs."""

import json

from .config import COLLEAGUES
from .native import NativeUpstreamError


class OutboundCorrespondence:
    def __init__(self, native, correspondence, schedule):
        self.native = native
        self.correspondence = correspondence
        self.store = correspondence.publication
        self.schedule = schedule

    def read(self, identity, service, source, after):
        params = {"cookie": identity, "after": after}
        with self.native.client(service) as client:
            if source == "teamchat":
                path = "/api/teamchat/message-events"
                client.headers["Authorization"] = "Bearer " + service["delivery_token"]
            else:
                path = "/api/mail/sent-log"
            page = self.native.checked(client.get(path, params=params)).json()
        events = page["events"]
        if page["last_seq"] != after + len(events):
            raise NativeUpstreamError("Native message sequence is invalid", 503)
        for seq, event in enumerate(events, after + 1):
            if event["seq"] != seq:
                raise NativeUpstreamError("Native message sequence has a gap", 503)
        return events

    def sync(self, sid):
        path = self.store.root / "native" / sid / "accounts.json"
        if not self.native.settings.native_config or not path.is_file():
            return
        with self.correspondence.request_lock("/api/sessions/" + sid, ""):
            if self.store.session(sid)["frozen"]:
                return
            try:
                if self.correspondence.load(sid)["state"].get("draining"):
                    return
                characters_enabled = True
            except FileNotFoundError:
                characters_enabled = False
            workspace = json.loads(path.read_text())
            services = self.native.config()
            for source, identity, channel in (
                ("mailhub", "mailbox", "mail"),
                ("teamchat", "teamchat", "chat"),
            ):
                if not workspace.get(identity):
                    continue
                after = self.store.native_offset(sid, channel)
                try:
                    events = self.read(
                        workspace[identity], services[source], source, after
                    )
                    if events and characters_enabled:
                        self.schedule(sid)
                    for event in events:
                        self.import_event(sid, channel, event, characters_enabled)
                except (KeyError, TypeError, ValueError) as error:
                    raise NativeUpstreamError(
                        "Invalid native correspondence event", 503
                    ) from error

    def import_event(self, sid, channel, event, characters_enabled):
        if channel == "chat":
            message = {
                **event["message"],
                **{k: event[k] for k in ("conversation_id", "conversation_type")},
            }
            conversation = message["conversation_id"]
            if conversation in {"general", "research"}:
                roles = COLLEAGUES
            else:
                roles = [r for r in COLLEAGUES if conversation == "dm-" + r]
            body = message["content"]
            message_id = message["messageId"]
        else:
            message = event["email"]
            recipients = {
                contact["email"].casefold() for contact in message["to"] + message["cc"]
            }
            directory = self.store.issued(sid)
            roles = [
                r for r in COLLEAGUES if directory[r]["email"].casefold() in recipients
            ]
            conversation = message["threadId"]
            body = message["body"] or message["subject"]
            message_id = message["id"]
        if not all(
            isinstance(key, str) and 1 <= len(key) <= 200
            for key in (conversation, message_id)
        ):
            raise ValueError("Invalid native message identity")
        attachments = message.get("attachments", [])
        if characters_enabled and (body or attachments):
            for role in roles:
                self.correspondence.queue(
                    sid,
                    role,
                    channel,
                    message_id,
                    body or "Attached a file.",
                    conversation,
                    attachments,
                )
        self.store.record_native_message(
            sid, channel, event["seq"], message_id, message
        )
