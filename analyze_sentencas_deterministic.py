#!/usr/bin/env python3
"""
Deterministic Sentence Analysis - Judicial Outcome Classification

This script analyzes judicial sentences and classifies them into outcome categories:
- Procedente (fully granted)
- Parcialmente procedente (partially granted)
- Improcedente (denied on merit)
- Art. 485 dismissal (procedural dismissal without merit)
- Settlement (acordo/transação)
- Prescription (prescrição/decadência)

Methodology:
- Uses explicit article citations + contextual judicial language patterns
- Excludes art_485_I fallback when another art_485 inciso is explicitly cited
- Unclassified sentences are excluded from metrics

Outputs:
- analyzed_sentences_{period}.csv: All classified sentences with outcomes
- unclassified_sentences_{period}.csv: Sentences that couldn't be classified
- KEY_FINDINGS_{period}.md: Full analysis report
"""

import pandas as pd
import os
import re
import json
from datetime import datetime


# =============================================================================
# CONFIGURATION
# =============================================================================

INPUT_FILES = [
    (["output/2023-2024/sentencas_2023-10-26_2024-02-29.csv",
      "previous executions/tjms-tjam-tjal-top/2023-2024/sentencas_2023-10-26_2024-02-29.csv"],
     "2023-10-26_2024-02-29"),
    (["output/2023-2024/sentencas_2024-06-01_2024-08-31.csv",
      "previous executions/tjms-tjam-tjal-top/2023-2024/sentencas_2024-06-01_2024-08-31.csv"],
     "2024-06-01_2024-08-31"),
    (["output/2024-2025/sentencas_2024-11-01_2025-02-28.csv",
      "previous executions/tjms-tjam-tjal-top/2024-2025/sentencas_2024-11-01_2025-02-28.csv"],
     "2024-11-01_2025-02-28"),
    (["output/2024-2025/sentencas_2025-06-01_2025-08-31.csv",
      "previous executions/tjms-tjam-tjal-top/2024-2025/sentencas_2025-06-01_2025-08-31.csv"],
     "2025-06-01_2025-08-31"),
]

ORGAOS_FILE = "orgaos_unified.json"
OUTPUT_DIR = "output/analysis"
ROMAN_NUMERALS = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X']


# =============================================================================
# PATTERN DEFINITIONS
# =============================================================================

# Strict fallback patterns for Art. 485 (dismissal without merit)
STRICT_FALLBACK_485 = {
    'art_485_I': [
        re.compile(r'(?i)indefiro\s+a\s+(?:peti[çc][aã]o|inicial)'),
        re.compile(r'(?i)indeferimento\s+da\s+(?:peti[çc][aã]o|inicial)'),
        re.compile(r'(?i)julgo\s+extint[oa].{0,100}indeferimento', re.DOTALL),
    ],
    'art_485_II': [
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}abandono', re.DOTALL),
        re.compile(r'(?i)abandono\s+(?:da\s+causa|processual|pelo\s+autor)'),
    ],
    'art_485_III': [
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}neglig[eê]ncia', re.DOTALL),
        re.compile(r'(?i)neglig[eê]ncia\s+das\s+partes'),
    ],
    'art_485_IV': [
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}pressuposto', re.DOTALL),
        re.compile(r'(?i)aus[eê]ncia\s+de\s+pressuposto'),
        re.compile(r'(?i)falta\s+de\s+pressuposto'),
    ],
    'art_485_V': [
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}peremp[çc][aã]o', re.DOTALL),
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}litispend[eê]ncia', re.DOTALL),
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}coisa\s+julgada', re.DOTALL),
        re.compile(r'(?i)reconhe[çc]o\s+a\s+(?:peremp[çc][aã]o|litispend[eê]ncia|coisa\s+julgada)'),
    ],
    'art_485_VI': [
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}ilegitimidade', re.DOTALL),
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}(?:falta|aus[eê]ncia|car[eê]ncia)\s+de\s+interesse', re.DOTALL),
        re.compile(r'(?i)reconhe[çc]o\s+a\s+ilegitimidade'),
        re.compile(r'(?i)acolho\s+a\s+preliminar\s+de\s+(?:ilegitimidade|falta\s+de\s+interesse)'),
        re.compile(r'(?i)parte\s+(?:autora\s+)?[ée]\s+ileg[ií]tima'),
        re.compile(r'(?i)carece\s+de\s+interesse\s+(?:de\s+agir|processual)'),
    ],
    'art_485_VII': [
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}arbitragem', re.DOTALL),
        re.compile(r'(?i)reconhe[çc]o\s+a\s+conven[çc][aã]o\s+de\s+arbitragem'),
        re.compile(r'(?i)cl[aá]usula\s+(?:compromiss[oó]ria|arbitral)'),
    ],
    'art_485_VIII': [
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}desist[eê]ncia', re.DOTALL),
        re.compile(r'(?i)homologo\s+a\s+desist[eê]ncia'),
        re.compile(r'(?i)autor\s+desistiu'),
        re.compile(r'(?i)desist[eê]ncia\s+(?:da\s+a[çc][aã]o|do\s+processo|formulada)'),
    ],
    'art_485_IX': [
        re.compile(r'(?i)(?:julgo\s+extint|extingo).{0,100}intransmiss', re.DOTALL),
        re.compile(r'(?i)a[çc][aã]o\s+intransmiss[ií]vel'),
    ],
    'art_485_X': [],
}

