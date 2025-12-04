
---

## README.md
```markdown
# SnapMirror Bulk Creation Tool

## Overview
This tool automates the creation (and optional initialization) of multiple SnapMirror relationships
in ONTAP using the REST API.

✅ Features:
- Reads relationships from a CSV file
- Creates SnapMirror relationships in **parallel** for speed
- Retry logic for both creation and polling
- Fail-fast polling for unhealthy relationships
- **DRY-RUN mode** for safe validation — no changes to ONTAP
- Detailed **CSV log** of results for auditing
- **Wrapper script** (`wrapper.sh`) to enforce DRY-RUN before live execution

---

## Requirements
- Python 3.6+ (tested with Python 3.8+)
- Network access to ONTAP cluster management LIF/IP
- ONTAP 9.6+ REST API enabled
- Install Python dependencies:
```bash
pip install requests
```
- Bash shell (for wrapper script)

---

## Files in Package
- **snapmirror_bulk.py** – Main script
- **wrapper.sh** – Safe execution wrapper  
  Runs DRY-RUN first, shows results, requires confirmation before live run
- **snapmirror_list.csv** – Input file with relationship definitions
- **snapmirror_results.csv** – Log file, created/updated at runtime
- **README.md** – This instructions file

---

## CSV Input Format
```csv
src_svm,src_vol,dst_svm,dst_vol,policy_name,transfer_schedule,state,create_dest
svm_source1,vol1,svm_dest1,vol1_dr,Asynchronous,5min,snapmirrored,true
svm_source1,vol2,svm_dest1,vol2_dr,AutomatedFailOver,,in_sync,true
svm_source2,volA,svm_dest2,volA_dr,Asynchronous,Nightly,snapmirrored,false
```

**Column Details:**
- `src_svm` – Source SVM
- `src_vol` – Source Volume
- `dst_svm` – Destination SVM
- `dst_vol` – Destination Volume
- `policy_name` – SnapMirror policy
- `transfer_schedule` – Optional (blank to skip)
- `state` – `"snapmirrored"` (async) or `"in_sync"` (sync)
- `create_dest` – `"true"` / `"false"`

---

## **Recommended Usage — Wrapper Script**
The safest way to run this tool is using `wrapper.sh`.

1. Ensure your CSV is correctly populated in `snapmirror_list.csv`.
2. Make wrapper executable:
```bash
chmod +x wrapper.sh
```
3. Run:
```bash
./wrapper.sh
```

---

### Wrapper Script Workflow
1. **DRY-RUN First (Validation Mode):**
   - Forces `DRY_RUN=True` inside `snapmirror_bulk.py`.
   - Verifies ONTAP connection & CSV file.
   - Prints actions that **would** be taken.
   - Writes simulated results into `snapmirror_results.csv` with `DRY_RUN` status.

2. **Preview Results:**  
   - Last 10 lines of DRY-RUN log shown for quick review.

3. **Confirmation Prompt:**  
   - Script asks:
     ```
     ✅ Proceed with LIVE execution? (type YES to confirm):
     ```
   - Only if **exactly** `YES` is entered will it proceed.

4. **Live Execution:**  
   - Sets `DRY_RUN=False` and runs the full script.
   - After run, resets `DRY_RUN=True` to keep safe default.
   - Adds live execution results to the same log file.

---

## Live Execution Without Wrapper (Not Recommended)
You can still run directly:
```bash
python3 snapmirror_bulk.py
```
But you must **manually** set `DRY_RUN=False` in `snapmirror_bulk.py`.  
⚠️ Direct live runs bypass DRY-RUN safety confirmation.

---

## Log File — `snapmirror_results.csv`
Sample formats:

**DRY-RUN entry**:
```csv
2024-06-21 14:21:05,svm_source1,vol1,svm_dest1,vol1_dr,Asynchronous,5min,True,snapmirrored,,,DRY_RUN,
```

**Live Execution entry**:
```csv
2024-06-21 14:33:12,svm_source1,vol1,svm_dest1,vol1_dr,Asynchronous,5min,True,snapmirrored,snapmirrored,True,SUCCESS,
2024-06-21 14:33:45,svm_source2,volA,svm_dest2,volA_dr,Asynchronous,Nightly,False,snapmirrored,,,CREATED_NO_INIT,
```

---

## Status Codes in `result` Column
- `DRY_RUN` – Would create + initialize in a dry-run
- `DRY_RUN_NO_INIT` – Would create only (no init state requested)
- `SUCCESS` – Created + initialized successfully
- `CREATED_NO_INIT` – Created but not initialized
- `FAILED_CREATE` – Creation failed after retries
- `FAILED_POLL` – Failed to reach desired state before timeout / marked unhealthy

---

## Ops Best Practices
- **Always run via `wrapper.sh`** to guarantee DRY-RUN first.
- Verify CSV contents **before** running.
- Keep historic `snapmirror_results.csv` as audit log.
- Start with low `MAX_WORKERS` (5-10) and increase if needed.
- DRY-RUN CSV log from wrapper can be compared to live-run CSV log.

---

## Support
If errors occur:
1. Check ONTAP REST API connection:
```bash
curl -k -u admin:pass https://<cluster>/api/cluster
```
2. Verify API user has SnapMirror privileges.
3. Check `error` column in CSV log for details.
4. Retry after fixing configuration.
```

---

This README now **prioritizes using the wrapper script** as standard operating procedure for Ops.  
It ensures validation runs are logged the same way as live runs, allowing **safe planning and auditing**.

---
