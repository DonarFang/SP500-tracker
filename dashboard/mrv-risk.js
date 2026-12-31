/* Independent MRV view. No trading engine globals or decisions are changed. */
(() => {
  'use strict';
  const names = {light:'轻度', moderate:'中度', severe:'严重'};
  const esc = x => String(x ?? '—').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let current = null, cached = null, request = 0;
  const endpoint = new URL('../exports/mrv/', document.baseURI);
  async function get(name, optional=false) {
    const r = await fetch(new URL(name + '?t=' + Date.now(), endpoint), {cache:'no-store'});
    if (!r.ok) { if(optional && r.status===404)return null; throw Error(name + ' HTTP ' + r.status); }
    return r.json();
  }
  // MRV 14-calendar-day outlook; read-only, independent of the frozen prediction.
  const evNames={CPI:'CPI（消费者价格指数）',NFP:'非农就业报告',FOMC:'FOMC 利率决议'};
  const dayMs=86400000;
  const shift=(day,n)=>new Date(Date.parse(day+'T00:00:00Z')+n*dayMs).toISOString().slice(0,10);
  const weekday=day=>new Date(day+'T00:00:00Z').getUTCDay();
  const nyDay=(now=new Date())=>{
    const fields=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(now).map(x=>[x.type,x.value]));
    return fields.year+'-'+fields.month+'-'+fields.day;
  };
  let outlookDay='',outlookSeq=0,outlookHTML='';
  const title14='<h3>未来两周重要数据与事件</h3>';
  function paint14(html){
    outlookHTML=html;
    const slot=current?.querySelector('[data-mrv-outlook]');
    if(slot)slot.innerHTML=html;
  }
  async function calendarFile(path,optional=false){
    const res=await fetch(new URL('../'+path,document.baseURI),{cache:'no-store'});
    if(optional&&res.status===404)return null;
    if(!res.ok)throw Error('HTTP '+res.status);
    return res.json();
  }
  function sessions(cal){
    if(cal?.market_timezone!=='America/New_York'||!cal.coverage_start||!cal.coverage_end||!Array.isArray(cal.full_day_closures)||!Array.isArray(cal.extraordinary_full_day_closures))throw Error('交易日历格式异常');
    const closed=new Set([...cal.full_day_closures,...cal.extraordinary_full_day_closures]);
    return d=>{
      if(d<cal.coverage_start||d>cal.coverage_end)throw Error('交易日历覆盖不足');
      return ![0,6].includes(weekday(d))&&!closed.has(d);
    };
  }
  function window14(start,session){
    const end=shift(start,13); let left=shift(start,-1);
    while(!session(left))left=shift(left,-1);
    session(end);
    return {start,end,left};
  }
  function rows14(win,events,session){
    const rows=new Map();
    function add(d,s){if(d<win.start||d>win.end)return;if(!rows.has(d))rows.set(d,new Set());rows.get(d).add(s);}
    for(const e of events){
      if(e.date<win.left||e.date>win.end)continue;
      add(e.date,evNames[e.event]+' · 发布日'+(session(e.date)?'':'（美股休市）'));
      let after=shift(e.date,1);
      while(after<=win.end&&!session(after))after=shift(after,1);
      add(after,evNames[e.event]+' · 发布后首个交易日（'+e.date+' 发布）');
    }
    return [...rows].sort(([a],[b])=>a.localeCompare(b));
  }
  async function scheduleYear(y){
    const base='data/mrv/event-calendar/'+(y===2026?'':'years/'+y+'/');
    const statePromise=calendarFile(base+'review-state.json',true).catch(()=>({status:'UNKNOWN'}));
    let c=await calendarFile(base+'active.json',true);
    if(!c&&y===2026)c=await calendarFile('config/mrv/event-calendar-2026.json');
    if(c?.schema!=='MRV_LOCAL_EVENTS_1'||c.timezone!=='America/New_York'||c.coverage_start!==y+'-01-01'||c.coverage_end!==y+'-12-31'||!Number.isFinite(Date.parse(c.verified_utc))||!Array.isArray(c.events)||!['CPI','NFP','FOMC'].every(k=>c.events.some(e=>e.event===k))||c.events.some(e=>!Object.hasOwn(evNames,e.event)||!/^\d{4}-\d{2}-\d{2}$/.test(e.date)||e.date<c.coverage_start||e.date>c.coverage_end||!Number.isFinite(Date.parse(e.date))||shift(e.date,0)!==e.date))throw Error('年度事件日历未就绪');
    const state=(await statePromise)?.status;
    const warn=state==='CHANGES_PENDING_APPROVAL'?'变更待确认':state==='FAILED'?'最近复核失败':state==='UNKNOWN'?'复核状态未知':Date.now()>=Date.parse(c.verified_utc)+14*dayMs?'复核逾期':'';
    return {events:c.events,note:y+' 年日历核实于 '+c.verified_utc.slice(0,10)+(warn?'，'+warn+'；沿用已核实版本。':'。'),warn};
  }
  async function refresh14(force=false){
    const start=nyDay();
    if(start===outlookDay&&!force)return;
    outlookDay=start;const seq=++outlookSeq,end=shift(start,13);
    const lead=title14+'<p class="mrv-muted">'+start+' 至 '+end+' · 美东日期，含今天</p>';
    paint14(lead+'<p class="mrv-muted">正在读取事件日历…</p>');
    try{
      const session=sessions(await calendarFile('config/live_calendar/us_equity_calendar_v1.0.json'));
      const win=window14(start,session), years=[];
      for(let y=Number(win.left.slice(0,4));y<=Number(end.slice(0,4));y++)years.push(y);
      const snapshots=await Promise.all(years.map(y=>scheduleYear(y).catch(()=>({events:[],warn:true,missing:true,note:y+' 年日历不可用，该年度的发布日及其后续交易日可能遗漏。'}))));
      if(seq!==outlookSeq)return;
      const rows=rows14(win,snapshots.flatMap(s=>s.events),session);
      const notes=snapshots.map(s=>'<span>'+esc(s.note)+'</span>').join(' ');
      const warn=snapshots.some(s=>s.warn);
      const notice='<p class="'+(warn?'mrv-warning j4-notice':'mrv-muted')+'">'+notes+(snapshots.some(s=>s.warn&&!s.missing)?' 近期改期可能尚未纳入。':'')+'</p>';
      // Split only the text cells produced by rows14; do not rederive any event dates.
      const table=rows.length?'<div class="mrv-table"><table><thead><tr><th scope="col">美东日期</th><th scope="col">当天发布</th><th scope="col">发布后首个交易日</th></tr></thead><tbody>'+rows.map(([d,items])=>{
        const released=[],following=[];
        for(const item of items){
          const [label,kind]=item.split(' · ');
          if(kind.startsWith('发布后首个交易日'))following.push(esc(label+kind.slice('发布后首个交易日'.length)));
          else released.push(esc(label+kind.slice('发布日'.length)));
        }
        return '<tr><th scope="row">'+esc(d.slice(5).replace('-','/'))+'（周'+'日一二三四五六'[weekday(d)]+'）'+(d===start?'<small class="j4-today">今天</small>':'')+'</th><td>'+(released.join('<br>')||'—')+'</td><td>'+(following.join('<br>')||'—')+'</td></tr>';
      }).join('')+'</tbody></table></div>':
        '<p>'+ (snapshots.some(s=>s.missing)?'日历覆盖不完整，无法确认此期间是否有事件。':'现用日历未列出这三类发布日或其后首个交易日。')+'</p>';
      paint14(lead+notice+table);
    }catch(e){if(seq===outlookSeq)paint14(lead+'<p class="mrv-warning">两周展望暂不可用（'+esc(e.message)+'），请点“刷新显示”重试。</p>');}
  }
  const reasons={S1:'S1 · VIX 均线上升，SPX 换向',S2HL:'S2-HL · 趋势与高低价结构同时预警',E3:'E3 · 五日上涨后收盘趋平',EVENT:'事件日历优先',BASE:'沿用基础预警',HIGH_VIX:'VIX > 20，沿用基础预警',CALENDAR_HOLD:'日历未通过复核，沿用基础预警',PASS:'未触发升档'};
  const gradeName=g=>'<b class="mrv-'+esc(g)+'">'+esc(names[g])+'</b>';
  const ratio=(a,b)=>b?a+'/'+b+' · '+(100*a/b).toFixed(1)+'%':'—';
  function accuracy(list){
    const hit=list.filter(r=>r.final_grade===r.actual.close_grade);
    const rate=g=>ratio(hit.filter(r=>r.final_grade===g).length,list.filter(r=>r.final_grade===g).length);
    const recall=g=>ratio(hit.filter(r=>r.final_grade===g).length,list.filter(r=>r.actual.close_grade===g).length);
    return '<div class="mrv-table"><table><thead><tr><th>收盘等级</th><th>报出时有多准</th><th>实际发生时认出多少</th></tr></thead><tbody>'+
      Object.keys(names).map(g=>'<tr><th>'+gradeName(g)+'</th><td>'+rate(g)+'</td><td>'+recall(g)+'</td></tr>').join('')+
      '</tbody></table></div><p class="mrv-muted">收盘判对 '+ratio(hit.length,list.length)+'　·　含事件上调，— 表示没有样本</p>';
  }
  function stats(hist){
    const done=hist.filter(r=>r.actual);
    const live=done.filter(r=>r.evidence==='PREOPEN');
    const replay=done.filter(r=>r.evidence==='REPLAY');
    const fixed=replay.filter(r=>r.target_date>='2026-12-03'&&r.target_date<='2026-12-30');
    const show=live.length?live:fixed.length?fixed:replay;
    if(!show.length)return '';
    const span=rows=>esc(rows[0].target_date)+' 至 '+esc(rows[rows.length-1].target_date);
    const local=live.filter(r=>r.vix<=20&&r.calendar_ok&&!r.events.length);
    return '<details class="c1-stats" data-key="rates"><summary>收盘三档准确率 · '+(live.length?'开盘前留存':'历史回放')+' · '+ratio(show.filter(r=>r.actual.close_grade===r.final_grade).length,show.length)+'</summary>'+
    '<p class="mrv-muted">'+span(show)+(live.length?' · 仅已结算的首次预警':' · 不计入前瞻表现')+'</p>'+accuracy(show)+
    (local.length?'<details data-key="local"><summary>前收 VIX ≤ 20 · 日历正常 · 排除事件窗口</summary>'+accuracy(local)+'</details>':'')+
    (fixed.length&&live.length?'<details data-key="dec"><summary>历史回放 · '+span(fixed)+'</summary>'+accuracy(fixed)+'</details>':'')+'</details>';
  }
  function historyTable(h){
    return '<details data-key="history"><summary>C1 逐日预警与收盘结果</summary><p class="mrv-muted">收盘实际按收盘涨跌幅判定。中度按收盘、严重按盘中优先的结果另列为“综合”。回放不是当时的 C1 预警。</p><div class="mrv-table"><table><thead><tr><th>目标日</th><th>预警</th><th>收盘涨跌</th><th>收盘实际</th><th>综合</th><th>记录</th></tr></thead><tbody>'+
      h.slice().reverse().map(r=>'<tr><td>'+esc(r.target_date)+'</td><td>'+gradeName(r.final_grade)+'</td><td>'+(r.actual?((r.actual.close/r.prev-1)*100).toFixed(2)+'%':'—')+'</td><td>'+(r.actual?gradeName(r.actual.close_grade):'待结算')+'</td><td>'+(r.actual?gradeName(r.actual.hybrid):'—')+'</td><td>'+(r.evidence==='PREOPEN'?'开盘前':'回放')+' · '+esc(reasons[r.reason])+'</td></tr>').join('')+'</tbody></table></div></details>';
  }


  function render(data) {
    if(!current || !current.isConnected)return;
    const {status:s,prediction:p,history:h,preparation:a,error}=data;
    const now=Date.now();
    const stale=p && now>=Date.parse(p.data_ready_utc);
    const ended=p && now>=Date.parse(p.target_close_utc);
    const blocked=error || !s || s.status!=='READY' || s.model!=='J4-LV-C1' || p?.model!=='J4-LV-C1' || !p || s.prediction_id!==p.prediction_id;
    const state=!s&&!p&&!error?'等待首次 C1 观察':blocked?'更新受阻':stale?'已过期，等待更新':ended?'目标交易日已结束':p.evidence_class==='BEFORE_TARGET_OPEN'?'已留存开盘前预测':'补算记录，非事前预警';

    const health=s?.calendar_health||p?.calendar_health||{};
    const localCalendar=health.LOCAL;
    const calendarOverdue=localCalendar && (localCalendar.review_overdue || now>=Date.parse(localCalendar.review_due_utc));
    const cacheNames=Object.keys(health).filter(k=>health[k].calendar_mode==='CACHED');
    const annual=a||health.ANNUAL_PREPARATION;
    const next=annual?.years?.[String(annual.next_year)];
    const annualLabel=next?.available?(next.pending_changes?'已备妥，发现变更待复核':'已备妥'):next?.review_status==='FAILED'?'尚未备妥，获取或验证未通过':'等待首次检查';
    const grade=p && names[p.final_grade] ? p.final_grade : null;
    const dateLabel=d=>esc(d)+'（周'+'日一二三四五六'[weekday(d)]+'，美东）';
    const same=p && p.model_grade===p.final_grade;
    const events=p?.events||[];
    const up=p && !same && events.length>0 && grade==='severe';
    const trigger=events.map(([date,code,kind])=>esc((evNames[code]||code)+' · '+kind+(kind==='发布日'?'':'（'+date+' 发布）'))).join('；');
    const openIds=[...current.querySelectorAll('details[open][data-key]')].map(d=>d.dataset.key);
    const heading=p?(blocked||stale||ended?'上次留存预警':'最终预警'):'最终预警';
    const normal=esc(reasons[p?.reason]||'等待计算');
    const badge=blocked||stale||ended?'mrv-warning':'mrv-status';
    current.innerHTML=`<div class="mrv-heading"><h2>市场风险观察 · J4-LV-C1</h2><button type="button" class="mrv-refresh">刷新显示</button></div>
      <div class="j4-hero">
        ${p?`<p class="j4-date">目标交易日 · ${dateLabel(p.target_date)}</p>
        <div class="j4-verdict"><div><span class="mrv-muted">${heading}</span><strong class="mrv-grade mrv-${esc(grade)}">${esc(names[grade]||'不可用')}</strong></div>
        <div class="j4-companion"><span>C1 模型预警：<b>${esc(names[p.model_grade])}</b></span><span class="j4-tag">${normal}</span></div></div>
        <p class="j4-reason">${events.length?'事件依据：'+trigger+'。':(calendarOverdue||localCalendar?.pending_changes?'现用日历未列出目标日事件窗口；改期情况仍待确认。':'现用日历未列出目标日事件窗口。')}</p>`:'<p>尚未生成有效风险预测。请检查每日运行证据。</p>'}
        <p role="status" class="mrv-muted">${p?'依据 '+esc(p.feature_date)+' 收盘数据 · ':''}<span class="${badge}">${esc(state)}${blocked?' · '+esc(error||s?.error||'尚无有效输出'):''}</span></p>
      </div>
      ${stats(h||[])}
      <section class="j4-outlook" data-mrv-outlook aria-label="未来两周重要数据与事件">${outlookHTML}</section>
      <footer class="j4-audit"><p class="mrv-muted">中度按收盘跌幅评估，盘中跌超 2.5% 优先判严重。轻度预警仍有漏报可能。</p>
      ${p?`<details data-key="method"><summary>计算口径与来源</summary><dl><dt>模型与依据</dt><dd>J4-LV-C1 v1.0 · 冻结 2026 年参数。前收 VIX ${esc(p.vix.toFixed(2))} · ${normal}。仅原轻度、前收 VIX ≤ 20、日历核验正常且不在事件窗口时检查 S1、S2-HL 或 E3，命中升为中度。</dd><dt>C1 计算时间（UTC）</dt><dd>${esc(p.generated_utc)}${p.is_revision?' · 修订版，首次记录保留':''}</dd><dt>结算口径</dt><dd>相对前收，收盘跌幅 ≤ 1.2% 为轻度，&gt; 1.2% 至 2.5% 为中度，&gt; 2.5% 为严重。综合口径优先将盘中跌幅 &gt; 2.5% 判为严重。收盘准确率只看收盘。事件日及下一交易日优先预警严重。</dd><dt>数据</dt><dd>SPX 日线与 CBOE VIX 收盘值；BLS、Fed 发布日历。仅 T 收盘及以前价格，无盘前输入。</dd></dl></details>`:''}
      <details data-key="calendar"><summary>日历状态与来源</summary>
      ${localCalendar?`<p class="${calendarOverdue||localCalendar.pending_changes?'mrv-warning':'mrv-muted'}">事件日历：本地核实版，每14天复核。上次核实 ${esc(localCalendar.verified_utc?.slice(0,10))}；下次复核 ${esc(localCalendar.review_due_utc?.slice(0,10))}；覆盖至 ${esc(localCalendar.coverage_end)}。${localCalendar.pending_changes?' 检测到日期变更，等待核实；暂沿用原日历。':calendarOverdue?' 复核逾期，暂沿用原日历；近期改期可能尚未纳入。':''}</p>`:cacheNames.length?`<p class="mrv-warning">此记录使用旧版事件日历缓存，请等待新版每日运行。</p>`:''}
      ${annual?.preparation_enabled?`<p class="${next?.available&&!next?.pending_changes?'mrv-muted':'mrv-warning'}">跨年准备：${esc(annual.next_year)} 年事件日历${esc(annualLabel)}。每14天检查。${next?.next_attempt_utc?'下次尝试 '+esc(next.next_attempt_utc.slice(0,10))+'。':''}${next?.error?'原因：'+esc(next.error):''}</p>`:''}
      <dl><dt>预警记录的日历核验</dt><dd>${esc(JSON.stringify(health))}</dd></dl></details>
      ${historyTable(h||[])}
      <p><a class="mrv-muted" href="${esc(new URL('j4/history.json',endpoint).href)}">J4 首次留存记录（原口径）</a></p>
      <p><a class="mrv-muted" href="${esc(new URL('history.json',endpoint).href)}">查看 LINEAR4 历史记录（旧口径）</a></p>
      </footer>`;
    for(const d of current.querySelectorAll('details[data-key]'))d.open=openIds.includes(d.dataset.key);
    current.querySelector('button').addEventListener('click',load);
  }
  async function load() {
    const id=++request; refresh14(true);
    try {
      const [s,p,d,a]=await Promise.all([get('j4/status.json'),get('j4/latest.json'),get('c1/dashboard.json',true),get('calendar-preparation.json',true)]);
      if(id!==request)return;
      if(s.status!=='READY'||s.model!=='J4_joint'||s.prediction_id!==p.prediction_id)throw Error(s.error||'基础数据尚未核实');
      const r=d?.model==='J4-LV-C1'&&d.source_id===p.prediction_id&&[...d.history,...d.revisions].find(q=>q.id===d.source_id);
      if(!r||r.target_date!==p.target_date||!Object.hasOwn(names,r.final_grade))throw Error('C1 等待同步，请稍后刷新显示');
      const pred={...p,model:d.model,model_grade:r.c1_grade,final_grade:r.final_grade,generated_utc:r.saved_utc,evidence_class:r.evidence==='PREOPEN'?'BEFORE_TARGET_OPEN':'REPLAY',reason:r.reason,vix:r.vix};
      cached={status:{...s,model:d.model},prediction:pred,history:d.history,preparation:a};
    }
    catch(e){if(id!==request)return;cached={history:cached?.history||[],error:String(e)};}
    render(cached);
  }
  function mount() {
    const root=document.getElementById('s-step3-us-market');
    const grid=root?.querySelector('.d1-index-grid');
    if(!grid)return;
    if(current?.isConnected && current.parentElement===grid.parentElement)return;
    current=document.createElement('section');current.id='mrv-market-risk';current.className='card mrv-risk';current.setAttribute('aria-label','下一交易日市场风险');
    grid.insertAdjacentElement('afterend',current);current.textContent='正在加载 MRV 风险预测…';
    if(cached)render(cached);else load();
  }
  const style=document.createElement('style');
  style.textContent=`
    #mrv-market-risk .c1-stats{margin:12px 0} #mrv-market-risk .mrv-table th,#mrv-market-risk .mrv-table td{white-space:nowrap} #mrv-market-risk .j4-audit .mrv-table{max-height:430px} #mrv-market-risk .j4-audit thead{position:sticky;top:0;background:#22231f}
    #mrv-market-risk .j4-hero{margin:12px 0 18px}
    #mrv-market-risk .j4-hero p,#mrv-market-risk .j4-outlook p{margin:5px 0;line-height:1.5}
    #mrv-market-risk .j4-date{font-weight:600}
    #mrv-market-risk .j4-verdict,#mrv-market-risk .j4-verdict>div{display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px}
    #mrv-market-risk .j4-verdict{justify-content:flex-start;gap:8px 22px;margin:3px 0}
    #mrv-market-risk .j4-verdict .mrv-grade{line-height:1.2;margin:0}
    #mrv-market-risk .j4-tag,#mrv-market-risk .j4-today{display:inline-block;font-size:12px;padding:2px 7px;border-radius:6px;background:#373a33;color:#e4e6dc}
    #mrv-market-risk .j4-today{margin-left:4px;color:#b2ddcf}
    #mrv-market-risk .j4-outlook{padding:16px 0;border-block:1px solid #41433b}
    #mrv-market-risk .j4-outlook h3{margin:0}
    #mrv-market-risk .j4-outlook .j4-notice{padding-left:8px;border-left:2px solid currentColor;margin-top:8px}
    #mrv-market-risk .j4-outlook th,#mrv-market-risk .j4-outlook td{vertical-align:top}
    #mrv-market-risk .j4-audit{margin-top:12px}
    #mrv-market-risk .j4-audit details{margin-top:8px;padding-top:8px}
    @media(max-width:600px){#mrv-market-risk .j4-outlook th,#mrv-market-risk .j4-outlook td{padding:7px 4px}#mrv-market-risk .mrv-refresh{white-space:nowrap}}
  `;
  document.head.append(style);
  new MutationObserver(mount).observe(document.body,{subtree:true,childList:true});mount();
  setInterval(()=>{refresh14();if(cached)render(cached);},60000);
  setInterval(()=>{if(!document.hidden&&current?.isConnected)load();},300000);
})();
