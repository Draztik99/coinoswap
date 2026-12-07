"""One-time local provisioning of an already-deployed, disabled private X Worker.

Run only on the owner PC. Wrangler must already be logged into the intended
Cloudflare account. No credential files, command-line secrets, or API reads.
Never rerun after successful initialization: it will refuse existing secrets.
"""
import argparse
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
    path=shutil.which("wrangler.cmd" if os.name=="nt" else "wrangler")
    if path:
        return [path]
    path=shutil.which("npx.cmd" if os.name=="nt" else "npx")
    if path:
        return [path,"--yes","wrangler@4.171.1"]
    raise RuntimeError("Node.js with npm or Wrangler is required")

def invoke(command,env,args,*,payload=None,runner=subprocess.run):
    # Wrangler consumes secrets from stdin, not shell arguments or disk.
    # secret list uses Wrangler logger.log for JSON output; none suppresses it.
    listing=args[:2]==["secret","list"]
    cli_env={**env,"WRANGLER_LOG":"log" if listing else "none","WRANGLER_LOG_SANITIZE":"true","NO_COLOR":"1","FORCE_COLOR":"0"}
    if listing:args=[*args,"--format","json"]
    result=runner([*command,*args,"--config",str(ROOT/"wrangler.toml")],
                  input=payload,text=True,capture_output=True,env=cli_env,
                  cwd=ROOT,timeout=180,check=False)
    if result.returncode:
        # No provider output: it may contain sensitive diagnostic material.
        raise RuntimeError("Wrangler command failed; no diagnostic output displayed")
    return result.stdout

def secret_names(raw):
    # Wrangler may include informational banners; accept only a JSON array of
    # secret name records, never echo untrusted CLI output.
    decoder=json.JSONDecoder()
    for i,ch in enumerate(raw):
        if ch!="[":continue
        try:items,end=decoder.raw_decode(raw[i:])
        except ValueError:continue
        if isinstance(items,list) and all(isinstance(s,dict) and isinstance(s.get("name"),str) for s in items):
            return {s["name"] for s in items}
    raise ValueError("Secret list could not be parsed")

def provision(account_id,client_id,*,command=None,runner=subprocess.run,authorizer=initial_grant,secret_factory=secrets.token_hex):
    if not re.fullmatch(r"[0-9a-fA-F]{32}",account_id):
        raise ValueError("Cloudflare account ID must contain 32 hexadecimal characters")
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}",client_id):
        raise ValueError("X OAuth client ID is invalid or empty")
    cmd=command or wrangler_command()
    env={**os.environ,"CLOUDFLARE_ACCOUNT_ID":account_id,"CI":"true","WRANGLER_LOG":"none",
         "WRANGLER_SEND_METRICS":"false"}
    # Refuse existing bootstrap or encryption key. Never regenerate a key over retained data.
    print("Step 1/3: Checking existing Cloudflare secrets...",flush=True)
    existing=secret_names(invoke(cmd,env,["secret","list"],runner=runner))
    if SECRET_NAMES & existing:
        raise ValueError("Existing private X secrets found; use a separate recovery procedure")
    print("Step 2/3: Opening X authorization...",flush=True)
    try:grant=authorizer(client_id)
    except Exception as e:raise RuntimeError("X OAuth authorization failed ("+type(e).__name__+")") from None
    value={"PRIVATE_X_ENCRYPTION_KEY":secret_factory(32),
           "PRIVATE_X_BOOTSTRAP_ID":secret_factory(24),
           "PRIVATE_X_BOOTSTRAP_REFRESH":grant["refresh_token"],
           "X_CLIENT_ID":client_id}
    print("Step 3/3: Saving credentials securely to Cloudflare...",flush=True)
    invoke(cmd,env,["secret","bulk"],payload=json.dumps(value),runner=runner)
    # Verify names only, never read any values.
    names=secret_names(invoke(cmd,env,["secret","list"],runner=runner))
    if not SECRET_NAMES.issubset(names):
        raise RuntimeError("Secret creation not confirmed; inspect Cloudflare before retrying")

def main():
    print("CoinoSwap private X bootstrap — local and read-only.")
    print("First deploy the disabled Worker and log into Cloudflare using Wrangler.")
    print("This step stores credentials but does not enable collection or change your X spending limit.")
    if input("Confirm the target Worker is newly deployed and all three activation flags are false (type YES): ").strip()!="YES":
        print("Cancelled.");return 1
    parser=argparse.ArgumentParser()
    parser.add_argument("--account-id")
    parser.add_argument("--client-id")
    args=parser.parse_args()
    account_id=(args.account_id or input("Cloudflare account ID: ")).strip()
    client_id=(args.client_id or input("Existing X OAuth 2.0 Client ID (not secret): ")).strip()
    provision(account_id,client_id)
    print("Bootstrap secret names verified. No secret values printed. Collection remains disabled.")
    return 0

if __name__=="__main__":
    try:sys.exit(main())
    except (ValueError,RuntimeError) as e:
        print("Provisioning stopped:",str(e),". No secret values printed.")
        sys.exit(2)
    except (Exception,KeyboardInterrupt) as e:
        print("Provisioning stopped:",type(e).__name__,". Inspect the target Worker before retrying.")
        sys.exit(2)
