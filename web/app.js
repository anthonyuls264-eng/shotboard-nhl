(() => {
  'use strict';
  const DATA_ROOT = './data';
  const $ = (id) => document.getElementById(id);
  const text = (v) => String(v ?? '');
  const esc = (v) => text(v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const safeImg = (v) => /^https:\/\/[a-zA-Z0-9.\-/_%?=&]+$/.test(v || '') ? v : '';
  let db = null, filtered = [], selectedPlayer = null, playerDetail = null;
  const ui = { threshold: 3, period: 10, venue: 'ALL', team: 'ALL', query: '', sort: 'rate', watchOnly: false, includeInactive: false, limit: 45, detailSeason: '' };
  let favorites;
  try { favorites = new Set(JSON.parse(localStorage.getItem('shotboard-watchlist-v1') || '[]').map(String)); } catch { favorites = new Set(); }

  const round = (n, places=1) => Number.isFinite(n) ? n.toFixed(places) : '—';
  const average = (nums) => nums.length ? nums.reduce((a,b)=>a+b,0)/nums.length : null;
  const percent = (yes, total) => total ? Math.round(100 * yes / total) : null;
  const dateShort = (date) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date || '')) return '—';
    return new Intl.DateTimeFormat('en-US', {month:'short',day:'numeric',timeZone:'America/New_York'}).format(new Date(date + 'T12:00:00Z'));
  };
  const fullTime = (v) => {
    if (!v) return 'Not yet synced';
    const d = new Date(v);
    if (Number.isNaN(d.getTime())) return 'Unknown';
    return new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', month: 'short',day: 'numeric', hour: 'numeric', minute: '2-digit' }).format(d) + ' ET';
  };
  const teamFull = code => db?.teams?.[code]?.name || code || '—';
  const seasonLabel = (v) => text(v).length === 8 ? `${text(v).slice(0,4)}–${text(v).slice(6)}` : text(v);
  const imageHtml = (src, name) => safeImg(src)
    ? `<img class="headshot" loading="lazy" src="${esc(src)}" alt="" onerror="this.style.display='none'" />`
    : `<div class="headshot-placeholder" aria-hidden="true">${esc(name?.slice(0,1) || '?')}</div>`;
  const gamesFor = (p, opts=ui) => {
    const games = p.games || [];
    return games.filter(g=> opts.venue === 'ALL' || g.ha === opts.venue).slice(0, opts.period === 82 ? 100 : opts.period);
  };
  const stats = (g, threshold=ui.threshold) => {
    const nums = g.map(x=>Number(x.shots)).filter(Number.isFinite);
    const count = nums.length, hits = nums.filter(x=>x >= threshold).length;
    return {count,hits,rate:percent(hits,count),avg:average(nums),last:nums[0]};
  };
  const opponent = team => {
    const n = db?.teams?.[team]?.nextGame;
    if (!n?.opp) return null;
    const t = new Date(n.startUTC || '');
    if (!Number.isFinite(t.getTime()) || t.getTime() < Date.now() - 5*60*60*1000) return null;
    const allowed = (db?.teams?.[n.opp]?.sogAllowed || []).slice(0,10);
    return { ...n, allowed:average(allowed.map(x=>Number(x.allowed)).filter(Number.isFinite)),sample:allowed.length };
  };
  const compareRate = p => stats(gamesFor(p));

  function initEvents() {
    $('search').addEventListener('input', e => { ui.query=e.target.value.toLowerCase().trim(); reset(); });
    for (const id of ['team','period','venue','sort']) $(id).addEventListener('change', e => {
      ui[id] = id === 'period' ? Number(e.target.value) : e.target.value; reset();
    });
    $('watch-only').addEventListener('change', e=>{ ui.watchOnly=e.target.checked; reset(); });
    $('include-inactive').addEventListener('change', e=>{ ui.includeInactive=e.target.checked; reset(); });
    $('threshold-buttons').addEventListener('click', e => {
      const btn = e.target.closest('[data-threshold]');
      if (!btn) return;
      ui.threshold = Number(btn.dataset.threshold);
      for (const el of $('threshold-buttons').querySelectorAll('button')) el.classList.toggle('active',el===btn);
      reset();
    });
    $('player-table').addEventListener('click', e => {
      const star = e.target.closest('[data-star]');
      if (star) {
        const id = star.dataset.star;
        if (favorites.has(id)) favorites.delete(id); else favorites.add(id);
        try { localStorage.setItem('shotboard-watchlist-v1', JSON.stringify([...favorites])); } catch {}
        renderTable(); return;
      }
      const row = e.target.closest('tr[data-player]');
      if (row) openPlayer(row.dataset.player);
    });
    $('player-table').addEventListener('keydown', e => {
      if ((e.key==='Enter' || e.key===' ') && e.target.matches('tr[data-player]')) { e.preventDefault(); openPlayer(e.target.dataset.player); }
    });
    $('show-more').addEventListener('click', ()=>{ ui.limit+=45; renderTable(); });
    $('modal-close').addEventListener('click', closeModal);
    $('modal-underlay').addEventListener('click',closeModal);
    document.addEventListener('keydown', e => { if (e.key==='Escape') closeModal(); });
  }
  function reset(){ui.limit=45;renderTable();}

  function renderStatus() {
    if (!db?.players?.length) {
      $('sync-status').innerHTML='<i></i> Awaiting first import';
      $('data-banner').className='data-banner error';
      $('data-banner').textContent='There is no verified NHL snapshot yet. The dashboard will populate when its first scheduled import completes. No placeholder statistics are shown.';
      return;
    }
    const age = (Date.now()-new Date(db.generatedAt).getTime())/3600000;
    const old = !Number.isFinite(age) || age>36;
    const partial=db.dataStatus !== 'ok';
    $('sync-status').className='live-pill '+(partial||old?'partial':'ok');
    $('sync-status').innerHTML='<i></i>'+ (old?'Snapshot outdated':partial?'Partial update':'Latest stored snapshot');
    $('stat-players').textContent=db.players.filter(p=>p.active).length.toLocaleString();
    $('stat-games').textContent=db.players.reduce((a,p)=>a+(p.games||[]).length,0).toLocaleString();
    $('stat-teams').textContent=Object.keys(db.teams||{}).length;
    $('stat-updated').textContent=fullTime(db.generatedAt);
    $('season-badge').textContent=`${seasonLabel(db.season)} REGULAR SEASON`;
    if(partial||old){
      $('data-banner').className='data-banner'+(old?' error':'');
      $('data-banner').textContent=`${old?'Warning: last successful import is older than 36 hours. ':'Some NHL feed requests failed; retained older verified records. '}Last attempt: ${fullTime(db.generatedAt)}. Historical hit rates may be incomplete until the next successful run.`;
    } else $('data-banner').className='data-banner hidden';
  }
  function renderTeams() {
    const teams = Object.entries(db?.teams||{}).sort((a,b)=>a[1].name.localeCompare(b[1].name));
    $('team').innerHTML = '<option value="ALL">All teams</option>'+teams.map(([code,info])=>`<option value="${esc(code)}">${esc(info.name)}</option>`).join('');
    $('team').value=ui.team;
  }
  function renderTable() {
    if (!db?.players?.length) {
      $('player-table').innerHTML='<tr class="no-click"><td colspan="7" class="empty-table">No verified stats yet. The daily import must run before the chart can display real records.</td></tr>';
      $('result-count').textContent='0 players';
      $('paging-message').textContent=''; $('show-more').classList.add('hidden');
      return;
    }
    const search = ui.query;
    filtered = db.players.filter(p=> {
      if (!ui.includeInactive && !p.active) return false;
      if (ui.team!=='ALL' && p.team!==ui.team) return false;
      if (ui.watchOnly && !favorites.has(String(p.id))) return false;
      if (search && !`${p.name} ${p.team}`.toLowerCase().includes(search)) return false;
      return true;
    });
    const scored=filtered.map(p=>({p,s:compareRate(p)}));
    scored.sort((a,b)=>{
      if(ui.sort==='name') return a.p.name.localeCompare(b.p.name);
      if(ui.sort==='recent') return (b.s.last??-1)-(a.s.last??-1) || a.p.name.localeCompare(b.p.name);
      if(ui.sort==='shots') return (b.s.avg??-1)-(a.s.avg??-1) || b.s.count-a.s.count;
      return (b.s.rate??-1)-(a.s.rate??-1) || b.s.count-a.s.count || (b.s.avg??0)-(a.s.avg??0);
    });
    $('result-count').textContent=`${scored.length.toLocaleString()} players`;
    $('result-description').textContent=`${ui.threshold}+ shots · ${ui.period===82?'season':`last ${ui.period}`} · ${ui.venue==='ALL'?'all games':ui.venue==='H'?'home only':'away only'}`;
    if (!scored.length) {
      $('player-table').innerHTML='<tr class="no-click"><td colspan="7" class="empty-table">No skaters match those filters.</td></tr>';
    } else {
      $('player-table').innerHTML=scored.slice(0,ui.limit).map(({p,s})=>{
        const opp=opponent(p.team);
        const percentHtml = s.rate===null ? '<span class="rate">—</span>' : `<span class="rate ${s.rate>=70?'strong':s.rate>=50?'medium':''}">${s.rate}%</span><div class="mini-bar"><div style="width:${s.rate}%"></div></div>`;
        return `<tr tabindex="0" data-player="${p.id}" title="Open ${esc(p.name)} game log"><td><div class="player-cell">${imageHtml(p.headshot,p.name)}<div><strong>${esc(p.name)}</strong><small>${esc(p.team)} · ${esc(p.position)}</small></div></div></td><td>${opp?`<span class="upcoming">${opp.ha==='H'?'vs':'@'} ${esc(opp.opp)}<small>${opp.sample>=3?`${round(opp.allowed)} SOG allowed (L${opp.sample})`:'SOG sample unavailable'}</small></span>`:'<span class="upcoming">—</span>'}</td><td class="numeric">${s.count}</td><td>${percentHtml}</td><td class="numeric">${s.avg===null?'—':round(s.avg)}</td><td><div class="recent-shots">${(p.games||[]).slice(0,5).map(g=>`<span class="shot-chip ${g.shots>=ui.threshold?'hit':''}" title="${esc(g.date)} vs ${esc(g.opp)}">${g.shots}</span>`).join('')||'—'}</div></td><td><button class="watch-star ${favorites.has(String(p.id))?'saved':''}" data-star="${p.id}" aria-label="${favorites.has(String(p.id))?'Remove':'Add'} ${esc(p.name)} ${favorites.has(String(p.id))?'from':'to'} watchlist" title="Watchlist">${favorites.has(String(p.id))?'★':'☆'}</button></td></tr>`;
      }).join('');
    }
    $('paging-message').textContent=`Showing ${Math.min(ui.limit,scored.length)} of ${scored.length} players`;
    $('show-more').classList.toggle('hidden',ui.limit>=scored.length);
  }
  async function openPlayer(id) {
    selectedPlayer = db?.players?.find(x=>String(x.id)===String(id));
    if (!selectedPlayer) return;
    playerDetail=null;ui.detailSeason=String(db.season);
    $('modal').classList.remove('hidden');
    document.body.style.overflow='hidden';
    $('modal-content').innerHTML=`<h3>${esc(selectedPlayer.name)}</h3><p class="status-copy">Loading verified game logs...</p>`;
    try{
      const response = await fetch(`${DATA_ROOT}/players/${encodeURIComponent(id)}.json`,{cache:'no-store'});
      if(!response.ok) throw new Error(`HTTP ${response.status}`);
      const detail = await response.json();
      if(String(detail.id)!==String(id)) throw new Error('Player response mismatch');
      playerDetail=detail;
      if (selectedPlayer?.id===Number(id)) renderModal();
    }catch(err){
      $('modal-content').innerHTML=`<h3>${esc(selectedPlayer.name)}</h3><p class="status-copy">Player detail unavailable. ${esc(err.message)}. Try again after the next scheduled import.</p>`;
    }
  }
  function closeModal(){ $('modal').classList.add('hidden'); document.body.style.overflow=''; selectedPlayer=null;playerDetail=null; }
  function chartSvg(games, threshold) {
    const view = games.slice(0,25).slice().reverse();
    if(!view.length) return '<p class="status-copy">No verified games available for this selection.</p>';
    const width=770, height=195, top=18, bottom=162, left=26, right=14;
    const max=Math.max(threshold+1,6,...view.map(g=>g.shots));
    const y = v=> bottom-(v/max)*(bottom-top);
    const step=(width-left-right)/view.length, barW=Math.max(8, Math.min(24,step*.68));
    const tick=[0,2,4,6,8,10].filter(n=>n<=max+1);
    const guides=tick.map(t=>`<line x1="${left}" x2="${width-right}" y1="${y(t)}" y2="${y(t)}" stroke="#284055" stroke-width="1"/><text x="${left-8}" y="${y(t)+4}" fill="#6f8497" text-anchor="end" font-size="10">${t}</text>`).join('');
    const bars=view.map((g,i)=>{
      const x=left+i*step+(step-barW)/2, yy=y(g.shots);
      return `<g><title>${esc(g.date)}: ${g.shots} SOG vs ${esc(g.opp)}</title><rect x="${x.toFixed(1)}" y="${yy.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1,bottom-yy).toFixed(1)}" rx="3" fill="${g.shots>=threshold?'#78e9ce':'#405b70'}"/><text x="${(x+barW/2).toFixed(1)}" y="${(yy-5).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="700" fill="#afc4d4">${g.shots}</text></g>`;
    }).join('');
    const mark=y(threshold);
    return `<svg viewBox="0 0 770 195" role="img" aria-label="${view.length} game shots chart; target ${threshold} shots"><g>${guides}</g><line x1="${left}" x2="${width-right}" y1="${mark.toFixed(1)}" y2="${mark.toFixed(1)}" stroke="#f5b962" stroke-width="1.7" stroke-dasharray="6 5"/><text x="${width-right}" y="${Math.max(12,mark-7)}" text-anchor="end" fill="#f5b962" font-size="10">${threshold}+ target</text>${bars}</svg>`;
  }
  function renderModal() {
    if (!selectedPlayer || !playerDetail) return;
    const p=selectedPlayer, all=playerDetail.seasons||{};
    const seasons=Object.keys(all).sort((a,b)=>Number(b)-Number(a));
    if(!all[ui.detailSeason]) ui.detailSeason=seasons[0];
    const allGames=all[ui.detailSeason]||[];
    const venueGames=allGames.filter(g=>ui.venue==='ALL'||g.ha===ui.venue);
    const games=venueGames.slice(0,ui.period===82?100:ui.period);
    const s=stats(games), o=opponent(p.team);
    $('modal-content').innerHTML=`<div class="modal-header"><div class="modal-title">${imageHtml(p.headshot,p.name)}<div><h3>${esc(p.name)}</h3><p>${esc(teamFull(p.team))} · ${esc(p.position)} · NHL player #${p.id}</p></div></div></div>
      <div class="detail-stats"><div><small>HIT RATE ${ui.threshold}+ SOG</small><strong>${s.rate===null?'—':s.rate+'%'}</strong><p>${s.hits} of ${s.count} verified games</p></div><div><small>AVERAGE SHOTS</small><strong>${round(s.avg)}</strong><p>${ui.venue==='ALL'?'All venues':ui.venue==='H'?'Home games':'Away games'}</p></div><div><small>RECENT 10-GAME AVG</small><strong>${round(average(allGames.slice(0,10).map(g=>g.shots)))}</strong><p>All venues · ${Math.min(10,allGames.length)} games</p></div><div><small>UPCOMING OPPONENT</small><strong>${esc(o?.opp||'—')}</strong><p>${o?.sample>=3?`${round(o.allowed)} SOG allowed (last ${o.sample})`:'No verified matchup sample'}</p></div></div>
      <div class="detail-seasons">${seasons.map(yr=>`<button type="button" data-season="${esc(yr)}" class="${ui.detailSeason===yr?'selected':''}">${esc(seasonLabel(yr))}</button>`).join('')}</div>
      <div class="chart-header"><h4>${esc(seasonLabel(ui.detailSeason))} shots on goal</h4><small>Last ${Math.min(25,games.length)} shown · ${s.count} used in rate</small></div><div class="chart-wrap">${chartSvg(games,ui.threshold)}</div>
      <h4 class="details-heading">Game-by-game log</h4><div class="table-scroller"><table class="detail-table"><thead><tr><th>DATE</th><th>OPPONENT</th><th>H/A</th><th>TOI</th><th>SHOTS</th><th>${ui.threshold}+ HIT</th></tr></thead><tbody>${games.map(g=>`<tr><td>${esc(dateShort(g.date))}</td><td>${esc(g.opp)}</td><td>${esc(g.ha)}</td><td>${esc(g.toi||'—')}</td><td>${g.shots}</td><td class="${g.shots>=ui.threshold?'positive':''}">${g.shots>=ui.threshold?'✓':'—'}</td></tr>`).join('')||'<tr><td colspan="6">No games in this selection.</td></tr>'}</tbody></table></div>
      <p class="detail-note">Shot counts come from NHL game logs. A 0-shot game counts as a game and a miss. The hit rate is historical, not a probability forecast. Charts display at most 25 recent games; rate calculations use the selected full sample.</p>`;
    $('modal-content').querySelector('.detail-seasons').addEventListener('click', e=>{
      const btn=e.target.closest('[data-season]');
      if(btn){ui.detailSeason=btn.dataset.season;renderModal();}
    });
  }
  async function init() {
    initEvents();
    try {
      const response=await fetch(`${DATA_ROOT}/index.json`,{cache:'no-store'});
      if(!response.ok) throw new Error(`Data HTTP ${response.status}`);
      const data=await response.json();
      if(data.schema!==1||!Array.isArray(data.players)||!data.teams) throw new Error('Unknown data format');
      db=data;
    } catch(err) { console.warn('Shotboard import not available',err); }
    renderTeams();renderStatus();renderTable();
  }
  init();
})();
