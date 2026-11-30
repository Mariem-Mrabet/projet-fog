"""Déclenche immédiatement la synchronisation Fog 2 <- Cloud (sinon : toutes les 15 min)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import client, config  # noqa: E402

print(json.dumps(client.post(f"{config.FOG2_URL}/sync", {}, timeout=300), indent=2, ensure_ascii=False))
