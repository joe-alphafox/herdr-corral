#!/usr/bin/env python3
"""Tests for claude_revive.py: python3 revive/test_claude_revive.py"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import claude_revive as cr  # noqa: E402


class ResumeFlags(unittest.TestCase):
    def check(self, argv, want):
        self.assertEqual(cr.resume_flags(argv), want)

    def test_keeps_switches(self):
        self.check(["claude", "--dangerously-skip-permissions"], ["--dangerously-skip-permissions"])

    def test_alias_duplicate_kept_once(self):
        self.check(["claude", "--dangerously-skip-permissions", "--model", "haiku", "--dangerously-skip-permissions"],
                   ["--dangerously-skip-permissions", "--model", "haiku"])

    def test_drops_session_pickers_and_prompt(self):
        self.check(["claude", "-r", "abc", "--model", "opus", "fix the bug"], ["--model", "opus"])
        self.check(["claude", "--dangerously-skip-permissions", "--resume"], ["--dangerously-skip-permissions"])
        self.check(["claude", "--resume=x", "-c", "hello"], [])
        self.check(["claude", "--session-id", "u", "--fork-session", "-p", "p"], [])

    def test_values(self):
        self.check(["claude", "--settings", '{"a":1}', "-d", "api", "--add-dir", "a", "b", "-c", "prompt"],
                   ["--settings", '{"a":1}', "-d", "api", "--add-dir", "a", "b"])
        # Like Claude's own parser: a list flag takes every word up to the next flag.
        self.check(["claude", "--add-dir", "a", "b"], ["--add-dir", "a", "b"])
        self.check(["claude", "--add-dir", "a", "--add-dir", "b"], ["--add-dir", "a", "--add-dir", "b"])
        self.check(["claude", "--model=opus", "--model=opus"], ["--model=opus"])  # the same word twice: once


class ReviveLine(unittest.TestCase):
    def test_resume_in_place(self):
        labels = {cr.SESSION: "s1", cr.ARGV: '["claude","--model","haiku"]', cr.CWD: "/w"}
        self.assertEqual(cr.revive_line(labels, "/w", True), "command claude --model haiku --resume s1")

    def test_cd_and_no_transcript(self):
        labels = {cr.SESSION: "s1", cr.ARGV: '["claude"]', cr.CWD: "/a b"}
        self.assertEqual(cr.revive_line(labels, "/w", False), "cd '/a b' && command claude")

    def test_bad_argv(self):
        self.assertEqual(cr.revive_line({cr.SESSION: "s1", cr.ARGV: "nope"}, None, True), "command claude --resume s1")


class Fake(cr.Revive):
    """The core and Claude's files in memory."""

    def __init__(self, terms, sessions, transcripts=()):
        super().__init__("hc", "/home")
        self.terms, self.sessions, self.transcripts, self.calls = terms, sessions, set(transcripts), []

    def terminals(self):
        return json.loads(json.dumps(self.terms))

    def session(self, pid):
        return self.sessions.get(pid)

    def has_transcript(self, sid):
        return sid in self.transcripts

    def run(self, *args, input=None):
        self.calls.append(args)
        if args[0] == "label":
            t = next(x for x in self.terms if x["address"] == args[1])
            for kv in args[2:]:
                k, v = kv.split("=", 1)
                if v:
                    t["labels"][k] = v
                else:
                    t["labels"].pop(k, None)

        class R:
            returncode, stdout, stderr = 0, "", ""
        return R()


def term(pid, fg_pid, fg_argv, labels=None):
    return {"address": "t1", "state": "live", "pid": pid, "cwd": "/w",
            "foreground": {"pid": fg_pid, "argv": fg_argv},
            "labels": dict({"herdr.space": "sp1", "where": "S / 1"}, **(labels or {}))}


ZSH = ["/bin/zsh", "-l"]
CLAUDE = ["claude", "--dangerously-skip-permissions"]


class Step(unittest.TestCase):
    def test_records_then_revives_after_loss(self):
        f = Fake([term(100, 200, CLAUDE)], {200: {"sessionId": "s1", "cwd": "/w", "kind": "interactive"}}, {"s1"})
        f.step(0)
        labels = f.terms[0]["labels"]
        self.assertEqual((labels[cr.SESSION], labels[cr.PID]), ("s1", "100"))
        # The core lost it: a new shell, new pid.
        f.terms[0]["pid"] = 300
        f.terms[0]["foreground"] = {"pid": 300, "argv": ZSH}
        self.assertEqual(f.step(5), [])  # first sight: let the shell reach its prompt
        self.assertEqual(f.step(10), ["S / 1"])
        self.assertIn(("send", "t1", "command claude --dangerously-skip-permissions --resume s1"), f.calls)
        self.assertEqual(f.terms[0]["labels"][cr.PID], "300")
        # Left alone while Claude starts: no second send.
        f.step(15)
        f.step(20)
        self.assertEqual(sum(1 for c in f.calls if c[0] == "send"), 1)

    def test_exit_forgets(self):
        f = Fake([term(100, 200, CLAUDE)], {200: {"sessionId": "s1", "cwd": "/w"}}, {"s1"})
        f.step(0)
        f.terms[0]["foreground"] = {"pid": 100, "argv": ZSH}
        f.step(5)
        f.step(10)
        self.assertFalse(any(k.startswith("claude.") for k in f.terms[0]["labels"]))
        self.assertFalse(any(c[0] == "send" for c in f.calls))

    def test_ignores_unshown_and_print_sessions(self):
        hidden = term(100, 200, CLAUDE)
        del hidden["labels"]["herdr.space"]
        f = Fake([hidden], {200: {"sessionId": "s1"}})
        f.step(0)
        self.assertEqual(f.calls, [])
        f = Fake([term(100, 200, ["claude", "-p", "x"])], {200: {"sessionId": "s1", "kind": "print"}})
        f.step(0)
        self.assertEqual(f.calls, [])

    def test_core_down(self):
        f = Fake([], {})
        f.terminals = lambda: None
        self.assertEqual(f.step(0), [])


if __name__ == "__main__":
    unittest.main()
