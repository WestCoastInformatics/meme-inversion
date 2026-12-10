# Reviewed NCIt QA and core shadow execution

The common native runner admits `purpose: shadow` without an official current-release inversion. A separate reviewed NCIt QA policy also validates an exact approved correction in a disposable view. The November 17 lifecycle increment connects later official comparison to source review, compact closure and explicit test-data cleanup. These capabilities are dev-only. Source algorithms, original conversion results and production remain unchanged.

## Shadow execution through the common commands

Use the same release manifest, source profile and configuration field names as historical native execution. Change `purpose` to `shadow`, omit `configuration.replay`, and remove every `reference-inversion` artifact. Inputs still require the source profile's complete publisher/prepared data, saved state, explicit inserted predecessor, history, reviewed decisions and allocation evidence. No current official output may be used as a constructor dependency.

Declare a planning budget in the selected `environment-profile` artifact's `data.shadow_resource_budget`:

```json
{
  "review_status": "reviewed",
  "review_id": "release-specific-capacity-review",
  "basis": "Recorded input sizes and reviewed output/scratch estimates",
  "output_bytes": 8589934592,
  "scratch_bytes": 17179869184
}
```

Those numbers illustrate the fields; they are not approved universal estimates. Record the actual review and estimates for the selected release. The worker keeps the existing source capacity floors, memory gate and disk reserve, and adds materialization, output and scratch estimates to its capacity calculation. This is admission planning and output-size validation, not a hard filesystem scratch quota. Emitted-only historical ID bounds cannot authorize a shadow run; a declared reserved range remains required.

```sh
python3 -B tools/inversion_request.py resolve-release shadow-release.json \
  --run-id shadow-source-release-001 --output shadow-release.lock.json

python3 -B tools/inversion_remote.py --socket /path/to/dev.sock \
  inspect-current shadow-release.lock.json --output previous-source.json

python3 -B tools/inversion_remote.py --socket /path/to/dev.sock \
  activate-runtime shadow-release.lock.json --output runtime-activation.json

python3 -B tools/inversion_remote.py --socket /path/to/dev.sock \
  submit shadow-release.lock.json --previous-receipt previous-source.json \
  --output launch.json
```

Use fresh run IDs and output filenames. The same dev host/account guard, pinned Git package, 169-file runtime verification, preservation receipt, physical input checks, network-isolated native stages and runtime serialization apply. `status`, `collect` and `verify-native` use the same common interface.

Clean conversion and validation produce `SHADOW_VALIDATED_COMPARISON_PENDING`. Every output has its candidate hash, with `reference: null` and `exact_match: null`. Acceptance remains false, comparison remains incomplete, and production eligibility remains false. Failed physical validation or an exceeded output budget produces `SHADOW_VALIDATION_FAILED`. Fresh retained-file verification can return `PASS_SHADOW_RETAINED_VERIFICATION`; that verifies the retained shadow evidence and still does not assert an official match.

## Attach the later official inversion

Once staff's official pre-insertion output exists, provide one `reference-inversion` artifact using the existing artifact schema. It must identify the same source/version, declare `data.reference_stage: inversion-src` and cover every planned output role with complete SHA-256/byte identities. The [archived manifests](native-release-execution.md#genuine-archived-release-manifests) contain examples of that artifact. Archive members must be exactly `<current-version>/<logical-role>`; an `insert/` member cannot substitute for inversion output.

Use proved pre-insertion `attributes.orig` where insertion later augmented `attributes.src`. Its logical role remains `src/attributes.src`. Add `data.attribute_stage_proof` with `original_member`, `original_sha256` and `archive_sha256`, each agreeing with the selected descriptor. A previously curated historical manifest may need this explicit binding added when constructing a new later-reference artifact; the original historical manifest/lock stays unchanged.

Direct cached files require reviewed `data.file_stage_proof`, containing `review_status: reviewed`, a nonempty `review_id`, the evidence `basis`, and a `files` map from each direct-file role to its exact `uri`, `sha256` and `bytes`. Capture/confirm pre-insertion origin before marking it reviewed. A stage label alone is insufficient. Linked/candidate/prior/replaceable source folders remain prohibited reference locations.

```sh
python3 -B tools/inversion_remote.py --socket /path/to/dev.sock \
  compare-shadow shadow-release.lock.json \
  --reference official-reference-artifact.json \
  --comparison-id comparison-source-release-001 \
  --output shadow-comparison.json
```

