"""Download a Geofabrik dump, tolerating a missing latest daily file."""
import datetime
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import time

BASE = "https://download.geofabrik.de/europe/turkey/"

# curl exit codes for a failed/aborted connection (not an HTTP-level response),
# e.g. transient blips between a CI runner and the server. Retried with backoff;
# an HTTP-level failure (404, etc.) is handled separately by the caller.
CONNECTION_ERROR_CODES = {6, 7, 28, 35, 52, 56}
RETRY_DELAYS = (10, 30, 60)


def fetch(url, target, progress=False):
    result = subprocess.run([
        "curl", "--fail", "--location", "--show-error",
        "--progress-bar" if progress else "--silent",
        "--connect-timeout", "15", "--speed-limit", "1024", "--speed-time", "60",
        "--output", str(target), "--write-out", "%{http_code} %{url_effective}", url,
    ], stdout=subprocess.PIPE, text=True)
    status, _, effective = result.stdout.partition(" ")
    return result.returncode, status, effective


def fetch_with_retries(url, target, progress=False):
    code, status, effective = fetch(url, target, progress=progress)
    for delay in RETRY_DELAYS:
        if code not in CONNECTION_ERROR_CODES:
            break
        print(f"UYARI: bağlantı hatası (curl {code}); {delay} sn sonra yeniden denenecek.", file=sys.stderr)
        time.sleep(delay)
        code, status, effective = fetch(url, target, progress=progress)
    return code, status, effective


def download(target):
    partial = target.with_name(target.name + ".part")
    checksum = target.with_name(target.name + ".md5.part")
    url = BASE + "turkey-latest.osm.pbf"
    try:
        for attempt in range(4):
            print(f"Döküm indiriliyor: {url}", file=sys.stderr, flush=True)
            code, status, effective = fetch_with_retries(url, partial, progress=True)
            if code == 0:
                break
            match = re.fullmatch(re.escape(BASE) + r"turkey-(\d{6})\.osm\.pbf", effective)
            if code != 22 or status != "404" or not match or attempt == 3:
                raise RuntimeError(f"Döküm indirilemedi: {effective or url} (HTTP {status}, curl {code})")
            date = datetime.datetime.strptime(match[1], "%y%m%d").date()
            previous = date - datetime.timedelta(days=1)
            print(f"UYARI: {date} dökümü sunucuda yok; {previous} deneniyor.", file=sys.stderr)
            url = BASE + f"turkey-{previous:%y%m%d}.osm.pbf"
        # Use the resolved dated URL so a daily latest change cannot mix two dumps.
        code, status, _ = fetch_with_retries(effective + ".md5", checksum)
        if code:
            raise RuntimeError(f"MD5 indirilemedi (HTTP {status}, curl {code})")
        fields = checksum.read_text().split()
        expected = fields[0] if fields else ""
        digest = hashlib.md5()
        with partial.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        if not re.fullmatch(r"[0-9a-fA-F]{32}", expected) or digest.hexdigest() != expected.lower():
            raise RuntimeError("MD5 tutmuyor: indirme bozuk")
        partial.replace(target)
        print(f"Doğrulanan döküm: {effective}", file=sys.stderr)
    finally:
        partial.unlink(missing_ok=True)
        checksum.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        download(Path(sys.argv[1]))
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))
