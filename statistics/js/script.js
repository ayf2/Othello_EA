/* Colour palette */
const C = {
  genetic_agent: {bg:'rgba(16,185,129,0.2)',border:'#10b981',light:'rgba(16,185,129,0.1)'},
  rhea_agent:    {bg:'rgba(59,130,246,0.2)',border:'#3b82f6',light:'rgba(59,130,246,0.1)'},
  random_agent:  {bg:'rgba(148,163,184,0.2)',border:'#94a3b8',light:'rgba(148,163,184,0.1)'},
  minimax_agent: {bg:'rgba(245,158,11,0.2)',border:'#f59e0b',light:'rgba(245,158,11,0.1)'},
  draw:          {bg:'rgba(203,213,225,0.2)',border:'#cbd5e1',light:'rgba(203,213,225,0.1)'},
};
const agentColor = a => (C[a]||C.random_agent);
const NICE = {genetic_agent:'Genetic Algorithm',rhea_agent:'RHEA',random_agent:'Random',minimax_agent:'Minimax'};
const nice = a => NICE[a]||a;

const CARD_CLASS = {genetic_agent:'card--ga',rhea_agent:'card--rhea',random_agent:'card--random',minimax_agent:'card--minimax'};
const AGENT_CSS_VAR = {genetic_agent:'var(--ga)',rhea_agent:'var(--rhea)',random_agent:'var(--random)',minimax_agent:'var(--alphabeta)'};

/* Helpers */
const mean = arr => arr.length ? arr.reduce((a,b)=>a+b,0)/arr.length : 0;
const std  = arr => {if(!arr.length)return 0;const m=mean(arr);return Math.sqrt(arr.reduce((s,v)=>s+(v-m)**2,0)/arr.length)};

/* Global chart refs (for destroy/update) */
let charts = {};

/* TIME BUDGET HELPERS */
function getGameBudgetKey(g){
  const p1 = g.time_limit_p1 || 0;
  const p2 = g.time_limit_p2 || 0;
  if(p1===0 && p2===0) return 'none';
  return String(Math.max(p1, p2));
}

function getBudgetLabel(key){
  if(key==='all') return 'All Budgets';
  if(key==='none') return 'No Limit';
  return `${key}s / move`;
}

function extractBudgets(games){
  const set = new Set();
  for(const g of games) set.add(getGameBudgetKey(g));
  const sorted = [...set].sort((a,b)=>{
    if(a==='none') return -1;
    if(b==='none') return 1;
    return parseFloat(a) - parseFloat(b);
  });
  return sorted;
}

/* MINIMAX DEPTH HELPERS */
function getGameDepthKey(g){
  const d = g.minimax_depth;
  if(d==null) return 'none';
  return String(d);
}

function getDepthLabel(key){
  if(key==='all') return 'All Depths';
  if(key==='none') return 'Default';
  return `Depth ${key}`;
}

function extractDepths(games){
  const set = new Set();
  for(const g of games) set.add(getGameDepthKey(g));
  const sorted = [...set].sort((a,b)=>{
    if(a==='none') return -1;
    if(b==='none') return 1;
    return parseInt(a) - parseInt(b);
  });
  return sorted;
}

/* DATA PROCESSING */
function processData(raw, filterMatchup, filterBudget, filterDepth){
  let games = raw.games || [];
  if(filterBudget && filterBudget!=='all'){
    games = games.filter(g=>getGameBudgetKey(g)===filterBudget);
  }
  if(filterDepth && filterDepth!=='all'){
    games = games.filter(g=>getGameDepthKey(g)===filterDepth);
  }
  if(filterMatchup && filterMatchup!=='all'){
    games = games.filter(g=>g.matchup===filterMatchup);
  }

  /* Per-matchup stats */
  const byMatchup = {};
  for(const g of games){
    const k = g.matchup;
    if(!byMatchup[k]) byMatchup[k]=[];
    byMatchup[k].push(g);
  }

  const matchupStats = {};
  for(const [key, mg] of Object.entries(byMatchup)){
    const [a1,a2] = key.split(' vs ');
    let s = {agent_1:a1,agent_2:a2,total:mg.length,
             a1_wins:0,a2_wins:0,draws:0,
             a1_scores:[],a2_scores:[],a1_times:[],a2_times:[],
             a1_max_times:[],a2_max_times:[]};
    for(const g of mg){
      /* Map game data to canonical agent order */
      const p1isA1 = g.player_1_agent===a1;
      const ga1s = p1isA1?g.player_1_score:g.player_2_score;
      const ga2s = p1isA1?g.player_2_score:g.player_1_score;
      const ga1t = p1isA1?g.player_1_times:g.player_2_times;
      const ga2t = p1isA1?g.player_2_times:g.player_1_times;
      const ga1mt = p1isA1?g.player_1_max_time:g.player_2_max_time;
      const ga2mt = p1isA1?g.player_2_max_time:g.player_1_max_time;

      s.a1_scores.push(ga1s); s.a2_scores.push(ga2s);
      s.a1_times.push(...ga1t); s.a2_times.push(...ga2t);
      s.a1_max_times.push(ga1mt); s.a2_max_times.push(ga2mt);
      if(g.winner===a1) s.a1_wins++;
      else if(g.winner===a2) s.a2_wins++;
      else s.draws++;
    }
    s.a1_wr = s.total?(s.a1_wins/s.total*100):0;
    s.a2_wr = s.total?(s.a2_wins/s.total*100):0;
    s.draw_r= s.total?(s.draws/s.total*100):0;
    s.a1_avg_score = mean(s.a1_scores);
    s.a2_avg_score = mean(s.a2_scores);
    s.a1_avg_time  = mean(s.a1_times)*1000;
    s.a2_avg_time  = mean(s.a2_times)*1000;
    s.a1_max_time  = s.a1_max_times.length?Math.max(...s.a1_max_times)*1000:0;
    s.a2_max_time  = s.a2_max_times.length?Math.max(...s.a2_max_times)*1000:0;
    s.a1_score_std = std(s.a1_scores);
    s.a2_score_std = std(s.a2_scores);
    matchupStats[key]=s;
  }

  /* Per-agent aggregate stats */
  const agentAgg = {};
  for(const g of games){
    for(const side of ['player_1','player_2']){
      const agent = g[side+'_agent'];
      const other = side==='player_1'?'player_2':'player_1';
      if(!agentAgg[agent]) agentAgg[agent]={games:0,wins:0,draws:0,losses:0,
        scores:[],times:[],maxTimes:[],opponents:{}};
      const a = agentAgg[agent];
      a.games++;
      a.scores.push(g[side+'_score']);
      a.times.push(...g[side+'_times']);
      a.maxTimes.push(g[side+'_max_time']);
      if(g.winner===agent) a.wins++;
      else if(g.winner==='draw') a.draws++;
      else a.losses++;
      const opp = g[other+'_agent'];
      if(!a.opponents[opp]) a.opponents[opp]={wins:0,losses:0,draws:0,games:0};
      a.opponents[opp].games++;
      if(g.winner===agent) a.opponents[opp].wins++;
      else if(g.winner==='draw') a.opponents[opp].draws++;
      else a.opponents[opp].losses++;
    }
  }
  for(const [ag,a] of Object.entries(agentAgg)){
    a.winRate    = a.games?(a.wins/a.games*100):0;
    a.avgScore   = mean(a.scores);
    a.scoreStd   = std(a.scores);
    a.avgTime    = mean(a.times)*1000;
    a.maxTime    = a.maxTimes.length?Math.max(...a.maxTimes)*1000:0;
  }

  return {matchupStats, agentAgg, games, allGames:raw.games};
}

/* RENDERING */

/* Summary Cards */
function renderCards(data){
  const {agentAgg, games} = data;
  const el = document.getElementById('summaryCards');
  const agents = Object.keys(agentAgg).sort();

  let html = `
    <div class="card">
      <div class="card-label">Total Games</div>
      <div class="card-value">${games.length}</div>
      <div class="card-detail">${Object.keys(data.matchupStats).length} matchup(s)</div>
    </div>`;

  for(const agent of agents){
    const a = agentAgg[agent];
    const cls = CARD_CLASS[agent]||'';
    html += `<div class="card ${cls}">
      <div class="card-label">${nice(agent)} Win Rate</div>
      <div class="card-value">${a.winRate.toFixed(1)}%</div>
      <div class="card-detail">${a.wins}W / ${a.losses}L / ${a.draws}D</div>
    </div>`;
  }
  for(const agent of agents){
    const a = agentAgg[agent];
    html += `<div class="card">
      <div class="card-label">${nice(agent)} Avg Score</div>
      <div class="card-value">${a.avgScore.toFixed(1)}</div>
      <div class="card-detail">σ = ${a.scoreStd.toFixed(1)}</div>
    </div>`;
  }
  el.innerHTML = html;
}

