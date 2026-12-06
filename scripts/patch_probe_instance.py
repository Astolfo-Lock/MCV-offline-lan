"""Give the workspace network probe its own launcher instance name."""
import hashlib
import argparse
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--target', choices=['network-client', 'network-client-two'], default='network-client')
options = parser.parse_args()
original = root / 'client/ModernCombatVersus.exe'
target = root / options.target / 'ModernCombatVersus.exe'
data = original.read_bytes()
before = 'GL_MCVS_UNIQUE_INSTANCE'.encode('utf-16-le')
after = ('GL_MCVS_NETPROBE_SECOND' if options.target == 'network-client-two' else 'GL_MCVS_NETPROBE_CLIENT').encode('utf-16-le')
assert len(before) == len(after)
if data.count(before) != 1:
    raise SystemExit('Expected exactly one launcher instance name')
offset = data.index(before)
patched = data.replace(before, after)
target.write_bytes(patched)
manifest = dict(original_sha256=hashlib.sha256(data).hexdigest(), patched_sha256=hashlib.sha256(patched).hexdigest(),
                file_offset=offset, original_name=before.decode('utf-16-le'), probe_name=after.decode('utf-16-le'),
                scope='workspace ' + options.target + ' executable only; Steam initialization retained')
(root / ('research/' + options.target + '-instance-patch.json')).write_text(json.dumps(manifest, indent=2), encoding='utf-8')
print(json.dumps(manifest))
