#!/usr/bin/env bash
# 把样式、结构、两个脚本拼成单文件离线网页
set -e
cd "$(dirname "$0")"
OUT="../密码本.html"
{
  echo '<!doctype html>'
  echo '<html lang="zh-CN">'
  echo '<head>'
  echo '<meta charset="utf-8">'
  echo '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
  echo '<meta name="color-scheme" content="dark">'
  echo '<title>密码本 · 本地加密</title>'
  echo '<style>'
  cat style.css
  echo '</style>'
  echo '</head>'
  echo '<body>'
  cat body.html
  echo '<script>'
  cat argon2.min.js
  echo '</script>'
  echo '<script>'
  cat app.js
  echo '</script>'
  echo '</body>'
  echo '</html>'
} > "$OUT"
echo "built: $(cd .. && pwd)/密码本.html  $(wc -c < "$OUT") bytes"
