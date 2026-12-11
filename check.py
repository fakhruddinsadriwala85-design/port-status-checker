"""check.py: checks your code the way a reviewer would.

    python check.py

Each line says PASS or FAIL, and a FAIL line says what came back instead. It loads your files fresh every
time, so run it after each TODO. Checks that write files work in a temporary copy of the practice data,
so your own files stay as they are. You do not need to change this file.
"""
from __future__ import annotations

import builtins
import contextlib
import getpass
import importlib
import io
import os
import re
import shutil
import sys
import tempfile
import threading
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True          # no __pycache__ folders from the checks
OUT = sys.stdout                         # the terminal: your code's own prints are hidden during a check
LIMIT = 30                               # seconds one check may take
CHECKS: list[tuple[str, object]] = []
results: list[bool] = []


def no_typing(*args, **kwargs):
    raise EOFError('check.py cannot type into input() or getpass(): call them only inside main()')


builtins.input = no_typing
getpass.getpass = no_typing


class Skip(Exception):
    pass


class TooSlow(Exception):
    """A check ran past LIMIT (not Python's TimeoutError, which your own code may raise)."""


def check(name: str):
    """Register a check. Checks run in the order they are written."""
    def register(fn):
        CHECKS.append((name, fn))
        return fn
    return register


def expect(condition, message: str):
    if not condition:
        raise AssertionError(message)


def needs(value, what: str):
    if value is None:
        raise Skip(f'skipped: {what} did not work, so this cannot be tested yet')
    return value


def load(name: str):
    """Import one of your files fresh, so every check sees your latest code."""
    for loaded in [m for m in sys.modules if m == name or m.startswith(name + '.')]:
        del sys.modules[loaded]
    importlib.invalidate_caches()
    return importlib.import_module(name)


def workdir() -> Path:
    """A fresh temporary folder with a copy of data/, for checks that write files."""
    folder = Path(tempfile.mkdtemp(prefix='check-'))
    if (HERE / 'data').is_dir():
        shutil.copytree(HERE / 'data', folder / 'data')
    return folder


def short(value, size: int = 70) -> str:
    text = repr(value)
    return text if len(text) <= size else text[:size - 3] + '...'


def not_installed(err: BaseException) -> bool:
    """True when err is a missing package that requirements.txt lists (so pip install is the fix)."""
    path = HERE / 'requirements.txt'
    if not isinstance(err, ModuleNotFoundError) or not err.name or not path.exists():
        return False
    listed = {re.split(r'[<>=!~;\[\s]', line.strip(), maxsplit=1)[0].lower().replace('-', '_')
              for line in path.read_text(encoding='utf-8').splitlines() if line.strip() and line[0] != '#'}
    return err.name.split('.')[0].lower() in listed


def explain(err: BaseException) -> str:
    if isinstance(err, NotImplementedError):
        return f'not written yet: {err}' if str(err) else 'not written yet'
    if isinstance(err, (AssertionError, Skip, TooSlow)):
        return str(err)
    if not_installed(err):
        return f'{err}: turn on .venv, then run pip install -r requirements.txt'
    if isinstance(err, SyntaxError) and err.filename:
        return f'SyntaxError: {err.msg} ({Path(err.filename).name}, line {err.lineno})'
    frames = [f for f in traceback.extract_tb(err.__traceback__)
              if Path(f.filename).resolve().parent == HERE and Path(f.filename).name != 'check.py']
    where = f' ({Path(frames[-1].filename).name}, line {frames[-1].lineno})' if frames else ''
    return f'{type(err).__name__}: {err}{where}'


def run_one(fn) -> BaseException | None:
    """Run one check with a time limit."""
    outcome: list[BaseException | None] = []

    def target():
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                fn()
            outcome.append(None)
        except BaseException as err:  # noqa: BLE001  (a check reports every kind of error)
            outcome.append(err)

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    worker.join(LIMIT)
    if worker.is_alive():
        return TooSlow(f'still running after {LIMIT} seconds: look for a loop that never ends')
    return outcome[0]


def say(text: str = ''):
    OUT.write(text + '\n')


# ---------------------------------------------------------------- the checks for this task
# The checks for Task 2: Port Check. Most of them use stand-in connections, so no network is touched at all;
# the rest connect only to 127.0.0.1, at practice services that check.py starts and stops itself.
import contextlib
import errno
import io
import re
import socket
import time
from datetime import datetime, timedelta, timezone


def s():
    return load('scanner')


