# Inbox ingestion safety

## Duplicate handling

The Inbox processor no longer permanently deletes duplicate candidates. Duplicate GMA files, perceptual-image matches, and folders matching an existing asset are moved to:

`Assets/_Pipeline/inbox_quarantine/`

The quarantine directory is outside the watched `00_Inbox_Downloads` tree. Original bytes and names are preserved, with a reason suffix and collision-safe numbering. Review and cleanup are manual; this change does not automatically purge quarantine.

## Archive extraction

ZIP extraction no longer uses `ZipFile.extractall`. Every member is checked before extraction:
- Reject absolute paths, drive-qualified paths, parent traversal, and Windows alternate data stream syntax.
- Reject ZIP symbolic links.
- Enforce a maximum of 10,000 members, 4 GiB total declared expansion, and 1 GiB per member.
- Resolve destination paths and reject symlinked or pre-existing file targets rather than overwriting them.

Automatic RAR extraction is disabled. RAR archives remain in the ingested pack for manual handling until a dedicated safe extractor and equivalent regression coverage are introduced.

## Operational boundary

This patch hardens the processor itself, including direct/manual invocation. It does not enable the Inbox Watchdog. The existing startup approval guard remains required before the watchdog can be launched. Tests are added but have not been executed in this environment.
