#!/usr/bin/env python3
"""Real tiny NCIt QA and MTH native-derived proofs after later comparison."""
import copy
import json
from pathlib import Path
import tempfile
import os
from unittest.mock import patch

import check_nci_qa_acceptance as nci
import check_explain_native_mth as mth
import compare_shadow as later
import native_acceptance as acceptance
import shadow_execution as shadow
import shadow_records as records
import release_worker as worker
import release_operations as operations
import shadow_lifecycle as lifecycle
import replay_retention as retention
import retire_replay_bulk as retire


def evaluate(lock,target,*args,**kwargs):
    with patch.object(worker,'ROOT',target.parent.parent):return acceptance.evaluate(lock,target,*args,**kwargs)


def prepare(lock,target,result,handler):
    config=lock['configuration'];reference=lock['manifest']['artifacts'].pop(config.pop('replay')['reference_ref'])
    # Confined unit receipts only; these reduced locks are never server admissions.
    reference['provenance']={'evidence_kind':'preserved','producer':'confined fixture'}
    lock['manifest']['purpose']='shadow';config['environment_profile']='shadow-environment'
    config.setdefault('source_atom_ids',{**lock['plan']['validation'].get('bounds',{}),'bound_kind':'dev-reservation'})
    lock['manifest']['artifacts']['shadow-environment']={'artifact_type':'environment-profile','data':{'shadow_resource_budget':{
        'review_status':'reviewed','review_id':'confined-shadow-proof','basis':'Tiny complete native fixture',
        'output_bytes':16*1024**2,'scratch_bytes':32*1024**2}}}
    config.setdefault('engine_ref','1'*40)
    lock['profile']={'handler':handler};lock['request']={k:config[k] for k in ('source','version','engine_ref')}
    lock['source_profile']='nci-publisher-inputs-v1' if config['source']=='NCI' else 'mth-prepared-inputs-v1'
    lock['plan'].setdefault('stages',[{'name':'fixture-native-stage'}])
    lock['plan'].setdefault('symlinks',[])
    lock['manifest_sha256']=records.digest(lock['manifest']);lock['plan_sha256']=records.digest(lock['plan'])
    lock['lock_sha256']=records.digest({k:v for k,v in lock.items() if k!='lock_sha256'})
    result.update(lock_sha256=lock['lock_sha256'],declared_inputs_unchanged=True,insertion_executed=False,production_eligible=False,
                  stages=[{'exit_status':0} for _ in lock['plan']['stages']])
    assessed=shadow.assess(lock,target);result['comparison']={k:v for k,v in assessed.items() if k!='acceptance'}
    result['acceptance']=assessed['acceptance'];result.update(json.loads(json.dumps(result)))
    with patch.object(worker,'ROOT',target.parent.parent):report=later.compare(lock,target,result,reference)
    report.update(comparison_id='late-'+config['source'].lower()+'-fixture',parent_result_sha256='1'*64)
    report['report_sha256']=records.digest(report)
    return report


