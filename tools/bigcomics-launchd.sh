#!/bin/sh
# 引数の台本を実行し、失敗したら Mac の通知を出す。終了コードは台本のものを返す。
# launchd から呼ばれる。登録は tools/bigcomics_launchd.py が行う。
set -u

echo "$(date '+%Y-%m-%d %H:%M:%S') start"
"$1"
status=$?
echo "$(date '+%Y-%m-%d %H:%M:%S') exit $status"

if [ "$status" -ne 0 ]; then
  title="bigcomics フィード更新に失敗"
  message="終了コード $status。ログ: ~/Library/Logs/bigcomics-rss.log"
  if command -v terminal-notifier >/dev/null 2>&1; then
    terminal-notifier -title "$title" -message "$message"
  else
    osascript -e "display notification \"$message\" with title \"$title\""
  fi
fi
exit "$status"
