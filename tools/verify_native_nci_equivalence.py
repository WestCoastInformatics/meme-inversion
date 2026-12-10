#!/usr/bin/env python3
"""Prove the narrow existing NCIt row-equivalence family.

This verifier writes nothing, applies no QA adjustment, and does not alter or
approve the raw result. The common review wrapper retains acceptance authority.
"""
import copy
import hashlib
import os
from pathlib import Path, PurePosixPath
import stat
import tarfile

import diagnose_native_nci as diagnostic
import execute_release_nci as source
import release_manifest as manifests
from shadow_records import reference_context, reference_stage

OUTPUTS = tuple(source.OUTPUTS)
EXACT = ('src/classes_atoms.src', 'src/relationships.src', 'src/mergefacts.src')
COMPARISON_INPUT_LIMIT = 512 * 1024**2
LINE_LIMIT = 2 * 1024**2
SAFE_REFERENCE_TYPES = {'SRC_ATOM_ID', 'SOURCE_CUI', 'CODE_SOURCE', 'CUI'}


def require(value, message):
    if not value:
        raise ValueError(message)


def _same(actual, expected):
    return all(actual[key] == expected[key] for key in ('sha256', 'bytes'))


def _fd_stamp(handle):
    item = os.fstat(handle.fileno())
    require(stat.S_ISREG(item.st_mode), 'A physical regular proof input is required')
    return [item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns,
            item.st_ctime_ns, stat.S_IMODE(item.st_mode)]


class _BoundRows:
    """The existing comparator receives bounded binary rows from a pinned FD."""
    def __init__(self, handle, path=None, expected=None):
        self.handle, self.path, self.expected = handle, path, expected
        self.closed = False
        if path is not None:
            require(_fd_stamp(handle) == expected == diagnostic._stamp(path),
                    'Proof input FD/path binding differs')

    def __iter__(self):
        return self

    def __next__(self):
        raw = self.handle.readline(LINE_LIMIT + 1)
        if not raw:
            raise StopIteration
        require(len(raw) <= LINE_LIMIT and raw.endswith(b'\n') and
                b'\r' not in raw and b'\0' not in raw,
                'Output row is outside the bounded NCIt wire contract')
        return raw

    def close(self):
        if self.closed:
            return
        try:
            if self.path is not None:
                require(_fd_stamp(self.handle) == self.expected == diagnostic._stamp(self.path),
                        'Proof input changed while its FD was open')
        finally:
            self.closed = True
            self.handle.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class _BoundPath:
    def __init__(self, path, expected):
        self.path, self.expected = path, expected

    def open(self, mode):
        require(mode == 'rb', 'The equivalence comparator is read-only')
        handle = manifests._open(self.path)
        try:
            return _BoundRows(handle, self.path, self.expected)
        except BaseException:
            handle.close()
            raise


def _hash(path, expected, rows=False):
    value = hashlib.sha256()
    size = count = 0
    with manifests._open(path) as handle:
        require(_fd_stamp(handle) == expected == diagnostic._stamp(path),
                'Proof input FD/path binding differs before hashing')
        if rows:
            incoming = _BoundRows(handle)
            for raw in incoming:
                value.update(raw)
                size += len(raw)
                count += 1
        else:
            for raw in iter(lambda: handle.read(4 * 1024**2), b''):
                value.update(raw)
                size += len(raw)
                count += raw.count(b'\n')
        require(_fd_stamp(handle) == expected == diagnostic._stamp(path),
                'Proof input changed while hashing')
    return {'sha256': value.hexdigest(), 'bytes': size, 'rows': count}


