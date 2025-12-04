#!/bin/bash

# SnapMirror Bulk Creation Safe Wrapper
# This script runs a DRY-RUN validation first, shows the results,
# then prompts for confirmation before running the actual live execution.

PYTHON_BIN="python3"       # Change to a specific path if needed
SCRIPT="snapmirror_bulk.py"
LOG_FILE="snapmirror_results.csv"

# Step 1: Ensure script exists
if [[ ! -f "$SCRIPT" ]]; then
    echo "❌ ERROR: $SCRIPT not found in current directory."
    exit 1
fi

# Step 2: Run DRY-RUN mode
echo "🔍 Running DRY-RUN validation..."
# Temporarily force DRY_RUN=True in the script without editing permanently
sed -i.bak 's/^\(DRY_RUN\s*=\s*\)False/\1True/' "$SCRIPT"

$PYTHON_BIN "$SCRIPT"

echo ""
echo "📄 DRY-RUN complete. Results logged in '$LOG_FILE'"
echo ""

# Step 3: Show DRY-RUN results
if [[ -f "$LOG_FILE" ]]; then
    echo "===== LAST 10 LINES OF DRY-RUN LOG ====="
    tail -n 10 "$LOG_FILE"
    echo "========================================"
else
    echo "⚠️ Warning: No log file found, something may have gone wrong."
fi

# Step 4: Ask user for confirmation
echo ""
read -p "✅ Proceed with LIVE execution? (type YES to confirm): " CONFIRM

if [[ "$CONFIRM" != "YES" ]]; then
    echo "❌ Aborting live run. No changes made to ONTAP."
    # Restore script
    mv "$SCRIPT.bak" "$SCRIPT"
    exit 0
fi

# Step 5: Run LIVE mode
echo "🚀 Running LIVE execution..."
# Change DRY_RUN=False
sed -i 's/^\(DRY_RUN\s*=\s*\)True/\1False/' "$SCRIPT"

$PYTHON_BIN "$SCRIPT"

# Step 6: Restore original DRY_RUN state (default to True)
sed -i 's/^\(DRY_RUN\s*=\s*\)False/\1True/' "$SCRIPT"

echo "✅ All done. Log file '$LOG_FILE' has been updated."