'use strict';

function setupCatalog(config) {
  const byId = id => document.getElementById(id);
  const search = byId('taskSearch');
  const group = byId('taskGroup');
  const level = byId('taskLevel');
  const clear = byId('clearFilters');
  const host = byId('preview');
  const tasks = config.task_catalog || [];
  for (const [id, [name]] of Object.entries(config.groups)) group.add(new Option(name, id));

  function render() {
    const query = search.value.trim().toLocaleLowerCase();
    const rows = tasks.filter(t =>
      (!group.value || t.group === group.value) &&
      (!level.value || (t.level || '未分级') === level.value) &&
      (!query || [t.id, t.title, t.prompt].join(' ').toLocaleLowerCase().includes(query)));
    clear.hidden = !(query || group.value || level.value);
    byId('taskCount').textContent = rows.length
      ? `显示 ${rows.length} / ${tasks.length} 题 · 筛选仅影响预览`
      : '没有匹配的题目。可以更换关键词或清除筛选。';
    host.replaceChildren();
    for (const [key, [name, weight]] of Object.entries(config.groups)) {
      const matches = rows.filter(t => t.group === key);
      if (!matches.length) continue;
      const section = document.createElement('section');
      const heading = document.createElement('h3');
      heading.textContent = `${name} · ${weight}%`;
      section.append(heading);
      for (const t of matches) {
        const detail = document.createElement('details');
        const summary = document.createElement('summary');
        const id = document.createElement('code');
        const title = document.createElement('span');
        id.textContent = t.id;
        title.textContent = t.title;
        summary.append(id, title);
        if (t.level) {
          const tag = document.createElement('small');
          tag.className = t.level === '极限' ? 'frontier' : '';
          tag.textContent = t.level;
          summary.append(tag);
        }
        const prompt = document.createElement('p');
        prompt.textContent = t.prompt;
        detail.append(summary, prompt);
        if (['F41', 'F42', 'F43'].includes(t.id)) {
          const link = document.createElement('a');
          link.textContent = '打开参考样例';
          link.href = '/api/papers/challenge/sample/'+t.id;
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
          detail.append(link);
        }
        section.append(detail);
      }
      host.append(section);
    }
  }
  function reset() {
    group.value = level.value = search.value = '';
    render();
  }
  search.addEventListener('input', render);
  group.addEventListener('change', render);
  level.addEventListener('change', render);
  clear.onclick = () => { reset(); search.focus(); };

  function browse(frontier) {
    const general = byId('paper').value === 'challenge';
    const panel = byId(general ? 'challengePreview' : 'paperPreview');
    if (general && frontier) {
      search.value = group.value = '';
      level.value = '极限';
      render();
    }
    panel.open = true;
    panel.scrollIntoView({block:'start'});
    (general ? search : panel.querySelector('summary')).focus({preventScroll:true});
  }
  byId('browsePaper').disabled = false;
  byId('browsePaper').onclick = () => browse(false);
  byId('browseFrontier').onclick = () => browse(true);
  render();
}
