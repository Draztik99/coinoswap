"""One-time local provisioning of an already-deployed, disabled private X Worker.

Run only on the owner PC. Wrangler must already be logged into the intended
Cloudflare account. No credential files, command-line secrets, or API reads.
Never rerun after successful initialization: it will refuse existing secrets.
"""
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
from x_owner_grant import initial_grant

SECRET_NAMES={"PRIVATE_X_ENCRYPTION_KEY","PRIVATE_X_BOOTSTRAP_REFRESH","PRIVATE_X_BOOTSTRAP_ID","X_CLIENT_ID"}

def wrangler_command():
    path=shutil.which("wrangler")
    if path:
        return [path]
    path=shutil.which("npx")
    if path:
        return [path,"--yes","wrangler@4"]
    raise RuntimeError("Node.js with npm or Wrangler is required")

def invoke(command,env,args,*,payload=None,runner=subprocess.run):
    # Wrangler consumes secrets from stdin, not shell arguments or disk.
    result=runner([*command,*args,"--config",str(ROOT/"wrangler.toml")],
                  input=payload,text=True,capture_output=True,env=env,
                  cwd=ROOT,timeout=180,check=False)
    if result.returncode:
        # No provider output: it may contain sensitive diagnostic material.
        raise RuntimeError("Wrangler command failed; no diagnostic output displayed")
    return result.stdout

def provision(account_id,client_id,*,command=None,runner=subprocess.run,authorizer=initial_grant,secret_factory=secrets.token_hex):
    if not re.fullmatch(r"[0-9a-fA-F]{32}",account_id) or not re.fullmatch(r"[A-Za-z0-9_-]{10,200}",client_id):
        raise ValueError("Invalid account or client ID")
    cmd=command or wrangler_command()
    env={**os.environ,"CLOUDFLARE_ACCOUNT_ID":account_id,"CI":"true","WRANGLER_LOG":"none",
         "WRANGLER_SEND_METRICS":"false"}
    # Refuse existing bootstrap or encryption key. Never regenerate a key over retained data.
    existing=json.loads(invoke(cmd,env,["secret","list"],runner=runner))
    if not isinstance(existing,list) or any(not isinstance(s,dict) or "name" not in s for s in existing):
        raise ValueError("Unexpected secret list")
    if SECRET_NAMES & {s["name"] for s in existing}:
        raise ValueError("Existing private X secrets found; use a separate recovery procedure")
    grant=authorizer(client_id)
    value={"PRIVATE_X_ENCRYPTION_KEY":secret_factory(32),
           "PRIVATE_X_BOOTSTRAP_ID":secret_factory(24),
           "PRIVATE_X_BOOTSTRAP_REFRESH":grant["refresh_token"],
           "X_CLIENT_ID":client_id}
    invoke(cmd,env,["secret","bulk"],payload=json.dumps(value),runner=runner)
    # Verify names only, never read any values.
    names=json.loads(invoke(cmd,env,["secret","list"],runner=runner))
    if not SECRET_NAMES.issubset({s.get("name") for s in names}):
        raise RuntimeError("Secret creation not confirmed; inspect Cloudflare before retrying")

def main():
    print("CoinoSwap private X bootstrap — local and read-only.")
    print("First deploy the disabled Worker and log into Cloudflare using Wrangler.")
    print("This step stores credentials but does not enable collection or change your X spending limit.")
    if input("Confirm the target Worker is newly deployed and all three activation flags are false (type YES): ").strip()!="YES":
        print("Cancelled.");return 1
    account_id=input("Cloudflare account ID: ").strip()
    client_id=getpass.getpass("Existing X OAuth 2.0 Client ID: ").strip()
    provision(account_id,client_id)
    print("Bootstrap secret names verified. No secret values printed. Collection remains disabled.")
    return 0

if __name__=="__main__":
    try:sys.exit(main())
    except (Exception,KeyboardInterrupt) as e:
        print("Provisioning stopped:",type(e).__name__,". Inspect the target Worker before retrying.")
        sys.exit(2)
