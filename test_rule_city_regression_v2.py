"""Run from repository root: python test_rule_city_regression_v2.py -v"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(os.environ.get('RULE_CITY_ROOT', '.')).resolve() / 'rule-city/scripts'

class Regression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name)
        cls.city = cls.root / 'city.json'
        cls.run_script('plan_city.py', '--out', cls.city, '--seed', '7')
        cls.original = cls.city.read_bytes()

    @classmethod
    def run_script(cls, name, *args, codes=(0,)):
        result = subprocess.run([sys.executable, str(SCRIPTS/name), *map(str,args)], cwd=cls.root, capture_output=True, text=True, encoding='utf8', env={**os.environ,'PYTHONIOENCODING':'utf8'})
        if result.returncode not in codes:
            raise AssertionError((result.returncode,result.stdout,result.stderr))
        return result

    def setUp(self):
        self.city.write_bytes(self.original)
        (self.root/'report.json').unlink(missing_ok=True)

    def report(self, *args):
        result = self.run_script('gate.py', self.city, *args, codes=(0,1))
        return result, json.loads((self.root/'report.json').read_text('utf8'))

    def view(self, *args):
        self.run_script('view.py', self.city, *args)
        html = self.city.with_suffix('.html').read_text('utf8')
        # Locate embedded JSON using its known leading field, not the huge mesh payload.
        start = html.index("const D = ") + len("const D = ")
        return json.JSONDecoder().raw_decode(html[start:])[0]

    def test_partial_success(self):
        # A disabled wall is explicitly accepted by the wall gate.
        city = json.loads(self.original)
        city['wall'] = None
        self.city.write_text(json.dumps(city), encoding='utf8')
        result, report = self.report('--only','성벽')
        self.assertEqual(result.returncode,0)
        self.assertEqual(report['found'],[])
        self.assertFalse(report['passed'])
        self.assertFalse(report['complete'])
        self.assertEqual(report['checked_gates'],['성벽'])
        data = self.view()
        self.assertTrue(data["checked"])
        self.assertFalse(data["passed"])
        self.assertFalse(data["complete"])

    def test_same_seed_changed_city(self):
        self.report()
        self.assertTrue(self.view()['checked'])
        city = json.loads(self.original)
        city['wall'] = None if city['wall'] else city['wall']
        city['props'] = city['props'][:-1]
        self.city.write_text(json.dumps(city),encoding='utf8')
        self.assertFalse(self.view()['checked'])
        self.assertFalse(self.view()['passed'])
        self.assertEqual(self.view()['pins'],[])

    def test_full_report(self):
        result, report = self.report()
        self.assertTrue(report['complete'])
        self.assertEqual(len(report['checked_gates']),10)
        self.assertEqual(report['city_sha256'],hashlib.sha256(self.original).hexdigest())
        self.assertEqual(report["rules_sha256"], hashlib.sha256((SCRIPTS/"rules.json").read_bytes()).hexdigest())
        self.assertEqual(report['passed'],not report['found'])
        self.assertEqual(result.returncode,int(bool(report['found'])))
        self.assertEqual(self.view()['passed'],report['passed'])

    def test_same_seed_regenerated_from_rules(self):
        self.report()
        rules = json.loads((SCRIPTS/"rules.json").read_text("utf8"))
        rules["living"]["wild_trees"] = 0
        custom = self.root/"custom.json"
        custom.write_text(json.dumps(rules), encoding="utf8")
        self.run_script("plan_city.py", "--out", self.city, "--seed", "7", "--rules", custom)
        self.assertEqual(json.loads(self.city.read_bytes())["seed"], 7)
        self.assertNotEqual(self.city.read_bytes(), self.original)
        data = self.view()
        self.assertFalse(data["checked"])
        self.assertFalse(data["passed"])
        self.assertEqual(data["pins"], [])

    def test_changed_rules_only(self):
        self.report()
        custom = self.root/"custom.json"
        rules = json.loads((SCRIPTS/"rules.json").read_text("utf8"))
        rules["gate"]["float_max"] = 0.001
        custom.write_text(json.dumps(rules), encoding="utf8")
        self.assertFalse(self.view("--rules", custom)["checked"])
        _, report = self.report("--rules", custom)
        self.assertFalse(self.view()["checked"])
        self.assertTrue(self.view("--rules", custom)["checked"])

    def test_full_failure_and_partial_failure(self):
        city = json.loads(self.original)
        roof = next(p for p in city["houses"][0]["parts"] if p["slot"] == "roof")
        roof["z0"] += 1
        roof["z1"] += 1
        self.city.write_text(json.dumps(city), encoding="utf8")
        for args, complete in [((), True), (("--only", "부품"), False)]:
            result, report = self.report(*args)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(report["passed"])
            self.assertEqual(report["complete"], complete)
            self.assertTrue(any(f["gate"] == "부품" for f in report["found"]))
            data = self.view()
            self.assertFalse(data["passed"])
            self.assertEqual(data["complete"], complete)
            self.assertGreater(len(data["pins"]), 0)
            self.assertEqual(data["failures"], len(report["found"]))

    def test_explicit_all_reordered(self):
        names = "물,성벽,살림,반복,바둑판,문앞,길,겹침,부품,접지"
        result, report = self.report("--only", names)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(report["complete"])
        self.assertTrue(report["passed"])

    def test_corrupt_report(self):
        (self.root/"report.json").write_text("{", encoding="utf8")
        self.assertFalse(self.view()["checked"])

    def test_legacy_report(self):
        (self.root/'report.json').write_text(json.dumps({'seed':7,'passed':True,'found':[]}),encoding='utf8')
        self.assertFalse(self.view()['checked'])

    def test_no_report(self):
        self.assertFalse(self.view()['checked'])

    def test_invalid_only(self):
        for names in ('성벽,성벽','unknown',''):
            result = self.run_script('gate.py',self.city,'--only',names,codes=(2,))
            self.assertFalse((self.root/'report.json').exists())

if __name__ == '__main__':
    unittest.main()
