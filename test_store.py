import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from store import Store, GameError

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s=Store(Path(self.tmp.name)/'test.sqlite')
        self.s.register(1,'One')
        self.s.register(2,'Two',1)

    def test_registration_and_referral(self):
        self.s.register(2,'New name',2)
        self.assertEqual(self.s.profile(2)['referred_by'],1)
        self.s.claim(2,'explored','2026-12-07')
        self.assertEqual(self.s.profile(1)['coins'],150)
        self.assertEqual(self.s.profile(2)['coins'],165)
        self.s.claim(2,'explored','2026-12-08')
        self.assertEqual(self.s.profile(1)['coins'],150)
        self.assertEqual(self.s.profile(2)['coins'],205)

    def test_no_self_referral(self):
        self.assertIsNone(self.s.register(3,'Three',3)['referred_by'])

    def test_daily_once_even_concurrently(self):
        def claim(_):
            try: self.s.claim(1,'daily','2026-12-07'); return True
            except GameError: return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(claim,range(12))),1)
        self.assertEqual(self.s.profile(1)['coins'],150)
        self.assertEqual(self.s.profile(1)['xp'],20)

    def test_duel(self):
        token=self.s.new_duel(1,'rock',1000)
        with self.assertRaises(GameError): self.s.finish_duel(token,1,'paper',1001)
        _,winner,reward=self.s.finish_duel(token,2,'paper',1001)
        self.assertEqual(winner,2)
        self.assertTrue(reward)
        self.assertEqual(self.s.profile(2)['xp'],15)
        self.assertEqual(self.s.profile(1)['xp'],5)
        with self.assertRaises(GameError): self.s.finish_duel(token,2,'paper',1002)
        other=self.s.new_duel(2,'rock',1002)
        self.assertFalse(self.s.finish_duel(other,1,'paper',1003)[2])
        self.assertEqual(self.s.profile(1)['xp'],5)

    def test_expired_duel(self):
        t=self.s.new_duel(1,'rock',1000)
        with self.assertRaises(GameError): self.s.duel(t,2,87400)
        with self.assertRaises(GameError): self.s.finish_duel(t,2,'paper',87400)

    def test_concurrent_duel_acceptance(self):
        self.s.register(3,'Three')
        token=self.s.new_duel(1,'rock',1000)
        def accept(tg):
            try: self.s.finish_duel(token,tg,'paper',1001); return True
            except GameError: return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(accept,[2,3])),1)

    def test_privacy(self):
        self.assertEqual(self.s.leaderboard(),[])
        self.assertFalse(self.s.toggle_privacy(1))
        self.assertEqual(self.s.leaderboard()[0]['name'],'One')
        self.assertTrue(self.s.toggle_privacy(1))
        self.assertEqual(self.s.leaderboard(),[])

    def test_cosmetic(self):
        with self.assertRaises(GameError): self.s.buy_badge(1)
        for i in range(3): self.s.claim(1,'daily',f'2026-12-0{i+1}')
        self.s.buy_badge(1)
        self.assertEqual(self.s.profile(1)['coins'],0)
        with self.assertRaises(GameError): self.s.buy_badge(1)

    def test_payment_and_refund(self):
        self.assertFalse(self.s.has_supporter(1))
        self.assertTrue(self.s.payment(1,'charge-1',99))
        self.assertFalse(self.s.payment(1,'charge-1',99))
        self.assertTrue(self.s.has_supporter(1))
        self.s.refund(1,'charge-1')
        self.assertFalse(self.s.has_supporter(1))
        self.assertFalse(self.s.payment(1,'charge-1',99))
        self.assertFalse(self.s.has_supporter(1))
        with self.assertRaises(GameError): self.s.payment(1,'bad',1)

if __name__=='__main__': unittest.main()
