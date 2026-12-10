import json
import logging

from app.config import Settings
from app.logging_config import JsonFormatter


def test_comma_separated_lists_are_split(monkeypatch):
    monkeypatch.setenv("CCO_SCAN_REGIONS", "eu-north-1, us-east-1")
    monkeypatch.setenv("CCO_CORS_ORIGINS", '["http://a.test"]')
    settings = Settings()
    assert settings.scan_regions == ["eu-north-1", "us-east-1"]
    assert settings.cors_origins == ["http://a.test"]


def test_json_formatter_includes_extra_fields():
    record = logging.makeLogRecord(
        {"name": "cco", "levelname": "INFO", "msg": "request", "path": "/healthz", "status": 200}
    )
    line = json.loads(JsonFormatter().format(record))
    assert line["message"] == "request"
    assert line["path"] == "/healthz"
    assert line["status"] == 200
    assert line["level"] == "INFO"
