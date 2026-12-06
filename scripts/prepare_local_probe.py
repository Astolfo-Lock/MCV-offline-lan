"""Reversible data changes in the workspace client only; not a finished offline mode."""
import hashlib
import json
from pathlib import Path
import shutil
import zlib

root = Path(__file__).resolve().parents[1]
data = root / "client/Data"
backup = root / "research/backups"
backup.mkdir(parents=True, exist_ok=True)
logical_path = "DefaultProfile.tx"
filename = str(zlib.crc32(logical_path.encode("utf-8"))) + ".f"
target = data / filename
original = backup / (filename + ".original")
if not original.exists():
    shutil.copy2(target, original)
profile = json.loads((root / "research/resolved" / logical_path).read_text(encoding="utf-8-sig"))
profile["$default"]["/Profile"]["Version"] = 57
profile["$default"]["/Profile"]["GameVersion"] = "1.17.30"
target.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
record = {
    "status": "experimental-runtime-acceptance-pending",
    "logical_path": logical_path,
    "target": str(target),
    "backup": str(original),
    "original_sha256": hashlib.sha256(original.read_bytes()).hexdigest(),
    "patched_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
    "changes": {"/Profile.Version": 57, "/Profile.GameVersion": "1.17.30"},
    "encoding": "plain-json",
}
(root / "research/local-probe-patch.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
print(json.dumps(record, indent=2))
