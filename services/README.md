# Services

| Folder | Stages | Runs |
|---|---|---|
| `capture/` | [1] RTSP → frames, camera health | continuously |
| `vision/` | [2]–[10] light, YOLO people, ByteTrack, faces, gates, select, embed, match, sighting, plus entry/exit | continuously |
| `marking/` | [11] IN/OUT log per day and session (§12 scope change) | after each session |

Each stage is its own file so it can be tested and swapped on its own. Skeleton only.
