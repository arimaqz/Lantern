"""Interactive local Telegram authorization. Secrets never enter arguments/logs."""
import argparse
import asyncio
import getpass
import logging

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import users, private_connections as connections
from lantern.security.telegram_session import save,load,remove,directory


async def setup(owner,disconnect=False):
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    logging.getLogger('telethon').setLevel(logging.CRITICAL)
    if disconnect:
        with engine().begin() as db:
            db.execute(connections.update().where(connections.c.owner_id==owner).values(enabled=False,status='revoked',allowed_channels=[]))
        value=load(owner)
        client=TelegramClient(StringSession(value['session']),value['api_id'],value['api_hash'])
        await client.connect()
        try: await client.log_out()
        finally: await client.disconnect()
        remove(owner)
        with engine().begin() as db:
            db.execute(connections.update().where(connections.c.owner_id==owner).values(enabled=False,status='revoked',allowed_channels=[],safe_error_code=None))
        print('Telegram session revoked and removed. Private content is hidden.')
        return
    api_id=int(getpass.getpass('Telegram API ID: '))
    api_hash=getpass.getpass('Telegram API hash: ')
    phone=getpass.getpass('Phone with country code: ')
    previous=load(owner) if (directory(owner)/'credentials.enc').exists() else None
    client=TelegramClient(StringSession(previous['session'] if previous else ''),api_id,api_hash,connection_retries=1,request_retries=1,flood_sleep_threshold=0)
    try:
        await client.start(phone=phone,code_callback=lambda:getpass.getpass('Telegram login code: '),password=lambda:getpass.getpass('Telegram 2FA password: '))
        channels=[]
        async for dialog in client.iter_dialogs(limit=200):
            entity=dialog.entity
            if dialog.is_channel and getattr(entity,'broadcast',False) and not getattr(entity,'username',None) and not getattr(entity,'left',False):
                channels.append({'id':entity.id,'access_hash':entity.access_hash,'name':dialog.name})
        if not channels:
            print('No joined private broadcast channels found. Nothing enabled.')
            if not previous: await client.log_out()
            return
        for i,channel in enumerate(channels,1): print(str(i)+'. '+channel['name'])
        chosen=input('Select allowed channel numbers, comma-separated (blank cancels): ').strip()
        if not chosen:
            if not previous: await client.log_out()
            return
        indices=sorted({int(x.strip())-1 for x in chosen.split(',')})
        if len(indices)>20 or any(i<0 or i>=len(channels) for i in indices): raise ValueError('invalid_channel_selection')
        selected=[channels[i] for i in indices]
        save(owner,{'api_id':api_id,'api_hash':api_hash,'session':client.session.save(),'channels':selected})
        metadata=[{'id':c['id'],'name':c['name']} for c in selected]
        with engine().begin() as db:
            db.execute(insert(connections).values(owner_id=owner,enabled=True,status='ready',allowed_channels=metadata,checkpoints={}).on_conflict_do_update(index_elements=[connections.c.owner_id],set_={'enabled':True,'status':'ready','allowed_channels':metadata,'safe_error_code':None}))
        print('Private connector authorized. Start its optional worker with Start-PrivateTelegram.ps1.')
    finally: await client.disconnect()


parser=argparse.ArgumentParser()
parser.add_argument('--username',required=True)
parser.add_argument('--disconnect',action='store_true')
args=parser.parse_args()
with engine().connect() as db:
    owner=db.scalar(sa.select(users.c.id).where(users.c.username==args.username,users.c.disabled.is_(False)))
if not owner: raise SystemExit('Active Lantern owner account required')
try: asyncio.run(setup(owner,args.disconnect))
except KeyboardInterrupt: raise SystemExit('Setup cancelled') from None
except Exception: raise SystemExit('Telegram setup failed. Check account authorization locally. Credentials were not logged.') from None
