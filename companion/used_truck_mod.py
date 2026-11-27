""": build a varied dealer-template pool from readable installed parts.

Randomization happens at generation time. ATS chooses offers from dealer pools;
it may replace template mileage/wear during used-market generation. No live
inventory, profile, memory, mod order or protected assets are modified here.
"""
from __future__ import annotations
from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
from collections import Counter, defaultdict
import colorsys
import fnmatch
import hashlib
import json
from pathlib import Path
import random
import re
import struct
import tempfile
import zipfile

from .economy_mod import ATS, MODS, Source, set_key
from .mod_sources import close_source, replace_file
from . import used_truck_catalog as catalog
from . import used_truck_skins as skins

OUT_NAME = 'zz_trucker_life_used_fleet.scs'
GENERATOR = 3
ASSETS = res.find('assets', 'used_fleet')
TEXTURES = 'vehicle/truck/upgrade/paintjob/tl_sh024'
DEFAULTS = {'per_model': 12, 'seed': 241015, 'colors': True, 'accessories': True,
            'cabin_items': True, 'skins': True, 'pristine_pct': 35, 'offers_min': 8, 'offers_max': 16}
CORE = ('data.sii', 'cabin', 'chassis', 'interior', 'engine', 'transmission', 'head_light')
WEAR_STYLES = ('ghost', 'orange', 'blue', 'rust')
# Simulation priors for a finite seed pool, not measured national market shares.
# Fleet tractors have more configurations; very recent/electric trucks are sparse.
MODEL_WEIGHTS = {'freightliner.cascadia2019': 3.0, 'freightliner.cascadia2024': .5,
    'volvo.vnl2018': 3.0, 'volvo.vnl2025': .35, 'volvo.vnr_e': .1,
    'intnational.lt': 2.0, 'kenworth.t680_2022': 2.0, 'peterbilt.579': 2.0,
    'peterbilt.389': .65, 'kenworth.w900': .75, 'westernstar.49x': .65,
    'westernstar.5700xe': .65, 'westernstar.57x': .5, 'mack.pinnacle': .5,
    'intnational.lonestar': .5, 'intnational.9900i': .5}

def settings(values=None):
    cfg = {**DEFAULTS, **(values or {})}
    for key, low, high in (('per_model', 4, 48), ('pristine_pct', 0, 100),
                           ('offers_min', 1, 100), ('offers_max', 1, 100), ('seed', 0, 2**32-1)):
        value = cfg[key]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f'{key}: expected an integer from {low} to {high}')
    if cfg['offers_min'] > cfg['offers_max']:
        raise ValueError('Minimum offer count exceeds maximum')
    for key in ('colors', 'accessories', 'cabin_items', 'skins'):
        if not isinstance(cfg[key], bool):
            raise ValueError(key+': expected a boolean')
    return cfg

def compatible(part, selected, require_fit=True):
    others = [p for p in selected if p['path'] != part['path']]
    ids = {p['unit'] for p in others}
    if any(fnmatch.fnmatch(unit, pat) for pat in part.get('conflict_with', []) for unit in ids):
        return False
    if any(fnmatch.fnmatch(part['unit'], pat) for p in others for pat in p.get('conflict_with', [])):
        return False
    if require_fit:
        groups = defaultdict(list)
        for pattern in part.get('suitable_for', []):
            groups[pattern.rsplit('.', 1)[-1]].append(pattern)
        if any(not any(fnmatch.fnmatch(unit, pat) for pat in patterns for unit in ids) for patterns in groups.values()):
            return False
    return True

def issues(selected):
    result = []
    ids = {p['unit'] for p in selected}
    types = {unit.rsplit('.', 1)[-1] for unit in ids}
    for part in selected:
        if not compatible(part, selected):
            result.append('constraint:'+part['path'])
        for kind in part.get('require', []):
            if kind not in types:
                result.append('required:'+kind)
    return result

