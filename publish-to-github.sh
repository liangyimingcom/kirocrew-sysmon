#!/usr/bin/env bash
# 维护者用：把本仓库发布到 GitHub 的一个新仓库。
#   bash publish-to-github.sh <GitHub 账号或组织> [仓库名] [--private]
# 需要已安装并登录 GitHub CLI（gh auth login）。
# 会把文档里的 __OWNER__ 换成真实账号，提交，建仓库并推送。
set -euo pipefail
OWNER=${1:?用法：bash publish-to-github.sh <GitHub 账号或组织> [仓库名] [--private]}
NAME=${2:-kirocrew-sysmon}
VIS=--public; for a in "$@"; do [ "$a" = "--private" ] && VIS=--private; done
cd "$(dirname "${BASH_SOURCE[0]}")"
command -v gh >/dev/null || { echo "先安装 GitHub CLI：https://cli.github.com/ ，再运行 gh auth login"; exit 1; }
gh auth status >/dev/null 2>&1 || { echo "先运行：gh auth login"; exit 1; }

grep -rl "__OWNER__" --include=*.md . | xargs -r sed -i "s#__OWNER__/kirocrew-sysmon#${OWNER}/${NAME}#g; s#__OWNER__#${OWNER}#g"
[ -d .git ] || git init -q -b main
git add -A
git -c user.name="${GIT_AUTHOR_NAME:-$(gh api user --jq .login)}" -c user.email="${GIT_AUTHOR_EMAIL:-$(gh api user --jq '.id|tostring')+$(gh api user --jq .login)@users.noreply.github.com}" \
  commit -q -m "kirocrew-sysmon: point docs at ${OWNER}/${NAME}" || true
gh repo create "${OWNER}/${NAME}" $VIS --source . --remote origin \
  --description "Kiro Crew 资源监控应用：每秒刷新的 CPU / 内存 / 磁盘 / 网络 / NVIDIA GPU 曲线，任务记录和告警" --push
gh repo edit "${OWNER}/${NAME}" --add-topic kiro-crew --add-topic monitoring --add-topic gpu --add-topic nvidia >/dev/null || true
echo "已发布：https://github.com/${OWNER}/${NAME}"
