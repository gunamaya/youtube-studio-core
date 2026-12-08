# Changelog

## v1.1-dev — milestone 1
- Preserve the four master skills and the reference renderer from v1.0.
- Add explicit manifest schema version 2 and stage sequence validation.
- Require current master SHA-256, review-run reference, and existing hashed artifacts per QA criterion. This is integrity checking, not proof of visual quality or genuine reviewer independence.
- Add read-only manifest migration planner and explicit hash-checked apply with a non-overwriting legacy backup. Old approval records do not carry into active state; QA and package stages must be revalidated.
- Block scheduling preflight for non-private videos or past release times.
- Expand local tests from 9 to 12; no live Muse/YouTube tests.
