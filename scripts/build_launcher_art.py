"""Decode a small, source-hashed set of installed MCV assets for the UI preview.

Generates local launcher artwork from the user's Steam installation.
"""
import hashlib
import io
import json
from pathlib import Path
import sys
import struct
import zlib

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.inspect_gcbf import decode


def texture_image(decoded):
    if len(decoded) >= 52 and decoded[44:48] == b'PVR!':
        header, height, width, mipmaps, flags, size, bits, *rest = struct.unpack('<13I', decoded[:52])
        if (header != 52 or flags != 18 or bits != 32 or mipmaps != 0
                or rest[-1] != 1 or size != width*height*4
                or len(decoded) != header+size or not 0 < width*height <= 16000000):
            raise ValueError('Unsupported PVR layout; do not guess channel encoding')
        return Image.frombytes('RGBA', (width, height), decoded[header:])
    return Image.open(io.BytesIO(decoded))


def prepare():
    output = ROOT / 'assets/launcher'
    output.mkdir(parents=True, exist_ok=True)
    images = {
        'logo.png': 'Menus/assets/png/loadingLobby/MCVS_Logo.png',
        'battle.png': 'Menus/assets/png/main/v9/mood_quickplay.png',
        'settings.png': 'Menus/assets/png/icons/Settings.png',
        'dogdays.png': 'Menus/assets/png/maps/dogdays.png',
        'port.png': 'Menus/assets/png/maps/port.png',
        'rooftop.png': 'Menus/assets/png/maps/rooftop.png',
    }
    design = json.loads((ROOT/'research/resolved/Design/MCVS_Gameplay.xlsx').read_text(encoding='utf-8-sig'))
    agents = []
    table = design['MercsList']
    for values in table['Rows']:
        row = dict(zip(table['Fields'], values))
        # Id zero is the Switch/placeholder entry, not a distinct playable agent.
        if row['Id'] == 0 or row['IsDisplayed'] != 'YES':
            continue
        file = f'agents/{row["Id"]:02}.png'
        images[file] = row['Menu2DModel']
        agents.append(dict(id=row['Id'], name=row['MercName'], image=file))
    maps = []
    table = design['MapsList']
    for values in table['Rows']:
        row = dict(zip(table['Fields'], values))
        if 'PVP' not in (row.get('AvailableInGameModes') or '').split(','):
            continue
        level = ROOT/'client/Data'/f'{zlib.crc32(row["MapPath"].encode())}.f'
        if not level.is_file():
            continue
        file = row['Index'].lower()+'.png'
        images[file] = row['Image_PrivateMatch']
        maps.append(dict(id=row['Index'], name='Aftermath' if row['Index']=='Stadium2' else row['Index'],
                         image=file, level=row['MapPath'], level_file=level.name))
    priority = {'DogDays':0, 'Port':1, 'Rooftop':2}
    maps.sort(key=lambda row:(priority.get(row['id'], 3), row['name']))
    records = []
    for name, logical in images.items():
        source = ROOT / 'client/Data' / f'{zlib.crc32(logical.encode())}.f'
        raw = source.read_bytes()
        decoded = decode(raw) if raw.startswith(b'GCBF') else raw
        with texture_image(decoded) as image:
            # Preserve resolution and alpha; Qt handles the display scale.
            (output/name).parent.mkdir(parents=True, exist_ok=True)
            image.save(output / name, format='PNG')
            dimensions = list(image.size)
        records.append(dict(file=name, logical_path=logical,
                            source=str(source.relative_to(ROOT)),
                            source_sha256=hashlib.sha256(raw).hexdigest(),
                            sha256=hashlib.sha256((output/name).read_bytes()).hexdigest(),
                            dimensions=dimensions, transformation='GCBF/DDS/PVR RGBA8888 decoding to PNG; no retouching'))
    for name, relative in {
        'agent.png': 'client/Assets/WCPSnap.png',
        'background.png': 'client/Assets/WCPSnapBG.png',
        'heading.ttf': 'client/Data/3067357793.f',
        'body.ttf': 'client/Data/1385795413.f',
        'technical.ttf': 'client/Data/986798169.f',
    }.items():
        raw = (ROOT / relative).read_bytes()
        (output / name).write_bytes(raw)
        records.append(dict(file=name, source=relative,
                            source_sha256=hashlib.sha256(raw).hexdigest(),
                            sha256=hashlib.sha256(raw).hexdigest(), transformation='byte-identical copy'))
    for name, rows in (('agents.json', agents), ('maps.json', maps)):
        (output/name).write_text(json.dumps(rows, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    (output / 'sources.json').write_text(json.dumps(dict(
        format=1, purpose='Local UI preview, using artwork and fonts from the installed game',
        swf_reference_source='client/Data/1107272048.f (CRC32 of Menus/UI.swf)',
        limitations='Asset references recovered from packed UI strings, not decompiled ActionScript. UI is recreated in PyQt6.',
        assets=records), indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    print(f'{len(records)} original assets prepared; {len(agents)} agents and {len(maps)} maps in {output}')


if __name__ == '__main__':
    prepare()
