# -*- coding: utf-8 -*-
"""剧透社抓取器：HTTP/1.0 + 会话 cookie + 温和退避"""
import http.client, ssl, time, re
UA = 'Mozilla/5.0 (Linux; Android 13; SM-S9180) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36'
KEEP = ('lg', 'PbootSystem', 'server_name_session')
JAR = {}

def _req(path, host='1.star2.cn'):
    try:
        c = http.client.HTTPSConnection(host, 443, context=ssl._create_unverified_context(), timeout=10)
        c._http_vsn = 10
        c._http_vsn_str = 'HTTP/1.0'
        h = {'Host': host, 'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,*/*',
             'Accept-Encoding': 'identity', 'Referer': 'https://%s/' % host,
             'Connection': 'keep-alive', 'Accept-Language': 'zh-CN,zh;q=0.9'}
        if JAR:
            h['Cookie'] = '; '.join('%s=%s' % (k, v) for k, v in JAR.items())
        c.request('GET', path, headers=h)
        r = c.getresponse()
        b = r.read()
        for x in (r.msg.get_all('Set-Cookie') or []):
            kv = x.split(';')[0].strip()
            if '=' in kv:
                k, v = kv.split('=', 1)
                if k in KEEP:
                    JAR[k] = v
        c.close()
        return r.status, b.decode('utf-8', 'ignore')
    except Exception:
        return 0, ''

def get(path, tries=3):
    for i in range(tries):
        st, html = _req(path)
        if st == 200 and len(html) > 500:
            return html
        if st == 404:
            return ''
        time.sleep(0.8 if i == 0 else 1.8)
    return ''

if __name__ == '__main__':
    import sys
    cats = ['ju', 'zy', 'dj', 'mv', 'rh', 'ym', 'wj', 'dm', 'qt']
    for c in cats:
        h = get('/%s/' % c)
        m = re.search(r'当前页/总页数">\s*1\s*/\s*(\d+)', h) or re.search(r'(\d+)\s*/\s*(\d+)\s*<', h)
        n = len(re.findall(r'class="main"', h))
        print(c, 'html', len(h), '条数', n, '总页', m.groups() if m else None)
        time.sleep(1.0)
