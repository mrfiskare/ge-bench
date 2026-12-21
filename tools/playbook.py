"""Small, fail-closed runner for verified gameplay sequences."""

import json
import re
import time


class PlaybookError(Exception):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


BUTTONS = set("up down left right cross circle square triangle l r start select".split())
STICKS = {"left-stick", "right-stick"}


def validate(book):
    """Validate the entire plan before launching anything."""
    if not isinstance(book, dict) or set(book) != {"game", "steps"} or not isinstance(book["game"], str):
        raise PlaybookError("expected a game name and steps")
    steps = book["steps"]
    if (not isinstance(steps, list) or not 1 <= len(steps) <= 64
            or not isinstance(steps[0], dict) or "checkpoint" not in steps[0]
            or not isinstance(steps[-1], dict) or "checkpoint" not in steps[-1]):
        raise PlaybookError("playbook must start and end with a checkpoint")
    labels = set()
    for step in steps:
        if not isinstance(step, dict):
            raise PlaybookError("invalid playbook step")
        if "checkpoint" in step:
            if set(step) - {"checkpoint", "expect", "not_before_ms", "timeout_ms"} or not step.get("expect"):
                raise PlaybookError("checkpoint requires an expectation")
            delay, timeout = step.get("not_before_ms", 0), step.get("timeout_ms", 30000)
            if (not isinstance(step["expect"], str) or type(delay) is not int or not 0 <= delay <= 120000
                    or type(timeout) is not int or not 1 <= timeout <= 120000):
                raise PlaybookError("invalid checkpoint timing or expectation")
            label = step["checkpoint"]
        else:
            if set(step) - {"ms", "target", "axes", "window"} or type(step.get("ms")) is not int:
                raise PlaybookError("action requires a duration in milliseconds")
            target, axes = step.get("target"), step.get("axes", [])
            if (target is not None and (not isinstance(target, str) or target not in BUTTONS | STICKS)
                    or not 1 <= step["ms"] <= 10000
                    or not isinstance(axes, list) or len(axes) != (2 if target in STICKS else 0)
                    or any(type(axis) is not int or not 0 <= axis <= 255 for axis in axes)):
                raise PlaybookError("invalid timed action")
            if "window" not in step:
                continue
            label = step["window"]
        if not isinstance(label, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,62}", label) or label in labels:
            raise PlaybookError("checkpoint and window names must be safe and unique")
        labels.add(label)
    return book


def execute(book, title, device, observe, record, collect=lambda: None,
            clock=time.monotonic_ns, sleep=time.sleep):
    """Observe only between windows. Device holds always include their own release."""
    validate(book)
    origin = clock()

    def log(event, **details):
        now = clock()
        record({"event": event, "monotonic_ns": now, "elapsed_ns": now - origin, **details})

    failure = None
    try:
        log("launch-request")
        device("launch", title, "--no-unlock")
        log("launch-ack")
        for step in book["steps"]:
            if "checkpoint" in step:
                start = origin + step.get("not_before_ms", 0) * 1_000_000
                now = clock()
                if now < start:
                    sleep((start - now) / 1e9)
                name = step["checkpoint"]
                deadline = clock() + step.get("timeout_ms", 30000) * 1_000_000
                log("checkpoint-request", name=name, expect=step["expect"], deadline_ns=deadline)
                while True:
                    outcome = observe(name)
                    now = clock()
                    if now >= deadline:
                        raise PlaybookError(f"checkpoint timed out: {name}", 3)
                    if outcome == "pass":
                        log("checkpoint-pass", name=name)
                        break
                    if outcome is not None:
                        raise PlaybookError(f"checkpoint rejected: {name}")
                    sleep(min(0.25, (deadline - now) / 1e9))
            else:
                log("action-start", **step)
                if step.get("target"):
                    device("timed-input", step["ms"], step["target"], *step.get("axes", []))
                else:
                    sleep(step["ms"] / 1000)
                log("action-end", **step)
        return collect()
    except BaseException as error:
        failure = error
        log("failed", error=str(error))
        raise
    finally:
        errors = []
        # A timed request can have executed even if its acknowledgement was lost.
        for args in (("release", "all"), ("quit", title)):
            try:
                device(*args)
                log("cleanup-ack", operation=args[0])
            except Exception as error:
                errors.append(f"{args[0]}: {error}")
                log("cleanup-failed", operation=args[0], error=str(error))
        if errors and failure is None:
            raise PlaybookError("; ".join(errors))


def file_observer(directory, say, event):
    """Unique per-run mailbox; a producer must observe the named phase before replying."""
    if event["event"] == "checkpoint-request":
        (directory / "checkpoint.json").write_text(json.dumps(event), encoding="utf-8")
        say(f'{event["name"]}: {event["expect"]} (reply in {directory / (event["name"] + ".json")})')


def observed(directory, name):
    try:
        reply = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if (not isinstance(reply, dict) or reply.get("result") not in ("pass", "fail")
            or not isinstance(reply.get("evidence"), str) or not reply["evidence"].strip()):
        raise PlaybookError(f"malformed checkpoint reply: {name}")
    return reply["result"]
