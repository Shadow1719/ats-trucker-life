import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from companion import used_truck_mod as mod
from companion import used_truck_catalog as cat

def fixture():
    parts = {}
    def add(truck, category, token, **extra):
        path = '/def/vehicle/'+('truck/'+truck+'/' if truck else '')+category+'/'+token+'.sii'
        value = dict(path=path, unit=token+'.test.'+category.split('/')[-1], truck=truck,
                     category=category, includes_complete=True, **{'class': 'accessory_addon_data'})
        value.update(extra)
        parts[path] = value
        return value
    truck = 'test.truck'
    for category in mod.CORE:
        if category == 'chassis':
            add(truck, category, 'long', kerb_weight=['1', '1', '1'], powered_axle=['false', 'true', 'true'])
        else:
            add(truck, category, 'a')
    add(truck, 'engine', 'b')
    add(truck, 'accessory/mirror', 'black')
    add(truck, 'accessory/mirror', 'chrome')
    for side in ('f', 'r'):
        add(None, side+'_disc', 'standard')
        add(None, side+'_tire', 'road', suitable_for=['standard.test.'+side+'_disc'])
        add(None, side+'_hub', 'hub')
        add(None, side+'_nuts', 'nuts')
    return dict(parts=parts, dealer_templates=[{'truck': truck, 'brand': 'test'}],
                summary={'trucks': [truck]}, game_version='1.60.1.8')

