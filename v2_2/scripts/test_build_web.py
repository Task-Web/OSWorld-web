"""Exercise the real build inventory without a daemon or registry."""
import io
import json
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_web as web


class BuildWebTests(unittest.TestCase):
    def test_inventory_and_source_inputs(self):
        names = list(web.BASES) + list(web.SITES)
        contexts = {web.context(name) for name in names}
        self.assertEqual(web.context("researchdesk-external"), web.context("researchdesk-funding"))
        self.assertEqual(len(names), len(contexts) + 1)
        # Only inspect source directories. Ignore installed dependencies.
        recipes = {p.parent for p in web.ROOT.rglob("Dockerfile")
                   if not set(p.parts) & {"node_modules", ".venv", ".next", ".git"}}
        self.assertEqual(contexts, recipes)
        for name, (deps, recipe) in web.plan(names, "test").items():
            with self.subTest(name=name):
                self.assertNotIn("amazonaws.com", recipe)
                if name in web.SITES:
                    self.assertTrue(deps)
                if name in web.STAGED:
                    self.assertTrue((web.context(name) / "prepare.py").is_file())
                    continue
                # Current recipes use single-line shell-form COPY instructions.
                for line in recipe.splitlines():
                    if line.startswith("COPY ") and "--from=" not in line:
                        for source in shlex.split(line)[1:-1]:
                            if not source.startswith("--"):
                                context = web.context(name)
                                if "*" in source:
                                    self.assertTrue(any(context.glob(source)), source)
                                else:
                                    self.assertTrue((context / source).exists(), source)

    def test_nested_and_shared_bases(self):
        builds = web.plan(["workplace-products", "researchdesk", "ads-manager"], "test")
        self.assertEqual(list(builds), [
            "python-base", "workplace-python-base", "workplace-products",
            "nginx-base", "researchdesk", "ads-manager",
        ])
        self.assertIn("FROM osworld-web-local/python-base:test", builds["workplace-python-base"][1])
        self.assertIn("ARG NGINX_BASE_IMAGE=osworld-web-local/nginx-base:test", builds["ads-manager"][1])

    def test_dated_base_images_and_local_mirrors(self):
        from dated_release import manifest_path
        release = json.loads(manifest_path("20261219").read_text())
        self.assertEqual(web.LOCK["registry"] + "/osworld-web", release["registry"])
        for base in web.LOCK["images"]:
            item = release["images"][base["name"]]
            self.assertEqual(base["digest"], item["digest"])
            self.assertEqual(base["config_id"], item["config_id"])
        builds = web.plan(["overleaf", "libre-wedding-planner-hkd-frontend"], "trial")
        for site, dep in [("overleaf", "overleaf-tex-base"),
                          ("libre-wedding-planner-hkd-frontend", "libre-wedding-planner-frontend")]:
            self.assertEqual(builds[site][0], [dep])
            self.assertIn(f"osworld-web-local/{dep}:trial", builds[site][1])

    def test_no_private_cloud_registry_in_source_recipes(self):
        for name in web.BASES.keys() | web.SITES.keys():
            recipe = (web.context(name) / "Dockerfile").read_text()
            self.assertNotIn(".amazonaws.com", recipe, name)

    def test_unknown_pin_fails(self):
        with self.assertRaises(ValueError):
            web.resolve(f"FROM {web.LOCK['registry']}/osworld-web/python-base@sha256:123", "dev")

    def invoke(self, *args):
        with patch.object(sys, "argv", ["build_web.py", *args]), \
             patch("sys.stdout", new_callable=io.StringIO), \
             patch("sys.stderr", new_callable=io.StringIO), \
             patch.object(web.subprocess, "run") as run:
            web.main()
            return [call.args[0] for call in run.call_args_list]

    def test_local_default_and_dry_run(self):
        commands = self.invoke("ads-manager")
        self.assertEqual(len(commands), 2)
        self.assertTrue(all("--load" in cmd and "--push" not in cmd for cmd in commands))
        self.assertEqual(self.invoke("--all", "--dry-run"), [])
        self.assertEqual(self.invoke("ads-manager", "--push-ghcr", "example",
                                     "--tag", "rc1", "--dry-run"), [])

    def test_push_only_explicit_targets(self):
        with patch.object(web.dated_release, "push") as push:
            self.invoke("ads-manager", "--push-ghcr", "example", "--tag", "20270115")
            push.assert_called_once_with("osworld-web-local/ads-manager:20270115",
                                         "ghcr.io/example/osworld-web/ads-manager:20270115")
        for args in (["--all"], ["ads-manager"], ["../bad", "--tag", "rc1"],
                     ["--all", "--tag", "rc1"], ["--all", "--tag", "20270229"]):
            with self.assertRaises(SystemExit):
                self.invoke("--push-ghcr", "example", *args)

    def test_complete_plan_no_docker_or_git(self):
        with patch("sys.stdout", new_callable=io.StringIO) as out, patch.object(
            sys, "argv", ["build_web.py", "--all", "--dry-run", "--push-ghcr", "xlang-ai",
                          "--tag", "20270115"]
        ), patch.object(web.subprocess, "run") as run:
            web.main()
            run.assert_not_called()
        expected = json.loads(web.dated_release.manifest_path("20261219").read_text())["images"]
        pushes = [line for line in out.getvalue().splitlines() if line.startswith("Push ")]
        self.assertCountEqual(pushes, [f"Push ghcr.io/xlang-ai/osworld-web/{n}:20270115"
                                      for n in expected])
        self.assertIn("Build osworld-web-local/libre-wedding-planner-frontend:", out.getvalue())

    def test_all_local_and_publish(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            web.rental_images, "prepare"
        ) as rental, patch.object(web.pull_upstream, "pull") as upstream, patch.object(
            web.dated_release, "publish"
        ) as publish:
            for name in web.STAGED:
                (Path(folder) / (name + ".tar.gz")).touch()
            args = ["--all", "--tag", "20270115", "--inputs", folder]
            commands = self.invoke(*args)
            rental.assert_called_once_with("20270115", Path(folder))
            self.assertEqual(upstream.call_count, 5)
            self.assertTrue(all(c[:3] == ["docker", "buildx", "build"] or c[0] == sys.executable
                                for c in commands))
            publish.assert_not_called()
            self.invoke(*args, "--push-ghcr", "xlang-ai", "--source-commit", "b" * 40)
            publish.assert_called_once()
            self.assertEqual(len(publish.call_args.args[0]), 69)
            self.assertEqual(publish.call_args.args[-2:], ("20270115", "b" * 40))

    def test_missing_inputs_fail_before_build(self):
        with patch.object(web.rental_images, "prepare") as prepare, self.assertRaises(SystemExit):
            self.invoke("--all")
        prepare.assert_not_called()
