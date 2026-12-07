"""Narrow Buffer GraphQL client. Credentials never enter URLs, Git or logs."""
from __future__ import annotations

import base64
import json
import os
import re
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError


class Block(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Block('Buffer redirect refused')


POST_FIELDS = '''id channelId status text dueAt sentAt externalLink schedulingType
    createdAt assets { id mimeType }'''
CHANNEL_FIELDS = '''id organizationId name service type externalLink timezone
    isDisconnected isLocked isQueuePaused allowedActions
    metadata { ... on InstagramMetadata { defaultToReminders } }'''
CHANNEL_ID = '6b154a4d5ead0a865d30f984'
ORGANIZATION_ID = '6b154a0d1b96fdd2e6ef9435'


class Buffer:
    def __init__(self, token=None):
        self.token = token if token is not None else os.getenv('COINOSWAP_BUFFER_API_KEY', '')
        if not self.token or self.token.strip() != self.token or any(c.isspace() for c in self.token):
            raise Block('Buffer API key missing or malformed')
        self.opener = build_opener(NoRedirect())

    def request(self, url, payload, headers=None):
        # Only these two fixed endpoints may receive the credential.
        if url not in ('https://api.buffer.com', 'https://uploads.buffer.com/uploads'):
            raise Block('unapproved Buffer endpoint')
        request = Request(url, data=payload, headers={
            'Authorization': 'Bearer ' + self.token,
            'Content-Type': 'application/json', **(headers or {})})
        try:
            with self.opener.open(request, timeout=45) as response:
                observer = getattr(self, '_observe_rate_limits', None)
                if observer is not None and url == 'https://api.buffer.com':
                    observer(response.headers)
                raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise Block('Buffer response oversized')
            return json.loads(raw)
        except HTTPError as exc:
            observer = getattr(self, '_observe_rate_limits', None)
            if observer is not None and url == 'https://api.buffer.com':
                observer(exc.headers)
            raise Block(f'Buffer HTTP {exc.code}; inspect permissions or reservation before retry') from None
        except Block:
            raise
        except Exception:
            raise Block('Buffer request outcome unavailable; never automatically retry a post creation') from None

    def graphql(self, query, variables=None, *, write=False):
        if not query.lstrip().startswith('mutation' if write else 'query'):
            raise Block('Buffer operation type mismatch')
        result = self.request('https://api.buffer.com', json.dumps({
            'query': query, 'variables': variables or {}}).encode())
        if result.get('errors') or not isinstance(result.get('data'), dict):
            # Error bodies may echo user input; only expose stable codes, never raw errors.
            codes = [e.get('extensions', {}).get('code', 'GRAPHQL_ERROR') for e in result.get('errors', [])]
            codes = [c for c in codes if isinstance(c, str) and re.fullmatch(r'[A-Z_0-9]{1,60}', c)]
            raise Block('Buffer query rejected: ' + ', '.join(codes or ['GRAPHQL_ERROR']))
        return result['data']

    def target(self):
        data = self.graphql('query CoinoSwapOrganizations { account { organizations { id } } }')
        matches = []
        for org in data['account']['organizations']:
            channels = self.graphql('query CoinoSwapChannels($input: ChannelsInput!) { channels(input: $input) { '
                + CHANNEL_FIELDS + ' } }', {'input': {'organizationId': org['id']}})['channels']
            for channel in channels:
                if channel.get('service') == 'instagram' and channel.get('name', '').lstrip('@').lower() == 'coinoswap':
                    matches.append(channel)
        if len(matches) != 1:
            raise Block('Expected exactly one @coinoswap Instagram channel')
        channel = matches[0]
        if channel.get('id') != CHANNEL_ID or channel.get('organizationId') != ORGANIZATION_ID:
            raise Block('Buffer channel differs from verified CoinoSwap connection')
        if channel.get('type') == 'profile':
            raise Block('Instagram channel is personal/reminder-only; professional automatic publishing required')
        if any(channel.get(field) is not False for field in ('isDisconnected', 'isLocked', 'isQueuePaused')):
            raise Block('Instagram channel is disconnected, locked or queue-paused')
        if 'scheduleUpdates' not in channel.get('allowedActions', []):
            raise Block('Buffer account cannot schedule on this Instagram channel')
        if channel.get('externalLink', '').rstrip('/').lower() != 'https://www.instagram.com/coinoswap':
            # Some channels return the canonical host without www.
            if channel.get('externalLink', '').rstrip('/').lower() != 'https://instagram.com/coinoswap':
                raise Block('Instagram channel URL mismatch')
        return channel

    def posts(self, channel, *, metrics=False, statuses=None, max_pages=3, since=None):
        fields = POST_FIELDS + (' metrics { type name value unit } metricsUpdatedAt' if metrics else '')
        query = 'query CoinoSwapPosts($input: PostsInput!, $after: String) { posts(first: 50, after: $after, input: $input) { edges { node { ' + fields + ' } } pageInfo { hasNextPage endCursor } } }'
        filter_ = {'channelIds': [channel['id']]}
        if statuses:
            filter_['status'] = statuses
        if since:
            filter_['startDate'] = since
        variables = {'input': {'organizationId': channel['organizationId'], 'filter': filter_}, 'after': None}
        output = []
        for _ in range(max_pages):
            result = self.graphql(query, variables)['posts']
            output.extend(edge['node'] for edge in result['edges'])
            if not result['pageInfo']['hasNextPage']:
                return output
            variables['after'] = result['pageInfo']['endCursor']
        raise Block('Buffer post scan exceeded bounded pagination; refusing incomplete duplicate check')

    def post(self, pid, *, metrics=False):
        fields = POST_FIELDS + (' metrics { type name value unit } metricsUpdatedAt' if metrics else '')
        return self.graphql('query CoinoSwapPost($input: PostInput!) { post(input: $input) { ' + fields + ' } }',
                            {'input': {'id': pid}})['post']

    def upload(self, channel, image, filename):
        metadata = ','.join(key + ' ' + base64.b64encode(value.encode()).decode() for key, value in (
            ('filename', filename), ('organizationId', channel['organizationId'])))
        result = self.request('https://uploads.buffer.com/uploads', image, {
            'Tus-Resumable': '1.0.0', 'Content-Type': 'application/offset+octet-stream',
            'Upload-Length': str(len(image)), 'Upload-Metadata': metadata})
        if result.get('status') != 'ready' or result.get('type') != 'image' or not result.get('id'):
            raise Block('Buffer did not confirm ready image upload')
        return result['id']

    def create(self, channel, caption, asset_id, *, draft=False):
        result = self.graphql('mutation CoinoSwapInstagram($input: CreatePostInput!) { createPost(input: $input) { '
            '... on PostActionSuccess { post { ' + POST_FIELDS + ' } } ... on MutationError { message } } }', {
            'input': {'channelId': channel['id'], 'text': caption, 'schedulingType': 'automatic',
                'mode': 'addToQueue' if draft else 'shareNow', 'saveToDraft': draft,
                'aiAssisted': True, 'assets': [{'image': {'id': asset_id}}],
                'metadata': {'instagram': {'type': 'post', 'shouldShareToFeed': True}}}}, write=True)['createPost']
        if not result.get('post'):
            raise Block('Buffer rejected post creation; reservation retained')
        return result['post']

    def asset(self, channel, asset_id):
        result = self.graphql('query CoinoSwapAsset($input: AssetsInput!) { assets(input: $input) { edges { node { id status type } } } }',
            {'input': {'organizationId': channel['organizationId'], 'ids': [asset_id]}})['assets']
        nodes = [edge['node'] for edge in result['edges']]
        if len(nodes) != 1 or nodes[0].get('id') != asset_id or nodes[0].get('status') != 'ready':
            raise Block('Buffer asset readback failed')
        return nodes[0]
