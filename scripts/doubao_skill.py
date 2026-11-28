#!/usr/bin/env python3
"""豆包「个人技能」管理（网页版，opencli 驱动）。

在已登录 doubao.com 的浏览器上，驱动「市场 → 管理 → 技能」视图：
  list    全量列出个人技能（名称/云端 id/描述）+ 推荐分组数量 + 顶部「技能 N」计数器
  check   核对个人技能是否都在本地技能仓库有源（--repo）
  delete  批量删除个人技能（--all / --names / --ids），逐个校验计数器 -1

定位原则：优先按云端 id 匹配（卡片 React props 里的 skill id），显示名重复时
（如两个都叫「会话交接」）按名字删会命中列表里靠前那张 → 直接拒绝并要求 --ids。

安全边界：仅操作「个人」分组；「豆包推荐」只读，永不触碰。
实测依据（2026-10-15）：118 个个人技能批量删除零失败，逐删计数器精确对账。
v2.2.0（2026-11-11）：delete 支持 --ids 优先按云端 id 定位；同名显示名拒绝按名字删；
list 输出 / 展示 id；删除后额外校验目标 id 已从列表消失。

v2.1.0（2026-10-28，opencli 2.x 适配）：剥掉 {"ok":..., "data":...} 返回信封；
原生点击因页面不可见被拒时自动回退页面内 JS 点击；后台标签页被节流时轮询等待
管理视图就绪（最长约 90s），不再一次超时就放弃。
v2.1.1（2026-10-28）：就绪判据改为「个人」分组出现（市场页空标题 section 不算），
并给空分组首次渲染 10s 宽限，避免把"未渲染"误判成"空分组"。
"""
import argparse
import difflib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

URL = "https://www.doubao.com/chat/skills"
DEFAULT_SESSION = "doubao-skills"

# ---------------------------------------------------------------- opencli IO

def log(msg):
    # 日志走 stderr：stdout 只留给 list --json 的结构化输出，避免混在一起没法解析
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def run(session, *args, timeout=90):
    p = subprocess.run(["opencli", "browser", *args, "--session", session],
                       capture_output=True, text=True, timeout=timeout)
    return p.stdout + "\n" + p.stderr


def jload(text):
    """解析 opencli 输出。opencli 2.x 把结果包在 {"ok":..., "data":...} 信封里，
    data 可能是对象、也可能是 JSON 字符串，两种都剥开后返回内层。"""
    i, j = text.find("{"), text.rfind("}")
    if i == -1 or j == -1:
        return None
    try:
        d = json.loads(text[i:j + 1])
    except Exception:
        return None
    if isinstance(d, dict) and "ok" in d and "data" in d:
        data = d["data"]
        if isinstance(data, str):
            try:
                return json.loads(data)
            except Exception:
                return {"raw": data}
        return data
    return d


def ev(session, js):
    return run(session, "eval", js)


def ev_json(session, js):
    return jload(ev(session, js))


# opencli 原生 click 需要页面可见；Chrome 最小化 / 锁屏 / 不在当前 Space 时报
# COMMAND_EXEC: Native input requires a visible browser page。此时回退到页面内
# element.click()（React onClick 照常触发，Radix 菜单 / 确认弹窗实测可用）。
_PROBE_FINDERS = {
    '[data-probe-role="doubao-manage-entry"]':
        "[...document.querySelectorAll('button')]"
        ".find(x => x.textContent.trim() === '管理' && x.getClientRects().length > 0)",
    '[data-probe-role="doubao-skill-tab"]':
        "[...document.querySelectorAll('button')]"
        ".find(x => /^技能\\s*\\d+$/.test((x.textContent || '').trim())"
        " && x.getClientRects().length > 0)",
}


