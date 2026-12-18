'use strict';
let research,cardId,requestId=0,queryId=0,analysisDays=7,holdings=[],rules=[],basket=[],storageOk=true;
const days=[1,3,7,14,30];
const get=async url=>{const r=await fetch(url);if(!r.ok)throw new Error('The requested data are unavailable.');return r.json()};
const txt=(k,s)=>el(k).textContent=s;
const html=(k,s)=>el(k).innerHTML=s;
const visible=(k,b)=>el(k).hidden=!b;
const msg=s=>{txt('status',s);visible('status',!!s)};
const colored=(n,v=percent(n))=>'<b class="'+color(n)+'">'+safe(v)+'</b>';
const item=(v,k)=>'<option value="'+safe(v)+'">'+safe(k)+'</option>';
const pic=c=>c.image?'<img class="thumb" src="'+safe(c.image)+'" alt="" loading="lazy" referrerpolicy="no-referrer">':'<span class="thumb none"></span>';
const cardLink=c=>'<span class="cardcell">'+pic(c)+'<span><a href="#explore/'+c.id+'">'+safe(c.name)+'</a><small>'+safe(c.printing)+' · '+safe(c.number)+'</small></span></span>';
const tr=(headers,rows)=>'<div class="scroll"><table><thead><tr>'+headers.map(h=>'<th>'+safe(h)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
const info=(title,value)=>'<div><small>'+title+'</small><strong>'+value+'</strong></div>';
const score=(k,h)=>research.test.find(r=>r.model===k&&+r.horizon===h);
const dayLabel=d=>d+'D';
const modelNames={Persistence:'Uses the last observed market price.',Kalman:'A fixed-gain filter updates an estimated log price level.',XGB:'Boosted trees use price, volatility, momentum and market history.',LightGBM:'Boosted trees learn from financial inputs with a Huber loss.',RHM:'The historical hybrid combines five forecasts. At seven days the fitted weight is effectively all on XGBoost with graph and event features.',GBM:'The recent log-return mean and variance determine a projected price. This rule produced extreme dollar errors in testing.',OU:'The quote partially reverts toward the trailing geometric mean.',Graph:'Ridge regression on same-name and same-set peer signals.'};
function segment(id,values,chosen,fn){
  el(id).replaceChildren();
  for(const v of values){
    const b=document.createElement('button');b.textContent=typeof v==='number'?dayLabel(v):v;
    b.classList.toggle('active',v===chosen);b.setAttribute('aria-pressed',v===chosen);
    b.onclick=()=>{segment(id,values,v,fn);fn(v)};el(id).append(b);
  }
}
const drivers={excess7:'7-day return relative to the market',changes30:'how often the quote changed in 30 days',drawdown30:'30-day drawdown',mean_gap:'distance from the 30-day average',log_price:'price level',r30:'30-day return',age:'time since release',rsi14:'14-day relative strength',r7:'7-day return',r1:'1-day return',sigma30:'30-day volatility',market7:'7-day market return'};
function showLive(){
  const L=record.live||{available:false,reason:'Prospective ledger unavailable.'},q=record.freshness||{};
  const f=L.available?L.forecasts.find(x=>x.h===settings.h):null;
  const stale=q.changes!=null&&q.changes<=3;
  txt('liveTitle',f?settings.h+'-day estimate for '+date(f.day):L.available?'No '+settings.h+'-day estimate in this run':'Unavailable');
  txt('liveStamp',L.run?'Origin '+date(L.origin)+' · generated '+L.generated.slice(0,16).replace('T',' ')+' UTC · run '+L.run.slice(0,8):'');
  html('liveNumbers',f?info('Median',money(f.q50))+info('80% range',money(f.q10)+' – '+money(f.q90))+info('Chance higher',rate(f.prob_up)):
    '<p>'+safe(L.available?(settings.h===1?'The 1-day target had already passed when this run was generated.':'This horizon was not published.'):L.reason)+'</p>');
  html('liveQuote',(q.last_day==null?'No quote history.':(q.unchanged_days==null?'The quote never changed':q.unchanged_days===0?'The quote changed on its last day, '+date(q.last_day):
    'The quote had not changed for '+q.unchanged_days+' day'+(q.unchanged_days===1?'':'s')+' as of '+date(q.last_day))+
    '. It moved on '+q.changes+' of the last '+q.window+' observed days.')+(stale?' <span class="flag warn">Stale quote</span> A near-flat forecast is expected here: the reference price rarely moves.':'')+
    (f?' Live base quote '+money(f.base)+(f.driver?'. Largest correction input: '+safe(drivers[f.driver]||f.driver)+'.':'.'):''));
  const dev=L.development||{},near=[1,3,7,14,30].reduce((a,b)=>Math.abs(b-settings.h)<Math.abs(a-settings.h)?b:a),e=dev[near];
  html('liveEvidence',e?'Development check (Jan–Jun 2026, '+Number(e.v2.cases).toLocaleString()+' cases at '+near+' days): this residual-correction model reduced log error by '+colored(e.v2.skill,percent(e.v2.skill))+
    ' against an unchanged price. Direct learning with the same inputs: '+colored(e.full_direct.skill,percent(e.full_direct.skill))+'. Price-only boosting: '+colored(e.price.skill,percent(e.price.skill))+'.'+
    (+e.full_direct.skill>+e.v2.skill?' Direct learning did better in this check. The live model is not switched on development results: a change would be a new model version and needs its own prospective test (Study B).':''):'');
  el('live').classList.toggle('expired',!!L.expired);
  const last=L.available?L.forecasts.reduce((a,x)=>x.day>a?x.day:a,''):'';
  html('liveCaveat',L.available?(L.expired?'<span class="flag warn">Expired</span> Every date in this run has passed, the last on '+date(last)+'. A new forecast needs the daily update. <a href="#guide">Why?</a> ':
    f?.passed?'<span class="flag warn">Date passed</span> ':'')+(L.stale&&!L.expired?'No newer run for '+L.age_days+' days. The daily forecast job has not run since. ':'')+
    L.scored_horizons+' of '+L.horizons_published+' published horizons have matured and been scored. The range and the chance of a higher quote come from development residuals and are unverified until outcomes arrive. These are reference quotes, not sale prices.':'');
}
function showForecast(){
  const f=record.forecasts.find(p=>p.h===settings.h),k=settings.model;
  const comp=settings.other;
  txt('estimate',f?money(f.values[k]):'Unavailable');
  html('growth',f?colored(f.values[k]/f.base-1):'');
  txt('target',f?date(f.day)+' · '+settings.h+' days from cutoff':'No matching forecast at the archive cutoff.');
  const hasRange=f&&[k,comp].includes('RHM');
  visible('interval',!!hasRange);
  if(hasRange)html('interval',money(f.values.lower80)+' – '+money(f.values.upper80)+'<small>RHM · nominal 80% interval</small>');
  const cols=['Days',label(k),comp?label(comp):'Change'];
  html('ahead',f?tr(cols,record.forecasts.map(p=>[p.h,money(p.values[k]),comp?money(p.values[comp]):colored(p.values[k]/p.base-1)])):'');
  if(f)el('ahead').querySelectorAll('tbody tr')[days.indexOf(settings.h)]?.classList.add('highlight');
  txt('issued',f?'Generated '+f.generated.slice(0,16).replace('T',' ')+' UTC. '+(f.generated.slice(0,10)>=f.day?'Target date already reached at generation. ':'')+'Research estimate from a fixed archive.':'A continuous 31-day price history is required at the cutoff.');
  const m=score(k,settings.h),worse=k!=='Persistence'&&+m.skill<=0;
  modelOptions();
  txt('description',modelNames[k]||label(k)+' is a locked historical specification. See the model reference for its inputs and equation.');
  txt('accuracy','Study A held-out test (Jul 1 \u2013 Dec 16, 2026): across '+Number(m.scored).toLocaleString()+' cases at '+settings.h+' days, '+label(k)+' had log MAE '+Number(m.log_mae).toFixed(6)+' and '+percent(+m.skill)+' skill against persistence. '+(worse?'It did worse than assuming no change at this horizon and is shown for comparison only. ':'')+(hasRange?rangeNote(f):'Only RHM has calibrated ranges.'));
  el('notify').disabled=!f;
  showLive();
  paint();
}
function showHistory(){
  const c=record.card;
  document.title=c.name+' · Rarity Labs';
  txt('group',c.edition);txt('title',c.name);
  visible('cardPic',!!c.image);
  if(c.image){el('cardImage').src=c.image;el('cardImage').alt=c.name+' card, '+c.edition+' '+c.number;el('cardPic').href=c.image.replace('_200w.jpg','_in_1000x1000.jpg')}
  else el('cardImage').removeAttribute('src');
  txt('rarity',c.rarity+' · '+c.number);
  html('printing',record.finishes.map(f=>item(f.id,f.printing)).join(''));el('printing').value=c.id;
  const latest=record.points.findLast(a=>a.price!=null);
  txt('price',money(latest?.price));
  html('change',latest?.diff!=null?colored(latest.diff,(latest.diff>0?'+':'')+money(latest.diff)+' ('+percent(latest.delta1)+')'):'');
  const through=record.quotes_through||record.anchor;
  txt('asof',latest?'Last observed '+date(latest.day)+(latest.day<through?' · No quote since':latest.diff!=null?' · 1-day change':''):'No usable quotes');
  const recent=record.events.slice().reverse();
  html('events',recent.length?tr(['Expansion','Date','Event','Next 7d'],recent.map(e=>{
    const a=record.observations.get(stamp(e.day)),b=record.observations.get(stamp(e.day)+7*dayMs);
    return ['<a href="'+safe(e.url)+'" target="_blank" rel="noopener">'+safe(e.title)+' ↗</a>'+(e.related?'<small>Name or set match</small>':''),date(e.day),e.type,a?.price&&b?.price?colored(b.price/a.price-1):'—'];
  })):'No registered events in this period.');
  el('events').querySelector('.scroll')?.style.setProperty('max-height','240px');
  txt('add',holdings.some(p=>p.id===c.id)?'Edit holding':'Add to collection');
  showForecast();
}
const skillNote=(k,h)=>{const m=score(k,h);return k==='Persistence'||!m?'':Math.abs(+m.skill)<1e-10?' \u00b7 same as no change':+m.skill>0?' \u00b7 '+percent(+m.skill)+' at '+h+'D':' \u00b7 worse than no change at '+h+'D'};
function modelOptions(){
  for(const id of ['model','other'])for(const o of el(id).options)if(o.value)o.textContent=label(o.value)+skillNote(o.value,settings.h);
}
const priceBand=p=>p<1?'under 1':p<5?'1\u20135':p<25?'5\u201325':p<100?'25\u2013100':'100+';
function rangeNote(f){
  const g=research.groups||[],h=settings.h,c=record.card;
  const hit=[['rarity',c.rarity],['price',priceBand(f.base)]].map(([k,v])=>g.find(x=>x.h===h&&x.factor===k&&x.group===v)).filter(Boolean);
  return 'The 80% range was calibrated on all cards together, so it is not 80% for every kind of card.'+(hit.length?' Held-out coverage at '+h+' days: '+
    hit.map(x=>(x.factor==='price'?(x.group==='under 1'?'cards under $1':'cards priced $'+x.group):x.group+' cards')+' '+rate(x.coverage)).join(', ')+'.':'');
}
function comparison(){
  html('other',item('','No comparison')+research.models.filter(k=>k!==settings.model).map(k=>item(k,label(k))).join(''));
  if(settings.other===settings.model)settings.other='';
  el('other').value=settings.other;
}
function search(){
  const q=el('query').value.trim(),id=++queryId;
  if(!q){visible('matches',false);return}
  setTimeout(async()=>{
    if(queryId!==id)return;
    try{
      const a=await get('/api/search?q='+encodeURIComponent(q));
      if(id!==queryId)return;
      html('matches',a.map(c=>'<button data-id="'+c.id+'">'+pic(c)+'<span>'+safe(c.name)+'<small>'+safe(c.edition)+' · '+safe(c.number)+' · '+safe(c.printing)+'</small></span></button>').join('')||'No study printings found.');
    }catch{txt('matches','Search unavailable. Try again.')}
    visible('matches',true);
  },150);
}
function closeSearch(){queryId++;visible('matches',false)}
function jump(id){
  closeSearch();el('query').value='';
  location.hash='explore/'+id;
}
function showPerformance(){
  const split=el('period').value;
  const a=research[split].filter(r=>+r.horizon===analysisDays);
  const r=score('RHM',7),x=score('XGB',7);
  txt('finding','At seven days, the historical RHM reduced held-out log error by '+rate(r.skill)+' versus persistence. Price-only XGBoost achieved '+rate(x.skill)+'. The two are close because the seven-day hybrid put almost all of its weight on one XGBoost model with graph and event inputs. The graph contribution was statistically inconclusive. Neither outcome establishes trading profitability.');
  const cal=research.coverage.find(c=>+c.horizon===analysisDays);
  txt('sample',Number(a[0].scored).toLocaleString()+' printing-date pairs · '+a[0].origins+' forecast dates · '+(split==='test'?'Held-out RHM interval coverage '+rate(cal.coverage)+' at nominal 80%':'Development period'));
  html('results',tr(['Model','Log MAE','USD MAE','USD RMSE','Direction','Skill'],a.map(m=>[safe(label(m.model)),(+m.log_mae).toFixed(8),money(+m.usd_mae),money(+m.usd_rmse),rate(m.direction),colored(Math.abs(+m.skill)<1e-10?0:+m.skill)])));
  html('ablate',tr(['Removed','Delta','95% interval','Holm p'],research.paired.slice(0,4).map((r,i)=>[['Graph','Events','Propagation','Both families'][i],(+r.delta).toFixed(8),'['+(+r.lower14).toFixed(7)+', '+(+r.upper14).toFixed(7)+']',(+r.p_holm).toFixed(3)])));
  const runs=research.simulation.filter(m=>m.scenario==='central');
  txt('economic','Held-out ranked RHM purchases turned a simulated $1,000 into '+money(+runs.find(m=>m.policy==='RHM').terminal_usd)+'. The cost-aware rule made '+runs.find(m=>m.policy==='RHM_net').positions+' purchases.');
}
function saveLocal(h,r){
  if(!storageOk)throw new Error('Browser storage is unavailable. Enable it to save changes.');
  localStorage.setItem('rl.collection.v1',JSON.stringify({holdings:h,rules:r}));
  holdings=h;rules=r;
}
function lookup(id){return basket.find(x=>x.card.id===id)}
function ruleStatus(r){
  const p=lookup(r.id)?.forecasts.find(x=>x.h===r.h);
  if(!p)return ['Unavailable','—',false];
  const value=p.values[r.model], delta=value/p.base-1;
  const yes=r.op==='above'?value>=r.limit:r.op==='below'?value<=r.limit:r.op==='gain'?delta>=r.limit/100:delta<=-r.limit/100;
  return [yes?'Matched':'Watching',money(value)+' · '+percent(delta),yes];
}
function redrawPersonal(){
  const opts={above:'Price ≥ ',below:'Price ≤ ',gain:'Gain ≥ ',loss:'Drop ≥ '};
  const matched=rules.filter(r=>ruleStatus(r)[2]).length;
  txt('badge',matched||'');
  txt('alertNote','Rules compare saved model estimates with your thresholds when the app opens. This snapshot uses the '+date(research.anchor)+' cutoff. Results are archival. There is no live monitoring or external notification service.');
  html('rules',rules.length?tr(['Card','Model','Horizon','Threshold','Estimate','Status',''],rules.map((r,i)=>{
    const [state,v,yes]=ruleStatus(r);
    return [cardLink(lookup(r.id).card),safe(label(r.model)),r.h+'d',opts[r.op]+(['gain','loss'].includes(r.op)?r.limit+'%':money(r.limit)),v,yes?'<b class="up">'+state+'</b>':state,'<button data-rule="'+i+'">Remove</button>'];
  })):'No rules yet. Choose a card in Explorer and set a projection threshold.');
  const rows=holdings.map(h=>({...h,...lookup(h.id)}));
  const live=rows.filter(h=>h.price!=null);
  const sum=(a,f)=>a.reduce((v,h)=>v+f(h)*h.qty,0);
  const basis=sum(live,h=>h.cost),total=sum(live,h=>h.price);
  const paired=live.filter(h=>h.previous!=null),past=sum(paired,h=>h.previous);
  const comparable=live.filter(h=>h.forecasts.length&&h.archived!=null);
  const projection=sum(comparable,h=>h.forecasts.find(x=>x.h===7).values.RHM);
  html('totals',info('Quoted value',money(total))+info('Matched cost basis',money(basis))+info('Unrealized difference',colored(total-basis,money(total-basis)))+info('7d move · paired holdings',past?colored(sum(paired,h=>h.price)/past-1):'—'));
  const newest=live.reduce((a,h)=>h.quoteDay>a?h.quoteDay:a,research.anchor),older=live.filter(h=>h.quoteDay<newest).length;
  txt('basis',live.length+' of '+rows.length+' holdings quoted on '+date(newest)+(older?' ('+older+' with an older last quote)':'')+'. Unquoted entries are excluded from totals. Changes use today’s quantities at both dates. Fees and condition are unknown.');
  html('positions',rows.length?tr(['Card','Quantity','Cost each','Quote','Value','Weight',''],rows.map(h=>[cardLink(h.card),h.qty,money(h.cost),money(h.price),h.price?money(h.price*h.qty):'—',total&&h.price?rate(h.price*h.qty/total):'—','<button data-edit="'+h.id+'">Edit</button><button data-remove="'+h.id+'">Remove</button>'])):'Open a card in <a href="#explore">Explorer</a> and choose Add to collection.');
  el('saveCsv').disabled=!rows.length;
  const weights=new Map();
  for(const h of live)weights.set(h.card.edition,(weights.get(h.card.edition)||0)+h.price*h.qty);
  visible('allocation',!!live.length);
  html('allocation','<h2>Expansion exposure</h2>'+tr(['Expansion','Share','Value'],[...weights.entries()].sort((a,b)=>b[1]-a[1]).map(([k,v])=>[safe(k),'<meter min="0" max="1" value="'+v/total+'"></meter> '+rate(v/total),money(v)]))+
    '<p>Archived RHM seven-day projection for '+comparable.length+' covered holdings, from '+date(research.anchor)+' · '+(comparable.length?money(sum(comparable,h=>h.archived))+' → '+money(projection):'unavailable')+'. No joint portfolio interval was estimated.</p>');
}
async function refresh(){
  const ids=[...new Set([...holdings,...rules].map(r=>r.id))];
  const items=[];
  for(let i=0;i<ids.length;i+=100)items.push(...await get('/api/basket?ids='+ids.slice(i,i+100).join(',')));
  // Use the newest daily quote when one exists; the archived price stays the base of archived projections.
  basket=items.map(x=>({...x,archived:x.price,quoteDay:x.quote?x.quote.day:research.anchor,
    price:x.quote?x.quote.price:x.price,previous:x.quote?x.quote.previous:x.previous}));
  redrawPersonal();
}

function edit(id,kind){
  const c=lookup(id)?.card||record.card,h=holdings.find(p=>p.id===id);
  txt('chosen',c.name+' · '+c.printing);txt('error','');
  txt('action',kind==='rule'?'Set a projection alert':kind==='delete'?'Remove this holding?':h?'Edit holding':'Add a holding');
  txt('cancel','×');
  html('fields',kind==='rule'?'<label>Model<select name="model">'+research.models.map(k=>item(k,label(k))).join('')+'</select></label><label>Days ahead<select name="h">'+days.map(v=>item(v,v)).join('')+'</select></label><label>Threshold type<select name="op"><option value="above">Price at least (USD)</option><option value="below">Price at most (USD)</option><option value="gain">Gain at least (%)</option><option value="loss">Drop at least (%)</option></select></label><label>Threshold<input name="limit" type="number" min="0.01" step=".01" max="100000000" required></label>':kind==='delete'?'This removes its quantity and cost from this browser.':'<label>Total quantity<input type="number" name="qty" required min="1" step="1" max="100000" value="'+(h?.qty||1)+'"></label><label>Average cost per copy (USD)<input type="number" name="cost" min="0" step="0.01" max="10000000" required value="'+(h?.cost??'')+'"></label>');
  if(kind==='rule'){el('form').elements.model.value=settings.model;el('form').elements.h.value=settings.h}
  el('form').querySelector('[type=submit]').textContent=kind==='delete'?'Remove':'Save';
  el('form').onsubmit=async e=>{
    e.preventDefault();
    const data=Object.fromEntries(new FormData(el('form')));
    try{
      if(kind==='rule')saveLocal(holdings,[...rules,{id,model:data.model,h:+data.h,op:data.op,limit:+data.limit}]);
      else{
        const updated=holdings.filter(p=>p.id!==id);
        if(kind!=='delete')updated.push({id,qty:+data.qty,cost:+data.cost});
        saveLocal(updated,rules);
      }
      el('editor').close();
      await refresh();
      if(kind==='rule')location.hash='alerts';
      else if(record)txt('add',holdings.some(r=>r.id===record.card.id)?'Edit holding':'Add to collection');
    }catch(err){if(el('editor').open)txt('error',err.message);else msg(err.message)}
  };
  el('editor').showModal();
}
const ago=n=>n===0?'today':n===1?'yesterday':n+' days ago';
function spans(days){
  const out=[];
  for(const d of days){const run=out.at(-1);if(run&&Date.parse(d)-Date.parse(run[1])===864e5)run[1]=d;else out.push([d,d])}
  return out.map(([a,b])=>a===b?date(a):date(a)+' – '+date(b));
}
async function guide(){
  localStorage.setItem('rl.guide.v1','seen');visible('hint',false);
  const row=(k,v)=>'<dt>'+k+'</dt><dd>'+v+'</dd>';
  let s;
  try{s=await get('/api/status')}catch(err){txt('freshState','The update record could not be read.');html('freshFacts','');return}
  const r=s.run,gaps=spans(s.missing_days||[]),n=(s.missing_days||[]).length;
  const state=s.error?['warn','The update record could not be read. The archive still works.']:
    !r?['','No live forecast has been made yet. The archive is complete and works offline.']:
    r.expired?['warn','Out of date. Every date in the latest live forecast has passed.']:
    s.build_age_days>1?['warn','Behind. The daily update last ran on '+date(s.last_build)+'.']:
    ['ok','Current. The latest daily quotes and forecast are in.'];
  html('freshState','<span class="flag '+state[0]+'">'+safe(state[1])+'</span>');
  html('freshFacts',row('Checked',date(s.today))+
    row('Archive','Feb 8, 2024 – '+date(s.archive_end)+'. Fixed, so it opens the same way on any date.')+
    (s.error?'':row('Daily quotes',s.last_build?'Through '+date(s.last_build)+' ('+ago(s.build_age_days)+').'+(s.recovered_days?' '+s.recovered_days+' missed day'+(s.recovered_days===1?' was':'s were')+' filled in from TCGCSV’s archive.':''):'None downloaded yet.')+
    row('Live forecast',r?'Made '+date(r.origin)+' for '+date(r.first_target)+' – '+date(r.last_target)+'. '+(r.expired?'All '+r.horizons+' dates have passed.':r.passed+' of '+r.horizons+' dates have passed.'):'None yet.')+
    (r?row('Scored',r.scored+' of '+r.horizons+' dates.'+(r.waiting?' '+r.waiting+' wait for missed days to be filled in.':'')+(r.unscorable?' '+r.unscorable+' fell on lost days and can’t be scored.':'')):'')+
    row('Missed days',n?safe(gaps.slice(0,3).join(', ')+(gaps.length>3?' and '+(gaps.length-3)+' more':''))+' ('+n+' day'+(n===1?'':'s')+'). '+
      (s.lost_days?.length?s.lost_days.length+' of them are no longer in TCGCSV’s archive and are lost.':'The next update fills them in from TCGCSV’s archive.'):'None.')+
    row('Next forecast',s.next_forecast_day?date(s.next_forecast_day)+' at the earliest. The model needs 31 days of quotes in a row, and a lost day breaks the run.':'At the next daily update.')));
}
function home(){
  txt('homeFresh','Prices through '+date(research.anchor)+'.');
  get('/api/status').then(s=>{if(s.last_build&&s.last_build>research.anchor)txt('homeFresh','Prices through '+date(s.last_build)+', updated daily.')}).catch(()=>{});
  get('/api/site').then(s=>{
    if(s.abstract_url){el('abstractLink').href=s.abstract_url;visible('abstractLink',true);visible('abstractSoon',false)}
    const m=s.contact_email;if(!m)return;
    el('paperMail').href='mailto:'+m+'?subject=Rarity%20Labs%20research%20paper%20request';
    const c=el('contactMail');c.href='mailto:'+m+'?subject=Rarity%20Labs%20site%20issue';c.textContent=m;
    visible('paperPanel',true);visible('contactLine',true);
  }).catch(()=>{});
}
async function route(){
  const ticket=++requestId;
  const [tab,s]=location.hash.slice(1).split('/');
  const page=['explore','collection','research','alerts','guide'].includes(tab)?tab:'home';
  document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('active',a.hash==='#'+page));
  for(const section of document.querySelectorAll('main section'))section.hidden=section.id!==page;
  msg('');
  visible('hint',page==='explore'&&!localStorage.getItem('rl.guide.v1'));
  if(page!=='explore')document.title={home:'Rarity Labs · Pokémon card price research',collection:'Collection · Rarity Labs',
    alerts:'Alerts · Rarity Labs',research:'Research · Rarity Labs',guide:'Guide · Rarity Labs'}[page];
  if(page==='home')return home();
  if(page==='research')return showPerformance();
  if(page==='guide')return guide();
  if(page!=='explore')return redrawPersonal();
  const id=s!==undefined&&/^\d+$/.test(s)?+s:(cardId??research.default);
  if(!s)history.replaceState(null,'','#explore/'+id);
  if(record?.card.id===id){showHistory();return}
  msg('Loading daily observations…');visible('explore',false);
  try{
    const data=await get('/api/card?id='+id);
    if(requestId!==ticket)return;
    cardId=id;record=data;settings.zoom=null;
    record.points=compute(data.history);
    record.observations=new Map(record.points.map(a=>[a.x,a]));
    msg('');visible('explore',true);showHistory();
  }catch(err){if(ticket===requestId){visible('explore',false);msg('Unable to open this printing. Search for another card.');console.error(err)}}
}
function initialize(){
  el('hideHint').onclick=()=>{localStorage.setItem('rl.guide.v1','dismissed');visible('hint',false)};
  el('theme').onclick=()=>{document.documentElement.classList.toggle('dark');paint()};
  el('query').oninput=search;
  el('query').onkeydown=e=>{
    if(e.key==='Escape')closeSearch();
    if(e.key==='Enter'&&!el('matches').hidden)el('matches').querySelector('button')?.click();
    if(e.key==='ArrowDown')el('matches').querySelector('button')?.focus();
  };
  el('matches').onclick=e=>{const b=e.target.closest('button');if(b)jump(b.dataset.id)};
  document.addEventListener('click',e=>{
    if(!e.target.closest('.search'))closeSearch();
    for(const d of document.querySelectorAll('details[open]'))if(!d.contains(e.target))d.open=false;
  });
  el('printing').onchange=e=>jump(e.target.value);
  el('add').onclick=()=>edit(cardId,'holding');
  el('notify').onclick=()=>edit(cardId,'rule');
  el('newRule').onclick=()=>{if(record?.forecasts.length)edit(cardId,'rule');else location.hash='explore/'+research.default};
  el('cancel').onclick=()=>el('editor').close();
  el('positions').onclick=e=>{
    if(e.target.dataset.edit)edit(+e.target.dataset.edit,'holding');
    if(e.target.dataset.remove)edit(+e.target.dataset.remove,'delete');
  };
  el('rules').onclick=e=>{
    if(e.target.dataset.rule!==undefined){
      try{saveLocal(holdings,rules.filter((_,i)=>i!==+e.target.dataset.rule));redrawPersonal()}catch(err){msg(err.message)}
    }
  };
  el('wipe').onclick=()=>{
    if(!confirm('Delete your collection and alerts from this browser? This can’t be undone. Export your holdings first if you want a copy.'))return;
    try{for(const k of Object.keys(localStorage))if(k.startsWith('rl.'))localStorage.removeItem(k)}catch(err){}
    holdings=[];rules=[];basket=[];redrawPersonal();msg('Your collection and alerts were deleted from this browser.');
  };
  el('saveCsv').onclick=()=>toCSV([['variant','card','printing','quantity','cost_each_usd','as_of','quote_usd'],...holdings.map(h=>{
    const r=lookup(h.id);return [h.id,r.card.name,r.card.printing,h.qty,h.cost,research.anchor,r.price]
  })],'rarity-holdings');
  const setRange=r=>{settings.range=r;settings.zoom=null;paint()};
  segment('ranges',Object.keys(lookback),settings.range,setRange);
  segment('horizons',days,settings.h,h=>{settings.h=h;settings.zoom=null;showForecast()});
  segment('researchDays',days,analysisDays,h=>{analysisDays=h;showPerformance()});
  el('period').onchange=showPerformance;
  el('reset').onclick=()=>setRange(settings.range);
  el('fit').onclick=()=>{segment('ranges',Object.keys(lookback),'All',setRange);setRange('All')};
  html('model',research.models.map(k=>item(k,label(k))).join(''));el('model').value=settings.model;
  comparison();
  el('model').onchange=e=>{settings.model=e.target.value;comparison();showForecast()};
  el('other').onchange=e=>{settings.other=e.target.value;showForecast()};
  html('indicators',Object.entries(overlays).map(([k,title])=>'<label><input type="checkbox" value="'+k+'" '+(settings[k]?'checked':'')+'>'+title+'</label>').join(''));
  el('indicators').onchange=e=>{settings[e.target.value]=e.target.checked;paint()};
  el('export').onclick=e=>{if(e.target.tagName==='BUTTON'){e.target.closest('details').open=false;exportFigure(e.target.textContent)}};
  window.addEventListener('hashchange',route);
  txt('vintage','Archive through '+date(research.anchor)+' · Run '+research.lock.slice(0,8));
  get('/api/status').then(s=>{if(s.last_build&&s.last_build>research.anchor)txt('vintage','Daily quotes through '+date(s.last_build)+' · Archive through '+date(research.anchor)+' · Run '+research.lock.slice(0,8))}).catch(()=>{});
}
async function start(){
  research=await get('/api/research');
  try{
    const local=JSON.parse(localStorage.getItem('rl.collection.v1')||'{"holdings":[],"rules":[]}');
    holdings=local.holdings.filter(h=>Number.isInteger(h.id)&&Number.isInteger(h.qty)&&Number.isFinite(h.cost));
    rules=local.rules.filter(r=>Number.isInteger(r.id)&&research.models.includes(r.model)&&days.includes(r.h)&&Number.isFinite(r.limit)&&['above','below','gain','loss'].includes(r.op));
  }catch{storageOk=false}
  initialize();await refresh();await route();
}
start().catch(err=>{console.error(err);msg('Archive unavailable. Check that the local research server is running and reload.')});
