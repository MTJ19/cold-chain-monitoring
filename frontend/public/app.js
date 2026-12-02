const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const icons = {
 grid:'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
 box:'<path d="m12 3 9 5v9l-9 5-9-5V8l9-5Z"/><path d="m3 8 9 5 9-5M12 13v9M7.5 5.5l9 5"/>',
 chart:'<path d="M4 3v17h17M8 15l4-5 4 3 5-7"/>',bell:'<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9ZM10 21h4"/>',
 pulse:'<path d="M2 12h5l3-8 4 16 3-8h5"/>',help:'<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 4 2c-1.5 1-1.5 1-1.5 3M12 17h.01"/>',
 refresh:'<path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.5 7a7.5 7.5 0 0 1 12.6-2L20 8M4 16l1.9 3A7.5 7.5 0 0 0 18.5 17"/>',
 play:'<path d="m8 4 12 8-12 8V4Z"/>',shield:'<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z"/><path d="m8 12 3 3 5-6"/>',
 clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
 info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7h.01"/>',thermometer:'<path d="M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0ZM12 7v11"/>',more:'<path d="m9 5 7 7-7 7"/>'
};
function icon(name){return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]||icons.box}</svg>`}
function mountIcons(){$$('[data-icon]').forEach(e=>e.innerHTML=icon(e.dataset.icon))}
const esc = value => String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const date = ts => ts ? new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'}).format(new Date(ts)) : 'Not recorded';
const timeOnly = ts => new Intl.DateTimeFormat(undefined,{hour:'2-digit',minute:'2-digit',second:'2-digit'}).format(new Date(ts));
const num = (v,d=0) => new Intl.NumberFormat(undefined,{maximumFractionDigits:d}).format(v);
const state={shipments:[],history:[],historyLoaded:false,historyError:'',page:'overview',selected:'',trendToken:0,sim:null,loading:false};
const badge = status => `<span class="badge ${['OK','RISK','BREACH'].includes(status)?status.toLowerCase():'unknown'}">${esc(status)}</span>`;
function age(ts){if(!ts)return 'No reading';const s=Math.max(0,(Date.now()-ts)/1000);if(s<90)return `${Math.floor(s)}s ago`;if(s<3600)return `${Math.floor(s/60)}m ago`;if(s<86400)return `${Math.floor(s/3600)}h ago`;return `${Math.floor(s/86400)}d ago`}
function fresh(ts){return ts>0&&Date.now()-ts<Number($('#offline-after').value)*1000}
function toast(text){$('#toast').textContent=text;$('#toast').classList.add('show');clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#toast').classList.remove('show'),4500)}
async function api(path,body){const response=await fetch('/api/'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});const data=await response.json();if(!response.ok)throw Error(data.error||'The request failed.');return data}
function navigate(){const name=location.hash.slice(1).split('?')[0]||'overview';state.page=['overview','shipments','history','alerts','simulator','about'].includes(name)?name:'overview';$$('.page').forEach(e=>e.classList.toggle('active',e.id==='page-'+state.page));$$('[data-page]').forEach(e=>{const active=e.dataset.page===state.page;e.classList.toggle('active',active);active?e.setAttribute('aria-current','page'):e.removeAttribute('aria-current')});if(state.page==='history')loadHistory();if(state.page==='simulator')pollSimulation();if(state.page==='shipments')renderShipments();}
function renderTable(rows){if(!rows.length)return '<div class="empty-state">No shipments match your filters.</div>';return `<table><thead><tr><th>Shipment ID</th><th>Status</th><th>Temperature</th><th>Humidity</th><th>Last reading</th><th><span class="sr-only">Details</span></th></tr></thead><tbody>${rows.map(r=>`<tr><td><a class="shipment-link" href="#shipments?shipment=${encodeURIComponent(r.id)}">${icon('box')}${esc(r.id)}</a></td><td>${badge(r.status)}</td><td class="temperature">${num(r.temperature,2)}<span class="muted"> °C</span></td><td>${num(r.humidity,1)}<span class="muted"> %</span></td><td><span class="freshness ${fresh(r.ts)?'recent':''}" title="${esc(date(r.ts))}">${age(r.ts)} · ${fresh(r.ts)?'Reporting':'Offline'}</span></td><td><a class="row-action" aria-label="View ${esc(r.id)} temperature history" href="#shipments?shipment=${encodeURIComponent(r.id)}">${icon('more')}</a></td></tr>`).join('')}</tbody></table>`}
function renderShipments(){const q=$('#shipment-search').value.trim().toLowerCase(),status=$('#status-filter').value;$('#shipments-table').innerHTML=renderTable(state.shipments.filter(r=>r.id.toLowerCase().includes(q)&&(status==='all'||r.status===status)));const id=new URLSearchParams(location.hash.split('?')[1]||'').get('shipment');$('#shipment-list').hidden=Boolean(id);$('#shipment-detail').hidden=!id;if(!id){state.selected=null;return}if(state.selected!==id){state.selected=id;$('#shipment-detail').hidden=false;$('#detail-title').textContent=id+' · Temperature history';const r=state.shipments.find(r=>r.id===id);$('#detail-description').textContent=r?`Last reading: ${date(r.ts)} · ${r.message}`:'Historical temperature readings from S3.';drawTrend(id,'#detail-chart')} }
function renderOverview(){const rows=state.shipments,n=rows.length,ok=rows.filter(r=>r.status==='OK').length,risk=rows.filter(r=>r.status==='RISK').length,breach=rows.filter(r=>r.status==='BREACH').length,recent=rows.filter(r=>fresh(r.ts)).length;const stats=[['Shipments monitored',n,'Across your AWS state table','box'],['Within temperature limits',ok,'Based on latest recorded status','shield'],['Need attention',risk+breach,`${risk} risk · ${breach} breach`,'bell'],['Reporting recently',recent,'Within the configured offline interval','pulse']];$('#stats').innerHTML=stats.map((s,i)=>`<article class="stat ${i===2?'attention':''}"><span>${s[0]}</span><strong>${num(s[1])}</strong><small>${s[2]}</small></article>`).join('');const pct=n?Math.round(ok/n*100):0;$('#health-chart').innerHTML=`<div class="donut" style="background:conic-gradient(#188978 0 ${n?ok/n*360:0}deg,#d5a256 ${n?ok/n*360:0}deg ${n?(ok+risk)/n*360:0}deg,#cc6962 ${n?(ok+risk)/n*360:0}deg ${n?(ok+risk+breach)/n*360:0}deg,#e7edef ${n?(ok+risk+breach)/n*360:0}deg 360deg)"><div class="donut-label"><strong>${pct}%</strong><small>within limits</small></div></div><div class="health-legend"><span><i class="legend-dot" style="background:#188978"></i>OK <b>${ok}</b></span><span><i class="legend-dot" style="background:#d5a256"></i>Risk <b>${risk}</b></span><span><i class="legend-dot" style="background:#cc6962"></i>Breach <b>${breach}</b></span></div>`;$('#overview-table').innerHTML=renderTable(rows.slice(0,5));const current=$('#overview-shipment').value;const ids=[...new Set([...rows.map(r=>r.id),...state.history.map(r=>r.shipment_id)])];$('#overview-shipment').innerHTML=ids.map(id=>`<option value="${esc(id)}">${esc(id)}</option>`).join('');if(ids.includes(current))$('#overview-shipment').value=current;else if(ids.length)drawTrend(ids[0],'#overview-chart');renderAlerts();renderShipments()}
async function refresh(silent=false){if(state.loading)return;state.loading=true;try{const data=await api('shipments');state.shipments=data.items;$('#global-error').hidden=true;$('#updated').textContent='Updated '+timeOnly(data.fetched_at);renderOverview();if(!silent)toast('Shipment data refreshed')}catch(e){$('#global-error').hidden=false;$('#global-error').textContent=e.message;if(!state.shipments.length){$('#updated').textContent='Awaiting AWS data';$('#stats .stat small').textContent='AWS data unavailable';$('#overview-shipment').innerHTML='<option value="">No shipment data</option>';for(const selector of ['#overview-chart','#health-chart'])$(selector).textContent='Awaiting shipment data';$('#overview-table').innerHTML='<div class="empty-state">Unable to load shipments. Check AWS access and refresh.</div>';$('#shipments-table').innerHTML=$('#overview-table').innerHTML}}finally{state.loading=false}}
function prediction(items) {
  const rows = items.slice(-30);
  if (rows.length && (rows.at(-1).temp_c<2 || rows.at(-1).temp_c>8 || rows.at(-1).humidity>80)) return {status:'BREACH',slope:null,seconds:null};
  if (rows.length < 10) return {status:'OK', slope:null, seconds:null};
  const first = rows[0].ts;
  const xs = rows.map(r => (r.ts-first)/1000);
  const mx = xs.reduce((a,b)=>a+b,0)/rows.length;
  const my = rows.reduce((a,r)=>a+r.temp_c,0)/rows.length;
  const denominator = xs.reduce((a,x)=>a+(x-mx)**2,0);
  const slope = denominator ? rows.reduce((a,r,i)=>a+(xs[i]-mx)*(r.temp_c-my),0)/denominator : 0;
  const last = rows.at(-1);
  if (last.temp_c<2 || last.temp_c>8 || last.humidity>80) return {status:'BREACH',slope,seconds:null};
  const seconds = slope>=.02 && last.temp_c>=5.5 ? (8-last.temp_c)/slope :
    slope<=-.02 && last.temp_c<=4.5 ? (2-last.temp_c)/slope : null;
  return {slope,seconds:seconds!==null && seconds<=120 ? seconds : null,
    status:seconds!==null && seconds<=120 ? 'RISK':'OK'};
}
function runSummary(sim, rows) {
  let risk=null, breach=null;
  rows.forEach((r,i)=>{
    const result=prediction(rows.slice(Math.max(0,i-29),i+1));
    if (risk===null && result.status==='RISK') risk=r.ts;
    if (breach===null && (r.temp_c<2 || r.temp_c>8 || r.humidity>80)) breach=r.ts;
  });
  return {started:sim.started,shipment:sim.shipment,scenario:sim.scenario,
    readings:rows.length,excursions:rows.filter(r=>r.temp_c<2||r.temp_c>8).length,
    lead:risk!==null&&breach!==null&&risk<breach?Math.round((breach-risk)/1000):null};
}
function compareRuns(sim, rows) {
  let runs=[];
  try { runs=JSON.parse(localStorage.getItem('frostline-runs')||'[]'); } catch {}
  if (!Array.isArray(runs)) runs=[];
  if(sim.started && !sim.running && sim.exit_code===0 && rows.length) {
    const result=runSummary(sim,rows);
    runs=[result,...runs.filter(r=>r.started!==sim.started)].slice(0,40);
    try {localStorage.setItem('frostline-runs',JSON.stringify(runs));} catch {}
  }
  $('#scenario-comparison').innerHTML='<table><thead><tr><th>Scenario</th><th>Shipment</th><th>Readings</th><th>Excursions</th><th>Warning before breach</th></tr></thead><tbody>'+
    ['normal','drift','spike','wobble'].map(s=>{
      const r=runs.find(r=>r.scenario===s);
      return `<tr><td>${s}</td><td>${r?esc(r.shipment):'No completed run'}</td><td>${r?r.readings:'—'}</td><td>${r?r.excursions:'—'}</td><td>${r&&r.lead!==null?r.lead+'s':'—'}</td></tr>`;
    }).join('')+'</tbody></table>';
}
function chart(items, elapsedAxis=false){if(!items.length)return '<div class="empty-state">No archived readings yet for this shipment. New data may take a moment to appear.</div>';const W=800,H=270,L=42,R=18,T=16,B=39;let min=Math.min(0,...items.map(r=>r.temp_c)),max=Math.max(10,...items.map(r=>r.temp_c));max=Math.ceil(max+1);const forecast=prediction(items),last=items.at(-1);
const future=forecast.seconds!==null ? {ts:last.ts+forecast.seconds*1000,temp_c:last.temp_c+forecast.slope*forecast.seconds} : null;
const start=items[0].ts,end=future?future.ts:last.ts;const x=t=>L+(t-start)/(end-start||1)*(W-L-R),y=v=>T+(max-v)/(max-min)*(H-T-B);const sampled=items.length>1000?items.filter((_,i)=>i%Math.ceil(items.length/1000)===0||i===items.length-1):items;const points=sampled.map(r=>`${x(r.ts).toFixed(2)},${y(r.temp_c).toFixed(2)}`).join(' ');const grid=[0,2,4,6,8,10].filter(v=>v>=min&&v<=max);return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Temperature history: ${items.length} readings, ranging from ${num(Math.min(...items.map(r=>r.temp_c)),2)} to ${num(Math.max(...items.map(r=>r.temp_c)),2)} degrees Celsius"><defs><linearGradient id="chart-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#0a8e82" stop-opacity=".13"/><stop offset="100%" stop-color="#0a8e82" stop-opacity="0"/></linearGradient></defs><rect x="${L}" y="${y(8)}" width="${W-L-R}" height="${y(2)-y(8)}" fill="#182b32"/>${grid.map(v=>`<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="${v===2||v===8?'#608498':'#34393f'}" stroke-dasharray="${v===2||v===8?'5 5':'0'}"/><text x="${L-10}" y="${y(v)+4}" text-anchor="end">${v}°</text>`).join('')}<polygon points="${L},${H-B} ${points} ${x(sampled.at(-1).ts)},${H-B}" fill="url(#chart-fill)"/>${future ? `<line x1="${x(last.ts)}" y1="${y(last.temp_c)}" x2="${x(future.ts)}" y2="${y(future.temp_c)}" stroke="#f4cb89" stroke-width="3" stroke-dasharray="7 5"/>` : ''}<polyline points="${points}" fill="none" stroke="#9edbf2" stroke-width="2.3" stroke-linejoin="round"/>${[0,.25,.5,.75,1].map(f=>`<text class="axis-label" x="${L+f*(W-L-R)}" y="${H-12}" text-anchor="${f===0?'start':f===1?'end':'middle'}">${elapsedAxis ? Math.round(f*(end-start)/1000)+'s' : new Intl.DateTimeFormat(undefined,{hour:'2-digit',minute:'2-digit'}).format(new Date(start+f*(end-start)))}</text>`).join('')}</svg>`}
async function drawTrend(id,target){const token=Date.now()+Math.random();const el=$(target);el.dataset.request=token;el.innerHTML='<div class="loading-state">Querying temperature history…</div>';try{const data=await api('trend?shipment='+encodeURIComponent(id));if(el.dataset.request!==String(token))return;el.innerHTML=chart(data.items);if(target==='#overview-chart')$('#trend-count').textContent=num(data.items.length)+' readings'}catch(e){if(el.dataset.request===String(token))el.innerHTML=`<div class="empty-state">${esc(e.message)}</div>`}}
async function loadHistory(){if(state.historyLoaded)return;$('#history-bars').innerHTML='<div class="loading-state">Querying archived shipments…</div>';try{const data=await api('history');state.history=data.items;state.historyLoaded=true;$('#history-bars').innerHTML=data.items.length?data.items.map(r=>`<div class="bar-row"><span class="shipment-link">${esc(r.shipment_id)}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.max(0,Math.min(100,r.pct_out_of_range))}%"></div></div><strong>${num(r.pct_out_of_range,2)}%</strong></div>`).join(''):'<div class="empty-state">No archived shipments yet.</div>';$('#history-table').innerHTML=`<table><thead><tr><th>Shipment</th><th>Readings</th><th>Out of range</th><th>Excursion rate</th><th>Min temp</th><th>Max temp</th></tr></thead><tbody>${data.items.map(r=>`<tr><td><a class="shipment-link" href="#shipments?shipment=${encodeURIComponent(r.shipment_id)}">${esc(r.shipment_id)}</a></td><td>${num(r.readings)}</td><td>${num(r.out_of_range)}</td><td>${num(r.pct_out_of_range,2)}%</td><td>${num(r.min_temp_c,2)}°C</td><td>${num(r.max_temp_c,2)}°C</td></tr>`).join('')}</tbody></table>`;renderOverview()}catch(e){$('#history-bars').innerHTML=`<div class="empty-state">${esc(e.message)} Refresh the page to try again.</div>`;$('#history-table').innerHTML=''}}
function renderAlerts(){const alerts=state.shipments.filter(r=>r.alert_ts>0&&r.alert_status!=='OK').sort((a,b)=>b.alert_ts-a.alert_ts);$('#alerts-list').innerHTML=alerts.length?alerts.map(r=>`<article class="panel alert-card"><span class="alert-icon">${icon('bell')}</span><div><h2>${esc(r.id)} · ${esc(r.alert_status.toLowerCase())} recorded</h2><p>Latest recorded alert for this shipment. Current status: ${esc(r.status)}.</p><time datetime="${new Date(r.alert_ts).toISOString()}">${date(r.alert_ts)}</time></div>${badge(r.alert_status)}</article>`).join(''):'<article class="panel empty-state">No alert records are available. Normal readings do not trigger alerts.</article>'}
function download(rows,filename){if(!rows.length)return toast('No data is available to export yet.');const cols=Object.keys(rows[0]);const cell=v=>'"'+String(v??'').replace(/"/g,'""').replace(/^[=+@-]/,"'$&")+'"';const csv=[cols,...rows.map(r=>cols.map(k=>r[k]))].map(r=>r.map(cell).join(',')).join('\r\n');const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8;'}));a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}
const scenarios={normal:['Stays near 5°C. Expected status: OK.',30],drift:['Cooling fails after 20 seconds. Watch for RISK followed by BREACH. May send emails.',150],spike:['A short rise above the safe range. Expected status: BREACH. May send an email.',90],wobble:['Temperature fluctuates inside the safe range. Expected status: OK.',240]};
function showRunResults(sim, readings) {
  const samples = readings.filter(r => Number.isFinite(r.temp_c) && Number.isFinite(r.ts));
  compareRuns(sim, samples);
  const forecast=prediction(samples);
  $('#prediction-note').textContent=forecast.status==='BREACH' ? 'Latest reading has breached a configured limit.' :
    forecast.seconds!==null ? 'Dashed amber line · Estimated time to '+(forecast.slope>0?'8':'2')+' °C: '+Math.ceil(forecast.seconds)+' seconds. Based on the latest 30 readings.' :
    samples.length<10 ? 'Prediction needs at least 10 readings.' : 'No temperature limit crossing predicted within 120 seconds under the configured warning rules.';
  const temps = samples.map(r => r.temp_c);
  const count = temps.length;
  const outside = temps.filter(t => t < 2 || t > 8).length;
  const status = sim.running ? 'Running' : sim.exit_code === 0 ? 'Completed' : 'Stopped';
  const summary = sim.started ? `${sim.shipment} · ${sim.scenario} · ${status}` : 'Start a simulation below to record temperatures.';
  const label = $('#run-summary');
  if (label.textContent !== summary) label.textContent = summary;
  const celsius = t => num(t, 2) + ' °C';
  const metrics = [
    ['Readings', count],
    ['Average', count ? celsius(temps.reduce((a,b) => a+b, 0) / count) : '—'],
    ['Minimum', count ? celsius(Math.min(...temps)) : '—'],
    ['Maximum', count ? celsius(Math.max(...temps)) : '—'],
    ['Outside safe range', count ? outside + ' / ' + count : '—']
  ];
  $('#run-metrics').innerHTML = metrics.map(([label,value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join('');
  $('#run-chart').innerHTML = count ? chart(samples, true) : '<div class="empty-state">No readings recorded.</div>';
  if (state.page === 'simulator' && showRunResults.running && !sim.running) {
    $('#run-results').scrollIntoView({block: 'start'});
  }
  showRunResults.running = sim.running;
}
async function pollSimulation(){try{const sim=await api('simulation');state.sim=sim;const readings=sim.lines.filter(l=>l.startsWith('sent ')).map(l=>{try{return JSON.parse(l.slice(5))}catch{return null}}).filter(Boolean);showRunResults(sim, readings);const last=readings.at(-1);const elapsed=sim.started?Math.min(sim.duration,Math.max(0,Math.floor(Date.now()/1000-sim.started))):0;$('#sim-sent').textContent=readings.length;$('#sim-temp').textContent=last?num(last.temp_c,2)+'°C':'—';$('#sim-elapsed').textContent=elapsed+'s';$('#sim-status').textContent=sim.running?'Running · '+sim.shipment:sim.started?(sim.exit_code===0?'Completed':sim.exit_code===null?'Stopping…':'Stopped'):'Ready to run';$('#sim-progress').style.width=(sim.duration?elapsed/sim.duration*100:0)+'%';$('#start-sim').disabled=sim.running;$('#stop-sim').hidden=!sim.running;$$('#sim-form input,#sim-form select').forEach(e=>e.disabled=sim.running);if(sim.lines.length){const log=$('#sim-log');const nearEnd=log.scrollHeight-log.scrollTop-log.clientHeight<60;log.textContent=sim.lines.map(l=>{if(!l.startsWith('sent '))return l;try{const r=JSON.parse(l.slice(5));return `${timeOnly(r.ts)}  ${r.shipment_id.padEnd(14)}  ${r.temp_c.toFixed(2)} °C  ${r.humidity.toFixed(1)} %  SENT`}catch{return l}}).join('\n');if(nearEnd)log.scrollTop=log.scrollHeight}if(sim.running||state.page==='simulator'){clearTimeout(pollSimulation.timer);pollSimulation.timer=setTimeout(pollSimulation,1000)}}catch(e){$('#sim-error').textContent=e.message}}
$('#sim-form').addEventListener('submit',async e=>{e.preventDefault();$('#sim-error').textContent='';$('#start-sim').disabled=true;try{await api('simulation/start',{shipment:$('#sim-shipment').value.trim(),scenario:$('#sim-scenario').value,duration:Number($('#sim-duration').value)});toast('Simulation started. Readings are sent to AWS.');pollSimulation()}catch(err){$('#sim-error').textContent=err.message;$('#start-sim').disabled=false}});
$('#stop-sim').addEventListener('click',async()=>{try{await api('simulation/stop',{});pollSimulation()}catch(e){$('#sim-error').textContent=e.message}});
$('#sim-scenario').addEventListener('change',e=>{const [help,duration]=scenarios[e.target.value];$('#scenario-help').textContent=help;$('#sim-duration').value=duration});
$('#overview-shipment').addEventListener('change',e=>drawTrend(e.target.value,'#overview-chart'));
$('#shipment-search').addEventListener('input',renderShipments);$('#status-filter').addEventListener('change',renderShipments);
$('#export-shipments').addEventListener('click',()=>download(state.shipments,'coldchain-shipments.csv'));
$('#export-history').addEventListener('click',async()=>{await loadHistory();download(state.history,'coldchain-history.csv')});
$$('.refresh').forEach(b=>b.addEventListener('click',()=>refresh()));
window.addEventListener('hashchange',()=>{navigate();window.scrollTo({top:0,behavior:'instant'})});
$('#offline-after').addEventListener('change',()=>{try{localStorage.setItem('frostline-offline',$('#offline-after').value)}catch{}renderOverview()});
try {const saved=localStorage.getItem('frostline-offline');if(['30','90','300'].includes(saved))$('#offline-after').value=saved}catch{}
mountIcons();navigate();refresh(true);setInterval(()=>refresh(true),10000);