def js_click(session, finder_expr):
    """在页面内点击 finder_expr 选中的元素（不依赖原生输入）。"""
    js = ("(() => { try { const el = " + finder_expr + "; "
          "if (!el) return JSON.stringify({clicked:false, why:'notfound'}); "
          "el.scrollIntoView({block:'center'}); "
          "el.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,cancelable:true,view:window})); "
          "el.dispatchEvent(new MouseEvent('mouseup',{bubbles:true,cancelable:true,view:window})); "
          "el.click(); "
          "return JSON.stringify({clicked:true, text:(el.innerText||'').trim().slice(0,40)}); "
          "} catch (e) { return JSON.stringify({clicked:false, err:String(e)}); } })()")
    d = jload(run(session, "eval", js))
    return bool(d and d.get("clicked"))


def click(session, target):
    d = jload(run(session, "click", target))
    if d and d.get("clicked") is True:
        return True
    finder = "document.querySelector(%s)" % json.dumps(target)
    if target in _PROBE_FINDERS:
        # 探针属性可能被页面重渲染抹掉，退回语义定位
        finder += " || (" + _PROBE_FINDERS[target] + ")"
    ok = js_click(session, finder)
    if ok:
        log(f"[fallback] JS 点击 {target}")
    return ok


def click_semantic(session, role, name):
    d = jload(run(session, "click", "--role", role, "--name", name))
    if d and d.get("clicked") is True:
        return True
    if role == "menuitem":
        finder = ("[...document.querySelectorAll('[role=\"menuitem\"]')]"
                  ".find(e => e.getClientRects().length > 0 && (e.innerText || '').includes(%s))"
                  % json.dumps(name))
    else:
        # 只在可见的确认弹窗里找按钮，避免误点页面上的其他同名按钮
        finder = ("(() => { const d = [...document.querySelectorAll('[role=dialog],[role=alertdialog]')]"
                  ".filter(x => x.getClientRects().length > 0)[0]; if (!d) return null;"
                  " return [...d.querySelectorAll('button')]"
                  ".find(b => (b.innerText || '').includes(%s)); })()" % json.dumps(name))
    ok = js_click(session, finder)
    if ok:
        log(f"[fallback] JS 点击 {role}/{name}")
    return ok


def press_escape(session):
    """关掉可能打开的菜单/弹窗。原生按键不可用时用页面内 keydown 兜底。"""
    run(session, "keys", "Escape")
    js = ("(() => { document.dispatchEvent(new KeyboardEvent('keydown',"
          "{key:'Escape', code:'Escape', bubbles:true, cancelable:true}));"
          " return JSON.stringify({ok:true}); })()")
    jload(run(session, "eval", js))


def click_viewmore(session, title):
    """点指定分组的「查看更多」。探针可能被重渲染抹掉，按分组标题语义兜底。"""
    target = '[data-probe-role="doubao-viewmore"]'
    d = jload(run(session, "click", target))
    if d and d.get("clicked") is True:
        return True
    finder = ("(() => { const s = [...document.querySelectorAll('section[class*=\"section-\"]')]"
              ".find(x => ((x.querySelector('h2') || {}).textContent || '').trim() === %s);"
              " if (!s) return null;"
              " return [...s.querySelectorAll('button')]"
              ".find(b => b.textContent.trim() === '查看更多' && b.getClientRects().length > 0); })()"
              % json.dumps(title))
    ok = js_click(session, "document.querySelector(%s) || (%s)" % (json.dumps(target), finder))
    if ok:
        log(f"[fallback] JS 点击 查看更多（{title}）")
    return ok


# ---------------------------------------------------------------- page JS
# 卡片/分组选择器用 [class*=] 前缀匹配（CSS module 哈希后缀会随发版变化）。

# 卡片上的云端身份（id / skillName）只在 React props 里，DOM 属性上没有。
# 显示名可能重复（如两个「会话交接」），删除/核对必须以 id 为准。
JS_META_FN = """  const metaOf = c => {
    let id = null, key = null;
    const pk = Object.keys(c).find(x => x.startsWith('__reactProps'));
    if (pk) {
      const SKIP = ['type', 'ref', 'key', '_owner', '_store', '_self', '_source'];
      const walk = (o, d) => {
        if (!o || typeof o !== 'object' || d > 10) return;
        const p = (o.props && typeof o.props === 'object') ? o.props : o;
        if (!key && typeof p.skillName === 'string') key = p.skillName;
        if (!id && p.item && p.item.id != null) id = String(p.item.id);
        if (!key && p.item && p.item.name) key = String(p.item.name);
        if (p.skill && p.skill.id != null && !id) id = String(p.skill.id);
        for (const k of Object.keys(p)) {
          if (SKIP.includes(k)) continue;
          const v = p[k];
          if (v && typeof v === 'object') walk(v, d + 1);
        }
      };
      walk(c[pk], 0);
    }
    return {id, key};
  };
"""

