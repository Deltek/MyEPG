# ============================================================
# EPG_QUERY — Requêtes sur l'EPG (filtrage, extraction)
# ============================================================

from datetime import datetime, timezone
from programmes import prog_times, to_result

def get_programmes_for_channel(root, channel_id: str, limit: int = 8, country: str = "fr") -> list:
    """Extrait les prochains programmes d'une chaîne."""
    from epg_loader import get_epg_index, get_epg_channels
    index = get_epg_index(country)
    candidates = index.get(channel_id, []) if index else [
        p for p in root.findall("programme") if p.get("channel") == channel_id
    ]
    now      = datetime.now(tz=timezone.utc)
    channels = get_epg_channels(country) if index else {}
    results  = []
    for prog in candidates:
        times = prog_times(prog)
        if times and times[1] > now:
            # "cat" : nom historique lu par senders.format_programme
            r = to_result(prog, *times, channels)
            r["cat"] = r["cats"]
            results.append(r)
        if len(results) >= limit:
            break
    return results

