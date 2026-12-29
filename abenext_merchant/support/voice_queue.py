"""Queue policy helpers; durable queue and signed dispatch callbacks still required."""
from abenext_merchant.support.voice_conference_dial import incoming_candidates
from abenext_merchant.support.voice_presence import snapshot
from abenext_merchant.support.voice_settings import operational_settings
from abenext_merchant.support.voice_routing import select_agents

def next_agents(provider,cfg,business_number,last_assigned=None,merchant_agent=None):
    candidates = incoming_candidates(provider,cfg,business_number)
    online, counts = snapshot(candidates, provider)
    available = [user for user in online if counts.get(user,0) < 1]
    mode = cfg.get("routing",{}).get(business_number,operational_settings()["routing_mode"])
    return select_agents(candidates,mode,available,counts,last_assigned,merchant_agent)

def wait_expired(queued_at,now,max_wait_seconds=None):
    if max_wait_seconds is None:
        max_wait_seconds = operational_settings()["queue_wait_seconds"]
    limit = max(15,min(int(max_wait_seconds),300))
    return (now-queued_at).total_seconds() >= limit

def incoming_policy(provider,cfg,business_number,last_assigned=None,merchant_agent=None):
    agents = next_agents(provider,cfg,business_number,last_assigned,merchant_agent)
    if agents:
        return {"action":"Ring","agents":agents}
    settings = operational_settings()
    return {"action":settings["all_agents_busy_action"],"agents":[]}

def timeout_policy(expires_at,now):
    if now < expires_at:
        return None
    settings = operational_settings()
    return {"action":settings["queue_timeout_action"],
            "announcement":settings["queue_timeout_announcement"]}
