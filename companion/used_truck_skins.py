"""Cabin-specific original paint registry; unsupported UVs stay plain."""
import hashlib
import json
import re
import struct

STYLES = ('ghost', 'orange', 'blue', 'rust')


def read_registry(assets):
    path = assets/'cabins.json'
    if not path.is_file():
        raise ValueError('Missing cabin paint registry: '+str(path))
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema') != 1:
        raise ValueError('Unsupported cabin paint registry schema')
    result = {}
    keys = set()
    for entry in data['entries']:
        identity = (entry['model'], entry['cabin'])
        if identity in result:
            raise ValueError('Duplicate cabin paint mapping: '+str(identity))
        key = entry['key']
        if not re.fullmatch(r'[a-f0-9]{10}', key) or key in keys:
            raise ValueError('Invalid/duplicate cabin paint key')
        keys.add(key)
        if not entry['cabin'].endswith('.'+entry['model']+'.cabin'):
            raise ValueError('Cabin/model namespace mismatch')
        if entry['status'] not in ('ok', 'plain only'):
            raise ValueError('Invalid cabin paint status')
        if entry['status'] == 'ok':
            if not entry.get('uv_source') or not entry.get('geometry_sha256'):
                raise ValueError('Missing UV provenance')
            if set(entry['variants']) != set(STYLES):
                raise ValueError('Expected three fleet variants and unbranded oxide')
            for style, variant in entry['variants'].items():
                expected = f'cabins/{key}/{style}.dds'
                if variant['file'] != expected:
                    raise ValueError('Unexpected cabin asset path')
                raw = (assets/expected).read_bytes()
                if hashlib.sha256(raw).hexdigest() != variant['sha256']:
                    raise ValueError('Cabin asset hash mismatch: '+expected)
                validate_dds(raw)
        elif not entry.get('reason'):
            raise ValueError('Plain-only cabin requires a reason')
        result[identity] = entry
    return result


def validate_dds(raw):
    if len(raw) < 128 or raw[:4] != b'DDS ' or raw[84:88] != b'DXT5':
        raise ValueError('Weathering must be BC3/DXT5 DDS')
    height, width = struct.unpack_from('<II', raw, 12)
    levels = struct.unpack_from('<I', raw, 28)[0]
    if width != height or width < 16 or width & (width-1) or levels != width.bit_length():
        raise ValueError('Weathering needs square power-of-two DDS and full mipmaps')
    expected = 128
    for i in range(levels):
        size = max(1, width >> i)
        expected += max(1, (size+3)//4)**2*16
    if len(raw) != expected:
        raise ValueError('Truncated or overlong DDS mip chain')


def schedule(cabins, count, pristine_pct, registry, rng):
    """Preserve the requested clean proportion within each supported cabin."""
    result = {}
    for cabin in cabins:
        entry = registry.get((cabin['truck'], cabin['unit']))
        if not entry or entry['status'] != 'ok':
            continue
        indices = [i for i in range(count) if cabins[i % len(cabins)]['unit'] == cabin['unit']]
        clean = round(len(indices)*pristine_pct/100)
        bag = ['clean']*clean+[STYLES[i % len(STYLES)] for i in range(len(indices)-clean)]
        rng.shuffle(bag)
        result.update(zip(indices, bag))
    return result


def token(entry, style):
    # Every SCS unit token is <=12 chars; each cabin has a distinct paint.
    return 'w'+entry['key']+str(STYLES.index(style))


def bundle(files, pools, assets, registry, tobj, textures, paint_definition):
    clear = (assets/'clear.dds').read_bytes()
    files[f'{textures}/clear.dds'] = clear
    files[f'{textures}/clear.tobj'] = tobj(f'/{textures}/clear.dds')
    for (model, cabin), entry in registry.items():
        if entry['status'] != 'ok' or not any(p['unit'] == cabin for p in pools.get((model, 'cabin'), [])):
            continue
        for style, variant in entry['variants'].items():
            name = token(entry, style)
            target = f'{textures}/cabins/{entry["key"]}/{style}'
            files[target+'.dds'] = (assets/variant['file']).read_bytes()
            files[target+'.tobj'] = tobj('/'+target+'.dds')
            files[f'def/vehicle/truck/{model}/paint_job/{name}.sii'] = paint_definition(model, style, entry)
            # Do not project cabin art onto unrelated accessory UVs.
            accessory_names = set()
            for (truck, category), parts in pools.items():
                if truck == model and category.startswith('accessory/'):
                    accessory_names.update(category.split('/')[-1]+'.'+p['unit'].split('.')[0] for p in parts)
            text = f'SiiNunit\n{{\nsimple_paint_job_data : .plain\n{{\npaint_job_mask: "/{textures}/clear.tobj"\n'
            text += ''.join(f'acc_list[]: "{item}"\n' for item in sorted(accessory_names))+'}\n}\n'
            files[f'def/vehicle/truck/{model}/paint_job/accessory/{name}.sii'] = text
    # Keep  paint unit IDs/textures resolvable for already purchased trucks.
    # These definitions retain their original VNL860 restriction and are never
    # selected for the new pool or reused on another cabin.
    legacy = registry.get(('volvo.vnl2018', 's860.volvo.vnl2018.cabin'))
    if legacy and legacy['status'] == 'ok' and pools.get(('volvo.vnl2018', 'cabin')):
        for style in STYLES:
            old_name = 'tluf_'+style
            new_name = token(legacy, style)
            text = paint_definition('volvo.vnl2018', style, legacy)
            old_label = {'ghost': 'Prairie Ghost', 'orange': 'Cinder Ridge',
                         'blue': 'Lakeward', 'rust': 'Unbranded oxide'}[style]
            current_label = legacy['variants'][style].get('name', old_label)
            text = text.replace('TL SH - '+current_label, 'TL SH - '+old_label)
            text = text.replace(new_name+'.volvo', old_name+'.volvo')
            text = text.replace(f'{textures}/cabins/{legacy["key"]}/{style}', f'{textures}/{style}')
            files[f'def/vehicle/truck/volvo.vnl2018/paint_job/{old_name}.sii'] = text
            files[f'{textures}/{style}.dds'] = (assets/(style+'.dds')).read_bytes()
            files[f'{textures}/{style}.tobj'] = tobj(f'/{textures}/{style}.dds')
            flaps = sorted({p['unit'].split('.')[0] for p in pools.get(('volvo.vnl2018', 'accessory/mudflaps'), [])})
            accessory = f'SiiNunit\n{{\nsimple_paint_job_data : .plain\n{{\npaint_job_mask: "/{textures}/clear.tobj"\n'
            accessory += ''.join(f'acc_list[]: "mudflaps.{name}"\n' for name in flaps)+'}\n}\n'
            files[f'def/vehicle/truck/volvo.vnl2018/paint_job/accessory/{old_name}.sii'] = accessory
