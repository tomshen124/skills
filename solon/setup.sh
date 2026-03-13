#!/bin/bash
# Solon Skill Setup Script
# Usage: ./setup.sh /path/to/your/openclaw/workspace

set -e

WORKSPACE="${1:-.}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "🔧 Setting up Solon in: $WORKSPACE"

# Create directory structure
mkdir -p "$WORKSPACE/memory/_state"
mkdir -p "$WORKSPACE/.learnings"
mkdir -p "$WORKSPACE/artifacts/tasks"
mkdir -p "$WORKSPACE/scripts"
mkdir -p "$WORKSPACE/docs"

# Copy templates
echo "📄 Copying templates..."
cp "$SCRIPT_DIR/templates/AGENTS.md" "$WORKSPACE/AGENTS.md"
cp "$SCRIPT_DIR/templates/TOOLS.md" "$WORKSPACE/TOOLS.md"
cp "$SCRIPT_DIR/templates/BOOTSTRAP.md" "$WORKSPACE/BOOTSTRAP.md"
cp "$SCRIPT_DIR/templates/MEMORY.md" "$WORKSPACE/MEMORY.md"

# Copy scripts
echo "📜 Copying scripts..."
cp "$SCRIPT_DIR/scripts/"*.py "$WORKSPACE/scripts/"

# Copy docs
echo "📚 Copying docs..."
cp "$SCRIPT_DIR/docs/"*.md "$WORKSPACE/docs/"

# Create example tasks.md if not exists
if [ ! -f "$WORKSPACE/memory/tasks.md" ]; then
    echo "📋 Creating example tasks.md..."
    cp "$SCRIPT_DIR/examples/tasks.md" "$WORKSPACE/memory/tasks.md"
fi

# Make scripts executable
chmod +x "$WORKSPACE/scripts/"*.py 2>/dev/null || true

# Placeholder customization guide
cat > "$WORKSPACE/SOLON_SETUP.md" << 'EOF'
# Solon Setup — Next Steps

## 1. Customize Templates

Edit these files in your workspace:

### AGENTS.md
- Replace `{{AGENT_NAME}}` with your agent name (e.g., `main`, `tg-main`)
- Replace `{{CHANNEL}}` with your channel (e.g., `Feishu`, `Telegram`)

### TOOLS.md
- Replace `{{WORKSPACE_PATH}}` with actual path
- Replace `{{SESSIONS_PATH}}` with your sessions directory
- Replace `{{NOTIFY_TARGET}}` with notification group/channel ID

### BOOTSTRAP.md
- Update `{{DATE}}` with current date

## 2. Configure Crons

Copy entries from `examples/openclaw-cron.json` into your OpenClaw cron config:
- Replace `{{AGENT_ID}}` with your agent ID
- Replace `{{SESSIONS_DIR}}` with your sessions directory

## 3. Verify

```bash
cd /path/to/workspace
python3 scripts/taskboard.py --help
python3 scripts/task_intake.py --help
```

## 4. Start OpenClaw

Restart OpenClaw to activate the crons.

---

See `README.md` for full documentation.
EOF

echo ""
echo "✅ Setup complete!"
echo ""
echo "Next steps:"
echo "  1. Edit AGENTS.md, TOOLS.md, BOOTSTRAP.md in $WORKSPACE"
echo "  2. Copy cron entries from examples/openclaw-cron.json"
echo "  3. Run: python3 scripts/taskboard.py --help"
echo ""
echo "See SOLON_SETUP.md for detailed instructions."
