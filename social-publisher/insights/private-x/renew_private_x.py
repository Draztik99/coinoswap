"""Local renewal of existing private X Worker authorization. No public logs or token files."""
import argparse
import json
import os
import re
import secrets
import sys
from pathlib import Path
import tomllib

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
sys.path.insert(0,str(HERE.parent))
OWNER="1534920623335555073"
REQUIRED={"PRIVATE_X_ENCRYPTION_KEY","PRIVATE_X_BOOTSTRAP_REFRESH","PRIVATE_X_BOOTSTRAP_ID","X_CLIENT_ID"}

def renew(account_id,client_id,*,command,invoke,parse_names,authorize,read_identity,secret_factory=secrets.token_hex):
    if not re.fullmatch(r"[0-9a-fA-F]{32}",account_id):
        raise ValueError("Invalid Cloudflare account ID")
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}",client_id):
        raise ValueError("Invalid X OAuth client ID")
    env={**os.environ,"CLOUDFLARE_ACCOUNT_ID":account_id,"CI":"true","WRANGLER_SEND_METRICS":"false"}
    print("1/4 Checking existing Worker credentials...",flush=True)
    before=parse_names(invoke(command,env,["secret","list"]))
    if not REQUIRED.issubset(before):
        raise ValueError("Existing Worker credentials missing; no changes made")
    print("2/4 Authorize @CoinoSwap in your browser (read-only, offline access).",flush=True)
    grant=authorize(client_id)
    print("3/4 Verifying the X account...",flush=True)
    me=read_identity("https://api.x.com/2/users/me",token=grant["access_token"]).get("data",{})
    if me.get("id")!=OWNER or me.get("username","").lower()!="coinoswap":
        raise ValueError("Wrong X account; no Worker secrets changed")
    refresh=grant.get("refresh_token")
    if not isinstance(refresh,str) or not refresh or len(refresh)>8192 or any(c.isspace() for c in refresh):
        raise ValueError("Invalid refresh credential")
    print("4/4 Updating the two renewal secrets only...",flush=True)
    invoke(command,env,["secret","bulk"],payload=json.dumps({"PRIVATE_X_BOOTSTRAP_REFRESH":refresh,"PRIVATE_X_BOOTSTRAP_ID":secret_factory(24)}))
    after=parse_names(invoke(command,env,["secret","list"]))
    if not before.issubset(after):
        raise RuntimeError("Secret names changed unexpectedly; inspect Worker before retrying")
    print("SUCCESS: renewal credentials uploaded; existing secret names retained.",flush=True)
    print("Check the authenticated private report after the next scheduled execution.",flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id",required=True)
    parser.add_argument("--client-id",required=True)
    a=parser.parse_args()
    from bootstrap import invoke,secret_names,wrangler_command,ROOT
    from x_owner_grant import initial_grant
    from x_owner_probe import request_json
    if tomllib.loads((ROOT/"wrangler.toml").read_text(encoding="utf-8")).get("name")!="coinoswap-private-x-analytics":
        raise ValueError("Unexpected Worker configuration")
    renew(a.account_id,a.client_id,command=wrangler_command(),invoke=invoke,parse_names=secret_names,authorize=initial_grant,read_identity=request_json)

if __name__=="__main__":
    try:main()
    except KeyboardInterrupt:
        print("Cancelled. Inspect the Worker if an upload had started.")
        sys.exit(2)
    except Exception as exc:
        print("Renewal stopped:",type(exc).__name__,". No tokens or raw errors printed.")
        sys.exit(2)