JS_STATE = """(() => {
  const secs = [...document.querySelectorAll('section[class*="section-"]')];
  const byTitle = t => secs.find(s => ((s.querySelector('h2')||{}).textContent||'').trim() === t);
  const cardsIn = s => {
    if (!s) return [];
    let els = [...s.querySelectorAll('[class*="managementCard-"]')];
    if (!els.length) els = [...s.querySelectorAll('[class*="gridItem-"]')];
    return els;
  };
  const personal = byTitle('个人');
  const rec = byTitle('豆包推荐');
  const pCards = cardsIn(personal);
""" + JS_META_FN + """
  let counter = null;
  for (const b of document.querySelectorAll('button')) {
    const m = (b.textContent||'').trim().match(/^技能\\s*(\\d+)$/);
    if (m) { counter = parseInt(m[1], 10); break; }
  }
  const hasViewMore = s => !!s && !![...s.querySelectorAll('button')]
      .find(b => b.textContent.trim()==='查看更多' && b.getClientRects().length>0);
  return JSON.stringify({
    sections: secs.map(s => ((s.querySelector('h2')||{}).textContent||'').trim()).filter(Boolean),
    personalCount: pCards.length,
    personalNames: pCards.map(c => (c.innerText||'').split('\\n')[0].trim()),
    personalDescs: pCards.map(c => ((c.innerText||'').split('\\n')[1]||'').trim().slice(0, 80)),
    personalIds: pCards.map(c => metaOf(c).id),
    personalKeys: pCards.map(c => metaOf(c).key),
    recCount: cardsIn(rec).length,
    hasMore: hasViewMore(personal),
    recHasMore: hasViewMore(rec),
    counter
  });
})()"""

# 定位策略：先按云端 id 精确匹配（同名不同技能不会误删），id 全不命中才退回
# 按显示名匹配（仅在调用方已确认该名字唯一时才会传 names）。
JS_CTX = """(() => {
  const ids = __IDS__;
  const names = __NAMES__;
  const secs = [...document.querySelectorAll('section[class*="section-"]')];
  const personal = secs.find(s => ((s.querySelector('h2')||{}).textContent||'').trim() === '个人');
  if (!personal) return JSON.stringify({status:'NO_SECTION'});
  let els = [...personal.querySelectorAll('[class*="managementCard-"]')];
  if (!els.length) els = [...personal.querySelectorAll('[class*="gridItem-"]')];
""" + JS_META_FN + """  let card = null, hit = null;
  if (ids.length) {
    for (const c of els) {
      const m = metaOf(c);
      if (m.id && ids.includes(m.id)) { card = c; hit = m; break; }
    }
  }
  if (!card && names.length) {
    for (const c of els) {
      const nm = (c.innerText||'').split('\\n')[0].trim();
      if (names.includes(nm)) { card = c; hit = Object.assign(metaOf(c), {byName: true}); break; }
    }
  }
  if (!card) return JSON.stringify({status:'NO_CARD'});
  card.scrollIntoView({block: 'center'});
  const r = card.getBoundingClientRect();
  if (r.top < 0 || r.bottom > window.innerHeight)
    return JSON.stringify({status:'OFFSCREEN', y: Math.round(r.top)});
  card.dispatchEvent(new MouseEvent('contextmenu', {bubbles:true, cancelable:true, view:window,
    clientX: Math.round(r.left+r.width/2), clientY: Math.round(r.top+r.height/2), button:2, buttons:2}));
  return JSON.stringify({status:'OK', name: (card.innerText||'').split('\\n')[0].trim(),
    id: hit && hit.id, key: hit && hit.key, byName: !!(hit && hit.byName)});
})()"""


