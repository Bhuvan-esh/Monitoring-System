"""[1] CAPTURE: read the RTSP main stream over TCP (URL from .env), decode frames at
capture.process_fps, stamp each with server time, and write one camera_health row per minute
(frames ok / faulty). A dropped stream is a 'fault' minute, never a reason for ABSENT (PRD P3).

Skeleton only: no logic yet. See docs/architecture.md.
"""
