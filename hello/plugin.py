"""入门样例插件（``hello``）：一条声明走完五个面，不联网、不要凭据。

读这个文件的顺序就是插件的全部机制：

  1. 声明住在同目录的 ``plugin.json``（id / name / 五个面 / 墙面格子 / 一个配置项）；
  2. 这里只有**代码钩子**：面里写的 ``handler`` 是函数名，宿主从本模块取；
  3. 文案不写字面量，写 ``@key``——值在 ``locales/<lang>.json``，宿主按当前语言解析；
  4. 失败一律 ``ToolError("人话", hint="怎么办")``，不要抛裸异常。

五个面各一个函数：

  * ``route_greet`` —— HTTP：``GET /api/hello?name=…``
  * ``cli_greet``   —— CLI：``ihub hello greet <名字>``（``--json`` 与 HTTP 同一份 body）
  * ``mcp_greet``   —— MCP 工具：``hello_greet``
  * ``fetch_cell``  —— 墙面格子：``presentation.tiles[0].fetch`` 指向它
  * ``panel/index.html`` —— 自带屏幕，宿主原样提供，不参与本仓库构建
  * ``config.greeting`` —— 一个配置项，落点是 ``settings.plugins.hello.greeting``

只允许 import 标准库、宿主已装的依赖（``fastapi`` / ``requests`` 等）和 ``ihub.plugin_api``。
"""

from __future__ import annotations

from ihub.plugin_api import ToolError, clip, ok, translator

#: 本插件自己的文案：键名沿用 ``locales/*.json`` 里的裸键（宿主会加 ``plugins.hello.`` 前缀）。
t = translator("hello")

#: 墙面格子取数的上限，和宿主自己的格子保持同一口径（summary 会被裁到 80 字符）。
SUMMARY_LIMIT = 80


def _greeting(name: str = "") -> dict:
    """三个面共用的一份业务：``name`` 为空就用默认称呼。"""
    clean = str(name or "").strip()
    if len(clean) > 40:  # 输入校验就写在这里，别把截断交给调用方
        raise ToolError(t("err.name_long"), hint=t("err.name_long_hint"))
    who = clean or t("default_name")
    return {"ok": True, "name": who, "summary": t("greeting", name=who)}


# ---------------------------------------------------------------- HTTP 面


def route_greet(name: str = "") -> dict:
    """``GET /api/hello?name=…``。声明里的 ``params`` 决定签名，宿主负责绑定与校验。

    返回值必须是 JSON 可序列化的 dict：``{"ok": true, …}``。失败抛 ``ToolError``——
    宿主会把它变成 HTTP 400 ``{ok: false, error, hint}``、CLI 退出码 1、MCP error 结果。
    """
    return _greeting(name)


# ---------------------------------------------------------------- CLI 面


def cli_greet(name: str = "", json_out: bool = False) -> int:
    """``ihub hello greet <名字>``。``--json`` 打印与 HTTP **同一份 body**，这就是「三面同构」。"""
    view = _greeting(name)
    if json_out:
        import json

        print(json.dumps(view, ensure_ascii=False, indent=2))
        return 0
    print(view["summary"])
    return 0


# ---------------------------------------------------------------- MCP 面


def mcp_greet(name: str = "") -> dict:
    """MCP 工具 ``hello_greet``：和 HTTP 面返回同一个信封。"""
    return _greeting(name)


# ---------------------------------------------------------------- 墙面格子


def fetch_cell(specs: list[dict]) -> dict:
    """一个格子一次取数：返回 ``{cell_id: 信封}``，**一格坏了只算那一格**。

    成功信封：``{"ok": True, "status": "ok", "summary": "…", "detail": [{"text": "…"}]}``
    失败信封：``{"ok": False, "error": {"message": "人话", "hint": "怎么办"}}``

    宿主会把失败翻成 ``source_error``，绝不假绿。这里用 ``ok()`` / ``err()`` 两个助手，
    是因为 summary 的截断、detail 的条数上限都由宿主定，插件不该复制一遍。
    """
    out: dict[str, dict] = {}
    for spec in specs:
        try:
            view = _greeting(str((spec.get("params") or {}).get("name") or ""))
        except ToolError as exc:
            out[spec["id"]] = err(exc.message, exc.hint or "")
            continue
        out[spec["id"]] = ok(clip(view["summary"], SUMMARY_LIMIT))
    return out


TOOL_META = {}  # 外置插件的 TOOL_META 只放代码钩子（ready / status / tiles）；声明字段住 plugin.json
