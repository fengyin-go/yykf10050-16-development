"""pytest 全局隔离：测试使用独立的工作库，不污染运行期 runtime/workbench.sqlite3。

在任何 app 模块导入前设置 WORKBENCH_DB（conftest 先于测试模块收集执行）。
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TEST_DB = Path(tempfile.gettempdir()) / "s11_contract_review_pytest.sqlite3"
os.environ.setdefault("WORKBENCH_DB", str(_TEST_DB))
