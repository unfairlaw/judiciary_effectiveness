#!/usr/bin/env python3
"""
Discover ALL unique idOrgao values from the API by extensive querying.
"""

import requests
import time
import json

def fetch_all_orgaos(tribunal: str) -> dict:
    """Fetch all unique idOrgao/nomeOrgao pairs by paginating through results."""
    orgaos = {}
    base_url = "https://comunicaapi.pje.jus.br/api/v1/comunicacao"
    
    # Use a full year date range
    params = {
        'siglaTribunal': tribunal,
        'dataDisponibilizacaoInicio': '2025-04-01',
        'dataDisponibilizacaoFim': '2025-12-31',
    }
    
    page = 1
    total_items = 0
    
    while True:
        params['pagina'] = page
        
        try:
            print(f"  Page {page}...", end=" ", flush=True)
            response = requests.get(base_url, params=params, timeout=60)
            
            if response.status_code == 429:
                print("Rate limited, waiting 60s...")
                time.sleep(60)
                response = requests.get(base_url, params=params, timeout=60)
            
            response.raise_for_status()
            data = response.json()
            
            count = data.get('count', 0)
            items = data.get('items', [])
            
            if page == 1:
                print(f"Total available: {count}")
            else:
                print(f"Got {len(items)} items")
            
            if not items:
                break
            
            total_items += len(items)
            
            for item in items:
                id_orgao = item.get('idOrgao')
                nome_orgao = item.get('nomeOrgao')
                if id_orgao and nome_orgao and id_orgao not in orgaos:
                    orgaos[id_orgao] = nome_orgao
            
            # Check if we've seen all items (API limit is 10000)
            if total_items >= min(count, 10000):
                break
            
            page += 1
            time.sleep(0.3)  # Be nice to the API
            
        except Exception as e:
            print(f"Error: {e}")
            break
    
    return orgaos

def main():
    tribunals = ['TJPB']
    all_orgaos = {}
    
    for tribunal in tribunals:
        print(f"\n{'='*60}")
        print(f"Fetching all órgãos for {tribunal}...")
        print('='*60)
        
        orgaos = fetch_all_orgaos(tribunal)
        all_orgaos[tribunal] = orgaos
        
        print(f"\nFound {len(orgaos)} unique órgãos for {tribunal}:")
        for id_orgao, nome in sorted(orgaos.items(), key=lambda x: x[1]):
            print(f"  {id_orgao}: {nome}")
    
    # Save to JSON
    with open("orgaos_complete-TJPB.json", 'w', encoding='utf-8') as f:
        json_data = {t: {str(k): v for k, v in orgs.items()} for t, orgs in all_orgaos.items()}
        json.dump(json_data, f, indent=2, ensure_ascii=False)
    
    print(f"\nSaved to orgaos_complete-TJPB.json")

if __name__ == "__main__":
    main()
