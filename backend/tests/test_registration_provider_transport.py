"""Newly admitted accounts can connect only to vetted public provider addresses."""
from dataclasses import replace
import socket

import pytest

from app.analysis import provider
from app.settings import Settings


@pytest.mark.parametrize("proxy", ["", "http://external-provider.example:8888"])
def test_reader_provider_connection_denies_nonpublic_resolution(tmp_path, monkeypatch, proxy):
    # A resolved non-public address must be rejected before a request leaves the host.
    def resolve(host, port, **kwargs):
        assert host == "external-provider.example"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket, "socket", lambda *args: pytest.fail("Unapproved address was opened"))
    base = Settings(tmp_path / "isolated.sqlite3", "unused-admin", "unused-password")
    settings = replace(base, analysis_public_network_only=True,
                       analysis_api_base_url="https://external-provider.example/v1",
                       analysis_api_key="only-for-testing", analysis_model="fixture",
                       analysis_proxy_url=proxy)
    with pytest.raises(provider.ProviderError) as failure:
        provider.complete(settings, [{"role": "user", "content": "Fixture"}])
    assert failure.value.code == "provider_connection"