def handoff(lock,target,result,comparison,policy,qa_decision=None):
    """Mock host/runtime/admission only; actual source proofs, records and unlink."""
    root=target.parent.parent;control=root/'qa/replay-requests';parent=control/lock['run_id'];parent.mkdir(parents=True)
    def put(path,value):path.write_text(json.dumps(value)+'\n')
    old=target.with_name(target.name+'.before-'+lock['run_id']);(old/'src').mkdir(parents=True)
    (old/'src/obsolete.raw').write_bytes(b'x'*(1024**2));(old/'notes.txt').write_text('Keep notes')
    previous={'source':lock['request']['source'],'version':target.name,'root_mode':oct(old.stat().st_mode&0o777),
              'manifest':worker.legacy.manifest(old)};previous['receipt_sha256']=records.digest(previous)
    for base,dirs,files in os.walk(old,topdown=False):
        for name in files:(Path(base)/name).chmod(0o444)
        Path(base).chmod(0o555)
    put(parent/'case.lock.json',lock);put(parent/'result.json',result);put(parent/'previous-source-receipt.json',previous)
    put(parent/'status.json',{'status':'complete','preserved_source':str(old)})
    comparison['parent_result_sha256']=records.read_record(parent/'result.json')[1]['sha256']
    comparison.pop('report_sha256');comparison['report_sha256']=records.digest(comparison)
    folder=control/comparison['comparison_id'];folder.mkdir();put(folder/'shadow-comparison.json',comparison)
    put(folder/'status.json',{'status':'complete','run_id':folder.name,'parent_run_id':lock['run_id']})
    def capsule(operation,args):
        value={'artifact_type':'ncimeta-release-operation','operation':operation,'apparatus_ref':'2'*40,'parameters':args}
        value['capsule_sha256']=records.digest(value);return value
    with patch.object(worker,'ROOT',root),patch.object(worker,'CONTROL',control),patch.object(worker,'verify_lock',return_value=target), \
            patch.object(worker.legacy,'guard'),patch.object(worker.legacy,'idle'),patch.object(worker.legacy,'runtime'), \
            patch.object(worker,'verify_candidate_inputs'),patch.object(records.storage,'ROOT',root),patch.object(records.storage,'guard'), \
            patch.object(retention,'ROOT',root),patch.object(retention,'_idle'),patch.object(retire,'ROOT',root):
        assert lock['plan_sha256']==records.digest(lock['plan'])
        review=operations.run_review(capsule('review-native',{'lock':lock,'policy':policy,'diagnostic':None,'qa_decision':qa_decision,
            'review_id':'source-shadow-review','late_comparison':comparison}))
        review=json.loads(json.dumps(review))
        closed=lifecycle.run(capsule('close-shadow',{'lock':lock,'comparison':comparison,'review':review,'closure_id':'source-shadow-close'}))
        records.closure_context(root,lock,closed['closure_path'],closed['closure_file_sha256'])
        planned=retire.plan(lock['run_id'],closure=closed['closure_path'],closure_sha256=closed['closure_file_sha256'])
        done=retire.apply(planned['plan_path'],planned['plan_sha256'])
        unchanged=json.loads((parent/'result.json').read_text())==result
    old.chmod(0o755);(old/'src').chmod(0o755)
    return closed['closure'],done,unchanged


