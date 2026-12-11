"""Penna 插件「Tag 补全」:Danbooru 通用标签、角色、画师的补全(规范第 4 节 hook_complete)。

数据来自 Hugging Face 上的 StoryAura/Danbooru-Dataset-csv,设置里开着哪几类才下载哪几类,
存在插件数据文件夹里。中文、英文、别名都按开头对上。只用 Python 标准库。
"""
import bisect
import csv
import json
import os
import re
import sys
import threading
import traceback
import urllib.error
import urllib.request

LANG = os.environ.get('PENNA_LANG', 'zh')
EN = LANG in ('en', 'ja')
HANT = LANG == 'zh-Hant'
DATA = os.environ.get('PENNA_DATA_DIR') or os.path.dirname(os.path.abspath(__file__))
REPO = '/datasets/StoryAura/Danbooru-Dataset-csv/resolve/main/'
HOSTS = ('https://huggingface.co', 'https://hf-mirror.com')
HOST = os.environ.get('TAGCOMPLETE_HOST')            # 自检用的假服务器
MAX_ITEMS = 20
SCAN = 20000                                         # 一次最多看这么多个对上开头的


def say(zh, en, hant=None):
    return en if EN else (hant or zh) if HANT else zh


def env_settings():
    return {k[len('PENNA_SETTING_'):].lower(): v for k, v in os.environ.items() if k.startswith('PENNA_SETTING_')}


def on(s, key, default):
    v = s.get(key)
    if v is None or v == '':
        return default
    return v in (True, 'true')


def number(s, key, default):
    try:
        return float(s.get(key))
    except (TypeError, ValueError):
        return default


def norm(text):
    return ' '.join(text.lower().replace('_', ' ').split())


# ---------------------------------------------------------------- 三类数据

def _general(row):
    return row.get('tag', ''), row.get('post_count'), row.get('other_names', ''), ''


def _character(row):
    return (row.get('character_tag', ''), row.get('post_count'), row.get('other_names', ''),
            row.get('copyright', ''))


def _artist(row):
    return row.get('画师', ''), row.get('数据量'), row.get('译名', ''), ''


# 键 → (文件, 名字, 读一行)
SOURCES = {
    'general': ('danbooru_dataset_general_260820.csv', ('通用标签', 'General', '通用標籤'), _general),
    'character': ('danbooru_character_tags_corrected.csv', ('角色', 'Characters', '角色'), _character),
    'artist': ('danbooru_artist_tags.csv', ('画师', 'Artists', '畫師'), _artist),
}


_kana = re.compile(r'[\u3040-\u30ff]')
_han = re.compile(r'[\u3400-\u9fff]')


def _hint_name(names):
    """说明里放哪个别名:中文界面挑头一个只有汉字的(不带假名),没有就头一个。"""
    if not EN:
        for n in names:
            if _han.search(n) and not _kana.search(n):
                return n
    return names[0] if names else ''


class Index:
    """一类数据:entries[i] = (tag, 张数, 头一个别名, 作品);keys 排好序,ids / orders / shows
    和它一一对应(orders 是别名在原表里排第几,标签本身是 0;shows 是别名原文)。"""

    def __init__(self, kind, rows, min_count):
        self.kind = kind
        self.entries = []
        pairs = []
        for tag, count, aliases, series in rows:
            tag = (tag or '').strip()
            try:
                count = int(float(count or 0))
            except ValueError:
                count = 0
            if not tag or count < min_count:
                continue
            names = [a.strip() for a in (aliases or '').split(',') if a.strip()]
            i = len(self.entries)
            self.entries.append((tag, count, _hint_name(names), series.replace('_', ' ')))
            own = norm(tag)
            pairs.append((own, i, 0, ''))
            for n, name in enumerate(names, 1):
                key = norm(name)
                if key and key != own:
                    pairs.append((key, i, n, name))
        pairs.sort(key=lambda p: p[0])
        self.keys = [p[0] for p in pairs]
        self.ids = [p[1] for p in pairs]
        self.orders = [p[2] for p in pairs]
        self.shows = [p[3] for p in pairs]

    def find(self, query):
        """开头对上 [query] 的:{条目: 对上的别名}(对上好几个时取原表里排前面的;对上标签本身是空串)。"""
        best = {}
        j = bisect.bisect_left(self.keys, query)
        end = min(len(self.keys), j + SCAN)
        while j < end and self.keys[j].startswith(query):
            i = self.ids[j]
            if i not in best or self.orders[j] < best[i][0]:
                best[i] = (self.orders[j], self.shows[j])
            j += 1
        return {i: show for i, (_, show) in best.items()}


