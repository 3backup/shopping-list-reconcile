# Contributor checks

Keep the planner offline, dependency-free and safe on missing tasks. Use
synthetic fixtures only. Run `python3 -m unittest -v` and `python3 demo.py`.
Review the diff for private data and secrets.

Before release, verify the intended GitHub repository and ref from release
configuration, fetch it and compare commit IDs, ahead/behind counts and the
working tree. Preserve local changes. Re-read GitHub after publication.

This library has no deployed application or database. If added, require
automated release checks for the GitHub commit, deployed application version
and intended database. Verify database identity read-only and compare local
and production schemas, migrations and versioned configuration with the
release. Block writes and deployment on uncertainty or drift. Verify all three
targets independently after release and report incomplete checks. Never run
destructive operations or copy production data into this repository.
