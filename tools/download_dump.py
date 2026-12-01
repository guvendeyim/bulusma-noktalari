"""Download a Geofabrik dump, tolerating a missing latest daily file."""
import datetime
import hashlib
from pathlib import Path
import re
import subprocess
import sys

BASE = "https://download.geofabrik.de/europe/turkey/"


def fetch(url, target, progress=False):
    result = subprocess.run([
        "curl", "--fail", "--location", "--show-error",
        "--progress-bar" if progress else "--silent",
        "--connect-timeout", "15", "--speed-limit", "1024", "--speed-time", "60",
        "--output", str(target), "--write-out", "%{http_code} %{url_effective}", url,
    ], stdout=subprocess.PIPE, text=True)
    status, _, effective = result.stdout.partition(" ")
    return result.returncode, status, effective


def download(target):
    partial = target.with_name(target.name + ".part")
    checksum = target.with_name(target.name + ".md5.part")
    url = BASE + "turkey-latest.osm.pbf"
    try:
        for attempt in range(4):
            print(f"Döküm indiriliyor: {url}", file=sys.stderr, flush=True)
            code, status, effective = fetch(url, partial, progress=True)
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
        code, status, _ = fetch(effective + ".md5", checksum)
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
