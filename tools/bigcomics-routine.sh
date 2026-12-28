#!/usr/bin/env sh
# bigcomics を手元の回線で生成し、配信リポ (hanwarai/bigcomics-rss) の main に push する。
# Mac の launchd が tools/bigcomics-launchd.sh 経由で呼ぶ。
#
# bigcomics.jp は Actions とクラウドの IP を 403 で弾く (2026-12-13 確認) ため、家庭回線の Mac で回す。
# 作業コピーはブランチや未コミットの変更を抱えていることがあり、push HEAD:main で
# 別ブランチを main に送りかねないので使わない。キャッシュ下の専用 clone を毎回 origin/main に合わせる。
set -eu

cache="${BIGCOMICS_ROUTINE_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/bigcomics-routine}"
rss_url="${RSS_REPO_URL:-https://github.com/hanwarai/rss}"
pages_url="${PAGES_REPO_URL:-https://github.com/hanwarai/bigcomics-rss}"

sync_clone() {
  if [ ! -d "$2/.git" ]; then
    git clone -q "$1" "$2"
  fi
  git -C "$2" fetch -q origin main
  git -C "$2" checkout -q -B main origin/main
  git -C "$2" reset -q --hard origin/main
}

mkdir -p "$cache"
sync_clone "$rss_url" "$cache/rss"
sync_clone "$pages_url" "$cache/bigcomics-rss"
uv --directory "$cache/rss" run --locked python -m tools.publish_bigcomics "$cache/bigcomics-rss"
