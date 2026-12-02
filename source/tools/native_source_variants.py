"""Generate exact, explicitly reviewed line-ending or ASCII letter-case guards.

The manifest contains source identities, never a second Japanese dictionary.
Do not infer variants from arbitrary text or loosen existing source tests.
"""
import json
from pathlib import Path, PurePosixPath
import re


def load_variants(project, manual, catalog_rows, document_override=None):
    path = Path(project) / 'source/native_source_variants.json'
    if document_override is None and not path.exists():
        return []
    document = document_override if document_override is not None else json.loads(path.read_text(encoding='utf-8'))
    if document.get('version') != 1 or not isinstance(document.get('entries'), list):
        raise ValueError('Invalid native source variant manifest')
    rows = {row['id']: row for row in catalog_rows}
    seen = set()
    for entry in document['entries']:
        row = rows.get(entry['catalog_id'])
        if row is None or any(row[key] != entry[other] for key, other in [
                ('asset', 'asset'), ('path', 'path'), ('source', 'canonical_source')]):
            raise ValueError('Native source variant catalog identity changed')
        asset, pointer = entry['asset'], entry['path']
        if (PurePosixPath(asset).is_absolute() or '..' in PurePosixPath(asset).parts
                or '\\' in asset or not pointer.startswith('/')):
            raise ValueError('Invalid native source variant path')
        source, canonical = entry['native_source'], entry['canonical_source']
        kind = entry.get('variant_kind', 'line_endings')
        if kind == 'line_endings':
            if (not isinstance(source, str) or '\r' in canonical or '\r\n' not in source
                    or source.replace('\r\n', '\n') != canonical):
                raise ValueError('Native source variant must differ only by LF/CRLF')
        elif kind == 'letter_case':
            if (not isinstance(source, str) or source == canonical or len(source) != len(canonical)
                    or not all(a == b or (a.isascii() and b.isascii() and a.isalpha()
                               and b.isalpha() and a.lower() == b.lower()) for a, b in zip(source, canonical))):
                raise ValueError('Native letter-case variant must differ only in ASCII letter case')
        else:
            raise ValueError('Unknown native source variant kind')
        if canonical not in manual:
            raise ValueError('Native source variant has no current translation review')
        if not re.fullmatch('[0-9a-f]{64}', entry.get('native_asset_sha256', '')):
            raise ValueError('Native source variant needs a pinned asset hash')
        patch_hash = entry.get('native_patch_sha256')
        if patch_hash is not None and not re.fullmatch('[0-9a-f]{64}', patch_hash):
            raise ValueError('Invalid native source patch hash')
        key = (asset, pointer, source)
        if key in seen:
            raise ValueError('Duplicate native source variant')
        seen.add(key)
    return document['entries']


def guarded_group(entry, manual):
    return [
        {'op': 'test', 'path': entry['path'], 'value': entry['native_source']},
        {'op': 'replace', 'path': entry['path'], 'value': manual[entry['canonical_source']]},
    ]


def add_variant_groups(document, entries, manual):
    from semantic_overrides import groups
    from build import check_translation
    added = 0
    for entry in entries:
        def matching(source):
            return [group for group in groups(document)
                    if any(op['op'] == 'test' and op.get('path') == entry['path']
                           and op.get('value') == source for op in group)]
        originals = matching(entry['canonical_source'])
        if len(originals) != 1 or sum(op['op'] == 'replace' and op['path'] == entry['path']
                                      for op in originals[0]) != 1:
            raise ValueError('Native source variant needs exactly one canonical guard')
        expected = guarded_group(entry, manual)
        if check_translation(entry['native_source'], expected[1]['value']):
            raise ValueError('Invalid native source variant translation')
        existing = matching(entry['native_source'])
        if existing:
            if existing != [expected]:
                raise ValueError('Native source variant guard is ambiguous or modified')
            continue
        if document and all(isinstance(op, dict) and 'op' in op for op in document):
            document = [document]
        document.append(expected)
        added += 1
    return document, added
