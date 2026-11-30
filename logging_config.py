"""Structured logging for the quiz app (US-11).

Every log line is one JSON object, for example:
  {"time": "2026-12-04T15:02:11.123+00:00", "level": "INFO", "logger": "app",
   "message": "Game finished", "game_id": "ab12cd34"}

Container Apps sends these lines to Log Analytics, where the fields can be searched.
Add fields with extra=, e.g. app.logger.info("Game finished", extra={"game_id": game_id}).
"""
import json
import logging
import os
from datetime import datetime, timezone

# Attributes every LogRecord has. Anything else on a record came from extra=.
_STANDARD_ATTRIBUTES = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRIBUTES and not key.startswith("_"):
                entry[key] = value
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging(app):
    """Make app.logger write JSON lines. LOG_LEVEL can be DEBUG, INFO, WARNING or ERROR."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    app.logger.handlers = [handler]
    app.logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())
