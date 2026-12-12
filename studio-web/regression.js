'use strict';
const Regression = (() => {
  const $ = id => document.getElementById(id);
  const labels = {full:'全对', partial:'部分正确', wrong:'错误', truncated:'截断', missing:'缺测', unattempted:'未尝试'};
  const score = n => n == null ? '—' : n.toLocaleString('zh-CN', {maximumFractionDigits: 2});
  const change = n => n == null ? '—' : (n > 0 ? '+' : '') + score(n);
  let revision = 0;

  function node(name, text) {
    const el = document.createElement(name);
    if (text != null) el.textContent = text;
    return el;
  }
  function table(host, headings, rows) {
    const wrap = node('div'), grid = node('table');
    wrap.className = 'scroll';
    const head = grid.createTHead().insertRow();
    headings.forEach(h => head.append(node('th', h)));
    const body = grid.createTBody();
    rows.forEach(cells => {
      const tr = body.insertRow();
      cells.forEach(text => tr.append(node('td', text)));
    });
    wrap.append(grid);
    host.append(wrap);
  }
  function conditions(r) {
    const values = [r.model, r.protocol, r.version, r.measurement?.form_sha256];
    if ((r.suite ?? 'challenge') !== 'challenge' || r.status !== '完成' || !r.id ||
        !values.every(v => typeof v === 'string' && v.trim()) || !/^[0-9a-f]{64}$/.test(values[3]) ||
        !/(Z|[+-]\d\d:\d\d)$/.test(r.started) || !Number.isFinite(Date.parse(r.started))) return null;
    // Keep saved baseline keys compatible for the historical default route.
    if (r.base_url) values.push(r.base_url);
    if ((r.concurrency ?? 1) !== 1) values.push(r.concurrency);
    return JSON.stringify(values);
  }
  function display(data, host) {
    host.replaceChildren();
    const diff = data.total_delta;
    host.append(node('h4', diff == null ? '加权总分变化待定' : `加权总分 ${score(data.baseline_total)} → ${score(data.current_total)}（${change(diff)} 分）`));
    host.append(node('p', `基线 ${data.baseline_id} · 可评分 ${data.baseline_graded}/${data.planned} 题；本次 ${data.current_id} · 可评分 ${data.current_graded}/${data.planned} 题。`));
    host.append(node('p', '单次分差可能来自采样波动。请先核对下方发生变化的题目及原回答，再用相同模型、协议和题本重复评测，查看历史中的分数范围。'));
    host.append(node('h4', '各维度变化 · 仅比较两次均可评分的题目'));
    table(host, ['维度', '权重', '基线可评分', '本次可评分', '共同可评分', '配对均分变化'], data.dimensions.map(d =>
      [d.title, d.weight+'%', d.baseline_graded+'/'+d.planned, d.current_graded+'/'+d.planned, d.paired+'/'+d.planned, change(d.delta)]));
    const missing = data.tasks.filter(t => t.delta == null);
    const paired = data.tasks.filter(t => t.delta != null);
    const changed = paired.filter(t => t.delta !== 0 || t.baseline_outcome !== t.current_outcome);
    const unchanged = paired.filter(t => t.delta === 0 && t.baseline_outcome === t.current_outcome);
    function taskList(label, tasks, open) {
      const section = node('details');
      section.open = open && tasks.length > 0;
      section.append(node('summary', `${label}（${tasks.length} 题）`));
      const outcome = (status, points) => `${labels[status] || status} · ${score(points)}`;
      if (tasks.length) table(section, ['任务', '基线', '本次', '变化（分）'], tasks.map(t =>
        [`${t.id} · ${t.title}`, outcome(t.baseline_outcome, t.baseline), outcome(t.current_outcome, t.current), change(t.delta)]));
      host.append(section);
    }
    taskList('判定或得分变化', changed, true);
    taskList('缺测或未尝试', missing, true);
    taskList('未变化', unchanged, false);
  }
  function render(r, known, api) {
    const key = conditions(r), select = $('baseline'), host = $('compareResult');
    revision++;
    host.replaceChildren();
    $('comparison').hidden = (r.suite ?? 'challenge') !== 'challenge';
    $('compareConditions').textContent = key ? `${r.model} · 协议 ${r.protocol} · 并发 ${r.concurrency ?? 1} · ${r.version} · 题本 SHA-256 ${r.measurement.form_sha256}` : '仅能对照已完成且保存了协议、版本和题本指纹的通用挑战记录。';
    const choices = key ? known.filter(b => conditions(b) === key && b.id !== r.id && Date.parse(b.started) < Date.parse(r.started)) : [];
    choices.sort((a,b) => Date.parse(b.started)-Date.parse(a.started) || a.id.localeCompare(b.id));
    select.replaceChildren(new Option(choices.length ? '请选择基线' : '暂无符合条件的较早记录', ''));
    // Store only the report id. Eligibility is rechecked including the destination.
    const pinFields = [r.model, r.protocol, r.version, r.measurement?.form_sha256];
    if ((r.concurrency ?? 1) !== 1) pinFields.push(r.concurrency);
    const storageKey = 'myarthub-regression-baseline:' + JSON.stringify(pinFields);
    let pinned = '';
    if (key) {
      try {
        const stored = localStorage.getItem(storageKey);
        if (stored && known.some(item => item.id === stored && conditions(item) === key)) pinned = stored;
      } catch { /* Comparison still works without storage. */ }
    }
    for (const b of choices) select.add(new Option(`${new Date(b.started).toLocaleString('zh-CN')} · ${b.id} · 可评分 ${b.summary.graded}/${b.planned}`, b.id));
    if (choices.some(b => b.id === pinned)) select.value = pinned;
    const sync = () => {
      select.disabled = choices.length === 0;
      $('compareBtn').disabled = !select.value;
      $('pinBaseline').disabled = !select.value || select.value === pinned;
      $('pinCurrent').disabled = !key || r.id === pinned;
      $('pinStatus').textContent = pinned ? `此条件的健康基线：${pinned}` : '尚未保存健康基线。';
    };
    const save = id => {
      try { localStorage.setItem(storageKey, id); pinned = id; sync(); }
      catch { $('pinStatus').textContent = '浏览器无法保存基线，仍可手动对照。'; }
    };
    select.onchange = () => { revision++; host.replaceChildren(); sync(); };
    $('pinBaseline').onclick = () => save(select.value);
    $('pinCurrent').onclick = () => save(r.id);
    $('compareBtn').onclick = async () => {
      const ticket = ++revision;
      host.textContent = '正在读取已有报告…';
      $('compareBtn').disabled = true;
      try {
        const data = await api(`/api/runs/${encodeURIComponent(r.id)}/compare?baseline=${encodeURIComponent(select.value)}`);
        if (ticket === revision) display(data, host);
      } catch (e) { if (ticket === revision) host.textContent = e.message; }
      finally { if (ticket === revision) sync(); }
    };
    sync();
  }
  function artifacts(r) {
    const list = $('artifactList');
    list.replaceChildren();
    const tasks = (r.suite ?? 'challenge') === 'challenge' ? r.results.filter(t => t.preview_available === true && t.group === 'frontend') : [];
    $('artifacts').hidden = !tasks.length;
    for (const t of tasks) {
      const details = node('details');
      details.append(node('summary', `${t.id} · ${t.title}`));
      details.ontoggle = () => {
        if (!details.open) { details.querySelector('iframe')?.remove(); return; }
        if (details.querySelector('iframe')) return;
        const frame = node('iframe');
        frame.title = `${t.id} 作品预览`;
        frame.setAttribute('sandbox','');
        frame.referrerPolicy = 'no-referrer';
        frame.loading = 'lazy';
        frame.src = `/api/runs/${encodeURIComponent(r.id)}/preview/${t.id}`;
        details.append(frame);
      };
      list.append(details);
    }
  }
  return {render, artifacts};
})();
