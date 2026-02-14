#!/usr/bin/env python3
"""
Extract missing periods and append to existing comunicacoes files.

This script extracts two specific date ranges:
1. 2023-2024 folder: 26/10/2023 to 30/11/2023
2. 2024-2025 folder: 01/11/2024 to 30/11/2024

Safety approach:
- Results are first written to temporary staging files
- A separate log tracks all operations and errors
- Only if no errors occur, results are appended to the main files
"""

import os
import csv
import shutil
from datetime import datetime
from comunicacao_api_client import ComunicacaoAPIClient


def check_log_for_errors(log_file: str) -> bool:
    """
    Check if log file contains any ERROR entries.

    Returns:
        True if errors found, False otherwise
    """
    if not os.path.exists(log_file):
        return False

    with open(log_file, 'r', encoding='utf-8') as f:
        content = f.read()
        return '- ERROR -' in content or 'Failed:' in content


def append_csv_files(source: str, target: str) -> int:
    """
    Append rows from source CSV to target CSV.
    Skips the header row from source.

    Returns:
        Number of rows appended
    """
    if not os.path.exists(source):
        return 0

    rows_appended = 0

    with open(source, 'r', encoding='utf-8') as src:
        reader = csv.reader(src)
        header = next(reader, None)  # Skip header

        if header is None:
            return 0

        with open(target, 'a', encoding='utf-8', newline='') as tgt:
            writer = csv.writer(tgt)
            for row in reader:
                writer.writerow(row)
                rows_appended += 1

    return rows_appended


