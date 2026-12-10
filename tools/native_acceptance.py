#!/usr/bin/env python3
"""Separate acceptance review of completed native output; preserve raw results."""
import copy
import hashlib
import os
from pathlib import Path

import release_manifest as manifests

POLICIES = {
    'exact-v1': {'source':None, 'method':'exact'},
    'mth-retained-identity-v1': {'source':'MTH', 'method':'native-derived-retained-identity'},
    'nci-reviewed-qa-v1': {'source':'NCI','method':'reviewed-exact-row-qa-view'},
    'nci-content-equivalence-v1': {'source':'NCI','method':'complete-content-and-generated-id-proof'},
}


def require(value, message):
    if not value:raise ValueError(message)


def evaluate(lock, target, result, policy, diagnostic=None, scratch_parent=None, progress=lambda message:None, qa_decision=None, late_comparison=None):
    if 'records' in result:result = result['records']['result.json']
    require(policy in POLICIES, 'Unknown reviewed acceptance policy')
    require(lock.get('artifact_type') == 'ncimeta-native-release-lock' and
            lock.get('lock_sha256') == manifests.digest({k:v for k,v in lock.items() if k != 'lock_sha256'}), 'Frozen native lock differs')
    config = lock['configuration'];target = Path(target)
    require(lock['manifest']['purpose'] in ('historical-replay','shadow'),'Unsupported native review purpose')
    if lock['manifest']['purpose']=='historical-replay':
        require(config.get('replay',{}).get('comparison_profile')=='exact','Historical native review requires strict exact comparison')
    require(target.name == config['version'] and lock['manifest']['configuration'] == config and
            lock['manifest_sha256'] == manifests.digest(lock['manifest']) and
            lock['plan_sha256'] == manifests.digest(lock['plan']), 'Frozen source/manifest/plan differs')
    require((result['source'],result['version'],result['run_id'],result['lock_sha256']) ==
            (config['source'],config['version'],lock['run_id'],lock['lock_sha256']), 'Completed result belongs to another request')
    require(POLICIES[policy]['source'] in (None,config['source']), 'Acceptance policy belongs to another source')
    require(result.get('declared_inputs_unchanged') is True and result.get('insertion_executed') is False and
            result.get('production_eligible') is False, 'Input integrity or dev-only execution facts missing')
    require(result.get('stages') and len(result['stages']) == len(lock['plan']['stages']) and
            all(item['exit_status'] == 0 for item in result['stages']), 'All declared native stages must complete successfully')
    from shadow_records import reference_context
    reference,comparison,comparison_acceptance=reference_context(lock,result,late_comparison)
    verified=None
    if late_comparison is not None:
        from compare_shadow import verify_report
        verified=verify_report(lock,target,result,late_comparison)
        require(result['comparison']['output_budget']['within_budget'] is True,'Review cannot waive an exceeded shadow output budget')
    require((reference['artifact_type'],reference['source'],reference['version'],reference['data'].get('reference_stage')) ==
            ('reference-inversion',config['source'],config['version'],'inversion-src'), 'Current pre-insertion official reference required')
    expected = {item['role']:item for item in reference['files']};files = comparison['files']
    require(set(expected) == set(files) == set(lock['plan']['output_files']), 'Complete output coverage required')
    for name,item in files.items():
        manifests._relative(name)
        require(all(item['reference'][key] == expected[name][key] for key in ('sha256','bytes')), 'Official reference descriptor differs')
        exact = all(item['candidate'][key] == item['reference'][key] for key in ('sha256','bytes'))
        require(type(item['exact_match']) is bool and item['exact_match'] == exact, 'Exact-match flag differs from hashes')
    review = {'schema_version':1, 'artifact_type':'ncimeta-native-acceptance-review',
        'source':config['source'], 'version':config['version'], 'run_id':lock['run_id'], 'lock_sha256':lock['lock_sha256'],
        'policy':policy, 'raw_result_content_sha256':manifests.digest(result), 'raw_acceptance':copy.deepcopy(result['acceptance']),
        'raw_comparison_changed':False, 'native_data_modified':False, 'inversion_executed':False,
        'production_eligible':False, 'issues':[], 'status':'REVIEW_REQUIRED', 'accepted':False,
        'exact_outputs':sum(item['exact_match'] for item in files.values()), 'compared_outputs':len(files),
        'scope':'Acceptance of this preserved-input dev inversion only; operational preparation, QA and insertion remain separate gates.'}
    if late_comparison is not None:
        review.update(late_comparison_content_sha256=manifests.digest(late_comparison),
                      comparison_id=late_comparison['comparison_id'],reference_artifact_sha256=manifests.digest(reference),
                      comparison_acceptance=copy.deepcopy(comparison_acceptance))
    if not result['comparison']['validation']['passed'] and policy!='nci-reviewed-qa-v1':
        review['issues'].append({'code':'OUTPUT_VALIDATION_FAILED','message':'Resolve the recorded source/QA findings before acceptance.'})
        review['review_content_sha256'] = manifests.digest(review)
        return review
    snapshots = {name:manifests._stamp((target/name).lstat()) for name in files}
    if policy == 'exact-v1':
        require(all(item['exact_match'] for item in files.values()) and comparison_acceptance['status'] == 'PASS_EXACT', 'Exact policy cannot accept differences')
        for name,item in files.items():
            with manifests._open(target/name) as handle:
                before = manifests._stamp(os.fstat(handle.fileno()))
                actual = manifests._hash_stream(handle)
                require(actual == (item['candidate']['sha256'],item['candidate']['bytes']), 'Retained output changed')
                require(manifests._stamp(os.fstat(handle.fileno())) == before == manifests._stamp((target/name).lstat()), 'Retained output changed during review')
        review.update(status='PASS_EXACT',accepted=True)
    elif policy=='mth-retained-identity-v1':
        require(lock['source_profile'] == 'mth-prepared-inputs-v1', 'Unreviewed MTH native capability')
        if diagnostic is None and late_comparison is not None:
            from diagnose_native_mth import diagnose
            diagnostic=diagnose(lock,target,result,progress=progress,late_comparison=late_comparison)
        require(diagnostic is not None and scratch_parent is not None, 'Full MTH diagnostic and external scratch parent required')
        from explain_native_mth import explain
        proof = explain(lock,target,result,diagnostic,scratch_parent,progress=progress,late_comparison=late_comparison)
        require(proof['every_difference_explained'] and proof['scratch_removed'] and not proof['acceptance_changed'] and
                not proof['native_data_modified'], 'Incomplete correction proof')
        review.update(status='PASS_WITH_VERIFIED_CORRECTIONS',accepted=True,proof=proof)
    elif policy=='nci-content-equivalence-v1':
        require(lock['source_profile']=='nci-publisher-inputs-v1' and qa_decision is None and diagnostic is None,
                'NCIt content equivalence requires a fresh proof without a QA decision or saved diagnostic')
        from verify_native_nci_equivalence import verify
        proof=verify(lock,target,result,progress=progress,late_comparison=late_comparison)
        require(proof['artifact_type']=='ncimeta-native-nci-equivalence-proof' and
                (proof['source'],proof['version'],proof['run_id'],proof['lock_sha256'])==
                (config['source'],config['version'],lock['run_id'],lock['lock_sha256']) and
                proof['raw_result_content_sha256']==manifests.digest(result) and
                proof['reference_artifact_sha256']==manifests.digest(reference) and
                proof['late_comparison_content_sha256']==(manifests.digest(late_comparison) if late_comparison is not None else None) and
                proof['passed'] and proof['every_difference_explained'] and
                proof['input_validation']['passed'] and proof['output_validation']['passed'] and
                proof['generated_id_reference_safety']['passed'] and not proof['qa_adjustment_applied'] and
                not proof['scratch_created'] and proof['scratch_removed'] and
                not proof['native_data_modified'] and not proof['raw_comparison_changed'] and not proof['acceptance_changed'],
                'Incomplete NCIt content equivalence proof')
        review.update(status='PASS_CONTENT_EQUIVALENT',accepted=True,proof=proof,
                      accepted_output_stage='raw-inversion-src')
    else:
        require(lock['source_profile']=='nci-publisher-inputs-v1' and qa_decision is not None and scratch_parent is not None,
                'Reviewed exact NCIt QA decision and external temporary workspace required')
        from apply_native_nci_qa import apply_and_validate
        proof=apply_and_validate(lock,target,result,qa_decision,scratch_parent,progress=progress,late_comparison=late_comparison)
        require(proof['passed'] and proof['post_qa_validation']['passed'] and proof['scratch_removed'] and
                not proof['native_data_modified'] and not proof['raw_comparison_changed'], 'Incomplete NCIt QA view proof')
        review.update(status='PASS_WITH_REVIEWED_QA',accepted=True,proof=proof,
                      qa_decision=copy.deepcopy(qa_decision),persistent_application_authorized=False,
                      accepted_output_stage='temporary-post-inversion-QA-view')
    require(all(manifests._stamp((target/name).lstat()) == before for name,before in snapshots.items()),
            'Output set changed during the complete acceptance review')
    if verified is not None:
        from compare_shadow import verify_snapshots
        verify_snapshots(verified)
    review['review_content_sha256'] = manifests.digest(review)
    return review
