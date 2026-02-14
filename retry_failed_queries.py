#!/usr/bin/env python3
"""
Retry script for failed API queries.

This script resumes failed API calls identified from comunicacao_api.log.
It continues fetching from the page where the failure occurred.

Failed queries identified:
1. TJMS - orgaoId=36642 - 2025-06-01 to 2025-08-31 - Failed at page 26
2. TJMS - orgaoId=36537 - 2024-12-01 to 2025-02-28 - Failed at page 83
3. TJAL - orgaoId=61555 - 2025-06-01 to 2025-08-31 - Failed at page 2
4. TJRR - orgaoId=61853 - 2024-11-01 to 2025-02-28 - Failed at page 1 (NoneType error)
5. TJRR - orgaoId=61844 - 2024-11-01 to 2025-02-28 - Failed at page 1 (NoneType error)
6. TJRR - orgaoId=61842 - 2024-11-01 to 2025-02-28 - Failed at page 1 (NoneType error)
7. TJRR - orgaoId=61842 - 2024-11-01 to 2025-02-28 - Failed at page 1 (NoneType error, duplicate vara)
"""

import requests
import time
import logging
import csv
import os
import tempfile
import shutil
from datetime import datetime
from typing import Dict, Any, List, Optional


class RetryAPIClient:
    """Minimal API client for retrying failed queries."""

    BASE_URL = "https://comunicaapi.pje.jus.br"
    ENDPOINT = "/api/v1/comunicacao"
    RETRY_WAIT_SECONDS = 60
    MAX_RETRIES = 5

    def __init__(self, log_file: str = "retry_api.log"):
        self.setup_logging(log_file)

    def setup_logging(self, log_file: str):
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_file),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)

    def get_comunicacao(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Make a single API request with retry logic."""
        url = f"{self.BASE_URL}{self.ENDPOINT}"

        for attempt in range(self.MAX_RETRIES):
            try:
                self.logger.info(f"Querying {url} with params: {params}")
                response = requests.get(url, params=params, timeout=60)

                if response.status_code == 429:
                    self.logger.warning(f"Rate limit exceeded. Waiting {self.RETRY_WAIT_SECONDS}s... (attempt {attempt + 1}/{self.MAX_RETRIES})")
                    time.sleep(self.RETRY_WAIT_SECONDS)
                    continue

                if response.status_code == 502:
                    wait_time = self.RETRY_WAIT_SECONDS * (attempt + 1)  # Progressive backoff
                    self.logger.warning(f"502 Bad Gateway. Waiting {wait_time}s... (attempt {attempt + 1}/{self.MAX_RETRIES})")
                    time.sleep(wait_time)
                    continue

                response.raise_for_status()
                data = response.json()
                self.logger.info(f"Success: received {data.get('count', 0)} items")
                return data

            except requests.exceptions.RequestException as e:
                self.logger.error(f"Request failed (attempt {attempt + 1}/{self.MAX_RETRIES}): {e}")
                if attempt < self.MAX_RETRIES - 1:
                    wait_time = self.RETRY_WAIT_SECONDS * (attempt + 1)
                    self.logger.info(f"Waiting {wait_time}s before retry...")
                    time.sleep(wait_time)
                else:
                    raise

        raise requests.exceptions.RequestException(f"Max retries ({self.MAX_RETRIES}) exceeded")

    def fetch_remaining_pages(self, params: Dict[str, Any], start_page: int,
                              items_per_page: int = 100, max_items: int = 10000) -> List[Dict[str, Any]]:
        """
        Fetch remaining pages starting from start_page.

        Args:
            params: Base query parameters (without pagination)
            start_page: Page number to start from (1-indexed)
            items_per_page: Items per page
            max_items: Maximum total items (API limit)

        Returns:
            List of all items from start_page onwards
        """
        all_items = []
        page = start_page
        total_count = None
        items_already_fetched = (start_page - 1) * items_per_page

        while True:
            paginated_params = params.copy()
            paginated_params['pagina'] = page
            paginated_params['itensPorPagina'] = items_per_page

            response = self.get_comunicacao(paginated_params)

            if total_count is None:
                total_count = response.get('count', 0)
                self.logger.info(f"Total items available: {total_count}")

            items = response.get('items', [])
            all_items.extend(items)

            self.logger.info(f"Page {page}: fetched {len(items)} items (total so far: {len(all_items)})")

            # Check stopping conditions
            if len(items) < items_per_page:
                self.logger.info("Last page reached (fewer items than requested)")
                break

            total_fetched_including_previous = items_already_fetched + len(all_items)
            if total_fetched_including_previous >= min(total_count, max_items):
                self.logger.info(f"Reached limit ({total_fetched_including_previous}/{min(total_count, max_items)})")
                break

            page += 1
            # Small delay between pages to be nice to the API
            time.sleep(0.5)

        return all_items

    def _flatten_item_to_row(self, item: Dict[str, Any], tribunal: str, orgao_id: int,
                             vara: str, date_range: str) -> Dict[str, Any]:
        """Flatten an API response item to a CSV row."""
        advogados = item.get('destinatarioadvogados') or []
        advogados_str = '; '.join([
            f"{adv.get('advogado', {}).get('nome', '')} (OAB: {adv.get('advogado', {}).get('numero_oab', '')}/{adv.get('advogado', {}).get('uf_oab', '')})"
            for adv in advogados if adv and adv.get('advogado')
        ])

        destinatarios = item.get('destinatarios') or []
        destinatarios_str = '; '.join([
            f"{d.get('nome', '')} ({d.get('polo', '')})"
            for d in destinatarios if isinstance(d, dict)
        ]) if destinatarios else ''

        return {
            'tribunal': tribunal,
            'orgao_id': orgao_id,
            'vara': vara,
            'date_range': date_range,
            'id': item.get('id'),
            'numero_processo': item.get('numero_processo'),
            'numeroprocessocommascara': item.get('numeroprocessocommascara'),
            'data_disponibilizacao': item.get('data_disponibilizacao'),
            'datadisponibilizacao': item.get('datadisponibilizacao'),
            'siglaTribunal': item.get('siglaTribunal'),
            'tipoComunicacao': item.get('tipoComunicacao'),
            'nomeOrgao': item.get('nomeOrgao'),
            'texto': item.get('texto'),
            'meio': item.get('meio'),
            'meiocompleto': item.get('meiocompleto'),
            'link': item.get('link'),
            'tipoDocumento': item.get('tipoDocumento'),
            'nomeClasse': item.get('nomeClasse'),
            'codigoClasse': item.get('codigoClasse'),
            'numeroComunicacao': item.get('numeroComunicacao'),
            'ativo': item.get('ativo'),
            'hash': item.get('hash'),
            'destinatarios': destinatarios_str,
            'advogados': advogados_str,
            'query_timestamp': datetime.now().isoformat()
        }

    def _safe_append_csv(self, filepath: str, rows: List[Dict[str, Any]], fieldnames: List[str]):
        """Safely append rows to CSV file using atomic write pattern."""
        if not rows:
            return

        dir_path = os.path.dirname(filepath) or '.'
        fd, temp_path = tempfile.mkstemp(suffix='.csv', dir=dir_path)

        try:
            # Copy existing content and append
            shutil.copy2(filepath, temp_path)
            with open(temp_path, 'a', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
                for row in rows:
                    writer.writerow(row)

            shutil.move(temp_path, filepath)
            self.logger.info(f"Appended {len(rows)} rows to {filepath}")

        except Exception as e:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise e
        finally:
            try:
                os.close(fd)
            except OSError:
                pass


# Define the failed queries to retry
FAILED_QUERIES = [
    #{
    #    'tribunal': 'TJMS',
    #    'orgao_id': 36642,
    #    'vara': 'CAMPO GRANDE - 11ª VARA CÍVEL',
    #    'start_date': '2025-06-01',
    #    'end_date': '2025-08-31',
    #    'start_page': 26,
    #    'output_file': 'output/comunicacoes_tjms.csv'
    #},
    #{
    #    'tribunal': 'TJMS',
    #    'orgao_id': 36537,
    #    'vara': 'CAMPO GRANDE - 2ª VARA CÍVEL',
    #    'start_date': '2024-12-01',
    #    'end_date': '2025-02-28',
    #    'start_page': 83,
    #    'output_file': 'output/comunicacoes_tjms.csv'
    ##},
    #{
    #    'tribunal': 'TJAL',
    #    'orgao_id': 61555,
    #    'vara': '27ª VARA CÍVEL DA CAPITAL / FAMÍLIA',
    #    'start_date': '2025-06-01',
    #    'end_date': '2025-08-31',
    #    'start_page': 2,
    #    'output_file': 'output/comunicacoes_tjal.csv'
    #},
    {
        'tribunal': 'TJPB',
        'orgao_id': 12104,
        'vara': '11ª VARA CÍVEL DA CAPITAL',
        'start_date': '2024-11-01',
        'end_date': '2025-02-28',
        'start_page': 27,
        'output_file': 'output/2024-2025/comunicacoes_tjpb.csv'
    },
    #{
    #    'tribunal': 'TJRR',
    #    'orgao_id': 61853,
    #    'vara': '1ª VARA CÍVEL',
    #    'start_date': '2024-11-01',
    #    'end_date': '2025-02-28',
    #    'start_page': 1,
    #    'output_file': 'output/comunicacoes_tjrr.csv'
    #},
    #{
    #    'tribunal': 'TJRR',
    #    'orgao_id': 61844,
    #    'vara': '4ª VARA CÍVEL',
    #    'start_date': '2024-11-01',
    #    'end_date': '2025-02-28',
    #    'start_page': 1,
    #    'output_file': 'output/comunicacoes_tjrr.csv'
    #},
    #{
    #    'tribunal': 'TJRR',
    #    'orgao_id': 61842,
    #    'vara': '6ª VARA CÍVEL - EXECUÇÃO CÍVEL',
    #    'start_date': '2024-11-01',
    #    'end_date': '2025-02-28',
    #    'start_page': 1,
    #    'output_file': 'output/comunicacoes_tjrr.csv'
    #},
    #{
    #    'tribunal': 'TJRR',
    #    'orgao_id': 61842,
    #    'vara': '6VARA CÍVEL - EXECUÇÃO CÍVEL',
    #    'start_date': '2024-11-01',
    #    'end_date': '2025-02-28',
    #    'start_page': 1,
    #    'output_file': 'output/comunicacoes_tjrr.csv'
    #},
]

# CSV fieldnames (matching the original schema)
FIELDNAMES = [
    'tribunal', 'orgao_id', 'vara', 'date_range', 'id', 'numero_processo',
    'numeroprocessocommascara', 'data_disponibilizacao', 'datadisponibilizacao',
    'siglaTribunal', 'tipoComunicacao', 'nomeOrgao', 'texto', 'meio', 'meiocompleto',
    'link', 'tipoDocumento', 'nomeClasse', 'codigoClasse', 'numeroComunicacao',
    'ativo', 'hash', 'destinatarios', 'advogados', 'query_timestamp'
]


def main():
    """Retry failed API queries and append results to existing CSV files."""
    print("=" * 60)
    print("RETRY FAILED QUERIES")
    print("=" * 60)
    print(f"Number of failed queries to retry: {len(FAILED_QUERIES)}")
    print()

    client = RetryAPIClient(log_file="retry_api.log")

    total_items_retrieved = 0
    successful_retries = 0
    failed_retries = 0

    for i, query in enumerate(FAILED_QUERIES, 1):
        print(f"\n[{i}/{len(FAILED_QUERIES)}] Retrying: {query['tribunal']} - {query['orgao_id']} ({query['vara']})")
        print(f"  Date range: {query['start_date']} to {query['end_date']}")
        print(f"  Starting from page: {query['start_page']}")
        print(f"  Output file: {query['output_file']}")
        print("-" * 40)

        params = {
            'siglaTribunal': query['tribunal'],
            'orgaoId': query['orgao_id'],
            'meio': 'D',
            'dataDisponibilizacaoInicio': query['start_date'],
            'dataDisponibilizacaoFim': query['end_date'],
        }

        date_range_str = f"{query['start_date']}_{query['end_date']}"

        try:
            items = client.fetch_remaining_pages(params, start_page=query['start_page'])

            if items:
                # Convert to CSV rows
                rows = [
                    client._flatten_item_to_row(item, query['tribunal'], query['orgao_id'],
                                                query['vara'], date_range_str)
                    for item in items
                ]

                # Append to existing CSV
                client._safe_append_csv(query['output_file'], rows, FIELDNAMES)

                print(f"  SUCCESS: Retrieved {len(items)} additional items")
                total_items_retrieved += len(items)
                successful_retries += 1
            else:
                print(f"  SUCCESS: No additional items to retrieve")
                successful_retries += 1

        except Exception as e:
            print(f"  FAILED: {e}")
            client.logger.error(f"Failed to retry query: {e}")
            failed_retries += 1

    # Final summary
    print("\n" + "=" * 60)
    print("RETRY SUMMARY")
    print("=" * 60)
    print(f"Successful retries: {successful_retries}/{len(FAILED_QUERIES)}")
    print(f"Failed retries: {failed_retries}/{len(FAILED_QUERIES)}")
    print(f"Total items retrieved: {total_items_retrieved}")
    print("=" * 60)


if __name__ == "__main__":
    main()
