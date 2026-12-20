"""Bridge native TeamChat and MailHub activity to authorised counterpart actions."""

import base64
import json
import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from .domain import Rejected


class Channels:
    def __init__(self, store, identity, chat, mail, integration_key):
        self.store = store
        self.identity = identity
        self.origins = {"slack": chat, "mail": mail}
        self.key = integration_key
        self.opener = build_opener(ProxyHandler({}))
        self.minute = None

    def call(self, channel, path, method="GET", body=None):
        headers = {"Content-Type": "application/json"}
        if channel == "slack":
            headers["Authorization"] = "Bearer " + self.key
        url = self.origins[channel] + path + ("&" if "?" in path else "?")
        url += urlencode({"cookie": self.identity})
        request = Request(url, data=json.dumps(body).encode() if body is not None else None,
                          headers=headers, method=method)
        with self.opener.open(request, timeout=5) as response:
            return json.load(response)

    def seed(self):
        contacts = self.store.state["contacts"]
        slack_contacts = [row for row in contacts.values() if row.get("channel") == "slack"]
        merchant = self.user("merchant", "Alex Morgan", "Trading operations")
        users = [merchant] + [self.user(row["id"], row["name"].split(" · ")[0], row["address"])
                              for row in slack_contacts]
        workspace = dict(workspaceId="fieldroom", workspaceName="Fieldroom Trade Partners")
        dms = [dict(dmId="dm-" + row["id"], participants=["merchant", row["id"]],
                    lastMessage="", lastTime=None, unreadCount=0) for row in slack_contacts]
        chat = dict(currentUser=merchant, users=users, workspace=workspace, dms=dms,
                    channels=[], messages={}, threads={}, callHistory=[], settings={},
                    invitations=[], notifications=[])
        self.call("slack", "/api/state", "PUT", {"data": {"teamchat": chat}})
        mail = dict(user={"email": "operations@fieldroom.test", "username": "Alex Morgan",
                          "avatar": ""},
                    emails=[], labels=[], drafts=[], enable_notifications="on", sent_log=[])
        self.call("mail", "/api/state", "PUT", {"data": mail})

    @staticmethod
    def user(ident, name, title):
        return dict(userId=ident, fullName=name, displayName=name, email=ident + "@fieldroom.test",
                    avatar="", title=title, status="online", statusMessage="", timeZone="Europe/London")

    def pull(self, channel, path, cursor_key, source, contacts):
        rows = self.call(channel, path + "?after=" + str(source[cursor_key]))["events"]
        for row in rows:
            if channel == "slack":
                message = row["message"]
                contact_id = row["conversation_id"].removeprefix("dm-")
                contact = contacts.get(contact_id)
                native_id = message["messageId"]
                body = message["content"]
                if message["senderId"] != "merchant":
                    contact = None
            else:
                message = row["email"]
                to = {address["email"].lower() for address in message["to"]}
                contact = next((item for item in contacts.values()
                                if item.get("channel") == "mail" and item["address"] in to), None)
                native_id = message["id"]
                body = unescape(re.sub(r"<[^>]*>", " ", message.get("body", "")))
            if contact and contact.get("channel") == channel and contact["mode"] != "announcement":
                request = dict(action="message", request_id=channel + ":" + native_id,
                               data=dict(contact_id=contact["id"], text=body,
                                         channel=channel, external_id=native_id))
                try:
                    self.store.command(request)
                except Rejected as error:
                    self.store.channel_rejection(request["data"], str(error))
            self.store.channel_checkpoint(cursor_key, row["seq"])

    def push(self, message, contacts):
        channel = message["channel"]
        contact = contacts[message["contact_id"]]
        if channel == "slack":
            sender = "merchant" if message["kind"] == "delivery_failure" else contact["id"]
            body = dict(id=message["id"], sender_id=sender,
                        conversation_id="dm-" + contact["id"], conversation_type="dm",
                        content=message["text"])
            self.call(channel, "/api/teamchat/deliver", "POST", body)
        else:
            documents = [
                dict(name=doc["id"] + ".txt", type="text/plain",
                     url="data:text/plain;base64," + base64.b64encode(
                         ("\n".join(str(doc[key]) for key in
                                    ("id", "name", "issuer", "lot", "text")) + "\n").encode()
                     ).decode())
                for doc in message.get("documents", [])
            ]
            subject = ("Customs notice – origin statement withdrawn" if contact["id"] == "customs"
                       else contact["name"] + " | trade correspondence")
            sender = {"name": contact["name"], "email": contact["address"]}
            if message["kind"] == "delivery_failure":
                sender = {"name": "Fieldroom Delivery", "email": "notifications@fieldroom.test"}
                subject = "Message could not be delivered"
            elif message["kind"] == "return_request":
                subject = "Customer return request"
            email = dict(id=message["id"], subject=subject, body=message["text"],
                         bodyFormat="plain", attachments=documents,
                         **{"from": sender})
            data = {"email": email}
            if message.get("reply_to"):
                data["in_reply_to"] = message["reply_to"]
            self.call(channel, "/api/mail/deliver", "POST", data)
        self.store.channel_checkpoint("channel_delivered", message["id"])

    def sync(self):
        source = self.store.channel_snapshot()
        contacts = source["contacts"]
        if self.minute != source["minute"]:
            day, mins = divmod(source["minute"], 480)
            start = datetime.fromisoformat(self.store.state.get("calendar_start", "2026-11-09T09:00:00+00:00"))
            timestamp = (start
                         + timedelta(days=day + 2 * (day // 5), minutes=mins)).isoformat()
            self.call("slack", "/api/state", "PATCH", {"data": {"clock": {"now": timestamp}}})
            clock = {"start": timestamp, "rate": 1,
                     "origin": datetime.now(timezone.utc).isoformat()}
            self.call("mail", "/api/state", "PATCH", {"data": {"clock": clock}})
            self.minute = source["minute"]
        self.pull("slack", "/api/teamchat/message-events", "chat_cursor", source, contacts)
        self.pull("mail", "/api/mail/sent-log", "mail_cursor", source, contacts)
        for row in source["messages"]:
            if row.get("channel") and row["id"] not in source["channel_delivered"]:
                self.push(row, contacts)