def settle(selected, by_path, locked=(), fill_required=None):
    """Apply native defaults/overrides to a fixed point. Fail closed on cycles."""
    state = dict(selected)
    seen = set()
    for _ in range(24):
        signature = tuple(sorted((k, p['path']) for k, p in state.items()))
        if signature in seen:
            raise ValueError('cyclic accessory defaults/overrides')
        seen.add(signature)
        before = signature
        if fill_required:
            fill_required(state)
        for part in list(state.values()):
            for mode in ('defaults', 'overrides'):
                for path in part.get(mode, []):
                    match = re.match(r'/def/vehicle/truck/[^/]+/(accessory/[^/]+|[^/]+)/', path)
                    key_hint = match[1] if match else None
                    existing = state.get(key_hint)
                    if mode == 'defaults' and existing and compatible(existing, list(state.values())):
                        continue
                    target = by_path.get(path)
                    if target is None or not target.get('includes_complete', True):
                        raise ValueError('unreadable required/default accessory:'+path)
                    key = target['category']
                    current = state.get(key)
                    fits = current and compatible(current, [p for k, p in state.items() if k != key])
                    if mode == 'overrides' or not fits:
                        if key in locked and current and current['path'] != target['path']:
                            raise ValueError('default changed locked core:'+key)
                        state[key] = target
        if tuple(sorted((k, p['path']) for k, p in state.items())) == before:
            break
    else:
        raise ValueError('dependency resolution did not converge')
    if problems := issues(list(state.values())):
        raise ValueError(';'.join(problems[:3]))
    return state

def choose(candidates, state, rng):
    options = [p for p in candidates if compatible(p, list(state.values()))]
    return rng.choice(options) if options else None

def linear_color(rgb):
    return tuple(v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in rgb)

def random_color(rng):
    # Fleet neutrals are common; saturated owner-operator paint remains possible.
    if rng.random() < .35:
        v = rng.uniform(.16, .91)
        return linear_color((v, v*.99, v*.97))
    return linear_color(colorsys.hsv_to_rgb(rng.random(), rng.uniform(.35, .82), rng.uniform(.3, .88)))

def tobj(path):
    raw = path.encode('ascii')
    prefix = bytes.fromhex('010ab170000000000000000000000000000000000100020002000303030002020000000000010000')
    return prefix+struct.pack('<II', len(raw), 0)+raw

def market_definition(text, cfg):
    """Use native wear-dependent pricing, small stock and slower game-time churn.

    Magnitudes are a simulation calibration candidate, NOT measured defect rates
    or a guarantee of a specific asking price. All native fields must exist.
    """
    changes = {'truck_count_min': cfg['offers_min'], 'truck_count_max': cfg['offers_max'],
        'truck_generation_game_time_min': 2880, 'truck_generation_game_time_max': 4320,
        'truck_expiration_game_time_min': 5760, 'truck_expiration_game_time_max': 10080,
        'dealer_truck_odometer_min': 40000, 'dealer_truck_odometer_max': 1800000,
        'truck_odometer_limit_values[]': 3000000,
        'truck_wear_unfixable_limit_values[]': .35,
        'truck_price_factor_integrity_wear': 3.0, 'truck_price_factor_wear_unfixable': 2.0,
        'truck_price_factor_wear': 1.0, 'truck_price_minimum_accessory_price_coef': .1,
        'truck_price_range_coef': .08}
    for component, repair, permanent in (('chassis', .05, .12), ('cabin', .05, .10),
                                        ('wheels', .25, .45), ('engine', .18, .35), ('transmission', .16, .30)):
        changes['truck_'+component+'_wear_min'] = 0
        changes['truck_'+component+'_wear_max'] = repair
        changes['truck_'+component+'_wear_unfixable_min'] = 0
        changes['truck_'+component+'_wear_unfixable_max'] = permanent
    for key, value in changes.items():
        text, count = set_key(text, key, value)
        if count != 1:
            raise ValueError('Native used-market field missing: '+key)
    text = text.replace('// 1 - 1.5 days', '// Generation: 2 - 3 game days')
    text = text.replace('// 2 - 3 days', '// Expiration: 4 - 7 game days')
    return text, changes