class Store:
    """开着的几类:后台下载、读进来;state[键] 是给人看的状态。"""

    def __init__(self, s):
        self.s = s
        self.min_count = int(number(s, 'min_count', 10))
        self.indexes = {}
        self.state = {}
        self.lock = threading.Lock()
        for key in SOURCES:
            if on(s, key, key != 'artist'):
                self.state[key] = ('wait', 0)
                threading.Thread(target=self._prepare, args=(key,), daemon=True).start()

    def _prepare(self, key):
        file, _, read = SOURCES[key]
        path = os.path.join(DATA, file)
        try:
            if not os.path.exists(path):
                self._download(key, file, path)
            self.state[key] = ('load', 0)
            with open(path, encoding='utf-8-sig', newline='') as f:
                index = Index(key, (read(r) for r in csv.DictReader(f)), self.min_count)
            with self.lock:
                self.indexes[key] = index
            self.state[key] = ('ready', len(index.entries))
        except Exception as e:                      # 下不成、读不了:写在状态里,别的照常
            traceback.print_exc()
            self.state[key] = ('failed', str(e)[:120] or type(e).__name__)

    def _download(self, key, file, path):
        part = path + '.part'
        hosts = [HOST] if HOST else list(HOSTS[::-1] if on(self.s, 'mirror', False) else HOSTS)
        last = None
        for host in hosts:
            have = os.path.getsize(part) if os.path.exists(part) else 0
            req = urllib.request.Request(host + REPO + file, headers={'User-Agent': 'Penna-TagComplete'})
            if have:
                req.add_header('Range', f'bytes={have}-')   # 上次断在半路(改设置会重启插件):接着下
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    if have and r.status != 206:
                        have = 0
                    total = have + int(r.headers.get('Content-Length') or 0)
                    with open(part, 'ab' if have else 'wb') as out:
                        while True:
                            chunk = r.read(1 << 16)
                            if not chunk:
                                break
                            out.write(chunk)
                            have += len(chunk)
                            if total:
                                self.state[key] = ('down', min(99, have * 100 // total))
                os.replace(part, path)
                return
            except (urllib.error.URLError, OSError) as e:
                last = e
        raise RuntimeError(say('下载失败:', 'Download failed: ', '下載失敗:') + str(getattr(last, 'reason', last)))

    def label(self, key):
        names = SOURCES[key][1]
        name = say(*names[:2], names[2])
        state, n = self.state.get(key, ('off', 0))
        if state == 'ready':
            return name + say(f' {n} 条', f' {n}', f' {n} 條'), 'good'
        if state == 'down':
            return name + say(f' 下载中 {n}%', f' downloading {n}%', f' 下載中 {n}%'), ''
        if state in ('wait', 'load'):
            return name + say(' 载入中', ' loading', ' 載入中'), ''
        if state == 'failed':
            return f'{name} {n}', 'warn'
        return name, ''

    def busy(self):
        """还没好的那几类(补全时写一行提示)。"""
        return [k for k, (st, _) in self.state.items() if st != 'ready']

    def search(self, query):
        with self.lock:
            indexes = list(self.indexes.values())
        found = []
        for index in indexes:
            for i, alias in index.find(query).items():
                tag, count, first, series = index.entries[i]
                hint = ' · '.join(x for x in (alias or first, series) if x)
                found.append((norm(tag) == query, count, index.kind, tag, hint))
        found.sort(key=lambda x: (not x[0], -x[1]))
        return found[:MAX_ITEMS]


_store = None
_store_lock = threading.Lock()


def store(s):
    """设置改了 Penna 会重启插件,所以一次运行只建一个。"""
    global _store
    with _store_lock:
        if _store is None:
            _store = Store(s)
        return _store


# ---------------------------------------------------------------- 补全

_cjk = re.compile(r'[぀-ヿ㐀-鿿豈-﫿]')
_cut = re.compile(r'[\s【】()（）\[\]{}<>:：“”"\'`|]')


def candidates(text, draft):
    """光标前这一段里可能在补的几种(长的在前):整段、每个空格和标点之后;
    成稿里再试结尾那串汉字的后几个字(对话里不试,一句中文话不该老弹)。"""
    out = []
    def add(c):
        c = c.lstrip()
        if not c or c in out:
            return
        if not _cjk.search(c) and len(c) < 2:
            return
        out.append(c)
    add(text)
    for m in _cut.finditer(text):
        add(text[m.end():])
    if draft:
        tail = re.search(r'[぀-ヿ㐀-鿿豈-﫿]+$', text)
        if tail:
            run = tail.group()
            for n in range(min(len(run), 6), 1, -1):    # 一个字太泛(「脱」能对上一串),至少两个字
                add(run[-n:])
    return out[:12]


def written(tag, kind, s):
    """照设置写出这个标签:下划线、括号、画师前缀、逗号。"""
    t = tag
    if on(s, 'spaces', True) and len(t) > 3 and re.search(r'[A-Za-z0-9]', t):
        t = t.replace('_', ' ')
    if on(s, 'escape', True):
        t = re.sub(r'(?<!\\)([()])', r'\\\1', t)
    if kind == 'artist':
        t = (s.get('artist_prefix') or '') + t
    if on(s, 'comma', True):
        t += ', '
    return t


KIND = {'character': ('角色', 'character', '角色'), 'artist': ('画师', 'artist', '畫師')}


def hook_complete(text='', where='', settings=None, **_):
    s = settings if isinstance(settings, dict) else env_settings()
    if where == 'chat' and not on(s, 'in_chat', True) or where == 'draft' and not on(s, 'in_draft', True):
        return {}
    st = store(s)
    for c in candidates(text or '', where != 'chat'):
        found = st.search(norm(c))
        if not found:
            continue
        items = []
        for _, count, kind, tag, hint in found:
            mark = say(*KIND[kind][:2], KIND[kind][2]) if kind in KIND else ''
            items.append({'text': written(tag, kind, s), 'label': tag.replace('_', ' '),
                          'hint': ' · '.join(x for x in (hint, mark) if x), 'count': count})
        return {'replace': len(c), 'items': items}
    busy = st.busy()
    if busy and text.strip():
        return {'note': ' · '.join(st.label(k)[0] for k in busy)}
    return {}


def hook_backend_status(settings=None, **_):
    s = settings if isinstance(settings, dict) else env_settings()
    st = store(s)
    items = [{'text': text, 'tone': tone} for text, tone in (st.label(k) for k in st.state)]
    if not items:
        items = [{'text': say('三类都关着', 'All sources are off', '三類都關著'), 'tone': 'warn'}]
    return {'items': items}


TOOLS = {
    'hook_complete': (hook_complete, '成稿和对话框里的补全(Penna 调用,Agent 看不到)。', {
        'text': {'type': 'string'}, 'where': {'type': 'string'}, 'settings': {'type': 'object'},
    }),
    'hook_backend_status': (hook_backend_status, '插件卡片「检测」:每类数据下好、读好没有(Penna 调用)。', {
        'settings': {'type': 'object'},
    }),
}


# ---------------------------------------------------------------- MCP(stdio,一行一条 JSON-RPC)

_out = threading.Lock()


def send(msg):
    with _out:
        sys.stdout.write(json.dumps(msg, ensure_ascii=False) + '\n')
        sys.stdout.flush()


def call(mid, params):
    try:
        fn = TOOLS[params.get('name')][0]
        text, failed = json.dumps(fn(**dict(params.get('arguments') or {})), ensure_ascii=False), False
    except Exception as e:
        traceback.print_exc()
        text, failed = str(e)[:300] or type(e).__name__, True
    send({'jsonrpc': '2.0', 'id': mid,
          'result': {'content': [{'type': 'text', 'text': text}], 'isError': failed}})


def handle(msg):
    method, mid = msg.get('method'), msg.get('id')
    if mid is None:
        return
    if method == 'tools/call':
        threading.Thread(target=call, args=(mid, msg.get('params') or {}), daemon=True).start()
        return
    if method == 'initialize':
        result = {'protocolVersion': (msg.get('params') or {}).get('protocolVersion', '2025-06-18'),
                  'capabilities': {'tools': {}}, 'serverInfo': {'name': 'tag-complete', 'version': '1.0.0'}}
    elif method == 'tools/list':
        result = {'tools': [{'name': n, 'description': d, 'inputSchema': {'type': 'object', 'properties': p}}
                            for n, (_, d, p) in TOOLS.items()]}
    elif method == 'ping':
        result = {}
    else:
        send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': f'unknown method {method}'}})
        return
    send({'jsonrpc': '2.0', 'id': mid, 'result': result})


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stdin.reconfigure(encoding='utf-8')
    store(env_settings())                           # 一启动就开始下载、读表,不等第一次打字
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            handle(json.loads(line))
        except Exception:
            traceback.print_exc()


if __name__ == '__main__':
    main()
