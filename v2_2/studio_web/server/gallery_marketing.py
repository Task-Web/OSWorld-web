"""Pixieset-style Marketing CRUD and Basic opt-in campaign delivery receipts.

The host owns persistence/audit: call handle inside its existing transaction and
record only on success. An error leaves the supplied state entirely unchanged.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import html
import json
from datetime import datetime, timezone
from email.utils import parseaddr
import re
import urllib.error
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

SUPPORTED = frozenset({
    "marketing.campaign.create", "marketing.campaign.update",
    "marketing.campaign.delete", "marketing.campaign.send",
    "marketing.contact.add", "marketing.contact.update", "marketing.contact.delete",
    "marketing.settings.update",
})
OPT_IN_LOCATIONS = ("email_registration", "store_checkout", "photo_video_download", "favorite_sign_in")
CONTACT_STATUSES = frozenset({"subscribed", "unsubscribed", "cleaned"})
AUDIENCES = frozenset({"all_published_collections", "specific_collections", "all_sources"})
DEFAULT_SETTINGS = {
    "gallery_marketing_opt_in": {key: False for key in OPT_IN_LOCATIONS},
    "gallery_popup_form": {"enabled": False, "title": "", "button_label": "", "footer": "", "image_url": ""},
    "signup_page_url": "",
}
DEFAULT_EMAIL = {"title": "", "cover_image": "", "message": "", "button_label": "", "button_url": "", "link_to": "collection"}
DEFAULT_RECIPIENTS = {"audience": "all_published_collections", "collection_ids": []}


class MarketingError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _object(value: Any, label: str) -> dict:
    if not isinstance(value, dict):
        raise MarketingError(label + " must be an object")
    return value


def _keys(value: dict, allowed, label: str = "payload") -> None:
    if set(value) - set(allowed):
        raise MarketingError("Unsupported " + label + " fields")


def _text(value: Any, label: str, limit: int = 200, required: bool = False) -> str:
    if not isinstance(value, str):
        raise MarketingError(label + " must be text")
    value = value.strip()
    if (required and not value) or len(value) > limit or any(ord(c) < 32 and c not in "\n\r\t" for c in value):
        raise MarketingError("Invalid " + label)
    return value


def _bool(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise MarketingError(label + " must be true or false")
    return value


def _url(value: Any, label: str) -> str:
    value = _text(value, label, 2000)
    if not value:
        return value
    if any(c.isspace() or ord(c) < 32 for c in value) or "\\" in value:
        raise MarketingError("Invalid " + label)
    parsed = urlsplit(value)
    if value.startswith("/") and not value.startswith("//"):
        return value
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
        raise MarketingError(label + " must be an HTTP(S) or local path URL")
    return value


def _email(value: Any) -> str:
    value = _text(value, "email", 254, True)
    if parseaddr(value)[1] != value or any(c.isspace() for c in value) or value.count("@") != 1:
        raise MarketingError("Invalid email")
    local, domain = value.rsplit("@", 1)
    try:
        domain = domain.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise MarketingError("Invalid email") from None
    if len(local) > 64 or not re.fullmatch(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+", local) or local.startswith(".") or local.endswith(".") or ".." in local:
        raise MarketingError("Invalid email")
    labels = domain.split(".")
    if len(labels) < 2 or any(not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", part) for part in labels):
        raise MarketingError("Invalid email")
    return local.casefold() + "@" + domain


def _defaults(settings: dict) -> dict:
    result = deepcopy(settings)
    for key, default in DEFAULT_SETTINGS.items():
        if key not in result:
            result[key] = deepcopy(default)
        elif isinstance(default, dict):
            _object(result[key], key)
            for nested, value in default.items():
                result[key].setdefault(nested, deepcopy(value))
    return result


def get_marketing(state: dict) -> dict:
    """A detached GET view; never reset manually authored data or mutate state."""
    value = state.get("marketing")
    if value is None:
        value = {}
    result = deepcopy(_object(value, "marketing"))
    for key in ("campaigns", "contacts"):
        result.setdefault(key, [])
        if not isinstance(result[key], list):
            raise MarketingError("Existing marketing " + key + " is not a list", 409)
    result["settings"] = _defaults(_object(result.get("settings", {}), "marketing settings"))
    result["usage"] = _usage(result, _now())
    return result


def _entity(rows: list, value: Any, label: str) -> dict:
    if not isinstance(value, str) or not value:
        raise MarketingError(label + "_id is required")
    matches = [row for row in rows if isinstance(row, dict) and row.get("id") == value]
    if len(matches) != 1:
        raise MarketingError(label + " not found" if not matches else "Ambiguous " + label + " identity", 404 if not matches else 409)
    return matches[0]


def _patch(payload: dict, identifier: str, allowed) -> dict:
    if "changes" in payload:
        _keys(payload, {"type", "changes"} | ({identifier} if identifier else set()))
        changes = _object(payload["changes"], "changes")
    else:
        changes = {key: value for key, value in payload.items() if key not in ({"type", identifier} if identifier else {"type"})}
    _keys(changes, allowed, "changes")
    return changes


def _collection_ids(value: Any, state: dict, published: bool = False) -> list[str]:
    if not isinstance(value, list) or len(value) > 500 or any(not isinstance(v, str) or not v for v in value):
        raise MarketingError("collection_ids must be a list of collection IDs")
    result = list(dict.fromkeys(value))
    known = {g.get("id"): g for g in state.get("galleries", []) if isinstance(g, dict)}
    if any(v not in known for v in result):
        raise MarketingError("Unknown collection")
    if published and any(known[v].get("status") != "published" for v in result):
        raise MarketingError("Only published collections can be selected for a campaign")
    return result


def _campaign_fields(changes: dict, current: dict, state: dict) -> dict:
    _keys(changes, {"name", "template_id", "email", "recipients"})
    result = {}
    if "name" in changes:
        result["name"] = _text(changes["name"], "campaign name", required=True)
    if "template_id" in changes:
        result["template_id"] = _text(changes["template_id"], "template_id", 100)
    if "email" in changes:
        patch = _object(changes["email"], "email content")
        _keys(patch, DEFAULT_EMAIL, "email content")
        email = {**deepcopy(DEFAULT_EMAIL), **deepcopy(current.get("email", {}))}
        for key, value in patch.items():
            if key == "link_to":
                if not isinstance(value, str) or value not in {"collection", "custom_url"}:
                    raise MarketingError("Invalid email link_to")
                email[key] = value
            elif key in {"cover_image", "button_url"}:
                email[key] = _url(value, key)
            else:
                email[key] = _text(value, key, 20000 if key == "message" else 300)
        result["email"] = email
    if "recipients" in changes:
        patch = _object(changes["recipients"], "recipients")
        _keys(patch, DEFAULT_RECIPIENTS, "recipients")
        recipients = {**deepcopy(DEFAULT_RECIPIENTS), **deepcopy(current.get("recipients", {})), **deepcopy(patch)}
        if not isinstance(recipients["audience"], str) or recipients["audience"] not in AUDIENCES:
            raise MarketingError("Invalid recipient audience")
        if recipients["audience"] != "specific_collections":
            recipients["collection_ids"] = []
        else:
            recipients["collection_ids"] = _collection_ids(recipients["collection_ids"], state, True)
        result["recipients"] = recipients
    return result


def _contact_fields(changes: dict, state: dict) -> dict:
    _keys(changes, {"email", "status", "source", "collection_ids"})
    result = {}
    if "email" in changes:
        result["email"] = _email(changes["email"])
    if "status" in changes:
        if not isinstance(changes["status"], str) or changes["status"] not in CONTACT_STATUSES:
            raise MarketingError("Invalid marketing contact status")
        result["status"] = changes["status"]
    if "source" in changes:
        result["source"] = _text(changes["source"], "opt-in source", 200, True)
    if "collection_ids" in changes:
        result["collection_ids"] = _collection_ids(changes["collection_ids"], state)
    return result


def _settings_fields(changes: dict, current: dict) -> dict:
    _keys(changes, DEFAULT_SETTINGS, "marketing settings")
    result = deepcopy(current)
    if "gallery_marketing_opt_in" in changes:
        patch = _object(changes["gallery_marketing_opt_in"], "gallery marketing opt-in")
        _keys(patch, OPT_IN_LOCATIONS, "opt-in location")
        for key, value in patch.items():
            result["gallery_marketing_opt_in"][key] = _bool(value, key)
    if "gallery_popup_form" in changes:
        patch = _object(changes["gallery_popup_form"], "gallery pop-up form")
        _keys(patch, DEFAULT_SETTINGS["gallery_popup_form"], "pop-up form")
        for key, value in patch.items():
            result["gallery_popup_form"][key] = _bool(value, key) if key == "enabled" else (_url(value, key) if key == "image_url" else _text(value, key, 1000 if key == "footer" else 300))
    if "signup_page_url" in changes:
        result["signup_page_url"] = _url(changes["signup_page_url"], "signup page URL")
    return result


def marketing_usage(state: dict) -> dict:
    marketing = get_marketing(state)
    return _usage(marketing, _now())


def _usage(marketing, timestamp):
    month = timestamp[:7]
    used = sum(1 for row in marketing.get("delivery_ledger", [])
               if str(row.get("at", ""))[:7] == month and row.get("status") in {"sent", "unknown"})
    return {"month": month, "used": used, "limit": 100, "remaining": max(0, 100-used), "unknown_reserves_quota": True}


def _native_sent(response, delivery_key, email):
    if not isinstance(response, dict) or response.get("error"):
        return None
    if response.get("folder") == "sent":
        rows = [response]
    else:
        mail = response.get("mail", {})
        rows = ([mail] if mail.get("id") else mail.get("emails", [])) if isinstance(mail, dict) else []
    for row in rows:
        if not isinstance(row, dict) or row.get("folder") != "sent" or not row.get("id") or not row.get("threadId"):
            continue
        recipients = row.get("to", [])
        if len(recipients) != 1 or str(recipients[0].get("email", "")).casefold() != email:
            continue
        if row.get("cc") or row.get("bcc"):
            continue
        if not str(row.get("body", "")).rstrip().endswith(("<!-- campaign-delivery:" + delivery_key + " -->", "Campaign reference: " + delivery_key)):
            continue
        return row
    return None


def _send_campaign(state, marketing, campaign, timestamp, send_mail, find_sent, collection_url, business_address=None, unsubscribe_url=None):
    plan = str(state.get("gallery_settings", {}).get("plan", "basic")).casefold()
    if plan == "free":
        raise MarketingError("Upgrade to send", 402)
    if plan != "basic":
        raise MarketingError("This workspace only has the configured Basic campaign allowance", 409)
    email = campaign.get("email", {})
    if not str(email.get("title", "")).strip() or not str(email.get("message", "")).strip():
        raise MarketingError("Add an email title and message before sending")
    published = {g["id"]: g for g in state.get("galleries", []) if g.get("status") == "published" and not g.get("deleted")}
    audience = campaign.get("recipients", {}).get("audience", "all_published_collections")
    gids = set(campaign.get("recipients", {}).get("collection_ids", [])) if audience == "specific_collections" else set(published)
    subscribed = {}
    for contact in marketing.get("contacts", []):
        if contact.get("status") != "subscribed" or contact.get("deleted"): continue
        address = _email(contact.get("email", ""))
        if audience != "all_sources" and not gids.intersection(contact.get("collection_ids", [])): continue
        subscribed[address] = contact
    if "recipient_snapshot" not in campaign:
        target_emails = sorted(subscribed)
    else:
        target_emails = [address for address in campaign["recipient_snapshot"] if address in subscribed]
    if not target_emails:
        raise MarketingError("No subscribed contacts match this audience")
    receipts = deepcopy(campaign.get("delivery_receipts", {}))
    ledger = deepcopy(marketing.get("delivery_ledger", []))
    lookup = {row.get("delivery_key"): row for row in ledger}
    pending = []
    for address in target_emails:
        key = hashlib.sha256((campaign["id"] + "|" + address).encode()).hexdigest()
        previous = receipts.get(address, {})
        if previous.get("status") == "sent": continue
        reconciled = _native_sent(find_sent(key,address),key,address) if callable(find_sent) else None
        if reconciled:
            row = {"email":address,"delivery_key":key,"status":"sent","message_id":reconciled["id"],"thread_id":reconciled["threadId"],"at":reconciled.get("timestamp",timestamp)}
            receipts[address] = row
            if key in lookup: lookup[key].clear();lookup[key].update(row)
            else: ledger.append(row);lookup[key]=row
            continue
        if previous.get("status") == "unknown": continue
        pending.append((address,key))
    current_usage = _usage({"delivery_ledger":ledger}, timestamp)
    if len(pending) > current_usage["remaining"]:
        raise MarketingError("Basic includes 100 campaign emails per calendar month; this audience exceeds the remaining allowance", 429)
    if pending and not callable(send_mail):
        raise MarketingError("Campaign delivery transport is unavailable", 503)
    button_url = email.get("button_url", "")
    if email.get("button_label") and not button_url:
        selected = sorted(gids.intersection(published))
        if len(selected) != 1 or not callable(collection_url):
            raise MarketingError("Set the campaign button URL or choose one published collection")
        button_url = collection_url(selected[0])
    # Validate every opt-out URL before any irreversible native send.
    footers = {address: _marketing_footer(state, address, business_address, unsubscribe_url) for address, _ in pending}
    campaign.setdefault("recipient_snapshot", list(target_emails))
    for address,key in pending:
        # MailHub's native send API intentionally stores plain text. Do not
        # display literal HTML tags or weaken its renderer to send campaigns.
        message = email["title"] + '\n\n' + email["message"]
        if button_url and email.get("button_label"):
            message += '\n\n' + email["button_label"] + ': ' + button_url
        message += '\n\n' + footers[address] + '\n\nCampaign reference: ' + key
        row={"email":address,"delivery_key":key,"at":timestamp}
        try:
            result = send_mail({"to":address,"subject":email["title"],"body":message})
            delivered = _native_sent(result,key,address)
            if delivered:
                row.update(status="sent",message_id=delivered["id"],thread_id=delivered["threadId"])
            elif isinstance(result,dict) and result.get("error") and isinstance(result.get("status_code"),int) and 400<=result["status_code"]<500:
                row.update(status="failed",error="Native MailHub rejected this recipient")
            else:
                row.update(status="unknown",error="Native delivery acknowledgement is missing; reconcile before retry")
        except Exception as exc:
            cause=exc
            while cause.__cause__ is not None:cause=cause.__cause__
            rejected=getattr(exc,'details',{}).get('mail_committed') is False or isinstance(cause,urllib.error.HTTPError) and 400<=cause.code<500
            row.update(status="failed" if rejected else "unknown",error="Native MailHub rejected this request" if rejected else "Native delivery result is unknown: " + type(exc).__name__)
        receipts[address]=row
        if key in lookup: lookup[key].clear();lookup[key].update(row)
        else: ledger.append(row);lookup[key]=row
    campaign["delivery_receipts"]=receipts
    sent=sum(receipts.get(address,{}).get("status")=="sent" for address in target_emails)
    unknown=sum(receipts.get(address,{}).get("status")=="unknown" for address in target_emails)
    failed=sum(receipts.get(address,{}).get("status")=="failed" for address in target_emails)
    campaign.update(status="sent" if sent==len(target_emails) else "partial" if sent else "unknown" if unknown else "failed",updated_at=timestamp)
    if campaign["status"]=="sent": campaign["sent_at"]=timestamp
    marketing["delivery_ledger"]=ledger
    marketing["usage"]=_usage(marketing,timestamp)
    return {"campaign":campaign,"send_summary":{"recipients":len(target_emails),"sent":sent,"failed":failed,"unknown":unknown,"usage":marketing["usage"]}}


def handle(state: dict, kind: str, payload: dict, *, send_mail=None, find_sent=None, collection_url=None, business_address=None, unsubscribe_url=None) -> dict:
    """Apply one successful Marketing mutation, returning host-serializable facts."""
    if kind not in SUPPORTED:
        raise MarketingError("Unsupported marketing action")
    payload = _object(payload, "payload")
    if "type" in payload and payload["type"] != kind:
        raise MarketingError("Action type does not match payload")
    marketing = get_marketing(state)
    timestamp = _now()
    if kind in _CAMPAIGN_EXTRA:
        return _special_campaign(state, kind, payload, marketing, timestamp, send_mail, collection_url, business_address, unsubscribe_url)
    if kind == "marketing.campaign.create":
        _keys(payload, {"type", "name", "template_id", "email", "recipients"})
        changes = {key: value for key, value in payload.items() if key != "type"}
        if "name" not in changes:
            raise MarketingError("campaign name is required")
        campaign = {"id": uuid4().hex, "status": "draft", "template_id": "", "email": deepcopy(DEFAULT_EMAIL), "recipients": deepcopy(DEFAULT_RECIPIENTS), "created_at": timestamp, "updated_at": timestamp}
        campaign.update(_campaign_fields(changes, campaign, state))
        marketing["campaigns"].append(campaign)
        result = {"campaign": campaign}
    elif kind.startswith("marketing.campaign."):
        campaign = _entity(marketing["campaigns"], payload.get("campaign_id"), "campaign")
        if kind == "marketing.campaign.send":
            if campaign.get("status", "draft") not in {"draft","partial","failed","unknown","sent"} or campaign.get("status")=="sent" and not campaign.get("delivery_receipts"):
                raise MarketingError("This historical campaign has no retryable delivery receipts",409)
            _keys(payload, {"type", "campaign_id"})
            result = _send_campaign(state, marketing, campaign, timestamp, send_mail, find_sent, collection_url, business_address, unsubscribe_url)
            state["marketing"] = marketing
            return deepcopy(result)
        if campaign.get("status") != "draft":
            raise MarketingError("A campaign with deliveries is read-only; create a new campaign", 409)
        if kind.endswith(".delete"):
            _keys(payload, {"type", "campaign_id"})
            marketing["campaigns"].remove(campaign)
            result = {"deleted_campaign_id": campaign["id"]}
        else:
            changes = _patch(payload, "campaign_id", {"name", "template_id", "email", "recipients"})
            campaign.update(_campaign_fields(changes, campaign, state), updated_at=timestamp)
            result = {"campaign": campaign}
    elif kind == "marketing.contact.add":
        _keys(payload, {"type", "email", "status", "source", "collection_ids"})
        changes = _contact_fields({key: value for key, value in payload.items() if key != "type"}, state)
        if "email" not in changes:
            raise MarketingError("email is required")
        if any(str(row.get("email", "")).casefold() == changes["email"] for row in marketing["contacts"]):
            raise MarketingError("Marketing contact email already exists", 409)
        contact = {"id": uuid4().hex, "status": "unsubscribed", "source": "manual", "collection_ids": [], "created_at": timestamp, "updated_at": timestamp, **changes}
        marketing["contacts"].append(contact)
        result = {"contact": contact}
    elif kind.startswith("marketing.contact."):
        contact = _entity(marketing["contacts"], payload.get("contact_id"), "contact")
        if kind.endswith(".delete"):
            _keys(payload, {"type", "contact_id"})
            marketing["contacts"].remove(contact)
            result = {"deleted_contact_id": contact["id"]}
        else:
            changes = _contact_fields(_patch(payload, "contact_id", {"email", "status", "source", "collection_ids"}), state)
            if "email" in changes and any(row.get("id") != contact["id"] and str(row.get("email", "")).casefold() == changes["email"] for row in marketing["contacts"]):
                raise MarketingError("Marketing contact email already exists", 409)
            contact.update(changes, updated_at=timestamp)
            result = {"contact": contact}
    else:
        changes = _patch(payload, "", DEFAULT_SETTINGS)
        marketing["settings"] = _settings_fields(changes, marketing["settings"])
        result = {"settings": marketing["settings"]}
    state["marketing"] = marketing
    return deepcopy(result)


def public_settings(state: dict) -> dict:
    """Detached public opt-in presentation only; never reveal audience or drafts."""
    settings = get_marketing(state)['settings']
    locations = settings['gallery_marketing_opt_in']
    popup = settings['gallery_popup_form']

    def safe_text(value, limit):
        return value[:limit] if isinstance(value, str) else ''

    def safe_url(value):
        try:
            return _url(value, 'public marketing URL')
        except MarketingError:
            return ''

    return {
        'opt_in_locations': {key: locations.get(key) is True for key in OPT_IN_LOCATIONS},
        'popup': {'enabled': popup.get('enabled') is True,
                  'title': safe_text(popup.get('title'), 300),
                  'button_label': safe_text(popup.get('button_label'), 300),
                  'footer_text': safe_text(popup.get('footer'), 1000),
                  'image_url': safe_url(popup.get('image_url', '')),
                  'signup_url': safe_url(settings.get('signup_page_url', ''))},
    }


def subscribe(state: dict, gallery_id: str, email: str, source: str, consent: bool) -> dict:
    """Record a visitor's explicit opt-in at one enabled published-gallery location.

    The authenticated gallery adapter controls access to private collections.
    This function never imports Studio clients, enrolls visitors merely because
    they supplied an address, or exposes an existing contact's audience history.
    """
    consent = _bool(consent, 'marketing consent')
    if not isinstance(source, str) or source not in set(OPT_IN_LOCATIONS) | {'popup'}:
        raise MarketingError('Unknown gallery opt-in location')
    address = _email(email)
    gallery = _entity(state.get('galleries', []), gallery_id, 'gallery')
    if gallery.get('status') != 'published' or gallery.get('deleted'):
        raise MarketingError('Only published collections accept marketing opt-ins', 404)
    marketing = get_marketing(state)
    settings = marketing['settings']
    enabled = (settings['gallery_popup_form'].get('enabled') is True if source == 'popup'
               else settings['gallery_marketing_opt_in'].get(source) is True)
    if not consent or not enabled:
        return {'subscribed': False, 'consent_recorded': False,
                'reason': 'consent_required' if not consent else 'location_disabled'}
    matches = [row for row in marketing['contacts'] if isinstance(row, dict)
               and not row.get('deleted') and str(row.get('email', '')).casefold() == address]
    if len(matches) > 1:
        raise MarketingError('Ambiguous existing marketing contact', 409)
    timestamp = _now()
    created = not matches
    contact = matches[0] if matches else {'id': uuid4().hex, 'email': address,
        'source': 'client_gallery', 'collection_ids': [], 'created_at': timestamp}
    collections = contact.get('collection_ids', [])
    history = contact.get('opt_in_history', [])
    if (not isinstance(collections, list) or any(not isinstance(value, str) for value in collections)
            or not isinstance(history, list)):
        raise MarketingError('Existing marketing consent history is invalid', 409)
    same_consent = contact.get('status') == 'subscribed' and gallery_id in collections and any(
        isinstance(row, dict) and row.get('source') == 'client_gallery' and
        row.get('location') == source and row.get('gallery_id') == gallery_id and
        row.get('explicit') is True for row in history)
    recorded = not same_consent
    if recorded:
        record = {'source': 'client_gallery', 'location': source, 'gallery_id': gallery_id,
                  'explicit': True, 'at': timestamp}
        contact['opt_in_history'] = [*history, record]
        contact['last_consent'] = deepcopy(record)
        contact['collection_ids'] = list(dict.fromkeys([*collections, gallery_id]))
        contact.update(status='subscribed', updated_at=timestamp)
        if created:
            marketing['contacts'].append(contact)
        state['marketing'] = marketing
    return {'subscribed': True, 'created': created, 'consent_recorded': recorded,
            'source': 'client_gallery', 'collection_id': gallery_id}


_CAMPAIGN_EXTRA = frozenset({'marketing.campaign.schedule', 'marketing.campaign.cancel_schedule',
                             'marketing.campaign.duplicate', 'marketing.campaign.send_test'})
SUPPORTED = SUPPORTED | _CAMPAIGN_EXTRA


def _schedule_time(value, label='send_at'):
    try:
        value = value if isinstance(value, datetime) else datetime.fromisoformat(_text(value, label, 100, True).replace('Z', '+00:00'))
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError('Missing timezone')
        return value.astimezone(timezone.utc)
    except (ValueError, TypeError) as exc:
        raise MarketingError(label + ' must be an ISO timestamp with timezone') from exc


def _current_audience(state, marketing, campaign):
    published = {g['id'] for g in state.get('galleries', []) if g.get('status') == 'published' and not g.get('deleted')}
    settings = campaign.get('recipients', {})
    audience = settings.get('audience', 'all_published_collections')
    ids = set(settings.get('collection_ids', [])) if audience == 'specific_collections' else published
    return sorted({_email(c.get('email', '')) for c in marketing.get('contacts', [])
                   if c.get('status') == 'subscribed' and not c.get('deleted') and
                   (audience == 'all_sources' or ids.intersection(published).intersection(c.get('collection_ids', [])))})


def _validate_campaign_content(campaign):
    email = campaign.get('email', {})
    if not str(email.get('title', '')).strip() or not str(email.get('message', '')).strip():
        raise MarketingError('Add an email title and message before sending')


def _single_test(state, marketing, campaign, payload, timestamp, send_mail, collection_url, business_address, unsubscribe_url):
    _keys(payload, {'type', 'campaign_id', 'to'})
    address = _email(payload.get('to'))
    _validate_campaign_content(campaign)
    if not callable(send_mail):
        raise MarketingError('Campaign test transport is unavailable', 503)
    email = campaign['email']; button_url = email.get('button_url', '')
    if email.get('button_label') and not button_url:
        ids = campaign.get('recipients', {}).get('collection_ids', [])
        if len(ids) != 1 or not callable(collection_url):
            raise MarketingError('Set a button URL before sending this test')
        button_url = collection_url(ids[0])
    key = 'test-' + uuid4().hex
    body = email['title'] + '\n\n' + email['message']
    if button_url and email.get('button_label'):
        body += '\n\n' + email['button_label'] + ': ' + button_url
    body += '\n\n' + _marketing_footer(state, address, business_address, unsubscribe_url) + '\n\nCampaign reference: ' + key
    receipt = {'id': key, 'email': address, 'at': timestamp}
    try:
        response = send_mail({'to': address, 'subject': '[Test] ' + email['title'], 'body': body})
        sent = _native_sent(response, key, address)
        if sent:
            receipt.update(status='sent', message_id=sent['id'], thread_id=sent['threadId'])
        else:
            receipt.update(status='unknown', error='Native test acknowledgement is missing; inspect MailHub before retrying')
    except Exception as exc:
        receipt.update(status='unknown', error='Native test result is unknown: ' + type(exc).__name__)
    campaign.setdefault('test_deliveries', []).append(receipt)
    marketing['campaigns'] = [campaign if c.get('id') == campaign['id'] else c for c in marketing['campaigns']]
    state['marketing'] = marketing
    return {'campaign': deepcopy(campaign), 'test_delivery': deepcopy(receipt), 'counts_toward_campaign_usage': False}


def _special_campaign(state, kind, payload, marketing, timestamp, send_mail, collection_url, business_address, unsubscribe_url):
    campaign = _entity(marketing['campaigns'], payload.get('campaign_id'), 'campaign')
    if kind == 'marketing.campaign.duplicate':
        _keys(payload, {'type', 'campaign_id', 'name'})
        duplicate = {'id': uuid4().hex, 'status': 'draft',
            'name': _text(payload.get('name', campaign.get('name', 'Campaign') + ' (copy)'), 'campaign name', required=True),
            'template_id': campaign.get('template_id', ''), 'email': deepcopy(campaign.get('email', DEFAULT_EMAIL)),
            'recipients': deepcopy(campaign.get('recipients', DEFAULT_RECIPIENTS)),
            'created_at': timestamp, 'updated_at': timestamp}
        marketing['campaigns'].append(duplicate); result = {'campaign': duplicate}
    elif kind == 'marketing.campaign.send_test':
        return _single_test(state, marketing, campaign, payload, timestamp, send_mail, collection_url, business_address, unsubscribe_url)
    elif kind == 'marketing.campaign.cancel_schedule':
        _keys(payload, {'type', 'campaign_id'})
        if campaign.get('status') != 'scheduled':
            raise MarketingError('Only a scheduled campaign can return to draft', 409)
        for key in ('send_at', 'recipient_snapshot', 'scheduled_at', 'claim_token', 'claimed_at'):
            campaign.pop(key, None)
        campaign.update(status='draft', updated_at=timestamp); result = {'campaign': campaign}
    else:
        _keys(payload, {'type', 'campaign_id', 'send_at'})
        if campaign.get('status') != 'draft':
            raise MarketingError('Only a draft campaign can be scheduled', 409)
        if str(state.get('gallery_settings', {}).get('plan', 'basic')).casefold() != 'basic':
            raise MarketingError('Upgrade to schedule campaigns', 402)
        at = _schedule_time(payload.get('send_at'))
        if at <= _schedule_time(timestamp, 'now'):
            raise MarketingError('Choose a future campaign time')
        _validate_campaign_content(campaign)
        audience = _current_audience(state, marketing, campaign)
        if not audience:
            raise MarketingError('No subscribed contacts match this audience')
        _business_address(state, business_address)
        if not callable(unsubscribe_url):
            raise MarketingError('Campaign unsubscribe transport is unavailable', 503)
        # Snapshot audience now; later opt-ins never silently join this send.
        campaign.update(status='scheduled', send_at=at.isoformat(), scheduled_at=timestamp,
                        recipient_snapshot=audience, updated_at=timestamp)
        result = {'campaign': campaign}
    state['marketing'] = marketing
    return deepcopy(result)


def claim_due_campaigns(state, now=None, *, limit=20):
    """Claim once under the adapter's workspace lock, then COMMIT before sending.

    Sending campaigns are never automatically reclaimed after a worker crash.
    Uncertain native sends must be inspected before any explicit retry.
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise MarketingError('Claim limit must be between 1 and 100')
    timestamp = now or _now(); instant = _schedule_time(timestamp, 'now')
    marketing = get_marketing(state); claimed = []
    due = sorted((c for c in marketing['campaigns'] if c.get('status') == 'scheduled'), key=lambda c: c.get('send_at', ''))
    for campaign in due:
        if len(claimed) >= limit:
            break
        if _schedule_time(campaign.get('send_at')) > instant:
            continue
        campaign.update(status='sending', claim_token=uuid4().hex, claimed_at=instant.isoformat(), updated_at=instant.isoformat())
        claimed.append(deepcopy(campaign))
    if claimed:
        state['marketing'] = marketing
    return claimed



