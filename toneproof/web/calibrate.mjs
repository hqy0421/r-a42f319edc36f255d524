import { api, banner, box, button, card, digits, el, input, leaf,
  select, table } from './ui.mjs';

function compact(row) {
  return row.map(([from, to]) => from === to ? from : from + '–' + to).join(', ');
}

function parseBands(raw) {
  if (!raw.trim()) return [];
  return raw.split(/[,，;；]/).map(piece => {
    const values = /^\s*(\d{1,5})(?:\s*[-–~]\s*(\d{1,5}))?\s*$/.exec(piece);
    if (!values) throw new Error('每段填一个频率或上下限，例如 250–500, 1000。');
    return [Number(values[1]), Number(values[2] ?? values[1])];
  });
}

function budgetNote(budget) {
  if (!budget) return '未登记既有延时';
  const scope = budget.in_measurement ? '旧延时已含在测量响应中' : '旧延时未计入测量，整链试听会补入';
  return `既有 ${budget.existing} / 上限 ${budget.total_limit}（${scope}）`;
}

function channelRow(channel, session, changed) {
  const max = Math.floor((session.rate - 1) / 2);
  const budget = session.delay_budget?.find(row => row.output === channel.output) ?? null;
  const delay = input('number', channel.delay, { min: 0, max: Math.floor(session.rate / 4), step: 1,
    required: '', 'aria-label': channel.output + ' 新增样本' });
  const polarity = select([[1,'正接 +1'], [-1,'反接 −1']], channel.polarity);
  polarity.setAttribute('aria-label', channel.output + ' 极性');
  const band = input('text', compact(channel.bands), { maxlength: 220, placeholder: '空白表示静音',
    'aria-label': channel.output + ' 开通区间' });
  const milliseconds = el('output', '');
  const coverage = el('span', '');
  const ledger = el('span', budgetNote(budget));
  const total = el('output', '');
  function current() {
    const intervals = parseBands(band.value);
    if (!Number.isInteger(delay.valueAsNumber) || delay.valueAsNumber < 0 || delay.valueAsNumber > session.rate / 4) {
      throw new Error(channel.output + ' 新增延迟应为合法的整数样本。');
    }
    if (budget && delay.valueAsNumber + budget.existing > budget.total_limit) {
      throw new Error(channel.output + ' 新增 ' + delay.valueAsNumber + ' 加既有 ' + budget.existing +
        ' 超过总延时上限 ' + budget.total_limit + '（正好等于上限可以通过）。');
    }
    if (intervals.some(([a,b]) => a < 20 || b < a || b > max)) {
      throw new Error(channel.output + ' 的开通区间应在 20–' + max + ' Hz。');
    }
    const sorted = intervals.toSorted((a, b) => a[0] - b[0]);
    if (sorted.length > 12 || sorted.some((row, index) => index && sorted[index - 1][1] >= row[0])) {
      throw new Error(channel.output + ' 的区间不能重叠、共端点或多于 12 段。');
    }
    return { output: channel.output, delay: delay.valueAsNumber, polarity: Number(polarity.value), bands: sorted };
  }
  function preview() {
    const millisecondsValue = 1000 * delay.valueAsNumber / session.rate;
    milliseconds.textContent = Number.isFinite(millisecondsValue) ? digits(millisecondsValue, 4) : '—';
    if (budget) {
      const sum = (Number.isInteger(delay.valueAsNumber) ? delay.valueAsNumber : 0) + budget.existing;
      total.textContent = sum + ' / ' + budget.total_limit +
        (sum > budget.total_limit ? '（超上限）' : sum === budget.total_limit ? '（到上限）' : '');
    } else {
      total.textContent = '—';
    }
    try {
      const intervals = parseBands(band.value);
      const chosen = session.probes.filter(row => intervals.some(([lo,hi]) => lo <= row.hz && row.hz <= hi));
      coverage.textContent = chosen.map(row => row.hz).join('、') || '无';
    } catch { coverage.textContent = '区间格式待修正'; }
  }
  for (const control of [delay, polarity, band]) {
    control.addEventListener('input', () => { preview(); changed(); });
  }
  preview();
  return { current, cells: [channel.output, delay, milliseconds, ledger, total, polarity, band, coverage] };
}

export async function calibration(root, context) {
  const origin = context.revision ? await api(leaf(context, context.revision)) :
    { plan: await api(context.base + '/base-plan'), released: false };
  if (!context.alive()) return;
  const info = el('p', null, { role: 'status' });
  const stages = el('div');
  const editor = el('form');
  let rows = [];
  let dirty = false;
  const save = el('button', '保存为新修订', { type: 'submit', class: 'primary' });
  const reset = button('恢复选定稿的值', () => rebuild(origin.plan));
  const placeholder = button('按采集频率重置端子', async () => {
    try {
      if (dirty && !confirm('替换当前未保存的端子输入？')) return;
      const base = await api(context.base + '/base-plan');
      if (!context.alive()) return;
      rebuild(base);
      dirty = true;
      banner(info, '已在编辑器中写入默认端子值。');
    } catch (error) { banner(info, error.message, true); }
  });
  function rebuild(plan) {
    rows = plan.channels.map(row => channelRow(row, context.session, () => {
      dirty = true;
      banner(info, '端子值已改动，保存后可核对达标报告。');
    }));
    stages.replaceChildren(table(
      ['端子', '新增样本', '换算 ms', '既有延时登记', '总延时（含既有）', '极性', '开通区间 Hz', '实际涉及探针 Hz'],
      rows.map(row => row.cells)));
    dirty = false;
    banner(info, '');
  }
  editor.append(stages, box(save, reset, placeholder));
  const title = context.revision ? '以第 ' + context.revision + ' 稿编辑新版本' : '建立首份校音工作稿';
  root.replaceChildren(card(title,
    el('p', '填写每路电气输出的新增延时、极性和启用频带。频带含两个端点，空白视为该端子静音。新增延时与机架既有延时之和不得超过登记的总上限，正好等于上限允许保存；正式表仍只下发新增延时。'),
    editor, info));
  rebuild(origin.plan);
  editor.addEventListener('submit', async event => {
    event.preventDefault();
    save.disabled = true;
    reset.disabled = true;
    placeholder.disabled = true;
    try {
      const plan = { channels: rows.map(row => row.current()) };
      const created = await api(context.path + '/revisions', plan);
      if (context.alive()) await context.onSaved(created.revision);
    } catch (error) { if (context.alive()) banner(info, error.message, true); }
    finally { save.disabled = false; reset.disabled = false; placeholder.disabled = false; }
  });
}