# Strict fallback patterns for Art. 487 (judgment on merit)
STRICT_FALLBACK_487 = {
    'art_487_I': [
        re.compile(r'(?i)julgo\s+(?:totalmente\s+)?procedente'),
        re.compile(r'(?i)julgo\s+(?:totalmente\s+)?improcedente'),
        re.compile(r'(?i)julgo\s+parcialmente\s+procedente'),
        re.compile(r'(?i)acolho\s+(?:integralmente\s+)?(?:o\s+pedido|os\s+pedidos)'),
        re.compile(r'(?i)rejeito\s+(?:o\s+pedido|os\s+pedidos)'),
        re.compile(r'(?i)(?:proced[eê]ncia|improced[eê]ncia)\s+d[oa]s?\s+pedidos?'),
        re.compile(r'(?i)pedidos?\s+(?:procedente|improcedente)s?'),
    ],
    'art_487_II': [
        re.compile(r'(?i)reconhe[çc]o\s+a\s+prescri[çc][aã]o'),
        re.compile(r'(?i)reconhe[çc]o\s+a\s+decad[eê]ncia'),
        re.compile(r'(?i)acolho\s+a\s+(?:preliminar|alega[çc][aã]o)\s+de\s+prescri[çc][aã]o'),
        re.compile(r'(?i)acolho\s+a\s+(?:preliminar|alega[çc][aã]o)\s+de\s+decad[eê]ncia'),
        re.compile(r'(?i)declaro\s+prescrit[oa]'),
        re.compile(r'(?i)julgo\s+extint[oa].{0,100}prescri[çc][aã]o', re.DOTALL),
        re.compile(r'(?i)julgo\s+extint[oa].{0,100}decad[eê]ncia', re.DOTALL),
    ],
    'art_487_III_a': [
        re.compile(r'(?i)homologo\s+o\s+reconhecimento'),
        re.compile(r'(?i)reconhecimento\s+(?:do\s+pedido|jur[ií]dico)'),
        re.compile(r'(?i)r[ée]u\s+reconheceu\s+(?:o\s+pedido|a\s+proced[eê]ncia)'),
    ],
    'art_487_III_b': [
        re.compile(r'(?i)homologo.{0,30}(?:o\s+)?acordo', re.DOTALL),
        re.compile(r'(?i)homologo.{0,30}(?:a\s+)?transa[çc][aã]o', re.DOTALL),
        re.compile(r'(?i)homologo.{0,30}(?:a\s+)?composi[çc][aã]o', re.DOTALL),
        re.compile(r'(?i)acordo\s+(?:firmado|celebrado|entabulado|homologado)'),
        re.compile(r'(?i)transa[çc][aã]o\s+(?:firmada|celebrada|entabulada|homologada)'),
        re.compile(r'(?i)partes\s+(?:transigiram|celebraram\s+acordo)'),
        re.compile(r'(?i)composi[çc][aã]o\s+amig[aá]vel'),
        re.compile(r'(?i)homologa[çc][aã]o\s+(?:do\s+acordo|da\s+transa[çc][aã]o)'),
        re.compile(r'(?i)(?:as\s+)?partes\s+(?:chegaram\s+a\s+um\s+acordo|se\s+compu[sz]eram)'),
        re.compile(r'(?i)acordo\s+(?:judicial|extrajudicial)\s+(?:firmado|celebrado|homologado)'),
    ],
    'art_487_III_c': [
        re.compile(r'(?i)homologo\s+a\s+ren[uú]ncia'),
        re.compile(r'(?i)autor\s+renunciou'),
        re.compile(r'(?i)ren[uú]ncia\s+(?:ao\s+direito|[àa]\s+pretens[aã]o)'),
    ],
}

# Result classification patterns for Art. 487, I
RESULT_PATTERNS = {
    'parcialmente_procedente': [
        re.compile(r'(?i)parcial\s*(?:mente)?\s*procedente'),
        re.compile(r'(?i)proced[eê]ncia\s+parcial'),
        re.compile(r'(?i)parcial\s+proced[eê]ncia'),
        re.compile(r'(?i)em\s+parte\s+procedente'),
        re.compile(r'(?i)procedente\s+em\s+parte'),
        re.compile(r'(?i)julgo\s+parcialmente\s+procedente'),
        re.compile(r'(?i)acolho\s+(?:em\s+)?parte'),
        re.compile(r'(?i)acolho\s+parcialmente'),
    ],
    'improcedente': [
        re.compile(r'(?i)improced[eê]ncia'),
        re.compile(r'(?i)improcedente'),
        re.compile(r'(?i)julgo\s+improcedente'),
    ],
    'procedente': [
        re.compile(r'(?i)proced[eê]ncia'),
        re.compile(r'(?i)procedente'),
        re.compile(r'(?i)julgo\s+procedente'),
        re.compile(r'(?i)acolho\s+o\s+pedido'),
        re.compile(r'(?i)acolho\s+os\s+pedidos'),
        re.compile(r'(?i)acolho\s+a\s+pretens[aã]o'),
    ],
}

# Pattern to detect art_487_III (to exclude from art_487_I)
ART_487_III_PATTERN = re.compile(
    r'(?i)art(?:igo)?\.?\s*487[,\s]+(?:inc(?:iso)?s?\.?\s+)?III'
)

# Patterns to detect explicit art_485 inciso citations
ART_485_EXPLICIT_PATTERNS = {}
for _numeral in ROMAN_NUMERALS:
    ART_485_EXPLICIT_PATTERNS[f'art_485_{_numeral}'] = re.compile(
        rf'(?i)(?:art(?:igo)?\.?\s*|[od]o?\s+)485[,\s]+(?:inc(?:iso)?s?\.?\s+)?{_numeral}(?![IVX])'
    )


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def load_orgaos_dict() -> tuple[dict[str, str], dict[str, str]]:
    """Load orgaos dictionary for tribunal/vara mapping."""
    with open(ORGAOS_FILE, 'r', encoding='utf-8') as f:
        orgaos_data = json.load(f)

    orgao_to_tribunal = {}
    orgao_to_vara = {}

    for tribunal, orgaos in orgaos_data.items():
        for orgao_id, vara_name in orgaos.items():
            orgao_to_tribunal[orgao_id] = tribunal
            orgao_to_vara[orgao_id] = vara_name

    return orgao_to_tribunal, orgao_to_vara