/* Budget Filter Bar */
function renderBudgetFilter(budgets, active){
  const el = document.getElementById('budgetFilterBar');
  if(budgets.length <= 1){
    el.style.display = 'none';
    return;
  }
  el.style.display = '';
  let html = '<span class="filter-bar-label">⏱ Budget:</span>';
  html += `<button class="filter-btn budget-btn ${active==='all'?'active':''}" data-b="all">All</button>`;
  for(const b of budgets){
    html += `<button class="filter-btn budget-btn ${active===b?'active':''}" data-b="${b}">${getBudgetLabel(b)}</button>`;
  }
  el.innerHTML = html;
  el.querySelectorAll('.budget-btn').forEach(btn=>{
    btn.onclick = ()=> renderAll(window._rawData, window._activeMatchup||'all', btn.dataset.b, window._activeDepth||'all');
  });
}

/* Depth Filter Bar */
function renderDepthFilter(depths, active){
  const el = document.getElementById('depthFilterBar');
  if(depths.length <= 1){
    el.style.display = 'none';
    return;
  }
  el.style.display = '';
  let html = '<span class="filter-bar-label">🔎 Minimax Depth:</span>';
  html += `<button class="filter-btn depth-btn ${active==='all'?'active':''}" data-d="all">All</button>`;
  for(const d of depths){
    html += `<button class="filter-btn depth-btn ${active===d?'active':''}" data-d="${d}">${getDepthLabel(d)}</button>`;
  }
  el.innerHTML = html;
  el.querySelectorAll('.depth-btn').forEach(btn=>{
    btn.onclick = ()=> renderAll(window._rawData, window._activeMatchup||'all', window._activeBudget||'all', btn.dataset.d);
  });
}

/* Filter Tabs */
function renderFilters(allMatchups, active){
  const el = document.getElementById('filterBar');
  let html = `<button class="filter-btn ${active==='all'?'active':''}" data-m="all">All Matchups</button>`;
  for(const k of allMatchups){
    const [a,b]=k.split(' vs ');
    html += `<button class="filter-btn ${active===k?'active':''}" data-m="${k}">${nice(a)} vs ${nice(b)}</button>`;
  }
  el.innerHTML = html;
  el.querySelectorAll('.filter-btn').forEach(btn=>{
    btn.onclick = ()=> renderAll(window._rawData, btn.dataset.m, window._activeBudget||'all', window._activeDepth||'all');
  });
}

/* Chart: Win Rate by Matchup */
function renderWinRateChart(data){
  const {matchupStats}=data;
  const keys = Object.keys(matchupStats);
  if(!keys.length) return;
  const labels = keys.map(k=>{const [a,b]=k.split(' vs ');return `${nice(a)} vs ${nice(b)}`});

  const datasets = [];
  /* Collect unique agents across displayed matchups */
  const agentSet = new Set();
  keys.forEach(k=>{agentSet.add(matchupStats[k].agent_1);agentSet.add(matchupStats[k].agent_2)});

  for(const agent of agentSet){
    const d = keys.map(k=>{
      const s=matchupStats[k];
      if(s.agent_1===agent) return s.a1_wr;
      if(s.agent_2===agent) return s.a2_wr;
      return null;
    });
    datasets.push({label:nice(agent),data:d,backgroundColor:agentColor(agent).bg,borderColor:agentColor(agent).border,borderWidth:2,borderRadius:8});
  }
  /* draw bar */
  const drawD = keys.map(k=>matchupStats[k].draw_r);
  if(drawD.some(v=>v>0)){
    datasets.push({label:'Draw',data:drawD,backgroundColor:C.draw.bg,borderColor:C.draw.border,borderWidth:2,borderRadius:8});
  }

  destroyChart('chartWinRate');
  charts.chartWinRate = new Chart(document.getElementById('chartWinRate'),{
    type:'bar',
    data:{labels,datasets},
    options:{responsive:true,plugins:{legend:{position:'top'},tooltip:{callbacks:{label:ctx=>ctx.dataset.label+': '+ctx.parsed.y.toFixed(1)+'%'}}},
      scales:{y:{beginAtZero:true,max:100,title:{display:true,text:'Win Rate (%)'}},x:{grid:{display:false}}}}
  });
}

/* Chart: Average Score */
function renderAvgScoreChart(data){
  const {matchupStats}=data;
  const keys = Object.keys(matchupStats);
  if(!keys.length) return;
  const labels = keys.map(k=>{const [a,b]=k.split(' vs ');return `${nice(a)} vs ${nice(b)}`});

  const datasets = [];
  const agents = new Set();
  keys.forEach(k=>{agents.add(matchupStats[k].agent_1);agents.add(matchupStats[k].agent_2)});
  for(const agent of agents){
    const d = keys.map(k=>{
      const s=matchupStats[k];
      if(s.agent_1===agent) return +s.a1_avg_score.toFixed(1);
      if(s.agent_2===agent) return +s.a2_avg_score.toFixed(1);
      return null;
    });
    datasets.push({label:nice(agent),data:d,backgroundColor:agentColor(agent).bg,borderColor:agentColor(agent).border,borderWidth:2,borderRadius:8});
  }

  destroyChart('chartAvgScore');
  charts.chartAvgScore = new Chart(document.getElementById('chartAvgScore'),{
    type:'bar',data:{labels,datasets},
    options:{responsive:true,plugins:{legend:{position:'top'}},
      scales:{y:{beginAtZero:true,title:{display:true,text:'Avg Score (discs)'}},x:{grid:{display:false}}}}
  });
}


/* Chart: Average Time per Move */
function renderTimeChart(data){
  const {agentAgg}=data;
  const agents = Object.keys(agentAgg).sort();
  if(!agents.length) return;
  const labels = agents.map(nice);
  const avgData = agents.map(a=>+agentAgg[a].avgTime.toFixed(1));
  const colors = agents.map(a=>agentColor(a).bg);
  const borders = agents.map(a=>agentColor(a).border);

  destroyChart('chartTime');
  charts.chartTime = new Chart(document.getElementById('chartTime'),{
    type:'bar',data:{labels,datasets:[{label:'Avg Time (ms)',data:avgData,backgroundColor:colors,borderColor:borders,borderWidth:2,borderRadius:8}]},
    options:{responsive:true,plugins:{legend:{display:false},tooltip:{callbacks:{label:ctx=>ctx.parsed.y.toFixed(1)+' ms'}}},
      scales:{y:{beginAtZero:true,title:{display:true,text:'ms'}},x:{grid:{display:false}}}}
  });
}

/* Chart: Max Time per Move */
function renderMaxTimeChart(data){
  const {agentAgg}=data;
  const agents = Object.keys(agentAgg).sort();
  if(!agents.length) return;
  const labels = agents.map(nice);
  const maxData = agents.map(a=>+agentAgg[a].maxTime.toFixed(1));
  const colors = agents.map(a=>agentColor(a).bg);
  const borders = agents.map(a=>agentColor(a).border);

  destroyChart('chartMaxTime');
  charts.chartMaxTime = new Chart(document.getElementById('chartMaxTime'),{
    type:'bar',data:{labels,datasets:[{label:'Max Time (ms)',data:maxData,backgroundColor:colors,borderColor:borders,borderWidth:2,borderRadius:8}]},
    options:{responsive:true,plugins:{legend:{display:false},tooltip:{callbacks:{label:ctx=>ctx.parsed.y.toFixed(1)+' ms'}}},
      scales:{y:{beginAtZero:true,title:{display:true,text:'ms'}},x:{grid:{display:false}}}}
  });
}

