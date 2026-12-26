import json
import sys
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent import MAX_STEPS, TOOLS, Agent, AgentStopped
from tracker import Tracker, TrackerError

TODAY = date(2026, 12, 26)


def new_tracker():
    return Tracker(":memory:", today=lambda: TODAY)


def call(name, id="t1", **data):
    return NS(type="tool_use", id=id, name=name, input=data)


def reply(*blocks, stop="tool_use"):
    return NS(stop_reason=stop, content=list(blocks))


def final(text):
    return reply(NS(type="text", text=text), stop="end_turn")


class FakeClaude:
    """Plays back prepared replies, so the tests need no internet or key."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        return self.replies.pop(0)


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.tracker = new_tracker()
        self.addCleanup(self.tracker.close)

    def test_add_and_list(self):
        self.tracker.add("Acme", "Engineer", "2026-12-20")
        saved = self.tracker.list()[0]
        self.assertEqual((saved["status"], saved["days_since_update"]), ("applied", 6))

    def test_same_job_is_refused_whatever_the_capitals(self):
        self.tracker.add("Acme", "Engineer")
        with self.assertRaises(TrackerError):
            self.tracker.add("ACME", "engineer")

    def test_bad_and_future_dates_are_refused(self):
        for bad in ("26/12/2026", "2027-01-01"):
            with self.assertRaises(TrackerError):
                self.tracker.add("Acme", "Engineer", bad)

    def test_status_needs_a_role_when_unclear(self):
        self.tracker.add("Acme", "Engineer")
        self.tracker.add("Acme", "Analyst")
        with self.assertRaisesRegex(TrackerError, "more than one"):
            self.tracker.set_status("Acme", "offer")
        self.assertEqual(self.tracker.set_status("acme", "offer", "analyst")["status"], "offer")

    def test_follow_ups_skip_new_and_answered(self):
        self.tracker.add("Old", "Engineer", "2026-12-10")
        self.tracker.add("New", "Engineer", "2026-12-25")
        self.tracker.add("Answered", "Engineer", "2026-12-01")
        self.tracker.set_status("Answered", "rejected")
        self.assertEqual([a["company"] for a in self.tracker.follow_ups(7)], ["Old"])


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tracker = new_tracker()
        self.addCleanup(self.tracker.close)
        self.tracker.add("Acme", "Engineer", "2026-12-01")

    def agent(self, *replies, yes=True):
        self.asked = []
        self.claude = FakeClaude(*replies)

        def approve(name, data):
            self.asked.append(name)
            return yes

        return Agent(self.tracker, approve, self.claude)

    def last_results(self):
        return self.claude.requests[-1]["messages"][-1]["content"]

    def test_reading_needs_no_approval(self):
        agent = self.agent(reply(call("find_follow_ups", days=7)), final("Acme."))
        self.assertEqual(agent.ask("Who should I chase?"), "Acme.")
        self.assertEqual(self.asked, [])
        self.assertEqual(json.loads(self.last_results()[0]["content"])[0]["company"], "Acme")

    def test_change_happens_after_yes(self):
        update = call("update_status", company="Acme", status="interview", role=None)
        self.agent(reply(update), final("Done.")).ask("Acme wants to interview me")
        self.assertEqual(self.asked, ["update_status"])
        self.assertEqual(self.tracker.list()[0]["status"], "interview")

    def test_nothing_changes_after_no(self):
        update = call("update_status", company="Acme", status="rejected", role=None)
        self.agent(reply(update), final("OK."), yes=False).ask("Acme said no")
        self.assertEqual(self.tracker.list()[0]["status"], "applied")
        self.assertTrue(self.last_results()[0]["is_error"])

    def test_errors_go_back_to_claude(self):
        update = call("update_status", company="Nobody", status="offer", role=None)
        self.agent(reply(update), final("Not found.")).ask("Nobody made an offer")
        self.assertIn("No application found", self.last_results()[0]["content"])

    def test_results_for_two_calls_go_back_together(self):
        two = reply(call("list_applications", "a", status=None), call("find_follow_ups", "b", days=7))
        self.agent(two, final("Here.")).ask("Show me everything")
        self.assertEqual([r["tool_use_id"] for r in self.last_results()], ["a", "b"])

    def test_cut_short_reply_runs_no_tools(self):
        cut = reply(call("add_application", company="X", role="Y", applied_on=None), stop="max_tokens")
        agent = self.agent(cut)
        with self.assertRaises(AgentStopped):
            agent.ask("Add X")
        self.assertEqual((len(self.tracker.list()), agent.messages), (1, []))

    def test_endless_loop_is_stopped(self):
        again = [reply(call("list_applications", status=None)) for _ in range(MAX_STEPS)]
        with self.assertRaises(AgentStopped):
            self.agent(*again).ask("Loop")

    def test_it_remembers_earlier_messages(self):
        agent = self.agent(final("One."), final("Two."))
        agent.ask("First")
        agent.ask("Second")
        self.assertEqual(len(self.claude.requests[1]["messages"]), 3)

    def test_every_tool_works(self):
        inputs = {
            "list_applications": {"status": "applied"},
            "find_follow_ups": {"days": 7},
            "add_application": {"company": "B", "role": "C", "applied_on": None},
            "update_status": {"company": "Acme", "status": "offer", "role": "Engineer"},
        }
        self.assertEqual(set(inputs), {t["name"] for t in TOOLS})
        for t in TOOLS:
            self.assertEqual(set(inputs[t["name"]]), set(t["input_schema"]["required"]))
            self.assertFalse(self.agent()._run(call(t["name"], **inputs[t["name"]]))["is_error"])


if __name__ == "__main__":
    unittest.main()
