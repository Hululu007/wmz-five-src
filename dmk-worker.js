/**
 * 自建弹幕库 · Cloudflare Worker（单文件，免费套餐够用）
 * ------------------------------------------------------------------
 * 作用：把各平台官方弹幕统一成一个「B站 XML」地址，给壳/源直接挂。
 * 路由：
 *   /tx?v=<vid>            腾讯视频（dm.video.qq.com，分段并发抓再拼 XML）
 *   /iq?name=<剧名>&ep=<N>  爱奇艺（mesh 搜索 → avlistinfo → cmts bullet .z 解压）
 *   /bl?cid=<cid>           B站（直接透传 comment.bilibili.com/<cid>.xml）
 *   /bl?bvid=<BV号>         B站（先查 cid 再透传）
 *   /xml?u=<encodeURIComponent(任意官方 XML)>   通用透传（带 Referer/UA）
 *   /status                自检
 *   /api/v2/search/episodes?anime=<剧名>     第三方库形态：搜剧（可换多个上游）
 *   /api/v2/comment/<eid>?format=xml        第三方库形态：取某集 XML
 *   以上两条加了 /87654321 前缀也认，壳里直接填 https://<worker域名>/87654321
 * 缓存：Cloudflare 边缘缓存 1 小时（caches.default），同一集第二次起直接命中，
 *       这就是自建库相对公共库最大的价值——不会再出现「4MB 要 100 秒」。
 * 限制：优酷官方弹幕接口有阿里风控（x5sec），本 Worker 不接；/yk 会说明原因。
 */

const UA_PC = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36';

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': '*',
};

function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function toXML(rows, chatid) {
  const head = '<?xml version="1.0" encoding="UTF-8"?>'
    + '<i><chatserver>dmk</chatserver><chatid>' + esc(chatid || 'x') + '</chatid>'
    + '<mission>0</mission><maxlimit>99999</maxlimit><state>0</state>'
    + '<real_name>0</real_name><source>k-v</source>';
  let body = '';
  for (const [sec, txt] of rows) {
    body += '<d p="' + Number(sec).toFixed(2) + ',1,25,16777215,0,0,0,0">' + esc(txt) + '</d>';
  }
  return head + body + '</i>';
}

async function jget(url, headers, timeoutMs = 9000) {
  const ac = new AbortController();
  const t = setTimeout(() => ac.abort(), timeoutMs);
  try {
    const r = await fetch(url, { headers, signal: ac.signal });
    const txt = await r.text();
    if (!r.ok) return null;
    try { return JSON.parse(txt); } catch (e) { return txt; }
  } catch (e) {
    return null;
  } finally {
    clearTimeout(t);
  }
}

// ---------------- 腾讯 ----------------
async function txRows(vid) {
  const h = { 'User-Agent': UA_PC, Referer: 'https://v.qq.com/' };
  const base = await jget('https://dm.video.qq.com/barrage/base/' + encodeURIComponent(vid), h);
  if (!base || typeof base !== 'object') return [];
  const segs = Object.values(base.segment_index || {})
    .map((v) => v && v.segment_name).filter(Boolean).slice(0, 60);
  const parts = await Promise.all(segs.map(async (sn) => {
    const d = await jget('https://dm.video.qq.com/barrage/segment/' + encodeURIComponent(vid)
      + '/' + sn, h);
    if (!d || typeof d !== 'object') return [];
    const out = [];
    for (const it of (d.barrage_list || [])) {
      const sec = Number(it.time_offset || 0) / 1000.0;
      const txt = String(it.content || '').trim();
      if (txt) out.push([sec, txt]);
    }
    return out;
  }));
  const rows = [].concat(...parts);
  rows.sort((a, b) => a[0] - b[0]);
  return rows;
}

// ---------------- 爱奇艺 ----------------
function normTitle(s) {
  return String(s || '').replace(/[^0-9a-zA-Z\u4e00-\u9fa5]/g, '').toLowerCase();
}

