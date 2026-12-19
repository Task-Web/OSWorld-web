"""Original vector catalogue art for the local merchant demo."""

from html import escape


SHAPES = {
    "Storage": '<path d="M22 35l39-16 63 14-7 33-45 15-44-13z" fill="#407e81"/><path d="M22 35l50 14 52-16-63-14z" fill="#8bb6ad"/><path d="M30 46l42 11 46-14m-86 12 40 11 43-14m-77-4 3 15m12-12 2 16m17-11v15m20-20-2 16m15-21-3 15" fill="none" stroke="#b1d0bf" stroke-width="2"/><path d="M32 33l31-10 43 10-35 9z" fill="#2e5c62"/>',
    "Kitchen": '<path d="M45 18h62v52H45z" fill="#a7afbe"/><path d="M33 27h60v52H33z" fill="#d5a68b"/><path d="M39 29v47m5-47v47m42-47v47M34 65h58m-58 4h58" stroke="#fff0de" opacity=".9"/>',
    "Office": '<path d="M40 20h57v60H40z" fill="#446386"/><path d="M49 24h56v56H49z" fill="#e1dcce"/><path d="M56 30h42v10H56z" fill="#7397ab"/><path d="M55 46h41m-41 6h41m-41 6h41m-41 6h41" stroke="#aeb3ac"/>',
    "Garden": '<path d="M46 37h55l-9 40H55z" fill="#b26346"/><path d="M42 31h63v11H42z" fill="#d38b60"/><path d="M73 31V16m0 9q-13-10-16-6 3 10 16 9m1-8q11-12 16-10-1 11-16 14" fill="#6c8f64" stroke="#527954" stroke-width="2"/>',
    "Cleaning": '<path d="M53 31h40l-5 47H58z" fill="#689dbe"/><path d="M53 38a20 21 0 1 1 40 0" stroke="#346e8e" stroke-width="3" fill="none"/><path d="M82 30l21-18" stroke="#6b6b62" stroke-width="5"/><path d="M55 45h36m-32 21h28" stroke="#a8cce0"/>',
    "Travel": '<rect x="45" y="25" width="58" height="53" rx="10" fill="#456777"/><path d="M64 25v-9h20v9m-31 12h42m-42 6h42m-42 20h42" stroke="#a9c7c7" stroke-width="3" fill="none"/><circle cx="58" cy="81" r="4" fill="#2c404b"/><circle cx="91" cy="81" r="4" fill="#2c404b"/>',
    "Events": '<path d="M32 35h81l7 37-89 8z" fill="#a86685"/><path d="M30 33l31-10 53 10-22 18-62-8z" fill="#d69cb0"/><path d="M45 46l-3 29m20-26-3 26m33-25 5 24" stroke="#edc3ce"/>',
    "Packaging": '<path d="M31 37l40-16 43 13v32L70 83 31 68z" fill="#bd8d54"/><path d="M31 37l39 15 44-18m-44 18v31m-19-55 42 14v17" fill="none" stroke="#e7c79b" stroke-width="4"/>',
}


def illustration(product):
    category = product["category"]
    standard = product["id"].endswith("-S")
    shape = SHAPES.get(category, SHAPES["Packaging"])
    variant = '<path d="M32 45l39 12 45-13m-44 12v17" stroke="#d0e5c5" stroke-width="3" fill="none"/>' if category == "Storage" and not standard else ""
    title = escape(product["name"] + " · " + product["specification"])
    tone = "#e8eeea" if standard else "#dce8e9"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 148 106" role="img" aria-label="{title}">
    <defs><linearGradient id="bg" x2="0" y2="1" gradientUnits="objectBoundingBox"><stop stop-color="#f7f8f5"/><stop offset="1" stop-color="{tone}"/></linearGradient></defs>
    <rect width="148" height="106" fill="url(#bg)"/><ellipse cx="73" cy="82" rx="49" ry="8" fill="#2b4a4b" opacity=".12"/>{shape}{variant}</svg>'''
