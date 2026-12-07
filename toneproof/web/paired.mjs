import { api, banner, box, button, card, dbfs, digits, el, labelled, metric, probeChoices,
  seatChoices, select, svg, table } from './ui.mjs';

function bothWaves(body) {
  const width = 770;
  const rowHeight = 100;
  const height = 2 * rowHeight + 60;
  const range = Math.max(1, body.to - body.from);
  const x = frame => 95 + (frame - body.from) / range * (width - 120);
  const canvas = svg('svg', { viewBox: [0,0,width,height].join(' '), role: 'img', 'aria-label': '实际和参考同刻度波形', class: 'figure' });
  const refs = [['actual', '实际', '#3b8473'], ['reference','参考','#aa7441']];
  for (let pos = 0; pos < 2; pos++) {
    const [kind, name, ink] = refs[pos];
    const zero = (pos + .5) * rowHeight + 12;
    const y = strength => zero - strength * 41;
    canvas.append(svg('text', { x: 16, y: zero + 5, class: 'graph-label' }, name));
    for (const level of [-1,0,1]) {
      canvas.append(svg('line', { x1: x(body.from), x2: x(body.to), y1: y(level), y2: y(level), class: level ? 'guide' : 'axis' }));
      canvas.append(svg('text', { x: 63, y: y(level)+4, class: 'graph-label' }, level));
    }
    for (const item of body.layers[kind]) {
      const time = x((item.from + item.to) / 2);
      canvas.append(svg('line', { x1: time, x2: time, y1: y(item.min), y2: y(item.max), stroke: ink, 'stroke-width': 2 }));
    }
  }
  for (let tick = 0; tick <= 5; tick++) {
    const frame = body.from + tick / 5 * range;
    canvas.append(svg('text', { x: x(frame), y: height - 18, 'text-anchor': 'middle', class: 'graph-label' },
      digits((frame - body.from) * 1000 / body.rate, 1) + ' ms'));
  }
  return canvas;
}

export function pairedListening(context, root) {
  const location = context.path + '/revisions/' + context.revision + '/seats/';
  const service = context.base + '/revisions/' + context.revision + '/paired';
  const seat = select(seatChoices(context.session));
  const probe = select(probeChoices(context.session,true));
  const controls = el('div');
  const note = el('p', null, { role: 'status' });
  const data = el('div');
  const switcher = el('div');
  const buttonA = button('听实际', () => playSignal('actual'));
  const buttonR = button('听参考', () => playSignal('reference'));
  const pause = button('暂停对照', () => {
    tracks.forEach(track => track.pause());
    if (mode) banner(note, '已暂停在当前试音时刻。');
  });
  const timer = el('output');
  const audioA = el('audio', null, { preload: 'metadata' });
  const audioR = el('audio', null, { preload: 'metadata' });
  const tracks = new Map([['actual', audioA], ['reference', audioR]]);
  let change = 0;
  let mode;
  let bounded;
  let resumeAt = 0;
  const unmeasured = context.session.delay_budget?.filter(row => !row.in_measurement && row.existing > 0) ?? [];
  const scopeNote = unmeasured.length
    ? el('p', '实际音按整条链模拟：' + unmeasured.map(row => `${row.output} 补入 ${row.existing} 个既有样本`).join('；') +
        '。已含在测量响应中的旧延时不会重复补偿，参考音不受影响。')
    : el('p', '实际音与参考音使用同一 PCM 标尺；没有需要额外补入的未测量旧延时。');
  const section = card('实际与参考的同时刻对照', box(labelled('对照席位', seat), labelled('播放区间', probe)),
    scopeNote, controls, note, switcher, data, audioA, audioR);
  audioA.hidden = audioR.hidden = true;
  controls.append(box(buttonA, buttonR, pause, timer));
  function setDisabled(condition) {
    for (const item of [buttonA,buttonR,pause]) item.disabled = condition;
  }
  function timing() {
    const playing = mode && tracks.get(mode);
    if (!playing || !bounded) return;
    const sample = playing.currentTime;
    if (sample >= bounded.to / bounded.rate) {
      playing.pause();
      resumeAt = bounded.from / bounded.rate;
      timer.textContent = '已到当前探针结束';
      return;
    }
    resumeAt = sample;
    timer.textContent = digits((sample - bounded.from / bounded.rate) * 1000, 1) + ' ms';
  }
  tracks.forEach(track => track.addEventListener('timeupdate', timing));
  root.addEventListener('desk-close', () => tracks.forEach(track => track.pause()), { once: true });

  async function playSignal(want) {
    if (!bounded) return;
    const chosen = tracks.get(want);
    for (const track of tracks.values()) track.pause();
    const ticket = change;
    mode = want;
    const when = Math.max(resumeAt, bounded.from / bounded.rate);
    try {
      chosen.currentTime = when >= bounded.to / bounded.rate ? bounded.from / bounded.rate : when;
      await chosen.play();
      if (ticket !== change || mode !== want || !context.alive()) return;
      banner(note, (want === 'actual' ? '实际校音' : '参考音') + '从同一时间标记继续播放。');
    } catch (error) {
      if (ticket === change && mode === want && context.alive()) banner(note, '浏览器无法开始播放，请重试。', true);
    }
  }

  async function refresh() {
    const ticket = ++change;
    bounded = undefined;
    mode = undefined;
    timer.textContent = '';
    tracks.forEach((track, name) => {
      track.pause();
      const path = location + encodeURIComponent(seat.value) + '/' + name + '.wav';
      if (!track.src.endsWith(path)) track.src = path;
    });
    const query = new URLSearchParams({ seat: seat.value });
    if (probe.value) query.set('hz', probe.value);
    setDisabled(true);
    try {
      const report = await api(service + '?' + query);
      if (ticket !== change || !context.alive()) return;
      bounded = report;
      resumeAt = report.from / report.rate;
      setDisabled(false);
      const rows = report.probes.map(row => [row.hz, dbfs(row.actual.peak), dbfs(row.reference.peak),
        dbfs(row.actual.rms), dbfs(row.reference.rms), digits(row.correlation, 5)]);
      const phases = report.timing.filter(row => !probe.value || Number(probe.value) === row.hz).map(row => [
        row.hz, row.reference_delay, digits(row.actual_angle_at_reference), digits(row.target_angle_at_reference),
      ]);
      data.replaceChildren(bothWaves(report), table(['探针', '实际峰值', '参考峰值', '实际有效值', '参考有效值', '样本同向程度'], rows),
        el('h3', '相对参考到达时间的相位'),
        table(['探针', '参考到达样本', '实际相位 °', '参考相位 °'], phases));
      switcher.replaceChildren(box(metric('所选音段', digits((report.to - report.from) * 1000 / report.rate, 2) + ' ms')));
      banner(note, '切换试听时接着当前位置。纵轴使用同一个 PCM 标尺。');
    } catch (error) { if (ticket === change && context.alive()) banner(note, error.message, true); }
  }
  for (const selector of [seat, probe]) selector.addEventListener('change', refresh);
  refresh();
  return section;
}
