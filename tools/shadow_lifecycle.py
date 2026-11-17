#!/usr/bin/env python3
"""Close an independently compared/reviewed shadow test; never delete its data."""
import hashlib
import json

import shadow_records as records


def capsule(lock,comparison,review,closure_id):
    from release_operations import freeze
    records.identity(closure_id)
    if lock['manifest']['purpose']!='shadow':raise ValueError('Only shadow runs use this closure command')
    occupied={lock['run_id'],comparison['comparison_id']}
    if review is not None:occupied.add(review['review_id'])
    if closure_id in occupied:raise ValueError('Closure requires a separate operation identity')
    return freeze('close-shadow',{'lock':lock,'comparison':comparison,'review':review,'closure_id':closure_id},
                  {'shadow_lifecycle.py','release_worker.py','compare_shadow.py'})


def run(capsule):
    import release_worker as worker
    from compare_shadow import verify_report,verify_snapshots
    from release_operations import operation_record,verify_planned_links
    from replay_process import runtime_lock
    records.sealed(capsule,'capsule_sha256');worker.legacy.guard()
    args=capsule['parameters'];lock=args['lock'];target=worker.verify_lock(lock)
    if lock['manifest']['purpose']!='shadow':raise ValueError('Only shadow runs can close through this operation')
    closure_id=records.identity(args['closure_id']);comparison=args['comparison'];review=args['review']
    if closure_id in {lock['run_id'],comparison['comparison_id']} or (review is not None and closure_id==review['review_id']):
        raise ValueError('Closure requires a separate operation identity')
    parent=worker.CONTROL/lock['run_id'];folder=worker.CONTROL/closure_id
    with runtime_lock(worker.ROOT):
        worker.legacy.idle();worker.legacy.runtime(lock);worker.verify_candidate_inputs(lock,target)
        verify_planned_links(lock,target)
        saved,pin=records.read_record(parent/'case.lock.json')
        if saved!=lock:raise ValueError('Parent lock differs')
        state,state_pin=records.read_record(parent/'status.json')
        if state.get('status')!='complete':raise ValueError('Shadow conversion must be complete before closure')
        original,result_pin=records.read_record(parent/'result.json');pins=[pin,state_pin,result_pin]
        with operation_record(folder,lock,closure_id,'closing-shadow'):
            watched=records.output_stamps(lock,target)
            _,comparison_pins=records.child(worker.ROOT,comparison['comparison_id'],'shadow-comparison.json',lock['run_id'],comparison)
            pins+=comparison_pins
            if comparison.get('parent_result_sha256')!=result_pin['sha256']:raise ValueError('Later comparison binds another result file')
            verified=verify_report(lock,target,original,comparison)
            status,stage=comparison['status'],'raw-inversion-src';review_hash=None;review_id=None
            if review is not None:
                review_id=review['review_id']
                _,more=records.child(worker.ROOT,review_id,'acceptance-review.json',lock['run_id'],review);pins+=more
                status,stage=records.review_binding(lock,original,comparison,review)
                if (review.get('parent_result_sha256')!=result_pin['sha256'] or
                        review.get('comparison_receipt_file_sha256')!=comparison_pins[0]['sha256']):
                    raise ValueError('Review does not bind the exact original/comparison files')
                review_hash=records.digest(review)
            elif comparison['accepted'] is not True:raise ValueError('Resolve differences through a completed source review before closure')
            worker.verify_candidate_inputs(lock,target);worker.legacy.runtime(lock)
            links=verify_planned_links(lock,target);verify_snapshots(verified);records.verify_pins(pins)
            records.verify_output_stamps(watched)
            closure={'schema_version':1,'artifact_type':'ncimeta-shadow-closure','status':'CLOSED_SHADOW_TEST',
                'source':lock['request']['source'],'version':lock['request']['version'],'run_id':lock['run_id'],
                'closure_id':closure_id,'lock_sha256':lock['lock_sha256'],'engine_ref':lock['request']['engine_ref'],
                'manifest_sha256':lock['manifest_sha256'],'parent_result_sha256':result_pin['sha256'],
                'comparison_id':comparison['comparison_id'],'comparison_content_sha256':records.digest(comparison),
                'review_id':review_id,'review_content_sha256':review_hash,
                'reference_artifact':comparison['reference_artifact'],'reference_artifact_sha256':comparison['reference_artifact_sha256'],
                'outputs':{k:v['candidate'] for k,v in original['comparison']['files'].items()},
                'acceptance_status':status,'accepted':True,'accepted_output_stage':stage,'production_eligible':False,
                'raw_result_changed':False,'data_deleted':False,'new_archive_created':False,'inversion_repeated':False,
                'runtime_files_reverified':169,'native_links_reverified':links,'apparatus_ref':capsule['apparatus_ref'],
                'scope':'Closed dev test and compact milestone only; raw evidence unchanged. Superseded test bulk may be separately planned for retirement; live inputs, current outputs and holds remain protected.'}
            closure['closure_content_sha256']=records.digest(closure)
            with (folder/'shadow-closure.json').open('x') as out:json.dump(closure,out,indent=2);out.write('\n')
            (folder/'shadow-closure.json').chmod(0o444)
            worker.legacy.save(folder/'status.json',{'status':'complete','source':closure['source'],'version':closure['version'],
                'run_id':closure_id,'parent_run_id':lock['run_id'],'acceptance':{'status':'CLOSED_SHADOW_TEST','accepted':True,'production_eligible':False}})
    return {'status':closure['status'],'run_id':lock['run_id'],'source':closure['source'],'version':closure['version'],
            'closure':closure,'closure_path':str(folder/'shadow-closure.json'),
            'closure_file_sha256':hashlib.sha256((folder/'shadow-closure.json').read_bytes()).hexdigest()}
