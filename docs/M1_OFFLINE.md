# M1 offline usage

`tools/contract_v1.py` validates parsed envelope and receipt data; `load_payload` rejects duplicate JSON keys before validation. `compare_intents` reports scope, replay or conflict without reserving a key. `match_grant` is an offline comparison against a record supplied by an independent trusted resolver; this branch does not implement that resolver or authenticate an owner. `next_external_step` cannot authorize a retry or any external effect.

`CapabilityRegistry.from_file(path)` reads a trusted local snapshot with `schema_version: "1.0"` and `capabilities: [...]`. `eligibility(...)` checks the exact caller tenant, operation, expected version and implementation digest, observation window, measured limits, terms and economics. The caller must obtain this data independently; a provider declaration does not become a verified probe. A positive result is only offline eligibility, not execution authorization, quota reservation or evidence of live work. The library is additive and not wired into the RC4 lifecycle or renderer.

This checkout mirrors the shared contract and fixture vectors under `docs/contracts/`. Core does not import another service's runtime code. Before promoting another version, compare the mirror to the canonical files and run both consumers' test suites. Production skills and packs are unchanged.

Run `python3 -B -m unittest discover -s tests -v`. M1 names the contract and capability work included in this checkout. See [VERSION](../VERSION) for the package version. Use this package only in isolated development environments.
