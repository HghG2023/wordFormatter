# ADR 0006: Isolate Microsoft Word automation

Status: accepted.

Word COM runs in a dedicated subprocess created with `DispatchEx`, hidden UI, disabled alerts, and a configured timeout. It closes only the document and Word instance it owns. On timeout or error, the controller reports failure and never globally terminates Word processes, preventing collateral damage to user sessions.
