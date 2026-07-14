# Bounce management

The bounce-management layer keeps sender reputation healthy after newsletters start going out at real volume.

## Design principles

- CSV in, CSV out
- dry-run by default
- idempotent scripts
- one responsibility per script
- no live recipient data in version control