def js_ctx(session, ids=None, names=None):
    """按 id（优先）或显示名定位卡片并打开右键菜单。"""
    js = (JS_CTX.replace("__IDS__", json.dumps(ids or []))
                .replace("__NAMES__", json.dumps(names or [])))
    return ev_json(session, js)

JS_DIALOG = """(() => {
  const ds = [...document.querySelectorAll('[role=dialog],[role=alertdialog]')]
    .filter(d => d.getClientRects().length>0);
  if (!ds.length) return JSON.stringify({open:false});
  const d = ds[0];
  const btns = [...d.querySelectorAll('button')].map(b => (b.innerText||'').trim());
  return JSON.stringify({open:true, text:(d.innerText||'').slice(0,60).replace(/\\n/g,'|'), buttons:btns});
})()"""


# ---------------------------------------------------------------- page flow

def read_state(session):
    return ev_json(session, JS_STATE)


def _view_ready(st):
    """管理视图就绪判据 = 出现「个人」分组。市场页的分类 section 没有 h2 文本
    （JS_STATE 已过滤空标题），只有「管理 → 技能」tab 才会渲染「个人」分组；
    不能只判断"有 section"——点了「管理」但没点「技能」tab 时会提前返回。"""
    return bool(st and "个人" in (st.get("sections") or []))


def wait_view(session, timeout_s):
    """等待技能管理视图就绪（「个人」分组出现）。"""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        st = read_state(session)
        if _view_ready(st):
            return st
        time.sleep(1.0)
    return None


def ensure_view(session):
    """打开技能页并进入「市场 → 管理 → 技能」视图。返回 state 或 None。

    v2.1.0：后台标签页会被 Chrome 节流，SPA 切换可能延迟几十秒；改为轮询到
    分组出现为止（最长约 90s），「管理 / 技能」两步点击带语义兜底并可重试。
    v2.1.1：就绪判据收紧为「个人」分组出现（市场页的空标题 section 不算）。
    """
    st = wait_view(session, 5)
    if st:
        return st
    run(session, "open", URL)
    st = wait_view(session, 15)
    if st:
        return st
    clicked_manage = clicked_tab = False
    deadline = time.time() + 90
    while time.time() < deadline:
        st = read_state(session)
        if _view_ready(st):
            return st
        if not clicked_tab and click(session, '[data-probe-role="doubao-skill-tab"]'):
            clicked_tab = True
            log("已点击「技能」tab")
        elif not clicked_manage and click(session, '[data-probe-role="doubao-manage-entry"]'):
            clicked_manage = True
            log("已点击「管理」")
        time.sleep(1.2)
    return wait_view(session, 60)


def load_all(session, title):
    """反复点「查看更多」直到该分组加载完（连续 3 次无按钮且数量稳定）。"""
    key_cnt = "personalCount" if title == "个人" else "recCount"
    key_has = "hasMore" if title == "个人" else "recHasMore"
    stale, last = 0, -1
    started = time.time()
    for _ in range(40):
        st = read_state(session)
        if st is None:
            time.sleep(1.5)
            st = read_state(session)
        if st is None:
            return None
        cnt = st[key_cnt]
        if cnt == last and not st[key_has]:
            # 分组刚渲染时卡片可能还没出来：0 个先给 10s 宽限，别把"未渲染"当"空分组"
            if cnt == 0 and time.time() - started < 10:
                last = cnt
                time.sleep(0.8)
                continue
            stale += 1
            if stale >= 3:
                return st
        else:
            stale = 0
        last = cnt
        if st[key_has]:
            click_viewmore(session, title)
            time.sleep(1.6)
        else:
            time.sleep(0.8)
    return read_state(session)


# ---------------------------------------------------------------- commands

