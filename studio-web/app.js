'use strict';
(function(){
 const $=id=>document.getElementById(id);
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const callProtocol=r=>r.protocol || (r.requested_protocol!=='auto' && r.requested_protocol) || '待探测';
 const fmt=(n,s='')=>n==null?'—':`${Number(n).toLocaleString('zh-CN',{maximumFractionDigits:2})}${s}`;
 const active=s=>['运行中','排队中'].includes(s);
 const target=r=>r.base_url || 'MyArtHub（https://myarthub.top）';
 const outcomes={full:'全对',partial:'部分正确',wrong:'错误',truncated:'输出截断',missing:'已尝试但缺测',unattempted:'尚未尝试'};
 let selected=null, signature='',busy=false, submitting=false,known=[],currentView='lab',config=null,lastLiveId=null;
 async function api(path,opts){const resp=await fetch(path,opts);const data=await resp.json();if(!resp.ok)throw Error(data.error||`HTTP ${resp.status}`);return data}
 const post=(path,body)=>api(path,{method:'POST',headers:{'Content-Type':'application/json','X-Bench-Action':'1'},body:JSON.stringify(body)});
 function alertText(s){$('alert').textContent=s;$('alert').hidden=!s}
 function tab(name){currentView=name;for(const k of ['lab','history','method'])$(k).hidden=k!==name;document.querySelectorAll('nav button').forEach(b=>{if(b.dataset.tab===name)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')})}
 document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>tab(b.dataset.tab));
 function remember(id){try{localStorage.setItem('myarthub-bench-selected',id)}catch{ /* Storage is optional. */ }}
 function lastSelected(){try{return localStorage.getItem('myarthub-bench-selected')}catch{return null}}
 function pick(id){selected=id;signature='';remember(id);tab('lab')}
 function price(r){const p=r.summary.price;if(!p)return '无定价数据';const f=n=>Number(n).toLocaleString('en-US',{minimumFractionDigits:4,maximumFractionDigits:5});return `${r.rate.currency} ${f(p[0])}${Math.abs(p[1]-p[0])>0.000005?'–'+f(p[1]):''}`}
 const concurrencyLabel = r => r.concurrency > 1 ? '并发 ' + r.concurrency : '串行';
 const papers={challenge:'通用挑战',cs408:'考研 408',math1:'考研数学一'};
 function paperInfo(){
  const suite=$('paper').value;
  $('paperNote').textContent=suite==='challenge'?`${papers.challenge} ${config?.version||''} · ${fmt(config?.tasks)} 题 · ${Object.keys(config?.groups||{}).length} 个维度，其中 ${config?.task_catalog.filter(t => t.level === "极限").length ?? 0} 道极限题。`:`${papers[suite]} · 50 题，每题 2 分（简单 10 / 中难 20 / 高难 20）。${suite==='cs408'?'数据结构、计算机组成原理、操作系统、计算机网络':'高等数学、线性代数、概率论与数理统计'}。单独记分，加入队列时锁定本卷。`;
  $('challengePreview').hidden=suite!=='challenge';
  $('paperPreview').hidden=suite==='challenge';
  $('browseFrontier').hidden=suite!=='challenge' || !config;
 }
 async function previewExam(){
  const suite=$('paper').value, panel=$('paperPreview');
  if(suite==='challenge'||!panel.open)return;
  $('paperQuestions').textContent='正在加载…';
  try{const rows=await api('/api/papers/'+suite);
   if(suite===$('paper').value) $('paperQuestions').innerHTML=rows.map(q=>`<li><b>${esc(q.id)} · ${esc(q.level)} · ${esc(q.topic)} · ${esc(q.point)}</b><br>${esc(q.question)}</li>`).join('');
  }catch(err){if(suite===$('paper').value)$('paperQuestions').textContent=err.message}
 }
 $('paperPreview').ontoggle=previewExam;
 $('paper').onchange=()=>{paperInfo();previewExam()};
 $('historyPaper').onchange=()=>history();
 function repeatability(rows){
  const samples=new Map();
  for(const r of rows){
   const hash=r.measurement?.form_sha256;
   if(!r.model||!r.protocol||!hash||r.status!=='完成'||!Number.isFinite(r.summary.total)) continue;
   const key=JSON.stringify([r.model,target(r),r.protocol,hash,r.concurrency ?? 1]);
   if(!samples.has(key)) samples.set(key,{model:r.model,target:target(r),protocol:r.protocol,concurrency:r.concurrency,hash,scores:[]});
   samples.get(key).scores.push(r.summary.total);
  }
  const lines=Array.from(samples.values()).filter(g=>g.scores.length>1).map(g=>`<li>${esc(g.model)} · ${esc(g.target)} · ${esc(g.protocol)} · ${esc(concurrencyLabel(g))} · 题本 ${esc(g.hash.slice(0,12))}：${g.scores.length} 次完整评测，平均 ${fmt(g.scores.reduce((sum,s)=>sum+s,0)/g.scores.length)} / 最低 ${fmt(Math.min(...g.scores))} / 最高 ${fmt(Math.max(...g.scores))} 分</li>`);
  return lines.length?`<h4>同条件重复测量</h4><ul>${lines.join('')}</ul>`:'';
 }
 let historySignature='';
 function history(){
  const filter=$('historyPaper').value, list=known.filter(r=>(r.suite||'challenge')===filter);
  $('archiveSection').hidden=filter!=='challenge'||!$('archives').childElementCount;
  const nextSignature=JSON.stringify([filter,list]);
  if(nextSignature===historySignature)return;
  historySignature=nextSignature;
  if(!list.length){$('historyList').textContent='完成首次评测后，可在这里比较同版本模型。';return}
  const versions=new Map();
  for(const r of list){
   if(!versions.has(r.version)) versions.set(r.version,[]);
   versions.get(r.version).push(r);
  }
  $('historyList').innerHTML=Array.from(versions,([version,rows])=>{
   const groups=new Map();
   for(const r of rows) for(const [key,g] of Object.entries(r.summary.groups)) groups.set(key,g.title);
   const performance=filter==='challenge';
   const headers=['模型 / 记录','状态','同版总分 / 100','可评分题数',...groups.values(),...(performance?['TPS','缓存命中']:[]),'价格回算','开始时间'];
   const body=rows.map(r=>{
    const s=r.summary;
    const scores=Array.from(groups.keys(),key=>{
     const g=s.groups[key];
     return `<td>${fmt(g?.score)}${g&&g.graded<g.planned?'*':''}</td>`;
    }).join('');
    const perf=performance?`<td>${fmt(s.tps)}</td><td>${fmt(s.cache.rate,'%')} (${s.cache.known}/${s.cache.attempted})</td>`:'';
    return `<tr><td><button class="link" data-id="${esc(r.id)}">${esc(r.model)}</button><br><small>${esc(target(r))} · ${esc(callProtocol(r))} · ${esc(concurrencyLabel(r))}</small></td><td>${esc(r.status)}</td><td>${s.total==null?`区间 ${s.bounds.map(n=>fmt(n)).join('–')}`:fmt(s.total)}</td><td>${fmt(s.graded)}/${fmt(r.planned)}</td>${scores}${perf}<td>${esc(price(r))}<br><small>${s.priced}/${s.attempted} 笔</small></td><td>${esc(new Date(r.started).toLocaleString('zh-CN'))}</td></tr>`;
   }).join('');
   return `<h3>${esc(papers[filter])} · ${esc(version||'版本未记录')}</h3><table><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table>${repeatability(rows)}`;
  }).join('')+'<small>* 该维度只显示已判题的均分。不同版本的成绩请分开解读。</small>';
  $('historyList').querySelectorAll('[data-id]').forEach(b=>b.onclick=async()=>{pick(b.dataset.id);await refresh()});
 }
 const metric=(label,value,note)=>`<div class="metric"><span>${esc(label)}</span><strong>${esc(value)}</strong><small>${esc(note)}</small></div>`;
 function render(r){
  const open=new Set([...document.querySelectorAll('[data-key][open]')].map(x=>x.dataset.key));
  const s=r.summary, cache=s.cache, rate=r.rate;
   Regression.render(r,known,api);
   Regression.artifacts(r);
  $('empty').hidden=true;$('report').hidden=false;$('runTitle').textContent=r.model;
  $('runMeta').textContent=`${new Date(r.started).toLocaleString('zh-CN')} · ${r.version} · ${target(r)} · ${callProtocol(r)} · ${concurrencyLabel(r)}`;
  $('stop').hidden=!active(r.status);$('stop').disabled=stopping===r.id;$('stop').textContent=stopping===r.id?'等待当前请求结束…':'停止评测';$('download').href=`/api/runs/${r.id}/export`;
  const elapsed=r.ended?Math.max(0,(Date.parse(r.ended)-Date.parse(r.started))/1000):null;
  $('progress').innerHTML=`<div class="progressline"><span><b class="status">${esc(r.status)}</b>${esc(r.stage)}</span><small>${s.graded}/${r.planned} 题可评分 · ${s.ok}/${s.attempted} 次请求完整${elapsed!=null?' · '+fmt(elapsed,' 秒'):''}</small></div><div class="bar"><i style="width:${100*s.graded/r.planned}%"></i></div>`;
  $('metrics').innerHTML=metric(r.suite_name|| (r.version==='MAH-1.0'?'旧版基础分':'挑战题组分'),fmt(s.total),s.total==null?`当前可能范围 ${s.bounds.join('–')} / 100`:`${r.planned} 道题 · ${r.version}`)+metric('端到端 TPS',fmt(s.tps),`${s.speed_n}/3 个完整测速样本`)+metric('首字延迟',fmt(s.first,' s'),'串行测速中位数')+metric('热请求缓存命中',cache.known?fmt(cache.rate,'%'):(cache.attempted?'无可用上报':'尚无样本'),`${cache.hits} 次命中 / ${cache.known} 次明确上报 · 共 ${cache.attempted} 次`)+metric('公开价回算',price(r),`${s.priced}/${s.attempted} 次可计价 · ${r.balance_delta!=null?'站点额度差 '+fmt(r.balance_delta):'实扣未核实'}`);
  $('diagnostics').hidden=!s.diagnostics;
  $('outcomeCounts').textContent=s.diagnostics?Object.entries(outcomes).map(([key,label])=>`${label} ${fmt(s.diagnostics[key])} 题`).join('　'):'';
  $('abilityProfile').hidden = !s.profile;
  if(s.profile){
   const rows = {...s.profile.levels,'全卷':s.profile.overall};
   $('levelScores').innerHTML = Object.entries(rows).map(([label,stats]) =>
    `<tr><th scope="row">${esc(label)}</th><td>${fmt(stats.graded)} / ${fmt(stats.planned)}</td><td>${fmt(stats.mean)}</td><td>${fmt(stats.full)}</td><td>${fmt(stats.full_rate,'%')}</td></tr>`
   ).join('');
  }
  $('cache').closest('section').hidden=!!r.suite_name;
  if(r.suite_name) $('metrics').innerHTML=metric(r.suite_name,fmt(s.total),`得分区间 ${s.bounds.join('–')} / 100`)+metric('可判题数',`${s.graded}/${r.planned}`,'每题 2 分，各题等权');
  $('scores').innerHTML=Object.entries(s.groups).map(([key,g])=>`<div class="scoreline"><span>${esc(g.title)} <small>权重 ${fmt(g.weight)}%${s.profile ? ' · 全对 '+fmt(s.profile.groups[key]?.full_rate,'%') : ''}</small></span><b>${fmt(g.score)} <small>${g.graded}/${g.planned} 题</small></b></div><div class="bar"><i style="width:${g.score||0}%"></i></div>`).join('')+(rate?`<small>价格依据：${esc(rate.label)} · 快照生效 ${esc(rate.from)}</small>`:'');
  const labels={cold:'首读',warm:'同前缀改问',exact:'原样重放',control:'改前缀对照'};
  $('cache').innerHTML='<div class="scroll"><table><tr><th>条件</th><th>命中 / 上报</th><th>校验正确 / 请求</th><th>Token 覆盖</th></tr>'+Object.entries(s.controls).map(([k,c])=>`<tr><td>${labels[k]}</td><td>${c.hits} / ${c.known}</td><td>${c.correct} / ${c.attempted}</td><td>${fmt(c.coverage,'%')}</td></tr>`).join('')+'</table></div>';
  $('evidence').innerHTML=r.results.length?r.results.map(t=>{
    const rows=r.requests.filter(x=>x.id===t.id||x.id.startsWith(t.id+'-'));
    return `<details class="case" data-key="${esc(t.id)}"><summary>${esc([t.id, !r.suite_name && t.level, t.title].filter(Boolean).join(' · '))} <span>${t.outcome?esc(outcomes[t.outcome]||t.outcome)+' · ':''}${t.points==null?'未判分':(r.suite_name?`${fmt(t.points*2)} / 2 分`:fmt(t.points*100,' 分'))}</span></summary><ul>${t.checks.map(c=>`<li>${c.ok?'✓':'✗'} ${esc(c.label)} · ${esc(c.detail)}</li>`).join('')}</ul>${t.issue?`<p>${esc(t.issue)}</p>`:''}${rows.map(x=>`<details data-key="${esc(t.id+'/'+x.id)}"><summary>查看题面及回答 ${esc(x.id)}</summary><pre>${esc(x.question||'')}\n\n${esc(x.answer||x.error_detail||x.error||'无正文')}</pre></details>`).join('')}</details>`}).join(''):'<small>正在等待首道题完成。</small>';
  $('requests').innerHTML='<div class="scroll"><table><tr><th>阶段</th><th>任务</th><th>结果</th><th>输入 / 输出</th><th>缓存 token</th><th>耗时</th></tr>'+r.requests.map(x=>`<tr><td>${esc(x.phase)}</td><td>${esc(x.id)}</td><td>${esc(x.ok?'完整':x.error_detail||x.error||x.finish||'异常')}</td><td>${fmt(x.usage?.input)} / ${fmt(x.usage?.completion)}</td><td>${fmt(x.usage?.cached)}</td><td>${fmt(x.e2e,' s')}</td></tr>`).join('')+'</table></div>';
  document.querySelectorAll('[data-key]').forEach(x=>{if(open.has(x.dataset.key))x.open=true});
 }
 let singleLocked=true, submissionVersion=0;
 const keyInput=$('apiKey');
 const baseInput=$('baseUrl'), protocolInput=$('protocol');
 const protocols=['gemini','chat','messages','responses'];
 function targetError(base){
  if(!base)return '';
  try{
   const url=new URL(base);
   if(!/^https:\/\/[^/]/.test(base)||/[\s\\?#@]/.test(base)||url.protocol!=='https:'||url.username||url.password)throw Error();
  }catch{return '请输入完整的公网 HTTPS API 基址，不含凭据、查询或片段。'}
  if(!protocols.includes(protocolInput.value))return '请为自定义 API 基址选择调用协议。';
  return '';
 }
 const queueModels=()=>$('queueInput').value.split(/[\n,，\s]+/).filter(Boolean);
 function syncSubmission(){
  const ready=config?.manual_key===true && config.configured===true;
  const base=baseInput.value.trim();
  if(!base)protocolInput.value='auto';
  protocolInput.disabled=submitting || !base;
  baseInput.readOnly=submitting;
  const error=targetError(base);
  $('keyHelp').textContent=error || `本次密钥将发往 ${target({base_url:base})}。请使用该站点签发的密钥。提交成功后清空密钥框。`;
  const locked=submitting || !ready || !keyInput.value.trim() || !!error;
  $('start').disabled=!!locked || singleLocked || !$('model').value.trim();
  $('enqueueBtn').disabled=!!locked || !queueModels().length;
  keyInput.readOnly=submitting;
  $('paper').disabled=submitting;
  $('concurrency').disabled=submitting;
  $('model').readOnly=submitting;
  $('queueInput').readOnly=submitting;
 }
 protocolInput.onchange=syncSubmission;
 for(const el of [baseInput,keyInput,$('model'),$('queueInput')])el.oninput=syncSubmission;
 function renderQueue(q){
  const items=q?.queue||[], cur=q?.current;
  $('clearQueue').hidden=!items.length;
  singleLocked=!!cur || !!items.length || known.some(r=>active(r.status));
  syncSubmission();
  if(cur&&items.length){$('queueSummary').textContent=`正在评测 ${cur.model} · ${target(cur)} · ${cur.protocol || 'auto'} · ${concurrencyLabel(cur)} · 队列中还有 ${items.length} 个模型等待`}
  else if(cur){$('queueSummary').textContent=`正在评测 ${cur.model} · ${target(cur)} · ${cur.protocol || 'auto'} · ${concurrencyLabel(cur)} · 可继续添加模型到等待队列`}
  else if(items.length){$('queueSummary').textContent=`队列中有 ${items.length} 个模型等待按序评测`}
  else{$('queueSummary').textContent='按顺序逐个评测队列中的模型'}
  $('queueList').hidden=!items.length;
  $('queueList').innerHTML=items.map((item,idx)=>`<li><b>#${idx+1}</b><span>${esc(item.model)} · ${esc(target(item))} · ${esc(item.protocol||'auto')} · ${esc(papers[item.suite]||papers.challenge)} · ${esc(concurrencyLabel(item))}</span><button type="button" class="queue-remove" data-qid="${esc(item.qid)}" aria-label="移出 ${esc(item.model)}" title="移出队列">✕</button></li>`).join('');
  $('queueList').querySelectorAll('[data-qid]').forEach(btn=>btn.onclick=async()=>{try{await post('/api/queue/remove',{qid:btn.dataset.qid});await refresh()}catch(e){alertText(e.message)}});
 }
 async function refresh(){
  if(busy)return;busy=true;
  const version=submissionVersion;
  try{const [runs,q]=await Promise.all([api('/api/runs'),api('/api/queue')]);
   if(version!==submissionVersion)return;
   $('connection').hidden=true;
   known=runs;const live=known.find(r=>active(r.status));
   renderQueue(q);
   if(live&&live.id!==lastLiveId){if(!selected||selected===lastLiveId){selected=live.id;signature='';remember(selected)}lastLiveId=live.id}
   if(!selected){const prev=lastSelected();selected=live?.id||known.find(r=>r.id===prev)?.id||known[0]?.id}
   const row=known.find(r=>r.id===selected);
   if(row){const sig=[row.id,row.base_url,row.protocol,row.status,row.stage,row.summary.attempted,row.summary.graded].join('|');if(sig!==signature){const r=await api('/api/runs/'+row.id);if(r.id===selected){render(r);signature=sig}}}
   history();
  }catch(e){$('connection').hidden=false;$('connection').textContent='连接中断，正在重试。'+e.message}finally{busy=false}
 }
 async function submitModels(event){
  event.preventDefault();
  const queued=event.currentTarget===$('queueForm');
  syncSubmission();
  if($(queued?'enqueueBtn':'start').disabled){
   if(!submitting && !keyInput.value.trim())keyInput.focus();
   return;
  }
  submitting=true;
  syncSubmission();
  alertText('');
  try{
   const models=queued?{models:queueModels()}:{model:$('model').value.trim()};
   const result=await post(queued?'/api/queue':'/api/runs',{
    ...models,base_url:baseInput.value.trim(),protocol:protocolInput.value,suite:$('paper').value,concurrency:Number($('concurrency').value),api_key:keyInput.value.trim()
   });
   keyInput.value='';
   // A poll started before acceptance must not unlock the single-run button.
   submissionVersion++;
   singleLocked=true;
   if(queued)$('queueInput').value='';
   const id=queued?result.started:result.id;
   if(id)pick(id);
   await refresh();
  }catch(err){alertText(err.message)}finally{
   submitting=false;
   syncSubmission();
  }
 }
 $('launch').onsubmit=$('queueForm').onsubmit=submitModels;
 $('queueInput').onkeydown=e=>{
  if(e.key==='Enter' && (e.ctrlKey || e.metaKey) && !e.isComposing){
   e.preventDefault();
   $('queueForm').requestSubmit();
  }
 };
 $('clearQueue').onclick=async()=>{try{await post('/api/queue/clear',{});await refresh()}catch(e){alertText(e.message)}};
 let stopping=null;
 $('stop').onclick=async()=>{try{await post(`/api/runs/${selected}/stop`,{});stopping=selected;$('stop').disabled=true;$('stop').textContent='等待当前请求结束…'}catch(e){alertText(e.message)}};
 async function boot(){
  $('retryConfig').hidden=true;
  alertText('');
  try{config=await api('/api/status');$('version').textContent=config.version;$('config').textContent=config.manual_key===true && config.configured===true?'服务已就绪 · 每次提交需手动输入密钥':'本地服务尚未就绪，暂时无法提交。';
   setupCatalog(config);
   const parallel = $('concurrency');
   while(parallel.options.length > 1) parallel.remove(1);
   for(let n=2; n<=config.max_concurrency; n++) parallel.add(new Option(n+' 题',String(n)));
   const title=`${papers.challenge} · ${config.version} · ${config.tasks} 题`;
   $('paper').querySelector('[value="challenge"]').textContent=title;
   $('methodForm').textContent=`${title}，共 ${Object.keys(config.groups).length} 个维度。`;
   $('weights').textContent=`${title}｜`+Object.values(config.groups).map(([n,w])=>`${n} ${w}%`).join('　');
   for(const opt of $('paper').options){if(opt.value!=='challenge')opt.disabled=!config.exam_suites?.includes(opt.value)}
   paperInfo();await refresh();setInterval(()=>{if(!document.hidden)refresh()},2500);
  }catch(e){$('config').textContent='题库加载失败，请检查本地服务。';$('retryConfig').hidden=false;alertText(e.message);return}
  try{
   const old=await api('/api/archives');
   if(old.length){$('archiveSection').hidden=$('historyPaper').value!=='challenge';$('archives').innerHTML='<table><tr><th>日期</th><th>模型</th><th>总分</th><th>工程 / 35</th><th>科研 / 35</th><th>开源 / 30</th><th>TPS</th><th>执行结果</th></tr>'+old.map(o=>`<tr>${[o.date,o.model,fmt(o.total),fmt(o.engineering),fmt(o.research),fmt(o.oss),fmt(o.tps),o.status].map(v=>'<td>'+esc(v)+'</td>').join('')}</tr>`).join('')+'</table>'}
  }catch(e){alertText(e.message)}
 }
 $('retryConfig').onclick=boot;
 boot();
})();

