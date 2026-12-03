"""Apply current reviewed translations after immutable historical followup payloads.

Old LF/CRLF/explicitly allowlisted whitespace variants keep their source guards
but receive the same current Japanese. Historical payloads and hashes stay intact.
Declared letter-case variants are scoped to their exact asset and pointer too.
"""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from context_semantic_overrides import context_review_mapping


def normal(value):
    return value.replace('\r\n', '\n').replace('\r', '')


def review_mapping(project, manual_override=None):
    project = Path(project)
    path = project / 'source/manual_semantic_review.json'
    manual = manual_override if manual_override is not None else (json.loads(path.read_text(encoding='utf-8')) if path.exists() else {})
    aliases = {}
    def add(source, canonical):
        key = normal(source)
        if key in aliases and manual[aliases[key]] != manual[canonical]:
            raise ValueError('Conflicting reviewed whitespace aliases: ' + repr((source, aliases[key], canonical))[:1000])
        aliases[key] = canonical
    for english in manual:
        add(english, english)
    manifest_path = project / 'source/followup_022_manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {}
    for entry in manifest.get('patch_translations', []):
        # A current explicit review of this exact source outranks its historical
        # alias; the two Japanese versions may differ only in punctuation.
        if normal(entry['source']) in aliases:
            continue
        canonical = aliases.get(normal(entry['canonical_source']))
        if canonical:
            add(entry['source'], canonical)
    return manual, aliases


def groups(document):
    if not isinstance(document, list):
        return
    if document and all(isinstance(op, dict) and 'op' in op for op in document):
        yield document
    else:
        for child in document:
            yield from groups(child)