def paint_definition(truck, style, entry=None):
    name = {'clean': 'Pristine / repaint', 'ghost': 'Prairie Ghost', 'orange': 'Cinder Ridge',
            'blue': 'Lakeward', 'rust': 'Unbranded oxide'}[style]
    if style != 'clean' and entry is None:
        raise ValueError('Weathering requires an explicit cabin UV mapping')
    if entry is not None and style != 'clean':
        name = entry['variants'][style].get('name', name)
    mask, fit = '', ''
    paint_token = 'tluf_'+style
    if entry is not None and style != 'clean':
        paint_token = skins.token(entry, style)
        mask = f'    airbrush: true\n    paint_job_mask: "/{TEXTURES}/cabins/{entry["key"]}/{style}.tobj"\n'
        fit = f'    suitable_for[]: "{entry["cabin"]}"\n'
    return f'''SiiNunit
{{
accessory_paint_job_data : {paint_token}.{truck}.paint_job
{{
    name: "TL SH - {name}"
    price: 1000
    unlock: 0
    icon: "color_custom_icon"
    part_type: aftermarket
    stock: false
    base_color: (0.5, 0.5, 0.5)
    base_color_locked: false
    alternate_uvset: false
{mask}{fit}}}
}}
'''

def select_parts(truck, cabin, pools, by_path, cfg, rng):
    state = {'cabin': cabin}
    for category in CORE:
        if category == 'cabin':
            continue
        part = choose(pools.get((truck, category), []), state, rng)
        if part is None:
            raise ValueError('no compatible '+category)
        state[category] = part
    def fill_required(current):
        have = {p['unit'].rsplit('.', 1)[-1] for p in current.values()}
        for part in list(current.values()):
            for required in part.get('require', []):
                if required not in have:
                    category = 'accessory/'+required
                    candidate = choose(pools.get((truck, category), []), current, rng)
                    if candidate:
                        current[category] = candidate
                        have.add(required)
    state = settle(state, by_path, locked=CORE, fill_required=fill_required)
    # All readable model-specific addon slots are candidates. No invented hooks.
    if cfg['accessories']:
        categories = sorted(cat for model, cat in pools if model == truck and cat.startswith('accessory/'))
        rng.shuffle(categories)
        for category in categories:
            candidates = pools[(truck, category)]
            interior = all(p['class'] == 'accessory_addon_int_data' for p in candidates)
            if interior and not cfg['cabin_items']:
                continue
            if rng.random() > (.45 if interior else .8):
                continue
            context = {k: p for k, p in state.items() if k != category}
            part = choose(candidates, context, rng)
            if part:
                try:
                    state = settle({**context, category: part}, by_path, locked=CORE, fill_required=fill_required)
                except ValueError:
                    pass
    # Coupled wheel sets: select disc/tire together; same rear set on every rear axle.
    for side in ('f', 'r'):
        complete = None
        for _ in range(30):
            trial = dict(state)
            for suffix in ('disc', 'tire', 'hub', 'nuts', 'cover', 'rim'):
                category = side+'_'+suffix
                candidates = pools.get((None, category), [])
                if not candidates:
                    continue
                if suffix in ('cover', 'rim') and rng.random() < .35:
                    continue
                part = choose(candidates, trial, rng)
                if part:
                    trial[category] = part
            if side+'_tire' in trial and side+'_disc' in trial and not issues(list(trial.values())):
                complete = trial
                break
        if complete is None:
            raise ValueError('no compatible '+side+' wheel set')
        state = complete
    return settle(state, by_path, locked=CORE, fill_required=fill_required)

