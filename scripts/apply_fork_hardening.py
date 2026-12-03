#!/usr/bin/env python3
"""同步上游代码后重新施加本 fork 的本地屏蔽。

默认端点改成自托管服务器，自动更新检查默认关闭，并且拒绝回退到官方信令
服务器。脚本是幂等的：已经屏蔽过的文件不会被改动。任何一条规则在上游代码
里找不到落点都会显式报错（不静默跳过），因为上游改动往往正是这些屏蔽被
冲掉的原因，需要人工确认后再继续。

用法：
    python3 scripts/apply_fork_hardening.py           # 应用并生成 patch 快照
    python3 scripts/apply_fork_hardening.py --check   # 只检查，不改文件
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 自托管信令服务器。改这里即可换成本机实际使用的端点。
SELF_HOSTED_HOST = "222.71.216.122"
SELF_HOSTED_PORT = 9099
# 上游官方端点，本 fork 一律拒绝。
UPSTREAM_HOST = "api.crossdesk.cn"

DESKTOP_CONFIG_H = "apps/desktop/src/config_center/config_center.h"
DESKTOP_CONFIG_CPP = "apps/desktop/src/config_center/config_center.cpp"
DESKTOP_RUNTIME = "apps/desktop/src/gui/runtime/runtime_state.h"
DESKTOP_GUI = "apps/desktop/src/gui/application/gui_application.cpp"
DESKTOP_CHECKER = "apps/desktop/src/version_checker/update_checker.cpp"
CLI_SESSION = "libs/controller/include/controller_session.h"
ANDROID_MAIN = "apps/android/app/src/main/java/cn/crossdesk/mobile/MainActivity.java"
IOS_MODEL = "apps/ios/CrossDeskMobile/RemoteSessionModel.swift"
HARMONY_CONTROLLER = "apps/harmony/entry/src/main/ets/mobile/MobileController.ets"
HARMONY_PAGE = "apps/harmony/entry/src/main/ets/pages/Mobile.ets"

REPLACE_RULES = [
    {
        "file": DESKTOP_CONFIG_H,
        "find": 'std::string signal_server_host_default_ = "api.crossdesk.cn";',
        "replace": f'std::string signal_server_host_default_ = "{SELF_HOSTED_HOST}";',
        "why": "桌面端默认信令地址改为自托管",
    },
    {
        "file": DESKTOP_CONFIG_H,
        "find": "bool enable_self_hosted_ = false;",
        "replace": "bool enable_self_hosted_ = true;",
        "why": "桌面端默认使用自托管身份",
    },
    {
        "file": DESKTOP_RUNTIME,
        "find": 'char signal_server_ip_[256] = "api.crossdesk.cn";',
        "replace": f'char signal_server_ip_[256] = "{SELF_HOSTED_HOST}";',
        "why": "设置界面默认信令地址",
    },
    {
        "file": CLI_SESSION,
        "find": 'std::string host = "api.crossdesk.cn", log_directory;',
        "replace": f'std::string host = "{SELF_HOSTED_HOST}", log_directory;',
        "why": "CLI/MCP 默认信令地址",
    },
    {
        "file": ANDROID_MAIN,
        "find": 'host=preferences.getString("host","api.crossdesk.cn")',
        "replace": f'host=preferences.getString("host","{SELF_HOSTED_HOST}")',
        "why": "Android 默认信令地址",
    },
    {
        "file": ANDROID_MAIN,
        "find": 'boolean custom=!host.equals("api.crossdesk.cn")||port!=9099;',
        "replace": f'boolean custom=!host.equals("{SELF_HOSTED_HOST}")||port!=9099;',
        "why": "Android 判断是否自定义服务器",
    },
    {
        "file": ANDROID_MAIN,
        "find": 'if(!checked){host="api.crossdesk.cn";port=9099;',
        "replace": f'if(!checked){{host="{SELF_HOSTED_HOST}";port=9099;',
        "why": "Android 关闭自定义时回到自托管端点",
    },
    {
        "file": IOS_MODEL,
        "find": 'static let official = Self(host: "api.crossdesk.cn", signalPort: 9099)',
        "replace": f'static let official = Self(host: "{SELF_HOSTED_HOST}", signalPort: {SELF_HOSTED_PORT})',
        "why": "iOS 默认信令地址",
    },
    {
        "file": HARMONY_CONTROLLER,
        "find": "server: string = 'api.crossdesk.cn';",
        "replace": f"server: string = '{SELF_HOSTED_HOST}';",
        "why": "Harmony 默认信令地址",
    },
    {
        "file": HARMONY_CONTROLLER,
        "find": "this.store.text('server', 'api.crossdesk.cn')",
        "replace": f"this.store.text('server', '{SELF_HOSTED_HOST}')",
        "why": "Harmony 读取默认信令地址",
    },
    {
        "file": HARMONY_PAGE,
        "find": "this.state.server !== 'api.crossdesk.cn' || this.state.port !== '9099'",
        "replace": f"this.state.server !== '{SELF_HOSTED_HOST}' || this.state.port !== '{SELF_HOSTED_PORT}'",
        "why": "Harmony 判断是否自定义服务器",
    },
    {
        "file": HARMONY_PAGE,
        "find": "this.editingServer = 'api.crossdesk.cn';",
        "replace": f"this.editingServer = '{SELF_HOSTED_HOST}';",
        "why": "Harmony 关闭自定义服务器时回到自托管端点",
    },
]

REQUIRE_RULES = [
    {
        "file": DESKTOP_CONFIG_CPP,
        "find": 'constexpr const char* kBlockedUpstreamSignalHost = "api.crossdesk.cn";',
        "why": "官方服务器硬屏蔽常量",
    },
    {
        "file": DESKTOP_CONFIG_CPP,
        "find": "signal_server_host_ == kBlockedUpstreamSignalHost",
        "why": "GetSignalServerHost 拒绝官方服务器",
    },
    {
        "file": DESKTOP_CONFIG_CPP,
        "find": 'ini_->GetBoolValue(section_, "check_updates", false)',
        "why": "更新检查默认关闭",
    },
    {
        "file": DESKTOP_GUI,
        "find": "SetAutomaticChecks(config_center_->IsCheckUpdates())",
        "why": "自动更新轮询跟随配置开关",
    },
    {
        "file": DESKTOP_CHECKER,
        "find": "if (automatic_ && now >= next_check_) {",
        "why": "关闭自动检查后只有手动检查生效",
    },
]


def read(rel: str) -> str | None:
    path = ROOT / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8")


def apply_replace(rule: dict, check_only: bool) -> str:
    content = read(rule["file"])
    if content is None:
        return f"缺失文件 {rule['file']}"
    if rule["replace"] in content and rule["find"] not in content:
        return "ok"
    if rule["find"] not in content:
        return f"上游代码里找不到落点（{rule['why']}），需要人工确认 {rule['file']}"
    if check_only:
        return f"待修复 {rule['why']}"
    (ROOT / rule["file"]).write_text(
        content.replace(rule["find"], rule["replace"]), encoding="utf-8"
    )
    return f"已修复 {rule['why']}"


def check_require(rule: dict) -> str:
    content = read(rule["file"])
    if content is None:
        return f"缺失文件 {rule['file']}"
    if rule["find"] not in content:
        return f"屏蔽丢失（{rule['why']}），需要人工确认 {rule['file']}"
    return "ok"


def git_diff_stat() -> str:
    result = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--stat"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip()


def hardening_files() -> list[str]:
    files = {rule["file"] for rule in REPLACE_RULES}
    files.update(rule["file"] for rule in REQUIRE_RULES)
    return sorted(files)


def write_patch_snapshot() -> Path:
    result = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--", *hardening_files()],
        capture_output=True,
        text=True,
        check=True,
    )
    target = ROOT / "patches" / "fork-local-hardening.patch"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(result.stdout, encoding="utf-8")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只检查，不修改文件")
    args = parser.parse_args()

    failures: list[str] = []
    changes = 0
    for rule in REPLACE_RULES:
        outcome = apply_replace(rule, args.check)
        if outcome.startswith("已修复"):
            changes += 1
        elif outcome != "ok":
            failures.append(outcome)
    for rule in REQUIRE_RULES:
        outcome = check_require(rule)
        if outcome != "ok":
            failures.append(outcome)

    if failures:
        print("屏蔽未完全生效：", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1

    if args.check:
        print("屏蔽完整：官方服务器与自动更新均已关闭。")
        return 0

    if changes:
        print(f"已重新施加 {changes} 处屏蔽。")
        print(git_diff_stat())
        print(f"patch 快照：{write_patch_snapshot().relative_to(ROOT)}")
    else:
        print("屏蔽已经在位，无需改动。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