function findAlbums(o, out) {
  if (Array.isArray(o)) { for (const v of o) findAlbums(v, out); return; }
  if (o && typeof o === 'object') {
    const ai = o.albumInfo;
    if (ai && typeof ai === 'object' && ai.qipuId) {
      out.push([String(ai.title || ''), String(ai.qipuId)]);
    }
    for (const k in o) findAlbums(o[k], out);
  }
}

async function inflate(buf) {
  // iqiyi 的 .z 是带 zlib 头的 deflate：deflate + raw 都试
  for (const fmt of ['deflate', 'deflate-raw']) {
    try {
      const ds = new DecompressionStream(fmt);
      const ab = await new Response(new Blob([buf]).stream().pipeThrough(ds)).arrayBuffer();
      return new TextDecoder('utf-8').decode(new Uint8Array(ab));
    } catch (e) { /* try next */ }
  }
  return '';
}

async function iqRows(name, ep) {
  const h = { 'User-Agent': UA_PC, Referer: 'https://www.iqiyi.com/' };
  ep = Math.max(1, parseInt(ep, 10) || 1);
  const s = await jget('https://mesh.if.iqiyi.com/portal/lw/search/homePageV3?key='
    + encodeURIComponent(name) + '&pageNum=1', h);
  if (!s) return [];
  const cands = [];
  findAlbums(s, cands);
  if (!cands.length) return [];
  const key = normTitle(name);
  let best = null;
  for (const [t, q] of cands) {
    const nt = normTitle(t);
    const score = nt && nt === key ? 2 : (nt && (key.includes(nt) || nt.includes(key)) ? 1 : 0);
    if (!best || score > best[0]) best = [score, q];
  }
  const qid = best[1];
  const av = await jget('https://pcw-api.iqiyi.com/albums/album/avlistinfo?aid='
    + encodeURIComponent(qid) + '&page=1&size=' + Math.max(ep, 3), h);
  const dd = (av && av.data) || {};
  const eps = dd.epsodelist || dd.eps || [];
  if (!eps.length) return [];
  const tv = String((eps[Math.min(ep, eps.length) - 1] || {}).tvId || '');
  if (!tv) return [];
  const pages = await Promise.all([0, 1, 2, 3, 4].map(async (i) => {
    const u = 'https://cmts.iqiyi.com/bullet/' + tv.slice(-4, -2) + '/' + tv.slice(-2)
      + '/' + tv + '_300_' + i + '.z';
    try {
      const r = await fetch(u, { headers: h });
      if (!r.ok) return [];
      const buf = await r.arrayBuffer();
      const xml = await inflate(buf);
      if (!xml) return [];
      const out = [];
      const re = /<content>([^<]*)<\/content>[\s\S]*?<showTime>([^<]*)<\/showTime>/g;
      let m;
      while ((m = re.exec(xml))) {
        const txt = m[1].trim();
        if (txt) out.push([Number(m[2]) || 0, txt]);
      }
      return out;
    } catch (e) { return []; }
  }));
  const rows = [].concat(...pages);
  rows.sort((a, b) => a[0] - b[0]);
  return rows;
}

// ---------------- B站 ----------------
async function biliXMLByBvid(bvid) {
  const h = { 'User-Agent': UA_PC, Referer: 'https://www.bilibili.com/' };
  const j = await jget('https://api.bilibili.com/x/web-interface/view?bvid=' + encodeURIComponent(bvid), h);
  const cid = j && j.data && j.data.cid;
  if (!cid) return '';
  return biliXMLByCid(cid);
}

async function biliXMLByCid(cid) {
  const h = { 'User-Agent': UA_PC, Referer: 'https://www.bilibili.com/' };
  try {
    const r = await fetch('https://comment.bilibili.com/' + encodeURIComponent(cid) + '.xml',
      { headers: h });
    if (!r.ok) return '';
    const t = await r.text();
    return t && t.includes('<d p=') ? t : '';
  } catch (e) { return ''; }
}

