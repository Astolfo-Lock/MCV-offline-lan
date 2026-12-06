"""Extract the shipped PVP map artwork into launcher PNG assets."""
import hashlib
import json
from pathlib import Path
import sys
import zlib

from PIL import Image
import io

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.inspect_gcbf import decode


def build(root=ROOT):
    table = json.loads((root / 'research/resolved/Design/MCVS_Gameplay.xlsx').read_text(encoding='utf-8-sig'))['MapsList']
    output = root / 'assets/maps'
    output.mkdir(parents=True, exist_ok=True)
    records = []
    for values in table['Rows']:
        row = dict(zip(table['Fields'], values))
        if 'PVP' not in (row.get('AvailableInGameModes') or '').split(','):
            continue
        level = row['MapPath']
        level_file = f'{zlib.crc32(level.encode())}.f'
        if not (root / 'client/Data' / level_file).is_file():
            continue
        logical_image = row['Image_Loading']
        source = root / 'client/Data' / f'{zlib.crc32(logical_image.encode())}.f'
        raw = source.read_bytes()
        pixels = decode(raw) if raw.startswith(b'GCBF') else raw
        with Image.open(io.BytesIO(pixels)) as image:
            image = image.convert('RGB')
            image.thumbnail((640, 360))
            image.save(output / (row['Index'] + '.png'))
        records.append({'id': row['Index'], 'name': 'Aftermath (Stadium2)' if row['Index'] == 'Stadium2' else row['Index'],
                        'level': level, 'level_file': level_file, 'image': row['Index'] + '.png',
                        'source_image': logical_image, 'source_sha256': hashlib.sha256(raw).hexdigest()})
    records.sort(key=lambda row: (row['id'] != 'Port', row['id']))
    (output / 'catalog.json').write_text(json.dumps({'format': 1, 'maps': records}, indent=2), encoding='utf-8')
    print('Mapas PVP con nivel y arte originales:', ', '.join(row['id'] for row in records))


if __name__ == '__main__':
    build()