/* Head-to-Head (dynamic for any matchup) */
function renderH2H(data){
  const section = document.getElementById('h2hSection');
  const keys = Object.keys(data.matchupStats);
  if(!keys.length){section.style.display='none';return;}

  const key = keys.length===1 ? keys[0] : (keys.find(k=>k.includes('genetic_agent')&&k.includes('rhea_agent')) || keys[0]);
  section.style.display='';
  const s = data.matchupStats[key];
  const agL = s.agent_1, agR = s.agent_2;
  const colorL = AGENT_CSS_VAR[agL]||'var(--random)', colorR = AGENT_CSS_VAR[agR]||'var(--random)';
  const cL = agentColor(agL), cR = agentColor(agR);

  section.style.setProperty('--h2h-color-1', colorL);
  section.style.setProperty('--h2h-color-2', colorR);

  const lWins=s.a1_wins, rWins=s.a2_wins, draws=s.draws;
  const lAvg=s.a1_avg_score, rAvg=s.a2_avg_score;
  const lTime=s.a1_avg_time, rTime=s.a2_avg_time;
  const lStd=s.a1_score_std, rStd=s.a2_score_std;
  const lWR=s.a1_wr, rWR=s.a2_wr;
  const lMT=s.a1_max_time, rMT=s.a2_max_time;
  const drawR=s.draw_r;

  document.getElementById('h2hTitle').textContent = `🏆 Head-to-Head: ${nice(agL)} vs ${nice(agR)}`;

  /* VS Banner */
  document.getElementById('h2hBanner').innerHTML = `
    <div class="h2h-agent">
      <div class="h2h-agent-name" style="color:${colorL}">${nice(agL)}</div>
      <div class="h2h-agent-wr" style="color:${colorL}">${lWR.toFixed(1)}%</div>
      <div class="h2h-agent-detail">${lWins} win${lWins!==1?'s':''} · avg ${lAvg.toFixed(1)} pts</div>
    </div>
    <div class="h2h-vs">VS</div>
    <div class="h2h-agent">
      <div class="h2h-agent-name" style="color:${colorR}">${nice(agR)}</div>
      <div class="h2h-agent-wr" style="color:${colorR}">${rWR.toFixed(1)}%</div>
      <div class="h2h-agent-detail">${rWins} win${rWins!==1?'s':''} · avg ${rAvg.toFixed(1)} pts</div>
    </div>`;

  /* Tug-of-war bar */
  const lPct = Math.max(lWR, 2);
  const rPct = Math.max(rWR, 2);
  const drPct = Math.max(drawR, drawR > 0 ? 2 : 0);
  const barTotal = lPct + rPct + drPct;
  document.getElementById('h2hBarWrap').innerHTML = `
    <div class="h2h-bar">
      <div class="h2h-bar-seg" style="width:${lPct/barTotal*100}%;background:${colorL}">${lWins>0?lWins+'W':''}</div>
      ${drPct>0?`<div class="h2h-bar-seg" style="width:${drPct/barTotal*100}%;background:var(--draw);color:var(--sub)">${draws}D</div>`:''}
      <div class="h2h-bar-seg" style="width:${rPct/barTotal*100}%;background:${colorR}">${rWins>0?rWins+'W':''}</div>
    </div>
    <div class="h2h-bar-labels"><span>${nice(agL)} (${lWR.toFixed(0)}%)</span><span>${nice(agR)} (${rWR.toFixed(0)}%)</span></div>`;

  /* Doughnut chart */
  destroyChart('chartH2H');
  charts.chartH2H = new Chart(document.getElementById('chartH2H'),{
    type:'doughnut',
    data:{
      labels:[nice(agL)+' Wins',nice(agR)+' Wins','Draws'],
      datasets:[{data:[lWins,rWins,draws],
        backgroundColor:[cL.bg,cR.bg,C.draw.bg],
        borderColor:[cL.border,cR.border,C.draw.border],borderWidth:2,hoverOffset:6}]
    },
    options:{responsive:true,maintainAspectRatio:true,cutout:'62%',
      plugins:{legend:{position:'bottom',labels:{padding:14,usePointStyle:true,pointStyle:'circle',font:{size:11,weight:'600'}}}}}
  });

  /* Stat cards */
  function statCard(label, lVal, rVal, unit=''){
    return `<div class="h2h-stat">
      <div class="h2h-stat-label">${label}</div>
      <div class="h2h-stat-row">
        <div class="h2h-stat-pair"><span class="h2h-stat-val" style="color:${colorL}">${lVal}${unit}</span><span class="h2h-stat-agent">${nice(agL)}</span></div>
        <div class="h2h-stat-pair"><span class="h2h-stat-val" style="color:${colorR}">${rVal}${unit}</span><span class="h2h-stat-agent">${nice(agR)}</span></div>
      </div>
    </div>`;
  }

  document.getElementById('h2hStats').innerHTML =
    statCard('Avg Score', lAvg.toFixed(1), rAvg.toFixed(1)) +
    statCard('Score Std Dev', lStd.toFixed(1), rStd.toFixed(1)) +
    statCard('Avg Time / Move', lTime.toFixed(0), rTime.toFixed(0), ' ms') +
    statCard('Max Time / Move', lMT.toFixed(0), rMT.toFixed(0), ' ms') +
    statCard('Win Rate', lWR.toFixed(1), rWR.toFixed(1), '%') +
    `<div class="h2h-stat">
      <div class="h2h-stat-label">Games Played</div>
      <div class="h2h-stat-row" style="justify-content:center">
        <div class="h2h-stat-pair"><span class="h2h-stat-val">${s.total}</span><span class="h2h-stat-agent">${draws} draw${draws!==1?'s':''}</span></div>
      </div>
    </div>`;
}

/* Chart: overall agent performance (horizontal grouped bar) */
function renderOverallChart(data){
  const {agentAgg}=data;
  const agents = Object.keys(agentAgg).sort();
  if(!agents.length) return;

  const metrics = ['Win Rate (%)','Avg Score','Avg Time (ms)','Score Consistency'];
  const datasets = agents.map(agent=>{
    const a = agentAgg[agent];
    return {
      label: nice(agent),
      data:[
        +a.winRate.toFixed(1),
        +a.avgScore.toFixed(1),
        +a.avgTime.toFixed(1),
        +(100 - a.scoreStd).toFixed(1)
      ],
      backgroundColor: agentColor(agent).bg,
      borderColor: agentColor(agent).border,
      borderWidth:2, borderRadius:8
    };
  });

  destroyChart('chartOverall');
  charts.chartOverall = new Chart(document.getElementById('chartOverall'),{
    type:'bar',
    data:{labels:metrics,datasets},
    options:{responsive:true,indexAxis:'y',
      plugins:{legend:{position:'top'},
        tooltip:{callbacks:{label:ctx=>{
          const metric=metrics[ctx.dataIndex];
          let suffix='';
          if(metric.includes('%'))suffix='%';
          else if(metric.includes('ms'))suffix=' ms';
          return ctx.dataset.label+': '+ctx.parsed.x+suffix;
        }}}},
      scales:{x:{beginAtZero:true,grid:{color:'rgba(0,0,0,.04)'}},y:{grid:{display:false}}}}
  });
}

/* Game History Table (with sort & filter) */
const TABLE_COLS = [
  {key:'game_id',         label:'ID',          type:'text',   sortVal:g=>parseInt(g.game_id)||0},
  {key:'matchup',         label:'Matchup',     type:'select', sortVal:g=>g.matchup},
  {key:'player_1_agent',  label:'P1 Agent',    type:'select', sortVal:g=>g.player_1_agent},
  {key:'player_1_score',  label:'P1 Score',    type:'text',   sortVal:g=>g.player_1_score},
  {key:'player_2_agent',  label:'P2 Agent',    type:'select', sortVal:g=>g.player_2_agent},
  {key:'player_2_score',  label:'P2 Score',    type:'text',   sortVal:g=>g.player_2_score},
  {key:'winner',          label:'Winner',      type:'select', sortVal:g=>g.winner},
  {key:'total_moves',     label:'Moves',       type:'text',   sortVal:g=>g.total_moves},
  {key:'p1_avg_time',     label:'P1 Avg Time', type:'text',   sortVal:g=>g.player_1_avg_time},
  {key:'p2_avg_time',     label:'P2 Avg Time', type:'text',   sortVal:g=>g.player_2_avg_time},
  {key:'timestamp',       label:'Timestamp',   type:'text',   sortVal:g=>new Date(g.timestamp).getTime()},
];

let _tableState = {sortKey:'game_id', sortAsc:false, filters:{}};
let _tableGames = [];

