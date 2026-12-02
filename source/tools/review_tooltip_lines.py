"""Create exact, reviewable overrides for explicitly understood tooltip lines.

Uses the selected catalog, never the raw machine output. No substring replacement
is made in unrelated prose. Unknown words, unmatched line layouts and unreviewed
grammar are retained for a later contextual review.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

PROJECT = Path(__file__).resolve().parents[1]
TAG = re.compile(r'\^[^;\n]*;')


def replace_terms(text, terms):
    pattern = re.compile(r'(?<![A-Za-z])(?:' + '|'.join(re.escape(key) for key in sorted(terms, key=len, reverse=True)) + r')(?![A-Za-z])')
    return ''.join(part if TAG.fullmatch(part) else pattern.sub(lambda m: terms[m[0]], part)
                   for part in re.split('(' + TAG.pattern + ')', text))


def translated_line(source, rules):
    if source.strip() in rules.get('whole_lines', {}):
        leading = source[:len(source)-len(source.lstrip())]
        trailing = source[len(source.rstrip()):]
        return leading + rules['whole_lines'][source.strip()] + trailing
    plain = TAG.sub('', source).strip()
    # These phrases form whole tooltip lines, with only punctuation/tags outside.
    result = replace_terms(source, rules['phrases'])
    if result != source and not re.search(r'[A-Za-z]', TAG.sub('', result)):
        return result
    # Stats are symbolic lines. Keep all operators, numbers and tag boundaries.
    if not re.match(r'^(?:\ue024|[+\-]|Heal\b|Heals\b|Repair\b|Drunk\b|Hammered\b|Icy\b|Swim Boost\b|Madness Gain\b|\d+%)', plain):
        return None
    result = replace_terms(source, rules['stat_words'])
    if 'Immune' in plain:
        result = replace_terms(result, {'Oxygen': '酸素不足'})
    result = replace_terms(result, {'Type:': '分類：', **rules['food_types']})
    # Units and HP/EP are the only untranslated words permitted in this grammar.
    residual = re.sub(r'\b(?:HP|EP)\b|(?<=\d)[sm]\b|\bx(?=\s|\d|$)', '', TAG.sub('', result))
    if result == source or re.search(r'[A-Za-z]', residual):
        return None
    return re.sub(r'(?<=\d)s\b', '秒', re.sub(r'(?<=\d)m\b', '分', result))


def propose(project=PROJECT):
    rules = json.loads((project / 'source/semantic_review_rules.json').read_text(encoding='utf-8'))
    decisions = {}
    for filename in ('translated_catalog.jsonl', 'append_translated_catalog.jsonl'):
        for line in (project / 'source' / filename).read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            if row['source'] in decisions:
                continue
            original_lines = row['source'].split('\n')
            target_lines = row['translation'].split('\n')
            if len(original_lines) != len(target_lines):
                continue
            edits = []
            for index, original in enumerate(original_lines):
                target = translated_line(original, rules)
                # A food description can end in a symbolic tooltip on the same
                # line. Preserve its current prose; translate only the suffix
                # after the corresponding first color tag.
                if target is None:
                    first = TAG.search(original)
                    current_first = TAG.search(target_lines[index])
                    if first and current_first and first.start() > 0 and first[0] == current_first[0]:
                        suffix = translated_line(original[first.start():], rules)
                        if suffix is not None:
                            target = target_lines[index][:current_first.start()] + suffix
                if target is not None and target != target_lines[index]:
                    edits.append(dict(line=index, source=original, before=target_lines[index], after=target))
                    target_lines[index] = target
            target = '\n'.join(target_lines)
            if edits:
                decisions[row['source']] = dict(source=row['source'], before=row['translation'],
                    after=target, rationale='Correct reviewed tooltip terminology, effect application and duration units.',
                    review_scope='specified_lines_only', edits=edits)
    return list(decisions.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit('Use a new review proposal path.')
    decisions = propose()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(decisions, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(changed_sources=len(decisions), changed_lines=sum(len(r['edits']) for r in decisions),
                         scope='Only the listed lines have been semantically reviewed.'), ensure_ascii=False))


if __name__ == '__main__':
    main()
