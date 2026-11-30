"""Operator-facing wording for lifecycle failures.

The operation journal keeps ship_registry.safe_error's diagnostic text (with
the exception class) for developers. Pages only ever receive the sentences
below: never a Python class name, path, or credential value.
"""
import logging
import re

log = logging.getLogger("lifecycle")

GENERIC = "The operation could not be completed. Details were recorded for the developer in the protected NAVIKA log."

# (fragment of the diagnostic message, operator wording). First match wins.
MESSAGES = (
    ("requires migration preview/rehearsal", "Existing NAVIKA data must be prepared before this installation can be registered."),
    ("Existing operational installation requires migration", "Existing NAVIKA data must be prepared before this installation can be registered."),
    ("already has a local or incomplete ship registration", "This installation already has a ship registration. Continue or recover that registration instead of starting another."),
    ("Registration retry does not match", "This retry does not match the original registration. Use Continue Registration to finish the registration shown on this page."),
    ("Give the ship a display name", "Enter a ship name of 1-120 printable characters."),
    ("Choose a distinct", "Choose a Ship Super Admin username that is not already in use."),
    ("First administrator password requires", "The Ship Super Admin password must be 14-72 characters long."),
    ("Select or create the first ship administrator", "Enter the Ship Super Admin for this ship."),
    ("Migration preparation requires approval", "Preparing existing data keeps the existing accounts; do not enter a new Ship Super Admin for this step."),
    ("Fresh Platform Admin authentication is required", "The Platform Admin password was not accepted. Enter the provisioned Platform Admin password."),
    ("authentication does not match the preview", "The confirming Platform Admin does not match the one who opened this preview. Cancel it and preview again."),
    ("Typed reset confirmation does not match", "The typed confirmation does not match. Type it exactly as shown."),
    ("Typed migration activation confirmation does not match", "The typed confirmation does not match. Type it exactly as shown."),
    ("Reset preview expired", "This reset preview has expired. Cancel it and preview the reset again."),
    ("no longer executable", "This reset preview can no longer be used. Refresh the page and start again."),
    ("There is no active local ship to reset", "No ship is registered, so there is nothing to reset."),
    ("There is no ship or deployment data to clear", "Nothing to clear: no ship is registered and no ship or local data is present."),
    ("must be on the same drive", "NAVIKA cannot clear this installation safely because the application folder and the persistent data folder are on different drives. Recovery inspection is required."),
    ("Original installation changed since the reset preview", "The data changed after the reset preview. Cancel it and preview the reset again."),
    ("Storage changed after the reset preview", "The installation changed after the reset preview. Cancel it and preview the reset again."),
    ("Quarantine destination already exists", "Reset could not complete. Recovery is required."),
    ("Recovery source and destination both exist", "Roll back could not complete. Recovery inspection is required."),
    ("Quarantined data is missing", "Roll back could not complete because quarantined data is missing. Recovery inspection is required."),
    ("Resolve the pending lifecycle operation first", "Another deployment operation is still pending. Complete or recover it first."),
    ("Only an unexecuted preview can be cancelled", "This operation has already started and can no longer be cancelled. Use Recovery to continue or roll it back."),
    ("Enter maintenance", "Maintenance mode must be active for this step."),
    ("Maintenance mode is required", "Maintenance mode must be active for this step."),
    ("NAVIKA is in maintenance mode", "NAVIKA is in maintenance mode. Leave maintenance or finish the pending deployment step first."),
    ("inventory is stale", "The installation changed since the inventory was taken. Preview the inventory again."),
    ("Reference inventory changed", "The installation changed since the inventory was taken. Preview the inventory again."),
    ("Original installation changed", "The existing data changed after it was inventoried. Preview the inventory again before continuing."),
    ("Files were added/removed after the approved inventory", "The existing data changed after it was inventoried. Preview the inventory again before continuing."),
    ("Classify ambiguous legacy file", "Choose a classification for every file marked Review required."),
    ("Approve at least one existing ship administrator", "Approve at least one existing administrator account for the ship."),
    ("Selected legacy accounts are missing", "One of the approved accounts no longer exists. Refresh and approve the accounts again."),
    ("Company account identity is required", "The Platform Admin identity is not ready. Continue the preparation from its first step."),
    ("A successful rehearsal is required", "Rehearse the preparation successfully before activating it."),
    ("Choose an incomplete local ship registration", "Start Prepare Existing Installation before taking an inventory."),
    ("Create a new rehearsal request", "That rehearsal was rolled back. Start a new rehearsal."),
    ("Storage binding changed", "NAVIKA must be restarted before continuing. Restart NAVIKA, then refresh this page."),
    ("Binding changed during restart verification", "NAVIKA must be restarted before continuing. Restart NAVIKA, then refresh this page."),
    ("superseded this rollback", "A later deployment change replaced this operation, so it cannot be rolled back."),
    ("Register a local ship", "Register a ship first."),
    ("No local ship", "Register a ship first."),
    ("Membership changes require a ready local ship", "Account membership can change only while the registered ship is ready."),
    ("last active ship administrator", "The last ship administrator must keep access."),
    ("Operational account not found", "That account no longer exists. Refresh the account list."),
    # Internal diagnostics name the storage scope ("Company"); operators see the Platform role and data.
    ("Company credential did not survive", "Reset could not confirm that the Platform Admin credential is intact. Recovery is required."),
    ("Company credential changed", "The Platform Admin credential changed during this operation. Recovery inspection is required."),
    ("Company credential verification failed", "The Platform Admin credential could not be verified. Provision it again with provision_security.py, then restart NAVIKA."),
    ("Company credential copy verification failed", "The Platform Admin credential could not be copied safely. Retry activation or roll back."),
    ("Company conversation destination contains unknown data", "Platform Admin conversations could not be moved safely. Recovery inspection is required."),
    ("Company audit does not contain the verified legacy history", "The Platform audit history does not match the existing installation. Recovery inspection is required."),
    ("Company security/configuration must remain company-owned", "The Platform credential, settings and audit files must stay Platform data."),
)


def operator_message(exc):
    """Map a lifecycle exception to operator wording; never a class name."""
    text = str(exc) if exc is not None else ""
    for fragment, message in MESSAGES:
        if fragment in text:
            return message
    if isinstance(exc, ValueError) and _sentence(text):
        # Lifecycle ValueErrors are already written as operator sentences.
        return text
    return GENERIC


def _sentence(text):
    """Plain operator sentence: short, no filesystem path, no exception text."""
    return bool(text) and len(text) <= 240 and "\\" not in text and not re.search(r"(^|\s)/\w|[A-Za-z]:/|Error\b|Traceback", text)


def operator_text(journal_error):
    """Same mapping for an error already stored as 'ClassName: message' text."""
    if not journal_error:
        return None
    text = str(journal_error)
    name, separator, message = text.partition(": ")
    if separator and name.isidentifier():
        text = message
    for fragment, mapped in MESSAGES:
        if fragment in text:
            return mapped
    if "inspect protected local logs" in text:
        return GENERIC
    return text if _sentence(text) else GENERIC


def report(exc, context):
    """Keep the full diagnostic in the developer log and return operator text."""
    log.warning("%s failed: %s: %s", context, type(exc).__name__, exc)
    return operator_message(exc)
