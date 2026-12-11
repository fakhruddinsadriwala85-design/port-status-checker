"""scanner.py: finds which TCP ports on a computer answer, and what is listening on them.

Done for you: the usual service for well-known ports, reading a service's first words (grab_banner),
writing ports as short ranges, the totals line and the results table.
Yours: TODO 1 to TODO 6. Run "python check.py" after each one.

Scan only your own computer, or a machine you have written permission to test.
"""
from __future__ import annotations

import ipaddress
import socket
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

OPEN, CLOSED, FILTERED, ERROR = 'open', 'closed', 'filtered', 'error'

# Windows does not accept the first refusal: it keeps trying for about 2 seconds before it reports a closed
# port. A shorter timeout would call those closed ports filtered.
DEFAULT_TIMEOUT = 3.0
DEFAULT_WORKERS = 200          # ports checked at the same time
MAX_WORKERS = 500
BANNER_WAIT = 1.0              # seconds to wait for a service's first words

# The service usually found on a well-known port. It is only a guess: any program can listen on any port.
COMMON_SERVICES = {
    21: 'ftp', 22: 'ssh', 23: 'telnet', 25: 'smtp', 53: 'dns', 80: 'http', 110: 'pop3', 135: 'msrpc',
    139: 'netbios', 143: 'imap', 443: 'https', 445: 'smb', 993: 'imaps', 995: 'pop3s', 1433: 'mssql',
    3306: 'mysql', 3389: 'rdp', 5432: 'postgresql', 5900: 'vnc', 6379: 'redis', 8080: 'http-alt',
    8443: 'https-alt', 27017: 'mongodb',
}

# The address ranges of home, college and office networks, and of two computers joined by one cable.
# Python's is_private is wider than this: it also says True for documentation addresses such as 203.0.113.5.
LOCAL_NETWORKS = [ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16',
                                                    '169.254.0.0/16')]


@dataclass
class Result:
    """What one port did when Port Check tried to connect."""
    port: int
    state: str                
    seconds: float             
    service: str = ''          
    banner: str = ''           
    detail: str = ''


@dataclass
class Scan:
    """One whole scan, for the log."""
    host: str                  
    ip: str                    
    where: str                 
    ports: list[int]
    timeout: float
    workers: int
    banner: bool
    started: datetime          
    seconds: float
    results: list[Result] = field(default_factory=list)


# ------------------------------------------------------------------------------ TODO 1: which ports
def parse_ports(text: str) -> list[int]:
    """'22,80,8000-8010' -> [22, 80, 8000, 8001, ..., 8010]: sorted, each port once, spaces allowed.
    Anything else raises ValueError with a message that names the bad piece."""

    ports = set()

    for piece in text.split(','):
        piece = piece.strip()

        if not piece:
            raise ValueError("There is an empty piece")

        start_text, separator, end_text = piece.partition('-')

        try:
            start = int(start_text)
            end = int(end_text) if separator else start
        except ValueError:
            raise ValueError(
                f"'{piece}' is not a port or a range such as 8000-8010"
            ) from None

        if not (1 <= start <= 65535 and 1 <= end <= 65535):
            raise ValueError(
                f"'{piece}': ports must be between 1 and 65535"
            )

        if start > end:
            raise ValueError(
                f"'{piece}': ports run from 1 to 65535, with the lower number first"
            )

        ports.update(range(start, end + 1))

    return sorted(ports)

# ------------------------------------------------------------------------------ TODO 2: where the target is
def resolve(host: str) -> tuple[str, str]:
    """The IPv4 address of host (a name or an address) and where it is: 'this computer' (127.x.x.x),
    'local network' (inside LOCAL_NETWORKS) or 'internet'. A name that cannot be found raises ValueError."""

    try:
        ip = socket.gethostbyname(host)
    except socket.gaierror:
        raise ValueError(f"Cannot find host '{host}'. Check the hostname.") from None

    address = ipaddress.ip_address(ip)

    if address.is_loopback:
        location = 'this computer'
    elif any(address in network for network in LOCAL_NETWORKS):
        location = 'local network'
    else:
        location = 'internet'

    return ip, location


# ------------------------------------------------------------------------------ TODO 3: try one port
def probe(ip: str, port: int, timeout: float = DEFAULT_TIMEOUT, banner: bool = False,
          connect=socket.create_connection) -> Result:
    """Try a full TCP connection to ip:port and name what happened."""
    start_time = time.perf_counter()

    state = 'error'
    service_banner = ''
    detail = ''

    try:
        sock = connect((ip, port), timeout)

        with sock:
            state = 'open'

            if banner:
                service_banner = grab_banner(sock)

    except ConnectionRefusedError:
        state = 'closed'

    except TimeoutError:
        state = 'filtered'

    except OSError as exc:
        state = 'error'
        detail = str(exc)

    seconds = time.perf_counter() - start_time

    return Result(
        port=port,
        state=state,
        seconds=seconds,
        service=COMMON_SERVICES.get(port, ''),
        banner=service_banner,
        detail=detail
    )


