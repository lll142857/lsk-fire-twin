"""Confirm route loss and limit simultaneous discretionary transfers."""

from collections import Counter, defaultdict, deque
import math


def opening_wait(now, arrival, opened, requested_at, confirmation_window):
    """Return an ETA-relative delay, or None when opening is unconfirmed."""
    if opened:
        return 0.0
    if requested_at is None or not 0.0 <= now - requested_at < confirmation_window:
        return None
    return max(0.0, requested_at + confirmation_window - arrival)


class ExitRouting:
    def __init__(self, transfer_fraction=0.10):
        if not 0.0 <= transfer_fraction <= 1.0:
            raise ValueError("Discretionary transfer fraction must be in [0, 1]")
        self.transfer_fraction = transfer_fraction
        self.challenges = {}
        self.lost_since = {}
        self.transfers = defaultdict(deque)
        self.discretionary_count = Counter()
        self.exit_states = {}
        self.state_events = []
        self.safe_since = {}

    def available_exits(self, now, exit_ids, safe_exits):
        """Block an unsafe terminal leg immediately and confirm recovery for 3 s."""
        enabled = set()
        for exit_id in exit_ids:
            previous = self.exit_states.get(exit_id)
            if exit_id not in safe_exits:
                self.safe_since.pop(exit_id, None)
                state = "unavailable"
            elif previous is None or previous == "available":
                state = "available"
            else:
                since = self.safe_since.setdefault(exit_id, now)
                state = "available" if now - since >= 3.0 else "recovering"
            if state != previous:
                self.state_events.append(
                    dict(
                        time_s=now,
                        exit=exit_id,
                        state=state,
                        reason="terminal_approach"
                        if state == "unavailable"
                        else "terminal_approach_clear",
                    )
                )
                self.exit_states[exit_id] = state
            if state == "available":
                enabled.add(exit_id)
        return enabled

    def confirm_loss(self, person, now, safe_to_wait, exit_hard_blocked=False):
        start = self.lost_since.setdefault(person, now)
        self.challenges.pop(person, None)
        return exit_hard_blocked or not safe_to_wait or now - start >= 3.0

    def discretionary(
        self, person, old, new, now, current_since, returning, old_cost, candidate_cost, population
    ):
        self.lost_since.pop(person, None)
        advantage = old_cost - candidate_cost
        previous, since, mean = self.challenges.get(person, (None, now, advantage))
        threshold = max(15.0, 0.30 * old_cost) if returning else max(8.0, 0.20 * old_cost)
        if advantage < threshold or self.discretionary_count[person] >= 2:
            self.challenges.pop(person, None)
            return False
        if previous != new:
            since, mean = now, advantage
        else:
            mean += -math.expm1(-1.0 / 8.0) * (advantage - mean)
        self.challenges[person] = (new, since, mean)
        delay = 60.0 if returning else 8.0
        if now - current_since < 45.0 or now - since < delay or mean < threshold:
            return False
        recent = self.transfers[old]
        while recent and now - recent[0] >= 5.0:
            recent.popleft()
        limit = max(1, math.floor(self.transfer_fraction * (population + len(recent))))
        return self.transfer_fraction > 0.0 and len(recent) < limit

    def switched(self, person, old, now, discretionary):
        if discretionary:
            self.transfers[old].append(now)
            self.discretionary_count[person] += 1
        self.challenges.pop(person, None)
        self.lost_since.pop(person, None)

    def kept(self, person):
        self.challenges.pop(person, None)
        self.lost_since.pop(person, None)