def cmd_list(args, session):
    st = ensure_view(session)
    if st is None:
        log("无法进入技能管理视图（未登录 / 页面改版？）。排查：opencli browser state --session %s" % session)
        return 2
    st = load_all(session, "个人") or st
    if args.full:
        st = load_all(session, "豆包推荐") or st
    ids = st.get("personalIds") or [None] * len(st["personalNames"])
    keys = st.get("personalKeys") or [None] * len(st["personalNames"])
    if args.json_out:
        print(json.dumps({
            "personal": [{"name": n, "id": i, "key": k, "desc": d}
                         for n, i, k, d in zip(st["personalNames"], ids, keys, st["personalDescs"])],
            "recommended_count": st["recCount"],
            "recommended_fully_loaded": not st["recHasMore"],
            "counter": st["counter"],
        }, ensure_ascii=False, indent=1))
    else:
        log(f"个人技能 {st['personalCount']} 个:")
        for i, (n, sid, d) in enumerate(zip(st["personalNames"], ids, st["personalDescs"]), 1):
            print(f"  {i:3}. {n}  [{sid or '-'}]  —  {d}")
        rec_note = "" if args.full or not st["recHasMore"] else "（懒加载视图，未全量）"
        log(f"豆包推荐 {st['recCount']} 个{rec_note}（只读）| 顶部计数器: 技能 {st['counter']}")
    return 0


def kebab(s):
    return re.sub(r'[^a-z0-9]+', '-', s.strip().lower()).strip('-')


def cmd_check(args, session):
    st = ensure_view(session)
    if st is None:
        log("无法进入技能管理视图（未登录 / 页面改版？）")
        return 2
    st = load_all(session, "个人") or st
    repo = Path(args.repo).expanduser().resolve()
    if not repo.is_dir():
        log(f"仓库路径不存在: {repo}")
        return 2
    local = {p.name for p in repo.iterdir() if p.is_dir() and not p.name.startswith('.')}
    name_map = json.loads((Path(__file__).resolve().parent.parent / "references" / "name-map.json").read_text())
    if args.map:
        name_map.update(json.loads(Path(args.map).expanduser().read_text()))
    rows = []
    for n in st["personalNames"]:
        k = name_map.get(n) or kebab(n)
        ok = k in local and (repo / k / "SKILL.md").exists()
        rows.append({"name": n, "local": k, "ok": ok})
    good = [r for r in rows if r["ok"]]
    bad = [r for r in rows if not r["ok"]]
    if args.json_out:
        print(json.dumps({"total": len(rows), "matched": good, "unmatched": bad},
                         ensure_ascii=False, indent=1))
    else:
        log(f"个人技能 {len(rows)} 个：本地仓库有源 {len(good)} 个，未命中 {len(bad)} 个")
        for r in bad:
            print(f"  ⚠️ {r['name']}  (期待目录: {r['local']})")
    return 0 if not bad else 1


def _read_state_retry(session, tries=2, gap=2.0):
    st = read_state(session)
    for _ in range(tries - 1):
        if st is not None:
            break
        time.sleep(gap)
        st = read_state(session)
    return st


def dry_run(session, target):
    """对指定技能走完整删除流程，但在确认弹窗处取消 —— 不实际删除。"""
    tid, name = target.get("id"), target.get("name")
    label = f"{name}[{tid}]" if tid else name
    log(f"dry-run: 对 '{label}' 演示完整流程（弹窗后取消）")
    st0 = _read_state_retry(session)
    if st0 is None:
        log("dry-run FAIL: 状态读取失败")
        return 4
    res = js_ctx(session, ids=[tid] if tid else [], names=[] if tid else [name])
    if not res or res.get("status") != "OK":
        log(f"dry-run FAIL: 右键阶段 {res}")
        return 4
    time.sleep(0.35)
    if not click_semantic(session, "menuitem", "删除"):
        log("dry-run FAIL: 菜单项未命中")
        return 4
    time.sleep(0.6)
    dlg = ev_json(session, JS_DIALOG)
    if not dlg or not dlg.get("open"):
        log("dry-run FAIL: 确认弹窗未出现")
        return 4
    if not click_semantic(session, "button", "取消"):
        log("dry-run FAIL: 取消按钮未命中")
        return 4
    time.sleep(0.8)
    dlg2 = ev_json(session, JS_DIALOG)
    st2 = _read_state_retry(session)
    ok = (dlg2 is not None and not dlg2.get("open")) and st2 is not None and st2["counter"] == st0["counter"]
    log("dry-run " + ("OK（弹窗/取消流程通，未删除任何技能）" if ok else "FAIL: 取消后状态异常，请人工检查"))
    return 0 if ok else 4


