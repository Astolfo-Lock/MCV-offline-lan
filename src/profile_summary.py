"""Read profile statistics using the original PlayerLevelXP progression."""
from bisect import bisect_right

# MCVS_Meta.xlsx / PlayerLevelXP, original build 1.17.30.
# Source SHA256: 12b6401be59c21d6f5afe2125483c5c11bf12b002c40f53b69df45c957b7cdf6.
# Level is derived by the game and need not be serialized in the save.
LEVEL_XP = (
    0, 200, 400, 700, 1100, 1600, 2200, 2900, 3700, 4600,
    5600, 6700, 7900, 9200, 10600, 12100, 13700, 15400, 17200, 19100,
    21100, 23200, 25400, 27700, 30100, 32600, 35200, 37900, 40700, 43600,
    46600, 49700, 52900, 56200, 59600, 63100, 66700, 70400, 74200, 78100,
    82100, 86200, 90400, 94700, 99100, 103600, 108200, 112900, 117700, 122600,
)


def player_level(player):
    xp = player.get('Xp', 0)
    if type(xp) is not int or xp < 0:
        raise ValueError('Invalid player XP')
    if player.get('PlayerLevelTable', 'PlayerLevelXP') != 'PlayerLevelXP':
        raise ValueError('Unsupported player level table')
    return bisect_right(LEVEL_XP, xp)


def summarize_player(player):
    name, mercs = player.get('PlayerName'), player.get('Mercs')
    if not isinstance(name, str) or not name.strip() or not isinstance(mercs, list):
        raise ValueError('Invalid player profile')
    currencies = player.get('Currencies', {})
    if not isinstance(currencies, dict) or any(type(value) is not int for value in currencies.values()):
        raise ValueError('Invalid player currencies')
    return {'name': name, 'level': player_level(player), 'xp': player.get('Xp', 0),
            'agents': sum(not item['Locked'] for item in mercs),
            'skins': sum(len(item.get('Skins', [])) for item in mercs),
            'currencies': dict(currencies), 'needs_initiation': not bool(player.get('PVPActivated', False))}
