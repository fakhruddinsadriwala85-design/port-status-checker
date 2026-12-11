"""practice_server.py: five made-up services on your own computer, for Port Check to find.

    python practice_server.py      starts them. Leave this terminal open and scan from a second one:
                                   python portcheck.py 127.0.0.1 --ports 6100-6110 --banner
    Ctrl + C                       stops them

They listen on 127.0.0.1 only, so nothing outside this computer can reach them. They are not real servers:
three greet whoever connects, one answers a web request, and one says nothing at all.
This file is done.
"""
from __future__ import annotations

import socketserver
import sys
import threading
import time

HOST = '127.0.0.1'
HOLD = 5.0                     # seconds a service keeps a quiet connection open

# port, name, greeting (sent as soon as someone connects), answer (sent after a web request)
SERVICES = [
    (6101, 'ssh', b'SSH-2.0-PracticeSSH_1.0\r\n', None),
    (6102, 'ftp', b'220 Practice FTP service ready\r\n', None),
    (6103, 'mail', b'220 mail.practice.test ESMTP Practice ready\r\n', None),
    (6104, 'web', None, b'HTTP/1.0 200 OK\r\nServer: PracticeWeb/1.0\r\nContent-Type: text/plain\r\n'
                        b'Content-Length: 18\r\n\r\nA practice page.\r\n'),
    (6105, 'silent', None, None),
]


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        greeting, answer = self.server.greeting, self.server.answer
        self.request.settimeout(HOLD)
        try:
            if greeting:
                self.request.sendall(greeting)
            if answer:
                asked = b''
                while b'\r\n\r\n' not in asked and b'\n\n' not in asked and len(asked) < 4096:
                    chunk = self.request.recv(1024)
                    if not chunk:
                        return
                    asked += chunk
                self.request.sendall(answer)
                return
            while self.request.recv(1024):     # wait until the other side hangs up, or HOLD runs out
                pass
        except OSError:
            pass


class _Service(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, port: int, name: str, greeting: bytes | None, answer: bytes | None):
        self.name, self.greeting, self.answer = name, greeting, answer
        super().__init__((HOST, port), _Handler)


def start(services=SERVICES, ports: list[int] | None = None):
    """Start the services in the background. ports, one per service, replaces their port numbers (0 means
    any free port). Returns (running, skipped): skipped lists (port, name) for ports already in use."""
    running, skipped = [], []
    for i, (port, name, greeting, answer) in enumerate(services):
        port = port if ports is None else ports[i]
        try:
            service = _Service(port, name, greeting, answer)
        except OSError:
            skipped.append((port, name))
            continue
        threading.Thread(target=service.serve_forever, kwargs={'poll_interval': 0.2}, daemon=True).start()
        running.append(service)
    return running, skipped


def stop(running):
    for service in running:
        service.shutdown()
        service.server_close()


def main() -> int:
    running, skipped = start()
    for port, name in skipped:
        print(f'Port {port} is already in use on this computer, so the {name} practice service is skipped.')
    if not running:
        print('No practice service could start.')
        return 1
    listed = ', '.join(f'{service.server_address[1]} ({service.name})' for service in running)
    print(f'Practice services on {HOST}: {listed}')
    print('Scan them from a second terminal: python portcheck.py 127.0.0.1 --ports 6100-6110 --banner')
    print('Press Ctrl + C here to stop them.', flush=True)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print('Stopped.')
    finally:
        stop(running)
    return 0


if __name__ == '__main__':
    sys.exit(main())
