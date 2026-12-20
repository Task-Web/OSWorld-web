"""Opaque per-recipient marketing preference capabilities. GET is read-only."""
import hashlib
import re
import secrets
from html import escape
from urllib.parse import urlsplit


def table(db):
    db.execute('CREATE TABLE IF NOT EXISTS marketing_unsubscribe (token_hash TEXT PRIMARY KEY, identity TEXT NOT NULL,email TEXT NOT NULL,created_at TEXT NOT NULL)')


def issue(db,identity,email,origin,created_at):
    parsed=urlsplit(origin)
    if parsed.scheme not in {'http','https'} or not parsed.netloc or parsed.path or parsed.query or parsed.fragment:raise ValueError('A trusted public origin is required')
    if not isinstance(email,str) or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):raise ValueError('A valid recipient is required')
    table(db);token=secrets.token_urlsafe(32)
    db.execute('INSERT INTO marketing_unsubscribe VALUES (?,?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),identity,email.casefold(),created_at))
    return origin.rstrip('/')+'/api/client/marketing/unsubscribe/'+token


def lookup(db,token):
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{40,80}',token):return None
    table(db)
    return db.execute('SELECT identity,email FROM marketing_unsubscribe WHERE token_hash=?',(hashlib.sha256(token.encode()).hexdigest(),)).fetchone()


def unsubscribe(state,email,at):
    found=False
    for contact in state.get('marketing',{}).get('contacts',[]):
        if str(contact.get('email','')).casefold()==email.casefold():
            contact.update(status='unsubscribed',unsubscribed_at=at,updated_at=at);found=True
    return found


def page(studio,email,done=False):
    local,_,domain=email.partition('@');masked=(local[:1]+'…@'+domain) if domain else 'your email'
    content=('<p role="status">You are unsubscribed from marketing emails.</p>' if done else '<p>Stop receiving studio news and offers for '+escape(masked)+'. Essential order and gallery messages are separate.</p><form method="post"><button>Unsubscribe</button></form>')
    return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Email preferences</title><style>body{font:16px Arial,sans-serif;color:#353535;background:#faf9f7;margin:0}main{max-width:440px;margin:12vh auto;padding:40px;background:white;border:1px solid #ddd;text-align:center}h1{font:30px Georgia,serif}button{background:#55a79e;color:white;border:0;padding:14px 24px;cursor:pointer}p{line-height:1.6}</style><main><p>'+escape(studio)+'</p><h1>Email preferences</h1>'+content+'</main></html>'
