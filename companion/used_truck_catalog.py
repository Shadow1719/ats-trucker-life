"""Read-only metadata inventory of mounted ATS truck parts and dealer templates.

Reads plain definition text only. Never decrypts entries or copies model/texture
assets. Active mods follow the last-session log, not all subscribed packages.
"""
from pathlib import Path
import argparse
from collections import Counter
import fnmatch
import json
import posixpath
import re
import zipfile

ROOT = Path(__file__).resolve().parent
from .economy_mod import ATS as GAME, HashFS
HOME = Path.home()/'Documents/American Truck Simulator'
WHEELS = ('f_tire', 'f_disc', 'f_rim', 'f_hub', 'f_nuts', 'f_cover', 'f_wheel',
          'r_tire', 'r_disc', 'r_rim', 'r_hub', 'r_nuts', 'r_cover', 'r_wheel')
FOLDERS = ['def/vehicle/truck', 'def/vehicle/truck_dealer', 'def/vehicle/truck_desktop', 'def/vehicle/share',
           'def/vehicle/addon_hookups'] + ['def/vehicle/'+w for w in WHEELS]
LIST_FIELDS = ('suitable_for', 'conflict_with', 'defaults', 'overrides', 'require',
               'powered_axle', 'steerable_axle', 'liftable_axle', 'kerb_weight', 'ratios_forward', 'ratios_reverse')
SCALAR_FIELDS = ('name', 'price', 'unlock', 'part_type', 'model', 'interior_model', 'exterior_model',
                 'variant', 'look', 'slot_name', 'torque', 'volume', 'tank_size', 'fuel_tank_size',
                 'adblue_tank_size', 'differential_ratio', 'airbrush', 'flipflake', 'base_color_locked',
                 'paint_job_mask', 'base_color', 'type', 'size', 'width', 'radius', 'steam_inventory_id')

def unquote(value):
    value = value.strip()
    return value[1:-1] if value.startswith('"') and value.endswith('"') else value

def strip_comments(text):
    return re.sub(r'"(?:\\.|[^"\\])*"|//[^\n]*|\#[^\n]*',
                  lambda m: m[0] if m[0].startswith('"') else '', text)

def units(text):
    text = strip_comments(text)
    for match in re.finditer(r'^\s*(\w+)\s*:\s*([a-zA-Z0-9_.]+)\s*\{', text, re.M):
        start, depth, quoted, escaped = match.end(), 1, False, False
        for i in range(start, len(text)):
            c = text[i]
            if escaped:
                escaped = False
            elif c == '\\' and quoted:
                escaped = True
            elif c == '"':
                quoted = not quoted
            elif not quoted:
                depth += (c == '{') - (c == '}')
                if depth == 0:
                    yield match[1], match[2], text[start:i]
                    break

def scalar(body, key):
    m = re.search(r'^\s*'+re.escape(key)+r'\s*:\s*(.*?)\s*$', body, re.M)
    return unquote(m[1]) if m else None

def array(body, key):
    return [unquote(m) for m in re.findall(r'^\s*'+re.escape(key)+r'\[\d*\]\s*:\s*(.*?)\s*$', body, re.M)]

def workshop_packages(item, version):
    versions = item/'versions.sii'
    if not versions.exists():
        return sorted(item.glob('*.scs')) + sorted(item.glob('*.zip'))
    exact, generic = [], []
    for _, _, body in units(versions.read_text(encoding='utf-8-sig', errors='replace')):
        name = scalar(body, 'package_name')
        if not name:
            continue
        compatible = array(body, 'compatible_versions')
        if compatible and not any(fnmatch.fnmatch(version, pat) for pat in compatible):
            continue
        for ext in ('.zip', '.scs', ''):
            path = item/(name+ext)
            if path.exists():
                (exact if compatible else generic).append(path)
                break
    return exact or generic

