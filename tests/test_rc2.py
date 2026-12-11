import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import release_tools
import muse_skill_installer


class ReleaseCheckoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        (self.root / "tools").mkdir(parents=True)
        (self.root / "docs").mkdir()
        files = {
            "VERSION": "1.1.0-rc.3\n",
            "setup.sh": "#!/bin/sh\n",
            "AGENT.md": "# agent\n",
            "tools/studio.py": "# fixture\n",
            "tools/release_tools.py": "# fixture\n",
            "docs/V1.1_RELEASE_SCOPE.md": "# scope\n",
        }
        for name, content in files.items():
            (self.root / name).write_text(content, encoding="utf-8")
        rows = []
        for name in sorted(files):
            rows.append(f"{release_tools.studio.digest(self.root / name)}  {name}\n")
        (self.root / "checksums.sha256").write_text("".join(rows), encoding="utf-8")

    @unittest.skipUnless(shutil.which("git"), "git required")
    def test_git_checkout_ignores_metadata_and_untracked_reports(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)
        (self.root / "MUSE_ACCEPTANCE_REPORT.md").write_text("local report\n")
        cache = self.root / "tools" / "__pycache__"
        cache.mkdir()
        (cache / "temp.pyc").write_bytes(b"generated")
        result = release_tools.verify(self.root)
        self.assertEqual(result["mode"], "git-checkout")
        self.assertTrue(result["untracked_files_excluded"])
        archive = Path(self.temp.name) / "rc2.zip"
        release_tools.build(self.root, archive)
        import zipfile
        with zipfile.ZipFile(archive) as z:
            self.assertNotIn("MUSE_ACCEPTANCE_REPORT.md", z.namelist())
            self.assertNotIn("tools/__pycache__/temp.pyc", z.namelist())
            self.assertIn("docs/V1.1_RELEASE_SCOPE.md", z.namelist())
        (self.root / "extra.txt").write_text("unlisted\n")
        subprocess.run(["git", "-C", str(self.root), "add", "extra.txt"], check=True)
        with self.assertRaisesRegex(ValueError, "tracked files differ"):
            release_tools.verify(self.root)

    @unittest.skipUnless(shutil.which("git"), "git required")
    def test_regenerate_checksums_uses_tracked_files(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)
        manifest = self.root / release_tools.MANIFEST
        old = manifest.read_bytes()
        tracked = self.root / "docs/V1.1_RELEASE_SCOPE.md"
        tracked.write_text("# revised scope\n", encoding="utf-8")
        (self.root / "local-report.md").write_text("untracked\n", encoding="utf-8")

        result = release_tools.regenerate_checksums(self.root)
        refreshed = manifest.read_bytes()
        self.assertNotEqual(refreshed, old)
        self.assertNotIn(b"local-report.md", refreshed)
        self.assertEqual(release_tools.verify(self.root)["files"], result["checksummed_files"] + 1)
        release_tools.regenerate_checksums(self.root)
        self.assertEqual(manifest.read_bytes(), refreshed)

        tracked.unlink()
        with self.assertRaisesRegex(ValueError, "tracked path is not a regular file"):
            release_tools.regenerate_checksums(self.root)
        self.assertEqual(manifest.read_bytes(), refreshed)

    def test_clean_bundle_remains_strict(self):
        (self.root / "MUSE_ACCEPTANCE_REPORT.md").write_text("local report\n")
        with self.assertRaisesRegex(ValueError, "unexpected or missing"):
            release_tools.verify_directory(self.root)


