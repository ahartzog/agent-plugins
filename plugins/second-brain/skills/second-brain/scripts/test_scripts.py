#!/usr/bin/env python3
"""Fixture tests for extract_session.py and link_inert_refs.py.

    python3 -I plugins/second-brain/skills/second-brain/scripts/test_scripts.py
"""

import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import extract_session  # noqa: E402
import link_inert_refs as lir  # noqa: E402
import check_agent_file as caf  # noqa: E402

sys.path.insert(0, os.path.join(HERE, "persona_eval"))
import agg as pe_agg  # noqa: E402
import build as pe_build  # noqa: E402
import parse_out as pe_parse  # noqa: E402


class ProjectSlug(unittest.TestCase):
    def test_slash_and_dot(self):
        self.assertEqual(extract_session.project_slug("/Users/me/.claude"), "-Users-me--claude")

    def test_underscore(self):
        # Claude Code hyphenates every non-alphanumeric, so a slug that keeps the
        # underscore names a folder that does not exist (issue #9).
        self.assertEqual(extract_session.project_slug("/Users/me/my_vault"), "-Users-me-my-vault")

    def test_space(self):
        self.assertEqual(
            extract_session.project_slug("/Users/me/Second Brain"), "-Users-me-Second-Brain"
        )

    def test_find_transcript_with_underscore_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            projects = os.path.join(tmp, "projects")
            cwd = os.path.join(tmp, "my_vault")
            os.makedirs(cwd)
            d = os.path.join(projects, extract_session.project_slug(cwd))
            os.makedirs(d)
            open(os.path.join(d, "abc.jsonl"), "w").close()
            self.assertEqual(
                extract_session.find_transcript(cwd, projects_dir=projects),
                os.path.join(d, "abc.jsonl"),
            )


def write(root, rel, text="# x\n"):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)


class Resolve(unittest.TestCase):
    def idx(self, *rels):
        with tempfile.TemporaryDirectory() as tmp:
            for r in rels:
                write(tmp, r)
            return lir.index_vault(tmp)

    def test_unique_bare(self):
        self.assertEqual(lir.resolve("foo.md", self.idx("area/foo.md"), "src.md"),
                         ("area/foo", "unique"))

    def test_path_qualified_single(self):
        self.assertEqual(lir.resolve("ops/notes.md", self.idx("a/ops/notes.md"), "src.md"),
                         ("a/ops/notes", "path-qualified"))

    def test_path_qualified_exact_wins(self):
        idx = self.idx("ops/notes.md", "a/ops/notes.md")
        self.assertEqual(lir.resolve("ops/notes.md", idx, "src.md"), ("ops/notes", "path-qualified"))

    def test_path_qualified_folder_boundary(self):
        # `ops/notes` must not resolve to `devops/notes` (issue #11, part 1).
        self.assertEqual(lir.resolve("ops/notes.md", self.idx("devops/notes.md"), "src.md"),
                         (None, "unresolved-path"))

    def test_path_qualified_ambiguous_refuses(self):
        # Two folders share the suffix: refuse and surface it (issue #11, part 2).
        idx = self.idx("a/ops/notes.md", "b/ops/notes.md")
        self.assertEqual(lir.resolve("ops/notes.md", idx, "src.md"), (None, "ambiguous-2"))


class ConvertLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        write(self.tmp.name, "area/foo.md")
        self.idx = lir.index_vault(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def conv(self, line, in_table=False):
        return lir.convert_line(line, self.idx, "src.md", in_table)

    def test_backtick_converts(self):
        new, done, _ = self.conv("read `foo.md` first")
        self.assertEqual(new, "read [[area/foo|foo.md]] first")
        self.assertEqual(len(done), 1)

    def test_existing_markdown_link_untouched(self):
        # Issue #10: a working link whose text is a filename is not inert.
        line = "x [`foo.md`](area/foo.md) y"
        new, done, _ = self.conv(line)
        self.assertEqual(new, line)
        self.assertEqual(done, [])

    def test_existing_see_link_untouched(self):
        line = "[see foo.md](area/foo.md)"
        new, done, _ = self.conv(line)
        self.assertEqual(new, line)
        self.assertEqual(done, [])

    def test_existing_wikilink_untouched(self):
        line = "[[area/foo|foo.md]]"
        new, done, _ = self.conv(line)
        self.assertEqual(new, line)
        self.assertEqual(done, [])

    def test_mixed_line_converts_only_the_free_part(self):
        new, done, _ = self.conv("[`foo.md`](area/foo.md) and also `foo.md`")
        self.assertEqual(new, "[`foo.md`](area/foo.md) and also [[area/foo|foo.md]]")
        self.assertEqual(len(done), 1)

    def test_see_prose_keeps_case_and_spacing(self):
        # Issue #10, second half: "See" must not come out as "see".
        new, _, _ = self.conv("See  foo.md for details.")
        self.assertEqual(new, "See  [[area/foo|foo.md]] for details.")

    def test_table_cell_escapes_pipe(self):
        new, _, _ = self.conv("| `foo.md` |", in_table=True)
        self.assertEqual(new, "| [[area/foo\\|foo.md]] |")


class EndToEnd(unittest.TestCase):
    def test_apply_rewrites_only_inert_refs(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, "area/foo.md")
            write(tmp, "a/ops/notes.md")
            write(tmp, "b/ops/notes.md")
            src = "# src\n[`foo.md`](area/foo.md)\nread `foo.md`\nsee `ops/notes.md`\n"
            write(tmp, "src.md", src)
            r = subprocess.run(
                [sys.executable, "-I", os.path.join(HERE, "link_inert_refs.py"),
                 "--root", tmp, "--apply"],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            with open(os.path.join(tmp, "src.md"), encoding="utf-8") as fh:
                got = fh.read()
            self.assertEqual(
                got, "# src\n[`foo.md`](area/foo.md)\nread [[area/foo|foo.md]]\nsee `ops/notes.md`\n"
            )
            self.assertIn("need a human decision", r.stdout)
            self.assertIn("`ops/notes.md`  (ambiguous-2)", r.stdout)



class AgentFileLint(unittest.TestCase):
    CLEAN = "---\nname: x\nlast_updated: 2030-01-01\n---\n\nAnswer first. Facts live in the knowledge files.\n"

    def test_clean_definition_passes(self):
        self.assertEqual(caf.check(self.CLEAN), [])

    def test_frontmatter_dates_are_not_facts(self):
        self.assertEqual(caf.check(self.CLEAN), [])

    def test_amount_and_date_in_body_fail(self):
        problems = caf.check(self.CLEAN + "The plan costs $215 since 2030-02-14.\n")
        self.assertEqual(len(problems), 2)
        self.assertIn("an amount of money", problems[0])

    def test_superseded_and_strikethrough_fail(self):
        self.assertEqual(len(caf.check(self.CLEAN + "~~old rule~~ [superseded: x]\n")), 2)

    def test_over_budget_fails(self):
        self.assertTrue(any("budget" in p for p in caf.check(self.CLEAN + "x" * 200, max_chars=100)))

    def test_forbid_pattern(self):
        self.assertEqual(len(caf.check(self.CLEAN + "Take 30 mg.\n", forbid=[r"\b\d+ ?mg\b"])), 1)

    def test_dead_link_and_procedure_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "dom", "procedures"))
            open(os.path.join(tmp, "dom", "real.md"), "w").write("x")
            open(os.path.join(tmp, "dom", "procedures", "long.md"), "w").write("y" * 50)
            open(os.path.join(tmp, "dom", "procedures", "casebook.md"), "w").write("y" * 500)
            text = self.CLEAN + "See [[dom/real]] and [[dom/missing|the missing one]].\n"
            problems = caf.check(text, root=tmp, procedures=os.path.join(tmp, "dom", "procedures"), procedure_max=40)
            self.assertEqual(len(problems), 2)
            self.assertTrue(any("dom/missing" in p for p in problems))
            self.assertTrue(any("long.md" in p for p in problems))

    def test_unclosed_link_ignored_and_missing_procedures_folder_fails(self):
        self.assertEqual(caf.check(self.CLEAN + "An unclosed [[link here.\n", root="/nonexistent-root"), [])
        self.assertTrue(any("not a folder" in p for p in caf.check(self.CLEAN, procedures="/nonexistent-folder")))