def build_art_485_patterns() -> dict[str, re.Pattern]:
    """Build explicit article patterns for Art. 485."""
    patterns = {}
    for numeral in ROMAN_NUMERALS:
        pattern = (
            rf'(?i)'
            rf'art(?:igo)?\.?\s*485'
            rf'[,\s]+'
            rf'(?:inc(?:iso)?s?\.?\s+)?'
            rf'{numeral}'
            rf'(?![IVX])'
        )
        patterns[f'art_485_{numeral}'] = re.compile(pattern)
    return patterns


def build_art_487_patterns() -> dict[str, re.Pattern]:
    """Build explicit article patterns for Art. 487."""
    patterns = {}

    patterns['art_487_I'] = re.compile(
        rf'(?i)art(?:igo)?\.?\s*487[,\s]+(?:inc(?:iso)?s?\.?\s+)?I(?![IVX])'
    )
    patterns['art_487_II'] = re.compile(
        rf'(?i)art(?:igo)?\.?\s*487[,\s]+(?:inc(?:iso)?s?\.?\s+)?II(?!I)'
    )

    # Generic Art. 487, III (without specific alínea)
    patterns['art_487_III'] = re.compile(
        rf'(?i)art(?:igo)?\.?\s*487[,\s]+(?:inc(?:iso)?s?\.?\s+)?III(?![,\s]+[abc"\'])'
    )

    for letter in ['a', 'b', 'c']:
        patterns[f'art_487_III_{letter}'] = re.compile(
            rf'(?i)art(?:igo)?\.?\s*487[,\s]+(?:inc(?:iso)?s?\.?\s+)?III[,\s]+'
            rf'(?:al[ií]nea\s+)?["\']?{letter}["\']?\)?(?![a-z])'
        )

    return patterns


def check_strict_fallback(texto: str, pattern_name: str) -> bool:
    """Check if text matches strict fallback patterns."""
    if pd.isna(texto) or not texto:
        return False

    if pattern_name.startswith('art_485_'):
        fallback_patterns = STRICT_FALLBACK_485.get(pattern_name, [])

        # Exclude art_485_I if another inciso is explicitly cited
        if pattern_name == 'art_485_I':
            for other_inciso in ['II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X']:
                other_pattern = ART_485_EXPLICIT_PATTERNS.get(f'art_485_{other_inciso}')
                if other_pattern and other_pattern.search(texto):
                    return False

    elif pattern_name.startswith('art_487_'):
        fallback_patterns = STRICT_FALLBACK_487.get(pattern_name, [])
    else:
        return False

    return any(p.search(texto) for p in fallback_patterns)


def classify_result(texto: str) -> str | None:
    """Classify the result of an Art. 487, I judgment."""
    if pd.isna(texto) or not texto:
        return None

    for result_type in ['parcialmente_procedente', 'improcedente', 'procedente']:
        for pattern in RESULT_PATTERNS[result_type]:
            if pattern.search(texto):
                return result_type

    return None


def classify_sentence(texto: str, art_485_patterns: dict, art_487_patterns: dict) -> dict:
    """
    Classify a single sentence into an outcome category.

    Returns dict with:
    - outcome: The classification (procedente, improcedente, etc.) or None
    - category: The broad category (plaintiff_win, plaintiff_lose, etc.) or None
    - art_pattern: The matched article pattern or None
    - details: Additional classification details
    """
    result = {
        'outcome': None,
        'category': None,
        'art_pattern': None,
        'art_485_inciso': None,
        'details': None,
    }

    if pd.isna(texto) or not texto:
        return result

    has_art_487_III = ART_487_III_PATTERN.search(texto) is not None

    # Check Art. 485 patterns (procedural dismissal)
    for numeral in ROMAN_NUMERALS:
        pattern_name = f'art_485_{numeral}'
        pattern = art_485_patterns[pattern_name]

        if pattern.search(texto) or check_strict_fallback(texto, pattern_name):
            result['outcome'] = 'art_485_dismissal'
            result['category'] = 'plaintiff_lose'
            result['art_pattern'] = 'art_485'
            result['art_485_inciso'] = numeral
            return result

    # Check Art. 487, II (prescription/decadence)
    pattern_487_II = art_487_patterns['art_487_II']
    if pattern_487_II.search(texto) or check_strict_fallback(texto, 'art_487_II'):
        result['outcome'] = 'prescription'
        result['category'] = 'prescription'
        result['art_pattern'] = 'art_487_II'
        return result

    # Check Art. 487, III (settlement/homologation) - specific alíneas first
    for letter in ['a', 'b', 'c']:
        pattern_name = f'art_487_III_{letter}'
        pattern = art_487_patterns[pattern_name]

        if pattern.search(texto) or check_strict_fallback(texto, pattern_name):
            result['outcome'] = 'settlement'
            result['category'] = 'settlement'
            result['art_pattern'] = pattern_name
            return result

    # Check generic Art. 487, III (without specific alínea) - use context to determine type
    pattern_487_III = art_487_patterns['art_487_III']
    if pattern_487_III.search(texto) or has_art_487_III:
        # Try to determine the specific type from context
        # Check for settlement indicators (most common for III)
        if check_strict_fallback(texto, 'art_487_III_b'):
            result['outcome'] = 'settlement'
            result['category'] = 'settlement'
            result['art_pattern'] = 'art_487_III_b'
            return result
        # Check for renunciation
        if check_strict_fallback(texto, 'art_487_III_c'):
            result['outcome'] = 'settlement'
            result['category'] = 'settlement'
            result['art_pattern'] = 'art_487_III_c'
            return result
        # Check for recognition of claim
        if check_strict_fallback(texto, 'art_487_III_a'):
            result['outcome'] = 'settlement'
            result['category'] = 'settlement'
            result['art_pattern'] = 'art_487_III_a'
            return result
        # Generic Art. 487, III without clear context - classify as settlement (most common)
        result['outcome'] = 'settlement'
        result['category'] = 'alternative_resolution'
        result['art_pattern'] = 'art_487_III'
        return result

    # Check Art. 487, I (merit judgment)
    pattern_487_I = art_487_patterns['art_487_I']
    art_487_I_matched = pattern_487_I.search(texto) or check_strict_fallback(texto, 'art_487_I')

    if art_487_I_matched:
        merit_result = classify_result(texto)

        if merit_result == 'procedente':
            result['outcome'] = 'procedente'
            result['category'] = 'plaintiff_win'
            result['art_pattern'] = 'art_487_I'
            result['details'] = 'fully_granted'
            return result
        elif merit_result == 'parcialmente_procedente':
            result['outcome'] = 'parcialmente_procedente'
            result['category'] = 'plaintiff_win'
            result['art_pattern'] = 'art_487_I'
            result['details'] = 'partially_granted'
            return result
        elif merit_result == 'improcedente':
            result['outcome'] = 'improcedente'
            result['category'] = 'plaintiff_lose'
            result['art_pattern'] = 'art_487_I'
            result['details'] = 'denied_on_merit'
            return result
        # Art. 487, I detected but couldn't determine outcome type - don't return yet,
        # fall through to try classify_result without explicit article citation

    # Final fallback: try to classify based on result language alone
    # (catches sentences with clear judgment language but no explicit article citation)
    merit_result = classify_result(texto)
    if merit_result == 'procedente':
        result['outcome'] = 'procedente'
        result['category'] = 'plaintiff_win'
        result['art_pattern'] = 'art_487_I'
        result['details'] = 'fully_granted_inferred'
        return result
    elif merit_result == 'parcialmente_procedente':
        result['outcome'] = 'parcialmente_procedente'
        result['category'] = 'plaintiff_win'
        result['art_pattern'] = 'art_487_I'
        result['details'] = 'partially_granted_inferred'
        return result
    elif merit_result == 'improcedente':
        result['outcome'] = 'improcedente'
        result['category'] = 'plaintiff_lose'
        result['art_pattern'] = 'art_487_I'
        result['details'] = 'denied_on_merit_inferred'
        return result

    return result


