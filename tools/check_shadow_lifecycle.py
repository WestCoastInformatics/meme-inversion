#!/usr/bin/env python3
"""Physical comparison/review/closure/retirement handoffs in confined trees."""
from contextlib import contextmanager
import argparse
import copy
import json
import os
from pathlib import Path
from unittest.mock import patch

import check_release_execution as fixtures
import check_shadow_execution as shadow_fixture
import compare_shadow as later
import release_operations as operations
import release_worker as worker
import replay_retention as retention
import retire_replay_bulk as retire
import shadow_lifecycle as lifecycle
import shadow_records as records


def cap(operation,parameters):
    value={'artifact_type':'ncimeta-release-operation','operation':operation,'apparatus_ref':'2'*40,'parameters':parameters}
    value['capsule_sha256']=records.digest(value)
    return value


def stage_proof(reference):
    reference['data']['file_stage_proof']={'review_status':'reviewed','review_id':'confined-official-stage-fixture',
        'basis':'Independent tiny pre-insertion official fixture capture',
        'files':{x['role']:{k:x[k] for k in ('uri','sha256','bytes')} for x in reference['files']}}


@contextmanager
def fixture(stdlib_only=False):
    with fixtures.fixture('NCI_2027_02B','NCI_2026_12C',stdlib_only=stdlib_only) as (lock,root,run,path,gold):
        fixtures.archive_descriptors(lock,root,run)
        reference=shadow_fixture.prepare(lock,run,path,stdlib_only)
        target=root/'sources'/lock['request']['version'];(target/'src').mkdir(parents=True)
        (target/'src/classes_atoms.src').write_bytes((gold/'src/classes_atoms.src').read_bytes())
        (target/'src/obsolete-intermediate.raw').write_bytes(b'unneeded test data\n'*70000)
        (target/'notes.txt').write_text('Keep compact notes\n')
        with patch.object(fixtures.legacy,'guard'),patch.object(fixtures.legacy,'idle'),patch.object(fixtures.legacy,'runtime'),patch.object(worker,'capacity'),patch.object(retention,'_idle'),patch.object(fixtures.storage,'guard'):
            previous=worker.inspect_current(lock);previous_path=run/'previous-source-receipt.json'
            previous_path.write_text(json.dumps(previous))
            def conversion(argv,**kwargs):
                if argv==lock['plan']['stages'][-1]['argv']:fixtures.nci_fixture.outputs(lock['plan'],target)
                return {'exit_status':0,'network':'disabled','fixture_conversion_mocked':True}
            with patch.object(worker,'execute',side_effect=conversion):worker.worker(path,previous_path)
            result=fixtures.manifests.load(run/'result.json')
            comparison=later.run(cap('compare-shadow',{'lock':lock,'reference':reference,'comparison_id':'late-official-fixture'}))
            yield lock,root,run,target,result,comparison


def close(args,review=None,identity='closed-shadow-fixture'):
    lock,root,run,target,result,comparison=args
    return lifecycle.run(cap('close-shadow',{'lock':lock,'comparison':comparison,'review':review,'closure_id':identity}))


