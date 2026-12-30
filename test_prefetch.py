import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import prefetch


class StageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root = base / "bench"
        self.cache = self.root / "cache"
        self.tmp = self.root / "tmp"
        self.library = base / "LocalAI" / "models"
        for folder in (self.cache, self.tmp, self.library):
            folder.mkdir(parents=True)
        for key, value in (("ROOT", self.root), ("CACHE", self.cache), ("TMP", self.tmp)):
            mock = patch.object(prefetch.bench, key, value)
            mock.start()
            self.addCleanup(mock.stop)
        self.data = b"GGUF fixture data"
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.rev = "a" * 40
        self.meta = dict(target="b65", sha256=self.sha, size=len(self.data),
                         repo="org/model", filename="model.gguf")

    def test_existing_library_reused(self):
        (self.library / self.meta["filename"]).write_bytes(self.data)
        with patch.object(prefetch.fetch, "_metadata") as metadata, patch.object(prefetch.fetch, "get") as get:
            prefetch.stage("model", self.meta)
        metadata.assert_not_called()
        get.assert_not_called()
        self.assertFalse((self.tmp / "staged.json").exists())

    def test_other_cache_model_refused(self):
        (self.cache / ("b" * 64 + "-test.part")).write_bytes(b"partial")
        with patch.object(prefetch.fetch, "_metadata") as metadata, patch.object(prefetch.fetch, "get") as get:
            with self.assertRaises(RuntimeError):
                prefetch.stage("model", self.meta)
        metadata.assert_not_called()
        get.assert_not_called()

    def test_metadata_drift_refused(self):
        with patch.object(prefetch.fetch, "_metadata", return_value=(self.rev, "b" * 64, len(self.data))), \
             patch.object(prefetch.fetch, "get") as get:
            with self.assertRaises(ValueError):
                prefetch.stage("model", self.meta)
        get.assert_not_called()
        self.assertFalse((self.tmp / "staged.json").exists())

    def test_verified_receipt(self):
        path = self.cache / (self.sha + "-fixture.gguf")
        path.write_bytes(self.data)
        with patch.object(prefetch.fetch, "_metadata", return_value=(self.rev, self.sha, len(self.data))), \
             patch.object(prefetch.fetch, "get", return_value=(path, self.sha, self.rev, True)):
            prefetch.stage("model", self.meta)
        receipt = json.loads((self.tmp / "staged.json").read_text())
        self.assertEqual(receipt, dict(model="model", sha256=self.sha, revision=self.rev,
                                       size=len(self.data), filename="model.gguf"))

    def test_unowned_result_refused(self):
        path = self.cache / (self.sha + "-unowned.gguf")
        path.write_bytes(self.data)
        with patch.object(prefetch.fetch, "_metadata", return_value=(self.rev, self.sha, len(self.data))), \
             patch.object(prefetch.fetch, "get", return_value=(path, self.sha, self.rev, False)):
            with self.assertRaises(ValueError):
                prefetch.stage("model", self.meta)
        self.assertFalse((self.tmp / "staged.json").exists())


if __name__ == "__main__":
    unittest.main()
