#!/usr/bin/env python3
"""Confined NCIt equivalence checks; no server, full inversion, rewrite or QA ledger."""
from contextlib import contextmanager
import copy
import io
import json
import os
from pathlib import Path
import tarfile
from unittest.mock import patch

import check_apply_native_nci_qa as fixtures
import verify_native_nci_equivalence as verify


def reseal(lock, result):
    lock['manifest_sha256'] = verify.manifests.digest(lock['manifest'])
    lock['plan_sha256'] = verify.manifests.digest(lock['plan'])
    lock['lock_sha256'] = verify.manifests.digest({k: v for k, v in lock.items() if k != 'lock_sha256'})
    result['lock_sha256'] = lock['lock_sha256']


@contextmanager
def fixture(change=None, version='NCI_2032_03B'):
    """Yield lock,target,result,scratch with exact classes and no QA decision."""
    def prepare(rows, reference, plan, manifest):
        rows['src/classes_atoms.src'] = reference['src/classes_atoms.src']
        if change:
            change(rows, reference, plan, manifest)
    with fixtures.fixture(prepare, version) as values:
        lock, target, result, unused_decision, scratch = values
        lock['source_profile'] = 'nci-publisher-inputs-v1'
        result['stages'] = [{'stage': item['name'], 'exit_status': 0} for item in lock['plan']['stages']]
        reseal(lock, result)
        yield lock, target, result, scratch


def archive_update(lock, result, change):
    reference = lock['manifest']['artifacts'][lock['configuration']['replay']['reference_ref']]
    archive = verify.manifests.location(reference['files'][0], False)
    with tarfile.open(archive, 'r:gz') as handle:
        members = [(item.name, handle.extractfile(item).read()) for item in handle if item.isfile()]
    members = change(members)
    with tarfile.open(archive, 'w:gz') as handle:
        for name, raw in members:
            item = tarfile.TarInfo(name)
            item.size = len(raw)
            handle.addfile(item, io.BytesIO(raw))
    identity = fixtures.ident(archive.read_bytes())
    for descriptor in reference['files']:
        descriptor.update(archive_sha256=identity['sha256'], archive_bytes=identity['bytes'])
    reseal(lock, result)


def late_context(lock, result):
    config = lock['configuration']
    reference = copy.deepcopy(lock['manifest']['artifacts'][config['replay']['reference_ref']])
    comparison = copy.deepcopy(result['comparison'])
    config.pop('replay')
    lock['manifest']['purpose'] = 'shadow'
    for item in result['comparison']['files'].values():
        item.update(reference=None, exact_match=None)
    result['comparison'].update(comparison_status='PENDING_OFFICIAL_REFERENCE', output_budget={'within_budget': True})
    result['acceptance'].update(comparison_complete=False, accepted=False, status='PENDING_OFFICIAL_REFERENCE')
    reseal(lock, result)
    report = {'artifact_type': 'ncimeta-shadow-comparison', 'source': 'NCI', 'version': config['version'],
        'parent_run_id': lock['run_id'], 'lock_sha256': lock['lock_sha256'], 'comparison_id': 'later-compare',
        'raw_result_content_sha256': verify.manifests.digest(result), 'reference_artifact': reference,
        'reference_artifact_sha256': verify.manifests.digest(reference), 'comparison_complete': True,
        'production_eligible': False, 'reference_attached_after_execution': True,
        'original_shadow_result_changed': False, 'native_inversion_repeated': False,
        'source_data_changed': False, 'comparison': comparison, 'accepted': False,
        'status': 'DIFFERENCES_REQUIRE_REVIEW'}
    report['report_sha256'] = verify.manifests.digest(report)
    return report


