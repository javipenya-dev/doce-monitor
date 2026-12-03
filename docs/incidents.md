# Incident Log

This document records operational and security incidents encountered
during the development and operation of Doce Monitor. It distinguishes
confirmed events from technical details that could not be reconstructed.

## Telegram alert delivery and state persistence

### Context

During the development of the monitoring system, alert delivery failures
and the persistence of pending alerts were identified as areas requiring
explicit error handling.

The original failure sequence and its precise root cause have not been
reconstructed from version history. The repository does not contain
earlier versions of the monitoring script that would allow that
historical behaviour to be verified.

### Current behaviour

The current implementation:

- Collects previously pending alerts and new alerts.
- Attempts to send them through Telegram.
- Retains the alerts in `state.json` if delivery fails.
- Retries pending alerts during the next monitoring cycle.
- Saves the monitoring state after processing the alert attempt.

This provides retry behaviour, but does not guarantee exactly-once
delivery. A message accepted by Telegram immediately before a local
state-persistence failure could be sent again on a later cycle.

### Lessons learned

- Monitoring state must be persisted independently of successful alert
  delivery.
- Alert delivery failures must be handled explicitly.
- Retry mechanisms should account for possible duplicate notifications.

## Telegram bot token exposure

### Incident

An older Telegram bot token was accidentally exposed during development.
The exposed token was revoked and replaced with a new token.

The exact exposure duration and a detailed event timeline have not been
reconstructed. No claims are made here about whether the old token was
used by an unauthorized party.

### Remediation

- Revoked the exposed token through Telegram's BotFather.
- Generated a replacement token.
- Stored the active credentials in the local `config.json` file.
- Restricted `config.json` permissions to the file owner (`600`).
- Added `config.json` and other secret files to `.gitignore`.
- Added `config.example.json` with placeholder values for reproducible
  setup without publishing credentials.

### Lessons learned

- Never expose credentials in shared terminals, logs, screenshots or
  version control.
- Revoke and replace a credential when exposure is suspected.
- Keep real configuration separate from example configuration.
- Verify that secret files are excluded from Git before committing.