# ------------------------------------------------------------------------------ TODO 4: many ports at once
def scan(ip: str, ports: list[int], timeout: float = DEFAULT_TIMEOUT, workers: int = DEFAULT_WORKERS,
         banner: bool = False, connect=socket.create_connection, progress=None) -> list[Result]:
    """Probe every port using multiple workers and return results sorted by port."""

    from concurrent.futures import ThreadPoolExecutor, as_completed

    if not ports:
        return []

    workers = max(1, min(workers, MAX_WORKERS))

    results = []

    with ThreadPoolExecutor(max_workers=workers) as executor:

        futures = {
            executor.submit(probe, ip, port, timeout, banner, connect): port
            for port in ports
        }

        total = len(futures)
        done = 0

        for future in as_completed(futures):
            result = future.result()
            results.append(result)

            done += 1

            if progress is not None:
                progress(done, total)

    results.sort(key=lambda result: result.port)

    return results


# ------------------------------------------------------------------------------ the service's first words (done)
def grab_banner(sock, wait: float = BANNER_WAIT) -> str:
    """Many services speak first: ssh, ftp and mail servers greet whoever connects. If this one stays quiet
    for `wait` seconds, ask the way a web browser would (HEAD /): a web server answers, most others stay
    quiet. Returns the first line, cleaned by clean_banner(), or '' when the service says nothing."""
    sock.settimeout(wait)
    try:
        data = sock.recv(1024)
    except TimeoutError:                       # quiet, so ask; TimeoutError is an OSError, so it comes first
        try:
            sock.sendall(b'HEAD / HTTP/1.0\r\n\r\n')
            data = sock.recv(1024)
        except OSError:
            return ''
    except OSError:
        return ''
    return clean_banner(data)


# ------------------------------------------------------------------------------ TODO 5: make a banner safe to show
def clean_banner(data: bytes, size: int = 60) -> str:
    if not data:
        return ''

    text = data.decode('utf-8', errors='replace')
    lines = text.splitlines()
    line = ''

    for item in lines:
        item = item.strip()
        if item:
            line = item
            break

    if not line:
        return ''

    line = ''.join(
        char if 32 <= ord(char) <= 126 else '.'
        for char in line
    )

    if line.startswith('HTTP/'):
        server = ''

        for header in lines[1:]:
            if header.lower().startswith('server:'):
                server = header.split(':', 1)[1].strip()
                break

        if server:
            server = ''.join(
                char if 32 <= ord(char) <= 126 else '.'
                for char in server
            )
            line += f' ({server})'

    if len(line) > size:
        line = line[:max(0, size - 3)] + '...'

    return line


# ------------------------------------------------------------------------------ the layout (done)
def port_ranges(ports: list[int]) -> str:
    """[6100, 6106, 6107, 6108] -> '6100, 6106-6108'; an empty list -> 'none'."""
    parts, ports = [], sorted(ports)
    i = 0
    while i < len(ports):
        j = i
        while j + 1 < len(ports) and ports[j + 1] == ports[j] + 1:
            j += 1
        parts.append(str(ports[i]) if i == j else f'{ports[i]}-{ports[j]}')
        i = j + 1
    return ', '.join(parts) or 'none'


def summary(results: list[Result]) -> str:
    """'5 open, 6 closed, 0 filtered, 0 errors'."""
    count = {state: sum(r.state == state for r in results) for state in (OPEN, CLOSED, FILTERED, ERROR)}
    errors = 'error' if count[ERROR] == 1 else 'errors'
    return f'{count[OPEN]} open, {count[CLOSED]} closed, {count[FILTERED]} filtered, {count[ERROR]} {errors}'


def target_text(host: str, ip: str, where: str) -> str:
    """'localhost (127.0.0.1, this computer)', or '127.0.0.1 (this computer)' when host is the address."""
    return f'{ip} ({where})' if host == ip else f'{host} ({ip}, {where})'


def table(results: list[Result]) -> list[str]:
    """The results as lines of a table: a header, then one line per port."""
    lines = [f'{"PORT":<7}{"STATE":<10}{"SERVICE":<11}{"TIME":>6}  BANNER']
    for r in results:
        lines.append(f'{r.port:<7}{r.state:<10}{r.service or "-":<11}{r.seconds:>5.2f}s  {r.banner or r.detail}'
                     .rstrip())
    return lines


# ------------------------------------------------------------------------------ TODO 6: the log
def write_log(path: Path, scan: Scan):
    counts = {
        state: sum(r.state == state for r in scan.results)
        for state in (OPEN, CLOSED, FILTERED, ERROR)
    }

    lines = [
        'Port Check log',
        f'Started:  {scan.started.isoformat(timespec="seconds")}',
        f'Target:   {target_text(scan.host, scan.ip, scan.where)}',
        f'Ports:    {port_ranges(scan.ports)} ({len(scan.ports)} ports)',
        f'Settings: timeout {scan.timeout:g} s, {scan.workers} at a time, banners {"on" if scan.banner else "off"}',
        f'Result:   {summary(scan.results)} in {scan.seconds:.1f} s',
        '',
    ]

    lines.extend(table([
        result for result in scan.results
        if result.state != CLOSED
    ]))

    closed_ports = [
        result.port for result in scan.results
        if result.state == CLOSED
    ]

    lines.append(f'Closed:   {port_ranges(closed_ports)}')

    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')