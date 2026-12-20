"""Contact and invoice routing changes are distinct from subscriber liability."""


def update(s, actor, source, d):
    from . import rental_flow as f

    f.require(
        actor == f.cfg(s)["actors"]["network"],
        "I can only update my own service records.",
    )
    from .rental_milestones import assert_m2

    assert_m2(s)
    account = s.get("rental_network_account", d["reference"])
    f.require(
        account["holder"] == source["sender"] == "alex"
        and account["status"] == "active",
        "That active account is not in the sender’s name.",
    )
    permitted = {"maya": f.cfg(s)["actors"]["maya"], "alex": "alex"}
    selected = d.get("items", [])
    f.require(
        len(selected) == 1 and selected[0] in permitted,
        "Please specify Alex or Maya as the contact for this account.",
    )
    person = s.get("person", permitted[selected[0]])
    field = (
        "contact_actor" if d["operation"] == "update_contact" else "invoice_recipient"
    )
    f.patch(s, "rental_network_account", account, **{field: person["id"]})
    s.put(
        "rental_account_admin_change",
        {
            "account_number": account["id"],
            "operation": d["operation"],
            "contact": person["id"],
            "contract_holder": account["holder"],
            "source_mail": source["id"],
            "at": s.state()["clock"],
        },
    )
    from .rental_account_changes import sync_facts

    sync_facts(s, f.cfg(s))
    label = "Account contact" if field == "contact_actor" else "Invoice recipient"
    return (
        label + " updated to " + person["name"] + " for service " + account["id"] + ".",
        [],
    )
