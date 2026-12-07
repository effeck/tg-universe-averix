import asyncio
import logging
import os
import re
from urllib.parse import quote
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import (BotCommand, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
                           LabeledPrice, Message, PreCheckoutQuery, BufferedInputFile)
from dotenv import load_dotenv
from store import GameError, CHOICES, STAR_PRICE
from evolution import EvolutionStore as Store, PLANETS, ITEMS, available
from passport import passport

load_dotenv()
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
router=Router()
router.message.filter(F.chat.type == 'private')
router.callback_query.filter(F.message.chat.type == 'private')
SUPPORT=os.getenv('SUPPORT_CONTACT','').strip()
ADMIN=int(os.getenv('ADMIN_ID') or '0')
PAYMENTS=os.getenv('ENABLE_STARS','0')=='1' and bool(SUPPORT) and bool(ADMIN)
PRODUCT='supporter_v1'

def kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t,callback_data=v) for t,v in row] for row in rows])

def menu():
    rows=[[('👤 Паспорт','profile'),('🎁 Награда дня','daily')],
          [('🌌 Экспедиция','explored'),('⚔️ Дуэль','duel')],
          [('🏆 Топ игроков','top'),('🛍 Магазин','shop')],
          [('🎒 Инвентарь','inventory:0'),('🎯 Задания','quests')],
          [('👥 Пригласить','invite'),('⚙️ Приватность','privacy')]]
    return kb(rows)

def name(u): return u.full_name[:80]
def title(p): return 'Основатель' if p['id']<=1000 else 'Странник'
def visible(p): return f"Игрок #{p['id']}" if p.get('privacy') else p['name']
def profile_text(p,supporter):
    level=1+p['xp']//100
    return (f"✦ TG UNIVERSE — ПАСПОРТ\n\n{visible(p)}\nID #{p['id']:06d} · {title(p)}\n"
            f"Уровень {level} · {p['xp']%100}/100 XP\nОпыт: {p['xp']}\nU-Coins: {p['coins']}\n"
            f"Победы с наградой: {p['wins']}\n" + ('🔭 Значок исследователя\n' if p['badge'] else '')+
            ('⭐ Покровитель вселенной\n' if supporter else ''))

def share_markup(link,text):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='📤 Поделиться',url='https://t.me/share/url?url='+quote(link,safe='')+'&text='+quote(text,safe=''))], [InlineKeyboardButton(text='🏠 Меню',callback_data='home')]])

async def show(m,text,reply_markup=None):
    if m.text is not None:
        try:
            await m.edit_text(text,reply_markup=reply_markup)
            return
        except TelegramAPIError as e:
            if 'message is not modified' in str(e).lower(): return
    await m.answer(text,reply_markup=reply_markup)

async def link(bot,payload):
    return f'https://t.me/{(await bot.me()).username}?start={payload}'

async def open_duel(m,store,token,tg):
    d=store.duel(token,tg)
    await m.answer(f"⚔️ {visible(d)} вызывает тебя на дуэль!\nХод соперника скрыт. Выбирай свой:",reply_markup=kb([[(label,f'play:{token}:{key}')] for key,label in CHOICES.items()]))

@router.message(Command('start'))
async def start(m:Message,store:Store):
    args=(m.text or '').split(maxsplit=1)
    payload=args[1] if len(args)==2 else ''
    ref=int(payload[2:]) if re.fullmatch(r'r_[0-9]{1,19}',payload) else None
    if ref is not None: ref=store.ref_by_id(ref) if ref<=2**63-1 else None
    # Duel deep links also credit the inviter if the visitor is new.
    if re.fullmatch(r'd_[A-Za-z0-9_-]{16}',payload):
        try: ref=store.duel(payload[2:],m.from_user.id)['owner']
        except GameError: pass
    p=store.register(m.from_user.id,name(m.from_user),ref)
    if re.fullmatch(r'd_[A-Za-z0-9_-]{16}',payload):
        try:
            await open_duel(m,store,payload[2:],m.from_user.id)
            return
        except GameError as e: await m.answer(str(e))
    await m.answer(f"🌌 Добро пожаловать в TG Universe: Evolution!\nТвой паспорт #{p['id']:06d}.\nПо умолчанию ты скрыт из публичного рейтинга.\nВыполняй экспедиции, вызывай друзей и собирай достижения.",reply_markup=menu())

