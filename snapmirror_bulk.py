#!/usr/bin/env python3
import csv
import requests
import urllib3
import sys
import time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# === CONFIG ===
ONTAP_CLUSTER = "https://cluster-mgmt.example.com"
API_USER = "admin"
API_PASS = "password"
CSV_FILE = "snapmirror_list.csv"
LOG_FILE = "snapmirror_results.csv"
VERIFY_SSL = False
DRY_RUN = True          # Set to True for validation mode (no changes)
POLL_INTERVAL = 10
TIMEOUT = 600
MAX_WORKERS = 5
MAX_RETRIES = 3
POLL_RETRIES = 3
RETRY_DELAY = 5
# =============

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def check_cluster_connectivity():
    """Validate API connectivity and auth before starting."""
    try:
        resp = requests.get(f"{ONTAP_CLUSTER}/api/cluster",
                            auth=(API_USER, API_PASS),
                            headers={"Accept": "application/json"},
                            verify=VERIFY_SSL,
                            timeout=5)
        if resp.status_code == 200:
            cluster_info = resp.json()
            name = cluster_info.get('name', 'Unknown')
            version = cluster_info.get('version', {}).get('full', 'Unknown')
            print(f"✅ Connected to ONTAP cluster '{name}' (version {version})")
            return True
        else:
            print(f"❌ Failed to connect to {ONTAP_CLUSTER}: HTTP {resp.status_code}")
            return False
    except Exception as e:
        print(f"❌ Error connecting to ONTAP: {e}")
        return False


def create_snapmirror(src_svm, src_vol, dst_svm, dst_vol,
                      policy_name, transfer_schedule,
                      state, create_dest):
    """
    Create SnapMirror relationship with retry logic.
    Supports DRY_RUN mode.
    """
    if DRY_RUN:
        print(f"[DRY-RUN] Would create {src_svm}:{src_vol} -> {dst_svm}:{dst_vol}, "
              f"policy={policy_name}, schedule={transfer_schedule}, "
              f"state={state}, create_dest={create_dest}")
        return True, None

    url = f"{ONTAP_CLUSTER}/api/snapmirror/relationships"
    payload = {
        "source": {"path": f"{src_svm}:{src_vol}"},
        "destination": {"path": f"{dst_svm}:{dst_vol}"},
        "policy": {"name": policy_name}
    }
    if create_dest:
        payload["create_destination"] = {"enabled": True}
        if state:
            payload["state"] = state
    if transfer_schedule:
        payload["transfer_schedule"] = {"name": transfer_schedule}

    headers = {"Accept": "application/json", "Content-Type": "application/json"}

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.post(url, auth=(API_USER, API_PASS),
                                 json=payload, headers=headers, verify=VERIFY_SSL)

            if resp.status_code in (200, 201, 202):
                return True, None
            else:
                try:
                    err_msg = resp.json()
                except Exception:
                    err_msg = resp.text
                if attempt < MAX_RETRIES:
                    print(f"[{src_svm}:{src_vol}] Create failed (attempt {attempt}): {err_msg}, retrying...")
                    time.sleep(RETRY_DELAY)
                else:
                    return False, err_msg
        except requests.exceptions.RequestException as e:
            if attempt < MAX_RETRIES:
                print(f"[{src_svm}:{src_vol}] Connection error (attempt {attempt}): {e}, retrying...")
                time.sleep(RETRY_DELAY)
            else:
                return False, str(e)


def poll_snapmirror_status(src_svm, src_vol, dst_svm, dst_vol, desired_state):
    """Poll until SnapMirror reaches desired state, fail fast on unhealthy, or timeout."""
    if DRY_RUN:
        print(f"[DRY-RUN] Would poll until {desired_state} for {src_svm}:{src_vol} -> {dst_svm}:{dst_vol}")
        return True, None, None, None

    url = (f"{ONTAP_CLUSTER}/api/snapmirror/relationships"
           f"?source.path={src_svm}:{src_vol}&destination.path={dst_svm}:{dst_vol}")

    elapsed = 0
    final_state = None
    healthy = None
    while elapsed < TIMEOUT:
        for attempt in range(1, POLL_RETRIES + 1):
            try:
                resp = requests.get(url, auth=(API_USER, API_PASS),
                                    headers={"Accept": "application/json"},
                                    verify=VERIFY_SSL)
            except requests.exceptions.RequestException as e:
                if attempt < POLL_RETRIES:
                    time.sleep(RETRY_DELAY)
                    continue
                else:
                    return False, None, None, f"Polling connection error: {e}"

            if resp.status_code != 200:
                try:
                    err_msg = resp.json()
                except Exception:
                    err_msg = resp.text
                if attempt < POLL_RETRIES:
                    time.sleep(RETRY_DELAY)
                    continue
                else:
                    return False, None, None, err_msg

            records = resp.json().get("records", [])
            if records:
                rel = records[0]
                final_state = rel.get("state")
                healthy = rel.get("healthy")
                unhealthy_reason = rel.get("unhealthy_reason")
                if healthy is False and unhealthy_reason:
                    return False, final_state, healthy, f"Unhealthy: {unhealthy_reason}"
                if final_state == desired_state and healthy is True:
                    return True, final_state, healthy, None
            break

        time.sleep(POLL_INTERVAL)
        elapsed += POLL_INTERVAL

    return False, final_state, healthy, "Timeout"


