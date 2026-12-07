import { api, banner, box, button, card, digits, el, input, labelled, metric, select, svg, table } from './ui.mjs';

function graph(plan) {
  const width = 760;
  const height = 360;
  const bounds = [Math.max(1, plan.start[0], ...plan.path.map(row => row.x)),
    Math.max(1, plan.start[1], ...plan.path.map(row => row.y))];
  const scale = Math.min((width - 110) / bounds[0], (height - 82) / bounds[1]);
  const origin = [34, height - 39];
  const x = value => origin[0] + value * scale;
  const y = value => origin[1] - value * scale;
  const room = svg('svg', { viewBox: [0,0,width,height].join(' '), class: 'figure survey-figure',
    role: 'img', 'aria-label': '采集时的席位走位' });
  for (let tick = 0; tick <= 5; tick++) {
    const a = x(bounds[0] * tick / 5), b = y(bounds[1] * tick / 5);
    room.append(svg('line', { x1: a, x2: a, y1: origin[1], y2: y(bounds[1]), class: tick ? 'guide' : 'axis' }),
      svg('line', { x1: origin[0], x2: x(bounds[0]), y1: b, y2: b, class: tick ? 'guide' : 'axis' }),
      svg('text', { x: a, y: height - 15, class: 'graph-label' }, digits(bounds[0] * tick / 5, 1) + 'm'));
  }
  const stations = [{ seat: '入口', position: 0, x: plan.start[0], y: plan.start[1] }, ...plan.path];
  const pairs = stations.map(row => x(row.x) + ',' + y(row.y));
  room.append(svg('polyline', { points: pairs.join(' '), fill: 'none', stroke: '#566d59', 'stroke-width': 2.8 }));
  for (const mark of stations) {
    const label = mark.position ? mark.position + ' · ' + mark.seat : mark.seat;
    const node = svg('circle', { cx: x(mark.x), cy: y(mark.y), r: 7, fill: mark.position ? '#407970' : '#b77446' });
    node.append(svg('title', {}, label + ' ' + mark.x + ', ' + mark.y + ' m'));
    room.append(node, svg('text', { x: x(mark.x) + 10, y: y(mark.y) - 7, class: 'graph-label' }, label));
  }
  return room;
}

function rackRows(defaults) {
  const rows = defaults.map(row => {
    const rack = input('text', row.rack, { required: '', maxlength: 42, 'aria-label': row.id + ' 槽位' });
    const cable = input('text', row.cable, { required: '', maxlength: 42, 'aria-label': row.id + ' 标签' });
    const check = input('text', row.check, { maxlength: 95, 'aria-label': row.id + ' 核对项' });
    return {
      collect: () => ({ id: row.id, rack: rack.value, cable: cable.value, check: check.value }),
      cells: [row.id, rack, cable, check],
    };
  });
  return { nodes: table(['实测端子', '机架槽位', '线缆编号', '每路要核对'], rows.map(row => row.cells)),
    model: () => rows.map(row => row.collect()) };
}

function seatRows(defaults) {
  const rows = defaults.map(row => {
    const room = input('text', row.section, { required: '', maxlength: 36, 'aria-label': row.seat + ' 分区' });
    const x = input('number', row.x, { required: '', step: '.1', min: 0, max: 80, 'aria-label': row.seat + ' 横距' });
    const y = input('number', row.y, { required: '', step: '.1', min: 0, max: 100, 'aria-label': row.seat + ' 纵距' });
    const note = input('text', row.note, { maxlength: 85, 'aria-label': row.seat + ' 到场备注' });
    return {
      collect: () => ({ seat: row.seat, section: room.value, x: x.valueAsNumber, y: y.valueAsNumber, note: note.value }),
      cells: [row.seat, room, x, y, note],
    };
  });
  return { nodes: table(['席位', '分区', '横距 m', '纵距 m', '到场备注'], rows.map(row => row.cells)),
    model: () => rows.map(row => row.collect()) };
}

