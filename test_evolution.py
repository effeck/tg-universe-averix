import tempfile
import unittest
from pathlib import Path
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
from io import BytesIO
from store import Store, GameError
from evolution import EvolutionStore, ITEMS, PLANETS, today
from passport import passport
from datetime import date

class EvolutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'db.sqlite'
        self.s=EvolutionStore(self.path)
        self.s.register(1,'One'); self.s.register(2,'Two',1)
    def test_migration(self):
        path=Path(self.tmp.name)/'legacy.sqlite'; old=Store(path)
        old.register(7,'Legacy'); old.claim(7,'daily','2026-01-01'); old.toggle_privacy(7)
        old.payment(7,'charge',99); before=old.profile(7); token=old.new_duel(7,'rock')
        new=EvolutionStore(path)
        self.assertEqual(new.profile(7),before); self.assertTrue(new.has_supporter(7)); self.assertEqual(new.duel(token,8)['owner'],7)
        self.assertEqual(EvolutionStore(path).profile(7),before)
    def test_catalog(self):
        self.assertEqual(len(PLANETS),10); self.assertEqual(len(ITEMS),50)
        self.assertEqual(len({x['name'] for x in ITEMS.values()}),50)
    def test_locked(self):
        for planet in [-1,1,10]:
            with self.assertRaises(GameError): self.s.explore(1,planet)
        self.assertEqual(self.s.profile(1)['coins'],100)
    def test_exploration_and_referral(self):
        xp,coins,bonus,item=self.s.explore(2,0,'2026-01-01')
        self.assertEqual((xp,coins,bonus),(30,40,25)); self.assertEqual(self.s.profile(1)['coins'],150)
        self.assertEqual(self.s.profile(2)['coins'],165); self.assertEqual(self.s.inventory(2)[0]['item'],item)
        with self.assertRaises(GameError): self.s.explore(2,0,'2026-01-01')
        self.assertEqual(self.s.explore(2,0,'2026-01-02')[2],0)
        self.assertEqual(self.s.profile(1)['coins'],150)
    def test_old_daily_limit(self):
        self.s.claim(1,'explored',today())
        with self.assertRaises(GameError): self.s.explore(1,0)
    def test_concurrent_explore(self):
        def go(_):
            try: self.s.explore(1,0); return True
            except GameError: return False
        with ThreadPoolExecutor(max_workers=8) as ex: self.assertEqual(sum(ex.map(go,range(12))),1)
        self.assertEqual(self.s.profile(1)['coins'],140)
    def test_equip(self):
        item=self.s.explore(1,0)[3]
        with self.assertRaises(GameError): self.s.equip(2,item)
        self.assertTrue(self.s.equip(1,item)); self.assertEqual(self.s.inventory(1)[0]['equipped'],1)
        self.assertFalse(self.s.equip(1,item)); self.assertEqual(self.s.inventory(1)[0]['equipped'],0)
    def test_quest(self):
        with self.assertRaises(GameError): self.s.claim_quest(1)
        self.s.claim(1,'daily'); self.s.explore(1,0); self.s.claim_quest(1)
        self.assertEqual(self.s.quests(1),(True,True,True)); self.assertEqual(self.s.profile(1)['xp'],75)
        with self.assertRaises(GameError): self.s.claim_quest(1)
    def test_promos(self):
        self.s.create_promo('TEST',100,1,today()); self.assertEqual(self.s.redeem(1,'test'),100)
        with self.assertRaises(GameError): self.s.redeem(1,'TEST')
        with self.assertRaises(GameError): self.s.redeem(2,'TEST')
        with self.assertRaises(GameError): self.s.create_promo('TEST',100,2,today())
        with self.assertRaises(GameError): self.s.create_promo('PAST',100,2,(date.fromisoformat(today())-timedelta(days=1)).isoformat())
        self.assertEqual(self.s.stats()['redemptions'],1)
    def test_promo_concurrency(self):
        self.s.create_promo('ONE',100,1,today())
        def go(tg):
            try: self.s.redeem(tg,'ONE'); return True
            except GameError: return False
        with ThreadPoolExecutor(max_workers=2) as ex: self.assertEqual(sum(ex.map(go,[1,2])),1)
    def test_passport(self):
        data=passport(self.s.profile(1),[])
        with Image.open(BytesIO(data)) as im: self.assertEqual(im.size,(960,540)); im.verify()

if __name__=='__main__': unittest.main()