def check():
    checks = []
    def good(value, label):
        assert value, label
        checks.append(label)
    def reject(action, label):
        try:
            action()
        except (ValueError, OSError, KeyError, tarfile.TarError):
            checks.append(label)
            return
        raise AssertionError(label)
    with fixture() as (lock, target, result, scratch):
        before = {str(p): (p.read_bytes(), p.stat().st_mode) for p in target.rglob('*') if p.is_file()}
        raw = copy.deepcopy(result)
        proof = verify.verify(lock, target, result)
        good(proof['passed'] and proof['output_validation']['passed'] and proof['input_validation']['passed'],
             'fresh full five-output and physical input validation passes')
        good(all(proof['comparison'][role]['ordered_bytes_equal'] for role in verify.EXACT),
             'classes relationships and mergefacts remain ordered byte-exact')
        good(not proof['comparison']['src/contexts.src']['ordered_bytes_equal'] and
             proof['comparison']['src/contexts.src']['full_row_multiset']['equal_preserving_all_row_bytes_and_multiplicity'],
             'complete context permutation is distinguished from content')
        attrs = proof['comparison']['src/attributes.src']['attribute_views']
        good(attrs['all_rows_dropping_only_generated_id']['equal_preserving_all_row_bytes_and_multiplicity'] and
             attrs['same_generated_identifier_set'] and attrs['non_context_full_rows_ordered_equal'],
             'attribute proof excludes only column0 and preserves non-CONTEXT full records')
        good(len(proof['input_hashes_reverified']) == 11 and proof['generated_id_reference_safety']['passed'],
             'five native inputs three state files and three generated files rehashed with endpoint safety')
        good(result == raw and proof['raw_acceptance']['status'] == 'DIFFERENCES_REQUIRE_REVIEW',
             'original strict difference result and verdict remain unchanged')
        good(before == {str(p): (p.read_bytes(), p.stat().st_mode) for p in target.rglob('*') if p.is_file()} and
             not list(scratch.iterdir()) and not proof['scratch_created'] and not proof['qa_adjustment_applied'],
             'no candidate rewrite scratch payload or QA adjustment exists')
        good(not proof['acceptance_authorized'] and not proof['production_eligible'],
             'proof grants no independent acceptance or production authority')
        good(proof == verify.verify(lock, target, result), 'unchanged evidence gives deterministic proof')
    for label, alter in [
        ('failed raw validation cannot be waived', lambda l,t,r,s:r['comparison']['validation'].update(passed=False)),
        ('failed native stage rejected', lambda l,t,r,s:r['stages'][0].update(exit_status=1)),
        ('incomplete native stages rejected', lambda l,t,r,s:r['stages'].pop()),
        ('false declared-input integrity rejected', lambda l,t,r,s:r.update(declared_inputs_unchanged=False)),
        ('production eligibility rejected', lambda l,t,r,s:r.update(production_eligible=True)),
        ('forged raw exact flag rejected', lambda l,t,r,s:r['comparison']['files']['src/contexts.src'].update(exact_match=True)),
        ('result for another run rejected', lambda l,t,r,s:r.update(run_id='other-run')),
        ('missing reference role rejected', lambda l,t,r,s:r['comparison']['files'].pop('src/contexts.src')),
    ]:
        with fixture() as args:
            alter(*args)
            reject(lambda: verify.verify(*args[:3]), label)
    with fixture() as (lock,target,result,scratch):
        lock['source_profile'] = 'mth-prepared-inputs-v1'
        reseal(lock,result)
        reject(lambda:verify.verify(lock,target,result), 'another source capability rejected')
    with fixture() as (lock,target,result,scratch):
        lock['configuration']['source'] = 'MTH'
        result['source'] = 'MTH'
        reseal(lock,result)
        reject(lambda:verify.verify(lock,target,result), 'cross-source request rejected')
    for relative,label in [
        ('orig/fromprovider/classDeclaration-20320301.txt','native publisher mutation rejected'),
        ('src/termgroups.src','preserved metadata mutation rejected'),
        ('etc/nci.cfg','generated configuration mutation rejected'),
        ('src/relationships.src','raw output mutation after completed result rejected'),
    ]:
        with fixture() as (lock,target,result,scratch):
            if relative.startswith('orig/'):
                relative=lock['plan']['validation']['native_inputs']['classDeclaration']['relative_path']
            path=target/relative
            path.chmod(0o644)
            path.write_bytes(path.read_bytes()+b'changed\n')
            reject(lambda:verify.verify(lock,target,result),label)
    def changed_field(role, old, new):
        return lambda rows,ref,plan,manifest:ref.__setitem__(role,ref[role].replace(old,new))
    changes = [
        ('class field difference rejected',changed_field('src/classes_atoms.src',b'Alpha',b'Other')),
        ('relationship field difference rejected',changed_field('src/relationships.src',b'|RT|',b'|RB|')),
        ('mergefact field difference rejected',changed_field('src/mergefacts.src',b'|SY|',b'|PT|')),
        ('context field difference rejected',changed_field('src/contexts.src',b'|isa|',b'|different|')),
        ('different attribute content rejected',changed_field('src/attributes.src',b'|First|',b'|Other|')),
        ('duplicate official attribute IDs rejected',changed_field('src/attributes.src',b'3|10000|',b'2|10000|')),
        ('nonpositive official attribute ID rejected',changed_field('src/attributes.src',b'3|10000|',b'0|10000|')),
        ('noncanonical official attribute ID rejected',changed_field('src/attributes.src',b'3|10000|',b'03|10000|')),
        ('different generated attribute ID set rejected',changed_field('src/attributes.src',b'3|10000|',b'4|10000|')),
        ('malformed official row newline rejected',changed_field('src/attributes.src',b'\n',b'\r\n')),
    ]
    for label,change in changes:
        with fixture(change) as args:
            reject(lambda:verify.verify(*args[:3]),label)
    def duplicate_context(rows,ref,plan,manifest):
        ref['src/contexts.src']+=ref['src/contexts.src'].splitlines(keepends=True)[0]
    with fixture(duplicate_context) as args:
        reject(lambda:verify.verify(*args[:3]),'context duplicate multiplicity cannot be discarded')
    def duplicate_attribute(rows,ref,plan,manifest):
        version=manifest['configuration']['version']
        ref['src/attributes.src']+=fixtures.attribute(4,'CONTEXT','First',version)
    with fixture(duplicate_attribute) as args:
        reject(lambda:verify.verify(*args[:3]),'attribute duplicate multiplicity cannot be discarded')
    def bad_digest(rows,ref,plan,manifest):
        raw=ref['src/attributes.src'];ref['src/attributes.src']=raw.replace(b'|Alpha|',b'|Other|')
    with fixture(bad_digest) as args:
        reject(lambda:verify.verify(*args[:3]),'official attribute value digest invalidity rejected')
    def noncontext_order(rows,ref,plan,manifest):
        extra=fixtures.attribute(4,'DEFINITION','Beta',manifest['configuration']['version'])
        rows['src/attributes.src']+=extra
        ref['src/attributes.src']=extra+ref['src/attributes.src']
    with fixture(noncontext_order) as args:
        reject(lambda:verify.verify(*args[:3]),'non-CONTEXT full record order remains exact')
    for endpoint in (b'SRC_ATTRIBUTE_ID',b'SRC_REL_ID',b'UNKNOWN'):
        def generated_reference(rows,ref,plan,manifest,endpoint=endpoint):
            for values in (rows,ref):
                values['src/attributes.src']=values['src/attributes.src'].replace(b'|SRC_ATOM_ID|',b'|'+endpoint+b'|')
        with fixture(generated_reference) as args:
            reject(lambda:verify.verify(*args[:3]),'generated or unknown endpoint type rejected: '+endpoint.decode())
    with fixture() as (lock,target,result,scratch):
        ref=lock['manifest']['artifacts'][lock['configuration']['replay']['reference_ref']]
        ref['files'][0]['archive_member']=target.name+'/insert/classes_atoms.src'
        reseal(lock,result)
        reject(lambda:verify.verify(lock,target,result),'insert-stage oracle cannot replace inversion output')
    with fixture() as (lock,target,result,scratch):
        ref=lock['manifest']['artifacts'][lock['configuration']['replay']['reference_ref']]
        next(x for x in ref['files'] if x['role']=='src/attributes.src')['archive_member']=target.name+'/src/attributes.orig'
        reseal(lock,result)
        reject(lambda:verify.verify(lock,target,result),'unproven attributes.orig member rejected')
    with fixture() as (lock,target,result,scratch):
        archive_update(lock,result,lambda members:members+members[:1])
        reject(lambda:verify.verify(lock,target,result),'duplicate archive member rejected')
    with fixture() as (lock,target,result,scratch):
        archive_update(lock,result,lambda members:[x for x in members if not x[0].endswith('/contexts.src')])
        reject(lambda:verify.verify(lock,target,result),'missing selected archive member rejected')
    with fixture() as (lock,target,result,scratch):
        archive_update(lock,result,lambda members:members+[('../unsafe',b'x\n')])
        reject(lambda:verify.verify(lock,target,result),'unsafe archive member rejected without extraction')
    with fixture() as (lock,target,result,scratch):
        ref=lock['manifest']['artifacts'][lock['configuration']['replay']['reference_ref']]
        archive=verify.manifests.location(ref['files'][0],False)
        raw=bytearray(archive.read_bytes());raw[4]^=1;archive.write_bytes(raw)
        reject(lambda:verify.verify(lock,target,result),'physical gzip header corruption rejected despite identical member content')
    with fixture() as (lock,target,result,scratch):
        ref=lock['manifest']['artifacts'][lock['configuration']['replay']['reference_ref']]
        for item in ref['files']:item['archive_sha256']='0'*64
        reseal(lock,result)
        reject(lambda:verify.verify(lock,target,result),'complete archive hash checked even when every selected member matches')
    with fixture() as (lock,target,result,scratch):
        ref=lock['manifest']['artifacts'][lock['configuration']['replay']['reference_ref']]
        role='src/attributes.src';item=next(x for x in ref['files'] if x['role']==role)
        original=target.name+'/src/attributes.orig'
        archive_update(lock,result,lambda members:[(original if name==target.name+'/'+role else name,raw) for name,raw in members])
        item['archive_member']=original
        ref['data']['attribute_stage_proof']={'original_member':original,'original_sha256':item['sha256'],'archive_sha256':item['archive_sha256']}
        reseal(lock,result)
        good(verify.verify(lock,target,result)['passed'],'exact hash-bound attributes.orig stage evidence remains supported')
    with fixture() as (lock,target,result,scratch):
        path=target/'src/classes_atoms.src';moved=scratch/'moved-classes';path.rename(moved);path.symlink_to(moved)
        reject(lambda:verify.verify(lock,target,result),'linked candidate output rejected')
    with fixture() as (lock,target,result,scratch):
        ref=lock['manifest']['artifacts'][lock['configuration']['replay']['reference_ref']]
        archive=verify.manifests.location(ref['files'][0],False);moved=scratch/'moved.tgz';archive.rename(moved);archive.symlink_to(moved)
        reject(lambda:verify.verify(lock,target,result),'linked reference archive rejected')
    with fixture() as (lock,target,result,scratch):
        original=verify.diagnostic._compare
        def mutate(name,path,handle,groups):
            value=original(name,path,handle,groups)
            if name=='contexts.src':
                raw=target/'src/contexts.src';before=raw.stat();data=raw.read_bytes()
                raw.write_bytes(data.replace(b'|isa|',b'|xyz|'))
                os.utime(raw,ns=(before.st_atime_ns,before.st_mtime_ns))
            return value
        with patch.object(verify.diagnostic,'_compare',side_effect=mutate):
            reject(lambda:verify.verify(lock,target,result),'same-size mutation with restored mtime detected by ctime fence')
    with fixture() as (lock,target,result,scratch):
        original=verify.diagnostic._compare
        def chmod(name,path,handle,groups):
            value=original(name,path,handle,groups)
            if name=='contexts.src':
                raw=target/'src/contexts.src';raw.chmod(raw.stat().st_mode ^ 0o100)
            return value
        with patch.object(verify.diagnostic,'_compare',side_effect=chmod):
            reject(lambda:verify.verify(lock,target,result),'mode mutation detected by complete proof fence')
    with fixture() as (lock,target,result,scratch):
        path=target/'src/classes_atoms.src';substitute=scratch/'same-bytes-other-inode';substitute.write_bytes(path.read_bytes())
        original=verify.manifests._open
        with patch.object(verify.manifests,'_open',side_effect=lambda p:original(substitute if p==path else p)):
            reject(lambda:verify.verify(lock,target,result),'open FD must refer to the exact snapshotted path inode')
    with fixture() as args:
        with patch.object(verify,'COMPARISON_INPUT_LIMIT',1):
            reject(lambda:verify.verify(*args[:3]),'per-core-file cap checked before Counter comparison')
        with patch.object(verify,'LINE_LIMIT',8):
            reject(lambda:verify.verify(*args[:3]),'bounded row reads checked before Counter comparison')
    with fixture(version='NCI_2033_06C') as args:
        good(verify.verify(*args[:3])['version']=='NCI_2033_06C','same verifier supports another release without date or atom constants')
    with fixture() as (lock,target,result,scratch):
        late=late_context(lock,result)
        proof=verify.verify(lock,target,result,late_comparison=late)
        good(proof['passed'] and proof['late_comparison_content_sha256']==verify.manifests.digest(late) and
             result['acceptance']['status']=='PENDING_OFFICIAL_REFERENCE',
             'late comparison binds pending raw shadow result without rewriting it')
        late['reference_artifact']['source']='MTH'
        reject(lambda:verify.verify(lock,target,result,late_comparison=late),'changed late reference binding rejected')
    print(json.dumps({'passed':len(checks),'checks':checks},indent=2))


if __name__=='__main__':
    check()