// ---------------- 入口 ----------------
async function handle(url, env) {
  const p = url.pathname.replace(/\/+$/, '') || '/';
  const q = url.searchParams;

  let pp = p;
  if (pp.indexOf('/87654321/') === 0) pp = pp.slice('/87654321'.length);

  if (pp.indexOf('/api/v2/') === 0) {
    const base = (env && env.DM3_BASE) || 'https://dm.66608880.xyz/87654321';
    const u = base.replace(/\/+$/, '') + pp + (url.search || '');
    try {
      const r = await fetch(u, {
        headers: { 'User-Agent': UA_PC, Accept: 'application/json,text/xml,*/*' },
      });
      const t = await r.text();
      const ct = pp.indexOf('comment') >= 0
        ? 'application/xml; charset=utf-8'
        : 'application/json; charset=utf-8';
      return new Response(t, { status: r.status, headers: { 'Content-Type': ct, ...CORS } });
    } catch (e) {
      return new Response('dm3 upstream error', { status: 502, headers: CORS });
    }
  }

  if (p === '/' || p === '/status') {
    return new Response(JSON.stringify({
      ok: true,
      name: 'dmk 自建弹幕库',
      routes: ['/tx?v=<vid>', '/iq?name=&ep=1', '/bl?cid=<cid>', '/bl?bvid=<BV>',
        '/xml?u=<encoded>', '/yk?iid=<videoId>'],
      note: '优酷官方接口受阿里风控(x5sec)，本 Worker 不接',
    }, null, 2), { headers: { 'Content-Type': 'application/json; charset=utf-8', ...CORS } });
  }

  if (p === '/tx') {
    const vid = (q.get('v') || '').trim();
    if (!vid) return new Response('missing v', { status: 400, headers: CORS });
    const rows = await txRows(vid);
    return new Response(toXML(rows, vid), { headers: { 'Content-Type': 'application/xml; charset=utf-8', ...CORS } });
  }

  if (p === '/iq') {
    const name = (q.get('name') || '').trim();
    const ep = q.get('ep') || '1';
    if (!name) return new Response('missing name', { status: 400, headers: CORS });
    const rows = await iqRows(name, ep);
    return new Response(toXML(rows, name + '#' + ep), { headers: { 'Content-Type': 'application/xml; charset=utf-8', ...CORS } });
  }

  if (p === '/bl') {
    const cid = (q.get('cid') || '').trim();
    const bvid = (q.get('bvid') || '').trim();
    let xml = '';
    if (cid) xml = await biliXMLByCid(cid);
    else if (bvid) xml = await biliXMLByBvid(bvid);
    if (!xml) return new Response('no danmaku', { status: 404, headers: CORS });
    return new Response(xml, { headers: { 'Content-Type': 'application/xml; charset=utf-8', ...CORS } });
  }

  if (p === '/xml') {
    const u = q.get('u') || '';
    if (!/^https?:\/\//.test(u)) return new Response('bad u', { status: 400, headers: CORS });
    try {
      const r = await fetch(u, { headers: { 'User-Agent': UA_PC, Referer: 'https://www.bilibili.com/' } });
      const t = await r.text();
      return new Response(t, { status: r.status, headers: { 'Content-Type': 'application/xml; charset=utf-8', ...CORS } });
    } catch (e) {
      return new Response('upstream error', { status: 502, headers: CORS });
    }
  }

  if (p === '/yk') {
    return new Response('Youku danmaku is behind Alibaba risk control (x5sec); '
      + 'need browser cookie. See /status.', { status: 501, headers: { 'Content-Type': 'text/plain; charset=utf-8', ...CORS } });
  }

  return new Response('not found', { status: 404, headers: CORS });
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    // 边缘缓存：同一 URL 1 小时内只打一次上游
    const cache = caches.default;
    let res = await cache.match(url.toString());
    if (res) return res;
    res = await handle(url, env);
    if (res.status === 200 && request.method === 'GET') {
      res = new Response(res.body, res);
      res.headers.set('Cache-Control', 'public, max-age=3600');
      ctx.waitUntil(cache.put(url.toString(), res.clone()));
    }
    return res;
  },
};

// 本地自检用（node 里 import 后可调用）
globalThis.__dmk = { txRows, iqRows, biliXMLByCid, toXML };
