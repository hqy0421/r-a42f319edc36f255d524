import { api, badge, banner, box, button, card, digits, el, empty, fileLink, labelled, metric,
  probeChoices, seatChoices, select, table } from './ui.mjs';
import { vectorsPlot } from './graphics.mjs';

function strip(data, selected, choose) {
  return table(['席位 · 探针频率', ...data.report.seats[0].points.map(row => row.hz + ' Hz')],
    data.report.seats.map(seat => [seat.id, ...seat.points.map(row => {
      const margin = row.error - row.tolerance;
      const active = selected?.id === seat.id && selected.hz === row.hz;
      const element = button((row.pass ? '达标 ' : '超限 ') + digits(margin, 3), () => choose(seat.id, row.hz),
        [row.pass ? 'pass-cell' : 'fail-cell', active ? 'active-cell' : ''].join(' '));
      element.setAttribute('aria-pressed', String(active));
      element.setAttribute('aria-label', seat.id + ' ' + row.hz + ' Hz ' + element.textContent);
      return element;
    })]));
}

function copyCaption(point, selected) {
  function len(pair) { return digits(Math.hypot(...pair), 5); }
  return box(metric('席位 / 探针', selected.id + ' · ' + selected.hz + ' Hz'), metric('实际幅值', len(point.actual)),
    metric('参考幅值', len(point.reference)), metric('复数距离 / 容限', digits(point.error, 5) + ' / ' + digits(point.tolerance, 5)));
}

export async function reportDesk(root, context) {
  const path = context.base + '/revisions/' + context.revision;
  const publicPath = context.path + '/revisions/' + context.revision;
  const model = await api(path + '/report');
  if (!context.alive()) return;
  const message = el('p', null, { role: 'status' });
  const seat = select(seatChoices(context.session));
  const hz = select(probeChoices(context.session));
  const filter = select([['all','所有判定'], ['fail','只看超限']]);
  const targets = el('div');
  const full = el('div');
  const polar = el('div');
  const itemDetails = el('div');
  const count = model.summary.outliers.length;
  const release = button(model.released ? '已发布' : '发布此修订', async () => {
    release.disabled = true;
    try {
      await api(publicPath + '/release', {});
      if (context.alive()) await context.onReleased();
    } catch (error) {
      const rejected = error.result?.report;
      if (context.alive()) banner(message, rejected ? '仍有席位探针超限，发布被拒绝。' : error.message, true);
    } finally { if (context.alive()) release.disabled = model.released; }
  }, 'primary');
  release.disabled = model.released;
  const showListen = button('打开当前修订的试听', () => context.choose('listen'));
  const files = fileLink('下载达标对照 CSV', path + '/seats.csv', 'toneproof-seats.csv');
  const summary = box(metric('整体判定', model.report.pass ? '全部达标' : '仍有超限'),
    metric('核对点数', model.summary.count), metric('超限点数', count));
  const info = box(labelled('席位', seat), labelled('探针', hz), labelled('点表筛选', filter));
  const rows = model.channels.map(row => {
    const budget = row.delay_budget;
    const ledger = budget ? budget.existing + ' / ' + budget.total_limit : '—';
    const scope = budget ? (budget.in_measurement ? '已含测量' : '整链补入') : '未登记';
    return [row.output, row.polarity, row.delay, digits(row.delay_ms, 4), ledger,
            budget ? row.total_delay : '—', scope, row.enabled.join('、') || '静音', row.off.join('、') || '无'];
  });
  root.replaceChildren(card('第 ' + context.revision + ' 稿核对', summary,
    box(release, showListen, files), message), card('席位达标矩阵', targets, info, full),
    card('相干叠加复平面', itemDetails, polar), card('逐路实际配置（正式表只下发新增样本）',
      table(['端子', '极性', '新增样本', '延时 ms', '既有 / 上限', '总延时', '旧延时口径', '开通 Hz', '静音 Hz'], rows)));
  if (count) {
    seat.value = model.summary.outliers[0].seat;
    hz.value = model.summary.outliers[0].hz;
  }
  let loading = 0;
  function showTable() {
    const object = model.report.seats.find(row => row.id === seat.value);
    const rows = object.points.filter(row => filter.value !== 'fail' || !row.pass).map(row => [
      button(row.hz + ' Hz', () => { hz.value = row.hz; display(); }), digits(row.error, 6), digits(row.tolerance, 6),
      badge(row.pass ? '达标' : '超限', row.pass ? 'ok' : 'bad'),
    ]);
    full.replaceChildren(table(['探针', '绝对误差', '容限', '判定'], rows, '这个席位没有超限的探针。'));
  }
  async function display() {
    const ticket = ++loading;
    const selected = { id: seat.value, hz: Number(hz.value) };
    targets.replaceChildren(strip(model, selected, (id, value) => {
      seat.value = id;
      hz.value = value;
      display();
    }));
    showTable();
    const source = model.report.seats.find(item => item.id === selected.id).points.find(row => row.hz === selected.hz);
    itemDetails.replaceChildren(copyCaption(source, selected));
    polar.replaceChildren(empty('读取矢量…'));
    try {
      const query = new URLSearchParams({ seat: selected.id, hz: selected.hz });
      const data = await api(path + '/vector?' + query);
      if (ticket !== loading || !context.alive()) return;
      const lines = data.ordered.map(row => [row.output, digits(row.shape.magnitude, 5), digits(row.shape.angle_deg, 2),
        digits(row.shape.real, 5), digits(row.shape.imag, 5)]);
      const measured = data.actual.angle_deg;
      const expected = data.reference.angle_deg;
      const angles = box(
        metric('实际总相角', measured == null ? '静音' : digits(measured, 2) + '°'),
        metric('参考相角', expected == null ? '静音' : digits(expected, 2) + '°'),
      );
      const verdict = badge(data.pass ? '叠加结果在容限内' : '叠加结果超出容限', data.pass ? 'ok' : 'bad');
      polar.replaceChildren(box(verdict), angles, vectorsPlot(data), el('p', '末端为实际叠加值，参考点周围的圆表示容限。'),
        table(['贡献端子', '幅值', '相角 °', '实部', '虚部'], lines));
    } catch (error) { if (ticket === loading && context.alive()) banner(message, error.message, true); }
  }
  seat.addEventListener('change', display);
  hz.addEventListener('change', display);
  filter.addEventListener('change', showTable);
  await display();
}
