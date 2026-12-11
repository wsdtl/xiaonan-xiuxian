"""辅助路由的身份管理页：列表、搜索、绑定/改绑/解绑；不显示消息流和头像。

正文装进平台框架（api.shell.render_page），脚本与样式是同源静态文件。
"""

from __future__ import annotations

from api import PageContribution, PageSpec

_BODY = """<header class="xn-head">
  <p class="xn-eyebrow">后台 · 平台</p>
  <h1 class="xn-title">身份管理</h1>
  <p class="xn-lede">内部 ID 是主键；QQ 号做展示；昵称来自平台消息，不存游戏角色名。绑定只改这张表，不手改数据库。</p>
</header>
<section class="xn-bar">
  <span class="xn-tabs" role="tablist">
    <button class="xn-tab is-on" type="button" data-tab="accounts" aria-pressed="true">用户</button>
    <button class="xn-tab" type="button" data-tab="groups" aria-pressed="false">群</button>
    <button class="xn-tab" type="button" data-tab="conflicts" aria-pressed="false">异常</button>
  </span>
  <span class="xn-spacer"></span>
  <button class="xn-btn" id="refresh" type="button">刷新</button>
</section>
<p class="xn-status xn-note is-danger" id="error" role="alert"></p>
<section class="xn-panel" id="accounts" data-panel>
  <div class="xn-row id-search"><input class="xn-input" id="q" type="search" placeholder="搜索 internal_id / QQ / openid / 昵称"></div>
  <div class="xn-table-wrap"><table class="xn-table"><thead><tr><th>内部 ID</th><th>QQ 号</th><th>openid</th><th>QQ 昵称</th><th>操作</th></tr></thead><tbody></tbody></table></div>
</section>
<section class="xn-panel" id="groups" data-panel hidden>
  <div class="xn-table-wrap"><table class="xn-table"><thead><tr><th>群 ID</th><th>QQ 群号</th><th>group_openid</th><th>群名</th><th>操作</th></tr></thead><tbody></tbody></table></div>
</section>
<section class="xn-panel" id="conflicts" data-panel hidden>
  <div class="xn-table-wrap"><table class="xn-table"><thead><tr><th>时间</th><th>类型</th><th>openid</th><th>group_openid</th><th>现有 / 来源</th><th>说明</th></tr></thead><tbody></tbody></table></div>
</section>
<dialog class="xn-sheet" id="binding-dialog" aria-labelledby="binding-title">
  <form id="binding-form" class="xn-form">
    <h2 class="xn-sheet-title" id="binding-title">核对身份变更</h2>
    <p id="binding-current"></p>
    <label class="xn-field is-block" id="binding-field"><span class="xn-field-label" id="binding-label"></span><input class="xn-input" id="binding-value" inputmode="numeric" pattern="[0-9]+"></label>
    <p class="xn-note is-danger" id="binding-error" role="alert"></p>
    <div class="xn-row"><button class="xn-btn" type="button" id="binding-cancel">取消</button><button class="xn-btn is-primary" type="submit">确认变更</button></div>
  </form>
</dialog>"""


def identity_page() -> PageContribution:
    return PageContribution(
        PageSpec("identity", "身份管理", "/assist-router", access="owner", audience="主人",
                 menu_group="后台", plugin="assist-router", surface="admin", parent="admin"),
        _BODY, "wide", ("identity.css",), "identity.js", use_platform_assets=True,
        aliases=("/assist-router/",),
    )
