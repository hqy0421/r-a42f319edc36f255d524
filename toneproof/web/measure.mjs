import { api, badge, banner, box, button, card, digits, el, empty, fileLink, input, labelled, metric,
  seatChoices, select, table } from './ui.mjs';
import { impulsesPlot } from './graphics.mjs';

function probeGrid(data) {
  const rows = data.probes.map(row => [row.hz, row.cycles, row.frames, digits(row.ms, 4), digits(row.level, 5)]);
  return table(['频率 Hz', '整周期', '可播放样本', '时长 ms', '电平'], rows);
}

function coverage(data, selected, selectCell) {
  const rows = data.seats.map(seat => [seat, ...data.outputs.map(output => {
    const cell = data.matrix.find(row => row.seat === seat && row.output === output);
    const caption = cell.nonzero ? cell.nonzero + ' 个非零脉冲' : '无非零脉冲';
    const active = selected?.seat === seat && selected.output === output;
    const item = button(caption, () => selectCell(seat, output), active ? 'active-cell' : '');
    item.setAttribute('aria-label', [seat, output, caption].join(' '));
    item.setAttribute('aria-pressed', String(active));
    return item;
  })]);
  return table(['席位 · 端子', ...data.outputs], rows);
}

export async function measurements(root, context) {
  const [data, spread] = await Promise.all([
    api(context.base + '/overview'), api(context.base + '/spread'),
  ]);
  if (!context.alive()) return;
  const { session } = context;
  const seat = select(seatChoices(session), data.seats[0]);
  const output = select(data.outputs.map(id => [id, id]), data.outputs[0]);
  const cutoff = input('number', 0, { min: 0, max: 4, step: '.01' });
  const picture = el('div');
  const stats = el('div');
  const detail = el('div');
  const matrix = el('div');
  const message = el('p', null, { role: 'status' });
  const bar = box(metric('采集频率', data.rate + ' Hz'), metric('试听片段总时长', digits(data.length_ms, 1) + ' ms'),
    metric('席位与端子', data.counts.cells), metric('脉冲总数', data.counts.taps));
  const exportPage = fileLink('下载可打印采集验收单', context.base + '/intake.html', 'toneproof-intake.html');
  const inputFile = fileLink('下载原采集 JSON', context.path, session.id + '.json');
  const top = card('采集记录 · ' + data.session, bar, box(exportPage, inputFile,
    fileLink('下载探针时间表', context.base + '/sequence.json', 'toneproof-probe-order.json')));
  const outputGrid = el('div');
  function showSpread() {
    const chosen = spread.outputs.find(item => item.output === output.value);
    const rows = chosen.probes.map(row => [
      row.hz, row.min_seat, digits(row.min, 5), row.max_seat, digits(row.max, 5), digits(row.max - row.min, 5),
    ]);
    outputGrid.replaceChildren(el('p', '端子 ' + chosen.output + ' 在实测席位间的幅值范围。'),
      table(['探针', '最小席', '最小幅值', '最大席', '最大幅值', '幅值差'], rows));
  }
  root.replaceChildren(top, card('探针序列', probeGrid(data)), card('席位与端子响应', matrix),
    card('单条响应诊断', box(labelled('席位', seat), labelled('输出端子', output), labelled('显示脉冲绝对值下限', cutoff)),
      message, stats, picture, detail), card('单端子的实测分布', outputGrid));
  let row;
  let token = 0;
  function layout() {
    if (!row) return;
    const threshold = cutoff.valueAsNumber;
    if (!Number.isFinite(threshold) || threshold < 0 || threshold > 4) {
      return banner(message, '显示下限应在 0 到 4 之间。', true);
    }
    picture.replaceChildren(impulsesPlot(row, threshold));
    const p = row.metrics;
    stats.replaceChildren(box(metric('能量平方和', digits(p.energy, 5)), metric('响应跨度', digits(p.span_ms, 4) + (p.span_ms == null ? '' : ' ms')),
      metric('正 / 负脉冲', p.positive + ' / ' + p.negative), metric('能量质心样本', digits(p.centroid_samples, 2)),
      metric('带符号峰值', digits(p.peak, 4))));
    const queries = new URLSearchParams({ seat: row.seat, output: row.output });
    const name = row.seat + '-' + row.output;
    const files = box(fileLink('下载脉冲点 CSV', context.base + '/taps.csv?' + queries, name + '-impulse.csv'),
      fileLink('下载响应复数 CSV', context.base + '/transfer.csv?' + queries, name + '-complex.csv'));
    detail.replaceChildren(files,
      el('h3', '该端子在指定席位的复数响应'),
      table(['频率 Hz', '幅值', '相角 °', '实部', '虚部'], row.transfer.map(tap => [
        tap.hz, digits(tap.magnitude, 5), digits(tap.angle), digits(tap.real, 5), digits(tap.imag, 5),
      ])),
      el('h3', '全部已采集的脉冲'),
      table(['到达样本', '时间 ms', '增益', '是否画在图上'], row.taps.map(tap => [
        tap.at, digits(1000 * tap.at / row.rate, 5), digits(tap.gain, 6),
        Math.abs(tap.gain) >= threshold ? badge('可见', 'ok') : badge('低于显示下限'),
      ])));
  }
  function showMatrix() {
    matrix.replaceChildren(coverage(data, { seat: seat.value, output: output.value }, (sid, oid) => {
      seat.value = sid;
      output.value = oid;
      load();
    }));
  }
  async function load() {
    const ticket = ++token;
    showMatrix();
    showSpread();
    const query = new URLSearchParams({ seat: seat.value, output: output.value });
    stats.replaceChildren();
    picture.replaceChildren();
    detail.replaceChildren();
    row = null;
    banner(message, '读入选定响应…');
    try {
      const next = await api(context.base + '/impulse?' + query);
      if (ticket !== token || !context.alive()) return;
      row = next;
      banner(message, next.seat + ' · ' + next.output + ' · 原始采集响应');
      layout();
    } catch (error) { if (ticket === token && context.alive()) banner(message, error.message, true); }
  }
  seat.addEventListener('change', load);
  output.addEventListener('change', load);
  cutoff.addEventListener('input', layout);
  await load();
}