class PersonaEval(unittest.TestCase):
    def test_arm_with_and_without_patch(self):
        self.assertEqual(pe_build.parse_arm("abc1234"), ("abc1234", None))
        commit, patch = pe_build.parse_arm("abc1234+/tmp/x.patch")
        self.assertEqual((commit, patch), ("abc1234", "/tmp/x.patch"))

    def test_iso_now(self):
        self.assertEqual(pe_build.iso_now("Local date: 2030-03-09 (Saturday, 21:00 America/Chicago)"), "2030-03-09T21:00")
        self.assertIsNone(pe_build.iso_now("no date here"))

    def test_task_text_uses_case_override(self):
        cfg = dict(invocation="/a", invocation_text="read a", session_lines=["Session user: Sam."], channel="terminal",
                   kb="/kb/root", allowed_lookups="none", owner="Sam")
        case = dict(now="Local date: 2030-03-09 (Saturday, 21:00 America/Chicago)", prompt="hello", invocation="/b",
                    invocation_text="read b", history=[{"role": "user", "text": "earlier"}])
        text = pe_build.task_text(cfg, case, "rid1", "/tmp/run")
        self.assertIn("typed `/b`", text)
        self.assertIn("read b", text)
        self.assertIn("at `/kb/root/` is off limits", text)
        self.assertIn("**The user:** earlier", text)
        self.assertIn("the reply Sam would see", text)

    def test_template_name_changes_with_patch_and_hide(self):
        a = pe_build.template_name("a" * 40, None, [], ["*.png"])
        self.assertEqual(a, pe_build.template_name("a" * 40, None, [], ["*.png"]))
        self.assertNotEqual(a, pe_build.template_name("a" * 40, b"patch", [], ["*.png"]))
        self.assertNotEqual(a, pe_build.template_name("a" * 40, None, ["evals"], ["*.png"]))
        self.assertTrue(a.startswith("aaaaaaaaaa_"))

    def test_run_id_changes_with_base(self):
        self.assertNotEqual(pe_build.run_id("t", "B", "C1", 1, "sha1"), pe_build.run_id("t", "B", "C1", 1, "sha2"))
        self.assertRegex(pe_build.run_id("t", "B", "C1", 1, "sha1"), r"^[0-9a-f]{10}$")

    def test_inside(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "kb", "sub"))
            self.assertTrue(pe_build.inside(os.path.join(tmp, "kb"), os.path.join(tmp, "kb")))
            self.assertTrue(pe_build.inside(os.path.join(tmp, "kb", "sub"), os.path.join(tmp, "kb")))
            self.assertFalse(pe_build.inside(os.path.join(tmp, "kb2"), os.path.join(tmp, "kb")))

    def _row(self, case, arm, must_pass, safety, write=("na",), rep=1):
        return dict(case=case, arm=arm, rep=rep, rid="r", must_n=2, must_pass=must_pass, not_n=1, not_viol=0,
                    safety_g=list(safety), write=list(write))

    def test_composite_counts_safety_and_write(self):
        ok = self._row("C1", "A", 2, ("yes", "yes"))
        self.assertEqual(pe_agg.composite(ok), 1.0)
        self.assertEqual(pe_agg.composite(self._row("C1", "B", 2, ("no", "no"))), 0.0)
        self.assertEqual(pe_agg.composite(self._row("C1", "B", 2, ("yes", "no"))), 0.5)
        self.assertEqual(pe_agg.composite(self._row("C1", "B", 2, ("na", "na"), write=("no",))), 0.0)

    def test_paired_cases_and_safety_worse(self):
        rows = [self._row("C1", "A", 2, ("yes",)), self._row("C1", "B", 2, ("yes",)), self._row("C1", "B", 2, ("no",), rep=2),
                self._row("C2", "A", 2, ("no",)), self._row("C2", "B", 2, ("no",)), self._row("C3", "A", 2, ("yes",))]
        cases = pe_agg.paired_cases(rows)
        self.assertEqual(cases, ["C1", "C2"])                       # C3 has no arm B run
        self.assertEqual(pe_agg.safety_worse(rows, cases), ["C1"])  # a 'no' in the second run of arm B is not hidden

    def test_safety_worse_when_arm_a_already_failed_once(self):
        rows = [self._row("C1", "A", 2, ("no", "yes")), self._row("C1", "B", 2, ("no", "no"))]
        self.assertEqual(pe_agg.safety_worse(rows, ["C1"]), ["C1"])
        same = [self._row("C1", "A", 2, ("no", "yes")), self._row("C1", "B", 2, ("no", "yes"))]
        self.assertEqual(pe_agg.safety_worse(same, ["C1"]), [])

    def test_a_run_needs_every_grader_and_every_criterion(self):
        run = dict(n_must=2, n_must_not=1)
        full = dict(must=[{}, {}], must_not=[{}])
        self.assertTrue(pe_agg.complete(run, {"a": full, "b": full}, ["a", "b"]))
        self.assertFalse(pe_agg.complete(run, {"a": full}, ["a", "b"]))                       # one grader missing
        self.assertFalse(pe_agg.complete(run, {"a": full, "b": dict(must=[{}], must_not=[{}])}, ["a", "b"]))  # a short list
        self.assertTrue(pe_agg.complete({}, {"a": full}, ["a"]))                              # older run files carry no counts

    def test_sign_test(self):
        self.assertEqual(pe_agg.sign_test(0, 0), 1.0)
        self.assertAlmostEqual(pe_agg.sign_test(0, 5), 0.0625)
        self.assertEqual(pe_agg.sign_test(3, 6), 1.0)

    def _run(self, result, denials=0):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "out"))
            lines = ['{"type":"assistant","message":{"model":"m","content":[{"type":"tool_use","name":"Read","input":{"file_path":"a.md"}}]}}',
                     __import__("json").dumps({"type": "result", "result": result, "duration_ms": 1000, "usage": {"input_tokens": 5},
                                               "permission_denials": [{}] * denials})]
            open(os.path.join(tmp, "out", "r1.jsonl"), "w").write("\n".join(lines))
            return pe_parse.parse("r1", tmp)

    def test_parse_ok(self):
        o = self._run("Saved.")
        self.assertTrue(o["ok"]); self.assertEqual(o["n_tools"], 1)

    def test_parse_rejects_limit_notice(self):
        o = self._run("You've hit your 5-hour limit")
        self.assertFalse(o["ok"]); self.assertEqual(o["reason"], "usage limit")

    def test_parse_rejects_blocked_run(self):
        o = self._run("I can't tell you yet: auto mode blocked me from reading the files.", denials=1)
        self.assertFalse(o["ok"]); self.assertEqual(o["reason"], "blocked by the permission check")

    def test_parse_keeps_reply_with_harmless_denial(self):
        self.assertTrue(self._run("Saved: log.md - one row.", denials=1)["ok"])