class FakeSocket:
    """Acts like a connected socket: sends greeting first, and answer once something was sent to it."""
    def __init__(self, greeting=b'', answer=b''):
        self.greeting, self.answer, self.sent, self.closed = greeting, answer, b'', False

    def settimeout(self, value):
        pass

    def recv(self, size):
        if self.greeting:
            data, self.greeting = self.greeting, b''
            return data
        if self.sent and self.answer:
            data, self.answer = self.answer, b''
            return data
        raise TimeoutError('timed out')

    def sendall(self, data):
        self.sent += data

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def stand_in(kind, delay=0.0, calls=None, sockets=None):
    """A stand-in for socket.create_connection. kind is 'open', 'closed', 'silent' or 'unreachable', or a
    function port -> kind."""
    def connect(address, timeout=None, *args, **kwargs):
        if calls is not None:
            calls.append((address, timeout))
        if delay:
            time.sleep(delay)
        what = kind(address[1]) if callable(kind) else kind
        if what == 'open':
            sock = FakeSocket()
            if sockets is not None:
                sockets.append(sock)
            return sock
        if what == 'closed':
            raise ConnectionRefusedError(errno.ECONNREFUSED, 'Connection refused')
        if what == 'silent':
            raise TimeoutError('timed out')
        raise OSError(errno.EHOSTUNREACH, 'No route to host')
    return connect


@contextlib.contextmanager
def practice():
    """The practice services on free ports of 127.0.0.1: yields {name: port}."""
    server = load('practice_server')
    running, skipped = server.start(ports=[0] * len(server.SERVICES))
    try:
        expect(not skipped, 'a practice service could not start')
        yield {service.name: service.server_address[1] for service in running}
    finally:
        server.stop(running)


def free_port():
    """A port on 127.0.0.1 that nothing listens on."""
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


@check('The practice services start and greet whoever connects (done for you)')
def _():
    with practice() as ports:
        with socket.create_connection(('127.0.0.1', ports['ssh']), timeout=3) as sock:
            hello = sock.recv(100)
    expect(hello.startswith(b'SSH-2.0-PracticeSSH'), f'the ssh practice service said {short(hello)}')


@check('port_ranges(), summary() and table() lay out the results (done for you)')
def _():
    m = s()
    expect(m.port_ranges([6110, 6100, 6106, 6107, 6108, 6109]) == '6100, 6106-6110', 'port_ranges() changed')
    expect(m.port_ranges([]) == 'none', "port_ranges([]) should be 'none'")
    results = [m.Result(22, m.OPEN, 0.01, 'ssh'), m.Result(23, m.CLOSED, 0.01, 'telnet')]
    expect(m.summary(results) == '1 open, 1 closed, 0 filtered, 0 errors', 'summary() changed')
    expect(len(m.table(results)) == 3, 'table() should give a header and one line per port')


@check('parse_ports(): single ports, lists and ranges, sorted, each port once')
def _():
    m = s()
    for text, want in [('80', [80]), ('22,80,443', [22, 80, 443]), ('8000-8003', [8000, 8001, 8002, 8003]),
                       ('443, 80,80, 1-3', [1, 2, 3, 80, 443]), ('5-5', [5]), ('65535', [65535])]:
        got = m.parse_ports(text)
        expect(got == want, f'parse_ports({text!r}) should be {want}, got {short(got)}')


@check('parse_ports(): a bad piece is a ValueError that names it')
def _():
    m = s()
    for text, piece in [('80,http', 'http'), ('90-80', '90-80'), ('0', '0'), ('65536', '65536'),
                        ('1-2-3', '1-2-3'), ('22,,80', ''), ('', '')]:
        try:
            got = m.parse_ports(text)
        except ValueError as err:
            expect(piece in str(err), f'the message for {text!r} should name {piece!r}, got {short(str(err))}')
        else:
            raise AssertionError(f'parse_ports({text!r}) should raise ValueError, got {short(got)}')


@check('resolve(): this computer, the local network or the internet')
def _():
    m = s()
    for host, want in [('127.0.0.1', ('127.0.0.1', 'this computer')), ('localhost', ('127.0.0.1', 'this computer')),
                       ('127.4.5.6', ('127.4.5.6', 'this computer')), ('192.168.1.20', ('192.168.1.20', 'local network')),
                       ('10.0.0.7', ('10.0.0.7', 'local network')), ('172.31.255.1', ('172.31.255.1', 'local network')),
                       ('172.32.0.1', ('172.32.0.1', 'internet')), ('203.0.113.5', ('203.0.113.5', 'internet'))]:
        got = m.resolve(host)
        expect(tuple(got) == want, f'resolve({host!r}) should be {want}, got {short(got)}')


@check('probe(): connected is open, refused is closed, no answer is filtered')
def _():
    m = s()
    calls, sockets = [], []
    got = m.probe('203.0.113.5', 6101, 1.5, connect=stand_in('open', calls=calls, sockets=sockets))
    expect(got.state == 'open', f'a connection that works should be open, got {short(got.state)}')
    expect(calls and tuple(calls[0][0]) == ('203.0.113.5', 6101) and calls[0][1] == 1.5,
           f'connect() should get ((ip, port), timeout), got {short(calls)}')
    expect(sockets and sockets[0].closed, 'probe() should close the socket when it has finished')
    for kind, want in [('closed', 'closed'), ('silent', 'filtered')]:
        got = m.probe('203.0.113.5', 6101, 1.5, connect=stand_in(kind))
        expect(got.state == want, f'a {kind} port should be {want!r}, got {short(got.state)}')


