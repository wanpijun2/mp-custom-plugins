"""无宿主容器时的轻量路由烟测，验证 V3 API 契约没有被重构破坏。"""

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN_FILE = ROOT / "plugins.v3" / "rankingsubscribe" / "__init__.py"


def main() -> None:
    source = PLUGIN_FILE.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(PLUGIN_FILE))
    methods = {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert isinstance(methods.get("api_state"), ast.AsyncFunctionDef), "api_state 必须保持异步"
    assert "response_model" in source, "动态 API 必须声明统一 response_model"
    assert "async_card_items" in source, "必须保留官方媒体库批量接口"
    assert "async_card_subscriptions" in source, "必须保留官方订阅批量接口"
    assert "asyncio.to_thread" in source, "同步降级必须移出事件循环"
    assert "copy.deepcopy(self._config)" in source, "定时任务必须使用深拷贝配置快照"
    print("plugin route smoke check passed")


if __name__ == "__main__":
    main()
