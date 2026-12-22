"""Small, fail-closed runner for verified gameplay sequences."""

import json
from queue import Empty, Queue
import re
from threading import Thread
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
            if set(step) - {"checkpoint", "expect", "not_before_ms", "after_action_ms", "timeout_ms", "judge", "again", "letters", "anyway"} or not step.get("expect"):
                raise PlaybookError("checkpoint requires an expectation")
            delay, timeout = step.get("not_before_ms", 0), step.get("timeout_ms", 30000)
            after = step.get("after_action_ms", 0)
            if (not isinstance(step["expect"], str) or type(delay) is not int or not 0 <= delay <= 120000
                    or type(after) is not int or not 0 <= after <= 120000
                    or type(timeout) is not int or not 1 <= timeout <= 600000
                    or step.get("judge") not in (None, "moved")):
                raise PlaybookError("invalid checkpoint timing or expectation")
            again = step.get("again")
            if again is not None and (not isinstance(again, dict) or set(again) != {"target", "from"}
                                      or again["target"] not in BUTTONS or again["from"] not in labels):
                raise PlaybookError("again needs a button and an earlier checkpoint")
            if step.get("anyway", True) is not True:
                raise PlaybookError("anyway is true, or left out")
            regions = step.get("letters", [[0, 0, 1, 1]])
            if (not isinstance(regions, list) or not 1 <= len(regions) <= 4
                    or any(not isinstance(r, list) or len(r) != 4 or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in r)
                           or not r[2] or not r[3] or r[0] + r[2] > 1 or r[1] + r[3] > 1 for r in regions)):
                raise PlaybookError("letters needs one to four regions [left, top, width, height] in fractions of the screen")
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
            clock=time.monotonic_ns, sleep=time.sleep, *, attach=False, keep_open=False, before_action=lambda _: None):
    """Observe only between windows. Device holds always include their own release."""
    validate(book)
    origin = clock()

    def log(event, **details):
        now = clock()
        record({"event": event, "monotonic_ns": now, "elapsed_ns": now - origin, **details})

    failure = None
    last_action = origin
    try:
        if attach:
            log("operator-attached")
        else:
            log("launch-request")
            device("launch", title, "--no-unlock")
            log("launch-ack")
        for step in book["steps"]:
            if "checkpoint" in step:
                start = max(origin + step.get("not_before_ms", 0) * 1_000_000,
                            last_action + step.get("after_action_ms", 0) * 1_000_000)
                now = clock()
                if now < start:
                    sleep((start - now) / 1e9)
                name = step["checkpoint"]
                deadline = clock() + step.get("timeout_ms", 30000) * 1_000_000
                log("checkpoint-request", name=name, expect=step["expect"], deadline_ns=deadline)
                while True:
                    reply = observe(name)
                    outcome = reply["result"] if isinstance(reply, dict) else reply
                    evidence = {"evidence": reply["evidence"]} if isinstance(reply, dict) else {}
                    now = clock()
                    if now >= deadline:
                        raise PlaybookError(f"checkpoint timed out: {name}", 3)
                    if outcome == "pass":
                        log("checkpoint-pass", name=name, **evidence)
                        break
                    if outcome is not None:
                        log("checkpoint-fail", name=name, **evidence)
                        raise PlaybookError(f"checkpoint rejected: {name}")
                    sleep(min(0.25, (deadline - now) / 1e9))
            else:
                before_action(step)
                log("action-start", **step)
                if step.get("target"):
                    device("timed-input", step["ms"], step["target"], *step.get("axes", []))
                else:
                    sleep(step["ms"] / 1000)
                log("action-end", **step)
                last_action = clock()
        return collect()
    except BaseException as error:
        failure = error
        log("failed", error=str(error))
        raise
    finally:
        errors = []
        # A timed request can have executed even if its acknowledgement was lost.
        commands = [("release", "all")]
        if not attach and not keep_open:
            commands.append(("quit", title))
        for args in commands:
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
        pending = directory / "checkpoint.tmp"
        pending.write_text(json.dumps(event), encoding="utf-8")
        pending.replace(directory / "checkpoint.json")
        say(f'{event["name"]}: {event["expect"]} (reply in {directory / (event["name"] + ".json")})')


def observed(directory, name, *, details=False):
    try:
        reply = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError as error:
        raise PlaybookError(f"malformed checkpoint reply: {name}") from error
    validate_reply(reply, name)
    return reply if details else reply["result"]


def validate_reply(reply, name):
    if (not isinstance(reply, dict) or reply.get("result") not in ("pass", "fail")
            or not isinstance(reply.get("evidence"), str) or not reply["evidence"].strip()):
        raise PlaybookError(f"malformed checkpoint reply: {name}")


class SupervisedObserver:
    """Only prompts between actions. The runner's deadline also bounds an unanswered read."""

    def __init__(self, directory, say, read=input):
        self.directory, self.say, self.read = directory, say, read
        self.replies = Queue()

    def request(self, event):
        if event["event"] != "checkpoint-request":
            return
        name = event["name"]
        self.say(f'{name}: {event["expect"]}\nEnter `pass OBSERVATION` or `fail REASON`:')

        def wait():
            try:
                result, _, evidence = self.read().strip().partition(" ")
            except (EOFError, OSError):
                result, evidence = "fail", "operator input unavailable"
            self.replies.put((name, {"result": result, "evidence": evidence.strip()}))

        Thread(target=wait, daemon=True).start()

    def observe(self, name):
        try:
            requested, reply = self.replies.get_nowait()
        except Empty:
            return None
        if requested != name:
            raise PlaybookError("reply does not match the requested checkpoint")
        validate_reply(reply, name)
        (self.directory / f"{name}.json").write_text(json.dumps(reply), encoding="utf-8")
        return reply