def resolve_targets(st, args):
    """把 --all / --names / --ids 解析成删除目标列表 [{id,name,key}]。

    返回 (targets, code)：code=0 正常，code=2 表示显示名重复必须改用 --ids。
    显示名重复（如两个「会话交接」）时按名字删会命中列表里靠前那张，直接拒绝。
    """
    names = st["personalNames"]
    ids = st.get("personalIds") or [None] * len(names)
    keys = st.get("personalKeys") or [None] * len(names)

    if args.all:
        return [{"id": i, "name": n, "key": k} for i, n, k in zip(ids, names, keys)], 0
    if args.ids:
        want = [x.strip() for x in args.ids.split(",") if x.strip()]
        for x in [x for x in want if x not in ids]:
            log(f"列表中未找到该 id: {x}")
        return [{"id": x, "name": names[ids.index(x)], "key": keys[ids.index(x)]}
                for x in want if x in ids], 0
    want = [n.strip() for n in args.names.split(",") if n.strip()]
    for m in [n for n in want if n not in names]:
        close = difflib.get_close_matches(m, names, n=3, cutoff=0.4)
        hint = f"（相近: {close}）" if close else ""
        log(f"列表中未找到（需与页面名称完全一致）: {m}{hint}")
    dup = [n for n in want if names.count(n) > 1]
    if dup:
        for n in dup:
            cand = [f"{ids[i] or '?'}/{keys[i] or '?'}"
                    for i in range(len(names)) if names[i] == n]
            log(f"[ERR] 显示名「{n}」对应 {len(cand)} 个技能（id/目录名）: {', '.join(cand)}")
        log("为避免误删，显示名重复时必须改用 --ids 精确指定（可用 list --json 查 id）")
        return [], 2
    return [{"id": ids[names.index(n)], "name": n, "key": keys[names.index(n)]}
            for n in want if n in names], 0


