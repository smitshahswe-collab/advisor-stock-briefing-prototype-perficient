#!/usr/bin/env bash
# Run ~30 min before the session:  ./scripts/preflight.sh
cd "$(dirname "$0")/.." || exit 1

echo "== 1. Ollama backup"
pgrep -x ollama >/dev/null || (nohup ollama serve >/tmp/ollama.log 2>&1 &) ; sleep 2
pgrep -x ollama >/dev/null && echo "  running" || echo "  NOT running (optional)"

echo "== 2. Environment check"
.venv/bin/python scripts/check_env.py || { echo "!! Fix failures before the session"; exit 1; }

echo "== 3. GitHub"
gh auth switch --hostname github.com --user smitshahswe-collab >/dev/null 2>&1
GH_HOST=github.com gh api user --jq '"  logged in as " + .login' 2>/dev/null || echo "  !! not logged in: gh auth login --hostname github.com"
git remote get-url origin 2>/dev/null | sed 's/^/  remote: /'
[ -z "$(git ls-files .env)" ] && echo "  .env is NOT tracked (good)" || echo "  !! .env IS TRACKED - remove it"

echo "== 4. Apps that should be closed before screen share"
for app in Slack "Microsoft Outlook" Mail Messages "Google Chrome" Zoom; do
  pgrep -f "/$app.app/" >/dev/null 2>&1 && echo "  open: $app"
done
read -r -p "Quit Slack, Outlook, Mail and Messages now? [y/N] " a
if [[ "$a" =~ ^[Yy]$ ]]; then
  for app in Slack "Microsoft Outlook" Mail Messages; do osascript -e "quit app \"$app\"" 2>/dev/null; done
  echo "  quit requested"
fi

echo
echo "== Manual checklist"
echo "  [ ] Focus / Do Not Disturb ON (Control Center -> Focus)"
echo "  [ ] Close AI Studio tab, Salesforce tabs, internal tools, rubric notes"
echo "  [ ] Editor font size up, terminal cleared, only this project open"
echo "  [ ] Water, charger, mic check"
echo "Ready to go."
