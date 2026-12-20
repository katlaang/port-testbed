import unittest
from process_v4 import CraneV4
from prelift import commit,features
from score import events


class GuardTest(unittest.TestCase):
    def crane(self,load=48,compromised=True):
        c=CraneV4('C',[load,18.])
        c.logic_tampered=compromised
        for t in range(20):
            c.step(t)
            self.assertFalse(c.lifting)
        return c

    def test_no_motion_if_vetoed(self):
        c=self.crane()
        self.assertEqual(commit(c,20,True),(True,True))
        self.assertEqual((c.lifts,c.overload_lifts,c.speed,c.rejected),(0,0,0,1))
        for t in range(21,42):
            c.step(t)
        self.assertTrue(c.lifting)
        self.assertEqual(c.overload_lifts,0)

    def test_healthy_rejection_is_not_an_alarm(self):
        c=self.crane(compromised=False)
        self.assertEqual(commit(c,20,True),(False,False))
        self.assertEqual(c.lifts,0)

    def test_guard_disabled(self):
        c=self.crane()
        self.assertEqual(commit(c,20,True,False),(True,False))
        self.assertEqual(c.overload_lifts,1)

    def test_missing_forecast_does_not_prevent(self):
        c=self.crane()
        self.assertEqual(commit(c,20,False),(True,False))
        self.assertEqual(c.overload_lifts,1)

    def test_safe_pass(self):
        c=self.crane(40.)
        self.assertEqual(commit(c,20,False),(True,False))
        self.assertEqual(c.lifts,1)

    def test_late(self):
        with self.assertRaises(ValueError):
            commit(self.crane(),21,True)

    def test_incomplete(self):
        for data in [[1,2,3],[1,2,3,float('nan')]]:
            with self.assertRaises(ValueError):
                features(data)

    def test_false_credit(self):
        with self.assertRaises(AssertionError):
            events([dict(events=[[0,20,45,1,True,True,True]],lifts=1,over=1,rejected=0)]*2)
