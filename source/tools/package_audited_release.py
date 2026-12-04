#!/usr/bin/env python3
"""Package hash-pinned, audited stages with official Starbound tools only.

The plan is a separate release input, not an assertion that old full-build
reports are current. Every input file is checked before and after packing.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import uuid
import zipfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    def reject(value):
        raise ValueError('Invalid JSON constant: ' + value)
    return json.loads(Path(path).read_text(encoding='utf-8-sig'), parse_constant=reject)


def safe_path(name):
    p = PurePosixPath(name)
    if (not name or p.is_absolute() or '..' in p.parts or
            p.as_posix() != name or any(c in name for c in '\\:\r\n')):
        raise ValueError('Unsafe relative path: ' + name)
    return p


def typed_equal(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(typed_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(typed_equal(x, y) for x, y in zip(a, b))
    return a == b


def inventory(root):
    root = Path(root)
    if not root.is_dir() or root.is_symlink():
        raise ValueError('Stage must be a real directory: ' + str(root))
    result = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('Symlink in stage: ' + str(path))
        if path.is_file():
            name = path.relative_to(root).as_posix()
            safe_path(name)
            result[name] = digest(path.read_bytes())
        elif not path.is_dir():
            raise ValueError('Special file in stage: ' + str(path))
    if '_metadata' not in result:
        raise ValueError('Stage is missing _metadata')
    if len({n.casefold() for n in result}) != len(result):
        raise ValueError('Case-insensitive path collision')
    return result


def verify_input(root, expected):
    observed = inventory(root)
    if observed != expected:
        changed = sorted(k for k in observed.keys() | expected.keys()
                         if observed.get(k) != expected.get(k))
        raise ValueError('Audited stage changed: ' + repr(changed[:12]))
    return observed


def verify_roundtrip(stage, unpacked):
    before, after = inventory(stage), inventory(unpacked)
    if before.keys() != after.keys():
        raise ValueError('PAK relative paths changed')
    if not typed_equal(read_json(stage / '_metadata'), read_json(unpacked / '_metadata')):
        raise ValueError('PAK metadata values or JSON types changed')
    for name in before:
        if name != '_metadata' and (stage / name).read_bytes() != (unpacked / name).read_bytes():
            raise ValueError('PAK bytes changed: ' + name)
    return dict(file_count=len(before), relative_paths_match=True,
                ordinary_file_bytes_match=True, metadata_json_type_sensitive_equal=True)


def verify_zip(path, payload):
    with zipfile.ZipFile(path) as z:
        if len(z.namelist()) != len(payload) or set(z.namelist()) != set(payload):
            raise ValueError('ZIP entries differ from explicit allowlist')
        if z.testzip() is not None:
            raise ValueError('ZIP CRC failed')
        for name, data in payload.items():
            if z.read(name) != data:
                raise ValueError('ZIP bytes changed: ' + name)


def package(plan_path, stages, output, tools_dir):
    plan_path = Path(plan_path).resolve()
    plan = read_json(plan_path)
    root = Path(__file__).resolve().parents[1]
    if root.name == 'source':
        root = root.parent
    output = Path(output).resolve()
    expected_parent = root / 'dist' / ('v' + plan['version']) / 'candidates'
    if output.parent != expected_parent or output.exists():
        raise ValueError('Output must be a new dist/v<version>/candidates/<build-id> directory')
    aliases = [p['alias'] for p in plan['packages']]
    if len(set(aliases)) != len(aliases) or set(stages) != set(aliases):
        raise ValueError('Supply exactly the plan stage aliases')
    tools_dir = Path(tools_dir).resolve()
    for name in ('asset_packer.exe', 'asset_unpacker.exe'):
        tool = tools_dir / name
        if not tool.is_file() or digest(tool.read_bytes()) != plan['official_tool_sha256'][name]:
            raise ValueError('Missing or changed official tool: ' + name)
    inputs = {}
    payload = {}
    for item in plan['packages']:
        safe_path(item['destination'])
        if not item['destination'].endswith('.pak'):
            raise ValueError('Game payload must be a PAK')
        manifest = root / safe_path(item['input_manifest'])
        if digest(manifest.read_bytes()) != item['input_manifest_sha256']:
            raise ValueError('Input manifest changed')
        inputs[item['alias']] = read_json(manifest)['files_sha256']
        verify_input(Path(stages[item['alias']]), inputs[item['alias']])
        if set(item.get('metadata_overrides', {})) - {'version', 'friendlyName'}:
            raise ValueError('Only release version and friendlyName may be overridden')
    for name, spec in plan['documents'].items():
        safe_path(name)
        content = (root / safe_path(spec['source'])).read_bytes()
        if digest(content) != spec['sha256']:
            raise ValueError('Release document changed: ' + name)
        payload[name] = content
    destinations = [item['destination'] for item in plan['packages']] + list(payload)
    if len(set(destinations)) != len(destinations):
        raise ValueError('Duplicate release destination')
    work = root / '.local' / ('pak-audited-' + uuid.uuid4().hex)
    work.mkdir(parents=True)
    results = []
    for item in plan['packages']:
        alias = item['alias']
        safe_path(alias)
        stage = work / alias / 'stage'
        shutil.copytree(stages[alias], stage)
        verify_input(stage, inputs[alias])
        overrides = item.get('metadata_overrides', {})
        if overrides:
            metadata = read_json(stage / '_metadata')
            metadata.update(overrides)
            (stage / '_metadata').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
        packed_state = inventory(stage)
        pak = stage.parent / 'payload.pak'
        unpacked = stage.parent / 'roundtrip'
        for executable, args in [('asset_packer.exe', [stage, pak]),
                                 ('asset_unpacker.exe', [pak, unpacked])]:
            run = subprocess.run([str(tools_dir / executable), *(str(a) for a in args)],
                                 cwd=tools_dir, check=True, capture_output=True)
            (stage.parent / (executable + '.log')).write_bytes(run.stdout + run.stderr)
        verification = verify_roundtrip(stage, unpacked)
        verify_input(stage, packed_state)
        verify_input(Path(stages[alias]), inputs[alias])
        payload[item['destination']] = pak.read_bytes()
        results.append(dict(alias=alias, destination=item['destination'],
                            input_manifest_sha256=item['input_manifest_sha256'],
                            packed_files_sha256=packed_state,
                            metadata_overrides=overrides, sha256=digest(pak.read_bytes()),
                            bytes=pak.stat().st_size, roundtrip=verification))
        print(json.dumps(dict(packed=alias, **verification)), flush=True)
    # No distribution archive exists until every official round trip passes.
    payload['SHA256SUMS.txt'] = ''.join(f'{digest(data)}  {name}\n' for name, data in sorted(payload.items())).encode('utf-8')
    output.mkdir(parents=True)
    archive = output / plan['archive']
    safe_path(plan['archive'])
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in sorted(payload.items()):
            info = zipfile.ZipInfo(name, (2026, 12, 4, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    verify_zip(archive, payload)
    artifact = dict(file=archive.name, bytes=archive.stat().st_size, sha256=digest(archive.read_bytes()))
    sums = output / ('SHA256SUMS-' + plan['version'] + '.txt')
    sums.write_text(f'{artifact["sha256"]}  {archive.name}\n', encoding='ascii', newline='\n')
    report = dict(schema=1, version=plan['version'], passed=True, distribution_format='pak',
                  release_plan_sha256=digest(plan_path.read_bytes()), packages=results,
                  official_tool_sha256=plan['official_tool_sha256'],
                  artifacts=[artifact], checksum_file=sums.name,
                  upload_allowlist=[archive.name] if plan['project'] == 'FU_Japanese' else [archive.name, sums.name],
                  zip_entries_sha256={n:digest(b) for n,b in sorted(payload.items())},
                  native_game_executed=False, runtime_verification=dict(status='not_performed'),
                  evidence=plan['evidence'], publication=dict(status='not_published'))
    (output / 'generation-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(dict(output=str(output), artifact=artifact, upload_allowlist=report['upload_allowlist'])))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--stage', action='append', default=[], help='alias=audited-directory')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pak-tools-dir', type=Path, required=True)
    args = parser.parse_args()
    mapping = dict(item.split('=', 1) for item in args.stage)
    if len(mapping) != len(args.stage):
        raise ValueError('Duplicate stage alias')
    package(args.plan, mapping, args.output, args.pak_tools_dir)
