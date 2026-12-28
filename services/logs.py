"""One log format for the backend and the vision worker: readable lines, or one JSON object per line with LOG_FORMAT=json."""
import json
import logging
import os
from datetime import datetime, timezone


class Json(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        line = {"time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
                "service": self.service, "level": record.levelname, "logger": record.name, "message": record.getMessage()}
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False)


def _worth_keeping(record: logging.LogRecord) -> bool:
    """Leaves out the health check and the worker's report, which come every few seconds."""
    return not any(quiet in record.getMessage() for quiet in ("/health HTTP", "/internal/heartbeat HTTP"))


def start(service: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(Json(service) if os.environ.get("LOG_FORMAT") == "json"
                         else logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    # uvicorn sets up its own before this runs
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    logging.getLogger("uvicorn.access").addFilter(_worth_keeping)
