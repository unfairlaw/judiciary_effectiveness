#!/usr/bin/env python3
"""
Match varas from CSV to API orgao IDs - improved version.
"""

import csv
import json
import re
import unicodedata

def normalize(text: str) -> str:
    """Normalize text for comparison."""
    if not text:
        return ""
    text = unicodedata.normalize('NFKD', text).encode('ASCII', 'ignore').decode('ASCII')
    return text.lower().strip()

def extract_vara_number(text: str) -> str:
    """Extract the vara number from a name."""
    text = normalize(text)
    match = re.search(r'(\d+)\s*[aª]?\s*vara', text)
    if match:
        return match.group(1)
    return None

def match_tjal(vara_csv: str, orgaos: dict) -> tuple:
    """Match TJAL vara to API orgao - prioritize 'Capital' matches."""
    vara_num = extract_vara_number(vara_csv)
    vara_norm = normalize(vara_csv)
    
    if not vara_num:
        return None, None, "no_number"
    
    is_capital = 'capital' in vara_norm
    is_fazenda_municipal = 'fazenda municipal' in vara_norm
    is_fazenda_estadual = 'fazenda estadual' in vara_norm
    is_execucao_fiscal = 'execucao fiscal' in vara_norm
    is_familia = 'familia' in vara_norm
    is_sucessoes = 'sucessoes' in vara_norm
    is_agrarios = 'agrarios' in vara_norm or 'possessorias' in vara_norm
    
    best_match = None
    best_score = 0
    
    for id_o, nome in orgaos.items():
        api_num = extract_vara_number(nome)
        nome_norm = normalize(nome)
        
        if api_num != vara_num:
            continue
        
        score = 0
        
        # Capital matching
        api_is_capital = 'capital' in nome_norm
        if is_capital and api_is_capital:
            score += 100
        elif is_capital and not api_is_capital:
            continue  # Skip non-capital varas if we're looking for capital
        elif not is_capital and api_is_capital:
            continue  # Skip capital varas if we're not looking for capital
        
        # Type matching
        if is_fazenda_municipal and 'fazenda municipal' in nome_norm:
            score += 50
        elif is_fazenda_estadual and 'fazenda estadual' in nome_norm:
            score += 50
        elif is_execucao_fiscal and 'execucao fiscal' in nome_norm:
            score += 50
        elif is_familia and 'familia' in nome_norm:
            score += 50
        elif is_sucessoes and 'sucessoes' in nome_norm:
            score += 50
        elif is_agrarios and ('agrarios' in nome_norm or 'possessorias' in nome_norm):
            score += 50
        elif not any([is_fazenda_municipal, is_fazenda_estadual, is_execucao_fiscal, 
                      is_familia, is_sucessoes, is_agrarios]):
            # Plain cível
            if not any(['fazenda' in nome_norm, 'familia' in nome_norm, 
                       'sucessoes' in nome_norm, 'agrarios' in nome_norm]):
                score += 50
        
        # Bonus for exact "Vara Cível da Capital" pattern
        if 'vara civel da capital' in nome_norm:
            score += 20
        
        if score > best_score:
            best_score = score
            best_match = (id_o, nome)
    
    if best_match:
        return best_match[0], best_match[1], f"score_{best_score}"
    
    return None, None, "no_match"

def match_tjms(vara_csv: str, orgaos: dict) -> tuple:
    """Match TJMS vara to API orgao - match by number, prefer plain 'Vara Cível'."""
    vara_num = extract_vara_number(vara_csv)
    vara_norm = normalize(vara_csv)
    
    if not vara_num:
        return None, None, "no_number"
    
    best_match = None
    best_score = 0
    
    for id_o, nome in orgaos.items():
        api_num = extract_vara_number(nome)
        nome_norm = normalize(nome)
        
        if api_num != vara_num:
            continue
        
        # Must be a "Vara Cível" not "Juizado" or "Câmara"
        if 'juizado' in nome_norm or 'camara' in nome_norm:
            continue
        
        if 'vara civel' not in nome_norm and 'vara cível' not in nome_norm:
            continue
        
        score = 100
        
        # Prefer exact "Xª Vara Cível" over specialized ones
        if re.match(r'^\d+[aª]?\s*vara\s*c[ií]vel$', nome_norm):
            score += 50
        
        # Penalize if it has extra qualifiers
        if 'falencias' in nome_norm or 'recuperacoes' in nome_norm:
            score -= 20
        
        if score > best_score:
            best_score = score
            best_match = (id_o, nome)
    
    if best_match:
        return best_match[0], best_match[1], f"score_{best_score}"
    
    return None, None, "no_match"

