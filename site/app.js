/* STV Magazine 화면 */
'use strict';

const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const WD = '일월화수목금토';
const DATA = 'data/';
const PAGE = 150;
const LANG = { vi: 'VI', zh: 'ZH', en: 'EN', ja: 'JA' };

const S = {
  index: null, companies: [], byId: {}, tree: null, nodes: {}, types: [], typeLabel: {},
  items: [], loadedMonths: new Set(), allLoaded: false,
  view: { kind: 'all', id: null },          // all | node | company
  open: new Set(), tab: 'all', typeOn: new Set(), period: 90, sort: 'new', q: '',
  selected: null, cardCo: null, cardTab: 'info', limit: PAGE, filtered: [],
};

/* ---------- 데이터 ---------- */
async function getJSON(p, bust = true) {
  const v = bust && S.index ? encodeURIComponent(S.index.run_at) : Date.now();
  const r = await fetch(`${DATA}${p}?v=${v}`, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${p}: ${r.status}`);
  return r.json();
}
const addDays = (iso, n) => { const d = new Date(iso + 'T00:00:00+09:00'); d.setDate(d.getDate() + n); return kstDate(d); };
const kstDate = d => new Date(d.getTime() + 9 * 3600e3).toISOString().slice(0, 10);

async function ensureMonths(all) {
  if (S.allLoaded) return;
  const from = addDays(S.index.run_date, -95).slice(0, 7);
  const need = (S.index.months || []).filter(m => !S.loadedMonths.has(m.month) && (all || m.month >= from));
  if (need.length) {
    setSync('불러오는 중…');
    const arrs = await Promise.all(need.map(m => getJSON(m.file)));
    need.forEach(m => S.loadedMonths.add(m.month));
    arrs.forEach(a => S.items.push(...a));
    S.items.sort((a, b) => b.published.localeCompare(a.published));
    setSyncDone();
  }
  if (all) S.allLoaded = true;
}

function indexTree() {
  const walk = (node, parent) => {
    S.nodes[node.id] = node; node.parent = parent;
    (node.groups || []).forEach(g => walk(g, node));
    (node.children || []).forEach(g => walk(g, node));
  };
  S.tree.sections.forEach(s => walk(s, null));
}
function nodeCompanies(node, acc = new Set()) {
  (node.companies || []).forEach(c => acc.add(c));
  (node.groups || []).forEach(g => nodeCompanies(g, acc));
  (node.children || []).forEach(g => nodeCompanies(g, acc));
  return acc;
}

/* ---------- 필터 ---------- */
const isNew = it => it.first_seen === S.index.run_date;
const coName = id => S.byId[id]?.name || id;
const isComp = id => S.byId[id]?.segment === '경쟁사';

function tokens() { return S.q.trim().toLowerCase().split(/\s+/).filter(Boolean); }
function hay(it) {
  if (!it._hay) {
    it._hay = [it.title, it.title_orig, it.source, S.typeLabel[it.type],
      ...(it.company_ids || []).map(coName), ...(it.related || []).map(r => r.title)].join(' ').toLowerCase();
  }
  return it._hay;
}

function viewCompanies() {
  if (S.view.kind === 'company') return new Set([S.view.id]);
  if (S.view.kind === 'node') return nodeCompanies(S.nodes[S.view.id]);
  return null;
}

function applyFilter() {
  const cos = viewCompanies();
  const tk = tokens();
  const cutoff = (!tk.length && S.period) ? addDays(S.index.run_date, -(S.period - 1)) : null;
  let out = S.items.filter(it => {
    if (cutoff && it.published.slice(0, 10) < cutoff) return false;
    if (cos && !it.company_ids.some(c => cos.has(c))) return false;
    if (S.tab === 'new' && !isNew(it)) return false;
    if (S.typeOn.size && !S.typeOn.has(it.type)) return false;
    if (tk.length) { const h = hay(it); if (!tk.every(t => h.includes(t))) return false; }
    return true;
  });
  if (S.sort === 'company') {
    out = out.slice().sort((a, b) => coName(a.company_ids[0]).localeCompare(coName(b.company_ids[0]), 'ko') || b.published.localeCompare(a.published));
  }
  S.filtered = out;
}

/* ---------- 렌더: 사이드바 ---------- */
function counts(ids) {
  const cutoff = addDays(S.index.run_date, -89);
  let total = 0, fresh = 0;
  for (const it of S.items) {
    if (it.published.slice(0, 10) < cutoff) continue;
    if (ids && !it.company_ids.some(c => ids.has(c))) continue;
    total++; if (isNew(it)) fresh++;
  }
  return { total, fresh };
}

function renderSide() {
  const el = $('#side');
  const all = counts(null);
  let h = `<div class="nav ${S.view.kind === 'all' ? 'on' : ''}" data-act="all">▤ 전체 피드
      ${all.fresh ? `<span class="cnt new" title="오늘 신규">${all.fresh}</span>` : `<span class="cnt">${all.total}</span>`}</div>`;
  for (const sec of S.tree.sections) {
    const c = counts(nodeCompanies(sec));
    h += `<div class="sec ${S.view.kind === 'node' && S.view.id === sec.id ? 'on' : ''}" data-act="node" data-id="${sec.id}"><span>${esc(sec.title)}</span><span>${c.fresh ? `<b style="color:var(--new)">${c.fresh}</b> · ` : ''}${c.total}</span></div>`;
    for (const g of sec.groups) h += renderGroup(g, false);
  }
  el.innerHTML = h;
}

function renderGroup(g, sub) {
  const open = S.open.has(g.id);
  const ids = nodeCompanies(g);
  const c = counts(ids);
  let h = `<div class="grp ${sub ? 'sub' : ''} ${open ? 'open' : ''} ${S.view.kind === 'node' && S.view.id === g.id ? 'on' : ''}" data-act="node" data-id="${g.id}">
      <span class="car" data-act="toggle" data-id="${g.id}">▶</span>${esc(g.title)}<span class="cnt">${c.fresh ? `<b style="color:var(--new)">${c.fresh}</b> · ` : ''}${c.total}</span></div>
    <div class="grp-body ${open ? 'open' : ''}">`;
  for (const id of g.companies || []) {
    const co = S.byId[id]; if (!co) continue;
    const cc = counts(new Set([id]));
    h += `<div class="co ${S.view.kind === 'company' && S.view.id === id ? 'on' : ''}" data-act="company" data-id="${id}">
        ${esc(co.name)}${co.status === '추정' ? '<span class="est" title="법인 특정이 추정 단계">추정</span>' : ''}
        ${cc.fresh ? `<span class="n">${cc.fresh}</span>` : ''}</div>`;
  }
  for (const ch of g.children || []) h += renderGroup(ch, true);
  return h + '</div>';
}

/* ---------- 렌더: 피드 ---------- */
function viewTitle() {
  if (S.view.kind === 'company') return S.byId[S.view.id]?.name || '';
  if (S.view.kind === 'node') {
    const n = S.nodes[S.view.id]; const p = n.parent;
    return p ? `${p.title} › ${n.title}` : n.title;
  }
  return '전체 피드';
}

function renderHead() {
  $('#feedTitle').textContent = viewTitle();
  const tk = tokens();
  const base = S.filtered.length;
  const fresh = S.filtered.filter(isNew).length;
  let sub = `${base.toLocaleString()}건`;
  if (tk.length) sub += ` · "${esc(S.q.trim())}" 검색 결과 (전체 기간)`;
  else sub += S.period ? ` · 최근 ${S.period}일` : ' · 전체 기간';
  if (fresh) sub += ` · 오늘 신규 <b style="color:var(--new)">${fresh}</b>건`;
  $('#feedSub').innerHTML = sub;

  // 탭
  const tabNew = S.items.filter(isNew).length;
  $('#tabs').innerHTML = [['all', '전체'], ['new', `오늘 신규<em>${tabNew}</em>`]]
    .map(([k, l]) => `<button class="tab ${S.tab === k ? 'on' : ''}" data-tab="${k}">${l}</button>`).join('');

  // 유형 칩
  $('#chips').innerHTML = `<button class="chip ${S.typeOn.size ? '' : 'on'}" data-type="">전체</button>` +
    S.types.map(t => `<button class="chip ${S.typeOn.has(t.id) ? 'on' : ''}" data-type="${t.id}"><i class="d" style="background:var(--t-${t.id})"></i>${esc(t.label)}</button>`).join('');
}

function hl(text) {
  let s = esc(text);
  for (const t of tokens()) {
    const re = new RegExp(esc(t).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
    s = s.replace(re, m => `<mark>${m}</mark>`);
  }
  return s;
}

function dayLabel(d) {
  const local = new Date(d + 'T12:00:00+09:00');
  const w = WD[local.getUTCDay()];
  let rel = '';
  if (d === S.index.run_date) rel = ' · 오늘';
  else if (d === addDays(S.index.run_date, -1)) rel = ' · 어제';
  return `${local.getUTCMonth() + 1}월 ${local.getUTCDate()}일 (${w})${rel}`;
}

function typeTag(t) {
  if (!t) return '';
  return `<span class="tag" style="color:var(--t-${t});background:var(--b-${t})">${esc(S.typeLabel[t] || t)}</span>`;
}

function itemHTML(it) {
  const ids = it.company_ids || [];
  const first = ids[0];
  const nm = coName(first) + (ids.length > 1 ? ` 외 ${ids.length - 1}` : '');
  const t = it.published.slice(11, 16);
  const rel = (it.related || []).length;
  return `<div class="item ${isNew(it) ? 'is-new' : ''} ${S.selected === it.id ? 'active' : ''}" data-id="${it.id}">
    <span class="dot ${isNew(it) ? '' : 'off'}" title="${isNew(it) ? '오늘 업데이트에서 새로 추가' : ''}"></span>
    <div>
      <div class="meta"><span class="cname ${isComp(first) ? 'comp' : ''}">${hl(nm)}</span>${typeTag(it.type)}${LANG[it.lang] ? `<span class="lang">${LANG[it.lang]}</span>` : ''}</div>
      <div class="ttl">${hl(it.title)}</div>
      <div class="src"><b>${hl(it.source)}</b>${rel ? `<span class="grp-badge">같은 소식 ${rel + 1}건</span>` : ''}</div>
    </div>
    <div class="time">${t}</div></div>`;
}

function renderList() {
  const el = $('#list');
  if (!S.filtered.length) {
    el.innerHTML = `<div class="empty">${S.items.length ? '조건에 맞는 소식이 없습니다.<br>기간을 늘리거나 필터를 해제해 보세요.' : '아직 수집된 소식이 없습니다.<br>매일 오전 6시 30분에 수집되어 8시 전에 업데이트됩니다.'}</div>`;
    return;
  }
  const rows = S.filtered.slice(0, S.limit);
  let h = '', cur = null;
  const byDay = S.sort === 'new';
  if (!byDay) h += `<div class="day">업체명순</div>`;
  for (const it of rows) {
    const d = it.published.slice(0, 10);
    if (byDay && d !== cur) {
      cur = d;
      const n = S.filtered.filter(x => x.published.startsWith(d)).length;
      h += `<div class="day">${dayLabel(d)}<span>${n}건</span></div>`;
    }
    h += itemHTML(it);
  }
  if (S.filtered.length > S.limit) h += `<button class="btn more" data-act="more">더 보기 (${(S.filtered.length - S.limit).toLocaleString()}건 남음)</button>`;
  el.innerHTML = h;
}

/* ---------- 렌더: 상세 ---------- */
const eok = v => (v == null ? '-' : (v / 1e8).toLocaleString('ko-KR', { maximumFractionDigits: 0 }));

function companyCard(id) {
  const co = S.byId[id];
  if (!co) return '';
  const comp = co.segment === '경쟁사';
  const mk = co.stock_code ? `${co.market} ${co.stock_code}` : (co.market || (co.listed_text && co.listed_text !== '-' ? co.listed_text : '비상장'));
  const pos = comp ? [co.region, co.nationality].filter(Boolean).join(' · ') : co.position;
  const recent = counts(new Set([id])).total;
  let body = '';
  if (S.cardTab === 'info') {
    const kv = [['정식 법인명', co.legal_name], ['설립', co.founded], ['본사 · 소재지', co.hq], ['해외 · 생산 거점', co.overseas]]
      .filter(([, v]) => v && v !== '-')
      .map(([k, v]) => `<div><span>${k}</span><b>${esc(v)}</b></div>`).join('');
    body = `<div class="kv">${kv}
      ${co.business && co.business !== '-' ? `<div class="wide"><span>주요 사업</span><b>${esc(co.business)}</b></div>` : ''}
      ${co.homepage ? `<div class="wide"><span>홈페이지</span><b><a href="${esc(co.homepage)}" target="_blank" rel="noopener noreferrer">${esc(co.homepage.replace(/^https?:\/\//, ''))}</a></b></div>` : ''}
      <div class="wide"><span>최근 90일 소식</span><b>${recent}건</b></div></div>`;
  } else if (S.cardTab === 'fin') {
    const f = co.finance;
    if (f && f.accounts) {
      const rows = [['매출액', 'revenue'], ['영업이익', 'op_income'], ['당기순이익', 'net_income'], ['자산총계', 'assets'], ['부채총계', 'liabilities'], ['자본총계', 'equity']]
        .filter(([, k]) => f.accounts[k])
        .map(([l, k]) => { const a = f.accounts[k]; return `<tr><td>${l}</td><td>${eok(a.prev2)}</td><td>${eok(a.prev)}</td><td><b>${eok(a.cur)}</b></td></tr>`; }).join('');
      const fs = Object.values(f.accounts)[0]?.fs === 'CFS' ? '연결' : '별도';
      body = `<table class="fin"><tr><th>(억원)</th><th>${f.year - 2}</th><th>${f.year - 1}</th><th>${f.year}</th></tr>${rows}</table>
        <div class="note">출처: DART 사업보고서 주요계정 (${fs} 기준)</div>`;
    } else {
      body = `<div class="kv">${co.finance_note && co.finance_note !== '-' ? `<div class="wide"><span>공개 자료 기준 규모</span><b>${esc(co.finance_note)}</b></div>` : ''}</div>
        <div class="note">DART 재무 데이터가 없는 회사입니다(비상장·소규모·해외 법인 등).${co.finance_note && co.finance_note !== '-' ? ' 위 수치는 공개 기사·자료 기준 요약입니다.' : ''}</div>`;
    }
  } else {
    body = `<div class="note" style="padding:14px 0">특허 정보는 준비 중입니다. (KIPRIS 연동 후 출원·등록 현황이 표시됩니다)</div>`;
  }
  return `<div class="ccard">
    <div class="crow"><div class="cav">${esc(co.name.replace(/[()（）\s]/g, '').slice(0, 2))}</div>
      <div style="min-width:0"><h3>${esc(co.name)}<span class="badge">${comp ? '경쟁사' : 'SCM'}</span><span class="badge">${esc(mk)}</span>${co.status === '추정' ? '<span class="badge est">추정</span>' : ''}</h3>
      <div class="cpos">${esc(pos)}</div></div></div>
    <div class="ctabs">${[['info', '개요'], ['fin', '재무'], ['pat', '특허']].map(([k, l]) => `<button class="ctab ${S.cardTab === k ? 'on' : ''}" data-ctab="${k}">${l}</button>`).join('')}
      ${S.view.kind === 'company' && S.view.id === id ? '' : `<button class="ctab" data-act="company" data-id="${id}" style="margin-left:auto;color:var(--navy)">이 업체 소식만 보기 ›</button>`}</div>
    ${body}</div>`;
}

function renderDetail() {
  const el = $('#detail');
  const it = S.selected && S.items.find(x => x.id === S.selected);
  const coId = S.cardCo || (it && it.company_ids[0]) || (S.view.kind === 'company' ? S.view.id : null);
  if (!it && !coId) { el.innerHTML = '<div class="detail-empty">왼쪽 목록에서 소식을 선택하세요.</div>'; return; }
  let h = `<button class="btn small back" data-act="close">‹ 목록으로</button>`;
  if (coId) h += companyCard(coId);
  if (it) {
    const d = it.published;
    const date = `${d.slice(0, 4)}.${d.slice(5, 7)}.${d.slice(8, 10)} ${d.slice(11, 16)}`;
    const isDart = it.kind === 'disclosure';
    h += `<div class="art">
      <div class="meta">${typeTag(it.type)}${isNew(it) ? '<span class="tag" style="color:#fff;background:var(--new)">신규</span>' : ''}${LANG[it.lang] ? `<span class="lang">${LANG[it.lang]} → 한국어 번역</span>` : ''}</div>
      <h1>${hl(it.title)}</h1>
      ${it.lang !== 'ko' && it.title_orig && it.title_orig !== it.title ? `<div class="orig">원문 제목: ${esc(it.title_orig)}</div>` : ''}
      <div class="by"><span>${esc(it.source)}</span><span>${date}</span>${it.filer ? `<span>제출인 ${esc(it.filer)}</span>` : ''}</div>
      <div class="acts">
        <a class="btn primary" href="${esc(it.link)}" target="_blank" rel="noopener noreferrer">${isDart ? 'DART 공시 보기' : '원문 기사 보기'} ↗</a>
        <button class="btn" data-act="copy">링크 복사</button>
      </div>
      <div class="box"><h4>관련 업체</h4><div class="chiprow">${it.company_ids.map(c => `<button class="chip ${coId === c ? 'on' : ''}" data-act="card" data-id="${c}">${esc(coName(c))}</button>`).join('')}</div></div>
      ${(it.related || []).length ? `<div class="box"><h4>같은 소식을 다룬 다른 기사 ${(it.related || []).length}건</h4><div class="rel">
        ${it.related.map(r => `<a href="${esc(r.link)}" target="_blank" rel="noopener noreferrer"><span>${esc(r.title)}</span><span style="white-space:nowrap">${esc(r.source)} · ${r.published.slice(5, 10).replace('-', '/')}</span></a>`).join('')}</div></div>` : ''}
      <div class="note" style="margin-top:22px">STV Magazine은 제목·매체·링크만 제공합니다. 기사 본문은 원문 매체에서 확인하세요.${it.type_source === 'ai' ? ' 유형은 AI가 분류했습니다.' : ''}</div>
    </div>`;
  }
  el.innerHTML = h;
}

/* ---------- 기타 ---------- */
let syncText = '';
function setSync(t, warn) { const s = $('#sync'); s.classList.toggle('warn', !!warn); s.querySelector('span').textContent = t; }
function setSyncDone() { setSync(syncText, (S.index.errors || []).length > 0); }

async function renderBriefing() {
  const el = $('#briefing');
  if (!S.index.briefing) { el.innerHTML = ''; return; }
  try {
    const b = await getJSON(S.index.briefing);
    if (!b.text) { el.innerHTML = ''; return; }
    el.innerHTML = `<details class="brief"><summary>오늘의 브리핑 · ${esc(b.date.slice(5).replace('-', '/'))}<span class="ai">AI 요약 · 제목 기준</span></summary><div style="margin-top:6px">${esc(b.text)}</div></details>`;
  } catch { el.innerHTML = ''; }
}

function renderFoot() {
  const i = S.index;
  const errs = (i.errors || []).length;
  $('#foot').innerHTML = `<span>마지막 업데이트 ${esc(i.run_at.slice(0, 16).replace('T', ' '))} KST</span>
    <span>누적 ${Number(i.total || 0).toLocaleString()}건</span><span>업체 ${S.companies.length}개</span>
    <span>출처: Google 뉴스 · DART (제목·링크만 제공)</span>
    ${errs ? `<span class="warn">일부 수집 실패 ${errs}건 (다음 업데이트에서 재시도)</span>` : ''}`;
}

function toast(t) {
  let el = $('.toast'); if (!el) { el = document.createElement('div'); el.className = 'toast'; document.body.appendChild(el); }
  el.textContent = t; el.classList.add('show'); clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove('show'), 1600);
}

function exportXlsx() {
  const rows = [['날짜', '시간', '업체', '구분', '유형', '제목', '원문 제목', '매체', '원문 링크', '같은 소식 기사 수', '신규']];
  for (const it of S.filtered) {
    const segs = [...new Set(it.company_ids.map(c => (isComp(c) ? '경쟁사' : 'SCM')))].join('/');
    rows.push([it.published.slice(0, 10), it.published.slice(11, 16), it.company_ids.map(coName).join(', '), segs,
      S.typeLabel[it.type] || '', it.title, it.lang !== 'ko' ? it.title_orig : '', it.source,
      { text: '열기', url: it.link }, (it.related || []).length + 1, isNew(it) ? 'Y' : '']);
  }
  const blob = MiniXLSX.build(rows, { sheetName: 'STV Magazine', widths: [11, 6, 18, 8, 9, 70, 40, 16, 8, 9, 5] });
  const name = viewTitle().replace(/[\\/:*?"<>|›]/g, '_').replace(/\s+/g, '');
  MiniXLSX.download(blob, `STV_${name}_${S.index.run_date}.xlsx`);
  toast(`${S.filtered.length.toLocaleString()}건을 엑셀로 내보냈습니다`);
}

function refresh({ keepScroll = false } = {}) {
  applyFilter();
  renderSide(); renderHead(); renderList(); renderDetail();
  if (!keepScroll) $('#list').scrollTop = 0;
}

function closeMobile() { $('#side').classList.remove('open'); $('#scrim').classList.remove('open'); }

async function setView(kind, id) {
  S.view = { kind, id }; S.limit = PAGE; S.selected = null;
  S.cardCo = kind === 'company' ? id : null; S.cardTab = 'info';
  if (kind === 'node') { let n = S.nodes[id]; while (n) { S.open.add(n.id); n = n.parent; } }
  closeMobile();
  $('#detail').classList.remove('open');
  refresh();
}

/* ---------- 이벤트 ---------- */
function bind() {
  $('#side').addEventListener('click', e => {
    const t = e.target.closest('[data-act]'); if (!t) return;
    const act = t.dataset.act, id = t.dataset.id;
    if (act === 'toggle') { e.stopPropagation(); S.open.has(id) ? S.open.delete(id) : S.open.add(id); renderSide(); return; }
    if (act === 'all') setView('all', null);
    else if (act === 'node') setView('node', id);
    else if (act === 'company') setView('company', id);
  });

  $('#list').addEventListener('click', e => {
    if (e.target.closest('[data-act="more"]')) { S.limit += PAGE; renderList(); return; }
    const row = e.target.closest('.item'); if (!row) return;
    S.selected = row.dataset.id; S.cardCo = S.view.kind === 'company' ? S.view.id : null; S.cardTab = 'info';
    document.querySelectorAll('.item.active').forEach(x => x.classList.remove('active'));
    row.classList.add('active');
    renderDetail(); $('#detail').scrollTop = 0; $('#detail').classList.add('open');
  });

  $('#detail').addEventListener('click', async e => {
    const tab = e.target.closest('[data-ctab]');
    if (tab) { S.cardTab = tab.dataset.ctab; renderDetail(); return; }
    const t = e.target.closest('[data-act]'); if (!t) return;
    const act = t.dataset.act;
    if (act === 'close') $('#detail').classList.remove('open');
    else if (act === 'card') { S.cardCo = t.dataset.id; renderDetail(); }
    else if (act === 'company') { $('#detail').classList.remove('open'); await setView('company', t.dataset.id); }
    else if (act === 'copy') {
      const it = S.items.find(x => x.id === S.selected);
      try { await navigator.clipboard.writeText(`${it.title}\n${it.link}`); toast('제목과 링크를 복사했습니다'); } catch { toast('복사할 수 없습니다'); }
    }
  });

  $('#tabs').addEventListener('click', e => { const b = e.target.closest('[data-tab]'); if (!b) return; S.tab = b.dataset.tab; S.limit = PAGE; refresh(); });
  $('#chips').addEventListener('click', e => {
    const b = e.target.closest('[data-type]'); if (!b) return;
    const t = b.dataset.type;
    if (!t) S.typeOn.clear(); else S.typeOn.has(t) ? S.typeOn.delete(t) : S.typeOn.add(t);
    S.limit = PAGE; refresh();
  });
  $('#period').addEventListener('change', async e => {
    S.period = Number(e.target.value); S.limit = PAGE;
    if (S.period === 0 || S.period > 90) await ensureMonths(true);
    refresh();
  });
  $('#sort').addEventListener('change', e => { S.sort = e.target.value; refresh(); });

  let timer;
  $('#q').addEventListener('input', e => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      S.q = e.target.value; S.limit = PAGE;
      if (tokens().length) await ensureMonths(true);
      refresh();
    }, 220);
  });
  document.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); $('#q').focus(); $('#q').select(); }
    if (e.key === 'Escape') { $('#detail').classList.remove('open'); closeMobile(); }
  });
  $('#btnExport').addEventListener('click', exportXlsx);
  $('#btnExportM').addEventListener('click', exportXlsx);
  $('#btnMenu').addEventListener('click', () => { $('#side').classList.toggle('open'); $('#scrim').classList.toggle('open'); });
  $('#scrim').addEventListener('click', closeMobile);
}

/* ---------- 시작 ---------- */
async function init() {
  bind();
  try {
    S.index = await getJSON('index.json', false);
    const [cos, tree, st] = await Promise.all([getJSON('companies.json'), getJSON('tree.json'), getJSON('settings.public.json')]);
    S.companies = cos; S.byId = Object.fromEntries(cos.map(c => [c.id, c]));
    S.tree = tree; indexTree();
    S.types = st.types; S.typeLabel = Object.fromEntries(st.types.map(t => [t.id, t.label]));
    S.period = st.display_default_days || 90;
    S.tree.sections.forEach(s => s.groups.forEach(g => S.open.add(g.id)));
    const d = S.index.run_at;
    syncText = `${Number(d.slice(5, 7))}월 ${Number(d.slice(8, 10))}일 ${d.slice(11, 16)} 업데이트`;
    await ensureMonths(false);
    setSyncDone();
    renderFoot();
    renderBriefing();
    refresh();
  } catch (err) {
    console.error(err);
    setSync('데이터를 불러오지 못했습니다', true);
    $('#list').innerHTML = '<div class="empty">아직 데이터가 없거나 불러오지 못했습니다.<br>첫 수집이 끝난 뒤 다시 열어 주세요.</div>';
  }
}
init();