function _cellText(col, g){
  switch(col.key){
    case 'game_id':        return String(g.game_id);
    case 'matchup':        return g.matchup;
    case 'player_1_agent': return g.player_1_agent;
    case 'player_1_score': return String(g.player_1_score);
    case 'player_2_agent': return g.player_2_agent;
    case 'player_2_score': return String(g.player_2_score);
    case 'winner':         return g.winner;
    case 'total_moves':    return String(g.total_moves);
    case 'p1_avg_time':    return String((g.player_1_avg_time*1000).toFixed(0));
    case 'p2_avg_time':    return String((g.player_2_avg_time*1000).toFixed(0));
    case 'timestamp':      return g.timestamp;
    default:               return '';
  }
}

function _selectVal(col, g){
  if(col.key==='matchup'||col.key==='player_1_agent'||col.key==='player_2_agent'||col.key==='winner')
    return g[col.key==='p1_avg_time'?'player_1_avg_time':col.key==='p2_avg_time'?'player_2_avg_time':col.key];
  return _cellText(col,g);
}

function _niceOption(col, val){
  if(col.key==='matchup') return val.split(' vs ').map(a=>nice(a.trim())).join(' vs ');
  if(col.key==='winner' && val==='draw') return 'Draw';
  return nice(val);
}

function renderTable(data){
  _tableGames = data.games;
  _renderTableInner();
}

function clearTableFilters(){
  _tableState.filters = {};
  _renderTableInner();
}

function _renderTableInner(){
  const games = _tableGames;
  const thead = document.getElementById('gameTableHead');
  const tbody = document.getElementById('gameTableBody');
  const countEl = document.getElementById('tableCount');
  const clearBtn = document.getElementById('clearFiltersBtn');

  if(!games.length){
    thead.innerHTML='';
    tbody.innerHTML='<tr><td colspan="11" style="text-align:center;padding:30px;color:var(--sub)">No games recorded</td></tr>';
    if(countEl) countEl.textContent='';
    if(clearBtn) clearBtn.style.display='none';
    return;
  }

  /* Header row (sortable) */
  let hdr = '<tr>';
  for(const col of TABLE_COLS){
    const active = _tableState.sortKey===col.key;
    const arrow = active?(_tableState.sortAsc?' ▲':' ▼'):'';
    hdr += `<th class="sortable-th${active?' sort-active':''}" data-col="${col.key}">${col.label}<span class="sort-arrow">${arrow}</span></th>`;
  }
  hdr += '</tr>';

  /* Filter row */
  hdr += '<tr class="filter-row">';
  for(const col of TABLE_COLS){
    const fv = _tableState.filters[col.key]||'';
    if(col.type==='select'){
      const unique = [...new Set(games.map(g=>{
        if(col.key==='matchup') return g.matchup;
        return g[col.key];
      }))].sort();
      let opts = '<option value="">All</option>';
      for(const v of unique){
        opts += `<option value="${v}"${fv===v?' selected':''}>${_niceOption(col,v)}</option>`;
      }
      hdr += `<th class="filter-th"><select class="table-filter-select" data-col="${col.key}">${opts}</select></th>`;
    } else {
      hdr += `<th class="filter-th"><input type="text" class="table-filter-input" data-col="${col.key}" value="${fv}" placeholder="Filter…"></th>`;
    }
  }
  hdr += '</tr>';
  thead.innerHTML = hdr;

  /* Attach sort handlers */
  thead.querySelectorAll('.sortable-th').forEach(th=>{
    th.onclick = ()=>{
      const c = th.dataset.col;
      if(_tableState.sortKey===c) _tableState.sortAsc=!_tableState.sortAsc;
      else { _tableState.sortKey=c; _tableState.sortAsc=true; }
      _renderTableInner();
    };
  });

  /* Attach filter handlers */
  thead.querySelectorAll('.table-filter-input').forEach(inp=>{
    inp.oninput = ()=>{ _tableState.filters[inp.dataset.col]=inp.value; _renderTableInner(); };
    inp.addEventListener('click', e=>e.stopPropagation());
  });
  thead.querySelectorAll('.table-filter-select').forEach(sel=>{
    sel.onchange = ()=>{ _tableState.filters[sel.dataset.col]=sel.value; _renderTableInner(); };
    sel.addEventListener('click', e=>e.stopPropagation());
  });

  /* Filter */
  let filtered = [...games];
  for(const col of TABLE_COLS){
    const fv = _tableState.filters[col.key];
    if(!fv) continue;
    if(col.type==='select'){
      filtered = filtered.filter(g=>{
        if(col.key==='matchup') return g.matchup===fv;
        return g[col.key]===fv;
      });
    } else {
      const low = fv.toLowerCase();
      filtered = filtered.filter(g=>_cellText(col,g).toLowerCase().includes(low));
    }
  }

  /* Sort */
  const sortCol = TABLE_COLS.find(c=>c.key===_tableState.sortKey);
  if(sortCol){
    filtered.sort((a,b)=>{
      let va=sortCol.sortVal(a), vb=sortCol.sortVal(b);
      if(typeof va==='string') va=va.toLowerCase();
      if(typeof vb==='string') vb=vb.toLowerCase();
      if(va<vb) return _tableState.sortAsc?-1:1;
      if(va>vb) return _tableState.sortAsc?1:-1;
      return 0;
    });
  }

  /* Status bar */
  const hasFilters = Object.values(_tableState.filters).some(v=>v);
  if(countEl) countEl.textContent = hasFilters ? `Showing ${filtered.length} of ${games.length} games` : `${games.length} games`;
  if(clearBtn) clearBtn.style.display = hasFilters?'':'none';

  /* Rows */
  if(!filtered.length){
    tbody.innerHTML='<tr><td colspan="11" style="text-align:center;padding:30px;color:var(--sub)">No matching games</td></tr>';
    return;
  }

  tbody.innerHTML = filtered.map(g=>{
    let badge='badge-draw',btext='Draw';
    if(g.winner!=='draw'){ badge='badge-win'; btext=nice(g.winner); }
    const ts = new Date(g.timestamp);
    const fmt = ts.toLocaleDateString()+' '+ts.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
    return `<tr>
      <td><strong>#${g.game_id}</strong></td>
      <td>${nice(g.matchup.split(' vs ')[0])} vs ${nice(g.matchup.split(' vs ')[1])}</td>
      <td>${nice(g.player_1_agent)}</td><td>${g.player_1_score}</td>
      <td>${nice(g.player_2_agent)}</td><td>${g.player_2_score}</td>
      <td><span class="badge ${badge}">${btext}</span></td>
      <td>${g.total_moves}</td>
      <td>${(g.player_1_avg_time*1000).toFixed(0)} ms</td>
      <td>${(g.player_2_avg_time*1000).toFixed(0)} ms</td>
      <td style="color:var(--muted)">${fmt}</td>
    </tr>`;
  }).join('');
}

/* Destroy helper */
function destroyChart(id){if(charts[id]){charts[id].destroy();delete charts[id]}}

/* Area chart colours (image-style: blue-purple & coral) */
const PROG_C = {
  rhea_agent:    {fill:'rgba(59,130,246,0.2)',border:'rgba(59,130,246,0.9)'},
  genetic_agent: {fill:'rgba(16,185,129,0.2)',border:'rgba(16,185,129,0.9)'},
  random_agent:  {fill:'rgba(148,163,184,0.2)',border:'rgba(148,163,184,0.9)'},
  minimax_agent: {fill:'rgba(245,158,11,0.2)',border:'rgba(245,158,11,0.9)'},
};
const progColor = a => PROG_C[a]||PROG_C.random_agent;

