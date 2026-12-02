"""Resolve reviewed per-field translations without turning them into global terms."""
import json
from pathlib import Path, PurePosixPath


CATALOGS = ('translated_catalog.jsonl', 'append_translated_catalog.jsonl')


def context_review_mapping(project, catalogs=None):
    from build import check_translation
    project = Path(project)
    path = project / 'source/context_semantic_review.json'
    if not path.exists():
        return {}, {}
    entries = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(entries, list):
        raise ValueError('Context reviews must be a list of exact catalog identities')
    if catalogs is None:
        catalogs = {name: [json.loads(line) for line in (project / 'source' / name).read_text(encoding='utf-8').splitlines()]
                    for name in CATALOGS}
    by_id = {}
    for name, rows in catalogs.items():
        for row in rows:
            by_id.setdefault((name, row['id']), []).append(row)
    by_guard, by_row = {}, {}
    for entry in entries:
        if not isinstance(entry, dict) or entry.get('catalog') not in CATALOGS:
            raise ValueError('Unknown context-review catalog')
        if not all(isinstance(entry.get(key), str) for key in ('id', 'asset', 'path', 'source', 'translation')):
            raise ValueError('Context reviews require exact string identities and translation')
        asset = PurePosixPath(entry['asset'])
        if asset.is_absolute() or '..' in asset.parts or '\\' in entry['asset'] or ':' in entry['asset']:
            raise ValueError('Unsafe context-review asset path')
        if not entry['path'].startswith('/'):
            raise ValueError('Context review requires a JSON pointer')
        key = (entry['catalog'], entry['id'])
        candidates = by_id.get(key, [])
        if len(candidates) != 1 or any(candidates[0][field] != entry[field] for field in ('asset', 'path', 'source')):
            raise ValueError('Context review catalog identity changed: ' + repr(key))
        row = candidates[0]
        if key in by_row:
            raise ValueError('Duplicate context-review catalog identity')
        if check_translation(entry['source'], entry['translation']):
            raise ValueError('Invalid context-reviewed translation: ' + repr(key))
        by_row[key] = entry
        for pointer in row.get('generated_paths') or [row['path']]:
            guard_key = (entry['asset'], pointer, entry['source'])
            if guard_key in by_guard:
                raise ValueError('Ambiguous context-reviewed guard: ' + repr(guard_key))
            by_guard[guard_key] = entry
    return by_guard, by_row
