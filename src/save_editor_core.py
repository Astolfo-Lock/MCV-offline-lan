"""Offline, backed-up editing of player-one agents, inventory and balances."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import uuid
import zlib

from .profile_maintenance import MaintenanceLease


# PlayerProfileComponent.GetCurrency reads these Int32 balances by enum name.
CURRENCY_LABELS = {
    'Credits': 'Créditos',
    'HardCurrency': 'Gemas',
    'VersusCoins': 'Monedas Versus',
    'UpgradeTokens': 'Fichas de mejora',
    'SeasonTickets': 'Tickets de temporada',
}
MAX_CURRENCY = 2_147_483_647
INVENTORY_LABELS = {'Skins': 'Skins', 'Weapons': 'Armas', 'Camos': 'Camuflajes', 'Accessories': 'Camisetas'}


class EditorError(ValueError):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def strict_json(data):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise EditorError('El perfil contiene una clave duplicada; no se modificó.')
            value[key] = item
        return value
    try:
        if len(data) > 16 * 1024 * 1024:
            raise EditorError('El perfil excede el tamaño admitido.')
        return json.loads(data.decode('utf-8-sig'), object_pairs_hook=pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(EditorError('JSON no válido.')))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise EditorError('No se pudo leer el perfil JSON; no se modificó.') from error


def player_data(document):
    try:
        if document['format'] != 1 or document['account'] != 'player-one':
            raise EditorError('El editor admite exclusivamente player-one.')
        profile = document['profile']
        if profile['credential'] != 'fed_id:player-one':
            raise EditorError('La identidad del perfil no coincide.')
        player = profile['_mcvs']['gameProfile']['$default']['/Profile']
        if player['@type'] != 'PlayerProfileComponent' or player['Version'] != 57:
            raise EditorError('Versión de perfil no compatible.')
        mercs = player['Mercs']
        if not isinstance(mercs, list):
            raise EditorError('La lista de agentes no es válida.')
        ids = []
        for merc in mercs:
            if not isinstance(merc, dict) or not isinstance(merc.get('Id'), str) or not isinstance(merc.get('Locked'), bool):
                raise EditorError('Agente no válido; no se modificó el perfil.')
            ids.append(merc['Id'])
        if len(ids) != len(set(ids)):
            raise EditorError('Hay agentes duplicados; no se modificó el perfil.')
        return player
    except (KeyError, TypeError) as error:
        raise EditorError('La estructura del perfil no es compatible.') from error


def load_catalog(path):
    db = strict_json(Path(path).read_bytes())
    def records(name):
        table = db[name]
        return [dict(zip(table['Fields'], row)) for row in table['Rows']]
    weapons = {str(row['MercID']): str(row['ID']) for row in records('MercsWeapons') if row['IsDefault'] == 'YES'}
    catalog = {}
    for row in records('MercsList'):
        agent_id = str(row['Id'])
        if row['IsDisplayed'] == 'YES' and agent_id in weapons:
            catalog[agent_id] = {'name': str(row['MercName']).upper(), 'weapon': weapons[agent_id]}
    if not catalog:
        raise EditorError('No se encontró el catálogo de agentes jugables.')
    return catalog


def currency_balances(player):
    balances = player.get('Currencies')
    if not isinstance(balances, dict):
        raise EditorError('La lista de monedas del perfil no es válida.')
    result = {}
    for key in CURRENCY_LABELS:
        value = balances.get(key, 0)
        if type(value) is not int or not 0 <= value <= MAX_CURRENCY:
            raise EditorError(f'El saldo de {CURRENCY_LABELS[key]} no es válido.')
        result[key] = value
    return result


def load_inventory_catalog(root):
    """Real compatible IDs per agent, limited to installed images/templates."""
    root = Path(root)
    gameplay = strict_json((root / 'research/resolved/Design/MCVS_Gameplay.xlsx').read_bytes())
    meta = strict_json((root / 'research/resolved/Design/MCVS_Meta.xlsx').read_bytes())
    def rows(db, name):
        table = db[name]
        return [dict(zip(table['Fields'], row)) for row in table['Rows']]
    def installed(path):
        return isinstance(path, str) and bool(path) and (root / 'client/Data' / f'{zlib.crc32(path.encode())}.f').is_file()
    try:
        agents = load_catalog(root / 'research/resolved/Design/MCVS_Gameplay.xlsx')
        result = {key: {field: [] for field in INVENTORY_LABELS} for key in agents}
        stats = {row['Weapon']: row for row in rows(gameplay, 'WeaponBakedStats')}
        for weapon in rows(gameplay, 'MercsWeapons'):
            agent_id = str(weapon['MercID'])
            if agent_id not in result:
                continue
            spec = stats[weapon['VanillaWeapon']]
            if all(installed(spec[key]) for key in ('WeaponTemplate', 'WeaponTemplateLowPoly', 'WeaponTemplateMenus', 'MenuPicture')):
                result[agent_id]['Weapons'].append(str(weapon['ID']))
        for mapping in rows(meta, 'SkinsListPerMerc'):
            agent_id = str(mapping['MercId'])
            if agent_id not in result:
                continue
            for skin in rows(meta, mapping['SkinsTableName']):
                if all(installed(skin[key]) for key in ('SkinImg', 'SkinShop', 'SkinInventory')):
                    result[agent_id]['Skins'].append(str(skin['ID']))
        camos = {row['WeaponId']: row['SkinsTableName'] for row in rows(meta, 'CamosListPerWeapon')}
        for agent in rows(gameplay, 'MercsList'):
            agent_id = str(agent['Id'])
            if agent_id in result and agent['VanillaWeapon'] in camos:
                result[agent_id]['Camos'] = [str(camo['ID']) for camo in rows(meta, camos[agent['VanillaWeapon']])
                                             if installed(camo['Thumbnail'])]
        for accessory in rows(meta, 'MercAccessories'):
            if (not str(accessory['Template']).startswith('Templates/Accessories/Jersey/')
                    or not installed(accessory['Template']) or not installed(accessory['Thumbnail'])):
                continue
            for agent_id in result:
                if accessory.get('MercId') is None or str(accessory['MercId']) == agent_id:
                    result[agent_id]['Accessories'].append(str(accessory['Id']))
        for categories in result.values():
            for field, ids in categories.items():
                categories[field] = list(dict.fromkeys(ids))
        return result
    except (KeyError, TypeError, ValueError) as error:
        raise EditorError('El catálogo de inventario no es compatible; no se modificó el perfil.') from error


def inventory_plan(player, catalog, categories):
    if not isinstance(categories, (set, frozenset, list, tuple)) or any(not isinstance(key, str) or key not in INVENTORY_LABELS for key in categories):
        raise EditorError('Selección de inventario no válida.')
    plan = {}
    for merc in player['Mercs']:
        if merc['Id'] not in catalog:
            continue
        additions = {}
        for field in set(categories):
            owned = merc.get(field, [])
            if not isinstance(owned, list) or any(not isinstance(item, str) for item in owned):
                raise EditorError(f'La lista de {INVENTORY_LABELS[field]} del agente {merc["Id"]} no es válida.')
            additions[field] = [item for item in catalog[merc['Id']][field] if item not in owned]
        plan[merc['Id']] = additions
    return plan


def service_status(root, action='Status'):
    result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                             str(Path(root) / 'scripts/Profile-EditorServices.ps1'), '-Action', action],
                            capture_output=True, text=True, encoding='utf-8', errors='replace',
                            timeout=40, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        # PowerShell diagnostics contain no account data, but use a bounded UI error.
        raise EditorError(result.stderr.strip()[:600] or 'No se pudieron comprobar los procesos propios.')
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise EditorError('No se pudo comprobar el estado del juego y del servidor.') from error


class EditorSession:
    def __init__(self, root, status_reader=None):
        self.root = Path(root).resolve()
        self.path = self.root / 'research/runtime/profiles/player-one.json'
        self.backups = self.root / 'research/backups/save-editor'
        self.lock_path = self.root / 'research/runtime/profile-maintenance.lock'
        self.status_reader = status_reader or (lambda: service_status(self.root))
        self.catalog = load_catalog(self.root / 'research/resolved/Design/MCVS_Gameplay.xlsx')
        self.document = None
        self.source_hash = None
        self.initial_backup = None
        self._inventory_catalog = None

    def inventory_catalog(self):
        if self._inventory_catalog is None:
            self._inventory_catalog = load_inventory_catalog(self.root)
        return self._inventory_catalog

    def inventory_preview(self, categories):
        if self.document is None:
            raise EditorError('Carga primero el perfil.')
        plan = inventory_plan(player_data(self.document), self.inventory_catalog(), categories)
        return {field: sum(len(items.get(field, [])) for items in plan.values()) for field in categories}

    def _offline(self):
        status = self.status_reader()
        if status.get('clients'):
            raise EditorError('Cierra las ventanas del juego antes de editar. Sus resultados deben guardarse primero.')
        if status.get('host_running') or status.get('bootstrap_running') or status.get('untracked_ports'):
            raise EditorError('Detén el host y el backend antes de editar para que sus copias en memoria no sobrescriban los cambios.')

    def _safe_path(self, path):
        path = Path(path)
        if path.is_symlink() or not path.resolve().is_relative_to(self.root):
            raise EditorError('La ruta debe permanecer dentro de este proyecto.')
        return path

    def _backup(self, raw, reason):
        self._safe_path(self.backups)
        self.backups.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        name = f'player-one-{stamp}-{reason}-{uuid.uuid4().hex[:8]}.json'
        target = self.backups / name
        with target.open('xb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        if target.read_bytes() != raw:
            raise EditorError('Falló la verificación de la copia de seguridad; no se modificó el perfil.')
        metadata = {'account': 'player-one', 'created_utc': datetime.now(timezone.utc).isoformat(),
                    'sha256': sha(raw), 'bytes': len(raw), 'reason': reason}
        with target.with_suffix('.meta.json').open('x', encoding='utf-8') as stream:
            json.dump(metadata, stream, indent=2)
        return target

    def load(self):
        with MaintenanceLease(self.lock_path):
            self._offline()
            raw = self._safe_path(self.path).read_bytes()
            document = strict_json(raw)
            currency_balances(player_data(document))
            if self.initial_backup is None:
                self.initial_backup = self._backup(raw, 'original')
            self.document, self.source_hash = document, sha(raw)
        return deepcopy(self.document)

    def _current(self):
        raw = self._safe_path(self.path).read_bytes()
        if sha(raw) != self.source_hash:
            raise EditorError('El perfil cambió desde que lo cargaste. Vuelve a cargarlo antes de guardar.')
        return raw

    def _write(self, raw):
        tmp = None
        try:
            with tempfile.NamedTemporaryFile('wb', dir=self.path.parent, prefix='player-one.editor-', suffix='.tmp', delete=False) as stream:
                tmp = Path(stream.name)
                stream.write(raw); stream.flush(); os.fsync(stream.fileno())
            self._current()
            os.replace(tmp, self.path)
            tmp = None
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        self.document = strict_json(raw)
        self.source_hash = sha(raw)

    def save_agents(self, availability):
        return self.save_changes(availability)

    def save_changes(self, availability, currencies=None, unlock_categories=()):
        if self.document is None:
            raise EditorError('Carga primero el perfil.')
        if set(availability) - set(self.catalog) or any(not isinstance(value, bool) for value in availability.values()):
            raise EditorError('Selección de agentes no válida.')
        edited = deepcopy(self.document)
        player = player_data(edited)
        indexed = {merc['Id']: merc for merc in player['Mercs']}
        if set(availability) - set(indexed):
            raise EditorError('Faltan agentes en este perfil; no se crearán entradas incompletas.')
        for agent_id, available in availability.items():
            indexed[agent_id]['Locked'] = not available
        if not any(not merc['Locked'] and merc['Id'] in self.catalog for merc in player['Mercs']):
            raise EditorError('Debes dejar al menos un agente disponible.')
        if unlock_categories:
            plan = inventory_plan(player, self.inventory_catalog(), unlock_categories)
            for agent_id, categories in plan.items():
                for field, additions in categories.items():
                    if additions:
                        indexed[agent_id].setdefault(field, []).extend(additions)
        elif not isinstance(unlock_categories, (set, frozenset, list, tuple)):
            raise EditorError('Selección de inventario no válida.')
        if currencies is not None:
            if not isinstance(currencies, dict) or set(currencies) - set(CURRENCY_LABELS):
                raise EditorError('Selección de monedas no válida.')
            balances = currency_balances(player)
            for key, value in currencies.items():
                if type(value) is not int or not 0 <= value <= MAX_CURRENCY:
                    raise EditorError(f'Usa un entero entre 0 y {MAX_CURRENCY} para {CURRENCY_LABELS[key]}.')
                # Do not create absent, zero-valued entries on an unchanged save.
                if value != balances[key]:
                    player['Currencies'][key] = value
        # Preserve progression, gear, identity and currency analytics/history.
        if edited == self.document:
            return None
        raw = json.dumps(edited, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
        with MaintenanceLease(self.lock_path):
            self._offline()
            before = self._current()
            backup = self._backup(before, 'before-save')
            self._write(raw)
        return backup

    def list_backups(self):
        self._safe_path(self.backups)
        return sorted((p.name for p in self.backups.glob('player-one-*.json') if not p.name.endswith('.meta.json')), reverse=True)

    def restore(self, name):
        if Path(name).name != name or name not in self.list_backups():
            raise EditorError('Selecciona una copia creada por este editor.')
        with MaintenanceLease(self.lock_path):
            self._offline()
            raw = self._safe_path(self.backups / name).read_bytes()
            metadata = strict_json((self.backups / name).with_suffix('.meta.json').read_bytes())
            if metadata.get('sha256') != sha(raw) or metadata.get('account') != 'player-one':
                raise EditorError('La copia no coincide con su hash; no se restauró.')
            currency_balances(player_data(strict_json(raw)))
            before = self._current()
            rescue = self._backup(before, 'before-restore')
            self._write(raw)  # Exact original bytes, including casing and metadata.
        return rescue