/* Game Progression & Win Probability Chart */
function renderProgressionChart(data){
  const section  = document.getElementById('progressionSection');
  const select   = document.getElementById('gameSelector');
  const canvas   = document.getElementById('chartProgression');
  const emptyMsg = document.getElementById('progEmpty');
  const btnDisc  = document.getElementById('modeDisc');
  const btnProb  = document.getElementById('modeProb');

  /* Filter to games that carry score_progression */
  const gamesP = data.games.filter(g=>g.score_progression&&g.score_progression.length>1);

  if(!gamesP.length){
    canvas.style.display='none'; emptyMsg.style.display='';
    destroyChart('chartProgression');
    select.innerHTML='<option>—</option>';
    return;
  }
  canvas.style.display=''; emptyMsg.style.display='none';

  /* Populate dropdown */
  let opts = `<option value="avg">📊 Average across ${gamesP.length} game${gamesP.length>1?'s':''}</option>`;
  /* Sort newest first */
  const sorted = [...gamesP].sort((a,b)=>new Date(b.timestamp)-new Date(a.timestamp));
  sorted.forEach((g,i)=>{
    const w = g.winner==='draw'?'Draw':nice(g.winner)+' wins';
    opts += `<option value="${i}">#${g.game_id}  ${nice(g.player_1_agent)} vs ${nice(g.player_2_agent)}  (${g.player_1_score}-${g.player_2_score} ${w})</option>`;
  });
  select.innerHTML = opts;

  /* Current mode state */
  let mode = 'disc';

  function setMode(m){
    mode = m;
    btnDisc.classList.toggle('active', m==='disc');
    btnProb.classList.toggle('active', m==='prob');
    draw();
  }
  btnDisc.onclick = ()=>setMode('disc');
  btnProb.onclick = ()=>setMode('prob');

  select.onchange = ()=>draw();

  function draw(){
    const val = select.value;
    if(val==='avg') drawAvg();
    else            drawSingle(sorted[+val]);
  }

  /* Draw a single game */
  function drawSingle(g){
    const prog = g.score_progression;
    const labels = prog.map((_,i)=> i===0?'Start':''+i);
    let d1, d2, yLabel;

    if(mode==='disc'){
      d1 = prog.map(p=>p[0]);
      d2 = prog.map(p=>p[1]);
      yLabel = 'Disc Count';
    } else {
      d1 = prog.map(p=>{const t=p[0]+p[1]; return t>0?+(p[0]/t*100).toFixed(1):50;});
      d2 = prog.map(p=>{const t=p[0]+p[1]; return t>0?+(p[1]/t*100).toFixed(1):50;});
      yLabel = 'Win Probability (%)';
    }
    paintChart(labels, d1, d2, g.player_1_agent, g.player_2_agent, yLabel);
  }

  /* Draw average across games */
  function drawAvg(){
    /* Group by matchup so we can normalize agent ordering */
    const byM = {};
    gamesP.forEach(g=>{
      if(!byM[g.matchup]) byM[g.matchup]=[];
      byM[g.matchup].push(g);
    });
    /* Pick the most relevant matchup (prefer GA vs RHEA, else first) */
    const mKey = Object.keys(byM).find(k=>k.includes('genetic')&&k.includes('rhea')) || Object.keys(byM)[0];
    const mGames = byM[mKey];
    const [ca1, ca2] = mKey.split(' vs ');

    /* Normalize each game so series-1 = ca1, series-2 = ca2 */
    const normed = mGames.map(g=>{
      const flip = g.player_1_agent !== ca1;
      return g.score_progression.map(s=> flip ? [s[1],s[0]] : [s[0],s[1]]);
    });

    const maxLen = Math.max(...normed.map(p=>p.length));
    const labels = Array.from({length:maxLen},(_,i)=>i===0?'Start':''+i);
    const a1Vals=[], a2Vals=[];

    for(let i=0;i<maxLen;i++){
      let s1=0,s2=0,cnt=0;
      for(const prog of normed){
        const idx = Math.min(i, prog.length-1);
        s1 += prog[idx][0]; s2 += prog[idx][1]; cnt++;
      }
      const avg1=s1/cnt, avg2=s2/cnt;
      if(mode==='disc'){
        a1Vals.push(+avg1.toFixed(1));
        a2Vals.push(+avg2.toFixed(1));
      } else {
        const t=avg1+avg2;
        a1Vals.push(t>0?+(avg1/t*100).toFixed(1):50);
        a2Vals.push(t>0?+(avg2/t*100).toFixed(1):50);
      }
    }
    const yLabel = mode==='disc'?'Avg Disc Count':'Win Probability (%)';
    paintChart(labels, a1Vals, a2Vals, ca1, ca2, yLabel);
  }

  /* Core Chart.js rendering (matching image style) */
  function paintChart(labels, d1, d2, agent1, agent2, yLabel){
    const c1 = progColor(agent1), c2 = progColor(agent2);

    destroyChart('chartProgression');
    charts.chartProgression = new Chart(canvas,{
      type:'line',
      data:{
        labels,
        datasets:[
          {
            label:nice(agent1),
            data:d1,
            fill:'origin',
            backgroundColor:c1.fill,
            borderColor:c1.border,
            borderWidth:3,
            tension:0.4,
            pointRadius:0,
            pointHoverRadius:6,
            pointHoverBackgroundColor:c1.border,
          },
          {
            label:nice(agent2),
            data:d2,
            fill:'origin',
            backgroundColor:c2.fill,
            borderColor:c2.border,
            borderWidth:3,
            tension:0.4,
            pointRadius:0,
            pointHoverRadius:6,
            pointHoverBackgroundColor:c2.border,
          }
        ]
      },
      options:{
        responsive:true,
        maintainAspectRatio:false,
        interaction:{mode:'index',intersect:false},
        plugins:{
          legend:{position:'top',labels:{usePointStyle:true,pointStyle:'circle',padding:16,font:{size:12,weight:'600'}}},
          tooltip:{
            backgroundColor:'rgba(15,23,42,.95)',
            titleFont:{weight:'700'},
            bodyFont:{size:12},
            padding:12,
            cornerRadius:8,
            callbacks:{
              afterBody(items){
                if(mode==='disc' && items.length>=2){
                  const v1=items[0].parsed.y, v2=items[1].parsed.y, t=v1+v2;
                  if(t>0) return '\nWin prob: '+nice(agent1)+' '+(v1/t*100).toFixed(1)+'%  ·  '+nice(agent2)+' '+(v2/t*100).toFixed(1)+'%';
                }
                return '';
              }
            }
          }
        },
        scales:{
          y:{
            beginAtZero:true,
            ...(mode==='prob'?{min:0,max:100}:{}),
            title:{display:true,text:yLabel,font:{weight:'600'}},
            grid:{color:'rgba(0,0,0,.04)'},
            ticks:{font:{size:11}}
          },
          x:{
            title:{display:true,text:'Move',font:{weight:'600'}},
            grid:{display:false},
            ticks:{maxTicksLimit:25,font:{size:11}}
          }
        }
      }
    });
  }

  /* Initial render */
  draw();
}

/* PARTICIPANT ANALYSIS */

const LIKERT_LABELS = {
  difficulty:      {name:'Difficulty',      low:'Very Easy',          high:'Very Hard'},
  aggressiveness:  {name:'Aggressiveness',  low:'Very Passive',       high:'Very Aggressive'},
  predictability:  {name:'Predictability',  low:'Very Unpredictable', high:'Very Predictable'},
  intelligence:    {name:'Intelligence',    low:'Very Unintelligent', high:'Very Intelligent'},
  enjoyment:       {name:'Enjoyment',       low:'Not Enjoyable',      high:'Very Enjoyable'},
};

function _groupByAgent(games){
  const byAgent = {};
  for(const g of games){
    const agent = g.true_agent || (g.player_1_agent === 'human_player' ? g.player_2_agent : g.player_1_agent);
    if(!byAgent[agent]) byAgent[agent] = [];
    byAgent[agent].push(g);
  }
  return byAgent;
}

function _humanScore(g){
  return g.player_1_agent === 'human_player' ? g.player_1_score : g.player_2_score;
}

function _aiScore(g){
  return g.player_1_agent === 'human_player' ? g.player_2_score : g.player_1_score;
}

function _outcomeLabel(g){
  if(g.winner === 'human_player') return {text:'Win', cls:'outcome-win'};
  if(g.winner === 'draw') return {text:'Draw', cls:'outcome-draw'};
  return {text:'Loss', cls:'outcome-loss'};
}

function _likertBarHtml(key, meta, val, color){
  if(val == null) return '';
  const pct = ((val - 1) / 6 * 100);
  const fillStyle = color ? `background:${color};opacity:0.5` : '';
  const markerBg = color || '';
  const markerStyle = markerBg ? `background:${markerBg};box-shadow:0 2px 4px rgba(0,0,0,0.15)` : '';
  return `
    <div class="likert-bar-row">
      <div class="likert-bar-label">${meta.name}</div>
      <div class="likert-bar-track">
        <div class="likert-bar-fill" style="width:${pct}%${fillStyle ? ';'+fillStyle : ''}"></div>
        <div class="likert-bar-marker" style="left:${pct}%">
          <span class="likert-bar-val"${markerStyle ? ' style="'+markerStyle+'"' : ''}>${val.toFixed(1)}</span>
        </div>
      </div>
      <div class="likert-bar-ends">
        <span>${meta.low}</span><span>${meta.high}</span>
      </div>
    </div>`;
}

