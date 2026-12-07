#!/bin/sh
# SSH 图形口令助手（SSH_ASKPASS）：macOS / Linux 用。Windows 用 askpass_gui.cs 编译的 askpass.exe。
# 由 askpass_setup.py 安装到用户数据目录，或用绝对路径交给 keepalive_ssh.py --askpass-helper。
#
# ssh 在 SSH_ASKPASS_REQUIRE=force 时调用本程序，把提示文本作为第一个参数传入；用户在弹出的
# 窗口里输入密码 / 验证码，本程序把输入原样写到 stdout（一行）交给 ssh。
# 不写日志、不落盘、不含任何凭证。
#
# 图形工具（后端）：默认自动选——macOS 用 osascript（系统自带），Linux 依次试 zenity、kdialog、
# yad；也可用环境变量 ASKPASS_GUI_BACKEND=osascript|zenity|kdialog|yad 指定，指定的没装则报错。
# 用法: askpass_gui.sh "提示文本"
# 退出码: 0 = 已输出一行输入；1 = 用户取消或窗口没能显示；2 = 本机不具备弹窗条件（没装图形
#         工具、没有图形会话、后端名写错）。

set -u

title="SSH 认证"
prompt="${1:-Password:}"
backend="${ASKPASS_GUI_BACKEND:-auto}"

# 验证码类提示不遮码，其余（密码、私钥口令）遮码；与 askpass_gui.cs 的规则一致。
# 用通配符逐字母匹配做到不区分大小写，这样在调用图形工具之前不依赖任何外部命令。
case "$prompt" in
  *[Vv][Ee][Rr][Ii][Ff][Ii][Cc][Aa][Tt][Ii][Oo][Nn]* | *[Cc][Oo][Dd][Ee]*) secret=0 ;;
  *) secret=1 ;;
esac

fail() {
  printf 'askpass: %s\n' "$1" >&2
  exit "${2:-1}"
}

need() {
  command -v "$1" >/dev/null 2>&1 || fail "未找到 $1" 2
}

# Linux 的图形工具要有图形会话才弹得出来。
need_graphical_session() {
  if [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ]; then
    fail "没有图形会话（DISPLAY / WAYLAND_DISPLAY 未设），弹不出口令窗口" 2
  fi
}

# macOS：提示文本、是否遮码、标题都经 argv 传给 AppleScript，不需要转义；
# 用户点取消时 osascript 以非零退出且不输出任何内容。
use_osascript() {
  need osascript
  exec osascript \
    -e 'on run argv' \
    -e 'set {promptText, hidden, dialogTitle} to {item 1 of argv, (item 2 of argv) is "1", item 3 of argv}' \
    -e 'if hidden then' \
    -e 'display dialog promptText default answer "" with hidden answer with title dialogTitle' \
    -e 'else' \
    -e 'display dialog promptText default answer "" with title dialogTitle' \
    -e 'end if' \
    -e 'return text returned of result' \
    -e 'end run' \
    "$prompt" "$secret" "$title"
}

use_zenity() {
  need zenity
  if [ "$secret" = 1 ]; then
    exec zenity --password --title="$title" --text="$prompt"
  fi
  exec zenity --entry --title="$title" --text="$prompt"
}

use_kdialog() {
  need kdialog
  if [ "$secret" = 1 ]; then
    exec kdialog --title "$title" --password "$prompt"
  fi
  exec kdialog --title "$title" --inputbox "$title" "$prompt"
}

use_yad() {
  need yad
  if [ "$secret" = 1 ]; then
    exec yad --title="$title" --text="$prompt" --entry --hide-text
  fi
  exec yad --title="$title" --text="$prompt" --entry
}

case "$backend" in
  auto)
    if [ "$(uname -s 2>/dev/null)" = "Darwin" ]; then
      use_osascript
    fi
    need_graphical_session
    for candidate in zenity kdialog yad; do
      if command -v "$candidate" >/dev/null 2>&1; then
        "use_$candidate"
      fi
    done
    fail "未找到 zenity / kdialog / yad；装其中之一，或改用系统自带的 ssh-askpass（SKILL.md §3）" 2
    ;;
  osascript)
    use_osascript
    ;;
  zenity | kdialog | yad)
    need_graphical_session
    "use_$backend"
    ;;
  *)
    fail "ASKPASS_GUI_BACKEND 只能是 osascript / zenity / kdialog / yad 之一（不设则自动选择），当前：$backend" 2
    ;;
esac
