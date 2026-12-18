/* ECharts encodes dates at UTC midnight. Only actual forecast horizons get values. */
const el = id => document.getElementById(id);
const safe = s => String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const dayMs=86400000;
const stamp = s=>Date.parse(s);
const date = (s,year=true)=>new Date(s).toLocaleDateString('en-US',{timeZone:'UTC',month:'short',day:'numeric',year:year?'numeric':undefined});
const money = n=>n==null || !Number.isFinite(n)?'—':Math.abs(n)>1e7?'$'+n.toExponential(2):n.toLocaleString('en-US',{style:'currency',currency:'USD'});
const percent = v=>!Number.isFinite(v)?'—':Math.abs(v)<.00005?'0.00%':(v>0?'+':'')+(v*100).toFixed(2)+'%';
const rate = v=>(Number(v)*100).toFixed(2)+'%';
const color = n=>n>0?'up':n<0?'down':'';
const css = k=>getComputedStyle(document.documentElement).getPropertyValue('--'+k).trim();
const label = k=>({RHM:'Rarity Hybrid Model',XGB:'XGBoost',OU:'Mean reversion',GBM:'Geometric Brownian motion',Graph:'Network ridge',AR:'Autoregression',Jump:'Jump model',SMA7:'7-day average',Drift30:'30-day drift',Market:'Market adjustment'}[k]||k.replaceAll('_',' '));
const settings={range:'3M',h:30,model:'RHM',other:'',events:true,band:false,live:true,paths:false,metric:'',zoom:null};
let chart, record;
const lookback={'7D':7,'1M':30,'3M':90,'6M':180,'1Y':365,'All':Infinity};
const overlays={sma7:'SMA 7',sma30:'SMA 30',sma90:'SMA 90',ema:'EMA 14',bands:'Bollinger 20 ± 2σ',relative:'30d vs. market',vol:'30d volatility',events:'Expansion events',band:'Archived RHM 80% range',live:'Live v2 forecast',paths:'Resampled price paths'};

function compute(history){
  let ema=null;
  const p=history.map(r=>r[1]);
  return history.map(([d,v,m],i)=>{
    const a={day:d,x:stamp(d),price:v};
    if(v==null){ema=null;return a}
    ema=ema==null?v:ema+(v-ema)*2/15;
    a.ema=ema;
    for(const n of [7,20,30,31,90]){
      if(i<n-1)continue;
      const w=p.slice(i-n+1,i+1);
      if(w.includes(null))continue;
      const mean=w.reduce((x,y)=>x+y,0)/n;
      if(n===20){
        const width=2*Math.sqrt(w.reduce((x,y)=>x+(y-mean)**2,0)/20);
        a.upper=mean+width;a.lower=mean-width;
      }else if(n===31){
        const r=w.slice(1).map((x,j)=>Math.log(x/w[j]));
        const avg=Math.log(v/w[0])/30;
        a.vol=Math.sqrt(r.reduce((x,y)=>x+(y-avg)**2,0)/30);
        if(m!=null&&history[i-30][2]!=null)a.relative=(v/w[0])/(m/history[i-30][2])-1;   // no market index after the archive
      }else a['sma'+n]=mean;
    }
    for(const n of [1,7]) if(p[i-n]!=null) a['delta'+n]=v/p[i-n]-1;
    if(p[i-1]!=null)a.diff=v-p[i-1];
    return a;
  });
}