The operation independently verifies reference bytes, frozen inputs/code/runtime, planned links and all candidate outputs. It binds the exact original result hash and creates a separate child receipt. A missing standard archive cache can be downloaded through the existing reviewed download-only helper; no completed official tree is restored into the candidate. Candidate, prior and replaceable release-folder paths cannot serve as the oracle. No conversion repeats and the original pending result stays unchanged.

The child returns `PASS_EXACT` only when every complete output matches and physical validation remains clean. Other differences remain `DIFFERENCES_REQUIRE_REVIEW`. Failed operations retain a failed child status. The immutable receipt contains the complete reference artifact and both content/file bindings to the original result. Receipts made before those bindings were implemented need a fresh `compare-shadow` operation with a new ID before review/closure; no conversion repeats.

## Review later differences

The common review command now consumes the original shadow lock and the later comparison:

```sh
python3 -B tools/inversion_remote.py --socket /path/to/dev.sock \
  review-native shadow-release.lock.json --comparison shadow-comparison.json \
  --policy mth-retained-identity-v1 \
  --review-id review-source-release-001 --output acceptance-review.json
```

MTH's policy derives the complete bounded correction proof from native data, generating its diagnostic when none is supplied. NCIt uses `--policy nci-reviewed-qa-v1 --qa-decision reviewed-release-qa.json`; that decision must bind this exact shadow lock, before/after row and archived QA evidence. The August historical decision illustrates the format but cannot authorize another lock or release. The entire small reviewed decision is embedded in the immutable acceptance review. Unknown difference families and exceeded output budgets remain blocked. `exact-v1` remains available but is unnecessary for closing an already exact later comparison.

Review verifies the actual server comparison child, official bytes, current outputs, code/input/runtime identities and planned links. It saves a separate review; the original shadow result and its validation finding remain unchanged. Under the reviewed-QA policy, NCIt's acceptance covers only a temporary QA view, with no persistent raw rewrite or insertion eligibility.

For NCIt results that need no QA adjustment, use `--policy nci-content-equivalence-v1` without `--qa-decision` or a saved diagnostic. This policy requires clean raw validation and a fresh complete proof: classes, relationships and merge facts must be byte-exact; contexts must preserve every complete row and duplicate count; attributes may differ only in generated column-zero IDs and context ordering. Both sides must have the same positive unique attribute-ID set, valid value digests and exact ordered non-CONTEXT records. Complete endpoint inventories must exclude generated-ID references. Every other difference blocks acceptance.

The verifier reopens all five candidate/reference outputs, the entire compressed archive, publisher inputs and preparation metadata. It creates no scratch data or QA view and modifies no files. The separate verdict is `PASS_CONTENT_EQUIVALENT`, scoped to `raw-inversion-src`; it preserves the original strict difference result. The same policy supports a historical native lock or a shadow lock with its separately verified later comparison. It grants no production or insertion eligibility and does not resolve source-representation decisions such as an unmapped publisher subsource.

## Close the test and plan cleanup

```sh
python3 -B tools/inversion_remote.py --socket /path/to/dev.sock \
  close-shadow shadow-release.lock.json --comparison shadow-comparison.json \
  --review acceptance-review.json \
  --closure-id closed-source-release-001 --output closure.json
```

Omit `--review` when the later comparison is already `PASS_EXACT`. Unresolved differences, incomplete children, wrong stage/reference bindings, changed native evidence or changed outputs prevent closure. Closure reopens and checks the evidence and publishes `shadow-closure.json` in its separate common control folder. The command output contains `closure_path` and the exact `closure_file_sha256` for maintenance. Use `status`/`collect` with the closure ID to inspect this final child; the parent retains its original result.

The compact closure records source/version, engine/manifest/lock, complete output hashes, reference and comparison/review identities, acceptance status and accepted output stage. It reports `CLOSED_SHADOW_TEST`; this closes the dev test without granting production or insertion eligibility. Closure deletes no data, repeats no inversion and creates no archive.

Use the existing explicit retirement process for superseded test bulk:

```sh
python3 -B tools/inversion_remote.py --socket /path/to/dev.sock \
  retention-retire-plan --run-id shadow-source-release-001 \
  --closure SERVER_CLOSURE_PATH --closure-sha256 CLOSURE_FILE_SHA256 \
  --output retirement-plan.json

python3 -B tools/inversion_remote.py --socket /path/to/dev.sock \
  retention-retire-bulk --plan-path SERVER_PLAN_PATH \
  --plan-sha256 PLAN_SHA256 --output retirement-complete.json
```