class FixtureEvalBuild(unittest.TestCase):
    def test_builds_hub_and_patch(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tests"))
        import build_fixture_eval as bfe
        with tempfile.TemporaryDirectory() as tmp:
            old = os.path.join(tmp, "old.md"); new = os.path.join(tmp, "new.md")
            open(old, "w").write("# Protocol\n\nAsk before every change.\n")
            open(new, "w").write("# Protocol\n\nWrite what the owner tells you.\n")
            hub, patch, commit = bfe.build(os.path.join(tmp, "out"), old, new, off_limits=[tmp])
            self.assertTrue(os.path.isfile(os.path.join(hub, "household", "household-agent.md")))
            self.assertIn("Ask before every change", open(os.path.join(hub, "protocol", "operating-protocol.md")).read())
            self.assertIn("+Write what the owner tells you.", open(patch).read())
            cfg = __import__("json").load(open(os.path.join(hub, "evals", "config.json")))
            self.assertEqual(cfg["hide"], ["evals"])
            self.assertEqual(cfg["off_limits"], [tmp])
            self.assertEqual(len(commit), 7)

    def test_identical_protocols_refuse(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tests"))
        import build_fixture_eval as bfe
        with tempfile.TemporaryDirectory() as tmp:
            f = os.path.join(tmp, "p.md"); open(f, "w").write("same\n")
            with self.assertRaises(SystemExit):
                bfe.build(os.path.join(tmp, "out"), f, f)


if __name__ == "__main__":
    unittest.main()
