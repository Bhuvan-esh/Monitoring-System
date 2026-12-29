# Services

| Folder | What it does | Runs |
|---|---|---|
| `capture/` | Camera or recording → pictures, reconnecting | continuously, inside the vision worker |
| `vision/` | Light, people, tracks, gate line, faces, templates, outbox, live picture | continuously |
| `web/` | HTTPS web server | production only |
| `backup/` | Encrypted backups and restore | nightly, production only |
| `marking/` | From the original classroom design | not used, no logic |

`vision/match.py` and `vision/sighting.py` are also left from the original design and hold no logic: matching happens in
`api/identify.py`. Each stage is its own file so that it can be tested and swapped on its own.
