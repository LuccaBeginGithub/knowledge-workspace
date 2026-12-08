import http.client
import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from threading import Timer
from time import monotonic
from urllib.parse import quote, urljoin, urlsplit

from backend.ingestion.identity import normalize_url
from backend.ingestion.jobs import IngestionError
from backend.storage.files import BLOCK_SIZE

REDIRECTS = {301, 302, 303, 307, 308}
DNS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ingestion-dns")


def resolve_public(host, port, timeout):
    response = DNS.submit(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM)
    addresses = [ipaddress.ip_address(row[4][0]) for row in response.result(timeout=timeout)]
    if not addresses or any(
        not ip.is_global or ip.is_multicast or ip.is_reserved or
        isinstance(ip, ipaddress.IPv6Address) and (ip.ipv4_mapped or ip.sixtofour or ip.teredo) or
        str(ip) == "168.63.129.16"
        for ip in addresses
    ):
        raise IngestionError("The URL resolves to a non-public or metadata address.")
    return str(addresses[0])


def open_connection(parts, address, port, timeout):
    transport = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    connection = transport(parts.hostname, port, timeout=timeout)
    # HTTPSConnection keeps the original hostname for SNI and certificate checks.
    connection._create_connection = lambda _, *args: socket.create_connection((address, port), *args)
    return connection


def close_at_deadline(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def fetch_url(url, config, *, resolve=resolve_public, connect=open_connection):
    deadline = monotonic() + config["url_timeout_seconds"]
    limit = config["max_file_size_mb"] * 1024 * 1024

    def remaining():
        timeout = deadline - monotonic()
        if timeout <= 0:
            raise IngestionError("The URL fetch timed out.")
        return timeout

    try:
        for _ in range(config["max_redirects"] + 1):
            url = normalize_url(url)
            parts = urlsplit(url)
            port = parts.port or (443 if parts.scheme == "https" else 80)
            address = resolve(parts.hostname, port, remaining())
            connection = connect(parts, address, port, remaining())
            timer = None
            try:
                connection.connect()
                timer = Timer(remaining(), close_at_deadline, (connection.sock,))
                timer.daemon = True
                timer.start()
                query = "?" + parts.query if parts.query else ""
                target = quote(parts.path + query, safe="/?&=;%:@+$,[]~!*'()-_.")
                connection.request("GET", target, headers={
                    "User-Agent": "KnowledgeWorkspace/1.0",
                    "Accept-Encoding": "identity",
                })
                with connection.getresponse() as response:
                    if response.status in REDIRECTS:
                        location = response.getheader("Location")
                        if not location:
                            raise IngestionError("A redirect had no destination.")
                        url = urljoin(url, location)
                        continue
                    if response.status in {403, 429, 503}:
                        raise IngestionError(f"The site blocked the fetch or is temporarily unavailable (HTTP {response.status}).")
                    if response.status != 200:
                        raise IngestionError(f"The URL returned HTTP {response.status}.")
                    if response.getheader("Content-Encoding", "identity").lower() != "identity":
                        raise IngestionError("The site returned an unsupported content encoding.")
                    declared = response.getheader("Content-Length")
                    if declared and int(declared) > limit:
                        raise IngestionError("The response exceeds the configured size limit.")
                    body = bytearray()
                    while True:
                        timeout = remaining()
                        if connection.sock:
                            connection.sock.settimeout(timeout)
                        block = response.read1(BLOCK_SIZE)
                        if not block:
                            break
                        if len(body) + len(block) > limit:
                            raise IngestionError("The response exceeds the configured size limit.")
                        body.extend(block)
                    return bytes(body), url, response.getheader("Content-Type", "")
            finally:
                if timer:
                    timer.cancel()
                connection.close()
        raise IngestionError("The URL exceeded the configured redirect limit.")
    except IngestionError:
        raise
    except TimeoutError:
        raise IngestionError("The URL fetch timed out.") from None
    except (OSError, ValueError, http.client.HTTPException):
        remaining()
        raise IngestionError("The URL is invalid or could not be reached.") from None
