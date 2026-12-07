import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

async function until(predicate, description) {
  for (let attempt = 0; attempt < 100; attempt++) {
    if (await predicate()) return;
    await delay(70);
  }
  throw new Error('Timed out: ' + description);
}

async function connect(child) {
  let info = '';
  let failure;
  child.stderr.on('data', chunk => { info += chunk; });
  child.once('error', error => { failure = error; });
  await until(() => {
    if (failure) throw failure;
    return info.includes('DevTools listening on ws://127.0.0.1:');
  }, 'local browser started');
  const port = /DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)/.exec(info)[1];
  const tabs = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
  const socket = new WebSocket(tabs.find(item => item.type === 'page').webSocketDebuggerUrl);
  await once(socket, 'open');
  let sequence = 0;
  const pending = new Map();
  socket.addEventListener('message', event => {
    const result = JSON.parse(event.data);
    if (pending.has(result.id)) pending.get(result.id)(result);
  });
  async function send(method, params = {}) {
    const id = ++sequence;
    let timer;
    const reply = await new Promise((resolve, reject) => {
      timer = setTimeout(() => reject(new Error('Browser request timed out: ' + method)), 8_000);
      pending.set(id, resolve);
      socket.send(JSON.stringify({ id, method, params }));
    }).finally(() => {
      clearTimeout(timer);
      pending.delete(id);
    });
    if (reply.error) throw new Error(reply.error.message);
    return reply.result;
  }
  return {
    close: () => socket.close(), send,
    async evaluate(action) {
      const outcome = await send('Runtime.evaluate', {
        expression: '(' + action.toString() + ')()', returnByValue: true, awaitPromise: true,
      });
      if (outcome.exceptionDetails) throw new Error(outcome.exceptionDetails.exception?.description ?? outcome.exceptionDetails.text);
      return outcome.result.value;
    },
  };
}

const directory = await mkdtemp(join(tmpdir(), 'toneproof-browser-'));
const command = process.platform === 'win32' ? 'py' : 'python';
const args = process.platform === 'win32' ? ['-3.12'] : [];
const server = spawn(command, [...args, '-B', '-u', '-m', 'toneproof.service', '--port', '0',
  '--database', join(directory, 'session.sqlite')], { stdio: ['ignore', 'pipe', 'pipe'] });
let stdout = '', serverLog = '';
server.stdout.on('data', chunk => { stdout += chunk; });
server.stderr.on('data', chunk => { serverLog += chunk; });
const serverClosed = new Promise(resolve => server.once('close', resolve));
let browser, closed, page;
try {
  await until(() => stdout.includes('ToneProof listening on '), 'service opened');
  const origin = 'http://' + stdout.trim().split(' ').at(-1);
  browser = spawn(process.env.CHROMIUM_BIN ?? 'chromium', [
    '--headless', '--disable-gpu', '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1',
    '--autoplay-policy=no-user-gesture-required', '--window-size=1280,970',
    '--user-data-dir=' + join(directory, 'profile'), 'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] });
  closed = new Promise(resolve => browser.once('close', resolve));
  page = await connect(browser);
  const evaluate = page.evaluate;
  await page.send('Page.navigate', { url: origin });
  await until(() => evaluate(() => !!document.querySelector('#navigation button')), 'scripted UI ready');
  await evaluate(() => {
    window.press = caption => [...document.querySelectorAll('button')].find(row => row.textContent === caption).click();
    window.shows = text => document.body.innerText.includes(text);
    window.fill = (caption, value) => {
      const holder = [...document.querySelectorAll('label')].find(row => row.firstChild.nodeValue?.trim() === caption);
      const field = holder.querySelector('input,select,textarea');
      field.value = value;
      field.dispatchEvent(new Event('input', { bubbles: true }));
      field.dispatchEvent(new Event('change', { bubbles: true }));
    };
    press('打开合成场');
  });
  await until(() => evaluate(() => !!document.querySelector('svg[aria-label="柱状脉冲响应"]')), 'actual measured response plotted');
  await evaluate(() => { fill('修订稿', 1); press('达标报告'); });
  await until(() => evaluate(() => shows('仍有超限') && !!document.querySelector('svg[aria-label^="实际、参考"]')), 'failing draft and vector view');
  await evaluate(() => press('发布此修订'));
  await until(() => evaluate(() => shows('发布被拒绝')), 'release checks measured complex errors');
  await evaluate(() => { fill('修订稿', 2); press('席位试听'); });
  await until(() => evaluate(() => !!document.querySelector('svg[aria-label="席位一段试听的波形包络"]')), 'exact WAV preview');
  await evaluate(() => press('打开同刻度对照'));
  await until(() => evaluate(() => !!document.querySelector('svg[aria-label="实际和参考同刻度波形"]')), 'paired full amplitude');
  await evaluate(() => { press('听参考'); });
  await until(() => evaluate(() => shows('从同一时间标记继续播放')), 'real WAV plays');
  await evaluate(() => press('现场采集走位'));
  await until(() => evaluate(() => !!document.querySelector('.survey-figure')), 'seat and output route');
  await evaluate(() => press('下载席位点位签'));
  await until(() => evaluate(() => shows('席位点位签已生成')), 'printed seat cards');
  await evaluate(() => press('达标报告'));
  await until(() => evaluate(() => shows('全部达标')), 'passing revision');
  await evaluate(() => press('发布此修订'));
  await until(() => evaluate(() => shows('下载交付 ZIP')), 'released revision opens handover');
  await evaluate(() => { fill('记录人', '舞台值班'); fill('现场说明', '核对端子层级'); press('保存现场笔记'); });
  await until(() => evaluate(() => shows('核对端子层级') && shows('已写入这份修订')), 'revision observation persisted');
  await evaluate(() => press('离线表校对'));
  await evaluate(async () => {
    const response = await fetch('/desk/sessions/blackbox/revisions/2/release.zip');
    const blob = await response.blob();
    const files = new DataTransfer();
    files.items.add(new File([blob], 'release.zip', { type: 'application/zip' }));
    const field = document.querySelector('#workspace input[type=file]');
    field.files = files.files;
    field.dispatchEvent(new Event('change'));
  });
  await until(() => evaluate(() => shows('包内哈希一致')), 'real archive uploaded and checked in browser');
  await evaluate(() => press('生成电气试听'));
  await until(() => evaluate(() => shows('按表上的实际物理输出顺序生成') && !!document.querySelector('#workspace audio[src]')), 'offline rendering');
  console.log('ToneProof Edge PASS: impulses, failing and passing revisions, playable WAV, fieldwork, notes and archive verification');
} catch (error) {
  if (page) console.error(await page.evaluate(() => document.body.innerText));
  if (serverLog) console.error(serverLog.split('\n').slice(-8).join('\n'));
  throw error;
} finally {
  page?.close();
  if (browser) { browser.kill(); await closed; }
  server.kill();
  await serverClosed;
  await rm(directory, { recursive: true, force: true, maxRetries: 6, retryDelay: 250 });
}
