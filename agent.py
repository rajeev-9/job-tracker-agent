"""The agent: Claude picks a tool, we run it, and Claude sees the result.

This repeats until Claude can answer. Tools that change data need a yes first.
"""

import json
import os

import anthropic

from tracker import STATUSES, Tracker, TrackerError

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-6")
MAX_STEPS = 10  # stops a confused agent from looping, and costing money, forever

RULES = (
    "You help one person keep track of their job applications. "
    "Use the tools for every fact about the applications; never guess. "
    "If a tool returns an error or the user says no to a change, explain it "
    "plainly and do not try the same change again. Keep answers short."
)


def tool(name: str, description: str, **fields) -> dict:
    """Describe a tool to Claude. `strict` makes Claude follow the field types."""
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        },
    }


TEXT = {"type": "string"}
OPTIONAL_TEXT = {"type": ["string", "null"]}
STATUS = {"type": "string", "enum": list(STATUSES)}

TOOLS = [
    tool(
        "list_applications",
        "List saved applications, oldest first. Use null to get every status.",
        status={"anyOf": [STATUS, {"type": "null"}]},
    ),
    tool(
        "find_follow_ups",
        "List applications still waiting for a reply after a number of days. Use 7 if unsure.",
        days={"type": "integer"},
    ),
    tool(
        "add_application",
        "Save a new application. applied_on is YYYY-MM-DD, or null for today.",
        company=TEXT, role=TEXT, applied_on=OPTIONAL_TEXT,
    ),
    tool(
        "update_status",
        "Change the status of one application. role is only needed when a company "
        "has more than one application; otherwise use null.",
        company=TEXT, status=STATUS, role=OPTIONAL_TEXT,
    ),
]
CHANGES_DATA = {"add_application", "update_status"}


class AgentStopped(Exception):
    """The agent could not finish this request."""


class Agent:
    def __init__(self, tracker: Tracker, approve, client=None):
        """`approve` is a function that gets a tool name and its input, and
        returns True only if the person said yes."""
        self.tracker = tracker
        self.approve = approve
        self.client = client or anthropic.Anthropic()
        self.messages = []

    def ask(self, text: str) -> str:
        start = len(self.messages)
        self.messages.append({"role": "user", "content": text})
        try:
            return self._loop()
        except BaseException:
            del self.messages[start:]  # forget the unfinished request
            raise

    def _loop(self) -> str:
        for _ in range(MAX_STEPS):
            response = self.client.beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                system=f"{RULES} Today is {self.tracker.today().isoformat()}.",
                tools=TOOLS,
                messages=self.messages,
                output_config={"effort": "low"},  # choosing between four tools is easy
                # If a safety check declines the request, let another Claude model try.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            if response.stop_reason not in ("tool_use", "end_turn"):
                # The reply may be cut short, so do not run any tool from it.
                raise AgentStopped(f"Claude stopped early ({response.stop_reason}).")
            self.messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "end_turn":
                return "".join(b.text for b in response.content if b.type == "text").strip()
            results = [self._run(b) for b in response.content if b.type == "tool_use"]
            self.messages.append({"role": "user", "content": results})
        raise AgentStopped(f"No answer after {MAX_STEPS} steps.")

    def _run(self, call) -> dict:
        """Run one tool and wrap the result, or the problem, for Claude."""
        error = True
        if call.name in CHANGES_DATA and not self.approve(call.name, call.input):
            content = "The user said no. Nothing was changed."
        else:
            try:
                content = json.dumps(self._use_tool(call.name, call.input))
                error = False
            except TrackerError as problem:
                content = str(problem)
        return {
            "type": "tool_result",
            "tool_use_id": call.id,
            "content": content,
            "is_error": error,
        }

    def _use_tool(self, name: str, data: dict):
        if name == "list_applications":
            return self.tracker.list(data["status"])
        if name == "find_follow_ups":
            return self.tracker.follow_ups(data["days"])
        if name == "add_application":
            return self.tracker.add(data["company"], data["role"], data["applied_on"])
        if name == "update_status":
            return self.tracker.set_status(data["company"], data["status"], data["role"])
        raise TrackerError(f"There is no tool called {name}.")
