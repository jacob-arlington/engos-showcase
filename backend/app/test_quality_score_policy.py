"""Quality scores require an explicit policy and complete, recent observations."""
from datetime import datetime, timedelta, timezone
import unittest

from pydantic import ValidationError
from app.quality_score_policy import QualityScorePolicy, calculate_quality_score


class QualityScorePolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 10, 27, 8, tzinfo=timezone.utc)
        self.definition = {'inputs':[
            {'source':'quality_trend','weight':60,'baseline':50,'target':100,'max_age_hours':24},
            {'source':'test_coverage','weight':40,'baseline':0,'target':100,'max_age_hours':48}],
            'low_max':30,'high_min':80}
        self.evidence = {'quality_trend':{'value':90,'complete':True,'observed_at':self.now},
                         'test_coverage':{'value':50,'complete':True,'observed_at':self.now}}

    def test_explicit_weighted_percentage_targets(self):
        result=calculate_quality_score(QualityScorePolicy.model_validate(self.definition),self.evidence,self.now)
        self.assertEqual(68, result['score'])
        self.assertEqual('medium', result['band'])
        self.assertEqual([80,50], [row['normalized'] for row in result['inputs']])
        self.assertEqual([],result['missing'])

    def test_missing_incomplete_stale_or_future_data_is_not_scored(self):
        policy=QualityScorePolicy.model_validate(self.definition)
        for observation in (None, {'value':5,'complete':False,'observed_at':self.now},
            {'value':5,'complete':True,'observed_at':self.now-timedelta(hours=49)},
            {'value':5,'complete':True,'observed_at':self.now+timedelta(minutes=6)},
            {'value':5,'complete':True,'observed_at':self.now.replace(tzinfo=None)},
            {'value':True,'complete':True,'observed_at':self.now},
            {'value':101,'complete':True,'observed_at':self.now}):
            with self.subTest(observation=observation):
                result=calculate_quality_score(policy,{**self.evidence,'test_coverage':observation},self.now)
                self.assertIsNone(result['score']);self.assertIsNone(result['band']);self.assertEqual(['test_coverage'],result['missing'])

    def test_explicit_formula_clamps_beyond_targets(self):
        policy=QualityScorePolicy.model_validate(self.definition)
        values={'quality_trend':{'value':100,'complete':True,'observed_at':self.now},
                'test_coverage':{'value':100,'complete':True,'observed_at':self.now}}
        result=calculate_quality_score(policy,values,self.now)
        self.assertEqual((100,'high'),(result['score'],result['band']))
        values['quality_trend']['value']=0;values['test_coverage']['value']=0
        result=calculate_quality_score(policy,values,self.now)
        self.assertEqual((0,'low'),(result['score'],result['band']))

    def test_rejects_unsupported_sources_weights_thresholds_and_bad_baselines(self):
        import copy
        variants=[]
        for mutator in (lambda x:x['inputs'].pop(), lambda x:x['inputs'][0].update(source='unapproved'),
            lambda x:x['inputs'][1].update(source='quality_trend'),lambda x:x['inputs'][0].update(weight=59),
            lambda x:x['inputs'][0].update(weight=True),lambda x:x['inputs'][0].update(baseline=100),
            lambda x:x['inputs'][0].update(baseline=float('nan')),lambda x:x['inputs'][0].update(target=10**1000),
            lambda x:x['inputs'][1].update(target=101),lambda x:x.update(high_min=31),
            lambda x:x['inputs'][0].update(max_age_hours=0)):
            value=copy.deepcopy(self.definition);mutator(value);variants.append(value)
        for value in variants:
            with self.subTest(value=value),self.assertRaises(ValidationError):QualityScorePolicy.model_validate(value)

    def test_requires_aware_evaluation_time(self):
        with self.assertRaises(ValueError):
            calculate_quality_score(QualityScorePolicy.model_validate(self.definition),self.evidence,self.now.replace(tzinfo=None))


if __name__=='__main__':unittest.main()
