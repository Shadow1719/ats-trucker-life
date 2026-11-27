import copy
import json
from pathlib import Path
import random
import tempfile
import unittest

from companion import used_truck_mod as mod
from companion import used_truck_skins as skins
from companion.test_used_truck_mod import fixture


class CabinSkinsTests(unittest.TestCase):
    def test_fleet_art_is_distinct_and_names_reach_paint_units(self):
        registry = skins.read_registry(mod.ASSETS)
        variants = [(e, s, v) for e in registry.values() for s, v in e['variants'].items()]
        self.assertEqual(len(variants), 116)
        self.assertEqual(len({v['sha256'] for _, _, v in variants}), 116)
        self.assertEqual(len({v['design']['design_id'] for _, _, v in variants}), 116)
        fleet = [(e, s, v) for e, s, v in variants if s != 'rust']
        self.assertEqual(len({v['name'] for _, _, v in fleet}), 87)
        self.assertEqual(len({v['design']['layout'] for _, _, v in fleet}), 12)
        self.assertEqual(len({v['design']['emblem'] for _, _, v in fleet}), 10)
        self.assertEqual(len({v['design']['wear'] for _, _, v in variants}), 6)
        recipes = [(v['design']['layout'], v['design']['palette'], v['design']['emblem'], v['design']['wear']) for _, _, v in fleet]
        self.assertEqual(len(set(recipes)), 87)
        for entry, style, variant in variants:
            self.assertIn('name: "TL SH - '+variant['name']+'"', mod.paint_definition(entry['model'], style, entry))
        self.assertTrue(all(v['design']['emblem'] == -1 for _, s, v in variants if s == 'rust'))

    def test_registry_has_explicit_result_for_all_cabins(self):
        registry = skins.read_registry(mod.ASSETS)
        self.assertEqual(len(registry), 61)
        self.assertEqual(len({k[0] for k in registry}), 19)
        for (truck, cabin), entry in registry.items():
            if entry['status'] == 'ok':
                self.assertEqual(set(entry['variants']), set(skins.STYLES))
                for style in skins.STYLES:
                    text = mod.paint_definition(truck, style, entry)
                    self.assertIn('suitable_for[]: "'+cabin+'"', text)
                    self.assertIn('/cabins/'+entry['key']+'/'+style+'.tobj', text)
                    self.assertIn('base_color_locked: false', text)
                    self.assertLessEqual(len(skins.token(entry, style)), 12)
            else:
                self.assertTrue(entry['reason'])

    def test_supported_cabins_do_not_share_asset_paths(self):
        registry = skins.read_registry(mod.ASSETS)
        paths = [v['file'] for e in registry.values() for v in e['variants'].values()]
        self.assertEqual(len(paths), len(set(paths)))

    def test_unknown_and_plain_cabins_stay_clean(self):
        registry = {('test.truck', 'a.test.cabin'): {'status': 'plain only'}}
        self.assertEqual(skins.schedule([dict(truck='test.truck', unit='a.test.cabin')], 12, 0, registry, random.Random(1)), {})
        self.assertEqual(skins.schedule([dict(truck='test.truck', unit='unknown.test.cabin')], 12, 0, registry, random.Random(1)), {})

    def test_pristine_setting_and_mix_per_cabin(self):
        cabins = [dict(truck='t', unit='a'), dict(truck='t', unit='b')]
        registry = {('t', c['unit']): {'status':'ok'} for c in cabins}
        schedule = skins.schedule(cabins, 20, 40, registry, random.Random(8))
        for offset in (0, 1):
            bag = [schedule[i] for i in range(offset, 20, 2)]
            self.assertEqual(bag.count('clean'), 4)
            self.assertTrue(set(skins.STYLES) <= set(bag))
        self.assertTrue(all(v == 'clean' for v in skins.schedule(cabins, 20, 100, registry, random.Random(8)).values()))
        self.assertNotIn('clean', skins.schedule(cabins, 20, 0, registry, random.Random(8)).values())

    def test_no_implicit_vnl_fallback(self):
        with self.assertRaises(ValueError):
            mod.paint_definition('test.truck', 'ghost')

    def test_missing_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                skins.read_registry(Path(tmp))

    def test_old_vnl_paint_units_remain_resolvable(self):
        registry = skins.read_registry(mod.ASSETS)
        pools = {('volvo.vnl2018', 'cabin'): [dict(unit='s860.volvo.vnl2018.cabin')]}
        files = {}
        skins.bundle(files, pools, mod.ASSETS, registry, mod.tobj, mod.TEXTURES, mod.paint_definition)
        for style in skins.STYLES:
            path = f'def/vehicle/truck/volvo.vnl2018/paint_job/tluf_{style}.sii'
            self.assertIn(f'tluf_{style}.volvo.vnl2018.paint_job', files[path])
            self.assertIn(f'/{mod.TEXTURES}/{style}.tobj', files[path])
            label = {'ghost': 'Prairie Ghost', 'orange': 'Cinder Ridge', 'blue': 'Lakeward', 'rust': 'Unbranded oxide'}[style]
            self.assertIn('name: "TL SH - '+label+'"', files[path])
            self.assertEqual(files[f'{mod.TEXTURES}/{style}.dds'], (mod.ASSETS/(style+'.dds')).read_bytes())

    def test_bad_hash_and_path_rejected(self):
        data = json.loads((mod.ASSETS/'cabins.json').read_text())
        entry = next(e for e in data['entries'] if e['status'] == 'ok')
        for change in ('hash', 'path'):
            bad = copy.deepcopy(entry)
            if change == 'hash':
                bad['variants']['ghost']['sha256'] = '0'*64
            else:
                bad['variants']['ghost']['file'] = '../ghost.dds'
            with tempfile.TemporaryDirectory() as tmp:
                assets = Path(tmp)
                (assets/'cabins.json').write_text(json.dumps(dict(schema=1, entries=[bad])))
                if change == 'hash':
                    for variant in bad['variants'].values():
                        dest = assets/variant['file']; dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes((mod.ASSETS/variant['file']).read_bytes())
                with self.assertRaises(ValueError):
                    skins.read_registry(assets)

    def test_dds_truncation_rejected(self):
        registry = skins.read_registry(mod.ASSETS)
        entry = next(e for e in registry.values() if e['status'] == 'ok')
        raw = (mod.ASSETS/entry['variants']['ghost']['file']).read_bytes()
        with self.assertRaises(ValueError):
            skins.validate_dds(raw[:-16])

    def test_generated_paint_fits_offer_cabin(self):
        data = fixture()
        # Give a synthetic complete truck one real supported cabin mapping;
        # hardware constraints still come from the isolated synthetic fixture.
        registry = skins.read_registry(mod.ASSETS)
        entry = next(e for e in registry.values() if e['status'] == 'ok')
        truck = entry['model']
        for part in data['parts'].values():
            if part['truck'] == 'test.truck': part['truck'] = truck
            if part['category'] == 'cabin': part['unit'] = entry['cabin']
        data['dealer_templates'][0]['truck'] = truck
        data['summary']['trucks'] = [truck]
        files, report = mod.build(data, {'per_model': 12, 'pristine_pct': 0})
        self.assertTrue(all(o['style'] in skins.STYLES for o in report['offers']))
        for offer in report['offers']:
            self.assertIn(offer['cabin'], files['def/vehicle/truck/'+truck+'/paint_job/'+skins.token(entry, offer['style'])+'.sii'])
        for name, text in files.items():
            if '/paint_job/accessory/' in name:
                self.assertIn('/clear.tobj', text)


if __name__ == '__main__':
    unittest.main()
