# Port Check

A command-line tool that checks which TCP ports on a computer answer, tells open, closed and filtered apart, reads what each service says first, and saves a log of every scan.

**Built for:** Workora Cyber Security, Task 2 (Port Status Checker)

![The tool running in a terminal](screenshot.png)

## What it does

- Reads ports and ranges such as 22,80,8000-8010, and names any mistake in them
- Says whether the target is this computer, the local network or the internet, and asks for permission before it scans the internet
- Tries up to 500 ports at the same time, with a timeout for each
- Tells open, closed and filtered apart, and reports other network errors with their reason
- Reads what each open port says first (its banner) and makes it safe to print
- Saves a log with the time, the target, the settings, the totals and every port that answered

## Run it

1. Install Python 3.10 or newer.
2. Start the practice services: `python practice_server.py`, and leave that terminal open.
3. In a second terminal, scan them: `python portcheck.py 127.0.0.1 --ports 6100-6110 --banner --log scan-log.txt`.
4. Run the checks: `python check.py`.

## How I checked it

### How I checked it

- Ran `python check.py` and passed all 16 checks.
- Started the local practice services and scanned ports 6100–6110.
- Verified 5 open ports, 6 closed ports, and service banners for SSH, FTP, Mail, and HTTP.
- Generated and checked the scan log.

### What this project taught me

I learned how TCP port scanning works and how to identify open, closed, and filtered ports. I practised using Python sockets, multithreading, error handling, and banner grabbing. The most challenging part was handling multiple connections correctly. I would next like to improve the reporting and testing features.
## Use it responsibly

I scan only my own computer, or a machine I have written permission to test. The tool asks for --i-have-permission before it scans an address on the internet, and the practice services listen on 127.0.0.1 only.

## What this project taught me

WRITE TWO OR THREE SENTENCES IN YOUR OWN WORDS: WHAT WAS NEW, WHAT WAS HARD, WHAT YOU WOULD DO NEXT.
