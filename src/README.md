# src

This directory exists because the house standard puts the code in `src/`,
and because an empty directory does not survive a git clone: a repository
checked out fresh would otherwise be missing a directory the standard
requires.

For this project the source actually lives in `app/` at the repository
root, which is where `python -m app` and the Dockerfile expect it.
`AGENTS.md` documents that layout. Nothing is built from `src/`; the
directory is kept so the tree matches the canonical structure.
