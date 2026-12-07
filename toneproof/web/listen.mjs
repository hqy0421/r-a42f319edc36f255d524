import { api, badge, banner, box, button, card, dbfs, digits, el, empty, fileLink, labelled,
  metric, probeChoices, seatChoices, select, table } from './ui.mjs';
import { waveform } from './graphics.mjs';
import { pairedListening } from './paired.mjs';

export function listening(root, context) {
  const channel = select(seatChoices(context.session));
  const mode = select([['actual','实际校音'],['reference','参考音']]);
  const hz = select(probeChoices(context.session, true));
  const density = select([[120,'快速 120 格'], [240,'标准 240 格'], [400,'细看 400 格']], 240);
  const player = el('audio', null, { controls: '', preload: 'metadata', 'aria-label': '当前席位试听播放器' });
  const playback = el('div');
  const stats = el('div');
  const graph = el('div');
  const meters = el('div');
  const stage = el('div');
  const message = el('p', null, { role: 'status' });
  const base = context.base + '/revisions/' + context.revision;
  const path = context.path + '/revisions/' + context.revision;
  const jump = button('定位当前探针开头', async () => {
    if (!data || !hz.value) return;
    const located = data.probes.find(row => row.hz === Number(hz.value));
    if (!located) return;
    try {
      player.currentTime = located.start / data.rate;
      banner(message, '已定位到 ' + located.hz + ' Hz 开头。');
    } catch { banner(message, '音频元数据仍在载入。', true); }
  });
  jump.disabled = true;
  root.replaceChildren(card('第 ' + context.revision + ' 稿 · 席位试听',
    box(labelled('试听席位', channel), labelled('实际或参考', mode), labelled('波形范围', hz), labelled('图形分辨率', density)),
    player, playback, message), card('数字试听电平', stats, graph, stage), card('逐段电平与 PCM 上限', meters));
  const paired = el('div');
  paired.append(button('打开同刻度对照', () => paired.replaceChildren(pairedListening(context, root))));
  root.append(paired);
  root.addEventListener('desk-close', () => player.pause(), { once: true });
  let activePath = '';
  let stamp = 0;
  let data = null;
  function clipRows(report) {
    const frequency = Number(hz.value);
    const raw = report.headroom.filter(row => row.signal === mode.value);
    const rows = report.probes.map(probe => {
      const expected = raw.find(row => row.hz === probe.hz);
      return [button(probe.hz + ' Hz', () => {
        player.currentTime = probe.start / report.rate;
        banner(message, '已定位到 ' + probe.hz + ' Hz 开头。');
      }), digits(1000 * probe.start / report.rate, 4), dbfs(probe.peak), dbfs(probe.rms), probe.ceiling,
      expected.clip_frames ? badge(expected.clip_frames, 'bad') : '0'];
    });
    meters.replaceChildren(table(['探针', '从文件起计 ms', '数字峰值', '有效值', 'PCM 满量程样本', '渲染前越界样本'], rows));
    stage.textContent = frequency ? '包络是从本段开头计时；试听下载仍保留整份片段。' : '竖向刻度为相同的数字满度。';
  }
  function show(report) {
    const frequency = Number(hz.value);
    data = report;
    const levels = report.stats;
    stats.replaceChildren(box(metric('段峰值', dbfs(levels.peak)), metric('段有效值', dbfs(levels.rms)),
      metric('段长度', digits((report.to - report.from) * 1000 / report.rate) + ' ms'),
      metric('段均值', digits(levels.dc, 6))));
    graph.replaceChildren(waveform(report, frequency));
    clipRows(report);
  }
  async function render() {
    const version = ++stamp;
    const seat = channel.value;
    const signal = mode.value;
    const pathname = path + '/seats/' + encodeURIComponent(seat) + '/' + signal + '.wav';
    if (activePath !== pathname) {
      player.pause();
      player.src = pathname;
      activePath = pathname;
    }
    playback.replaceChildren(box(jump, fileLink('下载当前 WAV', pathname, 'toneproof-' + seat + '-' + signal + '.wav')));
    const query = new URLSearchParams({ seat, mode: signal, bins: density.value });
    if (hz.value) query.set('hz', hz.value);
    jump.disabled = true;
    data = null;
    stats.replaceChildren();
    graph.replaceChildren(empty('正在读取波形…'));
    banner(message, '');
    try {
      const next = await api(base + '/meter?' + query);
      if (version === stamp && context.alive()) {
        show(next);
        jump.disabled = !hz.value;
      }
    } catch (error) { if (version === stamp && context.alive()) banner(message, error.message, true); }
  }
  for (const target of [channel, mode, hz, density]) target.addEventListener('change', render);
  return render();
}
