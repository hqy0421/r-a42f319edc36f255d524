import { api, badge, banner, box, button, el, empty, ready, setChoices } from './ui.mjs';
import { measurements } from './measure.mjs';
import { calibration } from './calibrate.mjs';
import { reportDesk } from './reports.mjs';
import { listening } from './listen.mjs';
import { handover } from './handover.mjs';
import { portableDesk } from './offline.mjs';
import { survey } from './survey.mjs';

const byId = id => document.getElementById(id);
const sessionPick = byId('session');
const revisionPick = byId('revision');
const workspace = byId('workspace');
const warning = byId('alert');
const nav = byId('navigation');
const rooms = {
  measurement: ['采集检查', measurements],
  calibration: ['端子校音', calibration],
  reports: ['达标报告', reportDesk],
  listen: ['席位试听', listening],
  handover: ['交接与笔记', handover],
  survey: ['现场采集走位', survey],
  offline: ['离线表校对', portableDesk],
};
const buttons = new Map();
let shown = 'measurement';
let current = null;
let loading = 0;
let view = 0;
let imported = false;
let displayedRevision = null;

function tell(text, error = false) {
  banner(warning, text, error);
}

function roomAvailability(name) {
  return name === 'offline' || !!current && (!['reports', 'listen', 'handover'].includes(name) || displayedRevision != null);
}

function aside() {
  const context = current;
  const summary = byId('active-summary');
  const details = byId('details');
  const releases = byId('releases');
  if (!context) {
    details.replaceChildren();
    releases.replaceChildren(empty('导入采集后才能编辑校音。'));
    summary.textContent = '等待测量';
    return;
  }
  summary.textContent = context.session.id + ' · ' + context.session.rate + ' Hz';
  const names = [
    ['物理端子', context.session.outputs.length],
    ['有效席位', context.session.seats.length],
    ['测量频率', context.session.probes.length],
    ['已有修订', context.revisions.length],
    ['已发布的稿', context.revisions.filter(row => row.released).length],
  ];
  details.replaceChildren(...names.flatMap(([name, value]) => [el('dt', name), el('dd', value)]));
  const item = context.revisions.find(row => row.revision === displayedRevision);
  const tag = !item ? '无修订' : item.released ? '已发布' : '工作草稿';
  releases.replaceChildren(badge(tag, item?.released ? 'ok' : ''));
  releases.append(el('p', item ? '正在查看第 ' + item.revision + ' 稿。' : '在「端子校音」保存第一份工作稿。'));
}

async function render() {
  const ticket = ++view;
  aside();
  for (const [key, control] of buttons) {
    control.disabled = !roomAvailability(key);
    control.setAttribute('aria-current', shown === key ? 'page' : 'false');
  }
  workspace.firstElementChild?.dispatchEvent(new Event('desk-close'));
  if (!current && shown !== 'offline') {
    workspace.replaceChildren(empty('打开合成场，或导入包含席位响应的采集文件。'));
    return;
  }
  if (!roomAvailability(shown)) {
    workspace.replaceChildren(empty('这个页面需要一份已保存的修订。'));
    return;
  }
  const details = el('div');
  workspace.replaceChildren(details);
  ready(details);
  try {
    const context = { ...current, revision: displayedRevision,
      choose(room) { shown = room; render(); },
      onSaved(revision) { return refresh(current.session.id, revision, 'reports'); },
      async onReleased() { return refresh(current.session.id, displayedRevision, 'handover'); },
      tell, alive: () => ticket === view && details.isConnected,
    };
    await rooms[shown][1](details, context);
  } catch (error) {
    if (ticket === view) {
      details.replaceChildren(empty('未能打开当前页面。'));
      tell(error.message, true);
    }
  }
}

async function refresh(identity, chosen, room) {
  const start = ++loading;
  view++;
  sessionPick.disabled = true;
  revisionPick.disabled = true;
  if (room) shown = room;
  try {
    const list = (await api('/sessions')).sessions;
    if (start !== loading) return;
    const selected = list.includes(identity) ? identity : list[0];
    setChoices(sessionPick, list.map(item => [item, item]), selected);
    if (!selected) {
      current = null;
      displayedRevision = null;
      setChoices(revisionPick, []);
      await render();
      return;
    }
    const path = '/sessions/' + encodeURIComponent(selected);
    const base = '/desk' + path;
    const [session, found] = await Promise.all([api(path), api(path + '/revisions')]);
    if (start !== loading) return;
    const revisions = found.revisions;
    current = { session, revisions, path, base };
    displayedRevision = revisions.some(row => row.revision === chosen) ? chosen : revisions.at(-1)?.revision ?? null;
    setChoices(revisionPick, revisions.map(row => [row.revision, '第 ' + row.revision + ' 稿 · ' + (row.released ? '已发布' : '草稿')]),
      displayedRevision);
    if (!roomAvailability(shown)) shown = 'measurement';
    tell('');
    await render();
  } catch (error) {
    if (start === loading) tell(error.message, true);
  } finally {
    if (start === loading) {
      sessionPick.disabled = sessionPick.options.length <= 1;
      revisionPick.disabled = !current?.revisions.length;
    }
  }
}

for (const [key, [caption]] of Object.entries(rooms)) {
  const control = button(caption, () => {
    shown = key;
    tell('');
    render();
  });
  buttons.set(key, control);
  nav.append(control);
}
sessionPick.addEventListener('change', () => refresh(sessionPick.value, null, 'measurement'));
revisionPick.addEventListener('change', () => {
  displayedRevision = Number(revisionPick.value);
  tell('');
  render();
});

function setImportState(busy) {
  imported = busy;
  byId('import').disabled = busy;
  byId('load-sample').disabled = busy;
}

byId('import').addEventListener('change', async event => {
  const source = event.target.files[0];
  event.target.value = '';
  if (!source || imported) return;
  setImportState(true);
  try {
    if (source.size > 1048576) throw new Error('采集文件不能超过 1 MiB。');
    const measurement = JSON.parse(await source.text());
    const result = await api('/sessions', measurement);
    await refresh(result.id, null, 'measurement');
    tell('采集已验证并存档。');
  } catch (error) { tell(error.message, true); }
  finally { setImportState(false); }
});
byId('load-sample').addEventListener('click', async () => {
  if (imported) return;
  setImportState(true);
  try {
    const sample = await api('/desk/examples/load', {});
    await refresh(sample.id, null, 'measurement');
    tell(sample.existing ? '已有同编号测量，保留了原采集。' :
      '合成测量已打开，切换修订可核对正负极性带来的试听差异。');
  } catch (error) { tell(error.message, true); }
  finally { setImportState(false); }
});
refresh();
