import { api, badge, banner, box, button, card, digits, el, input, labelled, metric,
  select, table } from './ui.mjs';

function normalized(table) {
  return table.channels.map(row => [row.output, row.polarity, row.delay, digits(row.delay * 1000 / table.rate, 4),
    row.bands.map(pair => pair.join('–')).join('、') || '全静音']);
}

async function checkFile(file) {
  if (file.name.toLowerCase().endsWith('.zip')) {
    if (file.size > 2400000) throw new Error('交付包不能超过 2.4 MB。');
    const response = await fetch('/desk/offline/package', {
      method: 'POST', headers: { 'Content-Type': 'application/zip' }, body: file,
    });
    const value = await response.json();
    if (!response.ok) throw new Error(value.error || '无法校对交付包。');
    return value;
  }
  if (file.size > 1_048_576) throw new Error('离线表不能超过 1 MiB。');
  return api('/desk/offline/table', JSON.parse(await file.text()));
}

function unique(values) {
  return [...new Set(values)].sort((a,b) => a - b);
}

function roundUp(rate, hz) {
  let a = rate, b = hz;
  while (b) [a,b] = [b, a % b];
  return hz / a;
}

function sampleTable(work) {
  const rows = work.rows.map(probe => [probe.hz, probe.cycles, probe.from, probe.to, probe.enabled.join('、') || '无']);
  return table(['探针 Hz', '周期', '开始样本', '结束样本（不含）', '启用端子'], rows);
}

function inlineProbes(data) {
  const parts = data.trim().split(/[;,，；\n]/).filter(value => value.trim());
  if (!parts.length) throw new Error('至少添加一个试音探针。');
  return parts.map((line, index) => {
    const values = line.trim().split(/[ /\t]+/).map(Number);
    if (values.length !== 3 || values.some(value => !Number.isFinite(value))) {
      throw new Error('第 ' + (index + 1) + ' 项需按频率、周期、电平填写。');
    }
    const [hz, cycles, level] = values;
    return { hz, cycles, level };
  });
}

function guessed(table) {
  const limits = table.channels.flatMap(row => row.bands.flatMap(([lo, hi]) => [
    lo, Math.floor((hi + lo) / 2), hi,
  ]));
  const possible = unique(limits.concat([250, 500, 1000])).filter(hz => hz < table.rate / 2 && roundUp(table.rate,hz) <= 300);
  return possible.slice(0, 3).map(hz => hz + ' ' + Math.min(300, Math.max(1, Math.floor(32 / roundUp(table.rate,hz))) * roundUp(table.rate,hz)) +
    ' 0.15').join('\n');
}

export function portableDesk(root, context) {
  const source = input('file', null, { accept: 'application/json,application/zip,.json,.zip' });
  const message = el('p', null, { role: 'status' });
  const inspection = el('div');
  const controls = el('div');
  const audio = el('audio', null, { controls: '', preload: 'metadata', 'aria-label': '离线电气试听' });
  let stamp = 0;
  let audioUrl;
  const workshop = card('设备表与交付包校对', labelled('打开离线表或交付包', source), message, inspection);
  root.replaceChildren(workshop, controls);
  function releaseAudio() {
    audio.pause();
    audio.removeAttribute('src');
    if (audioUrl) {
      URL.revokeObjectURL(audioUrl);
      audioUrl = null;
    }
  }
  root.addEventListener('desk-close', releaseAudio, { once: true });
  function inspect(next) {
    const desired = next.table;
    const overview = box(metric('来源', desired.session + ' / 第 ' + desired.revision + ' 稿'),
      metric('采样率', desired.rate + ' Hz'), metric('已校对文件', next.attachments.length));
    const details = [overview, table(['端子', '极性', '新增样本', '新增 ms', '启用频率 Hz'], normalized(desired))];
    if (next.attachments.length) {
      details.push(badge('包内哈希一致', 'ok'), el('p', '原发放核对 ' + next.report.seats + ' 席、' +
        next.report.probe_checks + ' 个探针点，带 ' + next.notes + ' 条交接笔记。'),
        table(['交付文件', '字节数', 'SHA-256'], next.attachments.map(row => [
          row.name, row.bytes, el('code', row.sha256),
        ])));
    } else details.push(el('p', '设备表格式可读。独立设备表没有席位达标报告或交接明细。'));
    inspection.replaceChildren(...details);
  }
  function playback(next) {
    const desired = next.table;
    const pick = select([['', '整个多声道表'], ...desired.outputs.map(name => [name, name])]);
    const probes = el('textarea', null, { rows: 4, maxlength: 1200, 'aria-label': '离线试音输入' });
    probes.value = guessed(desired);
    const results = el('div');
    const note = el('p', null, { role: 'status' });
    const save = el('a', '下载试听 WAV', { class: 'file', download: 'toneproof-electrical.wav', hidden: '' });
    const start = button('生成电气试听', async () => {
      const current = ++stamp;
      start.disabled = true;
      start.setAttribute('aria-busy', 'true');
      releaseAudio();
      save.hidden = true;
      try {
        const payload = { table: desired, probes: inlineProbes(probes.value) };
        const [work, audioData] = await Promise.all([
          api('/desk/offline/workbook', payload),
          api('/desk/offline/render', { ...payload, output: pick.value || null }, 'blob'),
        ]);
        if (current !== stamp || !context.alive()) return;
        audioUrl = URL.createObjectURL(audioData);
        audio.src = audioUrl;
        save.href = audioUrl;
        save.hidden = false;
        results.replaceChildren(box(metric('计算总长', digits(work.duration * 1000, 2) + ' ms'),
          metric('当前输出', pick.value || desired.outputs.join('、'))), sampleTable(work), audio, box(save));
        banner(note, '试听按表上的实际物理输出顺序生成。');
      } catch (error) { if (current === stamp && context.alive()) banner(note, error.message, true); }
      finally { start.disabled = false; start.removeAttribute('aria-busy'); }
    }, 'primary');
    controls.replaceChildren(card('用离线表合成电气输出', labelled('试听端子', pick),
      el('p', '各行依次写频率 Hz、周期、电平，例如 250 8 0.15。'), probes, box(start), note, results));
  }
  source.addEventListener('change', async () => {
    const selected = source.files[0];
    source.value = '';
    if (!selected) return;
    const current = ++stamp;
    source.disabled = true;
    releaseAudio();
    try {
      const next = await checkFile(selected);
      if (!context.alive() || current !== stamp) return;
      inspect(next);
      playback(next);
      banner(message, '已读取 ' + selected.name + '。');
    } catch (error) {
      if (context.alive() && current === stamp) banner(message, error.message, true);
    } finally { source.disabled = false; }
  });
}
