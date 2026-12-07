import { digits, svg } from './ui.mjs';

const paint = ['#237975', '#ad562e', '#536daa', '#667c3a', '#965a84', '#56656d'];
const dimensions = { width: 800, height: 285, left: 67, top: 23 };

function xy(width = dimensions.width, height = dimensions.height, label = '') {
  return svg('svg', { viewBox: [0, 0, width, height].join(' '), role: 'img', 'aria-label': label, class: 'figure' });
}

function text(root, x, y, caption, anchor = 'middle') {
  root.append(svg('text', { x, y, 'text-anchor': anchor, class: 'graph-label' }, caption));
}

function line(root, x1, y1, x2, y2, className, stroke) {
  const spec = { x1, y1, x2, y2, class: className };
  if (stroke) spec.stroke = stroke;
  const drawn = svg('line', spec);
  root.append(drawn);
  return drawn;
}

function axes(root, height, maxTime, topAmplitude) {
  const { width, left, top } = dimensions;
  const baseline = 0.5 * (height - top - 35) + top;
  const y = value => baseline - value / topAmplitude * (baseline - top);
  const x = value => left + value / maxTime * (width - left - 20);
  for (let tick = -2; tick <= 2; tick++) {
    const gain = topAmplitude * tick / 2;
    const level = y(gain);
    line(root, left, level, width - 20, level, tick ? 'guide' : 'axis');
    text(root, left - 10, level + 5, digits(gain, 2), 'end');
  }
  for (let tick = 0; tick <= 5; tick++) {
    const value = maxTime * tick / 5;
    const position = x(value);
    line(root, position, top, position, height - 32, tick ? 'guide' : 'axis');
    text(root, position, height - 11, digits(value, 2) + ' ms');
  }
  return { x, y };
}

export function impulsesPlot(row, unit) {
  const height = dimensions.height;
  const room = xy(dimensions.width, height, '柱状脉冲响应');
  const rate = row.rate;
  const source = row.taps.filter(tap => !unit || Math.abs(tap.gain) >= unit);
  const maxTime = Math.max(1, ...row.taps.map(tap => 1000 * tap.at / rate));
  const topAmplitude = Math.max(.2, ...row.taps.map(tap => Math.abs(tap.gain)));
  const { x, y } = axes(room, height, maxTime, topAmplitude);
  for (const impulse of source) {
    const time = 1000 * impulse.at / rate;
    const color = impulse.gain >= 0 ? paint[0] : paint[1];
    const marker = line(room, x(time), y(0), x(time), y(impulse.gain), 'signal-stem', color);
    marker.append(svg('title', {}, impulse.at + ' samples · gain ' + impulse.gain));
    room.append(svg('circle', { cx: x(time), cy: y(impulse.gain), r: 4, fill: color }));
  }
  return room;
}

export function waveform(meter, frequency) {
  const { width, height } = dimensions;
  const root = xy(width, height, '席位一段试听的波形包络');
  const rate = meter.rate;
  const offset = meter.from;
  const estimated = (meter.to - offset) * 1000 / rate;
  const {x, y} = axes(root, height, Math.max(estimated, .01), 1);
  if (!frequency) {
    for (const section of meter.probes.slice(1)) {
      const start = x((section.start - offset) * 1000 / rate);
      line(root, start, 23, start, height - 35, 'probe-divider');
      text(root, start + 4, 20, section.hz + ' Hz', 'start');
    }
  }
  for (const column of meter.columns) {
    const midpoint = (column.to + column.from) / 2;
    const time = (midpoint - offset) * 1000 / rate;
    line(root, x(time), y(column.min), x(time), y(column.max), 'wave-track', paint[0]);
  }
  return root;
}

function point(value) {
  return [value.real, value.imag];
}

export function vectorsPlot(data) {
  const width = 560, height = 390;
  const center = [width / 2, height / 2];
  const root = xy(width, height, '实际、参考和各输出叠加的复平面');
  const points = [[0,0], point(data.actual), point(data.reference),
    ...data.ordered.flatMap(row => [row.from, row.to])];
  const max = Math.max(.05, ...points.flat().map(Math.abs), data.tolerance);
  const radius = Math.max(max, data.reference.magnitude + data.tolerance) * 1.15;
  const scale = 155 / radius;
  const x = value => center[0] + value * scale;
  const y = value => center[1] - value * scale;
  for (let tick = -3; tick <= 3; tick++) {
    const value = tick * radius / 3;
    line(root, x(value), center[1] - 159, x(value), center[1] + 159, tick ? 'guide' : 'axis');
    line(root, center[0] - 159, y(value), center[0] + 159, y(value), tick ? 'guide' : 'axis');
    if (!tick) continue;
    text(root, x(value), center[1] + 179, digits(value, 2));
    text(root, center[0] + 173, y(value)+4, digits(value, 2), 'start');
  }
  root.append(svg('circle', { cx: x(data.reference.real), cy: y(data.reference.imag),
    r: data.tolerance * scale, class: 'tolerance' }));
  const leg = (row, index) => {
    const color = paint[index % paint.length];
    const stem = line(root, x(row.from[0]), y(row.from[1]), x(row.to[0]), y(row.to[1]), 'vector', color);
    stem.append(svg('title', {}, row.output + ': ' + digits(row.shape.magnitude, 5) + ' ∠ ' + digits(row.shape.angle_deg)));
    root.append(svg('circle', { cx: x(row.to[0]), cy: y(row.to[1]), r: 3.7, fill: color }));
  };
  data.ordered.forEach((row, index) => { if (row.visible) leg(row, index); });
  root.append(svg('circle', { cx: x(data.actual.real), cy: y(data.actual.imag), r: 5.6, class: 'actual' }),
    svg('circle', { cx: x(data.reference.real), cy: y(data.reference.imag), r: 5.4, class: 'target' }));
  text(root, width - 22, height - 16, '实部', 'end');
  text(root, center[0] + 10, 20, '虚部', 'start');
  return root;
}
