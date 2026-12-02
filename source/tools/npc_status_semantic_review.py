"""Verify reviewed NPC status lookup values without changing keys or NPC code.

These values come from appended status arrays, rather than selected Lua display
literals. Keep their catalog, curated generator and runtime table tied together.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

from append_localization import NPC_SCRIPT, NPC_MARKER, npc_override
from build import check_translation

REVIEW_FILE = 'source/npc_status_semantic_review.json'
STATUS_ASSET = 'npcs/statuses.config'
INSERTION = ('\t-- Localize only the displayed status; unknown values remain unchanged.\n'
             '\tstorage.statusText = fuJapaneseNpcStatuses[storage.statusText] or storage.statusText\n')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def curated_mapping(text):
    """Read only the two literal assignments; never execute the generator."""
    values = {}
    for statement in ast.parse(text).body:
        if not isinstance(statement, ast.Assign):
            continue
        for target in statement.targets:
            if isinstance(target, ast.Name) and target.id in ('STATUS', 'OTHER'):
                if target.id in values:
                    raise ValueError('Duplicate curated NPC mapping assignment')
                values[target.id] = ast.literal_eval(statement.value)
    if set(values) != {'STATUS', 'OTHER'} or not isinstance(values['STATUS'], str) or not isinstance(values['OTHER'], dict):
        raise ValueError('Missing curated NPC mapping literals')
    result = {}
    for line in values['STATUS'].splitlines():
        parts = line.split('\t')
        if len(parts) != 2 or parts[0] in result:
            raise ValueError('Invalid or duplicate curated NPC source')
        result[parts[0]] = parts[1]
    if set(result).intersection(values['OTHER']):
        raise ValueError('Curated NPC source is duplicated in OTHER')
    result.update(values['OTHER'])
    if any(not isinstance(k, str) or not isinstance(v, str) for k, v in result.items()):
        raise ValueError('Invalid curated NPC translation type')
    return result


def load_reviews(project, overlays=None):
    project = Path(project)
    overlays = {Path(p).resolve(): text for p, text in (overlays or {}).items()}
    def text(relative):
        path = project / relative
        return overlays[path.resolve()] if path.resolve() in overlays else path.read_text(encoding='utf-8')
    manifest = project / REVIEW_FILE
    if not manifest.exists() and manifest.resolve() not in overlays:
        return {'reviews': [], 'status_mapping': {}}
    data = json.loads(text(REVIEW_FILE))
    if data.get('version') != 1 or data.get('asset') != NPC_SCRIPT or not data.get('reviews'):
        raise ValueError('Invalid NPC status review manifest')
    for key in ('before_sha256', 'after_sha256', 'upstream_sha256', 'upstream_lf_sha256',
                'generator_before_lf_sha256', 'generator_after_lf_sha256'):
        value = data.get(key)
        if not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value):
            raise ValueError('Invalid NPC status review hash: ' + key)
    rows = [json.loads(line) for line in text('source/append_translated_catalog.jsonl').splitlines()]
    rows = [row for row in rows if row['asset'] == STATUS_ASSET]
    by_source = {row['source']: row for row in rows}
    if not rows or len(by_source) != len(rows):
        raise ValueError('Missing or duplicate NPC status catalog source')
    manual = json.loads(text('source/manual_append.json'))
    curated = curated_mapping(text('tools/curated_append.py'))
    if manual != curated:
        raise ValueError('Curated generator and manual append dictionary differ')
    mapping = {source: row['translation'] for source, row in by_source.items()}
    if any(manual.get(source) != target for source, target in mapping.items()):
        raise ValueError('NPC status catalog and canonical dictionary differ')
    seen = set()
    for entry in data['reviews']:
        source, before, after = entry['source'], entry['before'], entry['after']
        if source in seen or source not in by_source or before == after:
            raise ValueError('Invalid or duplicate NPC status review')
        if not all(isinstance(value, str) and value for value in (source, before, after)) or check_translation(source, after):
            raise ValueError('Invalid reviewed NPC status translation')
        row = by_source[source]
        if (row['id'] != entry['catalog_id'] or row['path'] != entry['path']
                or row.get('strategy') != 'npc_status_lookup' or row.get('generated_paths')
                or row['translation'] != after or row['method'] != 'manual'):
            raise ValueError('Reviewed NPC status catalog identity changed')
        seen.add(source)
    data['status_mapping'] = mapping
    return data


def original_body(raw):
    text = raw.decode('utf-8')
    prefix, separator, body = text.partition('}\n\n')
    if (not separator or not prefix.startswith('-- FU Japanese: exact display-text lookup')
            or body.count(INSERTION) != 1 or body.count(NPC_MARKER) != 1):
        raise ValueError('NPC status display hook changed')
    return body.replace(INSERTION, '', 1)


def verify_reviewed_code(data, before_raw, after_raw):
    if (not data['reviews'] or sha(before_raw) != data['before_sha256']
            or sha(after_raw) != data['after_sha256']):
        raise ValueError('Reviewed NPC generated file hash changed')
    body = original_body(before_raw)
    if sha(body.encode()) != data['upstream_lf_sha256']:
        raise ValueError('NPC original code differs from pinned native source')
    current = data['status_mapping']
    old = dict(current)
    for entry in data['reviews']:
        if current.get(entry['source']) != entry['after']:
            raise ValueError('NPC target differs from exact review')
        old[entry['source']] = entry['before']
    if npc_override(body, old).encode() != before_raw:
        raise ValueError('NPC before table contains unreviewed keys or values')
    if npc_override(body, current).encode() != after_raw:
        raise ValueError('NPC after table or nonlookup code changed')
    return len(data['reviews'])


def verify_native_regeneration(data, native_raw, after_raw):
    normalized = native_raw.decode('utf-8').replace('\r\n', '\n')
    if sha(native_raw) != data['upstream_sha256'] or sha(normalized.encode()) != data['upstream_lf_sha256']:
        raise ValueError('NPC native source changed')
    if npc_override(normalized, data['status_mapping']).encode() != after_raw:
        raise ValueError('NPC regenerated lookup differs from current generated file')
    return True


def verify_canonical_delta(data, before_manual, after_manual, before_generator, after_generator):
    old = json.loads(before_manual)
    new = json.loads(after_manual)
    expected = dict(old)
    expected_generator = before_generator.replace('\r\n', '\n')
    after_generator = after_generator.replace('\r\n', '\n')
    for entry in data['reviews']:
        if old.get(entry['source']) != entry['before']:
            raise ValueError('NPC original canonical target changed')
        expected[entry['source']] = entry['after']
        literal = entry['source'] + '\t' + entry['before']
        if expected_generator.count(literal) != 1:
            raise ValueError('NPC curated review source is missing or duplicated')
        expected_generator = expected_generator.replace(literal, entry['source'] + '\t' + entry['after'], 1)
    if new != expected or curated_mapping(before_generator) != old or curated_mapping(after_generator) != new:
        raise ValueError('Unreviewed canonical NPC dictionary changes')
    if (after_generator != expected_generator
            or sha(before_generator.replace('\r\n', '\n').encode()) != data['generator_before_lf_sha256']
            or sha(after_generator.encode()) != data['generator_after_lf_sha256']):
        raise ValueError('Unreviewed curated NPC generator code changes')
    return True
