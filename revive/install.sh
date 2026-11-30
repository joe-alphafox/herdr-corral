#!/bin/sh
# Installs claude_revive.py as a launchd agent that starts at login and stays running.
#   revive/install.sh            install or update (copies the script, (re)loads the agent)
#   revive/install.sh --remove   stop it and remove it
set -e
here=$(cd "$(dirname "$0")" && pwd)
label=dev.herdr-corral.claude-revive
dest="$HOME/.local/share/herdr-corral"
plist="$HOME/Library/LaunchAgents/$label.plist"
log="$HOME/Library/Logs/claude-revive.log"
domain="gui/$(id -u)"

launchctl bootout "$domain/$label" 2>/dev/null || true
if [ "$1" = "--remove" ]; then
  rm -f "$plist" "$dest/claude_revive.py"
  echo "removed $label"
  exit 0
fi

mkdir -p "$dest" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cp "$here/claude_revive.py" "$dest/claude_revive.py"
cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>-u</string>
    <string>$dest/claude_revive.py</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>$log</string>
  <key>StandardErrorPath</key><string>$log</string>
</dict>
</plist>
EOF
launchctl bootstrap "$domain" "$plist"
echo "installed $label; log: $log"