def claim_campaign_send(state, payload, *, unsubscribe_url, now=None):
    """Reserve one immediate send under the short workspace transaction."""
    payload = _object(payload, 'payload')
    _keys(payload, {'type', 'campaign_id'})
    if payload.get('type') != 'marketing.campaign.send':
        raise MarketingError('Unsupported immediate campaign action')
    marketing = get_marketing(state)
    campaign = _entity(marketing['campaigns'], payload.get('campaign_id'), 'campaign')
    if campaign.get('status', 'draft') not in {'draft', 'partial', 'failed', 'unknown', 'sent'} or (
            campaign.get('status') == 'sent' and not campaign.get('delivery_receipts')):
        raise MarketingError('Campaign is already sending or has no retryable receipts', 409)
    if str(state.get('gallery_settings', {}).get('plan', 'basic')).casefold() != 'basic':
        raise MarketingError('Upgrade to send', 402)
    _validate_campaign_content(campaign)
    eligible = set(_current_audience(state, marketing, campaign))
    audience = [email for email in campaign.get('recipient_snapshot', sorted(eligible)) if email in eligible]
    if not audience:
        raise MarketingError('No subscribed contacts match this audience')
    pending = [email for email in audience if campaign.get('delivery_receipts', {}).get(email, {}).get('status') not in {'sent', 'unknown'}]
    timestamp = _schedule_time(now or _now(), 'now').isoformat()
    reserved = sum(sum(row.get('delivery_receipts', {}).get(email, {}).get('status') not in {'sent', 'unknown'}
                       for email in row.get('recipient_snapshot', []))
                   for row in marketing['campaigns'] if row.get('status') == 'sending')
    if len(pending) > max(0, _usage(marketing, timestamp)['remaining'] - reserved):
        raise MarketingError('Basic campaign allowance is already reserved by active deliveries', 429)
    for email in pending:
        _marketing_footer(state, email, None, unsubscribe_url)
    campaign.setdefault('recipient_snapshot', audience)
    campaign.update(status='sending', claim_token=uuid4().hex, claimed_at=timestamp, updated_at=timestamp)
    state['marketing'] = marketing
    return deepcopy(campaign)

