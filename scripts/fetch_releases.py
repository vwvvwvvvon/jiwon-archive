"""채널 피드를 모아 releases.json을 만든다. GitHub Actions에서 매시간 실행."""
import json, re, sys, time, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta

NS = {'a': 'http://www.w3.org/2005/Atom', 'yt': 'http://www.youtube.com/xml/schemas/2015',
      'media': 'http://search.yahoo.com/mrss/'}
KEEP_DAYS = 14
# 무대·비하인드·연습·라이브·인터뷰 같은 영상은 빼고 작품만 남긴다
NOISE = re.compile(r'behind|비하인드|dance practice|practice|안무|live|라이브|podcast|interview|인터뷰|reaction|vlog|브이로그|challenge|챌린지|직캠|fancam|stage|무대|making|메이킹|asmr|episode|에피소드|ep\.|teaser|티저|q&a|unboxing|언박싱|rehearsal|리허설|recap|lyric|가사|audition|오디션|cover|커버|relay|릴레이|sketch|스케치|highlight|하이라이트|preview|프리뷰|countdown|카운트다운|show|쇼케이스|kpop|ki-off|#shorts', re.I)
UA = 'Mozilla/5.0 (jiwon-archive release collector)'

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()

def yt(ch):
    root = ET.fromstring(get('https://www.youtube.com/feeds/videos.xml?channel_id=' + ch['id']))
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
    for ch in cfg['channels']:
        try:
            got = yt(ch) if ch['src'] == 'yt' else vm(ch)
            for x in got:
                if x['at'] >= cutoff and x['u'] and not NOISE.search(x['t']):
                    x.update({'ch': ch['name'], 'a': ch['name'], 'tag': ch['cat'], 'src': ch['src']})
                    items.append(x)
        except Exception as e:
            failed.append(ch['name'])
            print('failed', ch['name'], e, file=sys.stderr)
        time.sleep(0.3)
    seen, uniq = set(), []
    for x in sorted(items, key=lambda x: -x['at']):
        if x['u'] not in seen:
            seen.add(x['u']); uniq.append(x)
    json.dump({'at': int(time.time() * 1000), 'failed': failed, 'items': uniq}, open('releases.json', 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))
    print(len(uniq), 'items,', len(failed), 'failed')

if __name__ == '__main__':
    main()