class MediaProbeCliTests(unittest.TestCase):
    SCRIPT = TOOLS / "media_probe.py"

    def run_probe(self, *args):
        return subprocess.run([sys.executable, str(self.SCRIPT), *args], capture_output=True, text=True)

    def test_help_and_argument_errors(self):
        help_result = self.run_probe("--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("usage:", help_result.stdout.lower())
        missing = self.run_probe()
        self.assertEqual(missing.returncode, 2)
        self.assertIn("usage:", missing.stderr.lower())
        extra = self.run_probe("one.wav", "two.wav")
        self.assertEqual(extra.returncode, 2)
        self.assertIn("usage:", extra.stderr.lower())

    def test_missing_file_is_clean_error(self):
        result = self.run_probe("/definitely/not/a/real/media-file.wav")
        self.assertEqual(result.returncode, 2)
        self.assertIn("does not exist", result.stderr)
        self.assertIn("media_probe.py: error:", result.stderr)

    @unittest.skipUnless(shutil.which("ffprobe"), "ffprobe required")
    def test_real_media_probe(self):
        with tempfile.TemporaryDirectory() as temp:
            audio = Path(temp) / "tone.wav"
            with wave.open(str(audio), "wb") as out:
                out.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
                out.writeframes(b"\0\0" * 800)
            result = self.run_probe(str(audio))
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertTrue(any(stream.get("codec_type") == "audio" for stream in payload["streams"]))


class MuseSkillInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        self.workspace = Path(self.temp.name) / "workspace"
        self.workspace.mkdir()
        self.root.mkdir()
        (self.root / "VERSION").write_text("1.1.0-rc.3\n", encoding="utf-8")
        for name in muse_skill_installer.SKILL_NAMES:
            folder = self.root / "skills" / name
            (folder / "modules").mkdir(parents=True)
            description = f"Description for {name}."
            (folder / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: {description}\n---\n"
                f"# {name}\nRead AGENT.md and follow the workflow.\n",
                encoding="utf-8",
            )
            (folder / "modules" / "module.md").write_text(f"# Module for {name}\n", encoding="utf-8")

    def test_install_verify_and_idempotency(self):
        result = muse_skill_installer.install(self.root, self.workspace)
        self.assertFalse(result["idempotent"])
        self.assertEqual(len(result["skills"]), 4)
        verified = muse_skill_installer.verify(self.root, self.workspace)
        self.assertTrue(verified["filesystem_verified"])
        for skill in muse_skill_installer.SKILL_NAMES:
            target = self.workspace / "custom-skills" / skill
            self.assertTrue((target / "skill.yaml").is_file())
            expected_title = {
                "studio-growth": "Studio Growth",
                "studio-creative": "Studio Creative",
                "studio-production": "Studio Production",
                "studio-operations": "Studio Operations",
            }[skill]
            self.assertIn(f'title: "{expected_title}"', (target / "skill.yaml").read_text())
            self.assertIn('category: "Work and knowledge"', (target / "skill.yaml").read_text())
            self.assertTrue((target / "SKILL.md").read_text().startswith(f"# {expected_title}\n"))
            self.assertIn("Studio root:", (target / "SKILL.md").read_text())
            self.assertIn("Studio version: 1.1.0-rc.3", (target / "SKILL.md").read_text())
            self.assertIn("Studio commit: archive", (target / "SKILL.md").read_text())
            self.assertTrue((target / "modules" / "module.md").is_file())
        again = muse_skill_installer.install(self.root, self.workspace)
        self.assertTrue(again["idempotent"])
        self.assertIsNone(again["transaction"])
        transaction = Path(result["transaction"])
        manifest = json.loads(transaction.read_text())
        for record in manifest["records"]:
            record["state"] = "installing"  # simulate a crash after the staged directory was moved
        transaction.write_text(json.dumps(manifest), encoding="utf-8")
        rolled = muse_skill_installer.rollback(transaction, self.workspace)
        self.assertTrue(rolled["rolled_back"])
        for skill in muse_skill_installer.SKILL_NAMES:
            self.assertFalse((self.workspace / "custom-skills" / skill).exists())

    def test_replace_requires_flag_and_rollback_restores_previous(self):
        first = muse_skill_installer.install(self.root, self.workspace)
        skill = muse_skill_installer.SKILL_NAMES[0]
        source = self.root / "skills" / skill / "SKILL.md"
        source.write_text(
            f"---\nname: {skill}\ndescription: Updated description.\n---\n# Updated\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "use --replace"):
            muse_skill_installer.install(self.root, self.workspace)
        replaced = muse_skill_installer.install(self.root, self.workspace, replace=True)
        target = self.workspace / "custom-skills" / skill
        self.assertIn("Updated description", (target / "skill.yaml").read_text())
        transaction = Path(replaced["transaction"])
        manifest = json.loads(transaction.read_text())
        manifest["records"][0]["state"] = "backed_up"  # simulate crash between backup and replacement
        transaction.write_text(json.dumps(manifest), encoding="utf-8")
        shutil.rmtree(target)
        rollback = muse_skill_installer.rollback(replaced["transaction"], self.workspace)
        self.assertTrue(rollback["rolled_back"])
        self.assertIn(f"Description for {skill}", (target / "skill.yaml").read_text())
        self.assertTrue(first["transaction"])

    def test_rollback_first_install_removes_only_unchanged_install(self):
        result = muse_skill_installer.install(self.root, self.workspace)
        target = self.workspace / "custom-skills" / muse_skill_installer.SKILL_NAMES[0]
        target.joinpath("local-note.md").write_text("do not delete silently")
        with self.assertRaisesRegex(ValueError, "refusing rollback"):
            muse_skill_installer.rollback(result["transaction"], self.workspace)

    def test_dry_run_writes_nothing(self):
        result = muse_skill_installer.install(self.root, self.workspace, dry_run=True)
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["writes_performed"])
        self.assertFalse((self.workspace / "custom-skills").exists())

    def test_dry_run_previews_replacement_without_writing(self):
        muse_skill_installer.install(self.root, self.workspace)
        target = self.workspace / "custom-skills" / muse_skill_installer.SKILL_NAMES[0]
        skill_file = target / "SKILL.md"
        skill_file.write_text(skill_file.read_text(encoding="utf-8") + "\nLocal note\n", encoding="utf-8")
        changed = skill_file.read_bytes()
        result = muse_skill_installer.install(self.root, self.workspace, dry_run=True)
        self.assertEqual(result["skills"][0]["action"], "replace_requires_approval")
        self.assertTrue(result["skills"][0]["requires_owner_approval"])
        self.assertFalse(result["writes_performed"])
        self.assertEqual(skill_file.read_bytes(), changed)

    @unittest.skipUnless(shutil.which("git"), "git required")
    def test_source_revision_ignores_untracked_acceptance_report(self):
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.name", "Muse RC3 Test"], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.email", "rc3-test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "fixture"], check=True)
        expected_commit = subprocess.check_output(
            ["git", "-C", str(self.root), "rev-parse", "HEAD"], text=True
        ).strip()
        (self.root / "MUSE_ACCEPTANCE_REPORT.md").write_text("local report\n", encoding="utf-8")
        self.assertEqual(
            muse_skill_installer._source_revision(self.root),
            ("1.1.0-rc.3", expected_commit),
        )


if __name__ == "__main__":
    unittest.main()
