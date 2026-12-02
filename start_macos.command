#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# Ensure Homebrew & local binaries are discoverable when double-clicked from Finder
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

pick_python() {
    for candidate in python3.12 python3.13 python3.11 python3; do
        if command -v "$candidate" >/dev/null 2>&1; then
            echo "$candidate"
            return 0
        fi
    done
    return 1
}

VENV_DIR="$SCRIPT_DIR/.venv"
VENV_PY="$VENV_DIR/bin/python"

if [ ! -x "$VENV_PY" ]; then
    SYS_PY="$(pick_python || true)"
    if [ -z "$SYS_PY" ]; then
        echo "[错误] 未找到可用的 Python 3，请先安装 Python 3.12+。"
        read -r -p "按回车键关闭窗口..."
        exit 1
    fi
    echo "正在初始化虚拟环境 ($SYS_PY)..."
    "$SYS_PY" -m venv "$VENV_DIR"
fi

if ! "$VENV_PY" -c "import PySide6" >/dev/null 2>&1; then
    echo "正在安装依赖 (PySide6)..."
    "$VENV_PY" -m pip install --upgrade pip
    "$VENV_PY" -m pip install -r "$SCRIPT_DIR/requirements.txt"
fi

set +e
"$VENV_PY" "$SCRIPT_DIR/main.py" "$@"
EXIT_CODE=$?
set -e

if [ "$EXIT_CODE" -ne 0 ]; then
    echo ""
    echo "[程序异常退出，退出码: $EXIT_CODE]"
    read -r -p "按回车键关闭窗口..."
fi
exit "$EXIT_CODE"
