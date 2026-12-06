"""Build the local shop from installed MCVS tables and artwork (no network)."""
import hashlib
import json
from pathlib import Path
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.inspect_gcbf import decode


def build(root=ROOT):
    def asset(path):
        return root / 'client/Data' / f'{zlib.crc32(path.encode())}.f'

    source = asset('Config/crmpreconfiguration.json').read_bytes()
    preconfig = json.loads(decode(source) if source.startswith(b'GCBF') else source)
    meta_path = root / 'research/resolved/Design/MCVS_Meta.xlsx'
    meta = json.loads(meta_path.read_text(encoding='utf-8-sig'))

    def rows(name):
        table = meta[name]
        return [dict(zip(table['Fields'], row)) for row in table['Rows']]

    # Keep existing nonmonetary offers. Do not copy IAPs, ads, or tuning overrides.
    prices = preconfig['offline_store']['prices']
    skins = []
    bundles = []
    gameplay = json.loads((root / 'research/resolved/Design/MCVS_Gameplay.xlsx').read_text(encoding='utf-8-sig'))
    merc_table = gameplay['MercsList']
    merc_names = {str(row[merc_table['Fields'].index('Id')]): str(row[merc_table['Fields'].index('MercName')]).upper()
                  for row in merc_table['Rows']}
    skin_price = next(x['billing_methods'][0]['price'][0]['price'] for x in prices
                      if x.get('item', '').startswith('MercSkin_'))
    for merc in rows('SkinsListPerMerc'):
        for skin in rows(merc['SkinsTableName']):
            if str(skin['ID']) == '1' or str(skin['Locked']).lower() == 'true':
                continue
            if not all(asset(skin[key]).is_file() for key in ('SkinImg', 'SkinShop', 'SkinInventory')):
                continue
            name = f"MercSkin_{merc['MercId']}_{skin['ID']}"
            skins.append(name)
            bundles.append({'id': 'local-skin-' + name, 'reward': name,
                            'title': f"{merc_names[str(merc['MercId'])]} · Aspecto {skin['ID']}",
                            'image': skin['SkinShop'], 'cost': skin_price})
            if any(x.get('item') == name for x in prices):
                continue
            prices.append({'item': name, 'quantity': 1, 'hidden': False, 'category': [],
                           'billing_methods': [{'name': 'offline', 'type': 'offline',
                               'price': [{'currency': 'HardCurrency', 'price': skin_price}],
                               'replaced_price': []}]})

    def gameplay_rows(name):
        table = gameplay[name]
        return [dict(zip(table['Fields'], row)) for row in table['Rows']]

    weapon_stats = {row['Weapon']: row for row in gameplay_rows('WeaponBakedStats')}
    weapons = []
    for weapon in gameplay_rows('MercsWeapons'):
        if weapon['IsDefault'] == 'YES':
            continue
        stats = weapon_stats[weapon['VanillaWeapon']]
        resources = {key: stats[key] for key in ('WeaponTemplate', 'WeaponTemplateLowPoly',
                                                'WeaponTemplateMenus', 'MenuPicture', 'ChestPicture')}
        if not all(asset(path).is_file() for path in resources.values()):
            raise ValueError(f"Weapon resources missing: {weapon['ID']}")
        merc_id, weapon_id = str(weapon['MercID']), str(weapon['ID'])
        reward = f'MercWeapon_{merc_id}_{weapon_id}'
        entry = {'id': 'local-weapon-' + reward, 'reward': reward, 'kind': 'weapon',
                 'merc': merc_id, 'weapon': weapon_id, 'vanilla': weapon['VanillaWeapon'],
                 'fragments_required': weapon['Fragments'],
                 'title': f"{merc_names[merc_id]} · Arma {weapon['VanillaWeapon']}",
                 'description': 'Incluye el arma completa mostrada. Requiere tener al agente.',
                 'image': stats['MenuPicture'], 'cost': skin_price, 'resources': resources}
        weapons.append(entry)
        bundles.append(entry)

    specs = {row['Id']: row for row in rows('LootCrates')}
    crates = []
    # DailyShop has actual sale prices; LootCrates also contains debug/test prices.
    # Use the daily shop sale table to avoid exposing internal reward-only boxes.
    for offer in rows('DailyShop_Crates'):
        spec = specs.get(offer['Reward'])
        if not spec or spec['ContentTableName'] not in meta or spec['Empty'] == 'YES':
            continue
        if not meta[spec['ContentTableName']]['Rows'] or not asset(spec['ImageShop']).is_file():
            continue
        crates.append({'id': 'local-shop-' + spec['Id'], 'crate': spec['Id'],
                       'title': spec['LocId'], 'image': spec['ImageShop'],
                       'currency': offer['Type'], 'cost': offer['Amount']})
    # Original cosmetic events contain skins plus camos/accessories/signatures.
    # Their remote event prices are unavailable; use the installed cosmetic-box
    # price (Christmas_Camo_Crate) as an explicit local policy.
    cosmetic_cost = specs['Christmas_Camo_Crate']['Cost']
    for index in range(1, 6):
        spec = specs[f'Crate_Event_{index}']
        rewards = rows(spec['ContentTableName'])
        skin_rewards = [r for r in rewards if r.get('Type') == 'MercSkin'
                        and any((r.get(key) or 0) > 0 for key in r if key.startswith('Weight.'))]
        skin_ids = [f"MercSkin_{r['Subtype']}_{r['Subtype2']}" for r in skin_rewards]
        if not skin_ids or not set(skin_ids) <= set(skins):
            raise ValueError(f"Cosmetic crate refers to an unavailable skin: {spec['Id']}")
        if not all(asset(spec[key]).is_file() for key in ('Image', 'ImageShop')):
            raise ValueError(f"Cosmetic crate artwork missing: {spec['Id']}")
        crates.append({'id': 'local-shop-' + spec['Id'], 'crate': spec['Id'],
                       'title': spec['LocId'], 'image': spec['ImageShop'],
                       'currency': 'HardCurrency', 'cost': cosmetic_cost,
                       'skins': skin_ids, 'kind': 'cosmetic'})
    result = {'format': 1, 'skin_price_policy': 'Installed fallback price: 1000 HardCurrency per skin',
              'cosmetic_crate_price_policy': f'Local price: {cosmetic_cost} HardCurrency, based on installed Christmas_Camo_Crate',
              'weapon_price_policy': f'Local price: {skin_price} HardCurrency per complete alternative weapon; remote prices unavailable',
              'sources': {'preconfiguration_sha256': hashlib.sha256(source).hexdigest(),
                          'meta_sha256': hashlib.sha256(meta_path.read_bytes()).hexdigest(),
                          'gameplay_sha256': hashlib.sha256((root / 'research/resolved/Design/MCVS_Gameplay.xlsx').read_bytes()).hexdigest()},
              'skins': skins, 'weapons': weapons, 'prices': prices, 'crates': crates, 'bundles': bundles}
    output = root / 'assets/store/catalog.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Local catalog: {len(skins)} skins, {len(weapons)} alternative weapons, {len(crates)} crates')


if __name__ == '__main__':
    build()