def dispatch_campaign(state, campaign_id, *, claim_token, send_mail, find_sent=None, collection_url=None, business_address=None, unsubscribe_url=None, now=None):
    """Send on a fresh detached state OUTSIDE the workspace lock.

    The caller subsequently passes this receipt to complete_campaign against its
    newest locked state. Never save this detached whole state over current data.
    """
    timestamp = _schedule_time(now or _now(), 'now').isoformat()
    marketing = get_marketing(state); campaign = _entity(marketing['campaigns'], campaign_id, 'campaign')
    if campaign.get('status') != 'sending' or not claim_token or campaign.get('claim_token') != claim_token:
        raise MarketingError('Campaign claim is not current', 409)
    # Only frozen addresses still explicitly subscribed at dispatch are eligible.
    eligible = set(_current_audience(state, marketing, campaign))
    remaining = [address for address in campaign.get('recipient_snapshot', []) if address in eligible]
    if not remaining:
        campaign.update(status='skipped', completed_at=timestamp, updated_at=timestamp,
                        last_error='No originally selected opted-in contacts remain')
        result = {'campaign': campaign, 'send_summary': {'recipients': 0, 'sent': 0, 'failed': 0, 'unknown': 0}}
    else:
        try:
            result = _send_campaign(state, marketing, campaign, timestamp, send_mail, find_sent, collection_url, business_address, unsubscribe_url)
            campaign['completed_at'] = timestamp
        except MarketingError as exc:
            campaign.update(status='failed', completed_at=timestamp, updated_at=timestamp, last_error=str(exc))
            result = {'campaign': campaign, 'send_summary': {'recipients': len(remaining), 'sent': 0, 'failed': len(remaining), 'unknown': 0}}
    entries = [deepcopy(row) for row in marketing.get('delivery_ledger', [])
               if row.get('delivery_key') in {hashlib.sha256((campaign_id + '|' + address).encode()).hexdigest()
                                              for address in campaign.get('recipient_snapshot', [])}]
    return {**deepcopy(result), 'claim_token': claim_token, 'ledger_entries': entries}