# =============================================================================
# MAIN ANALYSIS FUNCTIONS
# =============================================================================

def analyze_sentences(input_files: str | list[str], period: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Analyze all sentences in one or more files and return classified and unclassified DataFrames.
    """
    if isinstance(input_files, str):
        input_files = [input_files]

    dfs = []
    for input_file in input_files:
        if not os.path.exists(input_file):
            print(f"  WARNING: File not found - {input_file}")
            continue
        print(f"  Reading {input_file}...")
        dfs.append(pd.read_csv(input_file, dtype=str, low_memory=False))

    if not dfs:
        return pd.DataFrame(), pd.DataFrame()

    df = pd.concat(dfs, ignore_index=True)
    print(f"  Total sentences: {len(df):,}")

    art_485_patterns = build_art_485_patterns()
    art_487_patterns = build_art_487_patterns()

    classified_rows = []
    unclassified_rows = []

    print(f"  Classifying sentences...")
    for idx, row in df.iterrows():
        orgao_id = str(row.get('orgao_id', 'unknown'))
        texto = row.get('texto', '')
        numero_processo = row.get('numero_processo', '')

        tribunal = row.get('tribunal', 'unknown') or 'unknown'
        vara = row.get('vara', 'unknown') or 'unknown'

        classification = classify_sentence(texto, art_485_patterns, art_487_patterns)

        base_row = {
            'periodo': period,
            'tribunal': tribunal,
            'orgao_id': orgao_id,
            'vara': vara,
            'numero_processo': numero_processo,
        }

        if classification['outcome']:
            classified_rows.append({
                **base_row,
                'outcome': classification['outcome'],
                'category': classification['category'],
                'art_pattern': classification['art_pattern'],
                'art_485_inciso': classification['art_485_inciso'],
                'details': classification['details'],
            })
        else:
            unclassified_rows.append({
                **base_row,
                'texto_preview': texto[:500] if texto else '',
            })

        if (idx + 1) % 10000 == 0:
            print(f"    Processed {idx + 1:,} rows...")

    classified_df = pd.DataFrame(classified_rows)
    unclassified_df = pd.DataFrame(unclassified_rows)

    print(f"  Classified: {len(classified_df):,} ({len(classified_df)/len(df)*100:.1f}%)")
    print(f"  Unclassified: {len(unclassified_df):,} ({len(unclassified_df)/len(df)*100:.1f}%)")

    return classified_df, unclassified_df


def generate_statistics(classified_df: pd.DataFrame, total_sentences: int) -> dict:
    """Generate statistics from classified sentences."""
    stats = {
        'total_sentences': total_sentences,
        'classified_count': len(classified_df),
        'classified_pct': len(classified_df) / total_sentences * 100 if total_sentences > 0 else 0,
    }

    if len(classified_df) == 0:
        return stats

    # Outcome counts
    outcome_counts = classified_df['outcome'].value_counts().to_dict()
    stats['outcomes'] = outcome_counts

    # Category counts
    category_counts = classified_df['category'].value_counts().to_dict()
    stats['categories'] = category_counts

    # Percentages (of classified)
    classified_total = len(classified_df)
    stats['outcome_pcts'] = {k: v / classified_total * 100 for k, v in outcome_counts.items()}
    stats['category_pcts'] = {k: v / classified_total * 100 for k, v in category_counts.items()}

    # Helper function to calculate grouped metrics and odds ratio
    def calc_grouped_metrics(outcome_pcts: dict) -> dict:
        proc = outcome_pcts.get('procedente', 0)
        parc = outcome_pcts.get('parcialmente_procedente', 0)
        impr = outcome_pcts.get('improcedente', 0)
        art485 = outcome_pcts.get('art_485_dismissal', 0)
        settl = outcome_pcts.get('settlement', 0)
        presc = outcome_pcts.get('prescription', 0)

        plaintiff_win = proc + parc
        plaintiff_lose = impr + art485

        # Calculate odds ratio
        odds_ratio = None
        if plaintiff_win > 0 and plaintiff_win < 100 and plaintiff_lose > 0 and plaintiff_lose < 100:
            odds_win = plaintiff_win / (100 - plaintiff_win)
            odds_lose = plaintiff_lose / (100 - plaintiff_lose)
            odds_ratio = odds_win / odds_lose

        return {
            'plaintiff_win': plaintiff_win,
            'plaintiff_lose': plaintiff_lose,
            'settlement': settl,
            'prescription': presc,
            'odds_ratio': odds_ratio,
        }

    # By tribunal
    stats['by_tribunal'] = {}
    for tribunal in classified_df['tribunal'].unique():
        trib_df = classified_df[classified_df['tribunal'] == tribunal]
        trib_outcomes = trib_df['outcome'].value_counts().to_dict()
        trib_total = len(trib_df)
        trib_outcome_pcts = {k: v / trib_total * 100 for k, v in trib_outcomes.items()}
        trib_grouped = calc_grouped_metrics(trib_outcome_pcts)

        stats['by_tribunal'][tribunal] = {
            'count': trib_total,
            'outcomes': trib_outcomes,
            'outcome_pcts': trib_outcome_pcts,
            **trib_grouped,
        }

    # By vara
    stats['by_vara'] = {}
    for (tribunal, vara), vara_df in classified_df.groupby(['tribunal', 'vara']):
        vara_outcomes = vara_df['outcome'].value_counts().to_dict()
        vara_total = len(vara_df)
        vara_outcome_pcts = {k: v / vara_total * 100 for k, v in vara_outcomes.items()}
        vara_grouped = calc_grouped_metrics(vara_outcome_pcts)

        stats['by_vara'][(tribunal, vara)] = {
            'count': vara_total,
            'outcomes': vara_outcomes,
            'outcome_pcts': vara_outcome_pcts,
            **vara_grouped,
        }

    return stats


def generate_type_quantity_csv(classified_df: pd.DataFrame, output_path: str):
    """
    Generate a CSV with quantities for each art_pattern and art_485 inciso,
    aggregated by periodo, tribunal, orgao_id, vara.
    """
    if len(classified_df) == 0:
        return

    # Create columns for each art_pattern
    art_patterns = ['art_485', 'art_487_I', 'art_487_II', 'art_487_III_a', 'art_487_III_b', 'art_487_III_c']
    incisos = ['art_485_I', 'art_485_II', 'art_485_III', 'art_485_IV', 'art_485_V',
               'art_485_VI', 'art_485_VII', 'art_485_VIII', 'art_485_IX', 'art_485_X']

    # Group by the key columns
    group_cols = ['periodo', 'tribunal', 'orgao_id', 'vara']
    grouped = classified_df.groupby(group_cols)

    rows = []
    for group_key, group_df in grouped:
        periodo, tribunal, orgao_id, vara = group_key

        row = {
            'periodo': periodo,
            'tribunal': tribunal,
            'orgao_id': orgao_id,
            'vara': vara,
            'total_classified': len(group_df),
        }

        # Count each art_pattern
        for pattern in art_patterns:
            row[pattern] = len(group_df[group_df['art_pattern'] == pattern])

        # Count each art_485 inciso
        art_485_df = group_df[group_df['art_pattern'] == 'art_485']
        for inciso in incisos:
            numeral = inciso.replace('art_485_', '')
            row[inciso] = len(art_485_df[art_485_df['art_485_inciso'] == numeral])

        rows.append(row)

    # Create DataFrame with ordered columns
    columns = group_cols + ['total_classified'] + art_patterns + incisos
    result_df = pd.DataFrame(rows, columns=columns)

    # Sort by tribunal, vara
    result_df = result_df.sort_values(['tribunal', 'vara', 'periodo'])

    result_df.to_csv(output_path, index=False)
    print(f"  Type quantity CSV saved: {output_path}")


def generate_report(all_stats: list[dict], output_path: str):
    """Generate the full KEY_FINDINGS markdown report."""

    report = []
    report.append("# Judiciary Productivity Analysis - Key Findings\n")
    report.append(f"**Generated**: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")

    # Calculate totals
    total_sentences = sum(s['total_sentences'] for s in all_stats)
    total_classified = sum(s['classified_count'] for s in all_stats)

    report.append(f"**Total Sentences Analyzed**: {total_sentences:,}")
    report.append(f"**Classified Sentences**: {total_classified:,} ({total_classified/total_sentences*100:.1f}%)")
    report.append("")
    report.append("---\n")

    # Executive Summary
    report.append("## Executive Summary\n")
    report.append("This analysis examines judicial outcomes in civil courts. **Unclassified sentences are excluded from all metrics** - only sentences with identifiable outcomes are counted.\n")

    # Methodology
    report.append("## Methodology\n")
    report.append("### Outcome Categories\n")
    report.append("| Category | Legal Basis | Description |")
    report.append("|----------|-------------|-------------|")
    report.append("| **Procedente** | Art. 487, I | Plaintiff wins fully |")
    report.append("| **Parcialmente Procedente** | Art. 487, I | Plaintiff wins partially |")
    report.append("| **Improcedente** | Art. 487, I | Plaintiff loses on merit |")
    report.append("| **Art. 485 Dismissal** | Art. 485, I-X | Procedural dismissal |")
    report.append("| **Settlement** | Art. 487, III | Agreement homologated |")
    report.append("| **Prescription** | Art. 487, II | Statute of limitations |")
    report.append("")

    report.append("### Grouped Metrics\n")
    report.append("| Group | Components |")
    report.append("|-------|------------|")
    report.append("| **Plaintiff Win** | Procedente + Parcialmente Procedente |")
    report.append("| **Plaintiff Lose** | Improcedente + Art. 485 |")
    report.append("| **Settlement** | Art. 487, III (Agreement homologated) |")
    report.append("| **Prescription/Decadence** | Art. 487, II (Statute of limitations / Decadência) |")
    report.append("")
    report.append("---\n")

    # Period-by-period results
    report.append("## Results by Period\n")

    for stats in all_stats:
        period = stats.get('period', 'Unknown')
        report.append(f"### {period}\n")
        report.append(f"- **Total sentences**: {stats['total_sentences']:,}")
        report.append(f"- **Classified**: {stats['classified_count']:,} ({stats['classified_pct']:.1f}%)")
        report.append("")

        if 'outcome_pcts' in stats:
            report.append("#### Outcome Distribution (% of classified)\n")
            report.append("| Outcome | Count | Percentage |")
            report.append("|---------|-------|------------|")

            for outcome in ['procedente', 'parcialmente_procedente', 'improcedente',
                           'art_485_dismissal', 'settlement', 'prescription']:
                count = stats['outcomes'].get(outcome, 0)
                pct = stats['outcome_pcts'].get(outcome, 0)
                report.append(f"| {outcome} | {count:,} | {pct:.1f}% |")
            report.append("")

            # Grouped metrics
            plaintiff_win = stats['category_pcts'].get('plaintiff_win', 0)
            plaintiff_lose = stats['category_pcts'].get('plaintiff_lose', 0)
            settlement_pct = stats['category_pcts'].get('settlement', 0)
            prescription_pct = stats['category_pcts'].get('prescription', 0)

            report.append("#### Grouped Metrics\n")
            report.append("| Group | Percentage |")
            report.append("|-------|------------|")
            report.append(f"| Plaintiff Win | {plaintiff_win:.1f}% |")
            report.append(f"| Plaintiff Lose | {plaintiff_lose:.1f}% |")
            report.append(f"| Settlement | {settlement_pct:.1f}% |")
            report.append(f"| Prescription/Decadence | {prescription_pct:.1f}% |")
            report.append("")

            # Odds Ratio calculation
            # Odds(win) = P(win) / P(not win)
            # Odds(lose) = P(lose) / P(not lose)
            # Odds Ratio = Odds(win) / Odds(lose)
            if plaintiff_win > 0 and plaintiff_win < 100 and plaintiff_lose > 0 and plaintiff_lose < 100:
                odds_win = plaintiff_win / (100 - plaintiff_win)
                odds_lose = plaintiff_lose / (100 - plaintiff_lose)
                odds_ratio = odds_win / odds_lose
                report.append(f"**Odds Ratio**: {odds_ratio:.2f}\n")

        # By tribunal
        if 'by_tribunal' in stats and len(stats['by_tribunal']) > 1:
            report.append("#### By Tribunal\n")
            report.append("| Tribunal | Classified | Plaintiff Win | Plaintiff Lose | Settlement | Prescr./Decad. | Odds Ratio |")
            report.append("|----------|------------|---------------|----------------|------------|----------------|------------|")

            for tribunal, trib_stats in sorted(stats['by_tribunal'].items()):
                win = trib_stats.get('plaintiff_win', 0)
                lose = trib_stats.get('plaintiff_lose', 0)
                settl = trib_stats.get('settlement', 0)
                presc = trib_stats.get('prescription', 0)
                odds = trib_stats.get('odds_ratio')
                odds_str = f"{odds:.2f}" if odds is not None else "N/A"
                report.append(f"| {tribunal} | {trib_stats['count']:,} | {win:.1f}% | {lose:.1f}% | {settl:.1f}% | {presc:.1f}% | {odds_str} |")
            report.append("")

        # By vara
        if 'by_vara' in stats and len(stats['by_vara']) > 0:
            report.append("#### By Vara\n")
            report.append("| Tribunal | Vara | Classified | Plaintiff Win | Plaintiff Lose | Settlement | Prescr./Decad. | Odds Ratio |")
            report.append("|----------|------|------------|---------------|----------------|------------|----------------|------------|")

            # Sort by tribunal, then by classified count descending
            sorted_varas = sorted(
                stats['by_vara'].items(),
                key=lambda x: (x[0][0], -x[1]['count'])
            )

            for (tribunal, vara), vara_stats in sorted_varas:
                if vara_stats['count'] < 50:  # Skip varas with very few sentences
                    continue
                win = vara_stats.get('plaintiff_win', 0)
                lose = vara_stats.get('plaintiff_lose', 0)
                settl = vara_stats.get('settlement', 0)
                presc = vara_stats.get('prescription', 0)
                odds = vara_stats.get('odds_ratio')
                odds_str = f"{odds:.2f}" if odds is not None else "N/A"
                vara_short = vara[:30] + "..." if len(vara) > 30 else vara
                report.append(f"| {tribunal} | {vara_short} | {vara_stats['count']:,} | {win:.1f}% | {lose:.1f}% | {settl:.1f}% | {presc:.1f}% | {odds_str} |")
            report.append("")

        report.append("---\n")

    # Results by Tribunal - Individual tribunal analysis
    # Collect all tribunals across all periods
    all_tribunals = set()
    for stats in all_stats:
        if 'by_tribunal' in stats:
            all_tribunals.update(stats['by_tribunal'].keys())

    if len(all_tribunals) > 0:
        report.append("## Results by Tribunal\n")

        for tribunal in sorted(all_tribunals):
            report.append(f"### {tribunal}\n")

            # Collect data for this tribunal across all periods
            tribunal_periods = []
            for stats in all_stats:
                period = stats.get('period', 'Unknown')
                if 'by_tribunal' in stats and tribunal in stats['by_tribunal']:
                    trib_stats = stats['by_tribunal'][tribunal]
                    tribunal_periods.append((period, trib_stats))

            if not tribunal_periods:
                report.append("*No classified data available for this tribunal.*\n")
                continue

            # Summary table across periods
            report.append("#### Outcome Distribution by Period\n")
            report.append("| Period | Classified | Procedente | Parc. Proc. | Improcedente | Art. 485 | Settlement | Prescription |")
            report.append("|--------|------------|------------|-------------|--------------|----------|------------|--------------|")

            for period, trib_stats in tribunal_periods:
                count = trib_stats['count']
                pcts = trib_stats['outcome_pcts']
                report.append(
                    f"| {period} | {count:,} | "
                    f"{pcts.get('procedente', 0):.1f}% | "
                    f"{pcts.get('parcialmente_procedente', 0):.1f}% | "
                    f"{pcts.get('improcedente', 0):.1f}% | "
                    f"{pcts.get('art_485_dismissal', 0):.1f}% | "
                    f"{pcts.get('settlement', 0):.1f}% | "
                    f"{pcts.get('prescription', 0):.1f}% |"
                )
            report.append("")

            # Grouped metrics table
            report.append("#### Grouped Metrics by Period\n")
            report.append("| Period | Plaintiff Win | Plaintiff Lose | Settlement | Prescr./Decad. | Odds Ratio |")
            report.append("|--------|---------------|----------------|------------|----------------|------------|")

            for period, trib_stats in tribunal_periods:
                win = trib_stats.get('plaintiff_win', 0)
                lose = trib_stats.get('plaintiff_lose', 0)
                settl = trib_stats.get('settlement', 0)
                presc = trib_stats.get('prescription', 0)
                odds = trib_stats.get('odds_ratio')
                odds_str = f"{odds:.2f}" if odds is not None else "N/A"
                report.append(f"| {period} | {win:.1f}% | {lose:.1f}% | {settl:.1f}% | {presc:.1f}% | {odds_str} |")
            report.append("")

            # Varas for this tribunal (from latest period with data)
            latest_varas = None
            latest_period = None
            for stats in reversed(all_stats):
                if 'by_vara' in stats:
                    tribunal_varas = {
                        (t, v): vs for (t, v), vs in stats['by_vara'].items()
                        if t == tribunal and vs['count'] >= 50
                    }
                    if tribunal_varas:
                        latest_varas = tribunal_varas
                        latest_period = stats.get('period', 'Unknown')
                        break

            if latest_varas:
                report.append(f"#### Varas (Period: {latest_period})\n")
                report.append("| Vara | Classified | Plaintiff Win | Plaintiff Lose | Settlement | Prescr./Decad. | Odds Ratio |")
                report.append("|------|------------|---------------|----------------|------------|----------------|------------|")

                sorted_varas = sorted(latest_varas.items(), key=lambda x: -x[1]['count'])
                for (_, vara), vara_stats in sorted_varas:
                    win = vara_stats.get('plaintiff_win', 0)
                    lose = vara_stats.get('plaintiff_lose', 0)
                    settl = vara_stats.get('settlement', 0)
                    presc = vara_stats.get('prescription', 0)
                    odds = vara_stats.get('odds_ratio')
                    odds_str = f"{odds:.2f}" if odds is not None else "N/A"
                    vara_short = vara[:35] + "..." if len(vara) > 35 else vara
                    report.append(f"| {vara_short} | {vara_stats['count']:,} | {win:.1f}% | {lose:.1f}% | {settl:.1f}% | {presc:.1f}% | {odds_str} |")
                report.append("")

            report.append("---\n")

    # Trend analysis if multiple periods
    if len(all_stats) >= 2:
        report.append("## Trend Analysis\n")
        report.append("| Period | Plaintiff Win | Plaintiff Lose | Settlement | Prescr./Decad. | Odds Ratio |")
        report.append("|--------|---------------|----------------|------------|----------------|------------|")

        for stats in all_stats:
            period = stats.get('period', 'Unknown')
            if 'category_pcts' in stats:
                win = stats['category_pcts'].get('plaintiff_win', 0)
                lose = stats['category_pcts'].get('plaintiff_lose', 0)
                settl = stats['category_pcts'].get('settlement', 0)
                presc = stats['category_pcts'].get('prescription', 0)
                # Odds Ratio = [P(win)/(1-P(win))] / [P(lose)/(1-P(lose))]
                if win > 0 and win < 100 and lose > 0 and lose < 100:
                    odds_win = win / (100 - win)
                    odds_lose = lose / (100 - lose)
                    odds_ratio = odds_win / odds_lose
                else:
                    odds_ratio = 0
                report.append(f"| {period} | {win:.1f}% | {lose:.1f}% | {settl:.1f}% | {presc:.1f}% | {odds_ratio:.2f} |")
        report.append("")
        report.append("---\n")

    # Vara rankings (using latest period with sufficient data)
    latest_stats = None
    for stats in reversed(all_stats):
        if 'by_vara' in stats and len(stats['by_vara']) > 0:
            latest_stats = stats
            break

    if latest_stats:
        report.append("## Vara Rankings\n")
        report.append(f"*Based on period: {latest_stats.get('period', 'Unknown')}*\n")

        # Filter varas with at least 100 classified sentences and valid odds ratio
        valid_varas = [
            ((tribunal, vara), vara_stats)
            for (tribunal, vara), vara_stats in latest_stats['by_vara'].items()
            if vara_stats['count'] >= 100 and vara_stats.get('odds_ratio') is not None
        ]

        if valid_varas:
            # Sort by odds ratio
            sorted_by_odds = sorted(valid_varas, key=lambda x: x[1]['odds_ratio'], reverse=True)

            # Top 10 best for plaintiffs
            report.append("### Top 10 - Highest Plaintiff Success (Odds Ratio)\n")
            report.append("| Rank | Tribunal | Vara | Classified | Plaintiff Win | Plaintiff Lose | Odds Ratio |")
            report.append("|------|----------|------|------------|---------------|----------------|------------|")

            for rank, ((tribunal, vara), vara_stats) in enumerate(sorted_by_odds[:10], 1):
                win = vara_stats.get('plaintiff_win', 0)
                lose = vara_stats.get('plaintiff_lose', 0)
                odds = vara_stats.get('odds_ratio', 0)
                vara_short = vara[:25] + "..." if len(vara) > 25 else vara
                report.append(f"| {rank} | {tribunal} | {vara_short} | {vara_stats['count']:,} | {win:.1f}% | {lose:.1f}% | {odds:.2f} |")
            report.append("")

            # Bottom 10 worst for plaintiffs
            report.append("### Bottom 10 - Lowest Plaintiff Success (Odds Ratio)\n")
            report.append("| Rank | Tribunal | Vara | Classified | Plaintiff Win | Plaintiff Lose | Odds Ratio |")
            report.append("|------|----------|------|------------|---------------|----------------|------------|")

            for rank, ((tribunal, vara), vara_stats) in enumerate(sorted_by_odds[-10:], 1):
                win = vara_stats.get('plaintiff_win', 0)
                lose = vara_stats.get('plaintiff_lose', 0)
                odds = vara_stats.get('odds_ratio', 0)
                vara_short = vara[:25] + "..." if len(vara) > 25 else vara
                report.append(f"| {rank} | {tribunal} | {vara_short} | {vara_stats['count']:,} | {win:.1f}% | {lose:.1f}% | {odds:.2f} |")
            report.append("")

            # Highest rejection rate (Art. 485)
            sorted_by_dismissal = sorted(
                valid_varas,
                key=lambda x: x[1]['outcome_pcts'].get('art_485_dismissal', 0),
                reverse=True
            )

            report.append("### Top 10 - Highest Procedural Dismissal Rate (Art. 485)\n")
            report.append("| Rank | Tribunal | Vara | Classified | Art. 485 Rate | Improcedente |")
            report.append("|------|----------|------|------------|---------------|--------------|")

            for rank, ((tribunal, vara), vara_stats) in enumerate(sorted_by_dismissal[:10], 1):
                art485 = vara_stats['outcome_pcts'].get('art_485_dismissal', 0)
                impr = vara_stats['outcome_pcts'].get('improcedente', 0)
                vara_short = vara[:25] + "..." if len(vara) > 25 else vara
                report.append(f"| {rank} | {tribunal} | {vara_short} | {vara_stats['count']:,} | {art485:.1f}% | {impr:.1f}% |")
            report.append("")

            # Highest settlement rate
            sorted_by_settlement = sorted(
                valid_varas,
                key=lambda x: x[1]['outcome_pcts'].get('settlement', 0),
                reverse=True
            )

            report.append("### Top 10 - Highest Settlement Rate\n")
            report.append("| Rank | Tribunal | Vara | Classified | Settlement Rate |")
            report.append("|------|----------|------|------------|-----------------|")

            for rank, ((tribunal, vara), vara_stats) in enumerate(sorted_by_settlement[:10], 1):
                settl = vara_stats['outcome_pcts'].get('settlement', 0)
                vara_short = vara[:25] + "..." if len(vara) > 25 else vara
                report.append(f"| {rank} | {tribunal} | {vara_short} | {vara_stats['count']:,} | {settl:.1f}% |")
            report.append("")

    # Write report
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(report))

    print(f"  Report saved: {output_path}")


# =============================================================================
# MAIN
# =============================================================================

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    print("=" * 70)
    print("DETERMINISTIC SENTENCE ANALYSIS")
    print("=" * 70)

    all_classified = []
    all_unclassified = []
    all_stats = []

    for input_files, period in INPUT_FILES:
        print(f"\n{'='*50}")
        print(f"Processing: {period}")
        print(f"{'='*50}")

        classified_df, unclassified_df = analyze_sentences(input_files, period)

        if len(classified_df) == 0 and len(unclassified_df) == 0:
            print(f"  WARNING: No data found for period {period}")
            continue

        # Save period-specific files
        classified_path = os.path.join(OUTPUT_DIR, f"analyzed_sentences_{period}.csv")
        unclassified_path = os.path.join(OUTPUT_DIR, f"unclassified_sentences_{period}.csv")

        classified_df.to_csv(classified_path, index=False)
        unclassified_df.to_csv(unclassified_path, index=False)

        # Generate type quantity CSV for this period
        type_quantity_path = os.path.join(OUTPUT_DIR, f"analyzed_sentences_type_quantity_{period}.csv")
        generate_type_quantity_csv(classified_df, type_quantity_path)

        print(f"  Saved: {classified_path}")
        print(f"  Saved: {unclassified_path}")

        # Generate statistics
        total = len(classified_df) + len(unclassified_df)
        stats = generate_statistics(classified_df, total)
        stats['period'] = period
        all_stats.append(stats)

        all_classified.append(classified_df)
        all_unclassified.append(unclassified_df)

    # Generate combined files
    if all_classified:
        combined_classified = pd.concat(all_classified, ignore_index=True)
        combined_unclassified = pd.concat(all_unclassified, ignore_index=True)

        combined_classified_path = os.path.join(OUTPUT_DIR, "analyzed_sentences_all.csv")
        combined_unclassified_path = os.path.join(OUTPUT_DIR, "unclassified_sentences_all.csv")

        combined_classified.to_csv(combined_classified_path, index=False)
        combined_unclassified.to_csv(combined_unclassified_path, index=False)

        # Generate combined type quantity CSV
        combined_type_quantity_path = os.path.join(OUTPUT_DIR, "analyzed_sentences_type_quantity_all.csv")
        generate_type_quantity_csv(combined_classified, combined_type_quantity_path)

        print(f"\n  Combined classified: {combined_classified_path}")
        print(f"  Combined unclassified: {combined_unclassified_path}")

    # Generate report
    report_path = os.path.join(OUTPUT_DIR, "KEY_FINDINGS.md")
    generate_report(all_stats, report_path)

    print(f"\n{'='*70}")
    print("ANALYSIS COMPLETE")
    print(f"{'='*70}")
    print(f"\nOutput files in: {OUTPUT_DIR}/")


if __name__ == "__main__":
    main()
