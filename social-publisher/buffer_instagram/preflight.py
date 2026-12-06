"""Verify Buffer channel identity and read scopes. No uploads or publishing."""
import json
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from client import Buffer, Block


def main():
    api = Buffer()
    channel = api.target()
    posts = api.posts(channel, metrics=True, since=(datetime.now(ZoneInfo('UTC')) - timedelta(days=30)).isoformat())
    output = {'checked_at_sast': datetime.now(ZoneInfo('Africa/Johannesburg')).isoformat(timespec='seconds'),
        'status': 'READ_CONNECTION_VERIFIED', 'provider': 'Buffer', 'platform': 'instagram',
        'channel_id': channel['id'], 'organization_id': channel['organizationId'],
        'username': channel['name'], 'channel_type': channel['type'],
        'timezone': channel['timezone'], 'existing_posts_returned': len(posts),
        'note': 'No post created. Asset upload and live delivery are not verified by this read-only check.'}
    target = Path('docs/instagram/connection.json')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2) + '\n')
    print(json.dumps(output))


if __name__ == '__main__':
    try:
        main()
    except Block as exc:
        print('::error::' + str(exc))
        raise SystemExit(1)
