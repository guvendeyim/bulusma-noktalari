import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("download_dump", Path(__file__).resolve().parents[1] / "tools/download_dump.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class DownloadTests(unittest.TestCase):
    def run_download(self, missing=0, failure=None, bad_md5=False):
        calls = []
        payload = b"example PBF payload"

        def fetch(url, target, progress=False):
            calls.append(url)
            if url.endswith(".md5"):
                target.write_text(("0" * 32 if bad_md5 else hashlib.md5(payload).hexdigest()) + "  dump.pbf\n")
                return 0, "200", url
            effective = url.replace("latest", "261122")
            target.write_bytes(payload)
            if failure:
                return failure[0], failure[1], effective
            if len(calls) <= missing:
                return 22, "404", effective
            return 0, "200", effective

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "dump.pbf"
            target.write_bytes(b"existing")
            with patch.object(module, "fetch", side_effect=fetch), patch.object(module.time, "sleep"):
                if failure or bad_md5 or missing > 3:
                    with self.assertRaises(RuntimeError):
                        module.download(target)
                    self.assertEqual(target.read_bytes(), b"existing")
                else:
                    module.download(target)
                    self.assertEqual(target.read_bytes(), payload)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["dump.pbf"])
        return calls

    def test_latest_checksum_is_pinned_to_resolved_date(self):
        calls = self.run_download()
        self.assertEqual(calls[-1], module.BASE + "turkey-261122.osm.pbf.md5")

    def test_missing_latest_uses_previous_day_and_its_checksum(self):
        calls = self.run_download(missing=1)
        self.assertEqual(calls[1:], [module.BASE + "turkey-261121.osm.pbf", module.BASE + "turkey-261121.osm.pbf.md5"])

    def test_fallback_is_bounded(self):
        self.assertEqual(len(self.run_download(missing=4)), 4)

    def test_connection_failure_retries_then_gives_up_without_fallback(self):
        # 28 (timeout) is a connection-class curl code: retried with backoff, but a
        # persistent failure still must not fall back to the previous day's dump.
        self.assertEqual(len(self.run_download(failure=(28, "000"))), 1 + len(module.RETRY_DELAYS))

    def test_http_failure_does_not_retry_or_fallback(self):
        # A non-connection curl failure (e.g. a 500) is not in CONNECTION_ERROR_CODES,
        # so it must fail fast with a single attempt.
        self.assertEqual(len(self.run_download(failure=(22, "500"))), 1)

    def test_connection_failure_recovers_within_retry_budget(self):
        calls = []
        payload = b"example PBF payload"
        attempts_before_success = len(module.RETRY_DELAYS)  # exhausts all but the last retry

        def fetch(url, target, progress=False):
            calls.append(url)
            if url.endswith(".md5"):
                target.write_text(hashlib.md5(payload).hexdigest() + "  dump.pbf\n")
                return 0, "200", url
            effective = url.replace("latest", "261122")
            if len([c for c in calls if not c.endswith(".md5")]) <= attempts_before_success:
                return 28, "000", effective
            target.write_bytes(payload)
            return 0, "200", effective

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "dump.pbf"
            target.write_bytes(b"existing")
            with patch.object(module, "fetch", side_effect=fetch), patch.object(module.time, "sleep") as sleep:
                module.download(target)
            self.assertEqual(target.read_bytes(), payload)
            self.assertEqual(sleep.call_count, attempts_before_success)

    def test_bad_checksum_preserves_existing_file(self):
        self.run_download(bad_md5=True)


if __name__ == "__main__":
    unittest.main()
