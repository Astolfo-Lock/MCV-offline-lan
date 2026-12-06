"""Conservative inferred GCBF + raw LZ4 decoder. Never executes game code.

Header field interpretation is an inference validated against boundaries, exact
decompressed lengths and JSON parsing. Hash fields are retained but not verified.
"""
import argparse
import collections
import hashlib
import json
import struct
from pathlib import Path

def lz4(data, expected):
    pos = 0
    out = bytearray()
    while pos < len(data):
        token = data[pos]
        pos += 1
        literal = token >> 4
        if literal == 15:
            while True:
                v = data[pos]; pos += 1; literal += v
                if v != 255: break
        if pos + literal > len(data): raise ValueError('literal beyond payload')
        out.extend(data[pos:pos + literal]); pos += literal
        if pos == len(data): break
        distance = struct.unpack_from('<H', data, pos)[0]; pos += 2
        if not 0 < distance <= len(out): raise ValueError('invalid match distance')
        length = token & 15
        if length == 15:
            while True:
                v = data[pos]; pos += 1; length += v
                if v != 255: break
        length += 4
        pattern = bytes(out[-distance:])
        out.extend((pattern * ((length + distance - 1) // distance))[:length])
        if len(out) > expected: raise ValueError('decompression beyond declared size')
    if len(out) != expected: raise ValueError('decompressed length mismatch')
    return bytes(out)

def decode(data):
    if data[:4] != b'GCBF': raise ValueError('not GCBF')
    n = struct.unpack_from('<I', data, 4)[0]
    if not 2 <= n <= 200000: raise ValueError('invalid table count')
    pairs = [struct.unpack_from('<II', data, 8 + i * 8) for i in range(n)]
    if pairs[0] != (0, 8 + n * 8) or pairs[-1][1] != len(data): raise ValueError('table boundary mismatch')
    out = bytearray()
    for i, ((u, c), (un, cn)) in enumerate(zip(pairs, pairs[1:])):
        if u != len(out) or not c < cn <= len(data): raise ValueError('block boundary mismatch')
        if data[c:c+8] != b'padA 4zL': raise ValueError('unsupported block signature')
        packed, unpacked = struct.unpack_from('<II', data, c + 8)
        if c + 36 + packed != cn or unpacked != un - u: raise ValueError('block length mismatch')
        out.extend(lz4(data[c+36:cn], unpacked))
    return bytes(out)

def encode_gcbf_literal(payload, *, opaque_header_u64):
    """Encode one literal-only LZ4 block with an explicitly supplied opaque field.

    Verified for this module's decoder only. Runtime validity is UNKNOWN: the
    64-bit header field has not been identified and might be checked by the
    game. Caller must choose it explicitly; retaining a source field is not
    evidence that a changed payload will be accepted.
    """
    size = len(payload)
    if size >= 1 << 32 or not 0 <= opaque_header_u64 < 1 << 64:
        raise ValueError('GCBF encoder field overflow')
    packed = bytearray([min(size, 15) << 4])
    if size >= 15:
        remaining = size - 15
        while remaining >= 255:
            packed.append(255); remaining -= 255
        packed.append(remaining)
    packed.extend(payload)
    total = 24 + 36 + len(packed)
    if total >= 1 << 32: raise ValueError('GCBF encoded size overflow')
    table = b'GCBF' + struct.pack('<5I', 2, 0, 24, size, total)
    block = b'padA 4zL' + struct.pack('<IIQIII', len(packed), size, opaque_header_u64, size, 0, 0)
    result = table + block + packed
    if decode(result) != payload: raise ValueError('GCBF encoder roundtrip failure')
    return bytes(result)

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--max-size', type=int, default=512000)
    parser.add_argument('--json-only', action='store_true')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    stats = collections.Counter()
    records = []
    for p in sorted(args.root.iterdir()):
        if not p.is_file() or p.stat().st_size > args.max_size: continue
        with p.open('rb') as f:
            if f.read(4) != b'GCBF': continue
        b = p.read_bytes()
        if args.json_only:
            try:
                first = struct.unpack_from('<I', b, 12)[0] + 36
                token = b[first]; first += 1
                if token >> 4 == 15:
                    while b[first] == 255: first += 1
                    first += 1
                if not b[first:first+32].lstrip().startswith((b'{', b'[', b'\xef\xbb\xbf')):
                    stats['non_json_initial_literal_skipped'] += 1
                    continue
            except (IndexError, struct.error):
                stats['sniff_error'] += 1
                continue
        try:
            d = decode(b)
            stats['decoded'] += 1
        except (ValueError, IndexError, struct.error) as e:
            stats['decode_errors'] += 1
            records.append({'path': str(p), 'error': str(e)})
            continue
        stats['payload_magic_' + repr(d[:4])] += 1
        if d.lstrip().startswith((b'{', b'[')):
            try:
                obj = json.loads(d.decode('utf-8-sig'))
            except (UnicodeError, ValueError):
                stats['json_like_unparsed'] += 1
                continue
            stats['json_parsed'] += 1
            target = args.out / (p.name + '.json')
            target.write_bytes(d)
            records.append({'path': str(p), 'sha256': hashlib.sha256(b).hexdigest(), 'decoded_sha256': hashlib.sha256(d).hexdigest(), 'decoded_bytes': len(d), 'json_file': str(target), 'top_keys': list(obj)[:30] if isinstance(obj, dict) else None})
    result = {'scope': {'root': str(args.root), 'max_packed_size': args.max_size, 'json_only_initial_literal_filter': args.json_only, 'codec': 'inferred GCBF/raw LZ4, only padA 4zL blocks'}, 'stats': dict(stats), 'records': records}
    (args.out / 'gcbf-summary.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps({'scope': result['scope'], 'stats': result['stats'], 'records': len(records)}, indent=2))
