"""不联网的自检:起一个假的下载服务器,真启动插件,按 MCP 说话。python server/check.py"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {
    'danbooru_dataset_general_260820.csv':
        '﻿tag,category,other_names,copyright,level,parent_tag,post_count\n'
        'long_hair,general,"长发, 長髪",,0,,5000000\n'
        'long_sleeves,general,"长袖",,0,,2000000\n'
        'looking_at_viewer,general,"看向观众",,0,,4000000\n'
        '^_^,general,,,0,,30000\n'
        'rare_tag,general,,,0,,3\n',
    'danbooru_character_tags_corrected.csv':
        'character_tag,other_names,copyright,parent_tag,post_count,base_character\n'
        'hatsune_miku,"初音未来, 初音ミク, miku",vocaloid,,200000,hatsune_miku\n'
        'longcat_(meme),,,,50,\n',
    'danbooru_artist_tags.csv': '﻿画师,译名,数据量\nwlop,,900\n',
}
hits = []


class Fake(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        name = self.path.rsplit('/', 1)[-1]
        hits.append(name)
        body = FILES.get(name, '').encode('utf-8')
        self.send_response(200 if name in FILES else 404)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def run(settings):
    data = tempfile.mkdtemp()
    env = dict(os.environ, PENNA_DATA_DIR=data, TAGCOMPLETE_HOST=f'http://127.0.0.1:{port}', PENNA_LANG='zh')
    env.update({f'PENNA_SETTING_{k.upper()}': str(v).lower() if isinstance(v, bool) else str(v)
                for k, v in settings.items()})
    p = subprocess.Popen([sys.executable, os.path.join(HERE, 'main.py')], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, env=env, text=True, encoding='utf-8')
    n = [0]

    def call(name, **args):
        n[0] += 1
        p.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': n[0], 'method': 'tools/call',
                                  'params': {'name': name, 'arguments': args}}) + '\n')
        p.stdin.flush()
        msg = json.loads(p.stdout.readline())
        assert not msg['result']['isError'], msg
        return json.loads(msg['result']['content'][0]['text'])

    for _ in range(100):
        items = call('hook_backend_status', settings=settings)['items']
        if all(i['tone'] == 'good' for i in items):
            break
        time.sleep(0.05)
    return p, call, items, data


server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Fake)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()

# 默认:通用、角色开着,画师关着(不下载);少于 10 张的不收
p, call, items, data = run({})
assert [i['text'] for i in items] == ['通用标签 4 条', '角色 2 条'], items
assert 'danbooru_artist_tags.csv' not in hits and not os.path.exists(os.path.join(data, 'danbooru_artist_tags.csv'))

r = call('hook_complete', text='lo', where='draft')
assert r['replace'] == 2 and [i['label'] for i in r['items']] == ['long hair', 'looking at viewer', 'long sleeves', 'longcat (meme)'], r
assert r['items'][0]['text'] == 'long hair, ' and r['items'][0]['hint'] == '长发', r
assert call('hook_complete', text='rare', where='draft') == {}            # 3 张,不收
# 中文、日文、别名都唤得出;角色带作品和「角色」
r = call('hook_complete', text='初音', where='draft')
assert r['items'][0]['label'] == 'hatsune miku' and r['items'][0]['hint'] == '初音未来 · vocaloid · 角色', r
assert call('hook_complete', text='長髪', where='draft')['items'][0]['label'] == 'long hair'
assert call('hook_complete', text='mik', where='draft')['items'][0]['hint'].startswith('miku')
# 只换最后那一截:空格、括号之后
r = call('hook_complete', text='a girl with lo', where='chat')
assert r['replace'] == 2 and r['items'][0]['label'] == 'long hair', r
r = call('hook_complete', text='(lon', where='draft')
assert r['replace'] == 3, r
# 成稿里一串中文的后几个字也试,对话里不试
r = call('hook_complete', text='画一个初音', where='draft')
assert r['replace'] == 2 and r['items'][0]['label'] == 'hatsune miku', r
assert call('hook_complete', text='画一个初音', where='chat') == {}
assert call('hook_complete', text='l', where='draft') == {}                # 一个英文字母不弹
assert call('hook_complete', text='1girl, 长', where='draft')['items'][0]['label'] == 'long hair'   # 整截一个字可以
assert call('hook_complete', text='画一个长', where='draft') == {}           # 一串中文末尾的单字不试
# 颜文字的下划线不换
r = call('hook_complete', text='^_', where='draft')
assert r['items'][0]['text'] == '^_^, ', r
p.kill()

# 写法都照设置:不换空格、不转义、不接逗号;画师带前缀;对话框里关掉
p, call, items, _ = run({'general': False, 'character': True, 'artist': True, 'min_count': 0,
                         'spaces': False, 'escape': False, 'comma': False, 'artist_prefix': 'artist:',
                         'in_chat': False})
assert [i['text'] for i in items] == ['角色 2 条', '画师 1 条'], items
assert call('hook_complete', text='longc', where='draft')['items'][0]['text'] == 'longcat_(meme)'
r = call('hook_complete', text='wl', where='draft')
assert r['items'][0]['text'] == 'artist:wlop' and r['items'][0]['hint'] == '画师', r
assert call('hook_complete', text='wl', where='chat') == {}
p.kill()

# 转义打开时括号前加 \
p, call, _, _ = run({'general': False, 'min_count': 0})
assert call('hook_complete', text='longc', where='draft')['items'][0]['text'] == 'longcat \\(meme\\), '
p.kill()
print('ok')