def check():
    checks=[]
    def good(value,label):assert value,label;checks.append(label)
    def reject(action,label):
        try:action()
        except (ValueError,RuntimeError,OSError,KeyError,TypeError):checks.append(label);return
        raise AssertionError(label)
    with nci.fixture() as (lock,target,result,decision,scratch):
        comparison=prepare(lock,target,result,'execute_release_nci');decision['lock_sha256']=lock['lock_sha256']
        before=copy.deepcopy(result);proof=evaluate(lock,target,result,'nci-reviewed-qa-v1',scratch_parent=scratch,
            qa_decision=decision,late_comparison=comparison)
        good(proof['accepted'] and proof['status']=='PASS_WITH_REVIEWED_QA','real five-file NCIt QA proof accepts a later official comparison')
        good(not result['comparison']['validation']['passed'] and proof['proof']['post_qa_validation']['passed'],'unknown raw termgroup is resolved only in the reviewed disposable view')
        good(proof['raw_acceptance']['status']=='SHADOW_VALIDATION_FAILED' and result==before,'original failed shadow validation and all pending output identities remain unchanged')
        records.review_binding(lock,result,comparison,proof)
        good(proof['late_comparison_content_sha256']==records.digest(comparison),'QA acceptance binds this particular later comparison')
        good(proof['accepted_output_stage']=='temporary-post-inversion-QA-view' and not proof['persistent_application_authorized'],'later QA review grants no persistent source rewrite')
        good(proof['qa_decision']==decision and records.digest(proof['qa_decision'])==proof['proof']['decision_sha256'],
             'durable review preserves the complete exact before/after QA decision ledger')
        good(not list(scratch.iterdir()),'later QA review removes every disposable class/sort file')
        reject(lambda:evaluate(lock,target,result,'nci-reviewed-qa-v1',scratch_parent=scratch,qa_decision=decision),
               'shadow QA cannot review before a verified official comparison exists')
        bad=copy.deepcopy(comparison);bad['reference_artifact']['data']['reference_stage']='insertion-package'
        bad['reference_artifact_sha256']=records.digest(bad['reference_artifact']);bad.pop('report_sha256');bad['report_sha256']=records.digest(bad)
        reject(lambda:evaluate(lock,target,result,'nci-reviewed-qa-v1',scratch_parent=scratch,qa_decision=decision,late_comparison=bad),
               'resealed insertion-stage reference cannot approve later QA')
        bad=copy.deepcopy(decision);bad['review_status']='proposed'
        reject(lambda:evaluate(lock,target,result,'nci-reviewed-qa-v1',scratch_parent=scratch,qa_decision=bad,late_comparison=comparison),
               'a later reference does not authorize an unreviewed QA decision')
        bad=copy.deepcopy(proof);bad['late_comparison_content_sha256']='0'*64;bad.pop('review_content_sha256');bad['review_content_sha256']=records.digest(bad)
        reject(lambda:records.review_binding(lock,result,comparison,bad),'QA approval for a different comparison cannot close the test')
        bad=copy.deepcopy(proof);bad.pop('qa_decision');bad.pop('review_content_sha256');bad['review_content_sha256']=records.digest(bad)
        reject(lambda:records.review_binding(lock,result,comparison,bad),'a missing exact QA ledger cannot authorize closure despite a saved proof hash')
        closed,done,unchanged=handoff(lock,target,result,comparison,'nci-reviewed-qa-v1',decision)
        good(closed['accepted_output_stage']=='temporary-post-inversion-QA-view' and done['files_removed']==1 and unchanged,
             'NCIt reviewed temporary QA result completes actual closure and obsolete-bulk retirement without rewriting the raw failure')
    with tempfile.TemporaryDirectory(prefix='shadow-mth-proof-') as temporary:
        lock,target,result,diagnostic,scratch=mth.fixture(Path(temporary).resolve())
        comparison=prepare(lock,target,result,'execute_release_mth');before=copy.deepcopy(result)
        proof=evaluate(lock,target,result,'mth-retained-identity-v1',scratch_parent=scratch,late_comparison=comparison)
        good(proof['accepted'] and proof['status']=='PASS_WITH_VERIFIED_CORRECTIONS','real 23-file MTH native-derived proof accepts a later official comparison')
        good(proof['exact_outputs']==14 and proof['compared_outputs']==23 and proof['proof']['every_difference_explained'],
             'all nine corrected files and fourteen exact files remain required')
        good(result==before and proof['raw_acceptance']['status']=='SHADOW_VALIDATED_COMPARISON_PENDING','MTH correction review preserves the original pending result')
        records.review_binding(lock,result,comparison,proof)
        good(proof['proof']['scratch_removed'] and not list(scratch.iterdir()),'complete later MTH proof removes native comparison scratch')
        reject(lambda:evaluate(lock,target,result,'exact-v1',late_comparison=comparison),'exact policy cannot silently approve later MTH corrections')
        reject(lambda:evaluate(lock,target,result,'mth-retained-identity-v1',diagnostic,scratch,late_comparison=comparison),
               'historical diagnostic cannot be reused for a new shadow comparison')
        closed,done,unchanged=handoff(lock,target,result,comparison,'mth-retained-identity-v1')
        good(closed['acceptance_status']=='PASS_WITH_VERIFIED_CORRECTIONS' and done['files_removed']==1 and unchanged,
             'MTH complete native-derived review closes and retires obsolete test bulk while preserving original pending evidence')
        changed=target/'src/attributes.src';raw=changed.read_bytes();changed.write_bytes(raw+b'changed\n')
        reject(lambda:evaluate(lock,target,result,'mth-retained-identity-v1',scratch_parent=scratch,late_comparison=comparison),
               'changed retained MTH output cannot inherit later correction acceptance')
        changed.write_bytes(raw)
        archive=Path(comparison['reference_artifact']['files'][0]['uri'].removeprefix('file://'));raw=archive.read_bytes();archive.write_bytes(raw+b'tampered')
        reject(lambda:evaluate(lock,target,result,'mth-retained-identity-v1',scratch_parent=scratch,late_comparison=comparison),
               'complete official archive is physically reverified before later correction review')
    print(json.dumps({'passed':len(checks),'checks':checks},indent=2))


if __name__=='__main__':check()
