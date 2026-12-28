import unittest
from tungtungtungbrowser.resources import summarize

class ResourceTests(unittest.TestCase):
    def rows(self):
        return [dict(monotonic=t,cpu={'usage_usec':cpu},memory_current=mem,memory_peak=500,
                     memory_stat={'anon':mem//2},host_available_bytes=1000-mem,memory_events={'oom_kill':0})
                for t,cpu,mem in [(10,1000000,100),(12,4000000,300),(15,11000000,200)]]
    def test_cpu_is_time_weighted_and_peak_is_distinct(self):
        result=summarize(self.rows())
        self.assertEqual(result['average_cpu_cores'],2)
        self.assertEqual(result['peak_sampled_memory_bytes'],300)
        self.assertEqual(result['lifetime_peak_memory_bytes'],500)
        self.assertEqual(result['minimum_host_available_bytes'],700)
        self.assertEqual(result['maximum_sample_gap_seconds'],3)
    def test_reset_counter_and_single_sample_rejected(self):
        rows=self.rows();rows[-1]['cpu']['usage_usec']=0
        with self.assertRaises(ValueError):summarize(rows)
        with self.assertRaises(ValueError):summarize(rows[:1])
