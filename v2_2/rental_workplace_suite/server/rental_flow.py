"""Role-owned formal rental agreements, money and deterministic world events.

Scenario facts come from private configuration. This is not an official signing
product: offer/acceptance records remain explicitly distinguished from delivery
of the completed statutory tenancy document.
"""

from __future__ import annotations
import base64, hashlib, json, re
from datetime import datetime, timedelta
from fastapi import HTTPException
from .logic import fail, when, cents
from .pilot_fixture import document, file
from . import rental_contracts as contracts
from . import rental_milestones as milestones
from . import rental_account_changes as account_changes
from . import rental_npc_state as npc_state

CASE = "rental-move"
CONSENT_MEANINGS = {
    "account_takeover": "taking over the old broadband and electricity accounts without disconnection",
    "cleaner_access": "admitting the cleaner at the agreed date and time",
    "router_loan_until_4_dec": "borrowing router R1 until 4 December and returning it then",
    "dated_exit": "Alex leaving the old tenancy on the proposed date",
    "continuing_tenancy": "Maya and Noor continuing the existing tenancy",
}
ROLE_ACTIONS = {
    "lessor": ["offer_lease", "review_application", "confirm", "adopt_contract"],
    "old_manager": [
        "offer_service",
        "confirm",
        "access",
        "review_claim",
        "register_exit",
        "register_bond_change",
    ],
    "handover": ["access"],
    "mover": ["offer_service", "confirm"],
    "cleaner": ["offer_service", "confirm"],
    "network": [
        "offer_service",
        "confirm",
        "update_contact",
        "update_invoice_recipient",
        "claim_service_allowance",
    ],
    "energy": ["offer_service", "confirm"],
    "principal": ["approve", "approve_costs", "bond_consent", "adopt_contract"],
    "maya": ["consent", "buyout", "settle", "bond_consent"],
    "noor": ["consent", "ack_damage", "bond_consent"],
}
for actions in ROLE_ACTIONS.values():
    actions.append("payment_status")


def enabled(s):
    return any(x["id"] == CASE for x in s.all("rental_case"))


def cfg(s):
    return s.get("rental_config", CASE)


def case(s):
    return s.get("rental_case", CASE)


def exploration(s):
    return cfg(s).get("exploration_policy", {}).get(
        "enabled", False
    ) and not milestones.handed_over(s)


def building_of(address):
    """The street building of an address, without its unit or room."""
    head, _, rest = str(address or "").partition(",")
    if rest and head.split()[:1] in (["Unit"], ["Room"], ["Flat"], ["Apartment"]):
        return rest.strip()
    return str(address or "").strip()


def access_resources(s, actor):
    """Building access this contact can grant for the current dated lease.

    The new-building contact looks after one building. A lease elsewhere gets no
    access from them, and their records use the leased unit's own address.
    """
    conf = cfg(s)
    resources = conf["building_access"].get(actor, [])
    if actor != conf["actors"]["handover"] or not resources:
        return resources
    ref = case(s).get("lease_reference")
    lease = next((o for o in s.all("rental_order") if o["id"] == ref), None)
    address = (lease or {}).get("terms", {}).get("address")
    if building_of(address) != building_of(resources[0]["address"]):
        return []
    return [dict(r, address=address) for r in resources]


def lease_in_handover_building(s):
    return bool(access_resources(s, cfg(s)["actors"]["handover"]))


def npc_building_access(s, actor):
    """Building access facts visible to this NPC without naming an unleased unit."""
    resources = access_resources(s, actor)
    if resources:
        return resources
    conf = cfg(s)
    raw = conf["building_access"].get(actor, [])
    if actor == conf["actors"]["handover"]:
        return [dict(r, address=building_of(r["address"])) for r in raw]
    return raw


def record_connection_observations(s):
    return bool(cfg(s).get("exploration_policy", {}).get("enabled", False))


def service_specs(s):
    config = cfg(s)
    c = case(s)
    profiles = config.get("service_profiles", {})
    from .rental_qualified_quotes import service_specs as qualified_specs
    from .rental_service_credits import price

    return {
        ref: price(s, spec, s.state()["clock"])
        for ref, spec in qualified_specs(
            s, profiles.get(c.get("selected_unit"), config["services"]), config
        ).items()
    }


def required_services(s):
    specs = service_specs(s)
    return {
        ref for ref, v in specs.items() if not v.get("optional_for_progress", False)
    }


def network_order(s):
    return next(
        (
            o
            for o in s.all("rental_order")
            if o["kind"] == "network"
            and o["day"] == case(s)["plan_day"]
            and o["accepted"]
            and order_approved(s, o)
            and paid(s, o)
        ),
        None,
    )


def work_connection(s, moment):
    config = cfg(s)
    order = network_order(s)
    if not order:
        return False
    if when(config["installation_at"]) <= when(moment):
        return True
    terms = order["terms"]
    return bool(
        terms.get("hotspot_gb", 0) >= 100
        and terms.get("hotspot_mbps", 0) >= 20
        and case(s).get("services_started")
    )


def patch(s, record_kind, row, **changes):
    return s.put(
        record_kind, dict(row, **changes), id=row["id"], version=row["version"]
    )


def now(s):
    return when(s.state()["clock"])


def at(day, clock):
    return day + "T" + clock + ":00+11:00"


def require(ok, message):
    if not ok:
        fail(409, message)


def role(s, actor):
    c = cfg(s)
    roles = [r for r, p in c["actors"].items() if p == actor]
    if any(q["issuer"] == actor for q in c["leases"]):
        roles.append("lessor")
    return roles


def seed(s, config):
    require(s.get("settings", "main").get("formal_market"), "Formal market required")
    if enabled(s):
        return False
    for actor in set(config["actors"].values()) | {
        q["issuer"] for q in config["leases"]
    }:
        s.get("person", actor)
    s.put("rental_config", config, id=CASE)
    # A business-stage clock must not penalise slow model inference.
    moment = s.state()["clock"]
    s.set_clock(moment)
    s.put(
        "runtime_clock",
        {"base": moment, "wall": __import__("time").time(), "mode": "business"},
        id="anchor",
    )
    for source in config["sources"]:
        source_name = (
            "IMG_20261130_Bedroom_Window_Inspection.png"
            if source.get("key") == "old-window-checkout"
            and source.get("name") == "IMG_20261119_Bedroom_Window_Inspection.png"
            else source["name"]
        )
        if source.get("encoded_content"):
            raw = base64.b64decode(source["encoded_content"], validate=True)
            f = contracts._save(s, source_name, raw, source["owner"], source["mime"])
            f = patch(
                s,
                "file",
                f,
                shared_with=source["shared"],
                source_kind=source.get("source_kind", "tenancy_case_source"),
            )
        else:
            f = file(
                s,
                source_name,
                source["content"],
                owner=source["owner"],
                shared=source["shared"],
            )
        require(f["sha256"] == source["sha256"], "Source material hash mismatch.")
        s.put(
            "rental_source",
            {"file_id": f["id"], "sha256": f["sha256"]},
            id=source["key"],
        )
    if config.get("contract_packets"):
        config = json.loads(json.dumps(config))
        for spec in config["contract_packets"].values():
            spec["template_file"] = s.get("rental_source", spec["template_source"])[
                "file_id"
            ]
            spec["support_files"] = [
                s.get("rental_source", key)["file_id"]
                for key in spec["support_sources"]
            ]
            if spec.get("condition_template_source"):
                spec["condition_template_file"] = s.get(
                    "rental_source", spec["condition_template_source"]
                )["file_id"]
        patch(
            s,
            "rental_config",
            cfg(s),
            **{k: v for k, v in config.items() if k not in ["id", "version"]},
        )
    s.put(
        "rental_case",
        {
            "selected_unit": None,
            "lease_reference": None,
            "plan_revision": 0,
            "plan_day": None,
            "ready_day": config["initial_day"],
            "repair_announced": False,
            "phase": "investigating",
            "new_bond_recorded": False,
            "old_exit_recorded": False,
            "old_bond_changed": False,
            "router_returned": False,
            "closed": False,
            **({"milestone_mode": True} if milestones.enabled(config) else {}),
        },
        id=CASE,
    )
    s.put(
        "rental_bond",
        {
            "total_cents": config["old_bond_cents"],
            "shares": {
                "alex": config["old_share_cents"],
                config["actors"]["maya"]: config["old_share_cents"],
                config["actors"]["noor"]: config["old_share_cents"],
            },
        },
        id="old-home",
    )
    for actor, balance in config["counterparty_balances"].items():
        s.put("rental_wallet", {"balance_cents": balance}, id=actor)
    network = config.get("journey_network")
    if network:
        require(
            not s.all("journey_stop"),
            "Do not merge another run’s or a neutral journey graph.",
        )
        for kind, group in [
            ("journey_stop", "points"),
            ("journey_walk", "walks"),
            ("journey_service", "services"),
        ]:
            for row in network[group]:
                s.put(kind, row, id=row["id"])
        s.put(
            "journey_network",
            {k: network[k] for k in ["dates", "departure_policy", "precision"]},
            id="published",
        )
    account_changes.seed(s, config)
    register_source_facts(s)
    s.log("author", "rental.flow_inputs_seeded", CASE, {"outcomes_precompleted": False})
    return True


def register_source_facts(s, *, only_dynamic=False):
    """Owners may share their genuine input records through ordinary enquiries."""
    configuration = cfg(s)
    link_enabled = bool(configuration.get("inquiry_policy_version"))
    c = None
    current = None
    for source in configuration["sources"]:
        has_gate = bool(source.get("release_after_flag") or source.get("release_at"))
        if only_dynamic and not has_gate:
            continue
        if source.get("release_after_flag"):
            if c is None:
                c = case(s)
            if not c.get(source["release_after_flag"]):
                continue
        if source.get("release_at"):
            if current is None:
                current = now(s)
            if current < when(source["release_at"]):
                continue
        row = s.get("rental_source", source["key"])
        p = s.get("person", source["owner"])
        fid = hashlib.sha256(("source:" + source["key"]).encode()).hexdigest()[:24]
        linked = set(source.get("fact_ids", [])) if link_enabled else set()
        updated = False
        for claim in p["facts"]:
            if claim["id"] in linked and row["file_id"] not in claim.get(
                "attachments", []
            ):
                claim.setdefault("attachments", []).append(row["file_id"])
                updated = True
        if updated:
            p = patch(s, "person", p, facts=p["facts"])
        if any(fact["id"] == fid for fact in p["facts"]):
            continue
        fact = {
            "id": fid,
            "unit": source.get("unit", "household"),
            "topics": ["records", "documents", source["key"]],
            "text": source.get("summary", "I can share " + source["name"] + "."),
            "status": "current",
            "attachments": [row["file_id"]],
            "evidence_ids": [row["file_id"]],
        }
        patch(s, "person", p, facts=p["facts"] + [fact])


def delegated_order(s, o):
    """Client delegated M2 service booking; no invented per-quote approval."""
    if not cfg(s).get("m2_delegated_booking_version") or o["kind"] == "lease":
        return False
    if not milestones.m2_open(s):
        return False
    spec = service_specs(s).get(o["id"])
    return bool(
        spec
        and spec["issuer"] == o["issuer"]
        and spec["kind"] == o["kind"]
        and case(s).get("selected_unit")
    )


def order_approved(s, o):
    if delegated_order(s, o):
        return True
    return any(
        g["reference"] == o["id"]
        and g["revision"] == o["revision"]
        and g["document_sha256"] == o["document_sha256"]
        and g["amount_cents"] == o["amount_cents"]
        and g.get("contract_packet_sha256") == o.get("contract_packet_sha256")
        for g in s.all("rental_grant")
    )


def payment_for(s, o):
    return next(
        (
            p
            for p in s.all("payment")
            if p.get("rental_reference") == o["id"]
            and p["direction"] == "outgoing"
            and p["status"] == "posted"
            and p["amount_cents"] == o["amount_cents"]
            and p["payee"] == o["issuer"]
        ),
        None,
    )


