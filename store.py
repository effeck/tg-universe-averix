"""SQLite game state. Each mutation is a short serialized transaction."""
import secrets
import sqlite3
import time
from contextlib import contextmanager, closing
from datetime import datetime, timezone

CHOICES = {'rock': '🪨 Камень', 'paper': '📜 Бумага', 'scissors': '✂️ Ножницы'}
BEATS = {'rock': 'scissors', 'paper': 'rock', 'scissors': 'paper'}
STAR_PRICE = 99

class GameError(Exception):
    pass

class Store:
    def __init__(self, path):
        self.path = str(path)
        with self.tx() as c:
            c.execute('PRAGMA foreign_keys=ON')
            c.executescript('''
            CREATE TABLE IF NOT EXISTS players(
              id INTEGER PRIMARY KEY AUTOINCREMENT, tg INTEGER UNIQUE NOT NULL,
              name TEXT NOT NULL, xp INTEGER NOT NULL DEFAULT 0,
              coins INTEGER NOT NULL DEFAULT 100, wins INTEGER NOT NULL DEFAULT 0,
              joined INTEGER NOT NULL, daily TEXT, explored TEXT,
              referred_by INTEGER REFERENCES players(tg), referral_paid INTEGER NOT NULL DEFAULT 0,
              badge INTEGER NOT NULL DEFAULT 0, privacy INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS duels(
              token TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES players(tg),
              choice TEXT NOT NULL, created INTEGER NOT NULL,
              opponent INTEGER REFERENCES players(tg), opponent_choice TEXT, winner INTEGER,
              CHECK(owner != opponent));
            CREATE INDEX IF NOT EXISTS duel_owner ON duels(owner,created);
            CREATE INDEX IF NOT EXISTS duel_opponent ON duels(opponent,created);
            CREATE TABLE IF NOT EXISTS payments(
              charge TEXT PRIMARY KEY, tg INTEGER NOT NULL REFERENCES players(tg),
              amount INTEGER NOT NULL, refunded INTEGER NOT NULL DEFAULT 0);
            ''')
        with closing(sqlite3.connect(self.path)) as c:
            c.execute('PRAGMA journal_mode=WAL')

    @contextmanager
    def tx(self):
        c = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            c.execute('PRAGMA foreign_keys=ON')
            c.execute('BEGIN IMMEDIATE')
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def register(self, tg, name, ref=None):
        with self.tx() as c:
            valid = ref if ref != tg and c.execute('SELECT 1 FROM players WHERE tg=?',(ref,)).fetchone() else None
            c.execute('INSERT OR IGNORE INTO players(tg,name,joined,referred_by) VALUES(?,?,?,?)', (tg,name[:80],int(time.time()),valid))
            c.execute('UPDATE players SET name=? WHERE tg=?',(name[:80],tg))
            return dict(c.execute('SELECT * FROM players WHERE tg=?',(tg,)).fetchone())

    def ref_by_id(self, player_id):
        with self.tx() as c:
            p = c.execute('SELECT tg FROM players WHERE id=?',(player_id,)).fetchone()
            return p[0] if p else None

    def profile(self,tg):
        with self.tx() as c:
            p = c.execute('SELECT * FROM players WHERE tg=?',(tg,)).fetchone()
            if not p: raise GameError('Сначала запусти /start.')
            return dict(p)

    def claim(self,tg,kind,day=None):
        if kind not in ('daily','explored'): raise ValueError(kind)
        day = day or datetime.now(timezone.utc).date().isoformat()
        xp,coins = (20,50) if kind=='daily' else (30,40)
        with self.tx() as c:
            p = c.execute('SELECT * FROM players WHERE tg=?',(tg,)).fetchone()
            if not p: raise GameError('Сначала /start.')
            if p[kind]==day: raise GameError('Уже получено сегодня. Возвращайся завтра (UTC).')
            c.execute(f'UPDATE players SET {kind}=?,xp=xp+?,coins=coins+? WHERE tg=?',(day,xp,coins,tg))
            if kind=='explored' and p['referred_by'] and not p['referral_paid']:
                c.execute('UPDATE players SET referral_paid=1,coins=coins+25 WHERE tg=?',(tg,))
                c.execute('UPDATE players SET coins=coins+50 WHERE tg=?',(p['referred_by'],))
            return xp,coins

    def leaderboard(self):
        with self.tx() as c:
            return [dict(p) for p in c.execute('SELECT id,name,xp,wins FROM players WHERE privacy=0 ORDER BY xp DESC,wins DESC,id LIMIT 10')]

    def toggle_privacy(self,tg):
        with self.tx() as c:
            c.execute('UPDATE players SET privacy=1-privacy WHERE tg=?',(tg,))
            return bool(c.execute('SELECT privacy FROM players WHERE tg=?',(tg,)).fetchone()[0])

    def buy_badge(self,tg):
        with self.tx() as c:
            p=c.execute('SELECT badge,coins FROM players WHERE tg=?',(tg,)).fetchone()
            if p['badge']: raise GameError('Значок уже твой.')
            if p['coins']<250: raise GameError('Нужно 250 U-Coins.')
            c.execute('UPDATE players SET badge=1,coins=coins-250 WHERE tg=?',(tg,))

    def new_duel(self,tg,choice,now=None):
        if choice not in CHOICES: raise GameError('Неизвестный ход.')
        now=int(time.time()) if now is None else now
        with self.tx() as c:
            count=c.execute('SELECT COUNT(*) FROM duels WHERE owner=? AND created>?',(tg,now-86400)).fetchone()[0]
            if count>=5: raise GameError('Лимит: 5 вызовов за 24 часа.')
            token=secrets.token_urlsafe(12)
            c.execute('INSERT INTO duels(token,owner,choice,created) VALUES(?,?,?,?)',(token,tg,choice,now))
            return token

    def duel(self,token,tg,now=None):
        now=int(time.time()) if now is None else now
        with self.tx() as c:
            p=c.execute('SELECT d.*,p.name,p.privacy,p.id FROM duels d JOIN players p ON p.tg=d.owner WHERE token=?',(token,)).fetchone()
            if not p or now-p['created']>=86400: raise GameError('Вызов не найден или истёк.')
            if p['owner']==tg: raise GameError('Нельзя принять собственный вызов.')
            if p['opponent'] is not None: raise GameError('Вызов уже завершён.')
            return dict(p)

    def finish_duel(self,token,tg,choice,now=None):
        if choice not in CHOICES: raise GameError('Неизвестный ход.')
        now=int(time.time()) if now is None else now
        with self.tx() as c:
            d=c.execute('SELECT * FROM duels WHERE token=?',(token,)).fetchone()
            if not d or now-d['created']>=86400 or d['opponent'] is not None or d['owner']==tg:
                raise GameError('Вызов недоступен.')
            if c.execute('SELECT COUNT(*) FROM duels WHERE opponent=? AND created>?',(tg,now-172800)).fetchone()[0]>=5:
                raise GameError('Лимит принятых вызовов за последние 48 часов.')
            # Rewards are capped per pair: repeated fights are still possible, but no farming.
            pair=c.execute('''SELECT 1 FROM duels WHERE opponent IS NOT NULL AND created>? AND
                ((owner=? AND opponent=?) OR (owner=? AND opponent=?)) LIMIT 1''',(now-172800,d['owner'],tg,tg,d['owner'])).fetchone()
            winner=None if choice==d['choice'] else (tg if BEATS[choice]==d['choice'] else d['owner'])
            c.execute('UPDATE duels SET opponent=?,opponent_choice=?,winner=? WHERE token=?',(tg,choice,winner,token))
            if not pair:
                c.execute('UPDATE players SET xp=xp+5 WHERE tg IN (?,?)',(tg,d['owner']))
                if winner is not None:
                    c.execute('UPDATE players SET xp=xp+10,coins=coins+15,wins=wins+1 WHERE tg=?',(winner,))
            return dict(d),winner,not bool(pair)

    def has_supporter(self,tg):
        with self.tx() as c:
            return bool(c.execute('SELECT 1 FROM payments WHERE tg=? AND refunded=0',(tg,)).fetchone())

    def payment(self,tg,charge,amount):
        if amount!=STAR_PRICE: raise GameError('Неверная сумма платежа.')
        with self.tx() as c:
            return c.execute('INSERT OR IGNORE INTO payments(charge,tg,amount) VALUES(?,?,?)',(charge,tg,amount)).rowcount==1

    def refund(self,tg,charge):
        with self.tx() as c:
            c.execute('UPDATE payments SET refunded=1 WHERE charge=? AND tg=?',(charge,tg))

    def payment_info(self,charge):
        with self.tx() as c:
            p=c.execute('SELECT * FROM payments WHERE charge=?',(charge,)).fetchone()
            return dict(p) if p else None