@router.message(Command('menu','profile','help'))
async def commands(m:Message,store:Store):
    p=store.register(m.from_user.id,name(m.from_user))
    if (m.text or '').split()[0].split('@')[0]=='/profile':
        await m.answer(profile_text(p,store.has_supporter(p['tg'])),reply_markup=menu())
    else: await m.answer('Выбирай действие. /privacy — настройка рейтинга; /terms — правила; /paysupport — помощь.',reply_markup=menu())

@router.message(Command('terms','privacy','paysupport'))
async def info(m:Message,store:Store):
    cmd=(m.text or '').split()[0].split('@')[0]
    if cmd=='/privacy':
        p=store.register(m.from_user.id,name(m.from_user))
        await m.answer('Храним Telegram ID, имя, игровой прогресс, связи приглашений и платежи (если включены). Рейтинг можно скрыть; в дуэлях будет показан игровой ID. Для удаления данных обратись: '+(SUPPORT or 'к администратору бота')+'.',reply_markup=kb([[('Переключить видимость рейтинга','privacy')]]))
    elif cmd=='/terms':
        await m.answer('Игра бесплатна. U-Coins не имеют денежной стоимости, не выводятся и не обмениваются на Stars. Покупки Stars дают только косметический значок; не влияют на победы. Вопросы и возвраты: '+(SUPPORT or 'администратор бота')+'.')
    else: await m.answer('По вопросам покупок и возвратов: '+(SUPPORT or 'платежи не настроены')+'. Укажи дату и ID платежа; не отправляй пароли или коды.')

@router.callback_query(F.data.in_({'home','profile','daily','explored','duel','top','shop','invite','privacy','buy_badge','stars'}))
async def action(q:CallbackQuery,store:Store,bot:Bot):
    tg=q.from_user.id
    p=store.register(tg,name(q.from_user))
    m=q.message
    try:
        k=q.data
        if k=='home': await show(m,'🌌 Главное меню',reply_markup=menu())
        elif k=='profile':
            url=await link(bot,f'r_{p["id"]}')
            await show(m,profile_text(p,store.has_supporter(tg)),reply_markup=kb([[('🖼 Графический паспорт','passport')],[('👥 Поделиться ссылкой','invite')],[('🏠 Меню','home')]]))
        elif k=='daily':
            xp,coins=store.claim(tg,k)
            await show(m,f'🎁 Награда получена!\n+{xp} XP · +{coins} U-Coins',reply_markup=menu())
        elif k=='explored':
            await planets_screen(m,p)
        elif k=='duel':
            await show(m,'Выбери тайный ход, затем отправь ссылку другу. Вызов действует 24 часа; без ставок.',reply_markup=kb([[(v,'create:'+k)] for k,v in CHOICES.items()]))
        elif k=='top':
            lines=[f'{i}. {x["name"]} — {x["xp"]} XP' for i,x in enumerate(store.leaderboard(),1)]
            await show(m,'🏆 ТОП 10\n\n'+('\n'.join(lines) or 'Пока нет игроков.'),reply_markup=menu())
        elif k=='shop':
            rows=[[('🔭 Значок — 250 U-Coins','buy_badge')]]
            if PAYMENTS: rows.append([(f'⭐ Покровитель — {STAR_PRICE} Stars','stars')])
            rows.append([('🏠 Меню','home')])
            await show(m,'🛍 Только косметика. Покупки не дают боевого преимущества.',reply_markup=kb(rows))
        elif k=='buy_badge':
            store.buy_badge(tg)
            await show(m,'🔭 Значок исследователя получен!',reply_markup=menu())
        elif k=='invite':
            url=await link(bot,f'r_{p["id"]}')
            await show(m,f'👥 Пригласи друга. После его первой экспедиции ты получишь 50 U-Coins, а друг — 25.\n{url}',reply_markup=share_markup(url,'Присоединяйся к TG Universe!'))
        elif k=='privacy':
            hidden=store.toggle_privacy(tg)
            await show(m,'Ты скрыт из рейтинга.' if hidden else 'Ты снова виден в рейтинге.',reply_markup=menu())
        elif k=='stars':
            if not PAYMENTS: raise GameError('Платежи пока выключены.')
            if store.has_supporter(tg): raise GameError('Значок уже куплен.')
            await m.answer('Покупая значок, ты соглашаешься с /terms. Поддержка: /paysupport.')
            await bot.send_invoice(tg,title='Покровитель вселенной',description='Постоянный косметический значок профиля, без игровых преимуществ.',payload=f'{PRODUCT}:{tg}',currency='XTR',prices=[LabeledPrice(label='Значок',amount=STAR_PRICE)])
        await q.answer()
    except GameError as e: await q.answer(str(e),show_alert=True)

