"""Apply reviewed Lua display literals through the production renderer."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

REVIEW_FILE = 'source/lua_literal_semantic_review.json'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load_reviews(project):
    path = Path(project) / REVIEW_FILE
    if not path.exists():
        return {'reviews': [], 'assets': []}
    data = json.loads(path.read_text(encoding='utf-8'))
    selection = json.loads((Path(project) / 'source/lua_manifest.json').read_text(encoding='utf-8'))['selected']
    by_id = {r['id']: r for r in selection}
    if len(by_id) != len(selection):
        raise ValueError('Duplicate selected Lua literal identity')
    seen_sources, seen_ids = set(), set()
    for entry in data['reviews']:
        source, before, after = entry['source'], entry['before'], entry['after']
        if (not all(isinstance(s, str) and s for s in (source, before, after))
                or source in seen_sources or before == after or '\ufffd' in after or '\0' in after):
            raise ValueError('Invalid or duplicate reviewed Lua source')
        ids = entry['literal_ids']
        expected = {r['id'] for r in selection if r['source'] == source}
        if not expected or len(ids) != len(set(ids)) or set(ids) != expected or seen_ids.intersection(ids):
            raise ValueError('Lua review must cover every selected occurrence of its exact source')
        seen_sources.add(source)
        seen_ids.update(ids)
    wanted_assets = {by_id[i]['asset'] for i in seen_ids}
    assets = {a['asset']: a for a in data['assets']}
    if len(assets) != len(data['assets']) or set(assets) != wanted_assets:
        raise ValueError('Reviewed Lua asset identities changed')
    for asset, entry in assets.items():
        if Path(asset).is_absolute() or '..' in Path(asset).parts or not asset.endswith('.lua'):
            raise ValueError('Invalid reviewed Lua asset path')
        locations = entry['literal_locations']
        expected = {i for i in seen_ids if by_id[i]['asset'] == asset}
        if ({r['id'] for r in locations} != expected or len(locations) != len(expected)
                or len({r['token_index'] for r in locations}) != len(locations)):
            raise ValueError('Reviewed Lua token locations changed')
        if any(by_id[i]['upstream_sha256'] != entry['upstream_sha256'] for i in expected):
            raise ValueError('Reviewed Lua native source identity changed')
    return data


def apply_dictionary_reviews(translated, data):
    result = dict(translated)
    for entry in data['reviews']:
        if result.get(entry['source']) not in (entry['before'], entry['after']):
            raise ValueError('Lua display dictionary changed since review: ' + entry['source'])
        result[entry['source']] = entry['after']
    return result


def current_translations(project, translated):
    return apply_dictionary_reviews(translated, load_reviews(project))


def render_asset(raw, asset, records, translated, hook=None):
    from lua_localization import display_hook_source, quote_lua, render_literals, string_tokens
    rendered, _, untranslated = render_literals(raw, asset, records, translated)
    if untranslated:
        raise ValueError('Untranslated literals in reviewed Lua asset: ' + asset)
    original_tokens = list(string_tokens(raw.decode('utf-8-sig')))
    plain_tokens = list(string_tokens(rendered))
    indexes = {t['start']: i for i, t in enumerate(original_tokens)}
    if not hook:
        return rendered.encode('utf-8'), {r['id']: indexes[r['start']] for r in records}

    # Existing hooks can insert banner-label literals before a reviewed display
    # string. Track its identity through the same pinned hook, rather than match
    # by translated text (which can also occur in an unrelated inserted label).
    markers = {}
    for record in records:
        marker = '__FUJP_REVIEW_LITERAL_' + record['id'] + '__'
        if marker in rendered or marker in markers:
            raise ValueError('Lua review trace marker collision')
        markers[marker] = (record['id'], indexes[record['start']])
    replacements = {index: quote_lua(marker) for marker, (_, index) in markers.items()}
    chunks, cursor = [], 0
    for index, token in enumerate(plain_tokens):
        if index in replacements:
            chunks.extend([rendered[cursor:token['start']], replacements[index]])
            cursor = token['end']
    chunks.append(rendered[cursor:])
    traced = display_hook_source(raw, ''.join(chunks), hook)
    rendered = display_hook_source(raw, rendered, hook)
    chunks, cursor, locations = [], 0, {}
    for index, token in enumerate(string_tokens(traced)):
        if token['source'] in markers:
            identity, original_index = markers[token['source']]
            if identity in locations:
                raise ValueError('Display hook duplicated a reviewed literal')
            locations[identity] = index
            chunks.extend([traced[cursor:token['start']], plain_tokens[original_index]['raw']])
            cursor = token['end']
    chunks.append(traced[cursor:])
    if len(locations) != len(records) or ''.join(chunks) != rendered:
        raise ValueError('Display hook changed reviewed literal identity')
    return rendered.encode('utf-8'), locations


def verify_reviewed_code(data, asset, before_raw, after_raw):
    from lua_localization import string_tokens
    specification = next((a for a in data['assets'] if a['asset'] == asset), None)
    if specification is None:
        raise ValueError('Unreviewed Lua file change: ' + asset)
    if sha(before_raw) != specification['before_sha256'] or sha(after_raw) != specification['after_sha256']:
        raise ValueError('Reviewed Lua generated file hash changed: ' + asset)
    by_id = {i: r for r in data['reviews'] for i in r['literal_ids']}
    allowed = {p['token_index']: by_id[p['id']] for p in specification['literal_locations']}
    old, new = before_raw.decode('utf-8'), after_raw.decode('utf-8')
    old_tokens, new_tokens = list(string_tokens(old)), list(string_tokens(new))
    if len(old_tokens) != len(new_tokens):
        raise ValueError('Reviewed Lua token count changed')
    old_cursor = new_cursor = changes = 0
    for index, (a, b) in enumerate(zip(old_tokens, new_tokens)):
        if old[old_cursor:a['start']] != new[new_cursor:b['start']]:
            raise ValueError('Nonliteral Lua code changed')
        if index in allowed:
            entry = allowed[index]
            if a['source'] != entry['before'] or b['source'] != entry['after']:
                raise ValueError('Reviewed Lua display literal changed')
            changes += 1
        elif a['raw'] != b['raw']:
            raise ValueError('Nonselected Lua literal changed')
        old_cursor, new_cursor = a['end'], b['end']
    if old[old_cursor:] != new[new_cursor:]:
        raise ValueError('Nonliteral trailing Lua code changed')
    if changes != len(allowed):
        raise ValueError('Reviewed Lua location count changed')
    return changes


def plan(project, mod, read_native):
    project, mod = Path(project), Path(mod)
    data = load_reviews(project)
    if not data['reviews']:
        raise ValueError('No reviewed Lua literal changes')
    selected = json.loads((project / 'source/lua_manifest.json').read_text(encoding='utf-8'))['selected']
    hook_file = project / 'source/lua_dynamic_hooks.json'
    hooks = {r['asset']: r for r in json.loads(hook_file.read_text(encoding='utf-8'))['files']} if hook_file.exists() else {}
    dictionary = project / 'source/lua_translations.json'
    current = json.loads(dictionary.read_text(encoding='utf-8'))
    reviewed = apply_dictionary_reviews(current, data)
    baseline = {**current, **{e['source']: e['before'] for e in data['reviews']}}
    outputs, references = {}, []
    for entry in data['assets']:
        asset = entry['asset']
        raw = read_native(asset)
        if raw is None or sha(raw) != entry['upstream_sha256']:
            raise ValueError('Native Lua input changed: ' + asset)
        records = [r for r in selected if r['asset'] == asset]
        before, old_locations = render_asset(raw, asset, records, baseline, hooks.get(asset))
        after, new_locations = render_asset(raw, asset, records, reviewed, hooks.get(asset))
        observed, _ = render_asset(raw, asset, records, current, hooks.get(asset))
        for location in entry['literal_locations']:
            if (old_locations[location['id']] != location['token_index']
                    or new_locations[location['id']] != location['token_index']):
                raise ValueError('Native-to-generated Lua location changed')
        count = verify_reviewed_code(data, asset, before, after)
        actual = (mod / asset).read_bytes()
        if actual not in (before, observed, after):
            raise ValueError('Current Lua file has changes outside the reviewed generation: ' + asset)
        outputs[mod / asset] = after
        references.append(dict(asset=asset, literal_fields=count, before_sha256=sha(before), after_sha256=sha(after)))
    # Write the dictionary last, so interrupted runs can finish the generated files.
    outputs[dictionary] = (json.dumps(reviewed, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    return outputs, references


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--mod', type=Path, required=True)
    parser.add_argument('--upstream', type=Path, required=True, help='Pinned native input files; read only.')
    parser.add_argument('--lua-library', type=Path, action='append')
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if args.report.exists():
        raise SystemExit('Use a fresh report path.')
    outputs, references = plan(args.project, args.mod, lambda asset: (args.upstream / asset).read_bytes())
    from lua_localization import load_lua, run_lua
    syntax = []
    for library in args.lua_library or [None]:
        lua = load_lua(library)
        for path, raw in outputs.items():
            if path.suffix == '.lua':
                run_lua(lua, raw.decode('utf-8'), '@reviewed/' + path.name)
        syntax.append(str(library) if library else 'auto')
    changed = [dict(path=str(p), before_sha256=sha(p.read_bytes()), after_sha256=sha(raw))
               for p, raw in outputs.items() if p.read_bytes() != raw]
    if args.apply:
        for path, raw in outputs.items():
            if path.read_bytes() == raw:
                continue
            temporary = path.with_suffix(path.suffix + '.semantic.tmp')
            temporary.write_bytes(raw)
            temporary.replace(path)
    report = dict(applied=args.apply, reviewed_sources=len(load_reviews(args.project)['reviews']),
                  literal_fields=sum(r['literal_fields'] for r in references), assets=references,
                  files=changed, syntax_libraries=syntax,
                  nonliteral_code_unchanged=True, unselected_literals_unchanged=True,
                  game_launched=False, distribution_created=False)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k not in ('files', 'assets')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