def check(stdlib_only=False):
    checks=[]
    def good(value,label):assert value,label;checks.append(label)
    def reject(action,label):
        try:action()
        except (ValueError,RuntimeError,OSError,KeyError,TypeError):checks.append(label);return
        raise AssertionError(label)
    with fixture(stdlib_only) as args:
        lock,root,run,target,result,comparison=args
        original=(run/'result.json').read_bytes();before={str(p):p.read_bytes() for p in target.rglob('*') if p.is_file()}
        later.verify_report(lock,target,result,comparison)
        bad=copy.deepcopy(comparison['reference_artifact']);bad['files'][0]['archive_member']=target.name+'/insert/classes_atoms.src'
        reject(lambda:later.validate_reference(lock,bad),'logical inversion role cannot select an insertion archive member')
        bad=copy.deepcopy(comparison['reference_artifact']);attribute=next(x for x in bad['files'] if x['role']=='src/attributes.src')
        attribute['archive_member']=target.name+'/src/attributes.orig'
        reject(lambda:later.validate_reference(lock,bad),'attributes.orig requires explicit hash-bound stage evidence')
        bad['data']['attribute_stage_proof']={'original_member':attribute['archive_member'],'original_sha256':attribute['sha256'],
            'archive_sha256':attribute['archive_sha256']}
        later.validate_reference(lock,bad);good(True,'hash-bound pre-insertion attributes.orig selection remains supported')
        good(comparison['reference_artifact']['data']['reference_stage']=='inversion-src','later receipt carries the complete verified reference artifact')
        review=operations.run_review(cap('review-native',{'lock':lock,'policy':'exact-v1','diagnostic':None,
            'review_id':'late-exact-review','qa_decision':None,'late_comparison':comparison}))
        good(review['accepted'] and review['raw_acceptance']['status']=='SHADOW_VALIDATED_COMPARISON_PENDING','separate exact review accepts later output without changing the original pending result')
        good(review['late_comparison_content_sha256']==records.digest(comparison),'review binds the complete later comparison')
        final=close(args,review);closed=final['closure']
        records.closure_context(root,lock,final['closure_path'],final['closure_file_sha256'])
        path=Path(final['closure_path']);saved=path.read_bytes();child=records.child
        def replace_closure(*a,**kw):
            if a[2]=='shadow-closure.json':
                replacement=path.with_suffix('.replacement');replacement.write_bytes(saved+b'\n');replacement.chmod(0o444);replacement.replace(path)
            return child(*a,**kw)
        with patch.object(records,'child',side_effect=replace_closure):
            reject(lambda:records.closure_context(root,lock,path,final['closure_file_sha256']),
                   'atomic same-JSON closure replacement cannot escape the external byte checksum')
        path.chmod(0o644);path.write_bytes(saved);path.chmod(0o444)
        good(closed['status']=='CLOSED_SHADOW_TEST' and closed['acceptance_status']=='PASS_EXACT','complete reviewed shadow publishes a compact terminal closure')
        good(closed['outputs']=={k:v['candidate'] for k,v in result['comparison']['files'].items()},'closure retains every raw output identity')
        good(not closed['data_deleted'] and not closed['production_eligible'] and not closed['new_archive_created'],'closure performs no deletion, production promotion or archive creation')
        good((run/'result.json').read_bytes()==original and before=={str(p):p.read_bytes() for p in target.rglob('*') if p.is_file()},'comparison/review/closure preserve the exact parent record and candidate bytes')
        reject(lambda:close(args,review),'a closure identity cannot overwrite completed evidence')
        reject(lambda:retention.plan(lock['run_id']),'shadow archive cleanup requires an explicit pinned closure')
        with patch.object(retire,'ROOT',root):
            reject(lambda:retire.plan(lock['run_id']),'a completed shadow run cannot bypass closure through storage-only retirement')
        reject(lambda:retention.plan(lock['run_id'],closure=final['closure_path']),'half a closure pin is rejected')
        reject(lambda:retention.plan(lock['run_id'],closure=final['closure_path'],closure_sha256='0'*64),'wrong external closure checksum cannot authorize cleanup')
        reject(lambda:retention.plan(lock['run_id'],verification='unrelated',verification_sha256='0'*64,
            closure=final['closure_path'],closure_sha256=final['closure_file_sha256']),'historical and shadow acceptance evidence cannot be mixed')
        output=target/'src/classes_atoms.src';raw=output.read_bytes();output.write_bytes(raw+b'changed\n')
        reject(lambda:records.closure_context(root,lock,final['closure_path'],final['closure_file_sha256']),'changed candidate bytes invalidate closure before cleanup')
        output.write_bytes(raw)
        old=target.with_name(target.name+'.before-'+lock['run_id'])
        consumer=root/'qa/replay-requests/other-input-consumer';consumer.mkdir()
        (consumer/'case.lock.json').write_text(json.dumps({'manifest':{'input':(old/'src/classes_atoms.src').as_uri()}}))
        reject(lambda:retention.plan(lock['run_id'],closure=final['closure_path'],closure_sha256=final['closure_file_sha256']),
               'another frozen input URI protects a rollback from archive-backed shadow cleanup')
        (consumer/'case.lock.json').unlink();consumer.rmdir()
        plan=retention.plan(lock['run_id'],closure=final['closure_path'],closure_sha256=final['closure_file_sha256'])
        planned=fixtures.storage._load(Path(plan['plan']))
        good(planned['verification_scope']=='PRESERVATION_AND_CLOSED_SHADOW_TEST' and plan['duplicate_files']==1,'archive-backed cleanup consumes closure and selects only the actual same-path duplicate')
        completed=retention.compact(plan['plan'],plan['plan_sha256'])
        old=target.with_name(target.name+'.before-'+lock['run_id'])
        good(completed['status']=='COMPACTED' and not (old/'src/classes_atoms.src').exists(),'actual confined compaction removes the proved archive duplicate')
        good((old/'src/obsolete-intermediate.raw').exists() and (old/'notes.txt').exists(),'lossless compaction keeps unique test intermediates and notes')
        good((run/'result.json').read_bytes()==original and (target/'src/classes_atoms.src').read_bytes()==raw,'cleanup preserves the current candidate and original pending result')
    with fixture(stdlib_only) as args:
        lock,root,run,target,result,comparison=args;final=close(args)
        good(final['closure']['review_id'] is None,'a byte-exact later comparison can close without a redundant review operation')
        with patch.object(retire,'ROOT',root):
            plan=retire.plan(lock['run_id'],closure=final['closure_path'],closure_sha256=final['closure_file_sha256'])
            old=target.with_name(target.name+'.before-'+lock['run_id'])
            good(plan['files_to_remove']==1 and not plan['original_bulk_restorable'],'explicit retirement selects unneeded unique bulk without making another archive')
            hold=root/'qa/replay-retention/holds'/(old.name+'.json');hold.parent.mkdir(parents=True);hold.write_text('{}')
            reject(lambda:retire.apply(plan['plan_path'],plan['plan_sha256']),'a new hold blocks already planned retirement')
            hold.unlink()
            done=retire.apply(plan['plan_path'],plan['plan_sha256'])
            good(done['status']=='RETIRED_TEST_BULK' and not (old/'src/obsolete-intermediate.raw').exists(),'actual confined retirement discards unique superseded test bulk')
            good((old/'notes.txt').exists() and (target/'src/classes_atoms.src').exists(),'retirement preserves compact notes and the current inversion')
            good(not done['new_archive_created'] and not done['s3_upload'],'retirement creates no replacement archive or upload')
    with fixture(stdlib_only) as args:
        lock,root,run,target,result,comparison=args
        bad=copy.deepcopy(comparison);bad['parent_result_sha256']='0'*64;bad.pop('report_sha256');bad['report_sha256']=records.digest(bad)
        reject(lambda:close((*args[:-1],bad),identity='bad-parent-close'),'closure rejects a supplied comparison that differs from the real child')
        good(fixtures.manifests.load(root/'qa/replay-requests/bad-parent-close/status.json')['status']=='failed','failed closure remains inspectable without changing the parent')
        state=root/'qa/replay-requests'/comparison['comparison_id']/'status.json';saved=state.read_bytes()
        value=json.loads(saved);value['status']='failed';state.write_text(json.dumps(value))
        reject(lambda:close(args,identity='failed-child-close'),'failed comparison child cannot close a shadow test')
        state.write_bytes(saved)
        bad=copy.deepcopy(comparison);bad['comparison']['files']['src/classes_atoms.src']['exact_match']=False
        bad.pop('report_sha256');bad['report_sha256']=records.digest(bad)
        reject(lambda:records.comparison_context(lock,result,bad),'resealed comparison cannot lie about byte equality')
        reject(lambda:close(args,identity=lock['run_id']),'closure cannot replace the original run identity')
        watched=records.output_stamps(lock,target);output=target/'src/classes_atoms.src';raw=output.read_bytes();info=output.stat()
        output.write_bytes(raw.replace(b'Alpha',b'Omega'));os.utime(output,ns=(info.st_atime_ns,info.st_mtime_ns))
        reject(lambda:records.verify_output_stamps(watched),'ctime fence rejects equal-length edits whose modification time was restored')
        output.write_bytes(raw)
    with fixture(stdlib_only) as args:
        lock,root,run,target,result,comparison=args
        # Genuine, physically verified differences require review before closing.
        different=copy.deepcopy(comparison['reference_artifact']);folder=root/'qa/later-different';folder.mkdir()
        for number,item in enumerate(different['files']):
            raw=(target/item['role']).read_bytes()+(b'changed reference\n' if number==0 else b'')
            path=folder/Path(item['role']).name;path.write_bytes(raw)
            different['files'][number]={'role':item['role'],'uri':path.as_uri(),'sha256':fixtures.legacy.sha(path),'bytes':len(raw)}
        reject(lambda:later.validate_reference(lock,different),'flat-file stage label alone does not establish pre-insertion provenance')
        stage_proof(different)
        report=later.run(cap('compare-shadow',{'lock':lock,'reference':different,'comparison_id':'real-differing-reference'}))
        reject(lambda:close((*args[:-1],report),identity='unresolved-diff-close'),'a genuine verified differing reference cannot close without explicit review')
        good(fixtures.manifests.load(root/'qa/replay-requests/unresolved-diff-close/status.json')['status']=='failed',
             'unresolved difference records failed closure and preserves the completed shadow parent')
        # A flat-file official reference suffices for explicit test retirement,
        # while lossless archive compaction still requires a bound real archive.
        for item in different['files']:
            path=Path(item['uri'].removeprefix('file://'));path.write_bytes((target/item['role']).read_bytes())
            item.update(sha256=fixtures.legacy.sha(path),bytes=path.stat().st_size)
        stage_proof(different)
        report=later.run(cap('compare-shadow',{'lock':lock,'reference':different,'comparison_id':'flat-official-exact'}))
        final=close((*args[:-1],report),identity='flat-official-close')
        reject(lambda:retention.plan(lock['run_id'],closure=final['closure_path'],closure_sha256=final['closure_file_sha256']),
               'lossless cleanup cannot invent an archive binding from flat official files')
        with patch.object(retire,'ROOT',root):
            planned=retire.plan(lock['run_id'],closure=final['closure_path'],closure_sha256=final['closure_file_sha256'])
            good(planned['files_to_remove']==1,'explicit obsolete-bulk retirement works without an unnecessary official archive copy')
        final_path=Path(final['closure_path']);original_record=final_path.read_bytes();copied=root/'qa/copied-closure.json';copied.write_bytes(original_record)
        reject(lambda:records.closure_context(root,lock,copied,fixtures.legacy.sha(copied)),'copied closure outside its common child namespace cannot authorize cleanup')
        # A same-size edit after an earlier output hash is detected at the end
        # of the entire closure inventory, even with the old mtime restored.
        classes=target/'src/classes_atoms.src';raw=classes.read_bytes();info=classes.stat();opened=records.os.open
        def mutate_earlier(path,*a,**kw):
            if Path(path)==target/'src/attributes.src':
                classes.write_bytes(raw.replace(b'Alpha',b'Omega'));os.utime(classes,ns=(info.st_atime_ns,info.st_mtime_ns))
            return opened(path,*a,**kw)
        with patch.object(records.os,'open',side_effect=mutate_earlier):
            reject(lambda:records.closure_context(root,lock,final_path,final['closure_file_sha256']),
                   'complete cleanup inventory rejects a previously hashed output edited with restored mtime')
        classes.write_bytes(raw)
    with fixture(stdlib_only) as args:
        lock,root,run,target,result,comparison=args
        state=fixtures.manifests.load(run/'status.json');state['status']='failed';(run/'status.json').write_text(json.dumps(state))
        (run/'result.json').unlink()  # A failed native process may never publish a result.
        reject(lambda:close(args,identity='failed-parent-close'),'a failed native shadow operation cannot become accepted through closure')
        reject(lambda:retention.plan(lock['run_id']),'failed-shadow storage retirement cannot authorize lossless compaction without a reference')
        with patch.object(retire,'ROOT',root):
            plan=retire.plan(lock['run_id'])
            report=fixtures.storage._load(Path(plan['plan_path']))
            good(report['verification_scope']=='STORAGE_ONLY_NO_RUN_ACCEPTANCE' and report['closure'] is None,
                 'explicit failed-shadow retirement has no successful-result or comparison claim')
            done=retire.apply(plan['plan_path'],plan['plan_sha256'])
            good(done['status']=='RETIRED_TEST_BULK' and fixtures.manifests.load(run/'status.json')['status']=='failed' and not (run/'result.json').exists(),
                 'obsolete rollback bulk can be retired after shadow failure without inventing a result or preventing retry forever')
    print(json.dumps({'passed':len(checks),'checks':checks},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stdlib-only',action='store_true',help='Use the worker plan reconstructor for confined dev fixtures; schema admission is checked locally')
    check(parser.parse_args().stdlib_only)
