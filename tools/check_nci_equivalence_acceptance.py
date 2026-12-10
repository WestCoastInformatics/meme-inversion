#!/usr/bin/env python3
"""NCIt content-equivalence acceptance and real confined shadow handoffs."""
import copy
import json
from unittest.mock import patch

import check_native_nci_equivalence as fixtures
import check_shadow_reviews as shadow
import native_acceptance as acceptance
import release_operations as operations
import shadow_records as records
import verify_native_nci_equivalence as verifier

POLICY = 'nci-content-equivalence-v1'


def reseal_review(review):
    review.pop('review_content_sha256', None)
    review['review_content_sha256'] = records.digest(review)
    return review


def check():
    checks = []
    def good(value, label):
        assert value, label
        checks.append(label)
    def reject(action, label):
        try:
            action()
        except (ValueError, RuntimeError, KeyError, OSError, TypeError):
            checks.append(label)
            return
        raise AssertionError(label)
    with fixtures.fixture() as (lock, target, result, scratch):
        raw = copy.deepcopy(result)
        before = {str(p): (p.read_bytes(), p.stat().st_mode) for p in target.rglob('*') if p.is_file()}
        review = acceptance.evaluate(lock, target, result, POLICY)
        good(review['accepted'] and review['status'] == 'PASS_CONTENT_EQUIVALENT',
             'common historical policy accepts a complete fresh NCIt content-equivalence proof')
        good(review['exact_outputs'] == 3 and review['compared_outputs'] == 5 and
             review['accepted_output_stage'] == 'raw-inversion-src',
             'review retains three exact outputs and accepts only the unchanged raw inversion stage')
        good(review['proof']['passed'] and review['proof']['input_validation']['passed'] and
             review['proof']['output_validation']['passed'] and review['proof']['generated_id_reference_safety']['passed'],
             'common acceptance requires complete physical validation and generated-ID reference safety')
        good(result == raw and review['raw_acceptance']['status'] == 'DIFFERENCES_REQUIRE_REVIEW' and
             not review.get('qa_decision') and not review['proof']['qa_adjustment_applied'],
             'original strict differences remain unchanged without an invented QA ledger')
        good(not review['native_data_modified'] and not review['raw_comparison_changed'] and
             not review['inversion_executed'] and not review['production_eligible'] and
             before == {str(p): (p.read_bytes(), p.stat().st_mode) for p in target.rglob('*') if p.is_file()} and
             not list(scratch.iterdir()), 'accepted equivalence changes no raw data modes or result and creates no scratch payload')
        reject(lambda: acceptance.evaluate(lock, target, result, 'exact-v1'),
               'strict exact policy still rejects the same two raw file differences')
        reject(lambda: acceptance.evaluate(lock, target, result, POLICY, qa_decision={}),
               'equivalence policy rejects even an empty supplied QA decision')
        reject(lambda: acceptance.evaluate(lock, target, result, POLICY, qa_decision={'review_status':'reviewed'}),
               'equivalence policy cannot apply a reviewed QA decision')
        reject(lambda: acceptance.evaluate(lock, target, result, POLICY, diagnostic={'status':'DIAGNOSTIC_ONLY'}),
               'equivalence policy cannot trust saved diagnostic equality flags')
        reject(lambda: acceptance.evaluate(lock, target, result, 'nci-reviewed-qa-v1'),
               'QA adjustment policy still requires its own actual exact-row reviewed decision')
        path = target / 'src/attributes.src'
        path.write_bytes(path.read_bytes().replace(b'|First|', b'|Other|'))
        reject(lambda: acceptance.evaluate(lock, target, result, POLICY),
               'fresh review rejects retained output changed after terminal result')
    with fixtures.fixture() as (lock, target, result, scratch):
        result['comparison']['validation']['passed'] = False
        review = acceptance.evaluate(lock, target, result, POLICY)
        good(not review['accepted'] and review['status'] == 'REVIEW_REQUIRED',
             'NCIt equivalence cannot waive recorded raw source validation failure')
    for label, change in [
        ('common policy rejects incomplete source proof', lambda p:p.update(passed=False)),
        ('common policy rejects incomplete difference explanation', lambda p:p.update(every_difference_explained=False)),
        ('common policy rejects failed fresh input validation', lambda p:p['input_validation'].update(passed=False)),
        ('common policy rejects failed fresh output validation', lambda p:p['output_validation'].update(passed=False)),
        ('common policy rejects unsafe generated-ID references', lambda p:p['generated_id_reference_safety'].update(passed=False)),
        ('common policy rejects helper raw-data mutation flag', lambda p:p.update(native_data_modified=True)),
        ('common policy rejects helper raw-comparison mutation flag', lambda p:p.update(raw_comparison_changed=True)),
        ('common policy rejects helper QA application flag', lambda p:p.update(qa_adjustment_applied=True)),
    ]:
        with fixtures.fixture() as (lock, target, result, scratch):
            proof = verifier.verify(lock, target, result)
            change(proof)
            with patch.object(verifier, 'verify', return_value=proof):
                reject(lambda: acceptance.evaluate(lock, target, result, POLICY), label)
    with fixtures.fixture() as (lock, target, result, scratch):
        comparison = shadow.prepare(lock, target, result, 'execute_release_nci')
        raw = copy.deepcopy(result)
        review = shadow.evaluate(lock, target, result, POLICY, late_comparison=comparison)
        good(review['accepted'] and review['status'] == 'PASS_CONTENT_EQUIVALENT' and
             result == raw and result['acceptance']['status'] == 'SHADOW_VALIDATED_COMPARISON_PENDING',
             'later official equivalence accepts a real five-file shadow while preserving its original pending verdict')
        records.review_binding(lock, result, comparison, review)
        good(review['accepted_output_stage'] == 'raw-inversion-src' and
             review['late_comparison_content_sha256'] == records.digest(comparison),
             'durable content review binds the particular later comparison and raw stage')
        for label, change in [
            ('closure rejects proof labeled with another source', lambda p:p.update(source='MTH')),
            ('closure rejects proof labeled with another version', lambda p:p.update(version='NCI_2032_04C')),
            ('closure rejects proof labeled with another run', lambda p:p.update(run_id='another-run')),
            ('closure rejects proof for another frozen lock', lambda p:p.update(lock_sha256='0'*64)),
            ('closure rejects proof for another raw result', lambda p:p.update(raw_result_content_sha256='0'*64)),
            ('closure rejects proof for another reference artifact', lambda p:p.update(reference_artifact_sha256='0'*64)),
            ('closure rejects proof for another later comparison', lambda p:p.update(late_comparison_content_sha256='0'*64)),
            ('closure rejects failed source-proof validation', lambda p:p['output_validation'].update(passed=False)),
            ('closure rejects failed source-input validation', lambda p:p['input_validation'].update(passed=False)),
            ('closure rejects unsafe proof endpoint inventory', lambda p:p['generated_id_reference_safety'].update(passed=False)),
            ('closure rejects proof claiming a QA adjustment', lambda p:p.update(qa_adjustment_applied=True)),
            ('closure rejects proof candidate identity mismatch', lambda p:p['comparison']['src/contexts.src']['candidate'].update(sha256='0'*64)),
            ('closure rejects proof reference identity mismatch', lambda p:p['comparison']['src/attributes.src']['reference'].update(sha256='0'*64)),
        ]:
            bad = copy.deepcopy(review)
            change(bad['proof'])
            reseal_review(bad)
            reject(lambda: records.review_binding(lock, result, comparison, bad), label)
        bad = copy.deepcopy(review)
        bad['accepted_output_stage'] = 'temporary-post-inversion-QA-view'
        reseal_review(bad)
        reject(lambda: records.review_binding(lock, result, comparison, bad),
               'equivalence proof cannot close as a temporary QA-adjusted output')
        reject(lambda: shadow.evaluate(lock, target, result, POLICY),
               'shadow equivalence cannot proceed without the verified later reference')
        closed, done, unchanged = shadow.handoff(lock, target, result, comparison, POLICY)
        good(closed['acceptance_status'] == 'PASS_CONTENT_EQUIVALENT' and
             closed['accepted_output_stage'] == 'raw-inversion-src' and unchanged,
             'actual common review and closure preserve original pending raw result and accept unchanged raw outputs')
        good(done['status'] == 'RETIRED_TEST_BULK' and done['files_removed'] == 1 and
             not done['new_archive_created'] and not done['s3_upload'],
             'actual confined retirement removes only obsolete rollback bulk after complete equivalence closure')
        retained = target / 'src/contexts.src'
        retained.write_bytes(retained.read_bytes().replace(b'|isa|',b'|xyz|'))
        reject(lambda: shadow.evaluate(lock, target, result, POLICY, late_comparison=comparison),
               'a closed equivalence review cannot be reused after retained current output changes')
    print(json.dumps({'passed':len(checks), 'checks':checks}, indent=2))


if __name__ == '__main__':
    check()