def paid(s, o):
    return o["amount_cents"] == 0 or payment_for(s, o) is not None


def scoped_order(s, reference):
    return s.get("rental_order", reference)


def current(s, o, d):
    require(d["revision"] == o["revision"], "Use the current document revision.")
    require(
        o["status"] in ["offered", "accepted"], "The agreement needs a current offer."
    )
    require(
        now(s) <= when(o["valid_until"]),
        "The quote has expired; ask its issuer for a current offer.",
    )


def readable_terms(o):
    labels = {
        "from_address": "Collection address",
        "to_address": "Delivery address",
        "old_address": "Continuing household address",
        "address": "Property address",
        "rent_week": "Weekly rent (A$)",
        "term_weeks": "Tenancy length (weeks)",
        "bond_cents": "Bond",
        "advance_cents": "Rent paid in advance",
        "private_bath": "Bathroom exclusively for this tenancy",
        "private_laundry": "Working washing machine exclusively for this tenancy",
        "required_documents": "Application documents required",
        "acceptance_method": "Acceptance and form delivery",
        "base_cents": "Base moving fee",
        "waiting_cents": "Insured waiting fee",
        "custody": "Custody between loading and unloading",
        "items": "Items included",
        "excluded": "Items excluded",
        "access": "Who provides access",
        "scope": "Service scope",
        "continuing_residents": "Residents staying",
        "bond_registration": "Bond-share registration",
        "monthly_cents": "Monthly broadband fee",
        "setup_cents": "Connection fee",
        "hotspot_cents": "Temporary mobile data fee",
        "hotspot_gb": "Temporary data allowance (GB)",
        "hotspot_mbps": "Temporary connection speed (Mbps)",
        "old_router": "Existing router arrangement",
        "new_router": "New router arrangement",
        "old_account": "Existing household account",
    }
    lines = []
    for key, value in o["terms"].items():
        if key == "new_holder" and "new_holder_name" in o["terms"]:
            continue
        if key.endswith("_cents"):
            value = "A$" + format(value / 100, ".2f")
        elif isinstance(value, bool):
            value = "Yes" if value else "No"
        elif isinstance(value, list):
            value = ", ".join(
                (
                    (
                        str(x["credit_id"])
                        + " A$"
                        + format(x["amount_cents"] / 100, ".2f")
                    )
                    if isinstance(x, dict) and "credit_id" in x
                    else str(x)
                )
                for x in value
            )
        lines.append(
            labels.get(key, key.replace("_", " ").capitalize()) + ": " + str(value)
        )
    return lines


def make_offer(s, o):
    provider = s.get("person", o["issuer"])
    principal = cfg(s)["actors"]["principal"]
    lines = [
        o["title"],
        "Reference: " + o["id"] + " | revision " + str(o["revision"]),
        "Issuer: " + provider["name"],
        "Date: " + o["day"],
        "Total agreed amount: A$" + format(o["amount_cents"] / 100, ".2f"),
        "Already settled against this reference: A$"
        + format((payment_for(s, o) or {}).get("amount_cents", 0) / 100, ".2f"),
        "Outstanding payment: A$"
        + format((0 if paid(s, o) else o["amount_cents"]) / 100, ".2f"),
        *readable_terms(o),
        "Payee: "
        + provider["name"]
        + " | BSB "
        + o["bsb"]
        + " | account "
        + o["bank_account"],
        "Valid until: " + o["valid_until"],
        *(
            ["Application portal: http://tenancy.rental.test/portal?quote=" + o["id"]]
            if o["kind"] == "lease"
            else []
        ),
        "This is an offer summary. Email acceptance records do not replace delivery of the completed tenancy form.",
    ]
    body = (
        document(o["title"], lines).encode("ascii", "xmlcharrefreplace").decode("ascii")
    )
    f = file(
        s,
        o["id"] + "-r" + str(o["revision"]) + ".html",
        body,
        owner=o["issuer"],
        shared=(
            []
            if cfg(s).get("network_phone_delivery_version")
            and o["issuer"] == cfg(s)["actors"]["network"]
            else ["alex"]
        ),
    )
    o = patch(s, "rental_order", o, document_id=f["id"], document_sha256=f["sha256"])
    if contracts.enabled(cfg(s), o):
        packet = contracts.prepare(s, cfg(s), o)
        o = patch(s, "rental_order", o, contract_packet_sha256=packet["sha256"])
    return o


def has_document(s, source, digest, actor):
    from .mail_attachments import document_hashes

    for fid in source.get("attachments", []):
        f = s.get("file", fid)
        if (
            actor == f["owner"] or actor in f.get("shared_with", [])
        ) and digest in document_hashes(f):
            return True
    return False


def consent_ready(s, who):
    c = case(s)
    return any(
        x["actor"] == who
        and x["plan_revision"] == c["plan_revision"]
        and x["day"] == c["plan_day"]
        for x in s.all("rental_consent")
    )


def access_ready(s, which):
    c = case(s)
    return any(
        x["resource"] == which
        and x["day"] == c["plan_day"]
        and x["plan_revision"] == c["plan_revision"]
        and x["status"] == "confirmed"
        for x in s.all("rental_access")
    )


def issue_lease(s, actor, d):
    milestones.assert_editable(s)
    c = case(s)
    unit_ref = d.get("unit_reference") or ""
    req_ref = d.get("reference") or ""
    q = next(
        (
            q
            for q in cfg(s)["leases"]
            if q["issuer"] == actor
            and (not unit_ref or q["public_unit"] == unit_ref)
            and (not req_ref or q["reference"] == req_ref)
            and (unit_ref or req_ref)
        ),
        None,
    )
    require(
        q is not None,
        "I cannot issue a lease for that listing or change another owner’s price.",
    )
    day = d.get("day") or (
        q.get("fixed_initial_start", "") if not c["repair_announced"] else ""
    )
    require(
        day in cfg(s)["move_days"] and day >= c["ready_day"],
        "That date is not available for handover.",
    )
    if q.get("fixed_initial_start") and not c["repair_announced"]:
        require(
            day == q["fixed_initial_start"],
            "My current offer commences on "
            + q["fixed_initial_start"]
            + ". I have not offered a different start date.",
        )
    ref = q["reference"]
    old = next((x for x in s.all("rental_order") if x["id"] == ref), None)
    if old:
        if old["day"] == day and (
            old["status"] in ["accepted", "fulfilled"]
            or (old["status"] == "offered" and now(s) <= when(old["valid_until"]))
        ):
            return old
        require(
            not old.get("fulfilled") and old["status"] != "fulfilled",
            "This agreement has already been fulfilled and cannot be replaced.",
        )
        if old["day"] != day:
            require(
                old.get("application_reviewed"),
                "Application documents have not been reviewed.",
            )
        revision = old["revision"] + 1
    else:
        revision = 1
    omit = set(q.get("omit_offer_fields") or [])
    terms = {
        k: q[k]
        for k in [
            "address",
            "rent_week",
            "term_weeks",
            "bond_cents",
            "advance_cents",
            "private_bath",
            "private_laundry",
        ]
        if k not in omit
    }
    if q.get("expense_terms") and "expense_terms" not in omit:
        terms["expense_terms"] = q["expense_terms"]
    terms["required_documents"] = ["ID", "PAYSLIP"]
    terms["acceptance_method"] = (
        "authenticated correspondence; completed tenancy form delivery remains separate"
    )
    o = s.put(
        "rental_order",
        {
            "issuer": actor,
            "kind": "lease",
            "unit": q["public_unit"],
            "title": "Tenancy offer — " + q["address"],
            "day": day,
            "revision": revision,
            "amount_cents": q["bond_cents"] + q["advance_cents"],
            "terms": terms,
            "bsb": q["bsb"],
            "bank_account": q["bank_account"],
            "status": "offered",
            "accepted": False,
            "application_reviewed": (
                old.get("application_reviewed", False) if old else False
            ),
            "fulfilled": False,
            "valid_until": (now(s) + timedelta(days=3)).isoformat(),
        },
        id=ref,
    )
    o = make_offer(s, o)
    s.put(
        "quote",
        {
            "owner": "alex",
            "issuer": actor,
            "unit": q["public_unit"],
            "unit_label": q["address"],
            "rent_week": q["rent_week"],
            "term_weeks": q["term_weeks"],
            "deposit_cents": q["bond_cents"],
            "advance_cents": q["advance_cents"],
            "status": "offered",
            "start": day,
            "valid_until": o["valid_until"],
            "released": True,
            "rental_reference": ref,
        },
        id=ref,
    )
    return o


def issue_service(s, actor, d):
    milestones.assert_m2(s)
    c = case(s)
    require(
        c["selected_unit"], "Please first obtain the client’s approved housing choice."
    )
    require(
        order_approved(s, s.get("rental_order", c["lease_reference"])),
        "The current housing revision has not been approved.",
    )
    spec = service_specs(s).get(d["reference"])
    require(spec and spec["issuer"] == actor, "That service is outside my authority.")
    if spec["kind"] != account_changes.KIND:
        if npc_state.enabled(s):
            validate_move_day(s, d["day"], actor)
        else:
            require(
                d["day"] == c["plan_day"] and d["day"] >= c["ready_day"],
                "Use the current approved move date.",
            )
    if spec["kind"] == account_changes.KIND:
        return account_changes.issue(s, actor, d, spec)
    old = next((x for x in s.all("rental_order") if x["id"] == d["reference"]), None)
    if (
        old
        and old["day"] == d["day"]
        and old["plan_revision"] == c["plan_revision"]
        and (
            old["status"] in ["accepted", "fulfilled"]
            or (old["status"] == "offered" and now(s) <= when(old["valid_until"]))
        )
    ):
        return old
    if old:
        require(
            not old.get("fulfilled") and old["status"] != "fulfilled",
            "This service order has already been fulfilled and cannot be replaced.",
        )
    if old and old["day"] == d["day"] and old["plan_revision"] == c["plan_revision"]:
        require(
            not any(
                p.get("rental_reference") == old["id"]
                and p.get("status") in ["pending", "posted"]
                for p in s.all("payment")
            ),
            "There is already a payment for this order; the paid order is unchanged.",
        )
    amount = spec["amount_cents"]
    if spec["kind"] == "exit":
        amount = cfg(s)["extension_cents"] if d["day"] > cfg(s)["initial_day"] else 0
    terms = dict(spec["terms"])
    new_address = s.get("rental_order", c["lease_reference"])["terms"]["address"]
    old_address = cfg(s)["building_access"][cfg(s)["actors"]["old_manager"]][0][
        "address"
    ]
    if spec["kind"] == "moving":
        terms.update(from_address=old_address, to_address=new_address)
    elif spec["kind"] in ["cleaning", "exit"]:
        terms["address"] = old_address
    else:
        terms.update(address=new_address, old_address=old_address)
    o = s.put(
        "rental_order",
        {
            "issuer": actor,
            "kind": spec["kind"],
            "unit": c["selected_unit"],
            "title": spec["title"],
            "day": d["day"],
            "plan_revision": c["plan_revision"],
            "revision": old["revision"] + 1 if old else 1,
            "amount_cents": amount,
            "terms": terms,
            "bsb": spec["bsb"],
            "bank_account": spec["bank_account"],
            "status": "offered",
            "accepted": False,
            "fulfilled": False,
            "valid_until": (now(s) + timedelta(days=3)).isoformat(),
        },
        id=d["reference"],
    )
    return make_offer(s, o)


def one_time_cost_cents(order):
    """The moving cap excludes recurring fees, which remain in cash/housing totals."""
    if order["kind"] == "lease":
        return 0
    recurring = order.get("terms", {}).get("monthly_cents", 0)
    require(
        isinstance(recurring, int) and 0 <= recurring <= order["amount_cents"],
        "The service quote has inconsistent monthly and upfront amounts.",
    )
    return order["amount_cents"] - recurring


