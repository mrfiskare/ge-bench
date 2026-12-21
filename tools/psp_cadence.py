"""Validate one stock PSP image-sampling window before calculating cadence."""
import math
import statistics


def summarize(text, token, mode):
    rows = [line.split("\t") for line in text.splitlines()]
    if len(rows) < 3 or rows[0] != ["pc1", "start", token, mode]:
        raise ValueError("missing or stale PSP cadence recording")
    if rows[-1][:2] != ["pc1", "end"] or len(rows[-1]) != 6:
        raise ValueError("incomplete PSP cadence recording")
    if any(row[:2] != ["pc1", "s"] or len(row) != 6 for row in rows[1:-1]):
        raise ValueError("invalid PSP cadence sample row")
    count, duration, end_vblank, reason = map(int, rows[-1][2:])
    samples = [tuple(map(int, row[2:])) for row in rows[1:-1]]
    if reason or not 9_850_000 <= duration <= 10_150_000 or count != len(samples) or not 1 < count <= 768:
        raise ValueError("invalid hold duration, count or completion status")
    if samples[0][0] != 0 or samples[0][2] != -1:
        raise ValueError("missing first-picture reference")
    observations = []
    costs = []
    for i, (us, vblank, changed, cost) in enumerate(samples):
        next_us, next_vblank = (samples[i + 1][:2] if i + 1 < count else (duration, end_vblank))
        if (not 0 <= vblank <= 0xffffffff or not 0 <= next_vblank <= 0xffffffff
                or (next_vblank - vblank) & 0xffffffff != 1 or not 0 < next_us - us <= 33_000
                or not 0 <= cost < next_us - us or (i and changed not in (0, 1))):
            raise ValueError("missing vblank sample, invalid timestamps or invalid picture flag")
        costs.append(cost)
        if changed == 1:
            observations.append(us)
    intervals = sorted((b - a) / 1000 for a, b in zip(observations, observations[1:]))
    return {"scope": "PSP display-buffer sampled pixel changes while input held",
            "window_ms": duration / 1000, "samples": count, "changes": len(observations),
            "same_sampled_pixels": count - 1 - len(observations),
            "observed_picture_changes_per_s": len(observations) * 1_000_000 / duration,
            "psp_vblank_samples_per_s": count * 1_000_000 / duration,
            "picture_intervals": len(intervals),
            "picture_interval_ms": {key: intervals[math.ceil(q * len(intervals)) - 1] if intervals else None
                                    for key, q in (("p50", .5), ("p95", .95), ("p99", .99))},
            "sample_work_us_mean": statistics.mean(costs), "sample_work_us_max": max(costs)}