def plan(project, mod, overlays=None, update_build_reports=False, only_assets=None):
    from build import check_translation
    project, mod = Path(project), Path(mod)
    overlays = {path.resolve(): text for path, text in (overlays or {}).items()}
    def text(path):
        return overlays[path.resolve()] if path.resolve() in overlays else path.read_text(encoding='utf-8')
    manual_path = project / 'source/manual_semantic_review.json'
    override = json.loads(text(manual_path)) if manual_path.resolve() in overlays else None
    manual, aliases = review_mapping(project, override)
    if (not manual and not (project / 'source/context_semantic_review.json').exists()
            and not (project / 'source/native_translation_branches.json').exists()):
        return {}, dict(reviewed_sources=0, changed_operations=0, changed_files=0)
    catalog_paths = [project / 'source' / name for name in ('translated_catalog.jsonl', 'append_translated_catalog.jsonl')]
    catalogs = {path: [json.loads(line) for line in text(path).splitlines()] for path in catalog_paths}
    from native_source_variants import load_variants, add_variant_groups
    variants_path = project / 'source/native_source_variants.json'
    variants_override = json.loads(text(variants_path)) if variants_path.resolve() in overlays else None
    native_variants = load_variants(project, manual, [row for rows in catalogs.values() for row in rows], variants_override)
    native_variant_sources = {(entry['asset'], entry['path'], entry['native_source']): entry['canonical_source']
                              for entry in native_variants}
    from native_translation_branches import load_branches, apply_branches
    native_branches = load_branches(project, [row for rows in catalogs.values() for row in rows])
    contextual, contextual_rows = context_review_mapping(project, {path.name: rows for path, rows in catalogs.items()})
    assets = {r['asset'] for rows in catalogs.values() for r in rows if r['source'] in manual}
    assets.update(key[0] for key in contextual)
    assets.update(entry['asset'] for entry in native_branches)
    if only_assets is not None:
        only_assets = set(only_assets)
        assets.intersection_update(only_assets)
    required = set(manual) if only_assets is None else {
        aliases[normal(r['source'])] for rows in catalogs.values() for r in rows
        if r['asset'] in assets and normal(r['source']) in aliases}
    required_contexts = {key for key in contextual if key[0] in assets}
    required_fields = {
        (row['asset'], pointer, aliases[normal(row['source'])])
        for rows in catalogs.values() for row in rows
        if row['asset'] in assets and normal(row['source']) in aliases
        for pointer in (row.get('generated_paths') or [row['path']])
    }
    outputs = {}
    changed_operations = 0
    seen = set()
    seen_fields = set()
    seen_contexts = Counter()
    contextual_changes = 0
    added_native_variants = 0
    added_native_branches = updated_native_branches = 0
    for asset in sorted(assets):
        path = mod / (asset + '.patch')
        document = json.loads(text(path))
        changed = False
        for group in groups(document):
            for guard in group:
                if guard['op'] != 'test' or not isinstance(guard.get('value'), str):
                    continue
                context_key = (asset, guard['path'], guard['value'])
                canonical = native_variant_sources.get(context_key, aliases.get(normal(guard['value'])))
                context = contextual.get(context_key)
                if canonical is None and context is None:
                    continue
                matches = [op for op in group if op['op']=='replace' and op['path']==guard['path']]
                if len(matches) != 1:
                    raise ValueError('Ambiguous reviewed guard: ' + str(path) + guard['path'])
                target = context['translation'] if context else manual[canonical]
                problems = check_translation(guard['value'], target)
                if problems:
                    raise ValueError('Invalid reviewed variant: ' + repr((path, problems)))
                if canonical is not None:
                    seen.add(canonical)
                    if not guard.get('inverse'):
                        seen_fields.add((asset, guard['path'], canonical))
                if context:
                    seen_contexts[context_key] += 1
                if matches[0].get('value') != target:
                    matches[0]['value'] = target
                    changed = True
                    changed_operations += 1
                    contextual_changes += int(context is not None)
        document, added = add_variant_groups(document, [entry for entry in native_variants if entry['asset'] == asset], manual)
        added_native_variants += added
        changed_operations += added
        document, branch_added, branch_updated = apply_branches(
            document, [entry for entry in native_branches if entry['asset'] == asset])
        added_native_branches += branch_added
        updated_native_branches += branch_updated
        changed_operations += branch_added + branch_updated
        if changed or added or branch_added or branch_updated:
            outputs[path] = json.dumps(document, ensure_ascii=False, indent=2) + '\n'
    if not required <= seen:
        raise ValueError('A reviewed source was not found in generated guards: ' + repr(required-seen))
    if not required_fields <= seen_fields:
        missing = sorted({asset + ':' + pointer for asset, pointer, _ in required_fields-seen_fields})
        raise ValueError('Expected a reviewed guard for every catalog field: ' + repr(missing[:5]))
    if any(seen_contexts[key] != 1 for key in required_contexts):
        raise ValueError('Expected exactly one guard for every context-reviewed pointer')
    dictionary_fields = 0
    dictionary_paths = []
    for asset in ('fujp/species_display.config', 'fujp/guide_display.config'):
        if only_assets is not None:
            continue  # Partial builders regenerate patch assets, not runtime dictionaries.
        path = mod / asset
        if not path.exists() and path.resolve() not in overlays:
            continue
        document = json.loads(text(path))
        changes = [0]
        def update_pairs(value):
            if isinstance(value, dict):
                if isinstance(value.get('source'), str) and isinstance(value.get('translation'), str):
                    canonical = aliases.get(normal(value['source']))
                    if canonical and value['translation'] != manual[canonical]:
                        problems = check_translation(value['source'], manual[canonical])
                        if problems:
                            raise ValueError('Invalid reviewed runtime dictionary: ' + repr((asset, problems)))
                        value['translation'] = manual[canonical]
                        changes[0] += 1
                for child in value.values():
                    update_pairs(child)
            elif isinstance(value, list):
                for child in value:
                    update_pairs(child)
        update_pairs(document)
        if changes[0]:
            outputs[path] = json.dumps(document, ensure_ascii=False, indent=2) + '\n'
            dictionary_paths.append(path)
            dictionary_fields += changes[0]
    for path, rows in catalogs.items():
        changed = False
        for row in rows:
            if only_assets is not None and row['asset'] not in only_assets:
                continue
            context = contextual_rows.get((path.name, row['id']))
            target = context['translation'] if context else manual.get(row['source'])
            if target is not None and (row['translation'] != target or row['method'] != 'manual'):
                row['translation'], row['method'] = target, 'manual'
                changed = True
        if changed:
            outputs[path] = ''.join(json.dumps(row, ensure_ascii=False)+'\n' for row in rows)
    # Only a fresh full build refreshes its freshly generated validation report.
    # An in-place review keeps historical release evidence unchanged.
    if update_build_reports and dictionary_paths:
        report_path = project / 'reports/lua_validation.json'
        report = json.loads(text(report_path))
        for entry in report['support_assets']:
            path = mod / entry['asset']
            if path in dictionary_paths:
                entry['semantic_review_baseline_sha256'] = entry['sha256']
                entry['sha256'] = hashlib.sha256(outputs[path].encode('utf-8')).hexdigest()
        outputs[report_path] = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    return outputs, dict(reviewed_sources=len(required), reviewed_catalog_fields=len(required_fields),
                changed_operations=changed_operations, changed_files=len(outputs),
                context_reviewed_fields=sum(entry['asset'] in assets for entry in contextual_rows.values()),
                context_changed_operations=contextual_changes, only_assets=sorted(only_assets) if only_assets is not None else None,
                runtime_dictionary_fields=dictionary_fields,
                added_native_source_variants=added_native_variants,
                added_native_translation_branches=added_native_branches,
                updated_native_translation_branches=updated_native_branches,
                scope='Current semantic overrides applied after historical followup assets, including explicitly known source variants.')


def apply(project, mod, update_build_reports=False, only_assets=None):
    outputs, report = plan(project, mod, update_build_reports=update_build_reports, only_assets=only_assets)
    # All checks finish before any write.
    for path, text in outputs.items():
        path.write_text(text, encoding='utf-8', newline='\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--mod', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        raise SystemExit('Use a fresh report path.')
    report = apply(args.project, args.mod)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
