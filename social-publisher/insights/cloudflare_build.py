"""Build a minimal Cloudflare Pages site for the CoinoSwap team dashboard.

Security properties:
- CLOSED by default: Cloudflare initially serves only a placeholder.
- Live dashboard export needs *both* the production Git branch and an operator
  acknowledgement that Access protects the production hostname and previews.
- Acknowledgement is a deployment interlock, NOT an authentication mechanism.
  Cloudflare Access must enforce authentication at the network edge.
- Only approved, aggregate social post data is exported: no raw snapshots,
  pricing manifests, credentials, events, session identifiers or swap records.
- No HTTP/API calls, and no social publishing.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
from html import escape
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Mapping

from dashboard import load_posts, render, copy_logo, load_delivery_states, _slot_label
from model import FIELDS, SAST
from post_catalog import campaign_key, post_name

ACCESS_FLAG = "COINOSWAP_TEAM_ACCESS_VERIFIED"
PRODUCTION_BRANCH = "main"
HEADERS = """/*
  X-Robots-Tag: noindex, nofollow, noarchive
  Referrer-Policy: no-referrer
  X-Content-Type-Options: nosniff
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()
  Content-Security-Policy: default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src https://raw.githubusercontent.com; img-src 'self' data:; font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'
  Cache-Control: private, no-store, max-age=0
"""
PLACEHOLDER = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow,noarchive">
<title>CoinoSwap Analytics | Provisioning</title>
<style>
:root{color-scheme:dark}body{box-sizing:border-box;min-height:100vh;margin:0;
display:grid;place-items:center;padding:24px;background:#10100f;color:#ece9df;
font:16px/1.6 system-ui,-apple-system,Arial,sans-serif}
section{max-width:540px;border:1px solid #4a3a21;border-radius:16px;
padding:32px;background:#1b1a17}h1{margin:5px 0;font-size:26px}
small{color:#dfb967;letter-spacing:.14em;font-weight:700}
p{color:#bcb6a9}code{color:#f2cd86}
</style></head><body><section>
<small>COINOSWAP / TEAM ANALYTICS</small>
<h1>Private dashboard provisioning</h1>
<p>This deployment intentionally contains no analytics data. Team access must be
configured and verified before report delivery is activated.</p>
<p>Contact the CoinoSwap dashboard administrator for access.</p>
</section></body></html>
"""

COLUMNS = (
    "platform", "post_name", "campaign_key", "post_date_sast", "published_time_sast", "provider_post_id",
    "publication_status", "reach", "unique_viewers", "views", "reactions", "likes",
    "comments", "shares", "saves", "interactions", "link_clicks", "impressions", "reposts", "clicks", "public_post_url",
    "provider", "publication_mode", "scheduled_slot_sast", "metrics_collected_sast", "metrics_fetched_sast",
    "metric_status", "metrics_source", "native_post_id", "quotes",
)


def access_release_ready(environ: Mapping[str, str]) -> bool:
    """Fail closed for unset flags and all preview branch deployments."""
    return (
        environ.get("CF_PAGES_BRANCH") == PRODUCTION_BRANCH
        and environ.get(ACCESS_FLAG) == "true"
    )


def _safe_csv(value: object) -> str:
    """Prevent Excel/LibreOffice formula evaluation in downloaded reports."""
    if value is None:
        return "N/A"
    item = str(value)
    # Excel may ignore whitespace before a formula; guard the first content char.
    if item.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + item
    return item


def csv_report(posts: list[dict]) -> str:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(COLUMNS)
    for post in posts:
        metrics = post["metrics"]
        if set(metrics) != set(FIELDS):
            raise ValueError("unexpected social metric schema")
        stamp = datetime.fromisoformat(post["published_at_sast"]).astimezone(SAST)
        row = (
            post["platform"], post_name(post), campaign_key(post), post["date_sast"], stamp.strftime("%H:%M:%S"),
            post["provider_post_id"], "PUBLISHED",
            *(metrics[name] for name in (
                "reach","unique_viewers","views","reactions","likes","comments","shares",
                "saves","interactions","link_clicks"
            )),
            post.get("impressions"), post.get("reposts"), post.get("clicks"), post["public_url"],
            post.get("provider"), post.get("mode"), _slot_label(post), post.get("collected_at_sast"),
            post.get("fetched_at_sast"), post.get("metric_status"), post.get("metrics_source"),
            post.get("native_post_id"), post.get("quotes"),
        )
        writer.writerow([_safe_csv(x) for x in row])
    return buf.getvalue()


def _buffer_summary(root: Path, platform: str):
    path=root/"docs"/"social-analytics"/("buffer-summary-"+platform+".json")
    try:
        if path.is_symlink() or path.stat().st_size>8000:raise ValueError()
        d=json.loads(path.read_text(encoding="utf-8"))
        if d["platform"]!=platform:raise ValueError()
        start=datetime.fromisoformat(d["start"]).date()
        end=datetime.fromisoformat(d["end"]).date()
        if (end-start).days!=29:raise ValueError()
        stamp=datetime.fromisoformat(d["collected_at"])
        if stamp.utcoffset() is None:raise ValueError()
        m=d["metrics"]
        if not isinstance(m,dict):raise ValueError()
        return m,f"{start.isoformat()} – {end.isoformat()}",stamp.astimezone(SAST).strftime("%Y-%m-%d %H:%M SAST"),stamp.isoformat()
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return {},"Awaiting provider data","Not available",""


def _buffer_format(m,k):
    n=m.get(k)
    if type(n) not in (int,float) or not math.isfinite(n) or not 0<=n<=10**12:return "N/A"
    return f"{n:.2f}%" if k=="engagementRate" else f"{int(n):,}" if int(n)==n else "N/A"


def buffer_summary_card(root: Path, platform: str) -> str:
    m,period,observed,observed_at=_buffer_summary(root,platform)
    values=[(label,_buffer_format(m,k)) for k,label in (("engagementRate","Engagement"),("reactions","Reactions"),("comments","Comments"))]
    data=" · ".join(escape(label)+" <b>"+escape(value)+"</b>" for label,value in values if value!="N/A")
    return ('<div class="buffer-card-note" id="buffer-card-'+platform+'" data-observed-at="'+escape(observed_at,quote=True)+'"><strong>Buffer 30-day channel totals</strong><br>'
            '<span data-buffer-period>'+escape(period)+'</span><br><span data-buffer-values>'
            +(data or "Engagement not supplied")+'</span><br><span data-buffer-updated>Updated: '+escape(observed)+'</span></div>')


def buffer_summary_html(root: Path) -> str:
    """Provider aggregates remain distinct from tracked publication totals."""
    rows=[]
    for platform,label in (("instagram","Instagram"),("linkedin","LinkedIn")):
        m,period,observed,observed_at=_buffer_summary(root,platform)
        cells=[label,period,*[_buffer_format(m,k) for k in ("postCount","reactions","comments","engagementRate","impressions","reach","views")],observed]
        rows.append('<tr id="buffer-row-'+platform+'">'+"".join("<td>"+escape(cell)+"</td>" for cell in cells)+"</tr>")
    return ('<details class="diagnostic-fold"><summary>Buffer channel totals — full 30-day provider report</summary>'
            '<div class="table-scroll"><table><thead><tr><th>Channel</th><th>Provider date range</th><th>Posts</th><th>Reactions</th><th>Comments</th><th>Engagement</th><th>Impressions</th><th>Reach</th><th>Views</th><th>Provider updated</th></tr></thead><tbody>'
            +"".join(rows)+'</tbody></table></div><p class="note">Provider channel scope and fixed date window; not added to tracked-post totals. Provider measurements may lag. X uses its official API.</p></details>')


def build(*, root: Path, output: Path, environ: Mapping[str, str],
          at: datetime | None = None) -> dict:
    root = Path(root).resolve()
    output = Path(output).absolute()
    if output.name != "dist" or output.is_symlink() or output == root:
        raise ValueError("output must be a dedicated, non-symlink dist directory")
    # Never leave an old report or CSV behind after switching to locked mode.
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    private_ui = access_release_ready(environ) and environ.get("COINOSWAP_PRIVATE_X_UI") == "true"
    (output / "_headers").write_text(HEADERS.replace("connect-src https://", "connect-src 'self' https://") if private_ui else HEADERS, encoding="utf-8")
    (output / "robots.txt").write_text(
        "User-agent: *\nDisallow: /\n", encoding="utf-8"
    )
    if not access_release_ready(environ):
        (output / "index.html").write_text(PLACEHOLDER, encoding="utf-8")
        return {"status":"LOCKED_PLACEHOLDER", "data_files_exported":0,
                "files":[p.relative_to(output).as_posix() for p in output.rglob("*") if p.is_file()]}

    now = at or datetime.now(SAST)
    posts = load_posts(
        facebook_receipts=root / "docs/daily-rates/facebook-publications",
        snapshots=root / "docs/social-analytics/snapshots",
    )
    page = render(posts=posts, now=now, delivery_states=load_delivery_states(root / 'docs'))
    if "<h2>Publication performance</h2>" not in page:
        raise ValueError("unexpected dashboard template")
    page = page.replace(
        "<h2>Publication performance</h2>",
        '<h2>Publication performance</h2><p class="download-wrap">'
        '<a class="download" href="/reports/post-performance.csv" download>Download post report (CSV)</a>'
        '</p>',
        1,
    )
    for platform in ("instagram","linkedin"):
        page = page.replace("<!--BUFFER_SUMMARY:"+platform+"-->",buffer_summary_card(root,platform),1)
    section_marker = '</div></section><section id="x-account-insights">'
    if page.count(section_marker) == 1:
        page = page.replace(section_marker, '</div>'+buffer_summary_html(root)+'</section><section id="x-account-insights">', 1)
    import hashlib
    heartbeat_version=hashlib.sha256(Path(__file__).with_name('heartbeat.js').read_bytes()).hexdigest()[:16]
    page = page.replace("</body>", '<script src="/assets/heartbeat.js?v='+heartbeat_version+'" defer></script></body>', 1)
    if private_ui:
        page = page.replace("Selected-period link clicks", "Native post link clicks", 1).replace("Post link CTR", "Native post link CTR", 1)
        marker = '</article></section>\n<section id="insights">'
        if page.count(marker) != 1:
            raise ValueError("unexpected traffic section template")
        page = page.replace(marker, '</article><article class="chart-card" id="private-x-clicks" style="margin-top:14px"><h3>X — owner-authorized campaign link performance</h3><p class="muted" id="px-status" role="status">Checking private report</p><div class="si-grid"><div><span>All X URL clicks</span><b id="px-all">N/A</b><small id="px-all-note"></small></div><div><span>Verified CoinoSwap link clicks</span><b id="px-site">N/A</b><small id="px-site-note"></small></div><div><span>Website-link CTR</span><b id="px-ctr">N/A</b><small id="px-ctr-note"></small></div></div><div class="si-grid"><div><span>Why Swap · all URL clicks</span><b id="px-why">N/A</b><small id="px-why-note"></small></div><div><span>Daily Rates · all URL clicks</span><b id="px-daily">N/A</b><small id="px-daily-note"></small></div><div><span>Weekly Top Gainers · all URL clicks</span><b id="px-weekly">N/A</b><small id="px-weekly-note"></small></div></div><p class="note">Uses the Social Insights period filter. Up to five verified campaign posts per day; older available observations are retained. All URL clicks can include non-CoinoSwap destinations. Cumulative counts are grouped by publication date. Unknown destinations are excluded from website-link counts. These private figures are separate from the public aggregate feed and public CSV; clicks are not verified visits.</p></article></section>\n<section id="insights">', 1)
        page = page.replace("X owner-authorized URL metrics are not connected.", "X private measurements, where available, appear separately below.", 1)
        page = page.replace("</body>", '<script src="/assets/private-x.js" defer></script></body>', 1)
    if private_ui:
        marker = '</article></section>\n<section id="insights">'
        if page.count(marker) != 1:
            raise ValueError("unexpected tracker dashboard marker")
        page = page.replace(marker, '</article><article class="chart-card" id="tracked-clicks" style="margin-top:14px"><h3>Independent website link redirects</h3><p class="muted" id="tc-status">Checking tracker</p><div class="si-grid"><div><span>Selected channel</span><b id="tc-total">N/A</b></div><div><span>Facebook</span><b id="tc-facebook">N/A</b></div><div><span>Instagram</span><b id="tc-instagram">N/A</b></div><div><span>LinkedIn</span><b id="tc-linkedin">N/A</b></div><div><span>Telegram</span><b id="tc-telegram">N/A</b></div><div><span>X</span><b id="tc-x">N/A</b></div><div><span>Why Swap</span><b id="tc-why-swap">N/A</b></div><div><span>Daily Rates</span><b id="tc-daily-rates">N/A</b></div><div><span>Weekly Top Gainers</span><b id="tc-weekly-gainers">N/A</b></div></div><p class="note">Counts eligible browser redirects by click date, not unique visitors or confirmed arrivals. Only links generated after tracker activation can be measured; earlier direct links are excluded. Native click metrics are separate and must not be added to these counts. Preview and unsupported navigation requests excluded; not all clicks are measurable.</p></article></section>\n<section id="insights">', 1)
        try:
            cfg=json.loads((root/"social-publisher/link_tracker_config.json").read_text())
            enabled=','.join(p for p in ("telegram","linkedin","x") if p in cfg["platforms"]) if cfg.get("origin") else ""
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            enabled=""
        page=page.replace('id="tracked-clicks"', 'id="tracked-clicks" data-enabled="'+enabled+'"',1)
        page = page.replace("</body>", '<script src="/assets/tracked-clicks.js" defer></script></body>', 1)
    (output / "index.html").write_text(page, encoding="utf-8")
    (output / "assets").mkdir(exist_ok=True)
    shutil.copyfile(Path(__file__).with_name("heartbeat.js"), output / "assets/heartbeat.js")
    if private_ui:
        shutil.copyfile(Path(__file__).with_name("private-x") / "dashboard.js", output / "assets/private-x.js")
        shutil.copyfile(Path(__file__).resolve().parents[2] / "infra/cloudflare-link-tracker/dashboard.js", output / "assets/tracked-clicks.js")
    copy_logo(output)
    reports_dir = output / "reports"
    reports_dir.mkdir()
    (reports_dir / "post-performance.csv").write_text(
        csv_report(posts), encoding="utf-8"
    )
    # Entire deployable output is intentionally constrained to five files.
    files = sorted(p.relative_to(output).as_posix()
                   for p in output.rglob("*") if p.is_file())
    expected = ["_headers", "assets/coinoswap-logo.png", "assets/heartbeat.js", "index.html", "reports/post-performance.csv", "robots.txt"]
    if private_ui:
        expected.extend(["assets/private-x.js","assets/tracked-clicks.js"])
    if files != sorted(expected):
        raise ValueError("build attempted to export an unexpected file")
    return {"status":"PRIVATE_DASHBOARD_ARTIFACT_BUILT",
            "posts":len(posts), "data_files_exported":1, "files":files}


def main() -> int:
    parser=argparse.ArgumentParser(description="Build Cloudflare Pages dashboard (locked by default)")
    parser.add_argument("--root", default=".")
    parser.add_argument("--output", default="dist")
    args=parser.parse_args()
    import json
    print(json.dumps(build(root=Path(args.root),output=Path(args.output),
                           environ=os.environ),sort_keys=True))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