def vehicle_text(state, paint_path, color):
    chassis = state['chassis']
    axle_count = len(chassis.get('kerb_weight', [])) or len(chassis.get('powered_axle', []))
    if not 2 <= axle_count <= 6:
        raise ValueError('unsupported/unknown axle count')
    front_count = sum(v == 'true' for v in chassis.get('steerable_axle', [])) or 1
    rear_count = axle_count-front_count
    if rear_count < 1:
        raise ValueError('no rear axle')
    rows = []
    for category, part in sorted(state.items()):
        if category in ('paint_job',):
            continue
        if category.startswith(('f_', 'r_')):
            count = front_count if category.startswith('f_') else rear_count
            for axle in range(count):
                rows.append(('vehicle_wheel_accessory', part['path'], [f'offset: {2*axle}', 'paint_color: (0.5, 0.5, 0.5)']))
        else:
            cls = 'vehicle_addon_accessory' if category.startswith('accessory/') else 'vehicle_accessory'
            rows.append((cls, part['path'], []))
    color_text = '('+', '.join(f'{v:.6f}' for v in color)+')'
    rows.append(('vehicle_paint_job_accessory', paint_path, ['base_color: '+color_text]))
    text = 'SiiNunit\n{\nvehicle : .truck\n{\n    fuel_relative: 0.5\n'
    text += ''.join(f'    accessories[]: .a{i}\n' for i in range(len(rows)))+'}\n'
    for index, (cls, path, fields) in enumerate(rows):
        text += f'{cls} : .a{index}\n{{\n    data_path: "{path}"\n'
        text += ''.join('    '+field+'\n' for field in fields)+'}\n'
    return text+'}\n', axle_count

def build(data, values=None, assets=ASSETS, used_config_text=None):
    cfg = settings(values)
    rng = random.Random(cfg['seed'])
    by_path = {p['path']: p for p in data['parts'].values() if '#' not in p['path'] and p.get('includes_complete', True)}
    pools = defaultdict(list)
    for part in by_path.values():
        if part.get('steam_inventory_id') not in (None, '', '0', 'nil'):
            continue  # ownership of Steam Inventory rewards is not established by an installed definition
        pools[(part['truck'], part['category'])].append(part)
    templates = defaultdict(list)
    for item in data['dealer_templates']:
        if item['truck'] in data['summary']['trucks']:
            templates[item['truck']].append(item)
    files, offers, rejected, covered = {}, [], Counter(), Counter()
    # 0.74.23.41 (an audit): the paints are a library that always ships - trucks already bought keep theirs.
    # The skins switch only decides whether NEW offers use them (off = every new offer clean).
    library = skins.read_registry(assets) if cfg['skins'] or (assets/'cabins.json').is_file() else {}
    if library:
        skins.bundle(files, pools, assets, library, tobj, TEXTURES, paint_definition)
    registry = library if cfg['skins'] else {}
    for truck in sorted(templates):
        if not all(pools.get((truck, cat)) for cat in CORE):
            rejected[truck+':incomplete core'] += 1
            continue
        cabins = pools[(truck, 'cabin')]
        brand = templates[truck][0]['brand']
        count = max(round(cfg['per_model']*MODEL_WEIGHTS.get(truck, 1.0)), len(cabins))
        style_schedule = skins.schedule(cabins, count, cfg['pristine_pct'], registry, rng)
        for index in range(count):
            cabin = cabins[index % len(cabins)]
            state = None
            for _ in range(60):
                try:
                    state = select_parts(truck, cabin, pools, by_path, cfg, rng)
                    break
                except ValueError as error:
                    rejected[truck+':'+str(error)] += 1
            if state is None:
                continue
            style = style_schedule.get(index, 'clean')
            color = random_color(rng) if cfg['colors'] else linear_color((.78, .78, .76))
            entry = registry.get((truck, cabin['unit'])) if style != 'clean' else None
            paint_token = skins.token(entry, style) if entry else 'tluf_clean'
            paint_path = f'/def/vehicle/truck/{truck}/paint_job/{paint_token}.sii'
            files[paint_path.lstrip('/')] = paint_definition(truck, style, entry)
            text, axles = vehicle_text(state, paint_path, color)
            key = hashlib.sha256(f'{truck}/{index}'.encode()).hexdigest()[:10]
            path = f'def/vehicle/truck_dealer/{brand}/tluf_{key}.sii'
            files[path] = text
            offers.append({'file': path, 'truck': truck, 'cabin': cabin['unit'], 'style': style,
                           'color_linear': color, 'axles': axles,
                           'parts': {k: p['path'] for k, p in sorted(state.items())}})
            covered.update(p['path'] for p in state.values())
    if not offers:
        raise ValueError('No validated dealer templates could be generated; inspect the catalog restrictions')
    market_changes = {}
    if used_config_text is not None:
        files['def/used_vehicle_config.sii'], market_changes = market_definition(used_config_text, cfg)
    report = {'generator': GENERATOR, 'settings': cfg, 'game_version': data['game_version'],
              'offers': offers, 'counts': {'offers': len(offers), 'models': len({o['truck'] for o in offers}),
                    'cabins': len({o['cabin'] for o in offers}), 'unique_parts_used': len(covered),
                    'styles': dict(Counter(o['style'] for o in offers))},
              'rejected_attempts': dict(rejected), 'covered_parts': sorted(covered),
              'market_parameters': market_changes,
              'seed_pool_weights': MODEL_WEIGHTS,
              'limitations': ['Static pool; randomizes at app build time, ATS selects offers afterwards.',
                    'Dealer templates can also appear at new/mod dealers.',
                    'Native used-market mileage and wear are not controlled per template.',
                    'Cabin-specific UV registry controls weathering; unsupported or unknown cabins use clean paint. Detachable accessories remain clean.',
                    'Generic hookup locators and protected definitions are inventoried but not guessed.',
                    'Definition constraints checked offline; model locator fit and runtime behavior need ATS QA.'],
              'skin_coverage': [dict(model=e['model'], cabin=e['cabin'], status=e['status'], reason=e.get('reason', '')) for e in library.values()],
              'game_runtime_tested': False}
    return files, report

