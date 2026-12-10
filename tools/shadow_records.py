#!/usr/bin/env python3
"""Small immutable shadow evidence bindings, shared with retention transports."""
import hashlib
import json
import os
from pathlib import Path,PurePosixPath
import re
import stat
from urllib.parse import unquote,urlsplit

import archive_retained_source as storage


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',', ':'),ensure_ascii=True,allow_nan=False).encode()).hexdigest()


def require(value,message):
    if not value:raise ValueError(message)


def _stamp(info):
    # Retention's storage capture intentionally survives chmod during resumption.
    # Read-only evidence fences also need ctime to detect restored-mtime edits.
    return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns,info.st_mode)


def identity(value):
    require(isinstance(value,str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{1,70}',value),'Invalid shadow child identity')
    return value


def sealed(value,key):
    require(value.get(key)==digest({k:v for k,v in value.items() if k!=key}),'Shadow evidence content hash differs: '+key)


def reference_stage(reference,version):
    """A role/stage label cannot substitute for the actual selected bytes' origin."""
    direct={};seen=set()
    for item in reference['files']:
        role=item['role'];storage._relative(role)
        if item.get('archive_format'):
            member=item['archive_member'];storage._relative(member)
            require((item['uri'],member) not in seen,'Two official roles select one archive member');seen.add((item['uri'],member))
            if member!=version+'/'+role:
                proof=reference['data'].get('attribute_stage_proof',{})
                require(role=='src/attributes.src' and member==version+'/src/attributes.orig' and
                        proof.get('original_member')==member and proof.get('original_sha256')==item['sha256'] and
                        proof.get('archive_sha256')==item['archive_sha256'],
                        'Official archive member is outside the proven current inversion stage')
        else:
            require('insert' not in PurePosixPath(unquote(urlsplit(item['uri']).path)).parts,
                    'Insertion-folder files cannot stand in for pre-insertion output')
            require(item['uri'] not in seen,'Two official roles select one cached file');seen.add(item['uri'])
            direct[role]={k:item[k] for k in ('uri','sha256','bytes')}
    if direct:
        proof=reference['data'].get('file_stage_proof',{})
        require(proof.get('review_status')=='reviewed' and all(isinstance(proof.get(k),str) and proof[k].strip() and
                len(proof[k])<=4096 and not any(ord(c)<32 for c in proof[k]) for k in ('review_id','basis')) and
                proof.get('files')==direct,'Direct official files require reviewed pre-insertion provenance bound to every URI/hash/size')


def comparison_context(lock,result,report):
    """Bind a complete later comparison to the unchanged original shadow result."""
    sealed(lock,'lock_sha256');sealed(report,'report_sha256')
    require('reference_artifact' in report and 'raw_result_content_sha256' in report,
            'Create a fresh compare-shadow receipt for lifecycle review; this older receipt lacks reference/result bindings')
    config=lock['configuration'];identity(report['comparison_id'])
    require(lock['manifest']['purpose']=='shadow' and 'replay' not in config,'A reference-free shadow lock is required')
    require((report.get('artifact_type'),report.get('source'),report.get('version'),report.get('parent_run_id'),report.get('lock_sha256'))==
            ('ncimeta-shadow-comparison',config['source'],config['version'],lock['run_id'],lock['lock_sha256']), 'Later comparison belongs to another request')
    require(report['comparison_id']!=lock['run_id'] and report.get('raw_result_content_sha256')==digest(result), 'Later comparison does not bind the exact original result')
    require(result.get('run_id')==lock['run_id'] and result.get('lock_sha256')==lock['lock_sha256'] and
            result.get('source')==config['source'] and result.get('version')==config['version'], 'Original shadow result identity differs')
    require(result.get('declared_inputs_unchanged') is True and result.get('insertion_executed') is False and result.get('production_eligible') is False and
            result.get('stages') and len(result['stages'])==len(lock['plan']['stages']) and all(x.get('exit_status')==0 for x in result['stages']),
            'A complete dev-only native conversion with unchanged declared inputs is required')
    require(result['comparison'].get('comparison_status')=='PENDING_OFFICIAL_REFERENCE' and
            result['acceptance'].get('comparison_complete') is False and result['acceptance'].get('accepted') is False,
            'Original result must retain its pending shadow verdict')
    require(report.get('comparison_complete') is True and report.get('production_eligible') is False and
            report.get('reference_attached_after_execution') is True and report.get('original_shadow_result_changed') is False and
            report.get('native_inversion_repeated') is False and report.get('source_data_changed') is False,
            'Later comparison has unsupported execution or mutation facts')
    reference=report['reference_artifact']
    require(report.get('reference_artifact_sha256')==digest(reference),'Later reference artifact hash differs')
    require((reference.get('artifact_type'),reference.get('source'),reference.get('version'),reference.get('data',{}).get('reference_stage'))==
            ('reference-inversion',config['source'],config['version'],'inversion-src'), 'Later reference source/version/stage differs')
    require(reference.get('provenance',{}).get('evidence_kind')!='synthetic-fixture','Synthetic reference cannot close a shadow run')
    reference_stage(reference,config['version'])
    refs={x['role']:x for x in reference['files']};files=report['comparison']['files'];original=result['comparison']['files']
    require(len(refs)==len(reference['files']) and set(refs)==set(files)==set(original)==set(lock['plan']['output_files']),
            'Later comparison needs every output exactly once')
    for name,item in files.items():
        storage._relative(name)
        require(item['candidate']==original[name]['candidate'] and original[name]['reference'] is None and original[name]['exact_match'] is None,
                'Later comparison changed the original candidate identity')
        for key in ('candidate','reference'):
            value=item[key]
            require(set(value)=={'sha256','bytes'} and isinstance(value['sha256'],str) and re.fullmatch('[0-9a-f]{64}',value['sha256']) and
                    type(value['bytes']) is int and value['bytes']>=0,'Complete typed output identities required')
        require(item['reference']=={k:refs[name][k] for k in ('sha256','bytes')},'Later comparison reference differs from artifact')
        require(type(item['exact_match']) is bool and item['exact_match']==(item['candidate']==item['reference']), 'Later exact-match flag differs')
    require(report['comparison']['validation']==result['comparison']['validation'],'Later comparison changed physical validation')
    passed=(result['comparison']['validation']['passed'] and result['comparison']['output_budget']['within_budget'] and
            all(x['exact_match'] for x in files.values()))
    require(report.get('accepted') is bool(passed) and report.get('status')==('PASS_EXACT' if passed else 'DIFFERENCES_REQUIRE_REVIEW'),
            'Later verdict contradicts complete comparison/validation/budget')
    return reference,report['comparison'],{'status':report['status'],'production_eligible':False,'historical_correction_waivers_applied':False}


def reference_context(lock,result,late_comparison=None):
    if lock['manifest'].get('purpose')=='shadow':
        require(late_comparison is not None,'A verified later comparison is required for shadow review')
        return comparison_context(lock,result,late_comparison)
    require(late_comparison is None,'A historical request cannot consume a later shadow comparison')
    config=lock['configuration']
    require(config['replay'].get('reference_stage','inversion-src')=='inversion-src' and config['replay'].get('comparison_profile','exact')=='exact',
            'Only strict pre-insertion comparison is supported')
    return lock['manifest']['artifacts'][config['replay']['reference_ref']],result['comparison'],result['acceptance']


def review_binding(lock,result,comparison,review):
    comparison_context(lock,result,comparison);sealed(review,'review_content_sha256')
    require((review.get('artifact_type'),review.get('run_id'),review.get('lock_sha256'),review.get('source'),review.get('version'))==
            ('ncimeta-native-acceptance-review',lock['run_id'],lock['lock_sha256'],lock['request']['source'],lock['request']['version']),
            'Review belongs to another shadow request')
    require(review.get('late_comparison_content_sha256')==digest(comparison) and review.get('raw_result_content_sha256')==digest(result) and
            review.get('reference_artifact_sha256')==comparison['reference_artifact_sha256'] and review.get('raw_acceptance')==result['acceptance'],
            'Review does not bind the original result and later comparison')
    require(review.get('accepted') is True and review.get('production_eligible') is False and review.get('native_data_modified') is False and
            review.get('raw_comparison_changed') is False and review.get('inversion_executed') is False,'Review is unresolved or changed native data')
    choices={'exact-v1':('PASS_EXACT',None),'mth-retained-identity-v1':('PASS_WITH_VERIFIED_CORRECTIONS','MTH'),
             'nci-reviewed-qa-v1':('PASS_WITH_REVIEWED_QA','NCI'),
             'nci-content-equivalence-v1':('PASS_CONTENT_EQUIVALENT','NCI')}
    require(review.get('policy') in choices,'Unknown shadow review policy')
    status,source=choices[review['policy']]
    require(review['status']==status and source in (None,lock['request']['source']),'Review policy/verdict/source differs')
    if review['policy']=='exact-v1':require(comparison['accepted'] is True,'Exact review cannot waive differences')
    else:
        proof=review['proof']
        require(proof.get('lock_sha256')==lock['lock_sha256'] and proof.get('raw_result_content_sha256')==digest(result) and
                proof.get('scratch_removed') is True and proof.get('native_data_modified') is False,'Incomplete source review proof')
        if review['policy']=='nci-content-equivalence-v1':
            require(proof.get('artifact_type')=='ncimeta-native-nci-equivalence-proof' and proof.get('passed') is True and
                    (proof.get('source'),proof.get('version'),proof.get('run_id'))==
                    ('NCI',lock['configuration']['version'],lock['run_id']) and
                    proof.get('every_difference_explained') is True and proof.get('input_validation',{}).get('passed') is True and
                    proof.get('output_validation',{}).get('passed') is True and
                    proof.get('generated_id_reference_safety',{}).get('passed') is True and
                    proof.get('qa_adjustment_applied') is False and proof.get('scratch_created') is False and
                    proof.get('raw_comparison_changed') is False and proof.get('acceptance_changed') is False and
                    proof.get('late_comparison_content_sha256')==digest(comparison) and
                    proof.get('reference_artifact_sha256')==comparison['reference_artifact_sha256'] and
                    review.get('accepted_output_stage')=='raw-inversion-src' and 'qa_decision' not in review,
                    'Incomplete unchanged-output NCIt equivalence proof')
            compared=proof['comparison'];files=comparison['comparison']['files']
            require(set(compared)==set(files)=={'src/classes_atoms.src','src/relationships.src','src/mergefacts.src',
                                               'src/attributes.src','src/contexts.src'},'Incomplete NCIt equivalence output scope')
            for role,item in files.items():
                require(all({key:compared[role][side][key] for key in ('sha256','bytes')}==item[side]
                            for side in ('candidate','reference')) and
                        compared[role]['ordered_bytes_equal'] is item['exact_match'],
                        'NCIt proof output identity differs from the later comparison')
            require(all(compared[role]['ordered_bytes_equal'] is True for role in
                        ('src/classes_atoms.src','src/relationships.src','src/mergefacts.src')) and
                    compared['src/contexts.src']['full_row_multiset']['equal_preserving_all_row_bytes_and_multiplicity'] is True,
                    'NCIt exact files or complete context rows differ')
            attrs=compared['src/attributes.src']['attribute_views']
            require(attrs['all_rows_dropping_only_generated_id']['equal_preserving_all_row_bytes_and_multiplicity'] is True and
                    attrs['positive_unique_ids_and_digests_valid_on_both_sides'] is True and
                    attrs['same_generated_identifier_set'] is True and attrs['non_context_full_rows_ordered_equal'] is True,
                    'NCIt attribute equivalence contract differs')
        elif source=='MTH':require(proof.get('every_difference_explained') is True and proof.get('acceptance_changed') is False,'Incomplete native-derived correction proof')
        else:require(proof.get('passed') is True and proof.get('post_qa_validation',{}).get('passed') is True and
                     review.get('accepted_output_stage')=='temporary-post-inversion-QA-view' and review.get('persistent_application_authorized') is False,
                     'Incomplete disposable QA-view proof')
        if review['policy']=='nci-reviewed-qa-v1':
            decision=review.get('qa_decision')
            require(isinstance(decision,dict) and digest(decision)==proof.get('decision_sha256') and
                    decision.get('lock_sha256')==lock['lock_sha256'] and decision.get('review_status')=='reviewed' and
                    decision.get('application_authorized') is False,'Exact reviewed QA ledger is missing from the durable review')
    return review['status'],review.get('accepted_output_stage','raw-inversion-src')


def read_record(path):
    path=Path(path);storage._safe_directory(path.parent)
    before=_stamp(path.lstat())
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as handle:
        require(stat.S_ISREG(os.fstat(handle.fileno()).st_mode) and _stamp(os.fstat(handle.fileno()))==before,
                'Shadow record is not an unchanged regular file')
        raw=handle.read(64*1024**2+1)
        require(len(raw)<=64*1024**2,'Shadow JSON record exceeds its bounded size')
        require(_stamp(os.fstat(handle.fileno()))==before==_stamp(path.lstat()),'Shadow record changed while reading')
    # storage's JSON reader rejects duplicate keys and unsupported physical paths.
    value=storage._load(path)
    require(hashlib.sha256(raw).hexdigest()==storage._file_sha(path),'Shadow record changed while reading')
    require(json.loads(raw)==value,'Shadow record changed while parsing')
    require(_stamp(path.lstat())==before,'Shadow record was replaced while parsing')
    return value,{'path':str(path),'sha256':hashlib.sha256(raw).hexdigest()}


def verify_pins(pins):
    for pin in pins:
        _,current=read_record(pin['path'])
        require(current==pin,'Shadow operation evidence changed')


def output_stamps(lock,target):
    watched={}
    for name in lock['plan']['output_files']:
        storage._relative(name);path=Path(target)/name;storage._safe_directory(path.parent)
        require(stat.S_ISREG(path.lstat().st_mode),'Native output must be a regular file')
        watched[path]=_stamp(path.lstat())
    return watched


def verify_output_stamps(watched):
    require(all(_stamp(path.lstat())==before for path,before in watched.items()),'Native output set changed during the operation')


def child(root,child_id,name,parent_id,expected=None):
    folder=Path(root)/'qa/replay-requests'/identity(child_id)
    value,pin=read_record(folder/name);state,state_pin=read_record(folder/'status.json')
    require(state.get('status')=='complete' and state.get('run_id')==child_id and state.get('parent_run_id')==parent_id,
            'Shadow child operation is incomplete or belongs to another parent')
    if expected is not None:require(value==expected,'Supplied shadow evidence differs from the server record')
    return value,[pin,state_pin]


def closure_context(root,lock,path,checksum):
    """Verify a pinned closure and current candidate for archive/bulk retirement."""
    require(path is not None and isinstance(checksum,str),'Shadow cleanup requires a pinned completed closure')
    record,pin=read_record(path);sealed(record,'closure_content_sha256')
    require(pin['sha256']==checksum,'Pinned shadow closure file differs')
    folder=Path(root)/'qa/replay-requests'
    require(Path(path)==folder/identity(record['closure_id'])/'shadow-closure.json','Closure is outside its common control directory')
    closed,pins=child(root,record['closure_id'],'shadow-closure.json',lock['run_id'],record)
    require(pins[0]==pin,'Closure bytes changed after checking the external checksum')
    original,original_pin=read_record(folder/lock['run_id']/'result.json');pins.append(original_pin)
    state,state_pin=read_record(folder/lock['run_id']/'status.json');pins.append(state_pin)
    require(state.get('status')=='complete','Only a completed shadow run can have an accepted closure')
    comparison,more=child(root,record['comparison_id'],'shadow-comparison.json',lock['run_id']);pins+=more
    comparison_pin=more[0]
    reference,_,_=comparison_context(lock,original,comparison)
    require(comparison.get('parent_result_sha256')==original_pin['sha256'],'Later comparison binds another result file')
    status,stage=comparison['status'],'raw-inversion-src'
    review_hash=None
    if record.get('review_id') is not None:
        review,more=child(root,record['review_id'],'acceptance-review.json',lock['run_id']);pins+=more
        status,stage=review_binding(lock,original,comparison,review);review_hash=digest(review)
        require(review.get('parent_result_sha256')==original_pin['sha256'],'Review binds another parent result file')
        require(review.get('comparison_receipt_file_sha256')==comparison_pin['sha256'],'Review binds another comparison file')
    else:require(comparison['accepted'] is True,'Unreviewed differences cannot close a shadow test')
    require(record.get('artifact_type')=='ncimeta-shadow-closure' and record.get('status')=='CLOSED_SHADOW_TEST' and
            record.get('run_id')==lock['run_id'] and record.get('lock_sha256')==lock['lock_sha256'] and
            record.get('source')==lock['request']['source'] and record.get('version')==lock['request']['version'] and
            record.get('engine_ref')==lock['request']['engine_ref'] and record.get('manifest_sha256')==lock['manifest_sha256'] and
            record.get('parent_result_sha256')==original_pin['sha256'] and record.get('comparison_content_sha256')==digest(comparison) and
            record.get('review_content_sha256')==review_hash and record.get('reference_artifact')==reference and
            record.get('reference_artifact_sha256')==digest(reference) and record.get('acceptance_status')==status and
            record.get('accepted_output_stage')==stage and record.get('accepted') is True and record.get('production_eligible') is False and
            record.get('raw_result_changed') is False and record.get('data_deleted') is False,'Closure does not bind the completed reviewed test')
    outputs={k:v['candidate'] for k,v in original['comparison']['files'].items()}
    require(record.get('outputs')==outputs,'Closure output inventory differs from the original candidate')
    watched={}
    for name,expected in outputs.items():
        storage._relative(name);candidate=Path(root)/'sources'/lock['request']['version']/name
        storage._safe_directory(candidate.parent);before=_stamp(candidate.lstat());watched[candidate]=before
        with os.fdopen(os.open(candidate,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as handle:
            require(stat.S_ISREG(os.fstat(handle.fileno()).st_mode) and _stamp(os.fstat(handle.fileno()))==before,
                    'Closed candidate was replaced before hashing')
            actual=hashlib.sha256();size=0
            while True:
                raw=handle.read(4*1024**2)
                if not raw:break
                actual.update(raw);size+=len(raw)
            require(_stamp(os.fstat(handle.fileno()))==before==_stamp(candidate.lstat()),'Closed candidate changed while hashing')
        require({'sha256':actual.hexdigest(),'bytes':size}==expected,'Closed shadow candidate has changed: '+name)
    require(all(_stamp(path.lstat())==before for path,before in watched.items()),'Closed candidate changed during complete inventory')
    verify_pins(pins)
    return reference,pins
