"""Read-only local CRM and shop events consumed by the original TS logic."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / 'assets/store/catalog.json'


class LocalStore:
    def __init__(self, path=CATALOG):
        self.catalog = json.loads(Path(path).read_text(encoding='utf-8'))
        if self.catalog['format'] != 1:
            raise ValueError('Unsupported local shop catalog')

    def offers(self, player=None):
        mercs = {merc['Id']: merc for merc in (player or {}).get('Mercs', [])}
        for item in self.catalog['crates'] + self.catalog.get('bundles', []):
            if player is not None and item.get('kind') == 'weapon':
                merc = mercs.get(item['merc'])
                if not merc or merc.get('Locked', True) or item['weapon'] in merc.get('Weapons', []):
                    continue
            yield item

    def configuration(self, player=None):
        ids = [{'id': item['id']} for item in self.offers(player)]
        return {'expiry': (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                'pointcut_actions': [], 'game': {'_ServerConfig': {'default': {}, 'clients': {}}},
                'offline_store': {'prices': deepcopy(self.catalog['prices'])},
                'groupware': {'events': {'advertisement': ids, 'participation': ids}}}

    def events(self, ids, player=None):
        result = []
        for item in self.offers(player):
            if item['id'] not in ids:
                continue
            if 'reward' in item:
                tuning = {'event_type': 'CustomBundleEvent', 'template_version': 0,
                          'title': item['title'], 'description': item.get('description', 'Incluye el aspecto mostrado. Requiere tener al agente.'),
                          'img': item['image'], 'shophub_img': '', 'shophub_title': '',
                          'merc_reward': '', 'cost': item['cost'], 'oldCost': item['cost'],
                          'orderId': len(result), 'permanent': True, 'promo_enabled': False,
                          'limit': 1, 'rewards': [{'item': item['reward'], 'quantity': 1}]}
            else:
                tuning = {'event_type': 'ShopCrateV2Event', 'template_version': 0,
                      'crateId': item['crate'], 'title': item['title'], 'crate_count': 1,
                      'promo_enabled': False, 'visual': item['image'],
                      'prices': [{'cost': item['cost'], 'oldCost': item['cost'],
                                  'currency': item['currency']}]}
            # TimeLimitedEventsComponent.ParseElement accepts private value fields.
            template = {'event_tuning': {key: {'private': 'true', 'value': value}
                                         for key, value in tuning.items()}}
            result.append({'id': item['id'], 'name': item['id'], '_version': 1,
                           'start_date': '2020-01-01T00:00:00Z',
                           'end_date': '2099-01-01T00:00:00Z', '_priority': len(result),
                           '_template': json.dumps(template, separators=(',', ':'))})
        return result
