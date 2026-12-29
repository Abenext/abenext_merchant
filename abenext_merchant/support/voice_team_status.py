"""Read-only local presence indicators; not proof of provider availability."""

def classify(enabled, state, active, inviting):
    owner = bool(state.get("owner"))
    count = max(active, int(owner))
    if not enabled:
        return "disabled", count
    if active or owner:
        return "on_call", count
    if inviting:
        return "ringing", 0
    if not state.get("devices"):
        return "offline", 0
    return "ready", 0
