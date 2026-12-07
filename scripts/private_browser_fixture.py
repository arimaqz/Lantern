"""Synthetic private posts for the last isolated browser workflow only."""
import os

import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import private_connections, users
from lantern.security.auth import hasher
from lantern.services.private_telegram import commit_batch, toggle

if not os.environ.get('DATABASE_URL','').rsplit('/',1)[-1].startswith('lantern_test_browser_'):
    raise SystemExit('Explicit disposable browser test database required')
with engine().begin() as db:
    owner=db.scalar(sa.select(users.c.id).where(users.c.username=='analyst'))
    if not owner: raise SystemExit('Synthetic analyst account required')
    db.execute(private_connections.insert().values(owner_id=owner,enabled=True,status='ready',allowed_channels=[{'id':123,'name':'Synthetic private channel'}]))
    db.execute(users.insert().values(username='other-fixture',password_hash=hasher.hash('synthetic-other-password'),role='admin'))
commit_batch(owner,123,'Synthetic private channel',[{'id':10,'text':'گزارش خصوصی ساختگی\n\nsynthetic-private-news-fixture. This is fabricated test content only.','published_at':None,'original_url':'https://t.me/c/123/10'}],10)
toggle(owner,False)
print('Synthetic private browser fixture prepared in disposable database; no Telegram session used.')