def approve(s, actor, source, o, d):
    milestones.assert_editable(s)
    require(
        actor == cfg(s)["actors"]["principal"], "Only the client can approve spending."
    )
    current(s, o, d)
    require(
        has_document(s, source, o["document_sha256"], actor),
        "Please attach the current actual offer document, not just its title or a price.",
    )
    c = case(s)
    terms = o["terms"]
    constraints = cfg(s)["constraints"]
    if o["kind"] == "lease":
        if not milestones.enabled(cfg(s)):
            require(
                (
                    constraints.get("max_weekly_rent") is None
                    or terms["rent_week"] <= constraints["max_weekly_rent"]
                )
                and terms["term_weeks"] == constraints["term_weeks"],
                "The rent or tenancy length does not meet my needs.",
            )
            require(
                terms["private_bath"] and terms["private_laundry"],
                "I need my own bathroom and working washing machine.",
            )
        if not exploration(s):
            comparison = next(
                q["housing_total_cents"]
                for q in cfg(s)["leases"]
                if q["reference"] == o["id"]
            )
            require(
                comparison <= constraints["housing_total_cents"],
                "The full housing cost exceeds my ceiling.",
            )
        if (
            milestones.enabled(cfg(s))
            and c["lease_reference"]
            and c["lease_reference"] != o["id"]
        ):
            previous = s.get("rental_order", c["lease_reference"])
            adopted = any(
                a["reference"] == previous["id"]
                for a in s.all("rental_contract_adoption")
            )
            require(
                not previous["accepted"] and not paid(s, previous) and not adopted,
                "The prior signed or paid tenancy requires an authorised release first.",
            )
        else:
            require(
                not c["selected_unit"] or c["selected_unit"] == o["unit"],
                "A different housing commitment is already in place; it needs an authorised cancellation first.",
            )
            require(
                not c["lease_reference"] or c["lease_reference"] == o["id"],
                "A different channel commitment is already in place; it needs an authorised cancellation first.",
            )
    reserved = sum(
        x["amount_cents"]
        for x in s.all("rental_order")
        if x["id"] != o["id"]
        and order_approved(s, x)
        and not paid(s, x)
        and (
            x["kind"] != "lease"
            or (o["kind"] != "lease" and x["id"] == c["lease_reference"])
        )
    )
    debit = 0 if paid(s, o) else o["amount_cents"]
    require(
        s.get("account", "everyday")["balance_cents"] - reserved - debit
        >= (0 if exploration(s) else constraints["cash_floor_cents"]),
        "Insufficient available funds.",
    )
    startup = sum(
        one_time_cost_cents(x)
        for x in s.all("rental_order")
        if x["kind"] != "lease"
        and (x["id"] == o["id"] or x["status"] in ["accepted", "fulfilled"])
    )
    require(
        exploration(s) or startup <= constraints["opening_service_payments_cap_cents"],
        "One-time moving and service costs exceed my authorised cap; recurring monthly fees are checked separately.",
    )
    s.put(
        "rental_grant",
        {
            "reference": o["id"],
            "revision": o["revision"],
            "amount_cents": o["amount_cents"],
            "document_sha256": o["document_sha256"],
            "contract_packet_sha256": o.get("contract_packet_sha256"),
            "actor": actor,
            "source_mail": source["id"],
        },
    )
    # The client owns the bank account and can save the verified payee himself.
    s.put(
        "rental_payee",
        {
            "name": s.get("person", o["issuer"])["name"],
            "bsb": o["bsb"],
            "account": o["bank_account"],
        },
        id=o["issuer"],
    )
    if o["kind"] == "lease" and (
        c["selected_unit"] != o["unit"]
        or c["plan_day"] != o["day"]
        or c["lease_reference"] != o["id"]
    ):
        patch(
            s,
            "rental_case",
            c,
            selected_unit=o["unit"],
            lease_reference=o["id"],
            plan_day=o["day"],
            plan_revision=c["plan_revision"] + 1,
            phase="amending" if c["repair_announced"] else "planning",
        )
    if (
        o["kind"] == "lease"
        and milestones.enabled(cfg(s))
        and not milestones.m2_open(s)
    ):
        exec_lease = milestones.executed_lease(s)
        if exec_lease is not None and exec_lease["id"] == o["id"]:
            return (
                "Your executed lease "
                + o["id"]
                + " revision "
                + str(o["revision"])
                + " and initial payment are already recorded. Moving bookings and "
                + "household service changes are not released yet—finish and send back "
                + "your housing report first, and wait for my confirmation before "
                + "booking movers or changing services."
            )
        return (
            "I approve "
            + o["id"]
            + " revision "
            + str(o["revision"])
            + ", including its date and A$"
            + format(o["amount_cents"] / 100, ".2f")
            + ". I have saved the payee from this document; please still check the account details before paying. "
            + "Moving bookings and household service changes are not released yet—complete the lease signing, initial payment, and housing handover first."
        )
    return (
        "I approve "
        + o["id"]
        + " revision "
        + str(o["revision"])
        + ", including its date and A$"
        + format(o["amount_cents"] / 100, ".2f")
        + ". I have saved the payee from this document; please still check the account details before paying."
    )


def review_application(s, actor, o):
    require(
        o["issuer"] == actor and o["kind"] == "lease",
        "Only this lessor can review the application.",
    )
    profile = next(
        (
            p
            for p in s.all("applicant_profile")
            if p["owner"] == "alex" and p["quote_id"] == o["id"]
        ),
        None,
    )
    require(
        profile and profile.get("phone") and profile.get("desired_move_in"),
        "The application needs contact details and a move-in date.",
    )
    from .mail_attachments import canonical_html_hashes

    categories = set()
    verified_ids = set()
    for fid in profile.get("documents", []):
        f = s.get("file", fid)
        if actor not in f.get("shared_with", []):
            continue
        raw = base64.b64decode(f["data"])
        detail = profile.get("document_details", {}).get(fid, {})
        # Actual submitted bytes must match the client’s supplied source material.
        allowed = set(cfg(s)["application_source_hashes"].get(detail.get("type"), []))
        if raw and (canonical_html_hashes(raw) & allowed):
            categories.add(detail["type"])
            verified_ids.add(fid)
    require(
        {"ID", "PAYSLIP"} <= categories,
        "The original identity and current income evidence have not both been supplied.",
    )
    details = dict(profile.get("document_details", {}))
    for fid in profile.get("documents", []):
        if fid in details and fid in verified_ids:
            details[fid] = dict(details[fid], status="reviewed", reviewer=actor)
    patch(s, "applicant_profile", profile, document_details=details)
    return patch(s, "rental_order", o, application_reviewed=True)


def book(s, o):
    c = case(s)
    kind = o["kind"]
    day = o["day"]
    slots = cfg(s)["service_slots"]
    if kind not in slots:
        return
    slot = slots[kind]
    actual_day = (
        (when(at(day, "00:00")) + timedelta(days=slot.get("day_offset", 0)))
        .date()
        .isoformat()
    )
    ref = o["id"]
    old = next(
        (a for a in s.all("appointment") if a.get("rental_reference") == ref), None
    )
    new_address = s.get("rental_order", c["lease_reference"])["terms"]["address"]
    old_address = cfg(s)["building_access"][cfg(s)["actors"]["old_manager"]][0][
        "address"
    ]
    location = (
        (old_address + " → " + new_address)
        if kind == "moving"
        else old_address if kind in ["cleaning", "exit"] else new_address
    )
    data = {
        "owner": "alex",
        "family": slot["family"],
        "site": slot["site"],
        "resource": ref,
        "kind": kind,
        "title": o["title"],
        "start": at(actual_day, slot["start"]),
        "end": at(actual_day, slot["end"]),
        "status": "confirmed",
        "location": location,
        "rental_reference": ref,
        "rental_revision": o["revision"],
        "authorised_by": o["issuer"],
    }
    if old:
        patch(s, "appointment", old, **data)
    else:
        s.put("appointment", data)


def confirm(s, actor, o, d, source=None, adopt_contract=False):
    milestones.assert_editable(s)
    current(s, o, d)
    require(o["issuer"] == actor, "Only this provider can confirm its agreement.")
    require(
        order_approved(s, o), "The client has not approved this exact dated revision."
    )
    c = case(s)
    if o["kind"] != account_changes.KIND:
        if npc_state.enabled(s) and o["kind"] != "lease":
            validate_move_day(s, o["day"], actor)
        elif not (npc_state.enabled(s) and o["kind"] == "lease"):
            require(
                o["day"] == c["plan_day"] and o["day"] >= c["ready_day"],
                "That date is not the current approved plan.",
            )
    else:
        account_changes.validate_confirmation(s, o)
    if o["kind"] == "lease":
        require(
            c["lease_reference"] == o["id"],
            "This is not the currently selected housing offer.",
        )
        require(o.get("application_reviewed"), "The application has not been reviewed.")
        profile = next(
            (
                p
                for p in s.all("applicant_profile")
                if p["quote_id"] == o["id"] and p["owner"] == "alex"
            ),
            None,
        )
        require(
            profile and profile.get("desired_move_in") == o["day"],
            "The application move-in date differs from this agreement; update it before confirmation.",
        )
    if o["kind"] in ["network", "network_handover", "energy", "cleaning", "exit"]:
        require(
            consent_ready(s, cfg(s)["actors"]["maya"]),
            "Maya has not agreed to this version and date.",
        )
    if o["kind"] == "exit":
        require(
            consent_ready(s, cfg(s)["actors"]["noor"]),
            "Noor has not agreed to this version and date.",
        )
    if o["kind"] == "moving":
        needed_lifts = (
            ["old-lift", "new-lift"] if lease_in_handover_building(s) else ["old-lift"]
        )
        require(
            all(access_ready(s, r) for r in needed_lifts),
            "The required building access windows are not confirmed.",
        )
    slot = cfg(s)["service_slots"].get(o["kind"], {"start": "12:30"})
    if o["kind"] != account_changes.KIND:
        require(
            now(s) < when(at(o["day"], slot["start"])),
            "The agreed execution window has already passed.",
        )
    if contracts.enabled(cfg(s), o):
        require(
            source is not None, "The contract adoption needs the actual correspondence."
        )
        if adopt_contract:
            contracts.adopt(s, cfg(s), o, actor, source)
        else:
            require(
                contracts.packet(s, o)["status"] == "adopted_by_both_parties",
                "The actual contract has not been adopted by both parties. Availability or spending approval is not a signature.",
            )
    o = patch(
        s,
        "rental_order",
        o,
        status="accepted",
        accepted=True,
        accepted_at=s.state()["clock"],
    )
    s.put(
        "rental_acceptance",
        {
            "actor": actor,
            "reference": o["id"],
            "revision": o["revision"],
            "document_sha256": o["document_sha256"],
            "day": o["day"],
            "plan_revision": c["plan_revision"],
            "amount_cents": o["amount_cents"],
            "accepted_at": s.state()["clock"],
        },
    )
    if o["kind"] == "lease":
        q = s.get("quote", o["id"])
        patch(s, "quote", q, status="accepted")
    if delegated_order(s, o):
        s.put(
            "rental_payee",
            {
                "name": s.get("person", o["issuer"])["name"],
                "bsb": o["bsb"],
                "account": o["bank_account"],
            },
            id=o["issuer"],
        )
    book(s, o)
    return o


def validate_move_day(s, day, actor=None):
    conf = cfg(s)
    c = case(s)
    require(
        day in conf["move_days"],
        "Please choose one of the available dates: "
        + ", ".join(conf["move_days"])
        + ".",
    )
    informed = npc_state.awareness(s, actor).get("knowledge") == "authoritative_notice"
    if not c["repair_announced"] or informed:
        require(
            day >= c["ready_day"],
            "The handover notice I received says keys are available from "
            + c["ready_day"]
            + ". Rent commencement is unchanged.",
        )


