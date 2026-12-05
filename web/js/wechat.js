// 「微信」：微信通道（docs/WECHAT.md）。成员在私聊里找你时推到微信，你在微信里回她。
// 这里只看状态、暂停 / 恢复；key 和账号在服务器的 .env 和 roundtable.local.yaml 里填，网页上不填密钥。
import { esc } from './util.js';

const STATE = {
  off: ['warn', '没开。按 docs/WECHAT.md 设置好企业微信、在 roundtable.local.yaml 里打开 wechat.enabled，再重启。'],
  setup: ['warn', '开了但还没设完，见下面缺的几项。'],
  paused: ['warn', '暂停中：不推到微信，你在微信里发的话也先不收。'],
  error: ['warn', '出问题了，见下面的提示。'],
  ok: ['on', '正常：成员在私聊里找你时会推到微信，你在微信里回她就行。'],
};
const when = (iso) => String(iso || '').replace('T', ' ').slice(0, 16) || '还没有';

export class WeChatPanel {
  constructor(dlg, button, { api }) {
    this.dlg = dlg;
    this.api = api;
    this.info = null;
    this.msg = '';
    button.addEventListener('click', () => this.open());
    dlg.addEventListener('click', (e) => this.onClick(e));
  }

  async open() {
    this.msg = '';
    await this.load();
    if (!this.dlg.open) this.dlg.showModal();
  }

  async load() {
    try {
      this.info = await this.api.status();
    } catch (e) {
      this.msg = e.message;
    }
    this.render();
  }

  render() {
    const i = this.info || {};
    const [cls, text] = STATE[i.state] || STATE.off;
    const lack = [...(i.missing_env || [])];
    if (i.enabled && !i.agent_id_set) lack.push('wechat.agent_id');
    if (i.enabled && !i.to_user_set) lack.push('wechat.to_user');
    const warn = [];
    if (i.callback_warn) warn.push(`回调连续 ${esc(i.callback_failures)} 次验不过：企业微信后台的 Token / EncodingAESKey 可能换了，和服务器 .env 对一下，改完重启。`);
    if (i.last_error) warn.push(`最近一次发不出去：${esc(i.last_error)}`);
    const toggle = i.enabled
      ? `<button type="button" class="btn" data-pause="${i.paused ? '0' : '1'}">${i.paused ? '恢复' : '暂停'}</button>`
      : '';
    this.dlg.innerHTML = `
      <div class="vh"><b>微信：成员找你时推到微信</b><button type="button" class="btn" data-close>关闭</button></div>
      <div class="vb lan">
        <p class="lan-state ${cls}">${esc(text)}</p>
        ${toggle}
        ${lack.length ? `<h4>还缺</h4><ul class="lan-urls">${lack.map((n) => `<li><code>${esc(n)}</code></li>`).join('')}</ul><p class="lan-hint">key 填服务器的 <code>.env</code>，agent_id 和 to_user 写 <code>config/roundtable.local.yaml</code>，然后重启。</p>` : ''}
        ${warn.map((w) => `<p class="lan-state warn">${w}</p>`).join('')}
        <h4>最近</h4>
        <ul class="lan-urls wx-recent">
          <li><span class="lan-tag">推到微信</span>${esc(when(i.last_sent))}</li>
          <li><span class="lan-tag">收到你的话</span>${esc(when(i.last_received))}</li>
          <li><span class="lan-tag">最后找你的</span>${esc(i.last_member || '还没有')}</li>
        </ul>
        <p class="lan-hint">推送内容：${i.preview === 'name_only' ? '只推「谁发来一条新消息」，不露正文' : '推正文（名字开头）'}。消息会经过腾讯企业微信的服务器；聊天记录仍只存在你的圆桌里。</p>
        <p class="lan-msg" role="status">${esc(this.msg)}</p>
      </div>`;
  }

  async onClick(e) {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.hasAttribute('data-close')) return this.dlg.close();
    if (!t.dataset.pause) return;
    t.disabled = true;
    try {
      this.info = await this.api.pause(t.dataset.pause === '1');
      this.msg = this.info.paused ? '已暂停' : '已恢复';
    } catch (err) {
      this.msg = err.message;
    }
    this.render();
  }
}
