import os, asyncio, logging, sqlite3
from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import Message, CallbackQuery, ChatJoinRequest, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.exceptions import TelegramAPIError
from urllib.parse import urlparse

logging.basicConfig(level=logging.INFO)
BOT_TOKEN=os.environ['BOT_TOKEN']
ADMIN_ID=int(os.environ['ADMIN_ID'])
CHANNEL_ID=int(os.environ['CHANNEL_ID'])
path=os.getenv('DB_PATH','/data/bot.sqlite3')
os.makedirs(os.path.dirname(os.path.abspath(path)),exist_ok=True)
db=sqlite3.connect(path)
db.execute('CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY,v TEXT)')
db.execute('CREATE TABLE IF NOT EXISTS requests (uid INTEGER, stamp INTEGER, status TEXT, PRIMARY KEY(uid,stamp))')
for k,v in {'text':'Для завершения подписки подайте заявку по новой ссылке.','url':os.getenv('TARGET_URL',''),'button':'Подать заявку повторно','enabled':'1'}.items():
    db.execute('INSERT OR IGNORE INTO settings VALUES (?,?)',(k,v))
db.commit()
def get(k): return db.execute('SELECT v FROM settings WHERE k=?',(k,)).fetchone()[0]
def put(k,v):
    db.execute('UPDATE settings SET v=? WHERE k=?',(v,k)); db.commit()
def valid_url(s):
    p=urlparse(s); return p.scheme=='https' and p.netloc=='t.me' and bool(p.path.strip('/'))
def keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=get('button'),url=get('url'))]])
def menu():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t,callback_data=k)] for k,t in [('text','Изменить текст'),('url','Изменить ссылку'),('button','Изменить кнопку'),('preview','Предпросмотр'),('stats','Статистика'),('toggle','Включить / выключить')]])
r=Router(); pending={}
@r.chat_join_request()
async def join(q:ChatJoinRequest,bot:Bot):
    if q.chat.id!=CHANNEL_ID: return
    key=(q.from_user.id,int(q.date.timestamp()))
    cur=db.execute('INSERT OR IGNORE INTO requests VALUES (?,?,?)',(*key,'received')); db.commit()
    if not cur.rowcount: return
    status='skipped'
    if get('enabled')=='1' and valid_url(get('url')):
        try:
            await bot.send_message(q.user_chat_id,get('text'),reply_markup=keyboard()); status='sent'
        except TelegramAPIError:
            logging.exception('Message delivery failed'); status='failed'
    db.execute('UPDATE requests SET status=? WHERE uid=? AND stamp=?',(status,*key)); db.commit()
@r.message(Command('admin'))
async def admin(m:Message):
    if m.from_user.id!=ADMIN_ID or m.chat.type!='private': return
    pending.pop(ADMIN_ID,None)
    await m.answer('Панель управления. Рассылка: '+('включена' if get('enabled')=='1' else 'выключена'),reply_markup=menu())
@r.callback_query(F.data.in_({'text','url','button','preview','stats','toggle'}))
async def callback(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID: return await c.answer('Нет доступа',show_alert=True)
    await c.answer(); k=c.data
    if k in ('text','url','button'):
        pending[ADMIN_ID]=k; await c.message.answer('Отправьте новое значение. /admin — отмена.'); return
    if k=='toggle':
        put('enabled','0' if get('enabled')=='1' else '1'); await c.message.answer('Рассылка: '+('включена' if get('enabled')=='1' else 'выключена'),reply_markup=menu())
    elif k=='preview':
        if valid_url(get('url')): await c.message.answer(get('text'),reply_markup=keyboard())
        else: await c.message.answer('Сначала задайте ссылку.')
    elif k=='stats':
        rows=dict(db.execute('SELECT status,COUNT(*) FROM requests GROUP BY status').fetchall())
        await c.message.answer(f"Всего заявок: {sum(rows.values())}\nОтправлено: {rows.get('sent',0)}\nОшибки: {rows.get('failed',0)}\nПропущено: {rows.get('skipped',0)}\nНе завершено: {rows.get('received',0)}",reply_markup=menu())
@r.message(F.text)
async def edit(m:Message):
    if m.from_user.id!=ADMIN_ID or m.chat.type!='private' or ADMIN_ID not in pending: return
    k=pending[ADMIN_ID]; v=m.text.strip()
    if not v or (k=='url' and not valid_url(v)) or (k=='button' and len(v)>64) or (k=='text' and len(v)>4096):
        return await m.answer('Некорректное значение. Попробуйте ещё раз.')
    put(k,v); pending.pop(ADMIN_ID); await m.answer('Сохранено.',reply_markup=menu())
async def main():
    bot=Bot(BOT_TOKEN); dp=Dispatcher(); dp.include_router(r)
    try:
        await bot.delete_webhook(drop_pending_updates=False)
        logging.info('Background Worker started: channel=%s', CHANNEL_ID)
        await dp.start_polling(bot,allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()
        db.close()
if __name__=='__main__': asyncio.run(main())
