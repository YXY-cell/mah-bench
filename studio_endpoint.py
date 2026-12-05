"""Validation and direct, DNS-pinned HTTPS transport for Studio relays."""
import http.client
import ipaddress
import re
import socket
from urllib import request
from urllib.parse import urlsplit

from bench import NoRedirect

PROTOCOLS = ('gemini', 'chat', 'messages', 'responses')
INVALID_BASE = '请输入公网 HTTPS 版本根地址，例如 https://example.com/v1beta'


def public_ip(text):
    ip = ipaddress.ip_address(text)
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        return False
    if ip.version == 6:
        # Exclude address translation/tunnel prefixes as well as mapped IPv4.
        return (ip in ipaddress.ip_network('2000::/3') and not ip.sixtofour and
                ip.teredo is None and not ip.is_site_local)
    return True


def route_config(base_url='', protocol='auto', key=None):
    if not isinstance(base_url, str) or not isinstance(protocol, str):
        raise ValueError(INVALID_BASE)
    if base_url == '':
        if protocol not in ('', 'auto'):
            raise ValueError('自定义协议需要指定 Base URL')
        return '', 'auto'
    if protocol not in PROTOCOLS:
        raise ValueError('请选择自定义接口协议')
    # A small ASCII grammar excludes encoded delimiters, userinfo, URL parser
    # normalization tricks, empty query/fragment markers and dot-segment paths.
    match = re.fullmatch(r'https://(\[[a-fA-F0-9:]+\]|[A-Za-z0-9.-]+)(?::([0-9]{1,5}))?((?:/[A-Za-z0-9._~-]+)*)/?', base_url)
    if not match or len(base_url) > 1024 or (key and key.lower() in base_url.lower()):
        raise ValueError(INVALID_BASE)
    host, port, path = match.groups()
    if (port is not None and not 1 <= int(port) <= 65535) or any(p in ('.', '..') for p in path.split('/')):
        raise ValueError(INVALID_BASE)
    host = host.lower()
    literal = host.strip('[]')
    try:
        ip = ipaddress.ip_address(literal)
    except ValueError:
        labels = host.split('.')
        if (len(host) > 253 or len(labels) < 2 or not re.fullmatch('[a-z][a-z0-9-]*', labels[-1]) or
                labels[-1] in ('localhost', 'local', 'internal', 'lan', 'home', 'onion') or host.endswith('.home.arpa') or
                not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', s) for s in labels)):
            raise ValueError(INVALID_BASE) from None
    else:
        if not public_ip(literal) or (ip.version == 6) != host.startswith('['):
            raise ValueError(INVALID_BASE)
    authority = host + (f':{int(port)}' if port and int(port) != 443 else '')
    canonical = f'https://{authority}{path}'
    if key and key.lower() in canonical.lower():
        raise ValueError(INVALID_BASE)
    return canonical, protocol


def connect_public(address, timeout, source_address=None):
    host, port = address
    # Use an absolute DNS name to avoid resolver search-domain substitution.
    name = host if ':' in host or re.fullmatch(r'[0-9.]+', host) else host + '.'
    answers = socket.getaddrinfo(name, port, type=socket.SOCK_STREAM)
    if not answers or any(af not in (socket.AF_INET, socket.AF_INET6) or not public_ip(sa[0])
                          for af, _, _, _, sa in answers):
        raise OSError('接口地址未解析到公网')
    for af, kind, proto, _, sockaddr in answers:
        sock = socket.socket(af, kind, proto)
        try:
            sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)  # Numeric address from the checked set. No second lookup.
            return sock
        except OSError:
            sock.close()
    raise OSError('无法连接公网接口')


class PublicHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # HTTPSConnection still verifies the certificate and uses the original host for SNI.
        self._create_connection = connect_public


class PublicHTTPSHandler(request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(PublicHTTPSConnection, req)


def open_public(req, timeout):
    if urlsplit(req.full_url).scheme != 'https':
        raise ValueError(INVALID_BASE)
    return request.build_opener(request.ProxyHandler({}), PublicHTTPSHandler(), NoRedirect).open(req, timeout=timeout)