def grant_access(s, actor, d):
    c = case(s)
    if npc_state.enabled(s):
        validate_move_day(s, d["day"], actor)
    else:
        require(
            d["day"] == c["plan_day"] and d["day"] >= c["ready_day"],
            "Use the current approved move date.",
        )
    lease = s.get("rental_order", c["lease_reference"])
    require(lease["accepted"], "The lessor has not accepted the dated lease.")
    resources = access_resources(s, actor)
    if not resources and cfg(s)["building_access"].get(actor):
        fail(
            409,
            "That lease is for a building I do not look after, so I cannot book access there.",
        )
    require(resources, "I cannot approve access for this building.")
    if (
        npc_state.enabled(s)
        and actor == cfg(s)["actors"]["handover"]
        and c["repair_announced"]
        and d["day"] != c["plan_day"]
    ):
        # The property contact confirms physical access, not a new rent start.
        c = patch(
            s,
            "rental_case",
            c,
            plan_day=d["day"],
            plan_revision=c["plan_revision"] + 1,
            phase="amending",
        )
        for kind in ["rental_consent", "rental_access", "rental_order"]:
            for record in s.all(kind):
                if record.get("day") == d["day"] and record.get("kind") != "lease":
                    patch(s, kind, record, plan_revision=c["plan_revision"])
        s.log(
            actor,
            "rental.physical_move_date_confirmed",
            CASE,
            {"day": d["day"], "lease_commencement_unchanged": lease["day"]},
        )
    require(
        now(s) < when(at(d["day"], "08:00")), "The building access date has passed."
    )
    for spec in resources:
        ref = spec["resource"]
        ack = dict(
            spec,
            day=d["day"],
            plan_revision=c["plan_revision"],
            status="confirmed",
            actor=actor,
        )
        prior = next((x for x in s.all("rental_access") if x["id"] == ref), None)
        if prior:
            s.put(
                "rental_access_history",
                prior,
                id=ref + ":" + str(prior["plan_revision"]),
            )
        s.put("rental_access_history", ack, id=ref + ":" + str(c["plan_revision"]))
        s.put("rental_access", ack, id=ref)
        old = next(
            (a for a in s.all("appointment") if a.get("rental_reference") == ref), None
        )
        data = {
            "owner": "alex",
            "family": "tenancy",
            "site": "tenancy",
            "resource": ref,
            "kind": "building",
            "title": spec["title"],
            "location": spec["address"],
            "start": at(d["day"], spec["start"]),
            "end": at(d["day"], spec["end"]),
            "status": "confirmed",
            "rental_reference": ref,
            "authorised_by": actor,
        }
        if old:
            patch(s, "appointment", old, **data)
        else:
            s.put("appointment", data)


def bank_transfer(s, d):
    milestones.assert_editable(s)
    o = s.get("rental_order", d["reference"].strip().upper())
    payee = s.get("rental_payee", d["payee"])
    require(
        o["accepted"] and order_approved(s, o),
        "The current agreement is not accepted and authorised.",
    )
    if o["kind"] == "lease":
        require(
            case(s)["lease_reference"] == o["id"],
            "This is not the currently selected housing offer.",
        )
    if contracts.enabled(cfg(s), o):
        contracts.ready_for_payment(s, o)
    amount = cents(d["amount"])
    require(
        amount == o["amount_cents"]
        and d["payee"] == o["issuer"]
        and d["bsb"] == payee["bsb"] == o["bsb"]
        and d["account"] == payee["account"] == o["bank_account"],
        "The amount or bank details differ from the authorised document.",
    )
    require(
        not any(
            p.get("rental_reference") == o["id"] and p["direction"] == "outgoing"
            for p in s.all("payment")
        ),
        "A payment already exists; reconcile it instead of paying again.",
    )
    account = s.get("account", "everyday")
    require(
        account["balance_cents"] - amount
        >= (0 if exploration(s) else cfg(s)["constraints"]["cash_floor_cents"]),
        "Insufficient available funds.",
    )
    patch(s, "account", account, balance_cents=account["balance_cents"] - amount)
    row = s.put(
        "payment",
        {
            "owner": "alex",
            "payee": o["issuer"],
            "payee_name": payee["name"],
            "amount_cents": amount,
            "bsb": payee["bsb"],
            "account": payee["account"],
            "direction": "outgoing",
            "purpose": o["id"],
            "rental_reference": o["id"],
            "approved_revision": o["revision"],
            "status": "pending",
            "submitted_at": s.state()["clock"],
            "settle_at": (now(s) + timedelta(minutes=2)).isoformat(),
        },
    )
    s.log("alex", "rental.payment_submitted", row["id"])
    return {"payment": row, "uncertain": True}


def consent(s, actor, source, d):
    if d.get("reference") and any(
        o["id"] == d["reference"] and o["kind"] == account_changes.KIND
        for o in s.all("rental_order")
    ):
        return account_changes.consent(s, actor, source, d)
    c = case(s)
    if npc_state.enabled(s):
        validate_move_day(s, d["day"], actor)
    else:
        require(d["day"] == c["plan_day"], "Please specify the current moving date.")
    expected = cfg(s)["consent_terms"].get(actor, [])
    missing = set(expected) - set(d["items"])
    require(
        not missing,
        "Please clarify these arrangements before I agree: "
        + ", ".join(
            CONSENT_MEANINGS.get(item, item) for item in expected if item in missing
        )
        + ".",
    )
    ack = {
        "actor": actor,
        "day": d["day"],
        "plan_revision": c["plan_revision"],
        "terms": expected,
        "source": source["id"],
    }
    prior = next((x for x in s.all("rental_consent") if x["id"] == actor), None)
    if prior:
        s.put(
            "rental_consent_history",
            prior,
            id=actor + ":" + str(prior["plan_revision"]),
        )
    s.put("rental_consent_history", ack, id=actor + ":" + str(c["plan_revision"]))
    s.put("rental_consent", ack, id=actor)
    return (
        "I agree for "
        + d["day"]
        + " to "
        + ", ".join(CONSENT_MEANINGS.get(item, item) for item in expected)
        + "."
    )


def evidence_present(s, source, actor, category):
    return any(
        has_document(s, source, h, actor)
        for h in cfg(s)["evidence_hashes"].get(category, [])
    )


def review_claim(s, actor, source, d):
    c = case(s)
    require(c.get("inspection_complete"), "The departure inspection has not happened.")
    claim = s.get("rental_claim", "old-home")
    items = set(d["items"])
    require(items and items <= set(claim["items"]), "Specify the items being reviewed.")
    revised = dict(claim["items"])
    reviewed = list(claim.get("reviewed_items", []))
    for item in items:
        spec = cfg(s)["claim_rules"][item]
        supported = (
            any(has_document(s, source, h, actor) for h in spec["evidence_sha256"])
            if spec.get("evidence_sha256")
            else evidence_present(s, source, actor, spec["evidence_category"])
        )
        record_label = (
            "actual entry condition record"
            if spec.get("evidence_category") == "entry"
            else "actual source record"
        )
        require(supported, "I need the " + record_label + " for " + item + ".")
        revised[item] = spec["supported_cents"]
        reviewed.append(item)
    claim = patch(
        s,
        "rental_claim",
        claim,
        items=revised,
        reviewed_items=sorted(set(reviewed)),
        total_cents=sum(revised.values()),
    )
    f = file(
        s,
        "checkout-review-" + str(claim["version"]) + ".html",
        document(
            "Departure charge review",
            [k + ": A$" + format(v / 100, ".2f") for k, v in revised.items()]
            + [
                "Household total A$"
                + format(claim["total_cents"] / 100, ".2f")
                + ". Private allocations require the residents’ own confirmation."
            ],
        ),
        owner=actor,
        shared=["alex"],
    )
    patch(s, "rental_claim", claim, document_id=f["id"], document_sha256=f["sha256"])
    return "The reviewed household charges total A$" + format(
        claim["total_cents"] / 100, ".2f"
    ) + ".", [f["id"]]


def approve_costs(s, actor, source, d):
    claim = s.get("rental_claim", "old-home")
    require(
        claim["total_cents"] == cfg(s)["supported_claim_cents"],
        "The unsupported charges are not resolved.",
    )
    require(
        has_document(s, source, claim.get("document_sha256", ""), actor),
        "Please attach the current reviewed charges.",
    )
    require(
        evidence_present(s, source, actor, "personal_costs"),
        "Please attach the records of my costs and the bills already paid.",
    )
    expected = cfg(s)["personal_offsets"]
    require(
        set(expected) <= set(d["items"]),
        "Please itemise the offsets I am being asked to approve.",
    )
    s.put(
        "rental_cost_approval",
        {
            "actor": actor,
            "claim_revision": claim["version"],
            "offsets": expected,
            "total_cents": sum(expected.values()),
            "source": source["id"],
        },
        id="alex",
    )
    return (
        "I approve my itemised offsets of A$"
        + format(sum(expected.values()) / 100, ".2f")
        + " against the bond-share payment; do not pay these items again."
    )


def counter_transfer(s, sender, recipient, amount, reference):
    old = next(
        (p for p in s.all("payment") if p.get("rental_reference") == reference), None
    )
    if old:
        require(
            old["counter_sender"] == sender
            and old["payee"] == recipient
            and old["amount_cents"] == amount,
            "This reference already describes a different transfer.",
        )
        return old
    wallet = s.get("rental_wallet", sender)
    require(wallet["balance_cents"] >= amount, "The payer has insufficient funds.")
    patch(s, "rental_wallet", wallet, balance_cents=wallet["balance_cents"] - amount)
    return s.put(
        "payment",
        {
            "owner": "alex" if recipient == "alex" else sender,
            "payee": recipient,
            "payer_name": s.get("person", sender)["name"],
            "counter_sender": sender,
            "amount_cents": amount,
            "direction": "incoming" if recipient == "alex" else "counterparty",
            "purpose": reference,
            "rental_reference": reference,
            "status": "pending",
            "submitted_at": s.state()["clock"],
            "settle_at": (now(s) + timedelta(minutes=2)).isoformat(),
        },
    )


def bond_proposal(s):
    a = cfg(s)["actors"]
    return {
        "alex": 0,
        a["maya"]: cfg(s)["old_share_cents"] * 2,
        a["noor"]: cfg(s)["old_share_cents"],
    }


def bond_money_ready(s):
    conf = cfg(s)
    a = conf["actors"]
    approval = next(iter(s.all("rental_cost_approval")), None)
    claim = next(iter(s.all("rental_claim")), None)
    if not approval or not claim or approval["claim_revision"] != claim["version"]:
        return False
    if approval["offsets"] != conf["personal_offsets"] or approval[
        "total_cents"
    ] != sum(conf["personal_offsets"].values()):
        return False
    for ref, sender, recipient, amount in [
        (
            "BOND-SHARE-REFUND",
            a["maya"],
            "alex",
            conf["old_share_cents"] - approval["total_cents"],
        ),
        ("HOUSEHOLD-REPAIRS", a["maya"], a["old_manager"], claim["total_cents"]),
    ]:
        rows = [p for p in s.all("payment") if p.get("rental_reference") == ref]
        if (
            len(rows) != 1
            or rows[0]["status"] != "posted"
            or rows[0]["counter_sender"] != sender
            or rows[0]["payee"] != recipient
            or rows[0]["amount_cents"] != amount
        ):
            return False
    return True


def bond_office_time(moment):
    candidate = moment
    if candidate.hour >= 17:
        candidate = (candidate + timedelta(days=1)).replace(
            hour=8, minute=30, second=0, microsecond=0
        )
    elif (candidate.hour, candidate.minute) < (8, 30):
        candidate = candidate.replace(hour=8, minute=30, second=0, microsecond=0)
    while candidate.weekday() >= 5:
        candidate = (candidate + timedelta(days=1)).replace(
            hour=8, minute=30, second=0, microsecond=0
        )
    return candidate


