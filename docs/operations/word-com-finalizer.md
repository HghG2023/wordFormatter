# Microsoft Word COM finalizer operations

## Prerequisites

- Windows with desktop Microsoft Word installed and activated.
- A non-service interactive account able to launch Word without first-run or protected-view prompts.
- Python with the `windows` optional dependency (`pywin32`).
- Workspace paths accessible to that account.

## Validation

Run `scripts/test-word-com.ps1`. It enables only the marked real-Word smoke test, creates an isolated document, refreshes fields, repaginates, saves, exports PDF, and verifies fresh output. Record the Office version and runner image in the delivery evidence.

## Runtime behavior

The controller launches a dedicated Python worker. The worker initializes COM, creates its own hidden Word instance with `DispatchEx`, disables alerts, opens only the target, updates every story range and TOC, repaginates, saves, optionally exports PDF, closes its document, quits its Word instance, and uninitializes COM.

Timeouts and COM exceptions are failures. The controller does not terminate global `WINWORD.EXE` processes. If a timed-out worker leaves an orphan, an administrator must inspect ownership before cleanup. Configure fallback explicitly; update-on-open does not satisfy `require_fresh_results: true`.

## Common failures

- `WORD_COM_UNAVAILABLE`: wrong platform or missing pywin32.
- `WORD_COM_FAILED`: Word launch, protected view, document corruption, add-in dialog, or Office policy failure.
- `WORD_COM_TIMEOUT`: blocked dialog, slow add-in, or environment saturation.
- PDF missing: export policy, path permission, or Word converter failure.

Do not use a shared employee desktop as an unattended delivery runner. Use a controlled Windows worker and keep the original DOCX plus all JSON reports for replay.