function renderParticipantSection(rawData, filename){
  const section = document.getElementById('participantSection');
  const games = rawData.games || [];

  const hasParticipants = games.some(g => g.participant_id);
  const isHumanFile = (filename || '').startsWith('human_');

  if(!hasParticipants && !isHumanFile){
    section.style.display = 'none';
    return;
  }
  section.style.display = '';

  const byPid = {};
  for(const g of games){
    const pid = g.participant_id || 'Unknown';
    if(!byPid[pid]) byPid[pid] = [];
    byPid[pid].push(g);
  }

  const pids = Object.keys(byPid);
  const isMulti = pids.length > 1;
  const sourceParticipants = rawData.summary?.source_participants || [];

  document.getElementById('participantSingle').style.display = isMulti ? 'none' : '';
  document.getElementById('participantMulti').style.display = isMulti ? '' : 'none';

  if(isMulti){
    renderMultiParticipant(pids, byPid, sourceParticipants, rawData);
  } else {
    const pid = pids[0] || (isHumanFile ? filename.replace('human_','').replace('.json','') : 'Unknown');
    const pGames = byPid[pids[0]] || games;
    document.getElementById('participantTitle').textContent = `👤 Participant: ${pid}`;
    document.getElementById('participantSubtitle').textContent = `${pGames.length} game${pGames.length!==1?'s':''} recorded`;
    renderSingleParticipant(pid, pGames, rawData);
  }
}

function renderSingleParticipant(pid, games, rawData){
  renderParticipantOverview(pid, games, document.getElementById('participantOverview'));
  renderPerAgentDetail(games, document.getElementById('participantFeedbackSection'),
    document.getElementById('participantLikertBars'), document.getElementById('participantStyleDescriptions'));
  renderAgentBreakdown(games, document.getElementById('participantAgentBreakdown'));
  renderEndOfStudySurvey(rawData, document.getElementById('participantEndSurvey'));
}

function renderParticipantOverview(pid, games, container){
  const wins = games.filter(g => g.winner === 'human_player').length;
  const losses = games.filter(g => g.winner !== 'human_player' && g.winner !== 'draw').length;
  const draws = games.filter(g => g.winner === 'draw').length;
  const winRate = games.length ? (wins / games.length * 100) : 0;

  const humanScores = games.map(g => _humanScore(g));
  const avgScore = humanScores.length ? humanScores.reduce((a,b)=>a+b,0)/humanScores.length : 0;

  const fbCount = games.filter(g => g.feedback).length;

  container.innerHTML = `
    <div class="participant-stat-cards">
      <div class="participant-stat">
        <div class="participant-stat-label">Win Rate</div>
        <div class="participant-stat-value" style="color:var(--success)">${winRate.toFixed(0)}%</div>
        <div class="participant-stat-detail">${wins}W / ${losses}L / ${draws}D</div>
      </div>
      <div class="participant-stat">
        <div class="participant-stat-label">Avg Score</div>
        <div class="participant-stat-value">${avgScore.toFixed(1)}</div>
        <div class="participant-stat-detail">discs per game</div>
      </div>
      <div class="participant-stat">
        <div class="participant-stat-label">Games</div>
        <div class="participant-stat-value">${games.length}</div>
        <div class="participant-stat-detail">${fbCount} with feedback</div>
      </div>
    </div>`;
}

/* Per-Agent Detail: side-by-side game results + Likert for each AI */
function renderPerAgentDetail(games, section, barsContainer, styleContainer){
  const byAgent = _groupByAgent(games);
  const agents = Object.keys(byAgent);

  if(!agents.length){
    section.style.display = 'none';
    return;
  }
  section.style.display = '';

  let html = '';

  html += '<div class="agent-detail-columns">';
  for(const agent of agents){
    const ag = byAgent[agent];
    const color = (C[agent]||C.random_agent).border;
    const agentNice = nice(agent);

    html += `<div class="agent-detail-col">`;
    html += `<div class="agent-detail-header" style="border-color:${color}">
      <span class="agent-detail-dot" style="background:${color}"></span>
      <span class="agent-detail-name">vs ${agentNice}</span>
    </div>`;

    for(let i = 0; i < ag.length; i++){
      const g = ag[i];
      const oc = _outcomeLabel(g);
      const hs = _humanScore(g);
      const as = _aiScore(g);
      html += `
        <div class="agent-game-card">
          <div class="agent-game-card-top">
            <span class="agent-game-num">Game ${g.game_id || (i+1)}</span>
            <span class="agent-game-outcome ${oc.cls}">${oc.text}</span>
          </div>
          <div class="agent-game-score">You ${hs} – ${as} AI</div>
          <div class="agent-game-meta">${g.total_moves} moves · ${new Date(g.timestamp).toLocaleString()}</div>`;

      if(g.feedback){
        html += `<div class="agent-game-likert">`;
        for(const [key, meta] of Object.entries(LIKERT_LABELS)){
          const v = g.feedback[key];
          if(v == null) continue;
          html += _likertBarHtml(key, meta, v, color);
        }
        html += `</div>`;

        if(g.feedback.style_description){
          html += `<div class="agent-game-style">
            <span class="style-desc-label">Playing Style</span>
            <span class="style-desc-text">"${g.feedback.style_description}"</span>
          </div>`;
        }
      }

      html += `</div>`;
    }

    html += `</div>`;
  }
  html += '</div>';

  barsContainer.innerHTML = html;
  styleContainer.style.display = 'none';
}

function renderAgentBreakdown(games, container){
  const byAgent = _groupByAgent(games);
  const agents = Object.keys(byAgent);

  if(!agents.length){
    container.style.display = 'none';
    return;
  }
  container.style.display = '';

  let html = '<h3 style="margin-bottom:12px;font-size:1rem;font-weight:700;color:var(--txt)">Comparison Summary</h3>';
  html += '<div class="agent-comparison-table"><table class="agent-cmp-tbl"><thead><tr><th></th>';
  for(const agent of agents){
    const color = (C[agent]||C.random_agent).border;
    html += `<th style="color:${color}">${nice(agent)}</th>`;
  }
  html += '</tr></thead><tbody>';

  const rows = [
    {label: 'Result', fn: ag => {
      const w = ag.filter(g=>g.winner==='human_player').length;
      const l = ag.filter(g=>g.winner!=='human_player'&&g.winner!=='draw').length;
      const d = ag.filter(g=>g.winner==='draw').length;
      return `${w}W / ${l}L / ${d}D`;
    }},
    {label: 'Win Rate', fn: ag => {
      const w = ag.filter(g=>g.winner==='human_player').length;
      return ag.length ? `${(w/ag.length*100).toFixed(0)}%` : '—';
    }},
    {label: 'Human Avg Score', fn: ag => {
      const scores = ag.map(g=>_humanScore(g));
      return scores.length ? scores.reduce((a,b)=>a+b,0)/scores.length : 0;
    }, fmt: v => typeof v==='number' ? v.toFixed(1) : v},
    {label: 'AI Avg Score', fn: ag => {
      const scores = ag.map(g=>_aiScore(g));
      return scores.length ? scores.reduce((a,b)=>a+b,0)/scores.length : 0;
    }, fmt: v => typeof v==='number' ? v.toFixed(1) : v},
  ];

  for(const [key, meta] of Object.entries(LIKERT_LABELS)){
    rows.push({
      label: `Avg ${meta.name}`,
      fn: ag => {
        const fb = ag.filter(g=>g.feedback&&g.feedback[key]!=null);
        if(!fb.length) return '—';
        return fb.reduce((s,g)=>s+g.feedback[key],0)/fb.length;
      },
      fmt: v => typeof v==='number' ? `${v.toFixed(1)} / 7` : v
    });
  }

  for(const row of rows){
    html += `<tr><td class="cmp-row-label">${row.label}</td>`;
    for(const agent of agents){
      const val = row.fn(byAgent[agent]);
      const display = row.fmt ? row.fmt(val) : val;
      html += `<td>${display}</td>`;
    }
    html += '</tr>';
  }

  html += '</tbody></table></div>';
  container.innerHTML = html;
}