@check('probe(): other network errors are error with the reason; the time and service are kept')
def _():
    m = s()
    got = m.probe('203.0.113.5', 22, 1.0, connect=stand_in('unreachable'))
    expect(got.state == 'error' and 'No route to host' in got.detail,
           f'an unreachable host should be error with its reason, got {short((got.state, got.detail))}')
    expect(got.service == 'ssh', f'port 22 should show the service ssh, got {short(got.service)}')
    got = m.probe('203.0.113.5', 6101, 1.0, connect=stand_in('closed', delay=0.2))
    expect(0.15 <= got.seconds <= 1.5, f'a refusal after 0.2 seconds should take about 0.2, got {short(got.seconds)}')
    expect(got.service == '', f'6101 is not a well-known port, so service should be empty, got {short(got.service)}')


@check('probe() on this computer: a listening port is open, a free port is closed')
def _():
    m = s()
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(5)
        got = m.probe('127.0.0.1', listener.getsockname()[1], 3.0)
    expect(got.state == 'open', f'a port with a listener should be open, got {short(got.state)}')
    got = m.probe('127.0.0.1', free_port(), 3.0)
    expect(got.state == 'closed', f'a port nobody listens on should be closed, got {short((got.state, got.detail))}')


@check('scan(): many ports at the same time, returned in port order')
def _():
    m = s()
    done = []
    start = time.perf_counter()
    got = m.scan('203.0.113.5', list(range(6140, 6100, -1)), 1.0, 20,
                 connect=stand_in(lambda port: 'open' if port % 2 == 0 else 'closed', delay=0.25),
                 progress=lambda n, total: done.append((n, total)))
    took = time.perf_counter() - start
    expect([r.port for r in got] == list(range(6101, 6141)), 'the results should be sorted by port')
    expect(all(r.state == ('open' if r.port % 2 == 0 else 'closed') for r in got), 'some states are wrong')
    expect(took < 2.0, f'40 ports of 0.25 seconds each, 20 at a time, took {took:.1f} seconds: '
                       'they should run at the same time (about 0.5 seconds)')
    expect(len(done) == 40 and max(done)[0] == 40 and all(t == 40 for _, t in done),
           f'progress(done, total) should be called once per port, got {len(done)} calls')


@check('scan(): one worker still works, and no ports means no results')
def _():
    m = s()
    got = m.scan('203.0.113.5', [3, 1, 2], 1.0, 1, connect=stand_in('closed'))
    expect([r.port for r in got] == [1, 2, 3], f'workers=1: expected ports [1, 2, 3], got {short(got)}')
    expect(m.scan('203.0.113.5', [], connect=stand_in('open')) == [], 'scan() of no ports should be []')


@check('clean_banner(): the first line with text, printable and at most 60 characters')
def _():
    m = s()
    for data, want in [(b'SSH-2.0-OpenSSH_9.6\r\n', 'SSH-2.0-OpenSSH_9.6'), (b'\r\n\r\n220 ready\r\nnext', '220 ready'),
                       (b'  hello \n', 'hello'), (b'', ''), (b'\r\n', ''), (b'caf\xe9 \x00ok', 'caf. .ok'),
                       (b'x' * 80, 'x' * 57 + '...'), (b'y' * 60, 'y' * 60)]:
        got = m.clean_banner(data)
        expect(got == want, f'clean_banner({short(data, 40)}) should be {want!r}, got {short(got)}')


@check('clean_banner(): web servers add their name; control codes become harmless')
def _():
    m = s()
    got = m.clean_banner(b'HTTP/1.1 200 OK\r\nDate: today\r\nServer: nginx/1.24.0\r\n\r\n')
    expect(got == 'HTTP/1.1 200 OK (nginx/1.24.0)', f'expected the status line and the server name, got {short(got)}')
    got = m.clean_banner(b'HTTP/1.0 404 Not Found\r\n\r\n')
    expect(got == 'HTTP/1.0 404 Not Found', f'with no Server header, expected only the status line, got {short(got)}')
    got = m.clean_banner(b'\x1b[2J\x1b[31mhacked\r\n')
    expect('\x1b' not in got and got == '.[2J.[31mhacked',
           f'an escape character could clear or recolour the terminal: expected .[2J.[31mhacked, got {short(got)}')