def cmd_delete(args, session):
    st = ensure_view(session)
    if st is None:
        log("无法进入技能管理视图（未登录 / 页面改版？）。排查：opencli browser state --session %s" % session)
        return 2
    log(f"初始: 个人已加载 {st['personalCount']} | 推荐 {st['recCount']} | 计数器 {st['counter']}")
    st = load_all(session, "个人") or st
    targets, code = resolve_targets(st, args)
    if code != 0:
        return code
    if not targets:
        log("没有可删除的个人技能")
        return 0
    if args.dry_run:
        return dry_run(session, targets[0])
    log(f"开始删除 {len(targets)} 个个人技能（按 id 定位，逐个校验计数器 -1）")
    pending = [t for t in targets if t.get("id")]
    noid = [t for t in targets if not t.get("id")]
    if noid:
        log(f"[WARN] {len(noid)} 个目标读不到云端 id，只能按显示名删除: {[t['name'] for t in noid]}")
    deleted, misses = 0, 0
    cap = len(targets) * 2 + 10
    for i in range(1, cap + 1):
        if not pending and not noid:
            break
        cur = _read_state_retry(session)
        if cur is None:
            log("状态读取失败，中止（现场已保留）")
            return 3
        cur_ids = set(cur.get("personalIds") or [])
        alive = [t for t in pending if t.get("id") in cur_ids]
        if pending and not alive:
            if cur.get("hasMore"):
                click_viewmore(session, "个人")
                time.sleep(1.6)
                continue
            log(f"待删项均已不在列表中（视为已删）: {[t['name'] + '/' + str(t['id']) for t in pending]}")
            pending = []
        if not alive and not noid:
            break
        t = alive[0] if alive else noid[0]
        res = js_ctx(session, ids=[t["id"]] if t.get("id") else [],
                     names=[] if t.get("id") else [t["name"]])
        if not res or res.get("status") != "OK":
            misses += 1
            log(f"[{i}] WARN 右键目标未就绪: {res}  misses={misses}")
            press_escape(session)
            if misses >= 3:
                log("连续 3 次失败，中止（现场已保留）")
                return 3
            time.sleep(1.0)
            continue
        # 命中的卡片 id 必须与目标一致，否则说明定位错卡，立刻中止
        if t.get("id") and res.get("id") and res["id"] != t["id"]:
            log(f"[ERR] 命中卡片 id={res.get('id')} 与目标 id={t['id']} 不一致，中止（未删除）")
            press_escape(session)
            return 3
        if res.get("byName"):
            log("[WARN] 该目标无云端 id，已按显示名定位（前提：该名字唯一）")
        name = res["name"]
        time.sleep(0.35)
        if not click_semantic(session, "menuitem", "删除"):
            misses += 1
            log(f"[{i}] WARN '{name}[{t.get('id')}]' 菜单项未命中  misses={misses}")
            press_escape(session)
            if misses >= 3:
                log("连续 3 次失败，中止（现场已保留）")
                return 3
            time.sleep(1.0)
            continue
        time.sleep(0.35)
        if not click_semantic(session, "button", "删除"):
            misses += 1
            log(f"[{i}] WARN '{name}[{t.get('id')}]' 确认按钮未命中（弹窗未出现？）  misses={misses}")
            press_escape(session)
            if misses >= 3:
                log("连续 3 次失败，中止（现场已保留）")
                return 3
            time.sleep(1.0)
            continue
        time.sleep(0.9)
        after = _read_state_retry(session)
        after_ids = set(after.get("personalIds") or []) if after else set()
        gone = (t.get("id") not in after_ids) if t.get("id") else True
        if after is not None and after["counter"] == cur["counter"] - 1 and gone:
            deleted += 1
            misses = 0
            if t.get("id"):
                pending = [x for x in pending if x["id"] != t["id"]]
            else:
                noid = [x for x in noid if x["name"] != t["name"]]
            log(f"[{i}] deleted '{name}[{t.get('id')}]'  counter {cur['counter']}->{after['counter']}  "
                f"剩余待删 {len(pending) + len(noid)}")
        else:
            misses += 1
            ac = after["counter"] if after else None
            log(f"[{i}] WARN '{name}[{t.get('id')}]' 计数器 {cur['counter']}->{ac} gone={gone}（未生效）  misses={misses}")
            if misses >= 3:
                log("连续 3 次失败，中止（现场已保留）")
                return 3
    fin = _read_state_retry(session)
    if fin is not None:
        log(f"FINAL: 删除 {deleted} 个 | 计数器 -> {fin['counter']} | 个人剩余 {fin['personalCount']} | 推荐 {fin['recCount']}")
    return 0


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--session', default=DEFAULT_SESSION, help=f'opencli 浏览器会话名（默认 {DEFAULT_SESSION}）')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('list', help='全量列出个人技能')
    p.add_argument('--json', action='store_true', dest='json_out')
    p.add_argument('--full', action='store_true', help='推荐分组也全量加载')

    p = sub.add_parser('check', help='核对个人技能在本地仓库是否有源')
    p.add_argument('--repo', required=True, help='本地技能仓库路径（要求含 <name>/SKILL.md）')
    p.add_argument('--map', default=None, help='额外名称映射 JSON（显示名 -> 目录名）')
    p.add_argument('--json', action='store_true', dest='json_out')

    p = sub.add_parser('delete', help='批量删除个人技能')
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--all', action='store_true', help='删除全部个人技能')
    g.add_argument('--names', help='逗号分隔的技能名（与页面完全一致；同名多张会被拒绝，需改用 --ids）')
    g.add_argument('--ids', help='逗号分隔的云端技能 id（推荐；精确到单个技能，list --json 可查）')
    p.add_argument('--dry-run', action='store_true', help='走完整流程但在弹窗处取消，不实际删除')

    args = ap.parse_args()
    return {'list': cmd_list, 'check': cmd_check, 'delete': cmd_delete}[args.cmd](args, args.session)


if __name__ == '__main__':
    sys.exit(main())
