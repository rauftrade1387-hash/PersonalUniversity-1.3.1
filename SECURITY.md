# Security policy

## Reporting a vulnerability
Open a private security advisory on GitHub (**Security → Advisories → New draft security advisory**)
or contact the maintainer directly. Please do not open a public issue for security problems.

## Design notes
- Exam answers are generated and kept server-side; the client never receives the key.
- All SQL uses parameterised queries.
- Backups carry a SHA-256 checksum, and restore is rejected without a matching checksum.
- Audit events are appended to `store/audit.log`.

## Supported versions
Only the latest release (currently 1.3.1) receives fixes.