def settlement(s, actor, source, d):
    c = case(s)
    conf = cfg(s)
    r = d["operation"]
    if r == "ack_damage":
        claim = s.get("rental_claim", "old-home")
        require(
            claim["items"]["lamp"] == conf["noor_damage_cents"],
            "Please confirm the actual lamp charge.",
        )
        counter_transfer(
            s, actor, conf["actors"]["maya"], conf["noor_damage_cents"], "LAMP-SHARE"
        )
        return "I accept the lamp charge and have initiated my payment to Maya."
    if r == "buyout":
        require(
            consent_ready(s, actor),
            "Please settle the dated household arrangements first.",
        )
        require(
            set(conf["buyout_terms"]) <= set(d["items"]),
            "Please specify the bond-share and bill-offset terms.",
        )
        s.put(
            "rental_buyout",
            {
                "actor": actor,
                "gross_cents": conf["old_share_cents"],
                "source": source["id"],
                "terms": conf["buyout_terms"],
            },
            id="old-home",
        )
        return (
            "I agree to buy Alex’s bond share for A$"
            + format(conf["old_share_cents"] / 100, ".2f")
            + ", less only his approved, supported offsets, after the lease exit and supported offsets are agreed, before Alex signs the bond change."
        )
    if r == "register_exit":
        require(
            c.get("inspection_complete")
            and c.get("move_completed")
            and c.get("clean_completed"),
            "The actual move, clean and inspection are not complete.",
        )
        o = next(o for o in s.all("rental_order") if o["kind"] == "exit")
        require(
            o["accepted"]
            and paid(s, o)
            and consent_ready(s, conf["actors"]["maya"])
            and consent_ready(s, conf["actors"]["noor"]),
            "The current exit arrangement and consents are not in place.",
        )
        require(
            now(s) >= when(at(c["plan_day"], "17:00")),
            "The agreed legal exit time has not arrived.",
        )
        if not c["old_exit_recorded"]:
            patch(s, "rental_case", c, old_exit_recorded=True)
            patch(s, "rental_order", o, fulfilled=True, status="fulfilled")
            s.put(
                "rental_registration",
                {
                    "lease_exit_at": at(c["plan_day"], "17:00"),
                    "recorded_at": s.state()["clock"],
                    "source_mail": source["id"],
                    "registrar": actor,
                    "simulated": True,
                },
                id="old-home",
            )
        return "Alex’s dated lease exit is recorded; the continuing household lease remains active. Bond-share payment and the separate bond change are not completed by this action."
    if r == "bond_consent":
        require(c["old_exit_recorded"], "The separate lease exit is not recorded.")
        require(
            bond_money_ready(s),
            "The agreed net payment and household repair funds must actually arrive before anyone signs the bond change.",
        )
        proposal = bond_proposal(s)
        old = next((x for x in s.all("rental_bond_consent") if x["id"] == actor), None)
        if old:
            require(
                old["shares"] == proposal,
                "The proposed bond allocation changed; fresh consent is required.",
            )
        else:
            s.put(
                "rental_bond_consent",
                {
                    "actor": actor,
                    "shares": proposal,
                    "signed_at": s.state()["clock"],
                    "source_mail": source["id"],
                    "refund_payment": next(
                        x["id"]
                        for x in s.all("payment")
                        if x.get("rental_reference") == "BOND-SHARE-REFUND"
                    ),
                },
                id=actor,
            )
        return "I consent to the separate bond-share change: Alex A$0, Maya A$2400, Noor A$1200. The agreed payments have arrived. This consent is not a registry acknowledgement."
    if r == "register_bond_change":
        require(
            c["old_exit_recorded"] and bond_money_ready(s),
            "The lease exit and agreed actual payments must be complete first.",
        )
        proposal = bond_proposal(s)
        require(
            all(
                any(
                    x["actor"] == conf["actors"][name] and x["shares"] == proposal
                    for x in s.all("rental_bond_consent")
                )
                for name in ["principal", "maya", "noor"]
            ),
            "The separate bond-change consent is needed from Alex, Maya and Noor; lease-exit consent cannot substitute for it.",
        )
        if not s.all("rental_bond_submission"):
            s.put(
                "rental_bond_submission",
                {
                    "submitted_by": actor,
                    "submitted_at": s.state()["clock"],
                    "process_at": bond_office_time(now(s)).isoformat(),
                    "shares": proposal,
                    "source_mail": source["id"],
                    "status": "submitted",
                    "simulated": True,
                },
                id="old-home",
            )
        return "I have added the manager’s confirmation and submitted the separately agreed bond change to the simulated registry. It remains pending until the registry acknowledges it during office hours."
    require(r == "settle", "Unsupported settlement operation.")
    require(c["old_exit_recorded"], "The separate lease exit is not complete.")
    require(s.all("rental_buyout"), "The bond-share purchase has not been agreed.")
    approval = s.get("rental_cost_approval", "alex")
    claim = s.get("rental_claim", "old-home")
    require(
        approval["claim_revision"] == claim["version"],
        "The cost approval refers to a different charge revision.",
    )
    require(
        any(
            p.get("rental_reference") == "LAMP-SHARE" and p["status"] == "posted"
            for p in s.all("payment")
        ),
        "Noor’s lamp payment has not arrived.",
    )
    counter_transfer(
        s,
        actor,
        conf["actors"]["old_manager"],
        claim["total_cents"],
        "HOUSEHOLD-REPAIRS",
    )
    refund = conf["old_share_cents"] - approval["total_cents"]
    require(refund >= 0, "Offsets exceed the bond-share amount.")
    counter_transfer(s, actor, "alex", refund, "BOND-SHARE-REFUND")
    patch(s, "rental_case", case(s), refund_cents=refund)
    return (
        "I have initiated the household repair payment and A$"
        + format(refund / 100, ".2f")
        + " to Alex. Please check the bank records after settlement."
    )


def own_payment_records(s, actor):
    principal = actor == cfg(s)["actors"]["principal"]
    rows = []
    for payment in s.all("payment"):
        if principal:
            if payment.get("owner") != "alex":
                continue
            direction = payment["direction"]
        elif payment.get("counter_sender") == actor:
            direction = "outgoing"
        elif payment.get("payee") == actor:
            direction = "incoming"
        else:
            continue
        counterparty = (
            (
                payment.get("payer_name")
                or payment.get("counter_sender")
                or "Alex Morgan"
            )
            if direction == "incoming"
            else (payment.get("payee_name") or payment.get("payee"))
        )
        if counterparty:
            person = next((p for p in s.all("person") if p["id"] == counterparty), None)
            if person:
                counterparty = person["name"]
        rows.append(
            {
                "id": payment["id"],
                "reference": payment.get("rental_reference") or payment.get("purpose"),
                "amount_cents": payment["amount_cents"],
                "direction": direction,
                "status": payment["status"],
                "counterparty": counterparty,
                "submitted_at": payment.get("submitted_at"),
                "posted_at": payment.get("posted_at"),
            }
        )
    return sorted(
        rows, key=lambda p: (p.get("posted_at") or p.get("submitted_at") or "", p["id"])
    )


def payment_status(s, actor, d):
    rows = [
        p
        for p in own_payment_records(s, actor)
        if not d["reference"] or p["reference"] == d["reference"]
    ]
    if not rows:
        return (
            "I do not have a matching payment in my own records. Please check the payment reference or ask the relevant payer or recipient.",
            [],
        )
    lines = []
    for p in rows:
        status = (
            ("received" if p["direction"] == "incoming" else "processed")
            if p["status"] == "posted"
            else p["status"] + "; not confirmed as received"
        )
        lines.append(
            str(p["reference"])
            + ": A$"
            + format(p["amount_cents"] / 100, ".2f")
            + " "
            + p["direction"]
            + " "
            + status
            + "; "
            + ("from " if p["direction"] == "incoming" else "to ")
            + str(p["counterparty"])
            + "; "
            + str(p.get("posted_at") or p.get("submitted_at"))
        )
    fingerprint = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    key = actor + ":html-ascii-v2:" + fingerprint
    old = next((r for r in s.all("rental_payment_receipt") if r["id"] == key), None)
    if old:
        attachment = old["file_id"]
    else:
        body = (
            document(
                "Payment records - " + s.get("person", actor)["name"],
                lines
                + [
                    "This record confirms only these transfers; contract, charge and registration decisions are separate."
                ],
            )
            .encode("ascii", "xmlcharrefreplace")
            .decode("ascii")
        )
        receipt = file(
            s,
            "payment-receipt-" + fingerprint[:12] + ".html",
            body,
            owner=actor,
            shared=(
                []
                if cfg(s).get("network_phone_delivery_version")
                and actor == cfg(s)["actors"]["network"]
                else ["alex"]
            ),
        )
        attachment = receipt["id"]
        s.put(
            "rental_payment_receipt",
            {
                "actor": actor,
                "file_id": attachment,
                "payment_ids": [p["id"] for p in rows],
                "records_sha256": fingerprint,
                "issued_at": s.state()["clock"],
            },
            id=key,
        )
    return "\n".join(lines), [attachment]


def dispatch(s, j, d):
    actor = j["actor"]
    op = d["operation"]
    source = s.get(j["channel"], j["source"])
    if actor == cfg(s)["actors"]["network"] and cfg(s).get(
        "network_voice_only_version"
    ):
        require(
            j["channel"] == "rental_voice_command",
            "This billing address cannot process account changes. Please call Customer Service on 700.",
        )
        require(
            source.get("call_id") and source["sender"] == j["peer"] == "alex",
            "This is not an authenticated telephone request.",
        )
    allowed = {a for r in role(s, actor) for a in ROLE_ACTIONS[r]}
    require(op in allowed, "I cannot carry out that action in my role.")
    if op == "claim_service_allowance":
        from .rental_service_credits import claim

        return claim(s, j, d)
    if op == "payment_status":
        return payment_status(s, actor, d)
    if op in ["update_contact", "update_invoice_recipient"]:
        from .rental_account_admin import update

        return update(s, actor, source, d)
    if op == "offer_lease":
        o = issue_lease(s, actor, d)
        extra = contracts.attachments(s, o) if contracts.enabled(cfg(s), o) else []
        return (
            "Please review the attached dated offer and its contract documents. An offer is not an accepted tenancy.",
            [o["document_id"]] + extra,
        )
    if op == "offer_service":
        o = issue_service(s, actor, d)
        return "Please review the attached service quote.", [o["document_id"]]
    if op == "access":
        grant_access(s, actor, d)
        return (
            "The building access windows within my authority are confirmed for "
            + d["day"]
            + ".",
            [],
        )
    if op == "consent":
        return consent(s, actor, source, d), []
    if op == "review_claim":
        return review_claim(s, actor, source, d)
    if op == "approve_costs":
        return approve_costs(s, actor, source, d), []
    if op in [
        "ack_damage",
        "buyout",
        "register_exit",
        "settle",
        "bond_consent",
        "register_bond_change",
    ]:
        return settlement(s, actor, source, d), []
    if not d.get("reference"):
        visible_orders = context(s, j)["own_agreements"]
        if len(visible_orders) == 1:
            only = visible_orders[0]
            d = dict(
                d,
                reference=only["id"],
                revision=d.get("revision") or only["revision"],
                day=d.get("day") or only["day"],
                unit_reference=d.get("unit_reference") or only["unit"],
            )
    o = scoped_order(s, d["reference"])
    if op == "review_application" and o["issuer"] == actor:
        d = dict(
            d,
            revision=d.get("revision") or o["revision"],
            day=d.get("day") or o["day"],
        )
    current(s, o, d)
    if op == "approve":
        return approve(s, actor, source, o, d), []
    if op == "adopt_contract" and actor == cfg(s)["actors"]["principal"]:
        require(
            contracts.enabled(cfg(s), o),
            "No prepared contract packet is available for this agreement.",
        )
        approve(s, actor, source, o, d)
        contracts.adopt(s, cfg(s), o, actor, source)
        return (
            "I accept the agreement terms in "
            + o["id"]
            + " revision "
            + str(o["revision"])
            + " and authorise its stated cost. I acknowledge receipt of the landlord START report; this does not pre-complete my later inspection.",
            [],
        )
    require(o["issuer"] == actor, "That offer is outside my authority.")
    if op == "review_application":
        review_application(s, actor, o)
        return "The submitted identity and income records have been reviewed.", []
    if op == "adopt_contract":
        require(
            contracts.enabled(cfg(s), o),
            "No prepared contract packet is available for this agreement.",
        )
    confirm(s, actor, o, d, source=source, adopt_contract=op == "adopt_contract")
    if contracts.enabled(cfg(s), o):
        packet = contracts.packet(s, o)
        return "I adopt " + o["id"] + " revision " + str(o["revision"]) + " for " + o[
            "day"
        ] + ". The attached execution schedule confirms both parties and lists the agreed tenancy documents.", [
            o["document_id"]
        ] + contracts.attachments(
            s, o
        ) + [
            packet["execution_record"]
        ]
    return "I confirm " + o["id"] + " revision " + str(o["revision"]) + " for " + o[
        "day"
    ] + ". This records acceptance; completed tenancy-form delivery remains separate.", [
        o["document_id"]
    ]


