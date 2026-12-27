"""Pure routing policy selection; caller supplies trusted presence and workload."""
def select_agents(candidates, mode, online, active_counts, last_assigned=None, merchant_agent=None):
    eligible = sorted(set(candidates).intersection(online))
    if not eligible:
        return []
    if mode == "ring_all":
        return eligible[:10]
    if mode == "merchant_assigned" and merchant_agent in eligible:
        return [merchant_agent]
    if mode in ("least_busy","merchant_assigned"):
        return [min(eligible,key=lambda user:(active_counts.get(user,0),user))]
    if mode == "round_robin":
        if last_assigned in eligible:
            return [eligible[(eligible.index(last_assigned)+1)%len(eligible)]]
        return [eligible[0]]
    raise ValueError("Unknown routing mode")