def main():
    """
    Extract missing periods with safe staging approach.

    Period 1 (2023-2024): 2023-10-26 to 2023-11-30
    Period 2 (2024-2025): 2024-11-01 to 2024-11-30
    """
    # Configuration
    ORGAOS_CSV = "lista de órgãos julgadores - População_with_api_ids.csv"

    # Staging directories
    STAGING_DIR_1 = "output/staging_2023-2024"
    STAGING_DIR_2 = "output/staging_2024-2025"

    # Final directories
    FINAL_DIR_1 = "output/2023-2024"
    FINAL_DIR_2 = "output/2024-2025"

    # Create staging directories
    os.makedirs(STAGING_DIR_1, exist_ok=True)
    os.makedirs(STAGING_DIR_2, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # =========================================================================
    # PERIOD 1: 2023-10-26 to 2023-11-30 -> staging first
    # =========================================================================
    print("=" * 70)
    print("PHASE 1: EXTRACT PERIOD 2023-10-26 to 2023-11-30")
    print(f"Staging directory: {STAGING_DIR_1}")
    print("=" * 70)

    log_file_1 = f"extract_period1_{timestamp}.log"
    client_1 = ComunicacaoAPIClient(log_file=log_file_1)

    DATE_RANGES_2023_2024 = [
        ("2023-10-26", "2023-11-30"),
    ]

    stats_1 = {}
    period1_success = True

    try:
        stats_1 = client_1.batch_query_orgaos(
            orgaos_csv_path=ORGAOS_CSV,
            date_ranges=DATE_RANGES_2023_2024,
            output_dir=STAGING_DIR_1,
            meio="D"
        )

        # Check for failed calls
        total_failed_1 = sum(s['failed_calls'] for s in stats_1.values())
        if total_failed_1 > 0:
            print(f"\nWARNING: {total_failed_1} failed calls in Period 1")
            period1_success = False

    except Exception as e:
        print(f"ERROR in Period 1: {e}")
        period1_success = False

    # Check log for errors
    if check_log_for_errors(log_file_1):
        print(f"\nERRORS detected in log file: {log_file_1}")
        period1_success = False

    print(f"\nPeriod 1 extraction {'SUCCESSFUL' if period1_success else 'FAILED'}")
    print(f"Log file: {log_file_1}")

    # =========================================================================
    # PERIOD 2: 2024-11-01 to 2024-11-30 -> staging first
    # =========================================================================
    print("\n" + "=" * 70)
    print("PHASE 2: EXTRACT PERIOD 2024-11-01 to 2024-11-30")
    print(f"Staging directory: {STAGING_DIR_2}")
    print("=" * 70)

    log_file_2 = f"extract_period2_{timestamp}.log"
    client_2 = ComunicacaoAPIClient(log_file=log_file_2)

    DATE_RANGES_2024_2025 = [
        ("2024-11-01", "2024-11-30"),
    ]

    stats_2 = {}
    period2_success = True

    try:
        stats_2 = client_2.batch_query_orgaos(
            orgaos_csv_path=ORGAOS_CSV,
            date_ranges=DATE_RANGES_2024_2025,
            output_dir=STAGING_DIR_2,
            meio="D"
        )

        # Check for failed calls
        total_failed_2 = sum(s['failed_calls'] for s in stats_2.values())
        if total_failed_2 > 0:
            print(f"\nWARNING: {total_failed_2} failed calls in Period 2")
            period2_success = False

    except Exception as e:
        print(f"ERROR in Period 2: {e}")
        period2_success = False

    # Check log for errors
    if check_log_for_errors(log_file_2):
        print(f"\nERRORS detected in log file: {log_file_2}")
        period2_success = False

    print(f"\nPeriod 2 extraction {'SUCCESSFUL' if period2_success else 'FAILED'}")
    print(f"Log file: {log_file_2}")

    # =========================================================================
    # PHASE 3: MERGE IF NO ERRORS
    # =========================================================================
    print("\n" + "=" * 70)
    print("PHASE 3: MERGE RESULTS")
    print("=" * 70)

    # Period 1 merge
    if period1_success:
        print("\nMerging Period 1 results...")
        for tribunal in stats_1.keys():
            tribunal_lower = tribunal.lower()
            staging_file = os.path.join(STAGING_DIR_1, f"comunicacoes_{tribunal_lower}.csv")
            target_file = os.path.join(FINAL_DIR_1, f"comunicacoes_{tribunal_lower}.csv")

            if os.path.exists(staging_file):
                rows = append_csv_files(staging_file, target_file)
                print(f"  {tribunal}: Appended {rows} rows to {target_file}")
        print("Period 1 merge COMPLETE")
    else:
        print("\nPeriod 1 merge SKIPPED due to errors")
        print(f"  Staging files preserved in: {STAGING_DIR_1}")
        print(f"  Review log: {log_file_1}")

    # Period 2 merge
    if period2_success:
        print("\nMerging Period 2 results...")
        for tribunal in stats_2.keys():
            tribunal_lower = tribunal.lower()
            staging_file = os.path.join(STAGING_DIR_2, f"comunicacoes_{tribunal_lower}.csv")
            target_file = os.path.join(FINAL_DIR_2, f"comunicacoes_{tribunal_lower}.csv")

            if os.path.exists(staging_file):
                rows = append_csv_files(staging_file, target_file)
                print(f"  {tribunal}: Appended {rows} rows to {target_file}")
        print("Period 2 merge COMPLETE")
    else:
        print("\nPeriod 2 merge SKIPPED due to errors")
        print(f"  Staging files preserved in: {STAGING_DIR_2}")
        print(f"  Review log: {log_file_2}")

    # =========================================================================
    # CLEANUP (only if successful)
    # =========================================================================
    print("\n" + "=" * 70)
    print("PHASE 4: CLEANUP")
    print("=" * 70)

    if period1_success:
        shutil.rmtree(STAGING_DIR_1)
        print(f"Removed staging directory: {STAGING_DIR_1}")
    else:
        print(f"Preserved staging directory for review: {STAGING_DIR_1}")

    if period2_success:
        shutil.rmtree(STAGING_DIR_2)
        print(f"Removed staging directory: {STAGING_DIR_2}")
    else:
        print(f"Preserved staging directory for review: {STAGING_DIR_2}")

    # =========================================================================
    # FINAL SUMMARY
    # =========================================================================
    print("\n" + "=" * 70)
    print("FINAL SUMMARY")
    print("=" * 70)

    total_items_1 = sum(s['total_items'] for s in stats_1.values()) if stats_1 else 0
    total_items_2 = sum(s['total_items'] for s in stats_2.values()) if stats_2 else 0

    print(f"Period 1 (2023-10-26 to 2023-11-30): {total_items_1} items - {'MERGED' if period1_success else 'NOT MERGED'}")
    print(f"Period 2 (2024-11-01 to 2024-11-30): {total_items_2} items - {'MERGED' if period2_success else 'NOT MERGED'}")
    print(f"\nLog files:")
    print(f"  - {log_file_1}")
    print(f"  - {log_file_2}")
    print("=" * 70)

    if not period1_success or not period2_success:
        print("\nACTION REQUIRED: Review errors in log files before retrying.")
        return 1

    return 0


if __name__ == "__main__":
    exit(main())
