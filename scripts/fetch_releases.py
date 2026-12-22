"""채널 피드를 모아 releases.json을 만든다. GitHub Actions에서 매시간 실행."""
import json, os, re, sys, time, urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta

NS = {'a': 'http://www.w3.org/2005/Atom', 'yt': 'http://www.youtube.com/xml/schemas/2015',
      'media': 'http://search.yahoo.com/mrss/'}
KEEP_DAYS = 183   # 6개월. 유튜브 RSS는 채널당 최근 15편만 주니까, 지난 결과를 지우지 않고 계속 쌓는다
MAX_ITEMS = 4000
# 무대·비하인드·연습·라이브·인터뷰 같은 영상은 빼고 작품만 남긴다
NOISE = re.compile(r'behind|비하인드|dance practice|practice|안무|live|라이브|podcast|interview|인터뷰|reaction|vlog|브이로그|challenge|챌린지|직캠|fancam|stage|무대|making|메이킹|asmr|episode|에피소드|ep\.|teaser|티저|q&a|unboxing|언박싱|rehearsal|리허설|recap|lyric|가사|audition|오디션|cover|커버|relay|릴레이|sketch|스케치|highlight|하이라이트|preview|프리뷰|countdown|카운트다운|show|쇼케이스|kpop|ki-off|#shorts', re.I)
UA = 'Mozilla/5.0 (jiwon-archive release collector)'

def get(url):
    # 유튜브가 가끔 503을 돌려줘서 몇 번 쉬었다가 다시 시도
    last = None
    for wait in (0, 5):
        if wait:
            time.sleep(wait)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'en-US,en;q=0.8'})
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                raise
        except Exception as e:
            last = e
    raise last

def yt_via_proxy(ch):
    # 유튜브가 GitHub 서버를 막을 때 쓰는 우회 경로 (rss2json, 채널당 최근 10편)
    feed = 'https://www.youtube.com/feeds/videos.xml?channel_id=' + ch['id']
    j = json.loads(get('https://api.rss2json.com/v1/api.json?rss_url=' + urllib.parse.quote(feed, safe='')))
    if j.get('status') != 'ok':
        raise RuntimeError(j.get('message', 'rss2json'))
    out = []
    for it in j.get('items', []):
        link = it.get('link', '')
        if '/shorts/' in link:
            continue
        m = re.search(r'v=([\w-]{11})', link)
        if not m:
            continue
        vid = m.group(1)
        pub = datetime.strptime(it['pubDate'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
        out.append({'t': it.get('title', ''), 'u': 'https://www.youtube.com/watch?v=' + vid,
                    'at': int(pub.timestamp() * 1000), 'th': 'https://i.ytimg.com/vi/%s/mqdefault.jpg' % vid})
    return out

def yt(ch):
    try:
        root = ET.fromstring(get('https://www.youtube.com/feeds/videos.xml?channel_id=' + ch['id']))
    except Exception as e:
        print('direct failed, trying proxy', ch['name'], e, file=sys.stderr)
        return yt_via_proxy(ch)
    out = []
    for e in root.findall('a:entry', NS):
        link = e.find('a:link', NS).get('href', '')
        if '/shorts/' in link:
            continue
        vid = e.findtext('yt:videoId', default='', namespaces=NS)
        pub = datetime.fromisoformat(e.findtext('a:published', namespaces=NS))
        out.append({'t': e.findtext('a:title', default='', namespaces=NS), 'u': 'https://www.youtube.com/watch?v=' + vid,
                    'at': int(pub.timestamp() * 1000), 'th': 'https://i.ytimg.com/vi/%s/mqdefault.jpg' % vid})
    return out

def vm(ch):
    root = ET.fromstring(get(ch['url']))
    out = []
    for it in root.iter('item'):
        link = it.findtext('link', default='')
        th = ''
        for m in it.iter('{http://search.yahoo.com/mrss/}thumbnail'):
            th = m.get('url', ''); break
        if not th:
            m = it.find('{http://search.yahoo.com/mrss/}content')
            if m is not None:
                t = m.find('{http://search.yahoo.com/mrss/}thumbnail')
                th = t.get('url', '') if t is not None else ''
        pub = parsedate_to_datetime(it.findtext('pubDate'))
        out.append({'t': it.findtext('title', default=''), 'u': link, 'at': int(pub.timestamp() * 1000), 'th': th})
    return out

def main():
    cfg = json.load(open('channels.json', encoding='utf-8'))
    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).timestamp() * 1000
    items, failed = [], []
    # 지난번에 모아둔 것: 이번에 실패한 채널 영상도 사라지지 않게 그대로 이어서 쌓는다
    try:
        prev = json.load(open('prev.json', encoding='utf-8')).get('items', [])
    except Exception:
        prev = []
    for x in prev:
        if x.get('u') and x.get('at', 0) >= cutoff and not NOISE.search(x.get('t', '')):
            items.append(x)
    for ch in cfg['channels']:
        try:
            got = yt(ch) if ch['src'] == 'yt' else vm(ch)
            for x in got:
                if x['at'] >= cutoff and x['u'] and not NOISE.search(x['t']):
                    x.update({'ch': ch['name'], 'a': ch['name'], 'tag': ch['cat'], 'src': ch['src']})
                    items.append(x)
            print('ok', ch['name'], len(got), file=sys.stderr)
        except Exception as e:
            failed.append(ch['name'])
            print('failed', ch['name'], e, file=sys.stderr)
        time.sleep(1.2)
    seen, uniq = set(), []
    for x in sorted(items, key=lambda x: -x['at']):
        if x['u'] not in seen:
            seen.add(x['u']); uniq.append(x)
    uniq = uniq[:MAX_ITEMS]
    json.dump({'at': int(time.time() * 1000), 'failed': failed, 'items': uniq}, open('releases.json', 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))
    print(len(uniq), 'items,', len(failed), 'failed')

if __name__ == '__main__':
    main()