function pathOutput(plan) {
  const totals = plan.total;
  const stats = box(metric('进入的席位', totals.places), metric('实际采集次序', totals.recordings + ' 段'),
    metric('估计走位距离', digits(totals.meters) + ' m'), metric('现场布置及录制估时', digits(totals.protocol_ms / 1000) + ' s'));
  const plans = table(['序次', '席位', '分区', '本段 m', '到位后录制次数', '开始前累计 s', '注意事项'], plan.path.map(row => [
    row.position, row.seat, row.section, digits(row.leg_m), row.recordings, digits(row.before_ms / 1000, 2), row.note || '—',
  ]));
  const all = el('div');
  all.append(stats, graph(plan), plans);
  return all;
}

export async function survey(root, context) {
  const base = context.base + '/fieldwork';
  const defaults = await api(base);
  if (!context.alive()) return;
  const seats = seatRows(defaults.seats);
  const rack = rackRows(defaults.outputs);
  const title = input('text', defaults.caption, { maxlength: 72, required: '' });
  const startX = input('number', defaults.start[0], { min: 0, max: 80, required: '', step: '.1' });
  const startY = input('number', defaults.start[1], { min: 0, max: 100, required: '', step: '.1' });
  const seconds = input('number', defaults.seconds, { min: 5, max: 400, required: '', step: 1 });
  const strategy = select([['sections','完成当前分区优先'], ['nearest','当前距离最近优先']], defaults.strategy);
  const form = el('form');
  const output = el('div');
  const message = el('p', null, { role: 'status' });
  let data;
  let generation = 0;
  const calculate = el('button', '更新走位草图', { type: 'submit', class: 'primary' });
  function printButton(caption, path, fileName) {
    return button(caption, async () => {
      if (!data) return;
      const ticket = generation;
      paper.disabled = cards.disabled = true;
      try {
        const sheet = await api(path, data, 'blob');
        if (!context.alive() || ticket !== generation) return;
        const file = URL.createObjectURL(sheet);
        const link = el('a', null, { href: file, download: fileName });
        link.click();
        setTimeout(() => URL.revokeObjectURL(file), 1400);
        banner(message, caption.replace('下载', '') + '已生成。');
      } catch (error) { banner(message, error.message, true); }
      finally { paper.disabled = cards.disabled = !data; }
    });
  }
  const paper = printButton('下载现场走位单', base + '-print', 'toneproof-fieldwork.html');
  const cards = printButton('下载席位点位签', base + '-cards', 'toneproof-seat-cards.html');
  paper.disabled = cards.disabled = true;
  form.addEventListener('input', () => {
    generation++;
    data = undefined;
    paper.disabled = cards.disabled = true;
    banner(message, '草稿有变动，重新计算即可出页。');
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const ticket = ++generation;
    calculate.disabled = true;
    paper.disabled = cards.disabled = true;
    const draft = {
      caption: title.value, start: [startX.valueAsNumber, startY.valueAsNumber],
      strategy: strategy.value, seconds: seconds.valueAsNumber, seats: seats.model(), outputs: rack.model(),
    };
    try {
      const { plan } = await api(base, draft);
      if (!context.alive() || ticket !== generation) return;
      data = draft;
      output.replaceChildren(pathOutput(plan));
      banner(message, '走位按当前填写的物理席位和机架线路计算。');
    } catch (error) { if (ticket === generation) banner(message, error.message, true); }
    finally { calculate.disabled = false; paper.disabled = cards.disabled = !data; }
  });
  const options = box(labelled('工作单名称', title), labelled('入口横距 m', startX), labelled('入口纵距 m', startY),
    labelled('每席准备 s', seconds), labelled('走位顺序', strategy));
  form.append(options, el('h3', '摆麦席位'), seats.nodes, el('h3', '物理端子点检'), rack.nodes, box(calculate, paper, cards), message);
  root.replaceChildren(card('测量走位与机架交接', form), card('逐席安排', output));
  form.requestSubmit(calculate);
}
