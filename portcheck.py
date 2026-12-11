"""portcheck.py: Port Check on the command line.

    python portcheck.py 127.0.0.1 --ports 6100-6110 --banner     the practice services (start them first)
    python portcheck.py localhost                                 ports 1 to 1024 on this computer
    python portcheck.py 127.0.0.1 --ports 6100-6110 --banner --log scan-log.txt
                                                                  the same, and saves a log

Scan only your own computer, or a machine you have written permission to test.
This file is done: your work is in scanner.py.
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from scanner import (CLOSED, DEFAULT_TIMEOUT, DEFAULT_WORKERS, MAX_WORKERS, Scan, parse_ports, resolve, scan,
                     summary, table, target_text, write_log)

SHOW_ALL_UP_TO = 50            # a scan of more ports than this hides its closed ports, unless --all


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Check which TCP ports on a computer answer. Scan only your own computer, or one you '
                    'have written permission to test.')
    parser.add_argument('host', help='a name or an address, such as localhost or 127.0.0.1')
    parser.add_argument('--ports', default='1-1024', help='ports and ranges, such as 22,80,8000-8010 '
                                                          '(default 1-1024)')
    parser.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT,
                        help=f'seconds to wait for each port (default {DEFAULT_TIMEOUT:g})')
    parser.add_argument('--workers', type=int, default=DEFAULT_WORKERS,
                        help=f'ports checked at the same time (default {DEFAULT_WORKERS}, at most {MAX_WORKERS})')
    parser.add_argument('--banner', action='store_true', help='read what each open port says first')
    parser.add_argument('--log', type=Path, help='save the results to this text file')
    parser.add_argument('--all', action='store_true', help='list closed ports too, even in a big scan')
    parser.add_argument('--i-have-permission', action='store_true',
                        help='needed to scan an address on the internet')
    args = parser.parse_args(argv)

    try:
        ports = parse_ports(args.ports)
        ip, where = resolve(args.host)
    except ValueError as err:
        print(f'Cannot scan: {err}')
        return 2
    if where == 'internet' and not args.i_have_permission:
        print(f'{target_text(args.host, ip, where)} is on the internet. Scan it only if you own it or have '
              'written permission, then add --i-have-permission.')
        return 2
    if where == 'local network':
        print('This address is on your local network: scan only devices you own or have permission to test.')
    workers = max(1, min(args.workers, MAX_WORKERS))
    print(f'Port Check: {target_text(args.host, ip, where)}, {len(ports)} ports, timeout {args.timeout:g} s, '
          f'{workers} at a time\n')

    live = sys.stdout.isatty()

    def progress(done: int, total: int):
        print(f'\r  {done} of {total} ports checked', end='', flush=True)

    started, clock = datetime.now().astimezone(), time.perf_counter()
    try:
        results = scan(ip, ports, args.timeout, workers, args.banner, progress=progress if live else None)
    except KeyboardInterrupt:
        print('\nStopped.')
        return 130
    seconds = time.perf_counter() - clock
    if live:
        print('\r' + ' ' * 40 + '\r', end='')

    shown = results if args.all or len(results) <= SHOW_ALL_UP_TO else [r for r in results if r.state != CLOSED]
    if shown:
        print('\n'.join(table(shown)))
    if len(shown) < len(results):
        print(f'Not shown: {len(results) - len(shown)} closed ports (add --all to list them)')
    print(f'\n{len(results)} ports in {seconds:.1f} seconds: {summary(results)}')
    if args.log:
        write_log(args.log, Scan(args.host, ip, where, ports, args.timeout, workers, args.banner, started, seconds,
                                 results))
        print(f'Log saved to {args.log}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