@check('scan() with banners on reads what each practice service says')
def _():
    m = s()
    with practice() as ports:
        got = m.scan('127.0.0.1', list(ports.values()), 3.0, 10, banner=True)
    said = {r.port: r for r in got}
    for name, want in [('ssh', 'SSH-2.0-PracticeSSH_1.0'), ('ftp', '220 Practice FTP service ready'),
                       ('web', 'HTTP/1.0 200 OK (PracticeWeb/1.0)'), ('silent', '')]:
        r = said.get(ports[name])
        expect(r is not None and r.state == 'open', f'the {name} practice service should be open')
        expect(r.banner == want, f'the {name} practice service: expected banner {want!r}, got {short(r.banner)}')


def sample(m):
    started = datetime(2026, 12, 7, 14, 3, 11, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    results = [m.Result(6100, m.CLOSED, 2.03), m.Result(6101, m.OPEN, 0.01, '', 'SSH-2.0-PracticeSSH_1.0'),
               m.Result(6102, m.FILTERED, 3.0), m.Result(6103, m.ERROR, 0.02, '', '', 'No route to host'),
               m.Result(6104, m.CLOSED, 2.01), m.Result(6105, m.CLOSED, 2.02), m.Result(6107, m.CLOSED, 2.0)]
    scan = m.Scan('localhost', '127.0.0.1', 'this computer', [6100, 6101, 6102, 6103, 6104, 6105, 6107], 3.0, 200,
                  True, started, 3.04, results)
    path = workdir() / 'scan-log.txt'
    m.write_log(path, scan)
    return path.read_text(encoding='utf-8')


@check('write_log(): the start time with its time zone, the target, the settings and the totals')
def _():
    text = sample(s())
    for want, why in [(r'2026-12-07T14:03:11\+05:30', 'the start time with its time zone, 2026-12-07T14:03:11+05:30'),
                      (r'localhost \(127\.0\.0\.1, this computer\)', 'the target and where it is'),
                      (r'6100-6105, 6107 \(7 ports\)', 'the ports as ranges and how many: 6100-6105, 6107 (7 ports)'),
                      (r'timeout 3(\.0)? s, 200 at a time, banners on', 'the settings: timeout 3 s, 200 at a time, banners on'),
                      (r'1 open, 4 closed, 1 filtered, 1 error in 3\.0\d* s', 'the totals and the time: 1 open, ... in 3.0 s')]:
        expect(re.search(want, text), f'the log should have {why}')


@check('write_log(): one line per open, filtered or error port; closed ports as ranges')
def _():
    text = sample(s())
    lines = text.splitlines()
    for port, words in [('6101', 'SSH-2.0-PracticeSSH_1.0'), ('6102', 'filtered'), ('6103', 'No route to host')]:
        expect(any(line.startswith(port) and words in line for line in lines),
               f'expected a line for port {port} with {words!r}')
    expect(not any(line.startswith(('6100', '6104')) for line in lines),
           'closed ports should not get a line of their own')
    expect(any(line.startswith('Closed:') and line.endswith('6100, 6104-6105, 6107') for line in lines),
           "expected a last line 'Closed:   6100, 6104-6105, 6107'")


@check('portcheck.py scans the practice services, saves a log, and asks before scanning the internet')
def _():
    portcheck = load('portcheck')
    log = workdir() / 'scan-log.txt'
    out = io.StringIO()
    with practice() as ports, contextlib.redirect_stdout(out):
        code = portcheck.main(['127.0.0.1', '--ports', f'{ports["ssh"]},{ports["web"]},{free_port()}', '--banner',
                               '--log', str(log)])
    text = out.getvalue()
    expect(code == 0 and 'SSH-2.0-PracticeSSH_1.0' in text and '2 open, 1 closed' in text,
           f'expected the table and "3 ports in ... 2 open, 1 closed", got {short(text[-160:], 160)}')
    expect(log.exists() and 'PracticeWeb/1.0' in log.read_text(encoding='utf-8'), 'the log was not saved')
    out = io.StringIO()
    start = time.perf_counter()
    with contextlib.redirect_stdout(out):
        code = portcheck.main(['203.0.113.5', '--ports', '80'])
    expect(code == 2 and 'permission' in out.getvalue() and time.perf_counter() - start < 1.0,
           'an internet address without --i-have-permission should stop before it tries any port')

# ---------------------------------------------------------------- run them
if __name__ == '__main__':
    say('Checking your code\n')
    for name, fn in CHECKS:
        err = run_one(fn)
        results.append(err is None)
        say(f'  {"PASS" if err is None else "FAIL"}  {name}')
        if err is not None:
            say(f'        {explain(err)}')
    passed = sum(results)
    say(f'\n{passed} of {len(results)} checks passed.')
    if passed == len(results):
        say('Your code does everything the checker tests. Now work through the test plan in the guide.')
    OUT.flush()
    os._exit(0 if passed == len(results) else 1)
