import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from nimbusdesk_support.app import app
from nimbusdesk_support.domain_service import app as domain_app


@pytest.mark.parametrize(
    ("application", "service_name"),
    [(app, "support"), (domain_app, "domain")],
)
def test_health(application: FastAPI, service_name: str) -> None:
    with TestClient(application) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": service_name}
