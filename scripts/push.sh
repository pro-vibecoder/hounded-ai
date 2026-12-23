#!/bin/bash
set -e

REPO="${1:-pro-vibecoder/hounded-ai}"

if ! command -v gh &>/dev/null; then
  echo "[*] installing gh CLI..."
  sudo apt update -qq && sudo apt install -y gh
fi

if ! gh auth status &>/dev/null; then
  echo "[*] opening browser to authenticate with GitHub..."
  gh auth login
fi

if [ ! -d .git ]; then
  git init
fi

git add .
git commit -m "v1: hounded-ai — Colab brain + Kali body" || true

if gh repo view "$REPO" &>/dev/null; then
  echo "[+] repo exists — pushing"
  git remote remove origin 2>/dev/null || true
  git remote add origin "https://github.com/$REPO.git"
  git branch -M main
  git push -u origin main
else
  echo "[+] creating $REPO and pushing"
  gh repo create "$REPO" --public --source=. --push
fi

echo
echo "[+] done: https://github.com/$REPO"