def verify(lock, target, result, progress=lambda message: None, late_comparison=None):
    """Return a fresh complete proof, or fail closed on any extra difference.

    A late comparison is structurally bound here and physically verified by the
    common review wrapper. The reference bytes are independently reverified here.
    """
    if 'records' in result:
        result = result['records']['result.json']
    original_result = copy.deepcopy(result)
    original_lock = copy.deepcopy(lock)
    original_late = copy.deepcopy(late_comparison)
    target = Path(target)
    require(lock.get('schema_version') == 1 and
            lock.get('artifact_type') == 'ncimeta-native-release-lock' and
            lock.get('source_profile') == 'nci-publisher-inputs-v1' and
            lock.get('lock_sha256') == manifests.digest({k: v for k, v in lock.items() if k != 'lock_sha256'}),
            'A frozen NCIt native publisher lock is required')
    config, plan = lock['configuration'], lock['plan']
    require(config == lock['manifest']['configuration'] and
            lock['manifest_sha256'] == manifests.digest(lock['manifest']) and
            lock['plan_sha256'] == manifests.digest(plan),
            'Frozen manifest, configuration or plan differs')
    require(config['source'] == plan['source'] == 'NCI' and
            target.name == config['version'] == plan['version'] and
            config['output_stage'] == 'inversion-src',
            'NCIt source, version, target or inversion stage differs')
    source._version(config['version'])
    require(lock['manifest']['purpose'] in ('historical-replay', 'shadow'),
            'Only a preserved dev replay or shadow result is supported')
    require((result['source'], result['version'], result['run_id'], result['lock_sha256']) ==
            ('NCI', config['version'], lock['run_id'], lock['lock_sha256']),
            'Completed result belongs to another request')
    require(result.get('declared_inputs_unchanged') is True and
            result.get('insertion_executed') is False and result.get('production_eligible') is False and
            result.get('stages') and len(result['stages']) == len(plan['stages']) and
            all(item.get('exit_status') == 0 for item in result['stages']),
            'Successful complete dev stages and preserved inputs are required')
    require(result['comparison']['validation']['passed'] is True,
            'Equivalence cannot waive failed raw output validation')
    reference, comparison, acceptance = reference_context(lock, result, late_comparison)
    require((reference.get('artifact_type'), reference.get('source'), reference.get('version'),
             reference.get('data', {}).get('reference_stage')) ==
            ('reference-inversion', 'NCI', config['version'], 'inversion-src'),
            'A complete current pre-insertion reference is required')
    reference_stage(reference, config['version'])
    refs = {item['role']: item for item in reference['files']}
    files = comparison['files']
    require(len(reference['files']) == 5 and len(plan['output_files']) == 5 and
            set(refs) == set(files) == set(plan['output_files']) == set(OUTPUTS),
            'All five distinct outputs must be bound exactly once')
    for role, item in files.items():
        require(_same(item['reference'], refs[role]) and type(item['exact_match']) is bool and
                item['exact_match'] == _same(item['candidate'], item['reference']),
                'Raw strict comparison identities differ')
        require(all(type(item[side]['bytes']) is int and 0 < item[side]['bytes'] <= COMPARISON_INPUT_LIMIT
                    for side in ('candidate', 'reference')),
                'Core file is outside the bounded equivalence family')

    watched = {}
    def observe(path):
        path = Path(path)
        stamp = diagnostic._stamp(path)
        require(path not in watched or watched[path] == stamp, 'Observed input changed')
        watched[path] = stamp
        return stamp

    paths = {PurePosixPath(role).name: target / role for role in OUTPUTS}
    for role, item in files.items():
        path = target / role
        stamp = observe(path)
        require(stamp[2] == item['candidate']['bytes'] and
                _same(_hash(path, stamp, rows=True), item['candidate']),
                'Retained output differs from the completed result: ' + role)

    v = plan['validation']
    input_hashes = {}
    for relative, descriptor in v['state_files'].items():
        path = target / relative
        value = _hash(path, observe(path))
        require(_same(value, descriptor), 'Preserved metadata changed: ' + relative)
        input_hashes[relative] = value
    for descriptor in plan['generated_files']:
        relative = descriptor['relative_path']
        path = target / relative
        value = _hash(path, observe(path))
        require(value['sha256'] == descriptor['sha256'], 'Generated configuration changed: ' + relative)
        input_hashes[relative] = value
    require(set(v['native_inputs']) == set(source.ROLES), 'Five native publisher roles are required')
    for role, descriptor in v['native_inputs'].items():
        relative = descriptor['relative_path']
        manifests._relative(relative)
        path = target / relative
        value = _hash(path, observe(path))
        require(_same(value, descriptor), 'Native publisher bytes changed: ' + role)
        input_hashes[relative] = value
    progress('Revalidating exact preserved NCIt inputs and all five raw outputs')
    input_validation = source.validate_inputs(plan, target)
    output_validation = source.validate_outputs(plan, target)
    require(input_validation['passed'] and output_validation['passed'],
            'Fresh complete NCIt input/output validation failed')
    structures = output_validation['facts']['structure']['files']
    require(all(set(item['identifier_types']) <= SAFE_REFERENCE_TYPES for item in structures.values()),
            'A generated-ID or unreviewed endpoint reference type prohibits equivalence')
    declared = {row['termgroup_name'].encode() for row in
                source._metadata(target / 'src/termgroups.src', source.source_plan.TERMGROUP_FIELDS)}

    containers = {(item['uri'], item.get('archive_format'), item.get('archive_sha256'), item.get('archive_bytes'))
                  for item in refs.values()}
    require(len(containers) == 1, 'All reference outputs must bind one complete archive')
    uri, kind, archive_sha, archive_bytes = next(iter(containers))
    require(kind == 'tar.gz' and type(archive_bytes) is int and archive_bytes > 0,
            'Only a complete frozen tar.gz reference is supported')
    archive = manifests.location(refs[OUTPUTS[0]], False)
    require(archive is not None, 'A locally available immutable reference archive is required')
    archive_stamp = observe(archive)
    require(archive_stamp[2] == archive_bytes, 'Reference archive size differs')
    wanted = {item['archive_member']: role for role, item in refs.items()}
    require(len(wanted) == 5, 'Each role must select a distinct reference member')
    compared, seen, found = {}, set(), set()
    with manifests._open(archive) as incoming:
        require(_fd_stamp(incoming) == archive_stamp == diagnostic._stamp(archive),
                'Reference archive FD/path binding differs')
        hashed = diagnostic._HashReader(incoming)
        with tarfile.open(fileobj=hashed, mode='r|gz') as stream:
            for member in stream:
                name = member.name.removeprefix('./').rstrip('/')
                if name == '.':
                    continue
                manifests._relative(name)
                require(name not in seen, 'Duplicate archive member')
                seen.add(name)
                if name not in wanted:
                    continue
                role = wanted[name]
                require(member.isfile() and member.size == refs[role]['bytes'],
                        'Reference member is not a regular file of the expected size')
                progress('Comparing every complete row and duplicate count: ' + role)
                with stream.extractfile(member) as handle:
                    compared[role] = diagnostic._compare(PurePosixPath(role).name,
                        _BoundPath(target / role, watched[target / role]), _BoundRows(handle),
                        declared | diagnostic.FRAMEWORK)
                require(_same(compared[role]['candidate'], files[role]['candidate']) and
                        _same(compared[role]['reference'], refs[role]),
                        'Fresh complete candidate or reference identity differs')
                found.add(name)
        require(hashed.finish() == (archive_sha, archive_bytes),
                'Complete compressed archive SHA256 or byte count differs')
        require(_fd_stamp(incoming) == archive_stamp == diagnostic._stamp(archive),
                'Reference archive changed while its FD was open')
    require(found == set(wanted), 'A complete selected reference output is missing')
    for role in EXACT:
        require(compared[role]['ordered_bytes_equal'], 'Unexplained ordered whole-file difference: ' + role)
    require(compared['src/contexts.src']['full_row_multiset']['equal_preserving_all_row_bytes_and_multiplicity'],
            'Unexplained context row content or multiplicity difference')
    attrs = compared['src/attributes.src']['attribute_views']
    require(attrs['all_rows_dropping_only_generated_id']['equal_preserving_all_row_bytes_and_multiplicity'] and
            attrs['positive_unique_ids_and_digests_valid_on_both_sides'] and
            attrs['same_generated_identifier_set'] and attrs['non_context_full_rows_ordered_equal'],
            'Unexplained attribute content, generated IDs, digest or non-CONTEXT ordering difference')
    require(lock == original_lock and result == original_result and late_comparison == original_late,
            'Frozen request, result or comparison object changed')
    require(all(diagnostic._stamp(path) == stamp for path, stamp in watched.items()),
            'A proof input or raw output changed during complete verification')
    return {'schema_version': 1, 'artifact_type': 'ncimeta-native-nci-equivalence-proof',
        'source': 'NCI', 'version': config['version'], 'run_id': lock['run_id'],
        'lock_sha256': lock['lock_sha256'], 'raw_result_content_sha256': manifests.digest(result),
        'reference_artifact_sha256': manifests.digest(reference),
        'late_comparison_content_sha256': manifests.digest(late_comparison) if late_comparison is not None else None,
        'passed': True, 'every_difference_explained': True,
        'input_validation': input_validation, 'output_validation': output_validation,
        'input_hashes_reverified': input_hashes, 'comparison': compared,
        'reference_archive': {'sha256': archive_sha, 'bytes': archive_bytes},
        'generated_id_reference_safety': {'passed': True, 'allowed_types': sorted(SAFE_REFERENCE_TYPES),
            'scope': 'Complete typed endpoint inventories exclude generated attribute/relationship ID references.'},
        'raw_acceptance': copy.deepcopy(result['acceptance']), 'comparison_acceptance': copy.deepcopy(acceptance),
        'raw_result_unchanged': True, 'raw_comparison_changed': False, 'acceptance_changed': False,
        'native_data_modified': False, 'inversion_executed': False, 'scratch_created': False,
        'scratch_removed': True, 'reference_tree_extracted': False, 'qa_adjustment_applied': False,
        'acceptance_authorized': False, 'production_eligible': False,
        'comparison_input_limit_bytes': COMPARISON_INPUT_LIMIT, 'row_limit_bytes': LINE_LIMIT,
        'tool_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'scope': 'Raw NCIt classes/relationships/mergefacts ordered exact; contexts preserve every row byte and multiplicity; attributes omit only generated column0, retain the same positive unique ID set and exact ordered non-CONTEXT records. No output rewrite or QA decision.'}