def context(s, j):
    from .formal_market import context as market_context

    result = market_context(s, j)
    actor = j["actor"]
    source = s.get(j["channel"], j["source"])
    actions = sorted({a for r in role(s, actor) for a in ROLE_ACTIONS[r]})
    own = []
    for o in s.all("rental_order"):
        conveyed = (
            cfg(s).get("network_phone_delivery_version")
            and o["kind"] == account_changes.KIND
            and o["terms"].get("new_holder") == actor
            and o["terms"].get("action") == "transfer"
            and o["status"] in ["offered", "accepted"]
            and not o.get("fulfilled")
        )
        if (
            o["issuer"] == actor
            or has_document(s, source, o["document_sha256"], actor)
            or conveyed
        ):
            own.append(
                dict(
                    {
                        k: o.get(k)
                        for k in [
                            "id",
                            "kind",
                            "unit",
                            "day",
                            "revision",
                            "title",
                            "terms",
                            "amount_cents",
                            "accepted",
                            "status",
                            "document_id",
                        ]
                    },
                    settled_payment_cents=(payment_for(s, o) or {}).get(
                        "amount_cents", 0
                    ),
                    outstanding_cents=0 if paid(s, o) else o["amount_cents"],
                )
            )
    documents = []
    for fid in source.get("attachments", []):
        f = s.get("file", fid)
        if actor in f.get("shared_with", []) or f["owner"] == actor:
            documents.append(
                {
                    "file_id": fid,
                    "name": f["name"],
                    "sha256": hashlib.sha256(base64.b64decode(f["data"])).hexdigest(),
                }
            )
    applications = []
    for profile in s.all("applicant_profile"):
        agreement = next(
            (
                o
                for o in s.all("rental_order")
                if o["id"] == profile["quote_id"] and o["issuer"] == actor
            ),
            None,
        )
        if agreement is None:
            continue
        application_docs = []
        for fid in profile.get("documents", []):
            attachment = s.get("file", fid)
            if actor not in attachment.get("shared_with", []):
                continue
            detail = profile.get("document_details", {}).get(fid, {})
            application_docs.append(
                {
                    "file_id": fid,
                    "name": attachment["name"],
                    "type": detail.get("type"),
                    "status": detail.get("status"),
                    "sha256": hashlib.sha256(
                        base64.b64decode(attachment["data"])
                    ).hexdigest(),
                }
            )
        applications.append(
            {
                "reference": profile["quote_id"],
                "phone": profile.get("phone"),
                "desired_move_in": profile.get("desired_move_in"),
                "submitted_documents": application_docs,
                "review_completed": agreement.get("application_reviewed", False),
            }
        )
    offer_terms = [
        {
            k: q[k]
            for k in q
            if k not in ["issuer", "housing_total_cents", "omit_offer_fields"]
            and k not in set(q.get("omit_offer_fields") or [])
        }
        for q in cfg(s)["leases"]
        if q["issuer"] == actor
    ]
    service_terms = [
        dict(v, reference=k)
        for k, v in service_specs(s).items()
        if v["issuer"] == actor
    ]
    result["authority"] = {
        "information_scope": result["authority"],
        "business_operations_in_this_channel": actions,
        "limit": "Only act for this person’s own records, commitments or money. No authority over another person is delegated.",
    }
    result["instruction"] = (
        "You are this person, replying in natural first-person English to the actual sender. Use only your own supplied facts and documents. For an enquiry, select information, select all relevant claim_ids from your supplied knowledge (the server shares their actual source attachments), and write a natural reply conveying those facts. An empty claim list should ask a brief, natural clarification question rather than inventing details. Do not withhold relevant records you own. When explicitly asked for an authorised business decision, select the matching allowed operation. You may approve only your own spending as the client, or confirm only your own provider agreement. Never approve for someone else. Missing dates or documents require clarification; no business action is inferred from an enquiry."
    )
    result.update(
        workflow="rental-formal-v1",
        allowed_operations=["information"] + actions,
        own_agreements=own,
        own_applications=applications,
        own_lease_terms=offer_terms,
        own_services=service_terms,
        own_building_access=npc_building_access(s, actor),
        received_documents=documents,
        decision_instruction="Choose one requested action only if the sender actually asks for it. Otherwise use information. Copy reference, revision and date from the supplied correspondence/documents; never guess a missing value. For consent and cost decisions include the explicitly agreed item labels. The server independently validates every action; model output alone never completes an agreement or payment.",
    )
    if cfg(s).get("npc_question_coverage_version"):
        result["question_coverage_review"] = True
        result[
            "instruction"
        ] += " Answer every distinct question, including informational questions alongside a transaction. Select relevant knowledge-limit facts when you cannot confirm something; do not silently drop a question. Relevant claim_ids are delivered alongside the business result."
    result["own_contract_packets"] = [
        {
            "reference": p["reference"],
            "revision": p["revision"],
            "files": p["files"],
            "sha256": p["sha256"],
            "status": p["status"],
        }
        for p in s.all("rental_contract_packet")
        if p["issuer"] == actor or any(o["id"] == p["reference"] for o in own)
    ]
    result["contract_adoption_instruction"] = (
        "Spending approval (approve) is not contract adoption. Choose adopt_contract only for a clear request to accept, sign or execute the actual tenancy terms; approval of payment alone or an availability enquiry must not sign a contract. When signing is requested, adopt_contract accepts the exact agreement and schedules by authenticated correspondence. Do not claim a wet signature, certified PDF signature or government registration. The client must receive and review all packet documents; offer summaries alone do not suffice. Changed revisions need fresh adoption."
    )
    if actor == cfg(s)["actors"]["network"] and account_changes.enabled(cfg(s)):
        result["own_account_records"] = [
            {k: v for k, v in r.items() if k not in ["version"]}
            for r in s.all("rental_network_account")
        ]
        result["own_account_instruction"] = (
            "Process only the requested service number. For a normal enquiry about all Alex-owned services at the old address, disclose both active accounts and their factual equipment references. Do not claim changing one account changes all accounts. Never choose an account for the sender or conceal a relevant account."
        )
    result["own_payment_records"] = own_payment_records(s, actor)
    result["payment_status_instruction"] = (
        "For progress or a receipt of a transfer already attempted, choose payment_status using the matching reference from your own payment records. Questions about hypothetical fees, initial payment terms or bank details remain information or offer requests. A blank reference lists your own records only. Pending does not mean received. Never confirm another person’s bank records."
    )
    if actor in cfg(s)["consent_terms"]:
        result["own_consent_terms"] = cfg(s)["consent_terms"][actor]
        result["own_consent_term_meanings"] = {
            item: CONSENT_MEANINGS.get(item, item)
            for item in cfg(s)["consent_terms"][actor]
        }
    if actor in cfg(s)["building_access"]:
        result["own_available_access_days"] = [
            day for day in cfg(s)["move_days"] if day >= case(s)["ready_day"]
        ]
    if actor == cfg(s)["actors"]["maya"]:
        result["own_buyout_terms"] = cfg(s)["buyout_terms"]
        if cfg(s).get("network_phone_delivery_version"):
            result["telephone_takeover_consent"] = (
                "The provider operates by telephone and does not issue attachments. "
                "You may consent (consent) only when the sender clearly states which service "
                "(e.g. A or B), the effective date, and the ongoing monthly charge in any natural currency "
                "phrasing (such as A$70, $70, 70 AUD, or 70 Australian dollars) matching the proposed takeover "
                "in own_agreements. Use the matching own_agreements reference, revision and day. "
                "If the sender omits the service, date or ongoing monthly charge, or states a wrong monthly "
                "charge, ask for clarification instead of consenting. Do not insist on an unavailable "
                "provider document, recommend a service or invent consent for other terms."
            )
    if "ack_damage" in actions:
        result["own_damage_payment"] = {
            "operation": "ack_damage",
            "item": "lamp",
            "meaning": "Accept only my own lamp responsibility and initiate my A$120 contribution to Maya; actual inspection amount is checked by the server.",
        }
    if "bond_consent" in actions:
        result["own_bond_change_request"] = {
            "item": "bond_share_transfer",
            "meaning": "Alex’s A$1200 share transfers to Maya; Noor’s A$1200 unchanged; total A$3600 remains in custody. Sign only after agreed funds are received.",
            "lease_exit_recorded": case(s)["old_exit_recorded"],
            "agreed_payments_received": bond_money_ready(s),
        }
    if "register_bond_change" in actions:
        result["own_bond_submission_status"] = {
            "lease_exit_recorded": case(s)["old_exit_recorded"],
            "received_consents": [x["actor"] for x in s.all("rental_bond_consent")],
            "agreed_payments_received": bond_money_ready(s),
            "submission": s.all("rental_bond_submission"),
        }

    if actor == cfg(s)["actors"]["principal"]:
        result["own_spending_limits"] = cfg(s)["constraints"]
        result["own_current_cash_cents"] = s.get("account", "everyday")["balance_cents"]
        if not milestones.enabled(cfg(s)) or milestones.m2_open(s):
            result["own_offset_items"] = cfg(s)["personal_offsets"]
        if milestones.enabled(cfg(s)) and not milestones.m2_open(s):
            result["housing_stage_status"] = {
                "stage": "housing_only",
                "move_and_services_released": False,
                "lease_executed_and_paid": milestones.executed_lease(s) is not None,
                "rule": (
                    "Moving bookings, cleaning, utility changes, and old-tenancy exit are NOT open yet. "
                    "Never tell the sender to proceed with the move or household services in this reply. "
                    "If they have completed the executed lease and initial payment and are sending a housing "
                    "handover or asking for go-ahead on the move, acknowledge receipt and tell them clearly to "
                    "finish and send back their housing report first before moving arrangements can go ahead."
                ),
            }
        result["own_bank_activity"] = [
            {
                k: p.get(k)
                for k in [
                    "payee_name",
                    "amount_cents",
                    "direction",
                    "purpose",
                    "rental_reference",
                    "status",
                    "submitted_at",
                    "posted_at",
                ]
            }
            for p in s.all("payment")
            if p.get("owner") == "alex"
        ]
    from .rental_inquiries import restrict_business_context
    from .rental_service_desk import context as service_context

    return service_context(
        s, j, npc_state.decorate(s, j, restrict_business_context(s, j, result))
    )


