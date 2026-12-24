"""FastAPI service. Endpoints the dashboard (web/js/api.js) expects, all under /api:
  GET  /cameras                   [{id, name, room, brand, resolution, fps, transport, status,
                                    rtsp_masked, stream: {type, url}, tracks_ws}]
                                  stream.type from settings live.playback: mjpeg -> url /api/live/{id}.mjpg,
                                  webrtc / hls -> the MediaMTX URLs. Never send the real RTSP URL.
  POST /cameras/{id}/test         open CAMERA_RTSP_URL server-side -> {ok, reason?, width, height, fps, codec}
  GET  /live/{id}.mjpg            sub stream re-encoded as MJPEG, boxes drawn in
  WS   /live/{id}/tracks          live boxes for HLS/WebRTC: {w, h, light, tracks: [{id, x, y, w, h, name, score}]}
  GET  /camera/health?minutes=N   per-minute status
  POST /camera/snapshot           one frame, for enrolment
  GET  /events?day=today          movement_event rows
  GET  /sightings?day=today       sighting rows
  GET  /sessions?day=today        today's sessions
  GET  /stats/yesterday           comparison figures for the overview
  GET  /people   POST /people     gallery; POST takes name, role, group, consent, photos[]
  POST /enrol/check               face found, size, sharpness, look-alike for one photo
  GET  /settings                  config/settings.yaml merged with the setting table
  PUT  /settings/movement         mode + door line, written to setting + audit_log
Also serves web/ as static files. Camera control (ONVIF) is still an open question (§13).

Skeleton only: no logic yet. See docs/architecture.md.
"""