function tip(head,sub,rows,foot){
  return '<div class="tip"><div class="tipHead">'+head+(sub?'<span>'+sub+'</span>':'')+'</div><table>'+
    rows.filter(Boolean).map(([k,v])=>'<tr><th>'+k+'</th><td>'+v+'</td></tr>').join('')+'</table>'+(foot?'<div class="tipFoot">'+foot+'</div>':'')+'</div>';
}
function historicalTip(a){
  if(a.price==null)return tip(date(a.x),'',[['Quote','none recorded']]);
  const rows=[['Market',money(a.price)],a.diff!=null&&['1 day',colored(a.delta1)],a.delta7!=null&&['7 days',colored(a.delta7)]];
  for(const k of ['sma7','sma30','sma90','ema','relative','vol'])
    if(settings[k]&&a[k]!=null)rows.push([overlays[k],['relative','vol'].includes(k)?percent(a[k]):money(a[k])]);
  if(settings.bands&&a.upper!=null)rows.push(['Bollinger',money(a.lower)+' – '+money(a.upper)]);
  return tip(date(a.x),'',rows,safe(record.card.printing)+' · TCGplayer via TCGCSV');
}
function forecastTip(f){
  const rows=[];
  for(const k of [settings.model,settings.other].filter(Boolean)){
    rows.push([safe(label(k)),money(f.values[k])+' <small>'+percent(f.values[k]/f.base-1)+'</small>']);
    if(k==='RHM'&&settings.band)rows.push(['80% range',money(f.values.lower80)+' – '+money(f.values.upper80)]);
  }
  return tip(date(f.day),'+'+f.h+' days · archived',rows,'Run '+record.version.slice(0,8)+', made '+f.generated.slice(0,10));
}
function liveTip(f){
  return tip(date(f.day),'+'+f.h+' days · live v2',[['Median',money(f.q50)+' <small>'+percent(f.q50/f.base-1)+'</small>'],
    ['80% range',money(f.q10)+' – '+money(f.q90)],['Chance higher',rate(f.prob_up)]],'From '+date(record.live.origin)+(f.passed?'. Date passed.':'. Not yet scored.'));
}
function eventTip(e){
  const a=record.observations.get(stamp(e.day)), b=record.observations.get(stamp(e.day)+7*dayMs);
  return tip(safe(e.title),date(e.day)+' · '+e.type,[b?.price&&a?.price&&['Next 7 days',colored(b.price/a.price-1)]],
    '<a href="'+safe(e.url)+'" target="_blank" rel="noopener">Official notice ↗</a>');
}
function visibleStats(lo,hi){
  const a=record.points.filter(r=>r.x>=lo&&r.x<=hi&&r.price!=null).map(r=>r.price);
  el('rangeStats').textContent=a.length?'In view: low '+money(Math.min(...a))+', high '+money(Math.max(...a))+', '+a.length+' quotes':'No observed quotes in view';
}
function chartOption(print=false){
  const {points,observations,events,anchor,forecasts}=record;
  const end=stamp(anchor), forecast=forecasts.filter(f=>f.h<=settings.h);
  const live=settings.live&&record.live?.available?record.live.forecasts.filter(f=>f.h<=settings.h):[];
  // Daily quotes collected after the archive push the start of the unknown period forward.
  const seen=points.reduce((t,a)=>a.price!=null&&a.x>t?a.x:t,end);
  const bound=Math.max(seen,forecast.length?stamp(forecast.at(-1).day):end,live.length?stamp(live.at(-1).day):end);
  const first=points.find(a=>a.price!=null)?.x||points[0].x;
  const last=points.findLast(a=>a.price!=null);
  const until=forecast.length?end:last?.x||end;
  const lo=Math.max(first,until-(lookback[settings.range]-1)*dayMs);
  const zoom=settings.zoom||[lo,bound];
  const c=print?{accent:'#1f4e79',forecast:'#b5651d',archive:'#4f7a6a',other:'#7a5c99',ink:'#1d1d1b',faint:'#6b665c',paper:'#ffffff',grid:'#e6e1d8',shade:'#f3efe7'}
    :{accent:css('accent'),forecast:css('forecast'),archive:css('archive'),other:css('other'),ink:css('ink'),faint:css('faint'),paper:css('paper'),grid:css('grid'),shade:css('shade')};
  const legend=[],series=[],extra=settings.vol||settings.relative;
  function line(name,data,color,type='solid',width=1.6,index=0,key=name){
    const l={name,type:'line',xAxisIndex:index,yAxisIndex:index,data,showSymbol:false,symbol:'circle',
      symbolSize:5,smooth:false,connectNulls:false,clip:true,itemStyle:{color},lineStyle:{width,color,type},emphasis:{disabled:true}};
    series.push(l);
    if(key)legend.push({label:key,kind:'line',color,type});
    return l;
  }
  function band(lower,upper,color,opacity){
    series.push({type:'custom',silent:true,tooltip:{show:false},clip:true,z:2,
      data:lower.slice(1).map((r,i)=>[lower[i][0],lower[i][1],upper[i][1],r[0],r[1],upper[i+1][1]]),
      encode:{x:[0,3],y:[1,2,4,5]},renderItem:(params,api)=>({type:'polygon',shape:{
        points:[[0,1],[3,4],[3,5],[0,2]].map(([x,y])=>api.coord([api.value(x),api.value(y)]))},style:{fill:color,opacity}})});
  }
  const hist=line('Market',points.map(a=>[a.x,a.price]),c.accent,'solid',1.7,0,'Market quote');
  hist.z=3;
  hist.areaStyle={origin:'start',color:new echarts.graphic.LinearGradient(0,0,0,1,[{offset:0,color:c.accent+'26'},{offset:1,color:c.accent+'00'}])};
  if(settings.events){
    hist.markPoint={symbol:'circle',symbolSize:7,itemStyle:{color:c.paper,borderColor:c.ink,borderWidth:1.3},
      label:{show:false},tooltip:{trigger:'item',formatter:p=>eventTip(p.data.event)},
      data:events.filter(e=>observations.get(stamp(e.day))?.price).map(e=>({event:e,coord:[stamp(e.day),observations.get(stamp(e.day)).price]}))};
  }
  for (const [k,col] of Object.entries({sma7:'#9a7b2f',sma30:'#7a5c99',sma90:'#8c4a5a',ema:'#5d7a3a',upper:'#8b857a',lower:'#8b857a',relative:'#9a6a2f',vol:'#6d5f99'})){
    if(!settings[k]&&!(settings.bands&&['upper','lower'].includes(k)))continue;
    line('',points.map(a=>[a.x,a[k]??null]),col,'solid',1.1,+['relative','vol'].includes(k),k==='lower'?'':k==='upper'?'Bollinger bands':overlays[k]);
  }
  const map=new Map(forecast.map(f=>[stamp(f.day),f]));
  const liveMap=new Map(live.map(f=>[stamp(f.day),f]));
  if(forecast.length||live.length){
    // Shade the projection period and mark where the archive ends.
    // Drawn as the lowest custom layer so bands and lines always sit on top of it.
    series.push({type:'custom',silent:true,z:0,tooltip:{show:false},clip:true,data:[[seen,bound,null]],encode:{x:[0,1],y:2},
      renderItem:(params,api)=>{
        const a=api.coord([api.value(0),0])[0],b=api.coord([api.value(1),0])[0],g=params.coordSys;
        return {type:'group',children:[{type:'rect',shape:{x:a,y:g.y,width:Math.max(0,b-a),height:g.height},style:{fill:c.shade}},
          {type:'text',style:{text:'Projection',x:a+8,y:g.y+6,fill:c.faint,font:'italic 11px Georgia, serif'}}]};
      }});
    hist.markLine={silent:true,symbol:'none',lineStyle:{color:c.faint,type:seen>end?'dashed':'solid',width:.8,opacity:.6},
      label:{show:seen>end,formatter:'Archive ends',position:'insideStartTop',color:c.faint,fontSize:10.5,fontStyle:'italic',fontFamily:'Georgia, serif'},data:[{xAxis:end}]};
  }
  if(live.length){
    const origin=stamp(record.live.origin),base=live[0].base;
    const at=k=>[[origin,base],...live.map(f=>[stamp(f.day),f[k]])];
    band(at('q10'),at('q90'),c.forecast,!print&&document.documentElement.classList.contains('dark')?.11:.16);
    if(settings.paths){
      record.live.paths.forEach((path,i)=>{
        const p=line('',[[origin,base],...path.slice(0,settings.h).map((v,k)=>[origin+(k+1)*dayMs,v])],c.faint,'solid',.8,0,'');
        p.silent=true;p.tooltip={show:false};p.lineStyle.opacity=.35;
      });
      legend.push({label:'Resampled paths',kind:'line',color:c.faint,type:'solid'});
    }
    line('Live',at('q50'),c.forecast,'solid',1.9,0,'');
    legend.splice(1,0,{label:'Live v2 · median and 80% range'+(record.live.expired?' (expired)':''),kind:'band',color:c.forecast});
  }
  if(forecast.length){
    const path=k=>[[end,forecast[0].base],...forecast.map(f=>[stamp(f.day),f.values[k]])];
    if(settings.band&&[settings.model,settings.other].includes('RHM')){
      band(path('lower80'),path('upper80'),c.archive,.12);
      legend.push({label:'Archived RHM 80% range',kind:'band',color:c.archive});
    }
    for(const [k,col] of [[settings.model,c.archive],[settings.other,c.other]]){
      if(!k)continue;
      const curve=line(label(k),path(k),col,k===settings.other?'dotted':'dashed',1.4,0,'Archived '+label(k));
      curve.showSymbol=true;curve.symbol='circle';curve.symbolSize=5;curve.itemStyle={color:c.paper,borderColor:col,borderWidth:1.3};
    }
  }
  if(!print){
    el('legend').innerHTML=legend.map(l=>'<span>'+(l.kind==='band'?'<i class="sw band" style="--c:'+l.color+'"></i>':'<i class="sw" style="border-color:'+l.color+';border-top-style:'+l.type+'"></i>')+safe(l.label)+'</span>').join('');
    visibleStats(...zoom);
  }
  const axisMoney=v=>Number.isInteger(v)?'$'+v.toLocaleString('en-US'):money(v);
  const axis={type:'time',min:Math.min(first,lo),max:bound,boundaryGap:false,axisLabel:{hideOverlap:true,color:c.faint,fontSize:11,margin:10,
    formatter:v=>zoom[1]-zoom[0]>365*dayMs?new Date(v).toLocaleDateString('en-US',{timeZone:'UTC',month:'short',year:'2-digit'}):date(v,false)},axisLine:{lineStyle:{color:c.grid}},axisTick:{show:false},splitNumber:window.innerWidth<600?4:7,splitLine:{show:false}};
  const y={type:'value',scale:true,position:'right',splitNumber:5,splitLine:{lineStyle:{color:c.grid,type:[3,4]}},axisLine:{show:false},axisLabel:{fontSize:11,color:c.faint,formatter:axisMoney,margin:12}};
  const top=print?80:14;
  return {backgroundColor:c.paper,useUTC:true,animation:false,textStyle:{fontFamily:'"Segoe UI", system-ui, sans-serif',color:c.ink},
    title:print?{text:record.card.name+' · '+record.card.printing,left:12,textStyle:{fontSize:20,color:c.ink,fontFamily:'Georgia, serif',fontWeight:'normal'},
      subtext:'Rarity Labs · TCGplayer reference quotes via TCGCSV, USD · market through '+(record.quotes_through||anchor)+' · '+legend.map(x=>x.label).join(', '),subtextStyle:{color:c.faint}}:undefined,
    grid:extra?[{left:8,right:64,top,bottom:'33%'},{left:8,right:64,top:'73%',bottom:30}]:[{left:8,right:64,top,bottom:30}],
    dataZoom:[{type:'inside',xAxisIndex:extra?[0,1]:[0],filterMode:'weakFilter',startValue:zoom[0],endValue:zoom[1],minValueSpan:Math.min(3*dayMs,bound-first),throttle:24,
      zoomOnMouseWheel:'ctrl',moveOnMouseWheel:false,moveOnMouseMove:true}],
    xAxis:extra?[{...axis,axisLabel:{show:false}},{...axis,gridIndex:1}]:[axis],
    yAxis:extra?[y,{...y,gridIndex:1,splitNumber:2,axisLabel:{color:c.faint,fontSize:10,formatter:n=>(n*100).toFixed(1)+'%'}}]:[y],
    axisPointer:{link:[{xAxisIndex:'all'}],label:{formatter:p=>p.axisDimension==='x'?date(p.value):p.axisIndex?percent(p.value):money(p.value)}},
    tooltip:{trigger:'axis',confine:true,enterable:true,transitionDuration:0,backgroundColor:c.paper,borderColor:c.grid,borderWidth:1,padding:[9,11],
      textStyle:{color:c.ink,fontSize:12},extraCssText:'max-width:270px;white-space:normal;box-shadow:0 2px 10px rgba(40,30,10,.08);border-radius:3px',
      axisPointer:{type:'line',lineStyle:{color:c.faint,width:.8,type:[3,3]}},
      formatter:p=>{const x=p[0]?.axisValue;const parts=[map.has(x)?forecastTip(map.get(x)):observations.has(x)?historicalTip(observations.get(x)):'',liveMap.has(x)?liveTip(liveMap.get(x)):''].filter(Boolean);return parts.join('')}},
    series};
}
function paint(){
  if(!record||el('explore').hidden)return;
  if(!chart){
    chart=echarts.init(el('graph'),null,{renderer:'svg'});
    new ResizeObserver(()=>chart.resize()).observe(el('graph'));
    chart.on('datazoom',()=>{
      const z=chart.getOption().dataZoom[0];
      settings.zoom=[z.startValue,z.endValue];visibleStats(...settings.zoom);
    });
  }
  // Replace only the parts that change. Replacing everything disposes the tooltip while a pending
  // hover can still try to show it, which throws inside ECharts.
  chart.dispatchAction({type:'hideTip'});
  chart.resize();chart.setOption(chartOption(),{replaceMerge:['series','grid','xAxis','yAxis','dataZoom']});
}
function saveBlob(data,type,filename){
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type}));
  a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function toCSV(rows,filename){
  const value=v=>{let s=String(v??'');if(typeof v==='string'&&/^[=+@-]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};
  saveBlob(rows.map(row=>row.map(value).join(',')).join('\r\n'),'text/csv;charset=utf-8',filename+'.csv');
}
function exportFigure(type){
  const file='rarity-'+record.card.id+'-'+record.anchor;
  if(type==='CSV'){
    const data=[['kind','date','variant','USD','source','horizon','model','generated_utc','lower80','upper80','version','dataset']];
    for(const a of record.points)if(a.price!=null)data.push(['quote',a.day,record.card.id,a.price,record.source,'','','','','','',record.dataset]);
    for(const f of record.forecasts.filter(f=>f.h<=settings.h))for(const k of [settings.model,settings.other].filter(Boolean)){
      data.push(['projection',f.day,record.card.id,f.values[k],'Rarity Labs',f.h,k,f.generated,k==='RHM'?f.values.lower80:'',k==='RHM'?f.values.upper80:'',record.version,record.dataset]);
    }
    if(record.live?.available)for(const f of record.live.forecasts.filter(f=>f.h<=settings.h))
      data.push(['live_projection',f.day,record.card.id,f.q50,'Rarity Labs',f.h,record.live.model,record.live.generated,f.q10,f.q90,record.live.run,'prospective ledger']);
    return toCSV(data,file);
  }
  if(type==='Print / PDF'){window.print();return}
  const tmp=echarts.init(document.createElement('div'),null,{renderer:'svg',width:1400,height:680});
  tmp.setOption(chartOption(true));
  const svg=tmp.renderToSVGString();tmp.dispose();
  if(type==='SVG')return saveBlob(svg,'image/svg+xml',file+'.svg');
  const image=new Image(),url=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml'}));
  image.onload=()=>{
    const canvas=document.createElement('canvas');canvas.width=4200;canvas.height=2040;
    canvas.getContext('2d').drawImage(image,0,0,4200,2040);URL.revokeObjectURL(url);
    canvas.toBlob(b=>saveBlob(b,'image/png',file+'.png'));
  };
  image.src=url;
}
