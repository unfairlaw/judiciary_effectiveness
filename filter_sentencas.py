#!/usr/bin/env python3
"""
Filter comunicacoes CSVs for SENTENÇA-related content.

Filters:
1. texto contains variations of SENTENÇA keyword
2. codigoClasse == 7 (Procedimento Comum Cível)
3. data_disponibilizacao within specified date ranges
"""

import pandas as pd
import os
import glob
import re
from datetime import datetime
from typing import List, Tuple


# Date ranges for grouping
DATE_RANGES = [
    ("2023-10-26", "2024-02-29"),
    ("2024-06-01", "2024-08-31"),
]

# Keyword variations to search in 'texto'
KEYWORD_PATTERNS = [
    # SENTENÇA variations
    [
        r'senten[cç]a',           # sentença, sentenca
        r'senten[cç]as',          # sentenças, sentencas (plural)
        r'sentenciado',           # sentenciado
        r'sentenciada',           # sentenciada
        r'sentenciar',            # sentenciar
        r'sentenciamento',        # sentenciamento
    ],
    # resolução de mérito variations
    [
        r'resolu[cç][aã]o\s+de\s+m[eé]rito',    # resolução de mérito
        r'resolu[cç][aã]o\s+do\s+m[eé]rito',    # resolução do mérito
        r'resolver\s+o\s+m[eé]rito',             # resolver o mérito
        r'resolvido\s+o\s+m[eé]rito',            # resolvido o mérito
        r'com\s+m[eé]rito',                      # com mérito
        r'sem\s+m[eé]rito',                      # sem mérito
        r'julgamento\s+de\s+m[eé]rito',          # julgamento de mérito
        r'julgamento\s+do\s+m[eé]rito',          # julgamento do mérito
    ],
    # Art. 487 variations (resolução com mérito)
    [
        r'art\.?\s*487',                         # art. 487, art 487, art.487
        r'Art\.?\s*487',
        r'artigo\s*487',                         # artigo 487
    ],
    # Art. 485 variations (resolução sem mérito)
    [
        r'Art\.?\s*485',
        r'art\.?\s*485',                         # art. 485, art 485, art.485
        r'artigo\s*485',                         # artigo 485
    ],
]

# Filter by codigoClasse
CODIGO_CLASSE = "7"  # Procedimento Comum Cível


def build_combined_pattern() -> re.Pattern:
    """
    Build a single compiled regex pattern that matches any of the keyword variations.
    """
    all_patterns = []
    for pattern_group in KEYWORD_PATTERNS:
        all_patterns.extend(pattern_group)

    combined = '|'.join(f'(?:{p})' for p in all_patterns)
    return re.compile(combined, re.IGNORECASE)


def assign_date_range(date_str: str, date_ranges: List[Tuple[str, str]]) -> str:
    """
    Assign a date string to one of the predefined date ranges.

    Returns:
        Range label (e.g., '2024-12-01_2025-02-28') or 'out_of_range'
    """
    if pd.isna(date_str) or not date_str:
        return 'unknown'

    try:
        # Handle different date formats
        if 'T' in str(date_str):
            date = pd.to_datetime(date_str).date()
        else:
            date = pd.to_datetime(date_str).date()

        for start, end in date_ranges:
            start_date = datetime.strptime(start, '%Y-%m-%d').date()
            end_date = datetime.strptime(end, '%Y-%m-%d').date()

            if start_date <= date <= end_date:
                return f'{start}_{end}'

        return 'out_of_range'
    except Exception:
        return 'unknown'


def filter_dataframe(df: pd.DataFrame, pattern: re.Pattern, codigo_classe: str) -> pd.DataFrame:
    """
    Filter dataframe by keywords first, then by codigoClasse.

    Args:
        df: Input dataframe
        pattern: Compiled regex pattern for keyword matching
        codigo_classe: The codigoClasse value to filter by

    Returns:
        Filtered dataframe
    """
    # First filter by texto containing keywords (handle NaN values)
    texto_filter = df['texto'].fillna('').str.contains(pattern, regex=True)
    filtered = df[texto_filter]

    # Then filter by codigoClasse
    classe_filter = filtered['codigoClasse'].fillna('').astype(str) == codigo_classe

    return filtered[classe_filter].copy()


