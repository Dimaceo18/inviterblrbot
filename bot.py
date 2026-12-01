import os, asyncio, logging
from collections import Counter, OrderedDict
from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import Message, CallbackQuery, ChatJoinRequest, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.exceptions import TelegramAPIError
from pathlib import Path
from aiogram.types import LinkPreviewOptions
from aiogram.enums import ParseMode

logging.basicConfig(level=logging.INFO)
BOT_TOKEN=os.environ['BOT_TOKEN']
ADMIN_ID=int(os.environ['ADMIN_ID'])
CHANNEL_ID=int(os.environ['CHANNEL_ID'])
MESSAGE_FILE=Path(__file__).with_name('message.html')
settings={'text':MESSAGE_FILE.read_text(encoding='utf-8').strip(),'enabled':'1'}
seen=OrderedDict()
stats=Counter()
def get(k): return settings[k]
def put(k,v): settings[k]=v
send_options={'parse_mode':ParseMode.HTML,'link_preview_options':LinkPreviewOptions(is_disabled=True)}
def menu():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t,callback_data=k)] for k,t in [('text','Изменить текст'),('preview','Предпросмотр'),('stats','Статистика'),('toggle','Включить / выключить')]])
r=Router(); pending={}
@r.chat_join_request()
async def join(q:ChatJoinRequest,bot:Bot):
    logging.info("Join request received: channel=%s expected=%s", q.chat.id, CHANNEL_ID)
    if q.chat.id!=CHANNEL_ID:
        logging.warning("Join request ignored: channel mismatch")
        return
    key=(q.from_user.id,int(q.date.timestamp()))
    if key in seen:
        logging.info("Duplicate join request ignored")
        return
    seen[key]=True
    if len(seen)>100000: seen.popitem(last=False)
    stats['received']+=1
    status='skipped'
    if get('enabled')=='1':
        try:
            await bot.send_message(q.user_chat_id,get('text'),**send_options); status='sent'
        except TelegramAPIError:
            logging.exception('Message delivery failed'); status='failed'
    logging.info('Join result: %s; request left pending', status)
    stats['received']-=1
    stats[status]+=1
    logging.info('Join request: %s', status)
@r.message(Command('diagnostics'))
async def diagnostics(m:Message,bot:Bot):
    if m.from_user.id!=ADMIN_ID or m.chat.type!='private': return
    try:
        chat=await bot.get_chat(CHANNEL_ID)
        me=await bot.get_me()
        member=await bot.get_chat_member(CHANNEL_ID,me.id)
        await m.answer(f"Канал: {chat.title}\nID: {chat.id}\nСтатус: {member.status}\nПраво приглашать: {getattr(member,'can_invite_users',False)}\nРассылка: {get('enabled')}\nHTML: {MESSAGE_FILE.exists()}\nСтатистика: {dict(stats)}")
    except TelegramAPIError as e:
        logging.exception('Diagnostics failed')
        await m.answer(f'Ошибка проверки канала: {e}')

@r.message(Command('admin'))
async def admin(m:Message):
    if m.from_user.id!=ADMIN_ID or m.chat.type!='private': return
    pending.pop(ADMIN_ID,None)
    await m.answer('Панель управления. Рассылка: '+('включена' if get('enabled')=='1' else 'выключена'),reply_markup=menu())
@r.callback_query(F.data.in_({'text','preview','stats','toggle'}))
async def callback(c:CallbackQuery):
    if c.from_user.id!=ADMIN_ID or not isinstance(c.message, Message) or c.message.chat.type!='private': return await c.answer('Нет доступа',show_alert=True)
    await c.answer(); k=c.data
    if k=='text':
        pending[ADMIN_ID]=k; await c.message.answer('Отправьте текст с HTML-тегами. /admin — отмена.'); return
    if k=='toggle':
        put('enabled','0' if get('enabled')=='1' else '1'); await c.message.answer('Рассылка: '+('включена' if get('enabled')=='1' else 'выключена'),reply_markup=menu())
    elif k=='preview':
        try: await c.message.answer(get('text'),**send_options)
        except TelegramAPIError: await c.message.answer('Ошибка HTML-разметки.')
    elif k=='stats':
        rows=stats.copy()
        await c.message.answer(f"Статистика с запуска\nВсего заявок: {sum(rows.values())}\nОтправлено: {rows.get('sent',0)}\nОшибки: {rows.get('failed',0)}\nПропущено: {rows.get('skipped',0)}\nНе завершено: {rows.get('received',0)}",reply_markup=menu())
@r.message(F.text)
async def edit(m:Message):
    if m.from_user.id!=ADMIN_ID or m.chat.type!='private' or ADMIN_ID not in pending: return
    k=pending[ADMIN_ID]; v=m.text.strip()
    if not v or len(v)>16000:
        return await m.answer('Некорректное значение. Попробуйте ещё раз.')
    try: await m.answer(v,**send_options)
    except TelegramAPIError: return await m.answer('Ошибка HTML-разметки или длины сообщения. Исправьте текст.')
    put(k,v); pending.pop(ADMIN_ID); await m.answer('Изменено до следующего перезапуска.',reply_markup=menu())
async def main():
    if not get('text'): raise ValueError('message.html is empty')
    bot=Bot(BOT_TOKEN); dp=Dispatcher(); dp.include_router(r)
    try:
        await bot.delete_webhook(drop_pending_updates=False)
        logging.info('Background Worker started: channel=%s', CHANNEL_ID)
        logging.info("Allowed updates: %s", dp.resolve_used_update_types())
        await dp.start_polling(bot,allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()

if __name__=='__main__': asyncio.run(main())
