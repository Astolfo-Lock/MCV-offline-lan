"""Host-only map settings and one map assignment per shared gameplay room."""
import json
from pathlib import Path

if __package__:
    from .local_accounts import atomic_json_write
else:
    from local_accounts import atomic_json_write

ROOT = Path(__file__).resolve().parents[1]


def load_maps(root=ROOT, check_files=True):
    root = Path(root)
    document = json.loads((root / 'assets/maps/catalog.json').read_text(encoding='utf-8'))
    maps = {}
    for item in document['maps']:
        if check_files and not all((root / folder / 'Data' / item['level_file']).is_file()
                                   for folder in ('client', 'host')):
            continue
        maps[item['id']] = item
    if not maps or 'Port' not in maps:
        raise ValueError('No se encontró el catálogo de mapas PVP instalados.')
    return maps


def read_settings(root, maps):
    path = Path(root) / 'research/runtime/map-rotation.json'
    settings = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
        'format': 1, 'automatic': False, 'manual_map': 'Port'}
    if (not isinstance(settings, dict) or set(settings) != {'format', 'automatic', 'manual_map'}
            or type(settings['format']) is not int or settings['format'] != 1
            or type(settings['automatic']) is not bool or not isinstance(settings['manual_map'], str)
            or settings['manual_map'] not in maps):
        raise ValueError('La configuración de rotación no es válida. Selecciona un mapa instalado.')
    return settings


def save_settings(root, automatic, manual_map):
    maps = load_maps(root)
    if type(automatic) is not bool or manual_map not in maps:
        raise ValueError('Selecciona un mapa instalado y un modo de rotación válido.')
    atomic_json_write(Path(root) / 'research/runtime/map-rotation.json',
                      {'format': 1, 'automatic': automatic, 'manual_map': manual_map})


def read_state(root, maps):
    path = Path(root) / 'research/runtime/map-rotation-state.json'
    state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
        'format': 1, 'current_map': None, 'last_map': None, 'room_id': None}
    if (not isinstance(state, dict) or set(state) != {'format', 'current_map', 'last_map', 'room_id'}
            or type(state['format']) is not int or state['format'] != 1
            or any(state[key] is not None and (not isinstance(state[key], str) or state[key] not in maps)
                   for key in ('current_map', 'last_map'))
            or (state['room_id'] is not None and (not isinstance(state['room_id'], str) or not state['room_id']))):
        raise ValueError('No se pudo leer el estado de la rotación de mapas.')
    return state


def next_map(settings, last_map, maps):
    if not settings['automatic'] or last_map not in maps:
        return settings['manual_map']
    order = list(maps)
    return order[(order.index(last_map) + 1) % len(order)]


class MapRotation:
    def __init__(self, root=None):
        # None isolates HTTP tests from the real host settings and runtime files.
        self.root = Path(root) if root is not None else None
        self.maps = load_maps(self.root or ROOT, check_files=self.root is not None)
        self.state = read_state(self.root, self.maps) if self.root else {
            'format': 1, 'current_map': None, 'last_map': None, 'room_id': None}
        settings = self.settings()
        self.current_map = self.state['current_map'] or settings['manual_map']
        self.pending = False

    def settings(self):
        return read_settings(self.root, self.maps) if self.root else {
            'format': 1, 'automatic': False, 'manual_map': 'Port'}

    @property
    def level(self):
        return self.maps[self.current_map]['level']

    def prepare_new_room(self):
        # The native Finder and Controller ask for configuration independently.
        # Publish one stable level before QuickLaunch, and retain it on failure.
        if not self.pending:
            self.current_map = next_map(self.settings(), self.state['last_map'], self.maps)
            self.pending = True

    def commit_room(self, room_id):
        if not self.pending:
            return
        state = {'format': 1, 'current_map': self.current_map,
                 'last_map': self.current_map, 'room_id': room_id}
        if self.root:
            atomic_json_write(self.root / 'research/runtime/map-rotation-state.json', state)
        self.state = state
        self.pending = False