def sources(game=GAME, home=HOME):
    log = (home/'game.log.txt').read_text(encoding='utf-8-sig', errors='replace')
    version = re.search(r'Loaded pack set version ([\d.]+)', log)
    version = version[1] if version else '1.60.0.0'
    plan = []
    for name in ('base.scs', 'base_vehicle.scs', 'base_share.scs', 'def.scs'):
        if (game/name).exists():
            plan.append(('game', game/name))
    mounted_dlc = set(re.findall(r'\[hashfs\] (dlc_[^:\n]+\.scs): Created', log))
    plan += [('game', game/name) for name in sorted(mounted_dlc) if (game/name).exists()]
    missing = []
    local = {p.stem.lower(): p for p in (home/'mod').iterdir() if p.suffix.lower() in ('.scs', '.zip') or p.is_dir()}
    for kind, name in re.findall(r'\[mods\] Active (local|workshop) mod (.+)', log):
        name = name.split(' (name:')[0].strip()
        if kind == 'local':
            path = local.get(name.lower())
            if path:
                # 0.74.23.17: never our own files (the one bundle zz_trucker_life.scs held the last used fleet: it read
                # itself back, and its 6884 files made Generate wait past its limit)
                if not path.name.lower().startswith('zz_trucker_life'):
                    plan.append(('mod', path))
            else:
                missing.append(name)
        else:
            wid = re.sub(r'^ID\s+', '', name, flags=re.I)
            item = game.parent.parent/'workshop/content/270880'/wid
            packages = workshop_packages(item, version) if item.exists() else []
            if not packages:
                missing.append('Workshop '+wid)
            plan += [('workshop', p) for p in packages]
    return plan, missing, version

def read_archive(path):
    if path.is_dir():
        for folder in FOLDERS:
            for file in (path/folder).rglob('*'):
                if file.is_file() and file.suffix in ('.sii', '.sui'):
                    yield file.relative_to(path).as_posix(), file.read_bytes(), None
        return
    with path.open('rb') as stream:
        magic = stream.read(4)
    if magic[:2] == b'PK':
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                name = info.filename.replace('\\', '/').lstrip('/')
                if name.endswith(('.sii', '.sui')) and any(name.startswith(f+'/') for f in FOLDERS):
                    if info.flag_bits & 1:
                        yield name, None, 'encrypted ZIP entry'
                    elif info.file_size > 2_000_000:
                        yield name, None, 'definition size limit'
                    else:
                        yield name, archive.read(info), None
    elif magic == b'SCS#':
        archive = HashFS(str(path))
        try:
            for folder in FOLDERS:
                if archive.listdir(folder) is None:
                    continue
                for directory, _, files in archive.walk(folder):
                    for file in files:
                        if file.endswith(('.sii', '.sui')):
                            name = directory+'/'+file
                            try:
                                yield name, archive.read(name), None
                            except Exception as error:
                                yield name, None, str(error)
        finally:
            archive.f.close()
    else:
        raise ValueError('Unsupported/protected archive; not decoded')