The target is only the obsolete `<version>.before-<run-id>` folder preserved when that run began. Current working files, real predecessor inputs, incoming frozen dependencies, links and investigation holds remain protected. The externally pinned plan selects regular generated `src/` files at least 1 MiB; unique intermediates may be discarded explicitly. It creates no replacement archive or upload. A current candidate becomes eligible only after a later operation supersedes/preserves it and that operation has the required closure evidence.

`retention-plan` also accepts the closure pin for the separate lossless mode: it requires the unique standard official tar archive and removes only proved same-path duplicates. Explicit bulk retirement can use reviewed direct-file references without manufacturing an archive. Both modes recheck closure, parent/child records and current output hashes before changing a retained tree. Routine small remnants/verbose records retain the existing 30-day operator cleanup policy; no automatic expiry service is installed.

If the parent native operation failed, `retention-retire-plan --run-id <failed-run>` may instead plan explicit storage-only disposal of its obsolete rollback bulk, without a closure or official reference. This preserves the failed status, creates no result/acceptance and still requires the pinned plan and existing dependency/hold protections. It permits retry after a failed published candidate. It does not enable lossless compaction without an archive or allow a completed unresolved comparison to be treated as accepted.

## Reviewed historical NCIt QA

```sh
python3 -B tools/inversion_remote.py --socket /path/to/dev.sock \
  review-native historical-nci.lock.json \
  --policy nci-reviewed-qa-v1 \
  --qa-decision docs/inversion-review/release-manifests/nci-2026-08e-qa-adjustment.json \
  --review-id acceptance-nci-qa-001 --output acceptance-review.json
```

This historical policy binds the exact reviewed decision, original lock/result, five publisher inputs, metadata, archived QA finding and complete official output identities. Only the declared termgroup field of the one exact row can change, in a temporary classes file. All five post-QA outputs pass complete structure/identity/reference validation. Classes, relationships and merge facts must match byte-for-byte; contexts must preserve every row and duplicate count; attributes may differ only in the proved generated-ID/context ordering effects, with positive unique IDs, identical ID sets, valid digests and exact ordered non-CONTEXT records. Generated-ID endpoint references prohibit that equivalence rule.

The separate accepted verdict is `PASS_WITH_REVIEWED_QA`, scoped to `temporary-post-inversion-QA-view`. The raw validation finding and original `DIFFERENCES_REQUIRE_REVIEW` remain unchanged. Scratch is removed on success or failure. The exact historical decision does not establish the editor's identity, create a generic DICOM mapping or authorize persistent `.src` rewriting. The same bounded proof now supports shadow requests through their separately verified later comparison.

## Evidence and remaining work

The [increment evidence](qa-shadow-execution-20261112.json) distinguishes small native fixtures, common lifecycle fixtures with mocked conversion, committed CLI/frozen imports and the real historical dev QA review. A declaration-only shadow lock based on archived inputs does not establish a genuine predictive run. No new full inversion is part of this increment.

The [November 17 evidence](shadow-lifecycle-20261117.json) records the connected review/closure/retention implementation and confined local/dev checks. These include actual temporary-file retirement and real tiny NCIt/MTH source proofs, with common conversion mocked. They do not claim a full inversion, a real-data cleanup or a completed predictive cycle.

Next, complete the remaining source preparation decisions and run selected real shadow releases with their manifests frozen before staff output is available. Compare after staff publishes the official inversion and investigate every difference. Fresh state capture, operational QA/MRDOC, test insertion and MDR/RADLEX native manifest adapters retain their own gates.

## Adoption in the staff environment

After shadow and predictive runs are reliable for a source's supported workflow, promote its common configuration schema, Git templates/policy, runner and validators together into the staff-used environment on meme-edit. Start with common preparation/configuration, then a staff-observed inversion pilot for one source. Keep the existing staff workflow available during the pilot and move further sources as their evidence is ready. Preserve the standard disk layout unless a location change is explicitly agreed.

Staff acceptance includes clear configuration examples, reviewed optional additions, explicit prior-version dependencies, QA decisions, recovery instructions and the normal archive lifecycle. Production access, allocation, QA/MRDOC and insertion must be verified for the promoted workflow; dev success alone does not satisfy them. An optional skill can guide operators and troubleshooting through these deterministic commands. Reviewed configuration and executable validation continue to control the resulting files and acceptance.
