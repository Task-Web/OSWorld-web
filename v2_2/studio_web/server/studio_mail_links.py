"""Render real cross-app invitations using configured or trusted frontend origins."""
import re
from urllib.parse import urlsplit

DEFAULT_ORIGIN='http://127.0.0.1:8046'
DEFAULT_TRUSTED={f'http://{host}:{port}' for host in ('127.0.0.1','localhost') for port in (8046,)}
PATH=re.compile(r'(?<![\w/:])/(?:client/(?:studio/)?(?:documents|invoices|gallery|galleries|bookings)/|book/)[A-Za-z0-9_./-]+(?:\?[^\s<>"\']*)?')
URL=re.compile(r'https?://[^\s<>"\']+')

def origin(request_origin=None,configured=None,trusted=()):
    preferred=(configured or DEFAULT_ORIGIN).rstrip('/')
    parts=urlsplit(preferred)
    if parts.scheme not in ('http','https') or not parts.netloc or parts.path or parts.query or parts.fragment or parts.username or parts.password:raise ValueError('Invalid public Studio origin')
    candidate=(request_origin or '').rstrip('/')
    return candidate if candidate in DEFAULT_TRUSTED|set(trusted)|{preferred} else preferred

def absolute(path,base):
    return base.rstrip('/')+path if path.startswith('/') and not path.startswith('//') else path

def render(body,base):
    # MailHub's native send contract stores bodyFormat=text. Keep text as text.
    return PATH.sub(lambda match:absolute(match.group(0),base),body)
