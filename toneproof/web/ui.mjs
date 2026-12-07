export function el(name, text, attrs = {}) {
  const element = document.createElement(name);
  if (text != null) element.textContent = text;
  for (const [key, value] of Object.entries(attrs)) if (value != null) element.setAttribute(key, value);
  return element;
}

export function svg(name, attrs = {}, caption) {
  const element = document.createElementNS('http://www.w3.org/2000/svg', name);
  if (caption != null) element.textContent = caption;
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  return element;
}

export function setChoices(element, rows, current) {
  element.replaceChildren(...rows.map(([value, label]) => el('option', label, { value })));
  if (rows.some(row => String(row[0]) === String(current))) element.value = current;
  return element;
}

export function select(rows, current) {
  return setChoices(el('select'), rows, current);
}

export function input(type, value, attrs = {}) {
  const field = el('input', null, { ...attrs, type });
  if (value != null) field.value = value;
  return field;
}

export function labelled(caption, control) {
  const holder = el('label', caption);
  holder.append(control);
  return holder;
}

export function button(caption, invoke, kind = '') {
  const control = el('button', caption, { type: 'button', class: kind });
  control.addEventListener('click', invoke);
  return control;
}

export function box(...items) {
  const area = el('div', null, { class: 'controls' });
  area.append(...items);
  return area;
}

export function card(caption, ...contents) {
  const section = el('section', null, { class: 'card' });
  if (caption) section.append(el('h2', caption));
  section.append(...contents);
  return section;
}

export function badge(label, marker = '') {
  return el('span', label, { class: 'tag ' + marker });
}

export function metric(label, value) {
  const item = el('div', null, { class: 'metric' });
  item.append(el('span', label), el('strong', value));
  return item;
}

export function banner(target, message, error = false) {
  target.textContent = message;
  target.classList.toggle('error', error);
}

export function empty(caption) {
  return el('p', caption, { class: 'empty' });
}

export function table(headers, rows, noRows = '没有记录。') {
  if (!rows.length) return empty(noRows);
  const viewport = el('div', null, { class: 'table-scroll' });
  const result = el('table');
  const head = el('thead');
  const headRow = el('tr');
  headRow.append(...headers.map(label => el('th', label, { scope: 'col' })));
  head.append(headRow);
  const body = el('tbody');
  for (const row of rows) {
    const line = el('tr');
    for (const value of row) {
      const cell = el('td');
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value ?? '—';
      line.append(cell);
    }
    body.append(line);
  }
  result.append(head, body);
  viewport.append(result);
  return viewport;
}

export async function api(path, payload, type = 'json') {
  const response = await fetch(path, payload === undefined ? {} : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    const error = new Error(result.error || ('服务器返回 ' + response.status));
    error.status = response.status;
    error.result = result;
    throw error;
  }
  return response[type]();
}

export function fileLink(label, path, filename) {
  return el('a', label, { class: 'file', href: path, download: filename });
}

export function ready(root, text = '正在读取当前测量…') {
  root.replaceChildren(el('p', text, { class: 'empty', role: 'status' }));
}

export function digits(value, places = 3) {
  return value == null ? '—' : Number(value.toFixed(places)).toString();
}

export function dbfs(value) {
  return value > 0 ? digits(20 * Math.log10(value), 1) + ' dBFS' : '静音';
}

export function seatChoices(session) {
  return session.seats.map(row => [row.id, row.id]);
}

export function probeChoices(session, includeAll = false) {
  return [...(includeAll ? [['', '全部探针']] : []), ...session.probes.map(row => [row.hz, row.hz + ' Hz'])];
}

export function leaf(context, identity) {
  return context.path + '/revisions/' + identity;
}