async def planets_screen(m,p):
    rows=[[(f'{"🌌" if available(p,i) else "🔒"} {planet} · ур. {1+2*i}',f'planet:{i}')] for i,(planet,_) in enumerate(PLANETS)]
    rows.append([('🏠 Меню','home')])
    await show(m,'🌌 Карта галактики\nОдна бесплатная экспедиция в сутки (UTC).\nШансы предметов: 50 / 25 / 15 / 8 / 2%.',reply_markup=kb(rows))

async def inventory_screen(m,store,tg,page=0):
    items=store.inventory(tg)
    last=max(0,(len(items)-1)//8); page=max(0,min(page,last))
    rows=[]; lines=[]
    for r in items[page*8:page*8+8]:
        item=ITEMS[r['item']]; mark='✅' if r['equipped'] else '▫️'
        lines.append(f'{mark} {item["name"]} ×{r["qty"]} · {item["rarity"]}')
        rows.append([(f'{mark} {item["name"]}',f'equip:{r["item"]}:{page}')])
    nav=[]
    if page: nav.append(('◀️',f'inventory:{page-1}'))
    if page<last: nav.append(('▶️',f'inventory:{page+1}'))
    if nav: rows.append(nav)
    rows.append([('🏠 Меню','home')])
    await show(m,f'🎒 Коллекция {len(items)}/50 · {page+1}/{last+1}\nНажми предмет, чтобы надеть или снять. Экипировка косметическая.\n\n'+('\n'.join(lines) or 'Пока пусто. Отправляйся на планету!'),reply_markup=kb(rows))

@router.callback_query(F.data.in_({'passport','quests','quest_claim'}) | F.data.startswith('planet:') | F.data.startswith('inventory:') | F.data.startswith('equip:'))
async def evolution_action(q:CallbackQuery,store:Store,bot:Bot):
    tg=q.from_user.id; p=store.register(tg,name(q.from_user)); m=q.message; k=q.data
    try:
        if k=='passport':
            picture=await asyncio.to_thread(passport,p,store.inventory(tg),store.has_supporter(tg))
            url=await link(bot,f'r_{p["id"]}')
            await m.answer_photo(BufferedInputFile(picture,filename='passport.png'),caption=f'✦ TG Universe · паспорт #{p["id"]:06d}\nПерешли карточку другу!\n{url}',reply_markup=share_markup(url,'Присоединяйся к TG Universe!'))
        elif k.startswith('planet:'):
            i=int(k.split(':')[1]); xp,coins,bonus,item=store.explore(tg,i)
            info=ITEMS[item]
            await show(m,f'🌌 {PLANETS[i][0]}: {PLANETS[i][1]}.\n+{xp} XP · +{coins} U-Coins'+(f'\n+{bonus} монет за приглашение' if bonus else '')+f'\n🎒 {info["name"]} · {info["rarity"]}',reply_markup=kb([[('🎒 Инвентарь','inventory:0'),('🎯 Задания','quests')],[('🏠 Меню','home')]]))
        elif k.startswith('inventory:'):
            await inventory_screen(m,store,tg,int(k.split(':')[1]))
        elif k.startswith('equip:'):
            _,item,page=k.split(':'); store.equip(tg,item); await inventory_screen(m,store,tg,int(page))
        elif k in ('quests','quest_claim'):
            if k=='quest_claim': store.claim_quest(tg)
            a,b,c=store.quests(tg)
            await show(m,f'🎯 Ежедневные задания (UTC)\n{"✅" if a else "▫️"} Получить награду дня\n{"✅" if b else "▫️"} Исследовать планету\n\nБонус: 25 XP + 30 U-Coins'+(' · получен' if c else '')+'\nПромокод: /promo КОД',reply_markup=kb(([ [('🎁 Забрать бонус','quest_claim')] ] if a and b and not c else [])+[[('🏠 Меню','home')]]))
        await q.answer()
    except GameError as e: await q.answer(str(e),show_alert=True)

@router.message(Command('promo'))
async def redeem_promo(m:Message,store:Store):
    store.register(m.from_user.id,name(m.from_user)); args=(m.text or '').split(maxsplit=1)
    if len(args)!=2: await m.answer('Используй /promo КОД'); return
    try: await m.answer(f'🎁 Промокод активирован: +{store.redeem(m.from_user.id,args[1])} U-Coins',reply_markup=menu())
    except GameError as e: await m.answer(str(e))

@router.message(Command('admin','makepromo','myid'))
async def admin_panel(m:Message,store:Store):
    args=(m.text or '').split(); command=args[0].split('@')[0]
    if command=='/myid': await m.answer(f'Твой Telegram ID: {m.from_user.id}'); return
    if not ADMIN or m.from_user.id!=ADMIN: return
    if command=='/admin':
        x=store.stats()
        await m.answer(f'⚙️ Evolution · админ-панель\nИгроков: {x["players"]}\nАктивных сегодня (награда/экспедиция): {x["active"]}\nМонет в обращении: {x["coins"]}\nЭкспедиций v0.2: {x["expeditions"]}\nПромоактиваций: {x["redemptions"]}\nStars без возвратов: {x["stars"]}\n\nСоздать код: /makepromo КОД МОНЕТЫ ЛИМИТ YYYY-MM-DD (UTC)')
        return
    if len(args)!=5: await m.answer('/makepromo КОД МОНЕТЫ ЛИМИТ YYYY-MM-DD'); return
    try:
        store.create_promo(args[1],int(args[2]),int(args[3]),args[4]); await m.answer('Промокод создан: '+args[1].upper())
    except (GameError,ValueError) as e: await m.answer(str(e) if isinstance(e,GameError) else 'Монеты и лимит — целые числа.')

@router.callback_query(F.data.startswith('create:'))
async def create(q:CallbackQuery,store:Store,bot:Bot):
    try:
        store.register(q.from_user.id,name(q.from_user))
        token=store.new_duel(q.from_user.id,q.data.split(':')[1])
        url=await link(bot,'d_'+token)
        await q.message.answer('⚔️ Вызов готов! Первый друг, принявший его, сыграет с тобой.\n'+url,reply_markup=share_markup(url,'Вызываю тебя на дуэль в TG Universe!'))
        await q.answer()
    except GameError as e: await q.answer(str(e),show_alert=True)

@router.callback_query(F.data.startswith('play:'))
async def play(q:CallbackQuery,store:Store,bot:Bot):
    try:
        store.register(q.from_user.id,name(q.from_user))
        _,token,choice=q.data.split(':')
        d,winner,reward=store.finish_duel(token,q.from_user.id,choice)
        def result(tg):
            outcome='Ничья!' if winner is None else ('Ты победил!' if winner==tg else 'Соперник победил!')
            return '⚔️ '+outcome+f"\nХод создателя: {CHOICES[d['choice']]}\nХод соперника: {CHOICES[choice]}\n"+('Опыт начислен.' if reward else 'Повторная дуэль: без наград.')
        await q.answer('Дуэль завершена!')
        await q.message.answer(result(q.from_user.id),reply_markup=menu())
        try: await bot.send_message(d['owner'],result(d['owner']),reply_markup=menu())
        except TelegramAPIError: logging.info('Could not notify duel owner')
    except GameError as e: await q.answer(str(e),show_alert=True)

@router.pre_checkout_query()
async def checkout(q:PreCheckoutQuery,store:Store):
    valid=(PAYMENTS and q.currency=='XTR' and q.total_amount==STAR_PRICE and q.invoice_payload==f'{PRODUCT}:{q.from_user.id}')
    if valid:
        try: valid=not store.has_supporter(q.from_user.id) and bool(store.profile(q.from_user.id))
        except GameError: valid=False
    await q.answer(ok=valid,error_message=None if valid else 'Покупка недоступна. /paysupport')

@router.message(F.successful_payment)
async def paid(m:Message,store:Store):
    p=m.successful_payment
    if p.currency=='XTR' and p.total_amount==STAR_PRICE and p.invoice_payload==f'{PRODUCT}:{m.from_user.id}':
        store.register(m.from_user.id,name(m.from_user))
        store.payment(m.from_user.id,p.telegram_payment_charge_id,p.total_amount)
        await m.answer('⭐ Спасибо! Значок активирован. Помощь: /paysupport.')
    else:
        logging.error('Unexpected payment payload; manual reconciliation required')
        await m.answer('Платёж требует проверки. Обратись /paysupport.')

@router.message(F.refunded_payment)
async def refunded(m:Message,store:Store):
    p=m.refunded_payment
    # The charge identifies the original payer, regardless of the service message sender.
    record=store.payment_info(p.telegram_payment_charge_id)
    if record: store.refund(record['tg'],p.telegram_payment_charge_id)

@router.message(Command('refund'))
async def refund_command(m:Message,store:Store,bot:Bot):
    if not ADMIN or m.from_user.id!=ADMIN: return
    args=(m.text or '').split(maxsplit=1)
    record=store.payment_info(args[1]) if len(args)==2 else None
    if not record or record['refunded']:
        await m.answer('Используй /refund CHARGE_ID (существующий невозвращённый платёж).')
        return
    try:
        if await bot.refund_star_payment(user_id=record['tg'],telegram_payment_charge_id=record['charge']):
            store.refund(record['tg'],record['charge'])
            await m.answer('Возврат подтверждён Telegram.')
    except TelegramAPIError:
        await m.answer('Telegram не подтвердил возврат. Проверь историю транзакций вручную.')

async def main():
    token=os.environ.get('BOT_TOKEN')
    if not token: raise SystemExit('Заполни BOT_TOKEN в .env')
    db=Path(os.getenv('DB_PATH','data/universe.sqlite3'))
    db.parent.mkdir(parents=True,exist_ok=True)
    store=Store(db)
    bot=Bot(token)
    dp=Dispatcher()
    dp.include_router(router)
    await bot.set_my_commands([BotCommand(command=c,description=d) for c,d in [('start','Начать игру'),('menu','Меню'),('profile','Мой паспорт'),('privacy','Приватность'),('terms','Правила'),('paysupport','Поддержка платежей'),('promo','Активировать промокод'),('myid','Мой Telegram ID')]])
    await bot.delete_webhook(drop_pending_updates=False)
    await dp.start_polling(bot,store=store,allowed_updates=dp.resolve_used_update_types())

if __name__=='__main__': asyncio.run(main())