/* End-of-study survey display */
function renderEndOfStudySurvey(rawData, container){
  if(!container) return;
  const survey = rawData?.end_of_study_survey;
  if(!survey){
    container.style.display = 'none';
    return;
  }
  container.style.display = '';

  const prefMap = {game1:'Game 1 opponent', game2:'Game 2 opponent', no_preference:'No preference'};
  const challMap = {game1:'Game 1 opponent', game2:'Game 2 opponent', about_same:'About the same'};

  const games = rawData.games || [];
  const g1Agent = games[0] ? nice(games[0].true_agent || games[0].player_2_agent || 'AI') : 'Game 1 AI';
  const g2Agent = games[1] ? nice(games[1].true_agent || games[1].player_2_agent || 'AI') : 'Game 2 AI';

  const prefLabel = prefMap[survey.preference] || survey.preference || '—';
  const challLabel = challMap[survey.challenge] || survey.challenge || '—';

  const prefDetail = survey.preference === 'game1' ? g1Agent : survey.preference === 'game2' ? g2Agent : '';
  const challDetail = survey.challenge === 'game1' ? g1Agent : survey.challenge === 'game2' ? g2Agent : '';

  let html = `
    <h3 style="margin:24px 0 12px;font-size:1rem;font-weight:700;color:var(--txt)">📝 End-of-Study Survey</h3>
    <div class="eos-grid">
      <div class="eos-card">
        <div class="eos-label">Othello Experience</div>
        <div class="eos-value">${survey.experience || '—'}</div>
      </div>
      <div class="eos-card">
        <div class="eos-label">Preferred Opponent</div>
        <div class="eos-value">${prefLabel}</div>
        ${prefDetail ? `<div class="eos-detail">(${prefDetail})</div>` : ''}
      </div>
      <div class="eos-card">
        <div class="eos-label">More Challenging</div>
        <div class="eos-value">${challLabel}</div>
        ${challDetail ? `<div class="eos-detail">(${challDetail})</div>` : ''}
      </div>
    </div>`;

  if(survey.differences){
    html += `<div class="eos-text-block">
      <div class="eos-text-label">Differences Noticed</div>
      <div class="eos-text-content">"${survey.differences}"</div>
    </div>`;
  }
  if(survey.comments){
    html += `<div class="eos-text-block">
      <div class="eos-text-label">Additional Comments</div>
      <div class="eos-text-content">"${survey.comments}"</div>
    </div>`;
  }

  container.innerHTML = html;
}

function renderMultiParticipant(pids, byPid, sourceParticipants, rawData){
  document.getElementById('participantTitle').textContent = `👥 Participant Analysis (${pids.length} participants)`;
  const totalGames = Object.values(byPid).reduce((s,arr)=>s+arr.length, 0);
  document.getElementById('participantSubtitle').textContent = `${totalGames} total games across ${pids.length} participants`;

  let compHtml = '<div class="participant-comparison-grid">';
  for(const pid of pids){
    const games = byPid[pid];
    const wins = games.filter(g => g.winner === 'human_player').length;
    const losses = games.filter(g => g.winner !== 'human_player' && g.winner !== 'draw').length;
    const draws = games.filter(g => g.winner === 'draw').length;
    const wr = games.length ? (wins / games.length * 100) : 0;
    const fbGames = games.filter(g => g.feedback);

    const byAgent = _groupByAgent(fbGames);
    let fbHtml = '';
    for(const [agent, ag] of Object.entries(byAgent)){
      const color = (C[agent]||C.random_agent).border;
      const vals = {};
      for(const key of Object.keys(LIKERT_LABELS)){
        const v = ag.filter(g=>g.feedback&&g.feedback[key]!=null);
        vals[key] = v.length ? (v.reduce((s,g)=>s+g.feedback[key],0)/v.length).toFixed(1) : '—';
      }
      fbHtml += `<div class="participant-comp-agent-fb" style="border-left:3px solid ${color};padding-left:8px;margin-top:6px">
        <div style="font-size:0.72rem;font-weight:700;color:${color};margin-bottom:2px">${nice(agent)}</div>
        <div class="participant-comp-fb">
          ${Object.entries(LIKERT_LABELS).map(([k,m])=>`<span title="${m.name}">${m.name.slice(0,4)}: ${vals[k]}</span>`).join('')}
        </div>
      </div>`;
    }

    compHtml += `
      <div class="participant-comp-card">
        <div class="participant-comp-name">${pid}</div>
        <div class="participant-comp-wr">${wr.toFixed(0)}%<span class="participant-comp-label">win rate</span></div>
        <div class="participant-comp-stats">${wins}W / ${losses}L / ${draws}D — ${games.length} games</div>
        ${fbHtml}
      </div>`;
  }
  compHtml += '</div>';
  document.getElementById('participantComparison').innerHTML = compHtml;

  let tabsHtml = '';
  pids.forEach((pid, i) => {
    tabsHtml += `<button class="participant-tab${i===0?' active':''}" data-pid="${pid}">${pid} (${byPid[pid].length})</button>`;
  });
  const tabsEl = document.getElementById('participantTabs');
  tabsEl.innerHTML = tabsHtml;

  const contentEl = document.getElementById('participantTabContent');

  function showTab(pid){
    tabsEl.querySelectorAll('.participant-tab').forEach(t => t.classList.toggle('active', t.dataset.pid===pid));
    const games = byPid[pid];
    let html = '<div style="margin-top:16px">';
    html += '<div id="_mpOverview"></div>';
    html += '<div id="_mpFeedbackSection"><h3 style="margin:20px 0 12px;font-size:1rem;font-weight:700;color:var(--txt)">Per-Agent Results & Feedback</h3><div id="_mpLikertBars"></div><div id="_mpStyleDesc" style="margin-top:16px"></div></div>';
    html += '<div id="_mpAgentBreakdown" style="margin-top:20px"></div>';
    html += '<div id="_mpEndSurvey"></div>';
    html += '</div>';
    contentEl.innerHTML = html;

    renderParticipantOverview(pid, games, document.getElementById('_mpOverview'));
    renderPerAgentDetail(games, document.getElementById('_mpFeedbackSection'),
      document.getElementById('_mpLikertBars'), document.getElementById('_mpStyleDesc'));
    renderAgentBreakdown(games, document.getElementById('_mpAgentBreakdown'));
    renderEndOfStudySurvey(rawData, document.getElementById('_mpEndSurvey'));
  }

  tabsEl.querySelectorAll('.participant-tab').forEach(t => {
    t.onclick = () => showTab(t.dataset.pid);
  });

  if(pids.length) showTab(pids[0]);
}

/* MAIN RENDER ORCHESTRATOR */
function renderAll(rawData, filterMatchup='all', filterBudget='all', filterDepth='all'){
  window._activeMatchup = filterMatchup;
  window._activeBudget = filterBudget;
  window._activeDepth = filterDepth;

  const allGames = rawData.games||[];

  /* Extract budgets and depths from the full dataset (before any filtering) */
  const allBudgets = extractBudgets(allGames);
  renderBudgetFilter(allBudgets, filterBudget);

  const allDepths = extractDepths(allGames);
  renderDepthFilter(allDepths, filterDepth);

  const data = processData(rawData, filterMatchup, filterBudget, filterDepth);

  /* Determine matchup keys from pre-filtered games for the matchup bar */
  let preFiltered = allGames;
  if(filterBudget && filterBudget!=='all'){
    preFiltered = preFiltered.filter(g=>getGameBudgetKey(g)===filterBudget);
  }
  if(filterDepth && filterDepth!=='all'){
    preFiltered = preFiltered.filter(g=>getGameDepthKey(g)===filterDepth);
  }
  const allKeys = [...new Set(preFiltered.map(g=>g.matchup))].sort();
  renderFilters(allKeys, filterMatchup);

  if(!data.games.length){
    document.getElementById('emptyState').style.display='';
    return;
  }
  document.getElementById('emptyState').style.display='none';

  renderCards(data);
  renderWinRateChart(data);
  renderAvgScoreChart(data);
  renderTimeChart(data);
  renderMaxTimeChart(data);
  renderProgressionChart(data);
  renderH2H(data);
  renderOverallChart(data);
  renderTable(data);
}

