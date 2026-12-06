"""Lifetime-once PRIVATE image draft check. No schedule or live publication."""
import hashlib
import json
from pathlib import Path
import subprocess
from datetime import datetime
from client import Buffer, Block
from publisher import ROOT, SAST, jpeg_derivative, validate_post, persist
from tag_ledger import TagReservation, ReservationBlocked


def main():
    api = Buffer()
    channel = api.target()
    target = ROOT / 'docs/instagram/draft-check.json'
    if target.exists():
        print('Private draft check already recorded; no new draft created')
        return
    # Source freshness restrictions do not apply to a private unscheduled draft.
    # Validate checksum and preserve the exact approved design.
    sources = sorted((ROOT / 'docs/daily-rates').glob('20??-??-??.json'), reverse=True)
    if not sources:
        raise Block('No approved Daily Rates image available for private draft')
    audit = json.loads(sources[0].read_text())
    png = sources[0].with_suffix('.png').read_bytes()
    if audit.get('status') != 'VALIDATED' or hashlib.sha256(png).hexdigest() != audit.get('image', {}).get('sha256'):
        raise Block('Private draft source image not validated')
    tag = 'coinoswap-instagram-buffer-private-draft-v1'
    check = subprocess.run(['git', 'ls-remote', '--exit-code', '--refs', 'origin', 'refs/tags/' + tag],
                           cwd=ROOT, capture_output=True, timeout=20)
    if check.returncode == 0:
        print('Private draft already reserved; no new draft created')
        return
    if check.returncode != 2:
        raise Block('Draft reservation lookup failed')
    jpeg = jpeg_derivative(png)
    asset = api.upload(channel, jpeg, 'coinoswap-private-draft.jpg')
    api.asset(channel, asset)
    TagReservation(ROOT)._reserve_tag(tag, request_id=None)
    caption = 'PRIVATE FORMAT CHECK — not scheduled.\n\nApproved CoinoSwap Daily Rates artwork. Image prices are a saved preview, not a current live update.'
    post = api.create(channel, caption, asset, draft=True)
    post = api.post(post['id'])
    validate_post(post, channel, caption=caption, asset_id=asset)
    if post.get('status') != 'draft' or post.get('sentAt'):
        raise Block('Expected a private unscheduled draft')
    persist(target, {'status': 'PRIVATE_DRAFT_VERIFIED', 'checked_at_sast': datetime.now(SAST).isoformat(timespec='seconds'),
        'buffer_post_id': post['id'], 'channel_id': channel['id'], 'buffer_asset_id': asset,
        'source_image': str(sources[0].with_suffix('.png').relative_to(ROOT)),
        'source_image_sha256': hashlib.sha256(png).hexdigest(),
        'derivative_sha256': hashlib.sha256(jpeg).hexdigest(),
        'note': 'Private draft only. Not scheduled or published. No daily publication reservation consumed.'})
    print('Verified JPEG upload, asset readback and private unscheduled Instagram draft. No live post.')


if __name__ == '__main__':
    try:
        main()
    except (Block, ReservationBlocked) as exc:
        print('::error::' + str(exc))
        raise SystemExit(1)
