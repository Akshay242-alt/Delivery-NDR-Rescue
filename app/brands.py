"""Optional brand-specific policy, loaded from a JSON file at process startup."""
import json
import os
from pathlib import Path

ALL_ACTIONS={"reattempt","address_update","prepaid","rto","opt_out"}
ALL_LANGUAGES={"en","hi","hinglish","ta"}
DEFAULT={"tone":"friendly","allowed_actions":list(ALL_ACTIONS),"languages":list(ALL_LANGUAGES)}
path=os.getenv("BRAND_CONFIG_PATH")
CONFIG=json.loads(Path(path).read_text(encoding="utf-8")) if path else {}

def policy(brand):
    entry={**DEFAULT,**CONFIG.get("default",{}),**CONFIG.get("brands",{}).get(brand,{})}
    entry["allowed_actions"]=(set(entry["allowed_actions"]) & ALL_ACTIONS) | {"opt_out"}
    entry["languages"]=set(entry["languages"]) & ALL_LANGUAGES or ALL_LANGUAGES
    return entry
