"""A bounded sequence is one model decision. Bench still runs its normal primitives."""
import math

MAX_KEYPOSES = 3


class SequenceRejected(ValueError):
    """Keep the normal error/replay contract and expose progress to the runner."""

    def __init__(self, keypose, skill, completed, cause):
        self.sequence = {"completed_keyposes": keypose - 1, "completed_actions": completed,
                         "failed_keypose": keypose, "failed_skill": skill}
        super().__init__(f"Keypose {keypose} ({skill}) stopped after {completed} completed "
                         f"actions. Earlier actions remain in effect. {cause}")


def _number(value):
    # JSON booleans must not become joint or coordinate values.
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _plan(book, req):
    """Validate every field before the first motion. IK remains state-dependent."""
    if book.condition not in ("AP", "F") or not isinstance(req, dict) or req.get("skill") != "execute_sequence":
        raise ValueError("Unknown or unavailable skill")
    allowed = {"skill", "keyposes"}
    if book.condition == "F":
        allowed.add("observe_after")
    if not set(req) <= allowed:
        raise ValueError("Unexpected sequence parameter")
    channels = req.get("observe_after", [])
    if not isinstance(channels, list) or any(
            not isinstance(name, str) or name not in book.observations for name in channels):
        raise ValueError("observe_after must list available sensing skills")
    poses = req.get("keyposes")
    if not isinstance(poses, list) or not 1 <= len(poses) <= MAX_KEYPOSES:
        raise ValueError(f"Expected 1 to {MAX_KEYPOSES} keyposes")

    actions = []
    for index, raw in enumerate(poses, 1):
        if not isinstance(raw, dict) or not set(raw) <= {"xyz_m", "tilt_deg", "roll_deg", "gap_mm"}:
            raise ValueError(f"Invalid fields at keypose {index}")
        # The strict response schema inserts null for unused nested properties.
        pose = {k: v for k, v in raw.items() if v is not None}
        gap = pose.pop("gap_mm", None)
        if pose or gap is None:
            xyz = pose.get("xyz_m")
            if (not isinstance(xyz, list) or len(xyz) != 3 or not all(map(_number, xyz))
                    or not all(_number(pose.get(k, 0)) for k in ("tilt_deg", "roll_deg"))):
                raise ValueError(f"Expected finite XYZ and optional angles at keypose {index}")
            actions.append((index, "move", pose))
        if gap is not None:
            if not _number(gap) or not 10.414 <= gap <= 82.414:
                raise ValueError(f"Expected gap_mm in [10.414, 82.414] at keypose {index}")
            actions.append((index, "set_grip", {"gap_mm": gap}))
    return actions


def run_sequence(book, req):
    """Execute left to right, moving before closing or opening at each target."""
    actions = _plan(book, req)
    for completed, (index, skill, fields) in enumerate(actions):
        try:
            if completed + 1 == len(actions):
                # Reuse the ordinary endpoint policy, without a separate observe tick.
                final = {"skill": skill, **fields}
                if "observe_after" in req:
                    final["observe_after"] = req["observe_after"]
                packet = book.step(final)
            else:
                book.bench.execute({"op": "act", "sensors": [], **fields})
        except (ValueError, TypeError, KeyError) as error:
            raise SequenceRejected(index, skill, completed, error) from error
    packet["sequence"] = {"completed_keyposes": len(req["keyposes"]), "completed_actions": len(actions)}
    return packet