def complete_campaign(state, campaign_id, delivery, *, claim_token, now=None):
    """Merge only this claim's delivery evidence into the NEWEST locked state.

    Adapter-only input, never exposed as a customer action. Contacts, settings,
    unrelated campaigns and their receipts are preserved. Completion is idempotent.
    """
    delivery = _object(delivery, 'campaign delivery')
    payload_campaign = _object(delivery.get('campaign'), 'delivered campaign')
    if payload_campaign.get('id') != campaign_id or delivery.get('claim_token') != claim_token:
        raise MarketingError('Campaign delivery belongs to another claim', 409)
    try:
        digest = hashlib.sha256(json.dumps(delivery, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()).hexdigest()
    except (TypeError, ValueError) as exc:
        raise MarketingError('Campaign delivery must contain finite JSON values') from exc
    marketing = get_marketing(state); campaign = _entity(marketing['campaigns'], campaign_id, 'campaign')
    if campaign.get('completed_claim_token') == claim_token and campaign.get('completion_sha256') == digest:
        return {'campaign': deepcopy(campaign), 'idempotent': True}
    if campaign.get('status') != 'sending' or not claim_token or campaign.get('claim_token') != claim_token:
        raise MarketingError('Campaign claim is not current', 409)
    if payload_campaign.get('status') not in {'sent', 'partial', 'failed', 'unknown', 'skipped'}:
        raise MarketingError('Campaign delivery is not terminal', 409)
    frozen = campaign.get('recipient_snapshot', [])
    allowed_keys = {hashlib.sha256((campaign_id + '|' + email).encode()).hexdigest(): email for email in frozen}
    entries = delivery.get('ledger_entries')
    if not isinstance(entries, list):
        raise MarketingError('Campaign ledger evidence is required')
    summary = _object(delivery.get('send_summary'), 'send summary')
    counts = [summary.get(key) for key in ('recipients', 'sent', 'failed', 'unknown')]
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in counts) or counts[0] != sum(counts[1:]):
        raise MarketingError('Campaign send counts are inconsistent', 409)
    receipts = payload_campaign.get('delivery_receipts', {})
    if not isinstance(receipts, dict) or payload_campaign.get('recipient_snapshot') != frozen:
        raise MarketingError('Campaign frozen audience changed during delivery', 409)
    for email, receipt in receipts.items():
        key = hashlib.sha256((campaign_id + '|' + email).encode()).hexdigest()
        if (email not in frozen or not isinstance(receipt, dict) or receipt.get('email') != email or
                receipt.get('delivery_key') != key or receipt.get('status') not in {'sent', 'unknown', 'failed'} or
                not any(entry == receipt for entry in entries)):
            raise MarketingError('Campaign receipt is not bound to its recipient ledger', 409)
    if payload_campaign['status'] == 'sent' and (not counts[0] or counts[1] != counts[0] or
            sum(r.get('status') == 'sent' for r in receipts.values()) != counts[1]):
        raise MarketingError('Sent campaign requires confirmed recipient receipts', 409)
    if payload_campaign['status'] == 'skipped' and (any(counts) or entries or receipts):
        raise MarketingError('Skipped campaign cannot claim deliveries', 409)
    ledger = deepcopy(marketing.get('delivery_ledger', [])); by_key = {row.get('delivery_key'): row for row in ledger}
    for row in entries:
        if (not isinstance(row, dict) or row.get('delivery_key') not in allowed_keys or
                allowed_keys[row['delivery_key']] != row.get('email') or row.get('status') not in {'sent', 'unknown', 'failed'}):
            raise MarketingError('Delivery ledger contains evidence for another campaign', 409)
        if row['status'] == 'sent' and (not row.get('message_id') or not row.get('thread_id')):
            raise MarketingError('Sent campaign delivery requires native receipt ids', 409)
        existing = by_key.get(row['delivery_key'])
        if existing:
            if existing.get('status') == 'sent':
                if row.get('status') == 'sent' and row.get('message_id') != existing.get('message_id'):
                    raise MarketingError('A recipient has conflicting sent receipts', 409)
                continue
            if existing.get('status') == 'unknown' and row['status'] == 'failed':
                continue
            existing.clear();existing.update(deepcopy(row))
        else:
            ledger.append(deepcopy(row)); by_key[row['delivery_key']] = ledger[-1]
    allowed_fields = {'status', 'delivery_receipts', 'sent_at', 'updated_at', 'last_error', 'completed_at'}
    campaign.update({key: deepcopy(value) for key, value in payload_campaign.items() if key in allowed_fields})
    campaign.update(completed_claim_token=claim_token, completion_sha256=digest)
    marketing['delivery_ledger'] = ledger
    marketing['usage'] = _usage(marketing, _schedule_time(now or _now(), 'now').isoformat())
    state['marketing'] = marketing
    return {'campaign': deepcopy(campaign), 'send_summary': deepcopy(delivery.get('send_summary', {})), 'idempotent': False}


def _business_address(state, override=None):
    address = override if override is not None else state.get('studio_settings', {}).get('address', '')
    return _text(address, 'business address; complete your Studio business profile before sending', 2000, True)


def _marketing_footer(state, email, business_address, unsubscribe_url):
    address = _business_address(state, business_address)
    if not callable(unsubscribe_url):
        raise MarketingError('Campaign unsubscribe transport is unavailable', 503)
    url = _url(unsubscribe_url(email), 'unsubscribe URL')
    parsed = urlsplit(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.netloc:
        raise MarketingError('Campaign unsubscribe URL must be absolute')
    return address + '\nUnsubscribe: ' + url
