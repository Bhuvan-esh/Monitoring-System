"""Entry / exit (architecture §12). movement.mode = frame_edge: a track first seen within
edge_margin_px of the frame edge -> IN; last seen there and gone longer than exit_grace_s -> OUT.
movement.mode = door_line: crossing the drawn line towards the inward side -> IN, away -> OUT.
A track must last min_track_frames before it can raise IN. Writes movement_event + snapshot.

Skeleton only: no logic yet. See docs/architecture.md.
"""
