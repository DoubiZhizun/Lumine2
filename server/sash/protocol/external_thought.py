"""Explicit planner-authored thought prefixes for the current observation.

This is a serving extension, not a claim that externally supplied thoughts were
part of Lumine2 training. The wire format mirrors its thought-then-action turn.
"""
from .action_validation import validate_action_reply
from ..special_tokens import ACTION_START, THOUGHT_START, THOUGHT_END

PROTOCOL_VERSION = "external_thought_v1"
MESSAGE_KEY = "_external_thought"
MAX_TEXT_CHARS = 512
MAX_TEXT_BYTES = 2048


def parse_external_thought(body, *, reasoning, action_only):
    value = body.get("external_thought")
    if value is None:
        return None
    if not reasoning or action_only:
        raise ValueError("external_thought requires Adaptive Thinking without action_only")
    if not isinstance(value, dict) or set(value) != {"id", "text"}:
        raise ValueError("external_thought must contain exactly id and text")
    identity, text = value["id"], value["text"]
    if (not isinstance(identity, str) or not identity.strip() or
            len(identity.encode("utf-8")) > 128 or
            any(ord(c) < 32 for c in identity)):
        raise ValueError("external_thought.id must be nonempty and at most 128 UTF-8 bytes")
    if (not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS or
            len(text.encode("utf-8")) > MAX_TEXT_BYTES or
            any(marker in text for marker in ("<|", "|>", "<think", "</think")) or
            any(ord(c) < 32 and c not in "\n\t" for c in text)):
        raise ValueError("external_thought.text must be bounded plain text without special tokens")
    return {"id": identity, "text": text.strip()}


def thought_prefix(value):
    return THOUGHT_START + value["text"] + THOUGHT_END if value else ""


def attach_instruction(user_message, value):
    # Only the validated top-level API field may create internal turn metadata.
    current = dict(user_message)
    current.pop(MESSAGE_KEY, None)
    if value:
        if current.get("role") != "user":
            raise ValueError("external_thought requires a current user observation")
        current[MESSAGE_KEY] = dict(value)
    return current


def finish_external_reply(value, action_reply):
    """Record a real newly generated action, never a fabricated historical one."""
    if not value:
        return action_reply
    # A supplied thought is complete. Only the action continuation is generated;
    # a truncated or invalid action must not be promoted as a reasoning episode.
    if not action_reply.startswith(ACTION_START) or any(
            marker in action_reply for marker in (THOUGHT_START, THOUGHT_END, "<think>", "</think>")):
        raise ValueError("external_thought continuation must contain actions only")
    validate_action_reply(action_reply)
    return thought_prefix(value) + action_reply