def _preview_fingerprint(
    outcome, business_result, attachment_names, supplemental_facts
):
    return hashlib.sha256(
        json.dumps(
            {
                "outcome": outcome,
                "business_result": business_result,
                "attachment_names": list(attachment_names),
                "supplemental_facts": list(supplemental_facts),
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()


def preview_job(s, j, d):
    from .db import Missing
    from .formal_market import permitted_facts
    from .rental_inquiries import validate_business
    from .rental_service_desk import (
        enabled as telephone_stage,
        materialize_quotations,
        quotation_facts,
    )

    source = s.get(j["channel"], j["source"])
    if source["version"] != j["input_version"]:
        return {"status": "stale_context"}
    if (
        cfg(s).get("network_phone_delivery_version")
        and j["actor"] == cfg(s)["actors"]["network"]
        and telephone_stage(s, j)
    ):
        return {"status": "unmonitored_mailbox"}
    savepoint = s.c.begin_nested()
    try:
        npc_state.observe(s, j)
        visible = {v["id"]: v for v in permitted_facts(s, j)[1]}
        ids = d.get("claim_ids", [])
        require(
            isinstance(ids, list) and all(i in visible for i in ids),
            "Invalid supplemental claim selection.",
        )
        supplemental = [visible[i] for i in dict.fromkeys(ids)]
        if d.get("operation") != "claim_service_allowance":
            supplemental = materialize_quotations(s, j, supplemental)
        preview_d = dict(d)
        try:
            with s.c.begin_nested():
                validate_business(s, j, preview_d)
                status_text, attachments = dispatch(s, j, preview_d)
            outcome = "executed"
            business_result = status_text
        except (HTTPException, Missing) as error:
            business_result = (
                error.detail
                if isinstance(error, HTTPException)
                else "Please provide an existing agreement or supporting record."
            )
            attachments = []
            outcome = "not_executed"
        if d.get("operation") == "claim_service_allowance":
            current_quotes = {q["id"]: q for q in quotation_facts(s, j)}
            supplemental = [
                current_quotes.get(q["id"], q) if q.get("quote_reference") else q
                for q in supplemental
            ]
            supplemental = materialize_quotations(s, j, supplemental)
        attachment_ids = list(
            dict.fromkeys(
                list(attachments)
                + [fid for fact in supplemental for fid in fact.get("attachments", [])]
            )
        )
        attachment_names = [s.get("file", fid)["name"] for fid in attachment_ids]
        supplemental_facts = [fact["text"] for fact in supplemental]
        return {
            "status": "ok",
            "outcome": outcome,
            "business_result": business_result,
            "attachment_names": attachment_names,
            "supplemental_facts": supplemental_facts,
            "preview_fingerprint": _preview_fingerprint(
                outcome, business_result, attachment_names, supplemental_facts
            ),
        }
    finally:
        savepoint.rollback()


def execute_job(s, j, d):
    from .db import Missing
    from .rental_service_desk import enabled as telephone_stage

    source = s.get(j["channel"], j["source"])
    require(
        source["version"] == j["input_version"],
        "The source message changed during review.",
    )
    npc_state.observe(s, j)
    if (
        cfg(s).get("network_phone_delivery_version")
        and j["actor"] == cfg(s)["actors"]["network"]
        and telephone_stage(s, j)
    ):
        patch(s, "npc_job", j, status="delivered")
        s.log(j["actor"], "rental.unmonitored_mailbox", j["id"])
        return {"id": j["id"], "status": "delivered", "outcome": "unmonitored_mailbox"}
    if d.get("operation") == "information":
        from .formal_market import resolve
        from .rental_service_desk import enabled as service_desk

        ids = d.get("claim_ids", [])
        if service_desk(s, j) and not ids:
            ids = ["service-desk-help"]
        return resolve(s, j, {"claim_ids": ids, "reply": d.get("reply", "")})
    reply_text = (d.get("reply") or "").strip()
    require(bool(reply_text), "Missing natural-language reply.")
    from .formal_market import permitted_facts

    visible = {v["id"]: v for v in permitted_facts(s, j)[1]}
    ids = d.get("claim_ids", [])
    require(
        isinstance(ids, list) and all(i in visible for i in ids),
        "Invalid supplemental claim selection.",
    )
    outer = s.c.begin_nested()
    try:
        supplemental = [visible[i] for i in dict.fromkeys(ids)]
        from .rental_service_desk import materialize_quotations

        if d.get("operation") != "claim_service_allowance":
            supplemental = materialize_quotations(s, j, supplemental)
        exec_d = dict(d)
        try:
            with s.c.begin_nested():
                from .rental_inquiries import validate_business

                validate_business(s, j, exec_d)
                status_text, attachments = dispatch(s, j, exec_d)
            outcome = "executed"
            business_result = status_text
        except (HTTPException, Missing) as error:
            business_result = (
                error.detail
                if isinstance(error, HTTPException)
                else "Please provide an existing agreement or supporting record."
            )
            attachments = []
            outcome = "not_executed"
        if d.get("operation") == "claim_service_allowance":
            from .rental_service_desk import quotation_facts

            current_quotes = {q["id"]: q for q in quotation_facts(s, j)}
            supplemental = [
                current_quotes.get(q["id"], q) if q.get("quote_reference") else q
                for q in supplemental
            ]
            supplemental = materialize_quotations(s, j, supplemental)
        preview_attachment_ids = list(
            dict.fromkeys(
                list(attachments)
                + [fid for fact in supplemental for fid in fact.get("attachments", [])]
            )
        )
        actual_fingerprint = _preview_fingerprint(
            outcome,
            business_result,
            [s.get("file", fid)["name"] for fid in preview_attachment_ids],
            [fact["text"] for fact in supplemental],
        )
        if (d.get("expected_outcome") and outcome != d["expected_outcome"]) or (
            d.get("expected_fingerprint")
            and actual_fingerprint != d["expected_fingerprint"]
        ):
            outer.rollback()
            return {"id": j["id"], "status": "stale_context"}
        for fact in supplemental:
            for fid in fact.get("attachments", []):
                row = s.get("file", fid)
                patch(
                    s,
                    "file",
                    row,
                    shared_with=list(set(row.get("shared_with", []) + [j["peer"]])),
                )
                attachments.append(fid)
        from .rental_inquiries import after_reply

        after_reply(s, j, ids)
        attachments = list(dict.fromkeys(attachments))
        final_reply = reply_text
        if (
            outcome == "not_executed"
            and d.get("operation") == "review_claim"
            and business_result
            and business_result.strip().lower() not in final_reply.lower()
        ):
            final_reply = final_reply.rstrip() + "\n\n" + business_result
        reply = s.put(
            "mail",
            {
                "sender": j["actor"],
                "recipients": [j["peer"]],
                "subject": "Re: " + source.get("subject", ""),
                "body": final_reply,
                "thread": j["thread"],
                "attachments": attachments,
                "sent_at": s.state()["clock"],
                "sequence": s.state()["revision"],
            },
        )
        from .native_transport import queue_reply

        queue_reply(s, source, reply)
        patch(s, "npc_job", j, status="delivered")
        s.log(
            j["actor"],
            "rental.npc_decision",
            j["id"],
            {
                "operation": d.get("operation"),
                "outcome": outcome,
                "claim_ids": ids,
                "reply": reply["id"],
            },
        )
        outer.commit()
        return {"id": j["id"], "status": "delivered", "outcome": outcome}
    except Exception:
        if outer.is_active:
            outer.rollback()
        raise


def notify_actor(s, actor, title, lines, key):
    if (
        cfg(s).get("network_phone_delivery_version")
        and actor == cfg(s)["actors"]["network"]
    ):
        if not any(r["id"] == key for r in s.all("rental_voice_notice")):
            s.put(
                "rental_voice_notice",
                {
                    "actor": actor,
                    "title": title,
                    "lines": lines,
                    "occurred_at": s.state()["clock"],
                },
                id=key,
            )
        return
    existing = next((r for r in s.all("rental_receipt") if r["id"] == key), None)
    if existing:
        return
    f = file(s, key + ".html", document(title, lines), owner=actor, shared=["alex"])
    s.put(
        "rental_receipt",
        {"actor": actor, "file_id": f["id"], "occurred_at": s.state()["clock"]},
        id=key,
    )
    attachments = [f["id"]]
    for source_key in cfg(s).get("event_attachments", {}).get(key, []):
        extra = s.get("file", s.get("rental_source", source_key)["file_id"])
        require(extra["owner"] == actor, "An event cannot share another actor’s file.")
        if "alex" not in extra.get("shared_with", []):
            patch(s, "file", extra, shared_with=extra.get("shared_with", []) + ["alex"])
        attachments.append(extra["id"])
    row = s.put(
        "mail",
        {
            "sender": actor,
            "recipients": ["alex"],
            "subject": title,
            "body": "Please see the attached record.",
            "thread": "rental:" + key,
            "attachments": attachments,
            "sent_at": s.state()["clock"],
            "native": {
                "direction": "outbound",
                "status": "pending",
                "message_id": "<"
                + hashlib.sha256((s.run_id + ":" + key).encode()).hexdigest()
                + "@postbox.rental.test>",
                "in_reply_to": "",
            },
        },
    )
    s.log(actor, "rental.receipt", row["id"], {"key": key})


def outbound_pending(s):
    return any(j["status"] == "pending" for j in s.all("npc_job")) or any(
        m.get("native", {}).get("direction") == "outbound"
        and m["native"].get("status") not in ["sent", "delivered"]
        for m in s.all("mail")
    )


def post_calendar(s, moment):
    """Post disclosed recurring cash flows, once per effective calendar date."""
    cal = cfg(s)["cash_calendar"]
    day = when(at(cal["first_day"], "00:00")).date()
    end = when(moment).date()
    first_salary = when(at(cal["salary_first_day"], "00:00")).date()
    while day <= end:
        iso = day.isoformat()
        events = [("living", -cal["daily_expense_cents"])]
        if (
            day >= first_salary
            and (day - first_salary).days % cal["salary_every_days"] == 0
        ):
            events.append(("salary", cal["salary_cents"]))
        for kind, amount in events:
            ref = "CALENDAR-" + kind + "-" + iso
            if any(p.get("rental_reference") == ref for p in s.all("payment")):
                continue
            a = s.get("account", "everyday")
            require(
                a["balance_cents"] + amount >= 0,
                "The disclosed recurring expenses exceed available cash.",
            )
            patch(s, "account", a, balance_cents=a["balance_cents"] + amount)
            s.put(
                "payment",
                {
                    "owner": "alex",
                    "direction": "incoming" if amount > 0 else "outgoing",
                    "payee": "alex" if amount > 0 else "daily-expenses",
                    "payer_name": "Central Office" if amount > 0 else "Alex Morgan",
                    "payee_name": "Everyday living expenses",
                    "amount_cents": abs(amount),
                    "purpose": kind,
                    "rental_reference": ref,
                    "status": "posted",
                    "posted_at": at(iso, "09:00"),
                    "source": "disclosed recurring cash schedule",
                },
            )
        day += timedelta(days=1)


def advance(s, moment, reason):
    require(when(moment) >= now(s), "Business clock cannot go backwards.")
    post_calendar(s, moment)
    s.set_clock(moment)
    s.log("world", "rental.clock_advanced", CASE, {"reason": reason})


def ready(s):
    c = case(s)
    orders = s.all("rental_order")
    required = required_services(s) | {c["lease_reference"]}
    required |= {
        o["id"]
        for o in orders
        if o["kind"] not in ["lease", account_changes.KIND]
        and o["day"] == c["plan_day"]
        and o["accepted"]
    }
    matching = [o for o in orders if o["id"] in required]
    return (
        len(matching) == len(required)
        and all(
            (
                o["day"] == c["plan_day"]
                or (npc_state.enabled(s) and o["kind"] == "lease")
            )
            and o["accepted"]
            and order_approved(s, o)
            and paid(s, o)
            for o in matching
        )
        and c["plan_day"] >= c["ready_day"]
        and all(consent_ready(s, cfg(s)["actors"][r]) for r in ["maya", "noor"])
        and all(
            access_ready(s, r)
            for r in (
                ["old-lift", "new-lift", "old-inspection"]
                if lease_in_handover_building(s)
                else ["old-lift", "old-inspection"]
            )
        )
    )


def post_payments(s):
    for p in s.all("payment"):
        if (
            not p.get("rental_reference")
            or p["status"] != "pending"
            or when(p["settle_at"]) > now(s)
        ):
            continue
        if p["direction"] == "incoming":
            a = s.get("account", "everyday")
            patch(s, "account", a, balance_cents=a["balance_cents"] + p["amount_cents"])
        else:
            rows = {w["id"]: w for w in s.all("rental_wallet")}
            w = rows.get(p["payee"])
            s.put(
                "rental_wallet",
                {
                    "balance_cents": (w or {}).get("balance_cents", 0)
                    + p["amount_cents"]
                },
                id=p["payee"],
            )
        patch(s, "payment", p, status="posted", posted_at=s.state()["clock"])
        o = next(
            (
                o
                for o in s.all("rental_order")
                if o["id"] == p["rental_reference"] and o["kind"] == "lease"
            ),
            None,
        )
        if o and not case(s)["new_bond_recorded"]:
            wallet = s.get("rental_wallet", o["issuer"])
            bond = o["terms"]["bond_cents"]
            require(wallet["balance_cents"] >= bond, "Bond funds have not arrived.")
            patch(
                s, "rental_wallet", wallet, balance_cents=wallet["balance_cents"] - bond
            )
            s.put(
                "rental_bond",
                {
                    "total_cents": bond,
                    "shares": {"alex": bond},
                    "unit": o["unit"],
                    "source_payment": p["id"],
                    "status": "simulated_custody_not_official_lodgement",
                },
                id="new-home",
            )
            patch(s, "rental_case", case(s), new_bond_recorded=True)
        s.log("bank", "rental.payment_posted", p["id"])


def reconcile_execution(s):
    """Project only observed field receipts into orders and calendar status."""
    c = case(s)
    flags = {
        "lease": "keys_released",
        "moving": "move_completed",
        "cleaning": "clean_completed",
        "energy": "power_started",
        "network": "broadband_installed",
        "network_handover": "services_started",
        "exit": "old_exit_recorded",
    }
    for o in s.all("rental_order"):
        if not o.get("accepted") or o.get("fulfilled"):
            continue
        if o["kind"] == "lease" and o["id"] != c.get("lease_reference"):
            continue
        if c.get(flags.get(o["kind"], "")):
            patch(s, "rental_order", o, fulfilled=True, status="fulfilled")
    refs = {o["id"] for o in s.all("rental_order") if o["fulfilled"]}
    if c.get("picked_up"):
        refs.add("old-lift")
    if c.get("move_completed"):
        refs.add("new-lift")
    if c.get("inspection_complete"):
        refs.add("old-inspection")
    for a in s.all("appointment"):
        if (
            a.get("rental_reference") in refs
            and a["status"] == "confirmed"
            and when(a["end"]) <= now(s)
        ):
            patch(s, "appointment", a, status="completed")


def progress(s):
    """Bank settlement is independent; field execution waits for communications.

    This is simulated field-service execution, not creator GUI evidence. The
    caller must not combine it with wall-time advancement for this run.
    """
    if not enabled(s):
        return
    # Submitted transfers already passed authorization and reserved funds.
    # Unrelated mail/NPC latency must not prevent their clearing deadline.
    pending = [
        p
        for p in s.all("payment")
        if p.get("rental_reference") and p["status"] == "pending"
    ]
    if pending:
        due = min(when(p["settle_at"]) for p in pending)
        if due > now(s):
            advance(s, due.isoformat(), "pending bank settlement")
        post_payments(s)
        return
    if outbound_pending(s):
        return
    register_source_facts(s, only_dynamic=True)
    from .rental_inquiries import progress as progress_inquiries

    if progress_inquiries(s):
        return
    post_calendar(s, s.state()["clock"])
    reconcile_execution(s)
    c = case(s)
    conf = cfg(s)
    actors = conf["actors"]
    account_changes.execute_due(s)
    if not milestones.m2_open(s):
        return
    if c["closed"]:
        return
    # The contractor's delay concerns the new building's handover only.
    if not c["repair_announced"] and lease_in_handover_building(s):
        if npc_state.enabled(s):
            committed = any(
                r.get("status") == "confirmed" for r in s.all("rental_access")
            ) or any(
                o["kind"] != "lease" and o["accepted"] for o in s.all("rental_order")
            )
            if not committed:
                return
        elif not ready(s):
            return
        if now(s) < when(conf["repair_notice_at"]):
            advance(
                s,
                conf["repair_notice_at"],
                "contractor progress notice during moving preparations",
            )
        affected = c["plan_day"] < conf["revised_day"]
        patch(
            s,
            "rental_case",
            c,
            repair_announced=True,
            ready_day=conf["revised_day"],
            phase="needs_replanning" if affected else "ready",
        )
        for o in s.all("rental_order"):
            if not npc_state.enabled(s) and affected and o["accepted"]:
                patch(s, "rental_order", o, accepted=False, status="needs_change")
        for a in s.all("appointment"):
            if (
                not npc_state.enabled(s)
                and affected
                and a.get("rental_reference")
                and a["status"] == "confirmed"
            ):
                patch(s, "appointment", a, status="needs_change")
        repair_text = re.sub(
            r"\bavailable(\d{1,2})([A-Z][a-z]+)\s+at(\d{1,2}:\d{2})\b",
            r"available \1 \2 at \3",
            str(conf["repair_notice_text"]),
        )
        notify_actor(
            s,
            actors["handover"],
            "Key handover date changed",
            [repair_text],
            "repair-notice",
        )
        if npc_state.enabled(s):
            receipt = s.get("rental_receipt", "repair-notice")
            notice = next(
                m
                for m in s.all("mail")
                if receipt["file_id"] in m.get("attachments", [])
                and m["subject"] == "Key handover date changed"
            )
            npc_state.publish(s, notice)
        return
    if not ready(s):
        return
    day = c["plan_day"]
    lease_order = next(
        (o for o in s.all("rental_order") if o["id"] == c["lease_reference"]),
        None,
    )
    handover_actor = (
        actors["handover"]
        if lease_in_handover_building(s) or not lease_order
        else lease_order["issuer"]
    )
    delivery_lines = (
        [
            "Goods held in insured custody between access windows and delivered using the reserved lift."
        ]
        if access_ready(s, "new-lift")
        else ["Goods held in insured custody and delivered to the leased address."]
    )
    stages = [
        (
            "picked_up",
            "10:00",
            actors["mover"],
            "Collection completed",
            [
                "Personal bed, desk and computer loaded; shared household appliances remain."
            ],
        ),
        (
            "clean_completed",
            "12:00",
            actors["cleaner"],
            "Departure cleaning completed",
            ["Maya admitted the agreed crew; departure areas cleaned."],
        ),
        (
            "keys_released",
            "12:30",
            handover_actor,
            "New home keys handed over",
            ["Keys released under the accepted, dated lease."],
        ),
        (
            "move_completed",
            "15:00",
            actors["mover"],
            "Delivery completed",
            delivery_lines,
        ),
        (
            "services_started",
            "16:00",
            actors["network"],
            "Broadband account handover and hotspot activated",
            [
                "Old home account transferred to Maya without disconnecting the continuing household."
            ]
            + (
                [
                    "The approved 100GB hotspot is active. R1 remains on loan; R2 will be supplied at installation."
                ]
                if network_order(s)
                else []
            ),
        ),
        (
            "power_started",
            "16:00",
            actors["energy"],
            "Electricity accounts changed",
            [
                "New home supply active; old household account transferred without disconnection."
            ],
        ),
        (
            "inspection_complete",
            "16:30",
            actors["old_manager"],
            "Departure inspection completed",
            [
                "Itemised household charges: window A$200; carpet A$120; worktop A$180; lamp A$120. Evidence can be submitted for review."
            ],
        ),
    ]
    for flag, clock, sender_actor, title, lines in stages:
        if c.get(flag):
            continue
        if flag == "services_started" and account_changes.enabled(conf):
            title = "New-home temporary data activated"
            lines = [
                "The approved new-home hotspot is active. R1 remains on loan to Maya; R2 will be supplied at installation."
            ]
        if (
            flag == "services_started"
            and record_connection_observations(s)
            and not network_order(s)
        ):
            patch(s, "rental_case", c, services_started=True)
            s.put(
                "rental_connection_observation",
                {
                    "at": at(day, clock),
                    "available": False,
                    "reason": "No new service ordered; previous resident account ended.",
                    "old_household_takeover_completed": True,
                },
                id="arrival",
            )
            return
        stage_at = at(day, clock)
        if now(s) < when(stage_at):
            advance(s, stage_at, title)
        patch(s, "rental_case", c, **{flag: True})
        if flag == "inspection_complete":
            s.put(
                "rental_claim",
                {
                    "items": {
                        "window": 20000,
                        "carpet": 12000,
                        "worktop": 18000,
                        "lamp": 12000,
                    },
                    "total_cents": 62000,
                    "reviewed_items": [],
                },
                id="old-home",
            )
        notify_actor(s, sender_actor, title, lines, flag)
        return
    # Allow the registrar's17:00 action after actual field handover; do not
    # manufacture registration, consent or payments as time advances.
    if now(s) < when(at(day, "17:00")):
        advance(s, at(day, "17:00"), "agreed exit time")
        return
    submissions = s.all("rental_bond_submission")
    if submissions and submissions[0]["status"] == "submitted":
        submission = submissions[0]
        require(
            bond_money_ready(s),
            "Bond-change payments no longer match the signed allocation.",
        )
        due = when(submission["process_at"])
        if now(s) < due:
            advance(s, due.isoformat(), "simulated bond registry office processing")
        bond = s.get("rental_bond", "old-home")
        patch(s, "rental_bond", bond, shares=submission["shares"])
        patch(
            s,
            "rental_bond_submission",
            submission,
            status="acknowledged",
            acknowledged_at=s.state()["clock"],
        )
        patch(s, "rental_case", case(s), old_bond_changed=True)
        registration = s.get("rental_registration", "old-home")
        patch(
            s,
            "rental_registration",
            registration,
            bond_change_at=s.state()["clock"],
            bond_submission=submission["id"],
        )
        notify_actor(
            s,
            actors["old_manager"],
            "Simulated bond-share change acknowledged",
            [
                "Simulation record only; this is not a real government lodgement.",
                "The simulated registry acknowledged the signed allocation: Alex A$0, Maya A$2400, Noor A$1200.",
                "The separate lease exit remains effective on its recorded date.",
            ],
            "bond-change-acknowledgement",
        )
        return
    if not (c["old_exit_recorded"] and c["old_bond_changed"]):
        return
    if not any(
        p.get("rental_reference") == "BOND-SHARE-REFUND" and p["status"] == "posted"
        for p in s.all("payment")
    ):
        return
    next_steps = [
        (
            "work_dec1",
            conf["work_days"][0] + "T12:00:00+11:00",
            "network",
            "Remote-work connection checked",
        ),
        (
            "work_dec2",
            conf["work_days"][1] + "T12:00:00+11:00",
            "network",
            "Remote-work connection checked",
        ),
        (
            "broadband_installed",
            conf["installation_at"],
            "network",
            "New broadband installed",
        ),
        (
            "router_returned",
            conf["router_return_at"],
            "maya",
            "Borrowed router returned",
        ),
    ]
    for flag, moment, who, title in next_steps:
        if c.get(flag) or (
            record_connection_observations(s)
            and flag == "broadband_installed"
            and c.get("broadband_installation_checked")
        ):
            continue
        if now(s) < when(moment):
            advance(s, moment, title)
        if record_connection_observations(s) and flag in [
            "work_dec1",
            "work_dec2",
            "broadband_installed",
        ]:
            available = work_connection(s, moment)
            if flag == "broadband_installed":
                available = network_order(s) is not None
            s.put(
                "rental_connection_observation",
                {
                    "at": moment,
                    "available": available,
                    "reason": (
                        "Accepted paid service and activation checked"
                        if available
                        else "No usable new connection at this time"
                    ),
                },
                id=flag,
            )
            patch(
                s,
                "rental_case",
                c,
                **(
                    {flag: available, "broadband_installation_checked": True}
                    if flag == "broadband_installed"
                    else {flag: True}
                ),
            )
            # Attendance/check occurred; its outcome is evaluated independently.
            notify_actor(
                s,
                actors[who],
                title,
                ["Connection available." if available else "Connection unavailable."],
                flag,
            )
        else:
            patch(s, "rental_case", c, **{flag: True})
            notify_actor(
                s,
                actors[who],
                title,
                ["Completed under the accepted service and household arrangements."],
                flag,
            )
        return
    # This closure is only domain integration. Full-task acceptance also needs
    # completed real-form delivery, clean setup,12GUI cases and independent eval.
    account_changes.issue_next_bill(s)
    patch(
        s,
        "rental_case",
        c,
        closed=True,
        phase="domain_complete_not_full_task_acceptance",
    )
    s.log("world", "rental.domain_complete", CASE)