def write(files, report, out, game=ATS):
    from . import updater
    if updater.ats_running():
        raise RuntimeError('ATS is running - close it before generating or removing this mod')
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(prefix=out.stem+'_', suffix='.tmp', dir=out.parent, delete=False) as stream:
            tmp = Path(stream.name)
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path, value in sorted(files.items()):
                archive.writestr(path, value)
            archive.writestr('manifest.sii', 'SiiNunit\n{\nmod_package : .package_name\n{\n'
                'package_version: "0.2.0-experimental"\ndisplay_name: "Trucker Life - Used fleet variety"\n'
                'author: "ATS Trucker Life"\ncategory[]: "truck"\ndescription_file: "description.txt"\n}\n}\n')
            archive.writestr('description.txt', 'Generated from readable locally installed parts. Original wear overlays.\n'
                'Experimental dealer pool; affects new/mod dealers too. Native used offers are generated separately.\n'
                'No profile changes. Enable this mod manually in Mod Manager. Rebuild with ATS closed.\n')
            archive.writestr('trucker_life_used_fleet_report.json', json.dumps(report, indent=1))
        with zipfile.ZipFile(tmp) as archive:
            if archive.testzip():
                raise ValueError('ZIP integrity failure')
        replace_file(tmp, out)
        from .mod_bundle import written
        return written(out)
    finally:
        if tmp and tmp.exists():
            tmp.unlink()

def generate(values=None, game=ATS, mods=MODS, home=None):
    from . import updater
    if updater.ats_running():
        raise RuntimeError('ATS is running - close it first')
    home = Path(home or mods.parent)
    data = catalog.extract(game=game, home=home)
    source = Source(game/'def.scs')
    try:
        used_config = source.read('def/used_vehicle_config.sii')
    finally:
        close_source(source)
    if not used_config:
        raise ValueError('Native used-market definition is unavailable')
    files, report = build(data, values, used_config_text=used_config)
    from .mod_bundle import part
    return write(files, report, part(mods, OUT_NAME), game), report

def remove(mods=MODS):
    from . import updater
    if updater.ats_running():
        raise RuntimeError('ATS is running - close it first')
    from .mod_bundle import removed           # 0.69: one bundle (mod_bundle.py)
    return removed(mods, OUT_NAME)