def main():
    """Main function to filter and group comunicacoes data for SENTENÇA."""
    output_dir = "output/2023-2024"

    # Find all CSV files
    csv_pattern = os.path.join(output_dir, "comunicacoes_*.csv")
    csv_files = sorted(glob.glob(csv_pattern))

    if not csv_files:
        print(f"No CSV files found matching pattern: {csv_pattern}")
        return

    print("=" * 70)
    print("FILTER SENTENÇAS")
    print("=" * 70)
    print(f"\nFound {len(csv_files)} CSV files:")
    for f in csv_files:
        print(f"  - {f}")

    print(f"\nDate ranges:")
    for start, end in DATE_RANGES:
        print(f"  - {start} to {end}")

    print(f"\nKeyword patterns:")
    for i, group in enumerate(KEYWORD_PATTERNS, 1):
        print(f"  Group {i}: {group}")

    print(f"\nThen filter by: codigoClasse == {CODIGO_CLASSE}")

    # Build combined regex pattern
    pattern = build_combined_pattern()
    print(f"\nCombined regex pattern built successfully")

    # Process each CSV file
    all_filtered = []
    stats_by_file = {}

    for csv_file in csv_files:
        tribunal = os.path.basename(csv_file).replace('comunicacoes_', '').replace('.csv', '').upper()
        print(f"\n{'='*50}")
        print(f"Processing: {tribunal}")
        print(f"{'='*50}")

        # Read CSV
        print(f"  Reading {csv_file}...")
        df = pd.read_csv(csv_file, dtype=str, low_memory=False)
        print(f"  Total rows: {len(df):,}")

        # Filter dataframe by keywords, then by codigoClasse
        filtered = filter_dataframe(df, pattern, CODIGO_CLASSE)
        print(f"  Rows matching keywords + codigoClasse={CODIGO_CLASSE}: {len(filtered):,}")

        if len(filtered) > 0:
            # Assign date ranges
            filtered['periodo'] = filtered['data_disponibilizacao'].apply(
                lambda x: assign_date_range(x, DATE_RANGES)
            )

            # Add source tribunal
            filtered['source_file'] = tribunal

            # Stats by period
            period_counts = filtered['periodo'].value_counts()
            print(f"\n  By period:")
            for period, count in period_counts.items():
                print(f"    {period}: {count:,} rows")

            all_filtered.append(filtered)
            stats_by_file[tribunal] = {
                'total_rows': len(df),
                'filtered_rows': len(filtered),
                'by_period': period_counts.to_dict()
            }
        else:
            stats_by_file[tribunal] = {
                'total_rows': len(df),
                'filtered_rows': 0,
                'by_period': {}
            }

    # Combine all filtered data
    if all_filtered:
        combined = pd.concat(all_filtered, ignore_index=True)

        # Save combined filtered data
        output_file = os.path.join(output_dir, "sentencas_filtered.csv")
        combined.to_csv(output_file, index=False)
        print(f"\n{'='*70}")
        print(f"RESULTS SAVED: {output_file}")
        print(f"{'='*70}")

        # Save grouped by period
        for period in combined['periodo'].unique():
            if period not in ['out_of_range', 'unknown']:
                period_df = combined[combined['periodo'] == period]
                period_file = os.path.join(output_dir, f"sentencas_{period}.csv")
                period_df.to_csv(period_file, index=False)
                print(f"  {period}: {len(period_df):,} rows -> {period_file}")

        # Final summary
        print(f"\n{'='*70}")
        print("FINAL SUMMARY")
        print(f"{'='*70}")
        print(f"Total filtered rows: {len(combined):,}")
        print(f"\nBy tribunal:")
        for tribunal, stats in stats_by_file.items():
            print(f"  {tribunal}: {stats['filtered_rows']:,} / {stats['total_rows']:,} rows")

        print(f"\nBy period (all tribunals):")
        period_summary = combined['periodo'].value_counts()
        for period, count in period_summary.items():
            print(f"  {period}: {count:,} rows")

        # Show sample matches
        print(f"\n{'='*70}")
        print("SAMPLE MATCHES (first 5 rows)")
        print(f"{'='*70}")
        sample_cols = ['tribunal', 'numero_processo', 'data_disponibilizacao', 'periodo', 'nomeOrgao']
        available_cols = [c for c in sample_cols if c in combined.columns]
        print(combined[available_cols].head().to_string())

        return combined
    else:
        print("\nNo matching rows found.")
        return None


if __name__ == "__main__":
    result = main()
