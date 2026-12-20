"""Product chrome for server-rendered service pages mounted by a consumer."""

from flask import render_template_string
from markupsafe import Markup


TABS = (
    ("overview", "My dashboard"),
    ("documents", "Employment records"),
    ("returns", "Asset returns"),
    ("appointments", "Appointments"),
    ("fees", "Fees & clearance"),
    ("device", "IT services"),
    ("records", "Records office"),
)

SHELL = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} | {{ 'OneDrive' if site == 'orgdrive' else 'myNorthbridge' }}</title>
<link rel="stylesheet" href="/products.css">
{% if fonts %}<link rel="stylesheet" href="/vendor/fonts/fonts.css">{% endif %}
<link rel="stylesheet" href="/typography.css">
{% if site == 'exit' %}<link rel="stylesheet" href="/vendor/university.css">{% endif %}
<link rel="stylesheet" href="/service-pages.css">
</head><body class="site-{{ site }}" data-task-site="{{ site }}">
{% if site == 'exit' %}
<div class="u-top"><span>Northbridge University · Staff services</span><span>Help desk | English</span></div>
<header class="u-header">
  <a class="u-brand" href="/" aria-label="Staff services home">
    <img class="crest" src="/branding/university-crest.png" alt="Northbridge University crest" width="49" height="59">
    <div><strong>Northbridge</strong><span>UNIVERSITY</span></div>
  </a>
  {{ account }}
</header>
<nav class="u-nav" aria-label="Staff services">
{% for tab, name in tabs %}<a href="/#{{ tab }}" class="{{ 'active' if tab == active else '' }}"{% if tab == active %} aria-current="page"{% endif %}>{{ name }}</a>{% endfor %}
</nav>
<main class="u-layout">
  <div class="crumbs"><a href="/">myNorthbridge</a> › <a href="/#{{ active }}">Employment records</a> › {{ title }}</div>
  <div class="u-pagehead"><h1>{{ title }}</h1></div>
  <section class="u-panel"><div class="u-panel-body u-form-width">{{ content }}</div></section>
</main>
<footer class="u-footer"><span>Northbridge University · Human Resources and Campus Services</span><span>Privacy | Accessibility</span></footer>
{% else %}
<header class="cloud-top">
  <a class="brand" href="/" aria-label="OneDrive home">
    <svg width="30" height="25" viewBox="0 0 48 32" aria-hidden="true"><path fill="#fff" d="M19 4a13 13 0 0 1 22 8 9 9 0 0 1-1 18H11a10 10 0 1 1 1-20 12 12 0 0 1 7-6"/><path fill="#a2d3fa" d="m12 10 15 9 14-7a9 9 0 0 1-1 18H11a10 10 0 0 1 1-20"/><path fill="#d2eaff" d="m2 22 25-3 13 11H11a10 10 0 0 1-9-8"/></svg>
    OneDrive
  </a>
  <div class="cloud-search"><input id="service-search" aria-label="Search recycle bin" placeholder="Search recycle bin"></div>
  <div class="right">{{ account }}</div>
</header>
<div class="cloud-layout">
  <nav class="cloud-sidebar" aria-label="OneDrive">
    <a class="nav-item" href="/"><span>My files</span></a>
    <a class="nav-item active" href="/recycle-bin" aria-current="page"><span>Recycle bin</span></a>
  </nav>
  <main class="cloud-main"><div class="cloud-heading"><h1>{{ title }}</h1></div>{{ content }}</main>
</div>
{% endif %}
<p id="service-error" role="alert" hidden></p>
<script src="/service-pages.js" defer></script>
</body></html>"""

ACCOUNT = """<details class="service-account">
<summary class="profile" aria-label="Account menu">
  <p>{{ profile.get('name', 'Account holder') }}{% if site == 'exit' %}<br><small>{{ profile.get('employee_id', '') }} · Staff account</small>{% endif %}</p>
  <span class="avatar">{{ profile.get('initials', '') }}</span>
</summary>
<div class="popover"><p><strong>{{ profile.get('name', 'Account holder') }}</strong></p>
<p>{{ profile.get('work_email', '') }}</p><button class="btn outline" id="service-signout" type="button">Sign out</button></div>
</details>"""


def render_service_page(app, site, title, content, *, active="documents"):
    """Wrap trusted renderer markup; public profile values remain autoescaped."""
    if site not in {"exit", "orgdrive"}:
        raise ValueError("Unsupported service page product")
    profile = app.config["OFFBOARDING_PROFILE"]
    account = Markup(render_template_string(ACCOUNT, profile=profile, site=site))
    return render_template_string(
        SHELL,
        title=title,
        site=site,
        profile=profile,
        account=account,
        content=Markup(content),
        tabs=TABS,
        active=active,
        fonts=app.config["OFFBOARDING_HAS_FONTS"],
    )
