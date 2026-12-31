"""Offline behavior tests for plans, archive checks, promotion and rollback ordering."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import common as c
import distribution as d
import packages as p
import resolve


class Plans(unittest.TestCase):
    def test_resolve_and_pin(self):
        env = dict(SOURCE="upstream", SOURCE_REF="latest", MODE="host", JOBS="", NOTES="界面检查",
                   SHARE="false", GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="1",
                   GITHUB_RUN_NUMBER="9", GITHUB_SHA="1" * 40)
        with patch("resolve.api", return_value={"tag_name": "v1.8.4"}), \
             patch("common.api", return_value={"sha": "a" * 40}) as lookup:
            plan = resolve.resolve(env)
        lookup.assert_called_once_with("repos/AEAssistDev/AEAssist/commits/v1.8.4")
        self.assertFalse(plan["share"])
        self.assertEqual(plan["tag"], "preview-123-1")
        for key, bad in (("SOURCE", "other"), ("SOURCE_REF", "--exec"),
                         ("SOURCE_REF", "main;echo something"), ("NOTES", "abc\nnext")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                resolve.resolve({**env, key: bad})

    def test_job_selector(self):
        self.assertEqual(c.jobs_for("SamuraiAI， MachinistAI"), ["MachinistAI", "SamuraiAI"])
        for bad in ("", "../SamuraiAI", "SamuraiAI,SamuraiAI", "SamuraiAI,",
                    "A/B", "SamuraiAI\nBadAI", "FooAI;Remove-Item"):
            with self.subTest(job=bad), self.assertRaises(ValueError):
                c.jobs_for(bad)

    def test_host_versions(self):
        self.assertEqual(c.host_version("1.7.0", 1, 1), "1.7.0.11")
        self.assertEqual(c.host_version("1.8.4", 2, 3), "1.8.4.23")
        for base, number, attempt in (("1.2.3.4", 1, 1), ("1.7.0", 1, 10), ("1.8.4", 6554, 1)):
            with self.assertRaises(ValueError):
                c.host_version(base, number, attempt)

    def test_acr_target_is_release_not_main(self):
        release = {"tag_name": "v1.8.4", "assets": [
            {"name": p.HOST_ZIP, "size": 100, "digest": "sha256:" + "b"*64}]}
        with patch("resolve.api", return_value=release), \
             patch("resolve.source_commit", return_value="a"*40) as pin:
            target = resolve.target_host("latest")
        self.assertEqual(target["version"], "1.8.4.0")
        pin.assert_called_once_with(c.UPSTREAM, "v1.8.4")
        for bad in ("preview-12/../main", "refs/heads/main", "1.8.4.12"):
            with self.assertRaises(ValueError):
                resolve.target_host(bad)


class Archives(unittest.TestCase):
    def test_unsafe_names(self):
        for entry in ("../escape", "/rooted", "d:c", "x\\a", "X/NUL.txt", "x/.", "x/../x", "a.DLL"):
            with self.subTest(name=entry), io.BytesIO() as buf, zipfile.ZipFile(buf, "w") as z:
                z.writestr("A.dll", b"base")
                z.writestr(entry, b"bad")
                with self.assertRaises(ValueError):
                    p.check_archive(z)

    def test_readback_rejects_bad_hash_or_length(self):
        asset = {"browser_download_url": c.release_url("preview-111-1", "host.zip"),
                 "digest": "sha256:" + hashlib.sha256(b"abc").hexdigest(), "size": 3, "name": "host.zip"}
        for data in (b"abd", b"ab", b"abcd"):
            with patch("urllib.request.urlopen", return_value=io.BytesIO(data)), self.assertRaises(ValueError):
                d.read_asset(asset, 3)
        with patch("urllib.request.urlopen", return_value=io.BytesIO(b"abc")):
            self.assertEqual(d.read_asset(asset, 3), b"abc")

    def test_acr_zip_matches_job_and_declared_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = {"tag": "preview-101-1", "target": {"version": "1.8.4.0"},
                    "sourceSha": "a" * 40, "share": True}
            with zipfile.ZipFile(root / "SamuraiAI.zip", "w") as z:
                z.writestr("SamuraiAI/SamuraiAI.dll",
                           b"MZ\x01\x00\x16AEAssist.ACR.SamuraiAI\x01\x00T\x08\x0fContractVersion\x03\0\0\0")
                z.writestr("SamuraiAI/" + p.COMMON, b"MZ")
                z.writestr("SamuraiAI/LICENSE", b"test")
            info = p.acr_info(plan, root, "SamuraiAI")
            self.assertEqual(info["contractVersion"], 3)
            self.assertEqual(info["url"], c.release_url(plan["tag"], "SamuraiAI.zip"))
            with zipfile.ZipFile(root / "SamuraiAI.zip", "a") as z:
                z.writestr("SamuraiAI/AEAssist4.dll", b"MZ")
            with self.assertRaises(ValueError):
                p.acr_info(plan, root, "SamuraiAI")


class Channels(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        c.save(self.root / "pluginmaster.json", [{"AssemblyVersion": "1.8.4.11"}])
        for job in ("SamuraiAI", "MachinistAI"):
            c.save(self.root / ("acr-" + job + ".json"), {"job": job})
        self.empty = {"schemaVersion": 1, "channels": {}}

    def build(self, number, mode="host", version="1.8.4.11", jobs=None):
        return {"plan": {"repo": c.UPSTREAM, "tag": f"preview-{100 + number}-1",
                         "mode": mode, "runNumber": number, "sourceSha": "b" * 40},
                "version": version, "jobs": jobs or ["SamuraiAI"]}

    def next(self, before, data):
        return json.loads(d.feed_changes(before, data, self.root)["index.json"])

    def test_only_selected_feeds_change(self):
        host = self.next(self.empty, self.build(1))
        first = self.next(host, self.build(2, "acr", "1.8.4.0", ["MachinistAI", "SamuraiAI"]))
        change = d.feed_changes(first, self.build(3, "acr", "1.8.4.0"), self.root)
        self.assertEqual(set(change), {"index.json", "history/preview-103-1.json", "acr/1.8.4.0/SamuraiAI.json"})
        new = json.loads(change["index.json"])["channels"]
        self.assertEqual(new["host"], host["channels"]["host"])
        self.assertEqual(new["acr/1.8.4.0/MachinistAI"]["tag"], "preview-102-1")
        self.assertEqual(new["acr/1.8.4.0/SamuraiAI"]["previous"], "preview-102-1")

    def test_late_job_cannot_rollback_or_partially_promote(self):
        state = self.next(self.empty, self.build(4, "acr"))
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.next(state, self.build(3, "acr", jobs=["MachinistAI", "SamuraiAI"]))
        self.assertEqual(len(state["channels"]), 1)
        state = self.next(state, self.build(2))
        for number, version in ((3, "1.7.0.31"), (3, "1.8.4.11"), (1, "1.9.0.11")):
            with self.assertRaises(ValueError):
                self.next(state, self.build(number, version=version))
        updated = self.next(state, self.build(5, version="1.8.4.51"))
        self.assertEqual(updated["channels"]["host"]["previous"], "preview-102-1")

    def test_missing_or_corrupt_release_never_writes_a_ref(self):
        with patch("distribution.verify_release", side_effect=ValueError("bad bytes")), \
             patch("distribution.advance") as update:
            with self.assertRaises(ValueError):
                d.promote("preview-123-1", False)
        update.assert_not_called()

    def test_concurrent_update_never_forces_the_ref(self):
        head = "a"*40
        with patch("distribution.api", side_effect=[
            {"owner": {"login": "leahana", "id": 53849184}},
            {"tree": {"sha": "b"*40}}, {"sha": "c"*40}, {"sha": "d"*40}, RuntimeError("409")
        ]) as api:
            with self.assertRaisesRegex(RuntimeError, "409"):
                d.advance(head, {"index.json": "{}"}, "preview-123-1")
            self.assertEqual(api.call_args.kwargs["payload"], {"sha": "d"*40, "force": False})
            self.assertEqual(api.call_args_list[-2].kwargs["payload"]["parents"], [head])

    def test_dry_run_does_not_write(self):
        with patch("distribution.verify_release", return_value=self.build(1)), \
             patch("distribution.check_origin"), patch("distribution.current_channels", return_value=(None, self.empty)), \
             patch("distribution.feed_changes", return_value={}), patch("distribution.report"), \
             patch("distribution.advance") as update:
            d.promote("preview-101-1", True)
            update.assert_not_called()

    def test_changed_publication_rejected_even_with_matching_release_digests(self):
        plan = {**self.build(1)["plan"], "controlSha": "c"*40}
        run = {"event": "workflow_dispatch", "conclusion": "success", "run_number": 1,
               "run_attempt": 1, "path": ".github/workflows/build-preview.yml",
               "head_branch": "main", "head_sha": "c"*40}
        c.save(self.root / "build.json", {"jobs": ["SamuraiAI"]})
        job = {"name": "Share / " + c.sha256(self.root / "build.json"), "conclusion": "success"}
        with patch("distribution.api", side_effect=[run, {"jobs": [job]}]):
            d.check_origin(plan, self.root)
        c.save(self.root / "build.json", {"jobs": ["BardAI"]})
        with patch("distribution.api", side_effect=[run, {"jobs": [job]}]), self.assertRaisesRegex(ValueError, "differs"):
            d.check_origin(plan, self.root)

    def test_first_generation_archives_require_matching_original_metadata(self):
        plan = {**self.build(1)["plan"], "controlSha": "d"*40}
        run = {"event": "workflow_dispatch", "conclusion": "success", "run_number": 1,
               "run_attempt": 1, "path": ".github/workflows/build-preview.yml",
               "head_branch": "main", "head_sha": "d"*40}
        archive = self.root / "original.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("build.json", b"{}")
        artifact = {"id": 42, "name": plan["tag"], "expired": False,
                    "digest": "sha256:" + c.sha256(archive), "size_in_bytes": archive.stat().st_size}
        def download(*_, stdout, **kw):
            stdout.write(archive.read_bytes())
        for metadata in (b"{}", b"changed"):
            (self.root / "build.json").write_bytes(metadata)
            with patch("distribution.api", side_effect=[run, {"jobs": []}, {"artifacts": [artifact]}]), \
                 patch("distribution.subprocess.run", side_effect=download):
                if metadata == b"{}":
                    d.check_origin(plan, self.root)
                else:
                    with self.assertRaisesRegex(ValueError, "differs"):
                        d.check_origin(plan, self.root)


if __name__ == "__main__":
    unittest.main()