def match_tjam(vara_csv: str, orgaos: dict) -> tuple:
    """Match TJAM vara to API orgao - look for 'Acidentes de Trabalho'."""
    vara_num = extract_vara_number(vara_csv)

    if not vara_num:
        return None, None, "no_number"

    for id_o, nome in orgaos.items():
        nome_norm = normalize(nome)
        if 'acidentes de trabalho' in nome_norm:
            api_num = extract_vara_number(nome)
            if api_num == vara_num:
                return id_o, nome, "exact"

    return None, None, "no_match"

# Configuration for generic tribunal matching
TRIBUNAL_CONFIG = {
    'TJPB': {'location': 'joao pessoa'},
}

def match_generic(vara_csv: str, orgaos: dict, tribunal: str) -> tuple:
    """Generic matcher for tribunals based on configuration."""
    config = TRIBUNAL_CONFIG.get(tribunal)
    if not config:
        return None, None, "unknown_tribunal"

    vara_num = extract_vara_number(vara_csv)
    vara_norm = normalize(vara_csv)

    if not vara_num:
        return None, None, "no_number"

    location = config.get('location')
    has_location = location and location in vara_norm if location else False

    best_match = None
    best_score = 0

    for id_o, nome in orgaos.items():
        api_num = extract_vara_number(nome)
        nome_norm = normalize(nome)

        if api_num != vara_num:
            continue

        # Must be a "Vara Cível" not "Juizado" or "Câmara"
        if 'juizado' in nome_norm or 'camara' in nome_norm:
            continue

        if 'vara civel' not in nome_norm:
            continue

        score = 100

        # Match location if configured
        if location:
            api_has_location = location in nome_norm
            if has_location and api_has_location:
                score += 50
            elif has_location and not api_has_location:
                continue
            elif not has_location and api_has_location:
                continue

        if score > best_score:
            best_score = score
            best_match = (id_o, nome)

    if best_match:
        return best_match[0], best_match[1], f"score_{best_score}"

    return None, None, "no_match"

def main():
    csv_input = "lista de órgãos julgadores - TJPB.csv"
    csv_output = "lista de órgãos julgadores - população with api ids-tjpb.csv"
    orgaos_complete_json = "orgaos_complete-TJPB.json"

    with open(orgaos_complete_json, 'r', encoding='utf-8') as f:
        all_orgaos = json.load(f)

    rows = []
    with open(csv_input, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)

    matched = 0
    unmatched = []

    print("="*80)
    print("MATCHING RESULTS (v2)")
    print("="*80)

    for row in rows:
        tribunal = row['tribunal'].strip()
        vara = row['vara'].strip()

        if not tribunal or not vara:
            row['id_comunica_api'] = ''
            row['nome_orgao_api'] = ''
            row['match_type'] = ''
            continue

        orgaos = all_orgaos.get(tribunal, {})

        if tribunal == 'TJAL':
            id_o, nome, match_type = match_tjal(vara, orgaos)
        elif tribunal == 'TJMS':
            id_o, nome, match_type = match_tjms(vara, orgaos)
        elif tribunal == 'TJAM':
            id_o, nome, match_type = match_tjam(vara, orgaos)
        elif tribunal in TRIBUNAL_CONFIG:
            id_o, nome, match_type = match_generic(vara, orgaos, tribunal)
        else:
            id_o, nome, match_type = None, None, "unknown_tribunal"
        
        if id_o:
            row['id_comunica_api'] = id_o
            row['nome_orgao_api'] = nome
            row['match_type'] = match_type
            matched += 1
            print(f"✓ {tribunal} | {vara}")
            print(f"  → {id_o}: {nome}")
        else:
            row['id_comunica_api'] = ''
            row['nome_orgao_api'] = ''
            row['match_type'] = match_type
            unmatched.append((tribunal, vara, match_type))
            print(f"✗ {tribunal} | {vara} ({match_type})")
    
    fieldnames = list(rows[0].keys())
    with open(csv_output, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    
    print("\n" + "="*80)
    print("SUMMARY")
    print("="*80)
    print(f"Total: {len(rows)}")
    print(f"Matched: {matched}")
    print(f"Unmatched: {len(unmatched)}")
    
    if unmatched:
        print("\nUnmatched varas (these don't exist in the API):")
        for tribunal, vara, reason in unmatched:
            print(f"  - {tribunal}: {vara}")
    
    print(f"\nOutput written to: {csv_output}")

if __name__ == "__main__":
    main()
