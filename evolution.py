"""Additive v0.2 game state. Existing players, duels and payments are retained."""
import re
import secrets
from datetime import datetime, timezone
from store import Store, GameError

PLANETS = [
 ('Нексус','заброшенная станция'),('Эхо','кристальные пещеры'),('Аврора','ледяные руины'),
 ('Пирос','вулканические тоннели'),('Мираж','песчаные архивы'),('Вега','орбитальные сады'),
 ('Орион','кладбище кораблей'),('Астра','светящийся лес'),('Обсидиан','древний монолит'),('Зенит','край галактики')]
SLOTS = [('frame','Рамка'),('emblem','Эмблема'),('suit','Костюм'),('artifact','Артефакт'),('companion','Спутник')]
RARITIES = ['Обычный','Необычный','Редкий','Эпический','Легендарный']
ITEMS = {f'{i}-{j}': {'name':f'{label} «{planet}»','slot':slot,'rarity':RARITIES[j], 'planet':i} for i,(planet,_) in enumerate(PLANETS) for j,(slot,label) in enumerate(SLOTS)}

def today(): return datetime.now(timezone.utc).date().isoformat()

def level(p): return 1+p['xp']//100

def available(p,i): return 0<=i<len(PLANETS) and level(p)>=1+2*i

class EvolutionStore(Store):
    def __init__(self,path):
        super().__init__(path)
        with self.tx() as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS ev_inventory(tg INTEGER NOT NULL REFERENCES players(tg), item TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty>0), PRIMARY KEY(tg,item));
            CREATE TABLE IF NOT EXISTS ev_equipped(tg INTEGER NOT NULL REFERENCES players(tg), slot TEXT NOT NULL, item TEXT NOT NULL, PRIMARY KEY(tg,slot), FOREIGN KEY(tg,item) REFERENCES ev_inventory(tg,item));
            CREATE TABLE IF NOT EXISTS ev_quests(tg INTEGER NOT NULL REFERENCES players(tg), day TEXT NOT NULL, PRIMARY KEY(tg,day));
            CREATE TABLE IF NOT EXISTS ev_promos(code TEXT PRIMARY KEY, coins INTEGER NOT NULL CHECK(coins>0), max_uses INTEGER NOT NULL CHECK(max_uses>0), expires TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS ev_redemptions(code TEXT NOT NULL REFERENCES ev_promos(code), tg INTEGER NOT NULL REFERENCES players(tg), PRIMARY KEY(code,tg));
            CREATE TABLE IF NOT EXISTS ev_expeditions(tg INTEGER NOT NULL REFERENCES players(tg), day TEXT NOT NULL, planet INTEGER NOT NULL, item TEXT NOT NULL, PRIMARY KEY(tg,day));
            ''')

    def explore(self,tg,i,day=None):
        day=day or today()
        with self.tx() as c:
            p=c.execute('SELECT * FROM players WHERE tg=?',(tg,)).fetchone()
            if not p: raise GameError('Сначала /start.')
            if not available(p,i): raise GameError('Планета ещё закрыта.')
            if p['explored']==day: raise GameError('Экспедиция сегодня уже завершена (UTC).')
            # Free drops only. No paid retries or purchased random rewards.
            roll=secrets.randbelow(100)
            j=0 if roll<50 else 1 if roll<75 else 2 if roll<90 else 3 if roll<98 else 4
            item=f'{i}-{j}'
            xp,coins=30,40+5*i
            bonus=25 if p['referred_by'] and not p['referral_paid'] else 0
            c.execute('UPDATE players SET explored=?,xp=xp+?,coins=coins+? WHERE tg=?',(day,xp,coins+bonus,tg))
            if bonus:
                c.execute('UPDATE players SET referral_paid=1 WHERE tg=?',(tg,))
                c.execute('UPDATE players SET coins=coins+50 WHERE tg=?',(p['referred_by'],))
            c.execute('INSERT INTO ev_inventory VALUES(?,?,1) ON CONFLICT(tg,item) DO UPDATE SET qty=qty+1',(tg,item))
            c.execute('INSERT INTO ev_expeditions VALUES(?,?,?,?)',(tg,day,i,item))
            return xp,coins,bonus,item

    def inventory(self,tg):
        with self.tx() as c:
            return [dict(r) for r in c.execute('''SELECT i.item,i.qty,CASE WHEN e.item IS NULL THEN 0 ELSE 1 END equipped FROM ev_inventory i LEFT JOIN ev_equipped e ON i.tg=e.tg AND i.item=e.item WHERE i.tg=? ORDER BY i.item''',(tg,))]

    def equip(self,tg,item):
        if item not in ITEMS: raise GameError('Предмет не найден.')
        with self.tx() as c:
            if not c.execute('SELECT 1 FROM ev_inventory WHERE tg=? AND item=?',(tg,item)).fetchone(): raise GameError('Предмета нет в инвентаре.')
            slot=ITEMS[item]['slot']
            if c.execute('DELETE FROM ev_equipped WHERE tg=? AND slot=? AND item=?',(tg,slot,item)).rowcount: return False
            c.execute('INSERT INTO ev_equipped VALUES(?,?,?) ON CONFLICT(tg,slot) DO UPDATE SET item=excluded.item',(tg,slot,item))
            return True

    def quests(self,tg,day=None):
        day=day or today()
        with self.tx() as c:
            p=c.execute('SELECT daily,explored FROM players WHERE tg=?',(tg,)).fetchone()
            if not p: raise GameError('Сначала /start.')
            return p['daily']==day,p['explored']==day,bool(c.execute('SELECT 1 FROM ev_quests WHERE tg=? AND day=?',(tg,day)).fetchone())

    def claim_quest(self,tg,day=None):
        day=day or today()
        with self.tx() as c:
            p=c.execute('SELECT daily,explored FROM players WHERE tg=?',(tg,)).fetchone()
            if not p or p['daily']!=day or p['explored']!=day: raise GameError('Сначала выполни оба задания.')
            if not c.execute('INSERT OR IGNORE INTO ev_quests VALUES(?,?)',(tg,day)).rowcount: raise GameError('Награда уже получена.')
            c.execute('UPDATE players SET xp=xp+25,coins=coins+30 WHERE tg=?',(tg,))

    def create_promo(self,code,coins,max_uses,expires):
        code=code.upper()
        if not re.fullmatch(r'[A-Z0-9_-]{3,24}',code) or not 1<=coins<=1000 or not 1<=max_uses<=10000: raise GameError('Код: 3–24 символа A-Z, 0-9, _ или -. Монеты: 1–1000; активации: 1–10000.')
        try: end=datetime.strptime(expires,'%Y-%m-%d').date().isoformat()
        except ValueError: raise GameError('Дата в формате YYYY-MM-DD.')
        if end<today(): raise GameError('Дата уже прошла.')
        with self.tx() as c:
            if not c.execute('INSERT OR IGNORE INTO ev_promos VALUES(?,?,?,?)',(code,coins,max_uses,end)).rowcount: raise GameError('Код уже существует.')

    def redeem(self,tg,code,day=None):
        code=code.strip().upper(); day=day or today()
        with self.tx() as c:
            p=c.execute('SELECT * FROM ev_promos WHERE code=?',(code,)).fetchone()
            if not p or p['expires']<day: raise GameError('Промокод недоступен.')
            if c.execute('SELECT 1 FROM ev_redemptions WHERE code=? AND tg=?',(code,tg)).fetchone(): raise GameError('Ты уже использовал этот код.')
            if c.execute('SELECT COUNT(*) FROM ev_redemptions WHERE code=?',(code,)).fetchone()[0]>=p['max_uses']: raise GameError('Лимит активаций исчерпан.')
            c.execute('INSERT INTO ev_redemptions VALUES(?,?)',(code,tg))
            c.execute('UPDATE players SET coins=coins+? WHERE tg=?',(p['coins'],tg))
            return p['coins']

    def stats(self):
        with self.tx() as c:
            return dict(c.execute('''SELECT COUNT(*) players,COALESCE(SUM(coins),0) coins,COALESCE(SUM(CASE WHEN daily=? OR explored=? THEN 1 ELSE 0 END),0) active,(SELECT COUNT(*) FROM ev_expeditions) expeditions,(SELECT COUNT(*) FROM ev_redemptions) redemptions,(SELECT COALESCE(SUM(amount),0) FROM payments WHERE refunded=0) stars FROM players''',(today(),today())).fetchone())
