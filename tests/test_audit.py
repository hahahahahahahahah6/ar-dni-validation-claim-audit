import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ar_dni_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Argentina DNI', 'Argentine DNI', 'Argentinian DNI', 'Documento Nacional de Identidad', 'Argentinian national identity number'):
            self.assertEqual(claims('We validate ' + subject + '.'), (True, False))
            self.assertEqual(claims(subject + ' verification works.'), (True, False))
            self.assertEqual(claims('We do not check ' + subject + '.'), (False, True))
        self.assertEqual(claims('No Argentinian national identity number checking; verify Argentine DNI.'), (True, True))
        self.assertEqual(claims(prose('```python\nvalidate Argentinian national identity number\n```\n~~~\ncheck Argentina DNI\n~~~')), (False, False))
        self.assertEqual(claims('We validate DNI.'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.ar.dni\nstdnum.ar.dni.validate(x)',
                       'import stdnum.ar.dni as p\np.is_valid(x)',
                       'from stdnum.ar import dni as p\np.is_valid(x)',
                       'from stdnum.ar.dni import validate as check\ncheck(x)',
                       'from custom import is_valid_dni\nis_valid_dni(x)',
                       'obj.check_dni(x)', 'verify_dni(x)',
                       'validate_ar_dni(x)', 'validate_argentine_dni(x)',
                       'validate_documento_nacional_de_identidad(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.ar.dni import validate\nvalidate = other\nvalidate(x)',
                       'from stdnum.ar import dni\ndni: object = other\ndni.validate(x)',
                       'from stdnum.ar.dni import validate as validate_dni\nvalidate_dni = other\nvalidate_dni(x)',
                       'def validate(x): pass\nvalidate(x)',
                       'import stdnum.es.dni\nstdnum.es.dni.validate(x)',
                       'from stdnum.es.dni import validate as validate_dni\nvalidate_dni(x)',
                       'import stdnum.de.dni\nstdnum.de.dni.validate(x)',
                       'from stdnum.de.dni import validate_dni\nvalidate_dni(x)',
                       'import stdnum.de.dni as p\np.check_dni(x)',
                       'from stdnum.ar import uid as validate_dni\nvalidate_dni(x)',
                       'from stdnum.ar import dni as p\np = other\np.check_dni(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Argentine DNI.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.ar.dni import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'ar_dni_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-ar-dni-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Argentinian national identity number.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.ar.dni import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-ar-dni-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'ar_dni_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'ar_dni_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_dni(self):
        from stdnum.ar import dni
        from stdnum.exceptions import InvalidFormat, InvalidLength
        for name in ('validate', 'is_valid', 'compact', 'clean', 'format'):
            self.assertTrue(callable(getattr(dni, name)))
        for name in ('calc_check_digit', 'info', 'split', 'mask', 'checksum', 'get_type'):
            self.assertFalse(hasattr(dni, name))
        for value, expected in (('12345678', '12345678'), ('1234567', '1234567'),
                                ('20.123.456', '20123456'), ('12.345.678', '12345678'),
                                ('1 2 3 4 5 6 7 8', '12345678'), (' 12345678 ', '12345678'),
                                ('１２３４５６７８', '12345678'), ('00000000', '00000000'),
                                ('0000000', '0000000'), ('99999999', '99999999'),
                                ('01234567', '01234567')):
            self.assertEqual(dni.validate(value), expected)
            self.assertTrue(dni.is_valid(value))
        for value, expected in (('12345678', '12.345.678'), ('1234567', '1.234.567'),
                                ('123', '..123'), ('abcdefgh', 'ab.cde.fgh'), ('', '..')):
            self.assertEqual(dni.format(value), expected)
        for exc, values in ((InvalidFormat, ('', 'abc', '12345678Z', '12345A', '12-345-678', '12/345/678', 'M1234567')),
                            (InvalidLength, ('123456', '12345', '123456789'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        dni.validate(value)
                    self.assertFalse(dni.is_valid(value))


if __name__ == '__main__':
    unittest.main()
