import os
from tempfile import TemporaryDirectory
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

# Integration tests own their database/schema and checkpoint directory.
tmp = TemporaryDirectory()
os.environ["TRACE_DATA"] = tmp.name
admin = None
if os.getenv("TRACE_TEST_POSTGRES"):
    url = make_url(os.environ["TRACE_TEST_POSTGRES"])
    schema = "qa_" + uuid4().hex
    admin = create_engine(url)
    with admin.begin() as c:
        c.execute(text("CREATE SCHEMA " + schema))
    os.environ["TRACE_DB"] = url.update_query_dict(
        {"options": "-csearch_path=" + schema}
    ).render_as_string(hide_password=False)
else:
    os.environ.pop("TRACE_DB", None)
os.environ.update(TRACE_EXTRACTOR="deterministic", TRACE_TOLERANCE="0.00")
from traceap import db
from traceap.api import app


@pytest.fixture
def api():
    with TestClient(app) as api:
        yield api


def pytest_sessionfinish(session, exitstatus):
    db.engine.dispose()
    if admin is not None:
        with admin.begin() as c:
            c.execute(text("DROP SCHEMA " + schema + " CASCADE"))
        admin.dispose()
    tmp.cleanup()