def extract(out=None, game=GAME, home=HOME, progress=None):
    plan, missing, version = sources(game, home)
    files, journal, skipped = {}, [], []
    for origin, path in plan:
        source = {'origin': origin, 'name': path.name, 'path': str(path), 'matches': 0}
        try:
            for name, data, error in read_archive(path):
                if data and data[:4] not in (b'ScsC', b'BSII') and b'\x00' not in data[:100]:
                    try:
                        text = data.decode('utf-8-sig')
                    except UnicodeDecodeError:
                        error = 'not plain UTF-8 definition'
                    else:
                        files[name] = (text, origin, path.name)
                        source['matches'] += 1
                        continue
                files[name] = ('', origin, path.name)  # do not fall back below an unreadable override
                skipped.append({'source': path.name, 'path': name, 'reason': error or 'binary/encrypted definition'})
            source['status'] = 'read'
        except Exception as error:
            source['status'] = str(error)
        journal.append(source)
        if progress:
            progress(f'{path.name}: {source["matches"]} definitions')
    unresolved, incomplete, opaque_displays = set(), set(), set()
    def expand(path, stack=()):
        if path in stack or len(stack) > 16:
            unresolved.add(path)
            incomplete.update(stack)
            return ''
        if path not in files or not files[path][0]:
            unresolved.add(path)
            # Dashboard display programs remain in the installed pack. We neither
            # interpret nor replace them when referencing their readable interior.
            if posixpath.basename(path) in ('computers.sui', 'computers_digital.sui'):
                opaque_displays.update(stack)
            else:
                incomplete.update(stack)
            return ''
        text = files[path][0]
        def include(match):
            target = match[1]
            resolved = target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
            return expand(resolved, stack+(path,))
        return re.sub(r'@include\s+"([^"]+)"', include, strip_comments(text))
    parts, templates = {}, []
    for path, (_, origin, source) in sorted(files.items()):
        if not path.endswith('.sii'):
            continue
        text = expand(path)
        parsed = list(units(text))
        if '/truck_dealer/' in path or '/truck_desktop/' in path:
            vehicle = next((body for cls, _, body in parsed if cls == 'vehicle'), None)
            if vehicle is None:
                continue
            rows = []
            for cls, unit, body in parsed:
                data_path = scalar(body, 'data_path')
                if data_path:
                    rows.append({'class': cls, 'local_id': unit, 'data_path': data_path,
                                 'fields': {k: v for k, v in re.findall(r'^\s*(\w+)\s*:\s*(.*?)\s*$', body, re.M) if k != 'data_path'}})
            truck = next((re.search(r'/truck/([^/]+)/data\.sii', r['data_path']) for r in rows if r['data_path'].endswith('/data.sii')), None)
            if truck:
                brand = path.split('/')[3] if '/truck_dealer/' in path else truck[1].split('.')[0]
                templates.append({'path': '/'+path, 'truck': truck[1], 'brand': brand,
                                  'origin': origin, 'source': source, 'accessories': rows})
            continue
        for cls, unit, body in parsed:
            if not cls.startswith('accessory_'):
                continue
            model = re.match(r'def/vehicle/truck/([^/]+)/(.+)', path)
            category = model[2].split('/')[0] if model else path.split('/')[2]
            if model and '/accessory/' in path:
                category = 'accessory/'+path.split('/accessory/', 1)[1].split('/')[0]
            if model and model[1] == '_common':
                category = 'accessory/'+model[2].split('/')[0]
            entry = {'unit': unit, 'class': cls, 'path': '/'+path, 'truck': model[1] if model else None,
                     'category': category, 'origin': origin, 'source': source,
                     'includes_complete': path not in incomplete,
                     'opaque_dashboard_preserved': path in opaque_displays}
            entry.update({key: value for key in SCALAR_FIELDS if (value := scalar(body, key)) is not None})
            entry.update({key: array(body, key) for key in LIST_FIELDS if array(body, key)})
            # Multiple global hookup units can share a file; retain them separately.
            entry_key = '/'+path if model or category in WHEELS else '/'+path+'#'+unit
            parts[entry_key] = entry
    complete = sorted({p['truck'] for p in parts.values() if p['category'] == 'data.sii'})
    report = {'game_version': version, 'source_policy': 'last-session mounted DLC and active mods; log order is assumed low-to-high',
              'sources': journal, 'unresolved_active_packages': missing, 'skipped': skipped,
              'unresolved_includes': sorted(unresolved), 'parts': parts, 'dealer_templates': templates,
              'summary': {'parts': len(parts), 'dealer_templates': len(templates),
                          'trucks': complete,
                          'partial_model_namespaces': sorted({p['truck'] for p in parts.values() if p['truck']} - set(complete)),
                          'categories': dict(Counter(p['category'] for p in parts.values()))}}
    if out:
        out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding='utf-8')
    return report

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=ROOT/'parts_catalog.json')
    args = parser.parse_args()
    extract(args.out)