class UsedFleetTests(unittest.TestCase):
    def test_reject_invalid_settings(self):
        for cfg in ({'per_model': True}, {'seed': -1}, {'offers_min': 20, 'offers_max': 10}, {'skins': 1}):
            with self.subTest(cfg=cfg), self.assertRaises(ValueError):
                mod.settings(cfg)

    def test_conflicts_are_checked_in_both_directions(self):
        first = dict(path='/a', unit='a.truck.cabin', conflict_with=['b.*'])
        other = dict(path='/b', unit='b.truck.chassis')
        self.assertFalse(mod.compatible(first, [other]))
        self.assertFalse(mod.compatible(other, [first]))

    def test_suitable_alternatives_with_required_groups(self):
        part = dict(path='/a', unit='a.toy', suitable_for=['a.truck.cabin', 'b.truck.cabin', '*.truck.interior'])
        cabin = dict(path='/b', unit='b.truck.cabin')
        interior = dict(path='/i', unit='fleet.truck.interior')
        self.assertFalse(mod.compatible(part, [cabin]))
        self.assertTrue(mod.compatible(part, [cabin, interior]))

    def test_default_does_not_load_unneeded_protected_alternative(self):
        cabin = dict(path='/cab', unit='cab.truck.cabin', category='cabin',
                     defaults=['/def/vehicle/truck/test.truck/interior/protected.sii'])
        interior = dict(path='/int', unit='i.truck.interior', category='interior', suitable_for=['cab.truck.cabin'])
        resolved = mod.settle({'cabin': cabin, 'interior': interior}, {})
        self.assertEqual(resolved['interior']['path'], '/int')

    def test_required_type_missing_is_rejected(self):
        part = dict(path='/a', unit='a.truck.hanger', require=['mudflaps'])
        self.assertIn('required:mudflaps', mod.issues([part]))

    def test_build_reproducible_and_constraints_hold(self):
        data = fixture()
        files, report = mod.build(data, {'skins': False, 'per_model': 4})
        again, repeat = mod.build(data, {'skins': False, 'per_model': 4})
        self.assertEqual(files, again)
        self.assertEqual(report, repeat)
        self.assertEqual(report['counts']['offers'], 4)
        for offer in report['offers']:
            selected = [data['parts'][p] for p in offer['parts'].values()]
            self.assertEqual(mod.issues(selected), [])
            self.assertTrue(set(mod.CORE) <= set(offer['parts']))
            self.assertEqual(offer['axles'], 3)
        self.assertGreater(len({tuple(o['color_linear']) for o in report['offers']}), 1)
        _, shuffled = mod.build(data, {'skins': False, 'per_model': 4, 'seed': 99})
        self.assertNotEqual(report['offers'], shuffled['offers'])

    def test_partial_model_namespace_cannot_become_a_truck(self):
        data = fixture()
        data['dealer_templates'].append({'truck': 'phantom.mod', 'brand': 'test'})
        _, report = mod.build(data, {'skins': False, 'per_model': 4})
        self.assertEqual({o['truck'] for o in report['offers']}, {'test.truck'})

    def test_wheel_offsets_follow_each_axle_and_match_tires(self):
        data = fixture()
        files, _ = mod.build(data, {'skins': False, 'per_model': 4})
        text = next(v for k, v in files.items() if '/truck_dealer/' in k)
        rows = [(cat.scalar(body, 'data_path'), cat.scalar(body, 'offset'))
                for cls, _, body in cat.units(text) if cls == 'vehicle_wheel_accessory']
        self.assertEqual([offset for path, offset in rows if '/r_tire/' in path], ['0', '2'])
        self.assertEqual([offset for path, offset in rows if '/f_tire/' in path], ['0'])

    def test_native_market_patches_preserve_other_fields(self):
        path = Path(__file__).parent/'fixtures'/'used_vehicle_config.sii'
        original = path.read_text(encoding='utf-8')
        text, changes = mod.market_definition(original+'\n// future field\nfuture_key: 17\n', mod.settings())
        self.assertIn('future_key: 17', text)
        self.assertEqual(cat.scalar(text, 'truck_count_min'), '8')
        self.assertEqual(cat.scalar(text, 'truck_count_max'), '16')
        self.assertEqual(cat.scalar(text, 'truck_price_factor_wear'), '1.0')
        self.assertEqual(cat.scalar(text, 'truck_generation_game_time_min'), '2880')
        self.assertEqual(changes['truck_engine_wear_min'], 0)
        self.assertGreater(changes['truck_engine_wear_unfixable_max'], .04)
        with self.assertRaises(ValueError):
            mod.market_definition('SiiNunit\n{\n}\n', mod.settings())

    def test_write_and_remove_refuse_running_game(self):
        with tempfile.TemporaryDirectory() as tmp, patch('companion.updater.ats_running', return_value=True):
            path = Path(tmp)/mod.OUT_NAME
            path.write_bytes(b'old')
            with self.assertRaises(RuntimeError):
                mod.write({}, {}, path)
            with self.assertRaises(RuntimeError):
                mod.remove(Path(tmp))
            self.assertEqual(path.read_bytes(), b'old')

    def test_archive_references_and_unique_units(self):
        files, report = mod.build(fixture(), {'skins': False, 'per_model': 4})
        with tempfile.TemporaryDirectory() as tmp, patch('companion.updater.ats_running', return_value=False):
            path = mod.write(files, report, Path(tmp)/mod.OUT_NAME)
            with zipfile.ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(json.loads(archive.read('trucker_life_used_fleet_report.json'))['counts']['offers'], 4)
                for name in archive.namelist():
                    if name.endswith('.sii'):
                        text = archive.read(name).decode()
                        self.assertEqual(text.count('{'), text.count('}'))
                        for _cls, unit, _body in cat.units(text):
                            self.assertTrue(all(len(token) <= 12 for token in unit.split('.')), unit)

    def test_protected_definitions_are_skipped_without_decoding(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'protected.scs'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('def/vehicle/truck/test.truck/engine/secret.sii', b'ScsC\x00protected')
            with patch.object(cat, 'sources', return_value=([('mod', path)], [], '1.60')):
                data = cat.extract()
            self.assertEqual(data['parts'], {})
            self.assertEqual(len(data['skipped']), 1)

    def test_workshop_uses_matching_version_instead_of_generic_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'versions.sii').write_text('SiiNunit\n{\npackage_version_info : .generic {\npackage_name: "old"\n}\npackage_version_info : .current {\npackage_name: "now"\ncompatible_versions[]: "1.60.*"\n}\n}', encoding='utf-8')
            (root/'old.zip').touch()
            (root/'now.zip').touch()
            self.assertEqual(cat.workshop_packages(root, '1.60.1.8'), [root/'now.zip'])

if __name__ == '__main__':
    unittest.main()
