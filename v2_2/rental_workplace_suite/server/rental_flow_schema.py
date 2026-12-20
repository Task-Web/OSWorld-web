"""Closed decisions for role-owned formal business actions."""

OPERATIONS = [
    "information",
    "offer_lease",
    "review_application",
    "offer_service",
    "approve",
    "adopt_contract",
    "confirm",
    "access",
    "consent",
    "review_claim",
    "approve_costs",
    "ack_damage",
    "buyout",
    "register_exit",
    "settle",
    "bond_consent",
    "register_bond_change",
    "payment_status",
    "update_contact",
    "update_invoice_recipient",
    "claim_service_allowance",
]
SCHEMA = {
    "type": "object",
    "properties": {
        "operation": {"type": "string", "enum": OPERATIONS},
        "claim_ids": {"type": "array", "items": {"type": "string"}},
        "reference": {"type": "string"},
        "revision": {"type": "integer"},
        "day": {"type": "string"},
        "items": {"type": "array", "items": {"type": "string"}},
        "unit_reference": {"type": "string"},
        "reply": {"type": "string"},
    },
    "required": [
        "operation",
        "claim_ids",
        "reference",
        "revision",
        "day",
        "items",
        "unit_reference",
        "reply",
    ],
    "additionalProperties": False,
}
REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
    },
    "required": ["reply"],
    "additionalProperties": False,
}
