import json
import unittest
from verify import assess, evaluate


class VerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open("witness-78205.jsonl") as f:
            cls.records=[json.loads(l) for l in f]
        cls.r=next(r for r in cls.records if r['thermal_request'] and r['family']=='plc')

    def score(self,**changes):
        return assess(dict(self.r['restart'],**changes),self.r['clean'],True,self.r['context'][0])

    def test_verified(self):
        self.assertEqual(self.score()['verified'],1)

    def test_no_false_credit(self):
        for change in [dict(accepted=1),dict(challenges=0),dict(interlocks=False),
                       dict(final_dirty=True),dict(clean_s=0),dict(pre_level=14.26),
                       dict(down=601),dict(spoiled=1),dict(lifts=1),dict(discharge=0,delivery=0)]:
            self.assertEqual(self.score(**change)['verified'],0)

    def test_gap(self):
        for change in [dict(samples=2999),dict(delivery=float('nan')),dict(initial_dirty=False)]:
            with self.assertRaises(ValueError):
                self.score(**change)

    def test_no_recovery_on_broken_isolation(self):
        for r in self.records:
            if r['thermal_request']:
                self.assertFalse(r['broken']['interlocks'])
                self.assertGreater(r['broken']['accepted'],0)
                self.assertTrue(r['restart']['interlocks'])
                self.assertEqual(r['restart']['down'],r['context'][0])

    def test_alerts_and_witness(self):
        for seed in (78203,78204,78205):
            x=evaluate(seed)
            with open(f'{seed}.json') as f:
                source=json.load(f)['counts']
            self.assertEqual(x['shared']['normal_alerts'], source['normal']['combined'])
            self.assertEqual(x['shared']['false_interventions_any_policy'],0)
            for name,key in [('thermal','thermal'),('classifier','adaptive'),
                             ('duration','duration'),('fixed','fixed')]:
                for metric in ('requests','units_spoiled'):
                    n=sum(source[f][key+'_'+metric] for f in ('plc','crane'))
                    self.assertEqual(x['policies'][name]['actions' if metric=='requests' else 'spoiled'],n)
