"""用于用户可配置的 HTTPS 连接，解析一次并连接已检查的公网地址。"""

import http.client
import ipaddress
import socket
from urllib.request import HTTPSHandler


class NonPublicAddress(OSError):
    """目标无可用公网地址。"""


def _is_public(value):
    address = ipaddress.ip_address(value)
    mapped = getattr(address, "ipv4_mapped", None)
    address = mapped or address
    return address.is_global and not address.is_multicast and not address.is_reserved


def connect_public(address, timeout=None, source_address=None, **kwargs):
    """固定已检查的套接字地址，同时由 HTTPS 保留原主机名用于证书验证。"""
    host, port = address
    results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not results or any(not _is_public(item[4][0]) for item in results):
        raise NonPublicAddress("No usable public address")
    last = None
    for family, kind, protocol, _, destination in results[:16]:
        connection = socket.socket(family, kind, protocol)
        try:
            connection.settimeout(timeout)
            if source_address:
                connection.bind(source_address)
            connection.connect(destination)
            return connection
        except OSError as error:
            last = error
            connection.close()
    raise last or OSError("Unable to connect to public address")


class PublicHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        self._create_connection = connect_public
        return super().connect()


class PublicHTTPSHandler(HTTPSHandler):
    def https_open(self, request):
        return self.do_open(PublicHTTPSConnection, request, context=self._context)
