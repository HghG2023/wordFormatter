# ADR 0001: Keep analysis backend-neutral

Status: accepted.

Feature plugins may emit only findings, review items, and refinement intents. They must not import or call `python-docx`, COM, or LibreOffice mutation APIs. The RenderTree operation contract is the only hand-off to execution. This keeps planning replayable, testable, and portable across future render backends.
