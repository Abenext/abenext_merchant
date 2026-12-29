"""Pure per-agent device presence and exclusive call lease transitions."""


def prune(state, now):
    state = state or {}
    devices = {device: expiry for device, expiry in state.get("devices", {}).items()
               if expiry > now}
    owner = state.get("owner")
    if owner and owner["expires"] <= now:
        owner = None
    return {"devices": devices, "owner": dict(owner) if owner else None}


def touch(state, device, available, token, now, ttl, lease_ttl):
    state = prune(state, now)
    if available:
        state["devices"][device] = now + ttl
    else:
        state["devices"].pop(device, None)
    owner = state["owner"]
    if owner and owner["device"] == device and owner["token"] == token:
        owner["expires"] = now + lease_ttl
    return state


def reserve(state, device, token, direction, now, lease_ttl):
    state = prune(state, now)
    owner = state["owner"]
    if owner:
        return state, (owner["device"], owner["token"], owner["direction"]) == (device, token, direction)
    if device not in state["devices"]:
        return state, False
    state["owner"] = {"device": device, "token": token, "direction": direction,
                      "expires": now + lease_ttl, "root": None}
    return state, True


def release(state, device, token, now):
    state = prune(state, now)
    owner = state["owner"]
    if owner and (owner["device"], owner["token"]) == (device, token):
        state["owner"] = None
    return state


def bind_outgoing(state, device, token, root, now):
    state = prune(state, now)
    owner = state["owner"]
    if not owner or (owner["device"], owner["token"], owner["direction"]) != (device, token, "outgoing"):
        return state, False
    if owner["root"] not in (None, root):
        return state, False
    owner["root"] = root
    return state, True
