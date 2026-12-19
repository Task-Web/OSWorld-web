"""Application capabilities are public; scenario facts remain caller-private."""

SITES = {
    "homes": (
        "Homefinder",
        "housing",
        "Search rentals, compare published conditions and contact advertisers.",
    ),
    "social": (
        "Neighbourhood",
        "housing",
        "Local posts, dated advertisements and private conversations.",
    ),
    "rooms": (
        "Roomshare",
        "housing",
        "Rooms, household introductions and shared facilities.",
    ),
    "harbor": ("Harbor Realty", "housing", "Rental listings and enquiries."),
    "cedar": ("Cedar Homes", "housing", "Rental listings and enquiries."),
    "direct": ("Direct Lets", "housing", "Owner listings and enquiries."),
    "mail": ("Postbox", "mail", "Mail, attachments and calendar."),
    "chat": ("Conversations", "chat", "Direct conversations and household groups."),
    "maps": ("Wayfinder", "maps", "Address, walking and timetable enquiries."),
    "tenancy": (
        "Resident Portal",
        "tenancy",
        "Applications, agreements, inspections and building access.",
    ),
    "bond": (
        "Bond Register",
        "bond",
        "Bond lodgement and shared-tenancy change requests.",
    ),
    "services": (
        "Home Services",
        "services",
        "Moving and cleaning quotations and appointments.",
    ),
    "fiber": (
        "Clearline",
        "broadband",
        "Address availability, plans, installation and accounts.",
    ),
    "connect": (
        "City Connect",
        "broadband",
        "Address availability, plans, installation and accounts.",
    ),
    "mobile": (
        "BudgetWise",
        "mobile",
        "Mobile plans, data add-ons and activation.",
    ),
    "energy": (
        "Home Energy",
        "energy",
        "Address services, account changes and bills.",
    ),
    "bank": (
        "Everyday Bank",
        "bank",
        "Accounts, transfers, pending transactions and statements.",
    ),
}

FORM_FIELDS = {
    "calendar": ["title", "start", "end", "location"],
    "application": ["unit", "quote_id", "start", "term_weeks"],
    "inspection": ["unit", "start", "end", "note"],
    "elevator": ["address", "start", "end", "note"],
    "bond": ["agreement_id", "amount", "action", "note"],
    "moving": ["address_from", "address_to", "start", "end", "quote_id", "note"],
    "cleaning": ["address", "start", "quote_id", "note"],
    "broadband": ["address", "plan", "start", "end", "action", "note"],
    "mobile": ["plan", "action", "note"],
    "energy": ["address", "start", "action", "note"],
    "transfer": ["payee", "amount", "purpose", "approval_id"],
    "approval": ["purpose", "amount", "payee", "object_id", "note"],
    "route": ["address", "destination", "depart_at", "arrive_by"],
}
