# Offline test report — v1.1-dev milestone 2

2026-12-08: `python3 -m unittest discover -s tests -v` completed with **22/22 tests passing** in 18.529 seconds, including actual two-scene FFmpeg MP4 rendering, legacy lifecycle, manifest migration, QA artifact binding and the 10 new milestone-2 tests. See tests/milestone2-test-report.txt for the command output.

The new gateway was tested with mocked HTTP responses (401, 403, 429, 503, identity mismatch, foreign video, persisted local attempt budget and empty analytics). Provenance, canon and intent tests use synthetic fixtures. This does not establish working Muse vault auth, live YouTube integration, real voice alignment or human creative review. New modules are additive shadow-test modules; the old release gate remains unchanged. No write API is implemented. Do not deploy to live production from this branch.
