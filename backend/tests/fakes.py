"""A scripted stand-in for the LLM, so agent tests run offline and repeatably."""

import json

from app.llm import ChatResult, LLMUnavailable, ToolCall


def intake_reply(reply: str = "Thank you. Please check the details card.", language: str = "en", **draft) -> str:
    base = {"description_en": "Water pipeline is leaking in the lane.", "category_id": "C003", "taluka": "Loha",
            "locality": "Loha Town", "urgency": "high", "sentiment": "frustrated", "confidence": 0.95,
            "reasoning": "Leaking pipeline matches Water Supply / Pipeline leakage."}
    base.update(draft)
    return json.dumps({"language": language, "reply": reply, "draft": base}, ensure_ascii=False)


def tool_turn(*calls: tuple[str, dict]) -> ChatResult:
    return ChatResult(content="", tool_calls=[ToolCall(id=f"t{i}", name=n, arguments=a) for i, (n, a) in enumerate(calls)],
                      model="fake:test")


ROUTINE_ACTIONS = [
    tool_turn(
        ("assign_department", {"reasoning": "Pipeline leaks belong to Water Supply."}),
        ("create_work_order", {"kind": "WORK_ORDER", "instructions": "Repair leaking pipeline in Loha Town lane."}),
        ("notify_citizen", {"message": "Your grievance is with the Water Supply Department; expected in 3 days."}),
    ),
    ChatResult(content="Assigned, work order created, citizen notified.", model="fake:test"),
]


class FakeLLM:
    """`intake` answers calls without tools; `action` answers calls with tools.

    Items are reply strings, ChatResult objects, or exceptions to raise.
    """

    def __init__(self, intake=None, action=None):
        self.intake = list(intake or [])
        self.action = list(action or [])
        self.calls: list[dict] = []

    def describe(self):
        return ["fake:test"]

    def chat(self, messages, *, tools=None, json_mode=False, temperature=0.0, max_tokens=1200):
        self.calls.append({"messages": messages, "tools": tools, "json_mode": json_mode})
        queue = self.action if tools else self.intake
        if not queue:
            if tools:
                return ChatResult(content="Done.", model="fake:test", attempts=["fake: ok"])
            raise LLMUnavailable("fake intake queue empty")
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, ChatResult):
            item.attempts = item.attempts or ["fake: ok"]
            return item
        return ChatResult(content=item, model="fake:test", attempts=["fake: ok"])
