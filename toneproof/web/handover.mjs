import { api, badge, banner, box, button, card, el, fileLink, input, labelled, metric,
  probeChoices, seatChoices, select, table } from './ui.mjs';

const classes = ['监听','布线','复核','交付'];

export async function handover(root, context) {
  const path = context.base + '/revisions/' + context.revision;
  const upstream = context.path + '/revisions/' + context.revision;
  const [view, first] = await Promise.all([api(upstream), api(path + '/log')]);
  if (!context.alive()) return;
  const kind = select(classes.map(value => [value, value]));
  const seats = select([['', '不指定席位'], ...seatChoices(context.session)]);
  const probes = select(probeChoices(context.session, true));
  const writer = input('text', '', { required: '', maxlength: 45, autocomplete: 'off' });
  const body = input('text', '', { required: '', maxlength: 180, placeholder: '例如右侧端子需复核接线' });
  const submit = el('button', '保存现场笔记', { type: 'submit', class: 'primary' });
  const log = el('form');
  const filter = select([['all','全部状态'], ['open','待复核'], ['done','已复核']]);
  const source = select([['','全部类别'], ...classes.map(value => [value, value])]);
  const reviewer = input('text', '', { maxlength: 45, placeholder: '填写名字后点击已核对' });
  const line = el('p', null, { role: 'status' });
  const entries = el('div');
  const statistics = el('div');
  const exports = el('div');
  let state = first;
  let busy = false;

  function refreshed() {
    statistics.replaceChildren(box(metric('笔记总数', state.counts.total), metric('待复核', state.counts.open),
      ...classes.filter(category => state.counts.categories[category]).map(category =>
        metric(category, state.counts.categories[category]))));
    const choose = state.rows.filter(row => (!source.value || row.kind === source.value) &&
      (filter.value === 'all' || (filter.value === 'done') === !!row.closed));
    const listed = choose.map(row => {
      const status = row.closed ? badge(row.closed.by + ' 已核对', 'ok') : button('标为已核对', async () => {
        if (busy || row.closed) return;
        const person = reviewer.value.trim();
        if (!person) { banner(line, '填写复核人姓名。', true); reviewer.focus(); return; }
        await task(path + '/close', { id: row.id, by: person }, '笔记已标为复核完成。');
      });
      return [row.created.replace('T',' ').replace('+00:00', ' UTC'), row.kind, row.seat, row.hz,
        row.author, row.text, status];
    });
    entries.replaceChildren(table(['记录时间', '类别', '席位', '探针 Hz', '记录者', '说明', '状态'], listed));
  }

  async function task(endpoint, payload, success) {
    if (busy) return false;
    busy = true;
    submit.disabled = true;
    let stored = false;
    try {
      await api(endpoint, payload);
      stored = true;
      const answer = await api(path + '/log');
      if (context.alive()) {
        state = answer;
        refreshed();
        banner(line, success);
      }
      return true;
    } catch (error) {
      if (context.alive()) banner(line, stored ? '已写入，列表刷新失败。重新打开交接页可回读。' : error.message, true);
      return stored;
    } finally {
      busy = false;
      submit.disabled = false;
    }
  }

  log.append(box(labelled('记录人', writer), labelled('类别', kind), labelled('关联席位', seats),
    labelled('关联探针', probes)), box(labelled('现场说明', body), submit));
  log.addEventListener('submit', async event => {
    event.preventDefault();
    const applied = await task(path + '/log', {
      author: writer.value, seat: seats.value || null, hz: probes.value ? Number(probes.value) : null,
      kind: kind.value, text: body.value,
    }, '现场笔记已写入这份修订。');
    if (applied) body.value = '';
  });
  filter.addEventListener('change', refreshed);
  source.addEventListener('change', refreshed);
  const html = fileLink('下载可打印交接单', path + '/handover.html', 'toneproof-handover.html');
  const csv = fileLink('下载席位对照 CSV', path + '/seats.csv', 'toneproof-seats.csv');
  exports.append(box(html, csv));
  if (view.released) exports.append(box(fileLink('下载正式校音表', upstream + '/table', 'toneproof-table.json'),
    fileLink('下载交付 ZIP', path + '/release.zip', 'toneproof-release.zip')));
  else exports.append(el('p', '通过全部席位核对并发布后，可从这里下载正式表和交付包。'));
  root.replaceChildren(card('第 ' + context.revision + ' 稿现场交接', exports), card('监听笔记',
    statistics, log, line, box(labelled('列表状态', filter), labelled('列表类别', source), labelled('复核人', reviewer)), entries));
  refreshed();
}