/* FILE SUMMARY */
function renderFileSummary(rawData){
  const wrap = document.getElementById('fileSummary');
  const inner = document.getElementById('fileSummaryInner');
  const summary = rawData.summary;

  if(!summary || !summary.batches || !summary.batches.length){
    wrap.style.display='none';
    return;
  }

  wrap.style.display='';
  const batches = summary.batches;
  let html = '<div class="summary-title">Experiment Summary</div><div class="summary-batches">';
  batches.forEach((b, i) => {
    const matchupNames = (b.matchups||[]).map(m => {
      return m.split(' vs ').map(a => nice(a.trim())).join(' vs ');
    }).join(', ');

    let detail = `<strong>${b.total_games} game${b.total_games!==1?'s':''}</strong> — ${matchupNames}`;

    const extras = [];
    if(b.time_limit_p1 || b.time_limit_p2){
      const t1 = b.time_limit_p1||0, t2 = b.time_limit_p2||0;
      if(t1===t2 && t1) extras.push(`${t1}s/move`);
      else {
        if(t1) extras.push(`P1 ${t1}s/move`);
        if(t2) extras.push(`P2 ${t2}s/move`);
      }
    } else if(b.time_limit){
      extras.push(`${b.time_limit}s budget`);
    }
    if(b.seed!=null) extras.push(`seed ${b.seed}`);
    if(extras.length) detail += ' <span class="summary-extras">'+extras.join(' · ')+'</span>';

    html += `<div class="summary-batch">${detail}</div>`;
  });
  html += '</div>';
  inner.innerHTML = html;
}

/* DATA FILE PICKER */
let _dataFiles = [];
let _currentFile = null;

async function loadDataFileList(){
  try {
    const res = await fetch('/api/data-files?t='+Date.now(), {cache:'no-store'});
    _dataFiles = await res.json();
  } catch {
    _dataFiles = [];
  }
  populateFileSelect();
}

function populateFileSelect(){
  const sel = document.getElementById('dataFileSelect');
  sel.innerHTML = '';

  if(_dataFiles.length === 0){
    sel.add(new Option('No data files yet', ''));
    return;
  }

  _dataFiles.forEach(f => {
    const label = `${f.filename}  (${f.game_count} games)`;
    sel.add(new Option(label, f.filename));
  });

  if(_currentFile){
    sel.value = _currentFile;
  }
}

async function loadFileData(filename){
  _currentFile = filename;
  _tableState = {sortKey:'game_id', sortAsc:false, filters:{}};
  try {
    const res = await fetch(`./data/${filename}?t=`+Date.now(), {cache:'no-store'});
    if(!res.ok) throw new Error(res.statusText);
    window._rawData = await res.json();
  } catch(e) {
    console.warn('Could not fetch data file:', e);
    window._rawData = {games:[], summary:{batches:[]}, last_updated:null};
  }

  if(window._rawData.last_updated){
    const d = new Date(window._rawData.last_updated);
    document.getElementById('lastUpdated').textContent =
      'Last updated: '+d.toLocaleDateString()+' '+d.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
  } else {
    document.getElementById('lastUpdated').textContent = '';
  }

  renderFileSummary(window._rawData);
  renderParticipantSection(window._rawData, filename);
  renderAll(window._rawData);
}

/* DASHBOARD MERGE TOOL */
let _dashMergeFiles = [];

function initDashMerge(){
  document.getElementById('mergeToggleBtn').addEventListener('click', () => {
    const panel = document.getElementById('dashMergePanel');
    const btn = document.getElementById('mergeToggleBtn');
    if(panel.style.display === 'none'){
      panel.style.display = '';
      btn.textContent = 'Hide ▴';
    } else {
      panel.style.display = 'none';
      btn.textContent = 'Show ▾';
    }
  });

  document.getElementById('dashMergeSelect').addEventListener('change', (e) => {
    const val = e.target.value;
    if(!val || _dashMergeFiles.includes(val)) return;
    _dashMergeFiles.push(val);
    e.target.value = '';
    renderDashMerge();
  });

  document.getElementById('dashMergeBtn').addEventListener('click', doDashMerge);
}

function populateDashMergeSelect(){
  const sel = document.getElementById('dashMergeSelect');
  sel.innerHTML = '<option value="">— select a file —</option>';

  const agentFiles = _dataFiles.filter(f => !f.filename.startsWith('human_'));
  for(const f of agentFiles){
    if(_dashMergeFiles.includes(f.filename)) continue;
    const label = `${f.filename}  (${f.game_count} games)`;
    sel.add(new Option(label, f.filename));
  }
}

function renderDashMerge(){
  populateDashMergeSelect();

  const container = document.getElementById('dashMergeSelected');
  const empty = document.getElementById('dashMergeEmpty');
  const btn = document.getElementById('dashMergeBtn');

  if(!_dashMergeFiles.length){
    container.innerHTML = '';
    empty.style.display = '';
    btn.disabled = true;
    btn.textContent = '🔀 Merge';
    return;
  }

  empty.style.display = 'none';
  let totalGames = 0;
  let html = '';
  for(const fname of _dashMergeFiles){
    const info = _dataFiles.find(f => f.filename === fname);
    const count = info ? info.game_count : 0;
    totalGames += count;
    html += `<div class="dash-merge-tag">
      <span class="dash-merge-tag-name">${fname}</span>
      <span class="dash-merge-tag-count">${count} games</span>
      <button class="dash-merge-tag-remove" onclick="_removeDashMergeFile('${fname}')">×</button>
    </div>`;
  }
  container.innerHTML = html;

  btn.disabled = _dashMergeFiles.length < 2;
  btn.textContent = _dashMergeFiles.length >= 2
    ? `🔀 Merge ${_dashMergeFiles.length} Files (${totalGames} games)`
    : '🔀 Merge';
}

function _removeDashMergeFile(fname){
  _dashMergeFiles = _dashMergeFiles.filter(f => f !== fname);
  renderDashMerge();
}

async function doDashMerge(){
  const output = document.getElementById('dashMergeOutput').value.trim();
  const fb = document.getElementById('dashMergeFeedback');

  if(_dashMergeFiles.length < 2){
    _showDashMergeFb(fb, 'Select at least 2 files', 'danger');
    return;
  }
  if(!output){
    _showDashMergeFb(fb, 'Enter an output filename', 'danger');
    return;
  }

  const btn = document.getElementById('dashMergeBtn');
  btn.disabled = true;
  btn.textContent = 'Merging…';

  try {
    const res = await fetch('/api/merge-files', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({files: _dashMergeFiles, output}),
    });
    const data = await res.json();
    if(!res.ok){
      _showDashMergeFb(fb, data.error || 'Merge failed', 'danger');
    } else {
      _showDashMergeFb(fb, `Merged ${data.game_count} games into <strong>${data.filename}</strong>`, 'success');
      document.getElementById('dashMergeOutput').value = '';
      _dashMergeFiles = [];
      await loadDataFileList();
      renderDashMerge();
      loadFileData(data.filename);
    }
  } catch(err) {
    _showDashMergeFb(fb, 'Network error: ' + err.message, 'danger');
  }

  renderDashMerge();
}

function _showDashMergeFb(el, html, type){
  el.style.display = '';
  el.className = `study-feedback study-feedback-${type}`;
  el.innerHTML = html;
  setTimeout(() => el.style.display = 'none', 6000);
}

/* BOOTSTRAP */
(async function boot(){
  await loadDataFileList();
  initDashMerge();
  renderDashMerge();

  const sel = document.getElementById('dataFileSelect');
  sel.addEventListener('change', () => {
    if(sel.value) loadFileData(sel.value);
  });

  if(_dataFiles.length > 0){
    await loadFileData(_dataFiles[0].filename);
  } else {
    /* Legacy fallback: try game_data.json */
    try{
      const res = await fetch('./game_data.json?t='+Date.now(), {cache:'no-store'});
      if(res.ok){
        window._rawData = await res.json();
        if(window._rawData.last_updated){
          const d = new Date(window._rawData.last_updated);
          document.getElementById('lastUpdated').textContent =
            'Last updated: '+d.toLocaleDateString()+' '+d.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
        }
        renderAll(window._rawData);
        return;
      }
    }catch{}
    window._rawData = {games:[], summary:{batches:[]}, last_updated:null};
    renderAll(window._rawData);
  }
})();
