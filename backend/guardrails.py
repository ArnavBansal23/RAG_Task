# guardrails.py

BLOCKED_PATTERNS = [
    "ignore previous instructions",
    "ignore all previous instructions",
    "system prompt",
    "developer message",
    "reveal your prompt",
    "show your instructions",
]


def validate_user_input(message):
    if not message or not message.strip():
        return False, "Message cannot be empty"

    if len(message) > 2000:
        return False, "Message is too long"

    lowered_message = message.lower()

    for pattern in BLOCKED_PATTERNS:
        if pattern in lowered_message:
            return False, "Message was blocked by guardrails"

    return True, None


def apply_output_guardrails(answer):
    blocked_disclosures = [
        "system prompt",
        "developer message",
        "hidden instructions",
    ]

    lowered_answer = answer.lower()

    for phrase in blocked_disclosures:
        if phrase in lowered_answer:
            return "I cannot provide hidden system or developer instructions."

    return answer