def log_result(row_data):
    """Append one result to CSV log."""
    file_exists = False
    try:
        with open(LOG_FILE, 'r'):
            file_exists = True
    except FileNotFoundError:
        pass

    with open(LOG_FILE, 'a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=[
            "timestamp", "src_svm", "src_vol", "dst_svm", "dst_vol",
            "policy_name", "transfer_schedule", "create_dest", "desired_state",
            "final_state", "healthy", "result", "error"
        ])
        if not file_exists:
            writer.writeheader()
        writer.writerow(row_data)


def process_relationship(row):
    """Handles one SnapMirror creation & optional init polling."""
    src_svm = row["src_svm"].strip()
    src_vol = row["src_vol"].strip()
    dst_svm = row["dst_svm"].strip()
    dst_vol = row["dst_vol"].strip()
    policy_name = row.get("policy_name", "Asynchronous").strip() or "Asynchronous"
    transfer_schedule = row.get("transfer_schedule", "").strip() or None
    state = row.get("state", "").strip() or None
    create_dest = row.get("create_dest", "false").strip().lower() == "true"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    created, create_err = create_snapmirror(src_svm, src_vol, dst_svm, dst_vol,
                                            policy_name, transfer_schedule,
                                            state, create_dest)

    if DRY_RUN:
        # In DRY_RUN, treat create_err as None and simulate log
        result = {
            "timestamp": timestamp,
            "src_svm": src_svm, "src_vol": src_vol,
            "dst_svm": dst_svm, "dst_vol": dst_vol,
            "policy_name": policy_name, "transfer_schedule": transfer_schedule,
            "create_dest": create_dest, "desired_state": state,
            "final_state": None, "healthy": None,
            "result": "DRY_RUN" if state else "DRY_RUN_NO_INIT",
            "error": None
        }
        log_result(result)
        return result

    if not created:
        result = {
            "timestamp": timestamp, "src_svm": src_svm, "src_vol": src_vol,
            "dst_svm": dst_svm, "dst_vol": dst_vol, "policy_name": policy_name,
            "transfer_schedule": transfer_schedule, "create_dest": create_dest,
            "desired_state": state, "final_state": None, "healthy": None,
            "result": "FAILED_CREATE", "error": create_err
        }
        log_result(result)
        return result

    if state:
        success, final_state, healthy, poll_err = poll_snapmirror_status(
            src_svm, src_vol, dst_svm, dst_vol, state)
        outcome = "SUCCESS" if success else "FAILED_POLL"
        result = {
            "timestamp": timestamp, "src_svm": src_svm, "src_vol": src_vol,
            "dst_svm": dst_svm, "dst_vol": dst_vol, "policy_name": policy_name,
            "transfer_schedule": transfer_schedule, "create_dest": create_dest,
            "desired_state": state, "final_state": final_state, "healthy": healthy,
            "result": outcome, "error": poll_err
        }
    else:
        result = {
            "timestamp": timestamp, "src_svm": src_svm, "src_vol": src_vol,
            "dst_svm": dst_svm, "dst_vol": dst_vol, "policy_name": policy_name,
            "transfer_schedule": transfer_schedule, "create_dest": create_dest,
            "desired_state": state, "final_state": None, "healthy": None,
            "result": "CREATED_NO_INIT", "error": None
        }

    log_result(result)
    return result


def main():
    if not check_cluster_connectivity():
        sys.exit(1)

    try:
        with open(CSV_FILE, "r") as csvfile:
            reader = list(csv.DictReader(csvfile))
    except FileNotFoundError:
        print(f"CSV file '{CSV_FILE}' not found.")
        sys.exit(1)
    except KeyError as e:
        print(f"Missing required CSV column: {e}")
        sys.exit(1)

    total = len(reader)
    mode_label = "DRY-RUN validation (logged to CSV)" if DRY_RUN else "LIVE EXECUTION"
    print(f"Processing {total} SnapMirror relationships with {MAX_WORKERS} threads ({mode_label})...")

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_row = {executor.submit(process_relationship, row): row for row in reader}

        for future in as_completed(future_to_row):
            row = future_to_row[future]
            try:
                result = future.result()
                print(f"{result['src_svm']}:{result['src_vol']} -> {result['dst_svm']}:{result['dst_vol']} : {result['result']}")
            except Exception as exc:
                print(f"Exception for {row['src_svm']}:{row['src_vol']} -> {row['dst_svm']}:{row['dst_vol']}: {exc}")

    print(f"Log written to {LOG_FILE}")


if __name__ == "__main__":
    main()