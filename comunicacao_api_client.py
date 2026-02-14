#!/usr/bin/env python3
"""
API Client for querying /api/v1/comunicacao endpoint.

Rate limiting is controlled by response headers (x-ratelimit-limit, x-ratelimit-remaining).
On 429 errors, the client waits 60 seconds before retrying.

API constraints:
- Required: at least one of siglaTribunal, texto, nomeParte, nomeAdvogado,
  numeroOab, numeroProcesso, or itensPorPagina <= 5
- Results limited to 10,000 for text/OAB searches, date ranges, or process number queries
"""

import requests
import time
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
import json
import os
import csv
import tempfile
import shutil
from collections import defaultdict


class ComunicacaoAPIClient:
    """
    Client for querying the Comunicação API with rate limiting.

    Rate limiting is controlled by response headers:
    - x-ratelimit-limit: request window size
    - x-ratelimit-remaining: remaining requests in current window

    On 429 error, wait 1 minute before retrying.

    Required: At least one of siglaTribunal, texto, nomeParte, nomeAdvogado,
    numeroOab, numeroProcesso, or itensPorPagina <= 5.

    Results are limited to 10,000 for queries with:
    - text/OAB fields
    - itensPorPagina <= 5
    - different start/end dates
    - process number searches
    """

    BASE_URL = "https://comunicaapi.pje.jus.br"
    ENDPOINT = "/api/v1/comunicacao"
    RETRY_WAIT_SECONDS = 60  # Wait time after 429 error

    def __init__(self, log_file: str = "api_calls.log"):
        """
        Initialize the API client.

        Args:
            log_file: Path to the log file for recording API calls
        """
        self.ratelimit_remaining: Optional[int] = None
        self.ratelimit_limit: Optional[int] = None
        self.setup_logging(log_file)

    def setup_logging(self, log_file: str):
        """Configure logging to both file and console."""
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_file),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)

    def _update_ratelimit_from_headers(self, headers: Dict[str, str]):
        """Update rate limit tracking from response headers."""
        if 'x-ratelimit-limit' in headers:
            self.ratelimit_limit = int(headers['x-ratelimit-limit'])
        if 'x-ratelimit-remaining' in headers:
            self.ratelimit_remaining = int(headers['x-ratelimit-remaining'])
            self.logger.debug(f"Rate limit: {self.ratelimit_remaining}/{self.ratelimit_limit} remaining")

    def _handle_rate_limit_exceeded(self):
        """Wait and retry after receiving a 429 error."""
        self.logger.warning(f"Rate limit exceeded (429). Waiting {self.RETRY_WAIT_SECONDS} seconds...")
        time.sleep(self.RETRY_WAIT_SECONDS)

    def get_ratelimit_status(self) -> Dict[str, Optional[int]]:
        """
        Get current rate limit status from last request.

        Returns:
            Dict with 'limit' and 'remaining' keys (None if no request made yet)
        """
        return {
            'limit': self.ratelimit_limit,
            'remaining': self.ratelimit_remaining
        }

    def get_comunicacao(self, params: Optional[Dict[str, Any]] = None, max_retries: int = 3) -> Dict[str, Any]:
        """
        Query the /api/v1/comunicacao endpoint with GET request.

        Args:
            params: Dictionary of query parameters. Available parameters:
                - siglaTribunal: Court acronym (e.g., 'TJMS', 'TRT1')
                - dataDisponibilizacaoInicio: Start date (YYYY-MM-DD)
                - dataDisponibilizacaoFim: End date (YYYY-MM-DD)
                - orgaoId: Organ ID
                - meio: Communication medium (e.g., 'D' for Diário)
                - texto: Text search
                - nomeParte: Party name
                - nomeAdvogado: Lawyer name
                - numeroOab: OAB number
                - numeroProcesso: Process number
                - itensPorPagina: Items per page (default varies, max results may be 10000)
                - pagina: Page number
            max_retries: Number of retries on 429 rate limit errors

        Returns:
            Response data with structure:
            {
                "status": str,
                "message": str,
                "count": int,
                "items": [...]
            }

        Raises:
            requests.exceptions.RequestException: If the request fails after retries
        """
        url = f"{self.BASE_URL}{self.ENDPOINT}"

        for attempt in range(max_retries + 1):
            try:
                self.logger.info(f"Querying {url} with params: {params}")

                response = requests.get(url, params=params, timeout=30)

                # Update rate limit tracking from headers
                self._update_ratelimit_from_headers(response.headers)

                # Handle rate limit exceeded
                if response.status_code == 429:
                    if attempt < max_retries:
                        self._handle_rate_limit_exceeded()
                        continue
                    else:
                        self.logger.error("Max retries exceeded for rate limiting")
                        response.raise_for_status()

                response.raise_for_status()

                data = response.json()
                self.logger.info(f"Success: received {data.get('count', 0)} items")

                return data

            except requests.exceptions.HTTPError as e:
                if e.response is not None and e.response.status_code == 429 and attempt < max_retries:
                    self._handle_rate_limit_exceeded()
                    continue
                self.logger.error(f"HTTP Error: {e}")
                self.logger.error(f"Response: {e.response.text if e.response else 'No response'}")
                raise
            except requests.exceptions.RequestException as e:
                self.logger.error(f"Request failed: {e}")
                raise
            except json.JSONDecodeError as e:
                self.logger.error(f"Failed to parse JSON response: {e}")
                raise

        raise requests.exceptions.RequestException("Max retries exceeded")

    def get_comunicacao_all_pages(self, params: Optional[Dict[str, Any]] = None,
                                   items_per_page: int = 100,
                                   max_items: int = 10000) -> Dict[str, Any]:
        """
        Query the API and fetch ALL pages of results.

        Args:
            params: Base query parameters (without pagination)
            items_per_page: Number of items per page (default 100)
            max_items: Maximum total items to fetch (API limit is 10000)

        Returns:
            Combined response with all items:
            {
                "status": str,
                "message": str,
                "count": int,  # Total available
                "items": [...]  # All fetched items
            }
        """
        if params is None:
            params = {}

        all_items = []
        page = 1
        total_count = None

        while True:
            # Add pagination params
            paginated_params = params.copy()
            paginated_params['pagina'] = page
            paginated_params['itensPorPagina'] = items_per_page

            response = self.get_comunicacao(paginated_params)

            if total_count is None:
                total_count = response.get('count', 0)

            items = response.get('items', [])
            all_items.extend(items)

            # Check if we've fetched all items or hit the limit
            if len(items) < items_per_page:
                # Last page (fewer items than requested)
                break
            if len(all_items) >= min(total_count, max_items):
                # Reached total count or max limit
                break

            page += 1
            self.logger.debug(f"Fetched page {page - 1}, total items so far: {len(all_items)}/{total_count}")

        self.logger.info(f"Fetched {len(all_items)}/{total_count} items across {page} pages")

        return {
            'status': 'success',
            'message': 'Sucesso',
            'count': total_count,
            'items': all_items
        }

    def query_multiple(self, params_list: List[Dict[str, Any]],
                      save_to_file: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Query the API multiple times with different parameters.
        Handles 429 rate limit errors with automatic retry after 60 seconds.

        Args:
            params_list: List of parameter dictionaries
            save_to_file: Optional file path to save results as JSON

        Returns:
            List of response data dictionaries
        """
        results = []
        total = len(params_list)

        self.logger.info(f"Starting batch query: {total} requests")

        for i, params in enumerate(params_list, 1):
            self.logger.info(f"Request {i}/{total}")

            try:
                data = self.get_comunicacao(params)
                results.append({
                    'params': params,
                    'response': data,
                    'timestamp': datetime.now().isoformat(),
                    'success': True
                })
            except Exception as e:
                self.logger.error(f"Failed to process request {i}: {e}")
                results.append({
                    'params': params,
                    'error': str(e),
                    'timestamp': datetime.now().isoformat(),
                    'success': False
                })

        if save_to_file:
            with open(save_to_file, 'w', encoding='utf-8') as f:
                json.dump(results, f, indent=2, ensure_ascii=False)
            self.logger.info(f"Results saved to {save_to_file}")

        return results

    def extract_processes(self, response: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extract process information from API response.

        Args:
            response: API response dictionary

        Returns:
            List of simplified process dictionaries
        """
        items = response.get('items', [])
        processes = []

        for item in items:
            process = {
                'id': item.get('id'),
                'numero_processo': item.get('numero_processo'),
                'numeroprocessocommascara': item.get('numeroprocessocommascara'),
                'data_disponibilizacao': item.get('data_disponibilizacao'),
                'siglaTribunal': item.get('siglaTribunal'),
                'tipoComunicacao': item.get('tipoComunicacao'),
                'nomeOrgao': item.get('nomeOrgao'),
                'meio': item.get('meio'),
                'meiocompleto': item.get('meiocompleto'),
                'nomeClasse': item.get('nomeClasse'),
                'codigoClasse': item.get('codigoClasse'),
                'link': item.get('link'),
                'destinatarios': item.get('destinatarios', []),
                'advogados': [
                    {
                        'nome': adv.get('advogado', {}).get('nome'),
                        'numero_oab': adv.get('advogado', {}).get('numero_oab'),
                        'uf_oab': adv.get('advogado', {}).get('uf_oab')
                    }
                    for adv in item.get('destinatarioadvogados', [])
                ]
            }
            processes.append(process)

        return processes

    def load_orgaos_from_csv(self, csv_path: str) -> Dict[str, List[Dict[str, Any]]]:
        """
        Load órgãos julgadores from CSV file, grouped by tribunal.

        Args:
            csv_path: Path to CSV file with columns: tribunal, id_comunica_api, vara

        Returns:
            Dictionary mapping tribunal to list of orgao dicts
        """
        orgaos_by_tribunal: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        skipped = 0

        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                tribunal = row['tribunal'].strip()
                id_comunica_api = row.get('id_comunica_api', '').strip()

                # Skip rows without API ID (unmatched courts)
                if not tribunal or not id_comunica_api:
                    skipped += 1
                    continue

                orgaos_by_tribunal[tribunal].append({
                    'id_comunica_api': int(id_comunica_api),
                    'vara': row['vara'].strip()
                })

        total_loaded = sum(len(v) for v in orgaos_by_tribunal.values())
        self.logger.info(f"Loaded {total_loaded} órgãos from {len(orgaos_by_tribunal)} tribunals (skipped {skipped} without API ID)")
        return dict(orgaos_by_tribunal)

    def _safe_write_csv(self, filepath: str, rows: List[Dict[str, Any]], fieldnames: List[str], append: bool = True):
        """
        Safely write/append rows to CSV file using atomic write pattern.
        Writes to a temp file first, then renames to avoid corruption.

        Args:
            filepath: Target CSV file path
            rows: List of dictionaries to write
            fieldnames: CSV column names
            append: If True, append to existing file; if False, overwrite
        """
        if not rows:
            return

        file_exists = os.path.exists(filepath)
        dir_path = os.path.dirname(filepath) or '.'

        # Create a temp file in the same directory for atomic rename
        fd, temp_path = tempfile.mkstemp(suffix='.csv', dir=dir_path)

        try:
            # If appending and file exists, copy existing content first
            if append and file_exists:
                shutil.copy2(filepath, temp_path)
                with open(temp_path, 'a', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
                    for row in rows:
                        writer.writerow(row)
            else:
                with open(temp_path, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
                    writer.writeheader()
                    for row in rows:
                        writer.writerow(row)

            # Atomic rename
            shutil.move(temp_path, filepath)
            self.logger.debug(f"Safely wrote {len(rows)} rows to {filepath}")

        except Exception as e:
            # Clean up temp file on error
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise e
        finally:
            # Close the file descriptor
            try:
                os.close(fd)
            except OSError:
                pass

    def _flatten_item_to_row(self, item: Dict[str, Any], tribunal: str, orgao_id: int,
                             vara: str, date_range: str) -> Dict[str, Any]:
        """
        Flatten an API response item to a CSV row.

        Args:
            item: Single item from API response
            tribunal: Tribunal acronym
            orgao_id: Organ ID
            vara: Court name
            date_range: Date range identifier (e.g., '2024-12-01_2025-02-28')

        Returns:
            Flattened dictionary suitable for CSV
        """
        # Extract advogados as semicolon-separated string
        advogados = item.get('destinatarioadvogados', [])
        advogados_str = '; '.join([
            f"{adv.get('advogado', {}).get('nome', '')} (OAB: {adv.get('advogado', {}).get('numero_oab', '')}/{adv.get('advogado', {}).get('uf_oab', '')})"
            for adv in advogados if adv.get('advogado')
        ])

        # Extract destinatarios with nome and polo
        destinatarios = item.get('destinatarios', [])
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

    def batch_query_orgaos(self,
                           orgaos_csv_path: str,
                           date_ranges: List[Tuple[str, str]],
                           output_dir: str = "output",
                           meio: str = "D") -> Dict[str, Dict[str, Any]]:
        """
        Query API for all tribunals/organs from CSV for specified date ranges.
        Writes results to one CSV per tribunal, appending after each API call.

        Args:
            orgaos_csv_path: Path to CSV with tribunal, id_orgao_julgador, vara columns
            date_ranges: List of (start_date, end_date) tuples in YYYY-MM-DD format
            output_dir: Directory to save output CSV files
            meio: Communication medium parameter (default 'D')

        Returns:
            Summary dict with statistics per tribunal
        """
        # Create output directory if needed
        os.makedirs(output_dir, exist_ok=True)

        # Load órgãos
        orgaos_by_tribunal = self.load_orgaos_from_csv(orgaos_csv_path)

        # CSV fieldnames (matching API schema)
        fieldnames = [
            'tribunal', 'orgao_id', 'vara', 'date_range', 'id', 'numero_processo',
            'numeroprocessocommascara', 'data_disponibilizacao', 'datadisponibilizacao',
            'siglaTribunal', 'tipoComunicacao', 'nomeOrgao', 'texto', 'meio', 'meiocompleto',
            'link', 'tipoDocumento', 'nomeClasse', 'codigoClasse', 'numeroComunicacao',
            'ativo', 'hash', 'destinatarios', 'advogados', 'query_timestamp'
        ]

        # Track statistics
        stats: Dict[str, Dict[str, Any]] = {}

        total_tribunals = len(orgaos_by_tribunal)
        total_orgaos = sum(len(v) for v in orgaos_by_tribunal.values())
        total_calls = total_orgaos * len(date_ranges)

        self.logger.info(f"Starting batch query: {total_tribunals} tribunals, {total_orgaos} órgãos, {len(date_ranges)} date ranges")
        self.logger.info(f"Total API calls to make: {total_calls}")

        call_count = 0

        for tribunal, orgaos in orgaos_by_tribunal.items():
            tribunal_lower = tribunal.lower()
            output_file = os.path.join(output_dir, f"comunicacoes_{tribunal_lower}.csv")

            # Initialize stats for this tribunal
            stats[tribunal] = {
                'total_orgaos': len(orgaos),
                'total_items': 0,
                'successful_calls': 0,
                'failed_calls': 0,
                'output_file': output_file
            }

            # Check if file exists to decide append vs create
            file_exists = os.path.exists(output_file)
            first_write = not file_exists

            self.logger.info(f"\n{'='*60}")
            self.logger.info(f"Processing tribunal: {tribunal} ({len(orgaos)} órgãos)")
            self.logger.info(f"Output file: {output_file}")

            for orgao in orgaos:
                orgao_id = orgao['id_comunica_api']
                vara = orgao['vara']

                for start_date, end_date in date_ranges:
                    call_count += 1
                    date_range_str = f"{start_date}_{end_date}"

                    self.logger.info(f"[{call_count}/{total_calls}] {tribunal} - {orgao_id} ({vara}) - {start_date} to {end_date}")

                    params = {
                        'siglaTribunal': tribunal,
                        'orgaoId': orgao_id,
                        'meio': meio,
                        'dataDisponibilizacaoInicio': start_date,
                        'dataDisponibilizacaoFim': end_date,
                    }

                    try:
                        response = self.get_comunicacao_all_pages(params)
                        items = response.get('items', [])

                        stats[tribunal]['successful_calls'] += 1
                        stats[tribunal]['total_items'] += len(items)

                        # Convert items to CSV rows
                        rows = [
                            self._flatten_item_to_row(item, tribunal, orgao_id, vara, date_range_str)
                            for item in items
                        ]

                        # Write to CSV (safely)
                        if rows:
                            self._safe_write_csv(
                                output_file,
                                rows,
                                fieldnames,
                                append=not first_write
                            )
                            first_write = False

                        self.logger.info(f"  -> Retrieved {len(items)} items")

                    except Exception as e:
                        stats[tribunal]['failed_calls'] += 1
                        self.logger.error(f"  -> Failed: {e}")

                        # Write error record
                        error_row = {
                            'tribunal': tribunal,
                            'orgao_id': orgao_id,
                            'vara': vara,
                            'date_range': date_range_str,
                            'id': None,
                            'numero_processo': None,
                            'numeroprocessocommascara': f"ERROR: {str(e)}",
                            'data_disponibilizacao': None,
                            'datadisponibilizacao': None,
                            'siglaTribunal': tribunal,
                            'tipoComunicacao': None,
                            'nomeOrgao': None,
                            'texto': None,
                            'meio': meio,
                            'meiocompleto': None,
                            'link': None,
                            'tipoDocumento': None,
                            'nomeClasse': None,
                            'codigoClasse': None,
                            'numeroComunicacao': None,
                            'ativo': None,
                            'hash': None,
                            'destinatarios': None,
                            'advogados': None,
                            'query_timestamp': datetime.now().isoformat()
                        }
                        self._safe_write_csv(
                            output_file,
                            [error_row],
                            fieldnames,
                            append=not first_write
                        )
                        first_write = False

            self.logger.info(f"Completed {tribunal}: {stats[tribunal]['successful_calls']} successful, "
                           f"{stats[tribunal]['failed_calls']} failed, {stats[tribunal]['total_items']} total items")

        # Final summary
        self.logger.info(f"\n{'='*60}")
        self.logger.info("BATCH QUERY COMPLETE")
        for tribunal, tribunal_stats in stats.items():
            self.logger.info(f"  {tribunal}: {tribunal_stats['total_items']} items "
                           f"({tribunal_stats['successful_calls']} OK, {tribunal_stats['failed_calls']} failed)")

        return stats


def main():
    """
    Batch query comunicações for all tribunals/organs from CSV.

    Queries two date ranges:
    - 2024-11-01 to 2025-02-28
    - 2025-06-01 to 2025-08-31

    Results are saved to one CSV per tribunal in the 'output' directory.
    """
    # Configuration
    ORGAOS_CSV = "lista de órgãos julgadores - população with api ids-tjpb.csv"
    OUTPUT_DIR = "output/2023-2024"

    # Date ranges to query
    DATE_RANGES = [
        ("2023-10-26", "2024-02-29"),
        ("2024-06-01", "2024-08-31"),
    ]

    # Initialize the client
    client = ComunicacaoAPIClient(log_file="comunicacao_api.log")

    print("=" * 60)
    print("COMUNICAÇÃO API BATCH QUERY")
    print("=" * 60)
    print(f"Input CSV: {ORGAOS_CSV}")
    print(f"Output directory: {OUTPUT_DIR}")
    print(f"Date ranges:")
    for start, end in DATE_RANGES:
        print(f"  - {start} to {end}")
    print("=" * 60)

    try:
        stats = client.batch_query_orgaos(
            orgaos_csv_path=ORGAOS_CSV,
            date_ranges=DATE_RANGES,
            output_dir=OUTPUT_DIR,
            meio="D"
        )

        # Print final summary
        print("\n" + "=" * 60)
        print("FINAL SUMMARY")
        print("=" * 60)

        total_items = 0
        total_successful = 0
        total_failed = 0

        for tribunal, tribunal_stats in stats.items():
            print(f"{tribunal}:")
            print(f"  - Órgãos: {tribunal_stats['total_orgaos']}")
            print(f"  - Items retrieved: {tribunal_stats['total_items']}")
            print(f"  - Successful calls: {tribunal_stats['successful_calls']}")
            print(f"  - Failed calls: {tribunal_stats['failed_calls']}")
            print(f"  - Output: {tribunal_stats['output_file']}")

            total_items += tribunal_stats['total_items']
            total_successful += tribunal_stats['successful_calls']
            total_failed += tribunal_stats['failed_calls']

        print("-" * 60)
        print(f"TOTAL: {total_items} items, {total_successful} successful calls, {total_failed} failed calls")

    except FileNotFoundError as e:
        print(f"Error: Input file not found - {e}")
        print(f"Make sure '{ORGAOS_CSV}' exists in the current directory")
    except Exception as e:
        print(f"Error: {e}")
        raise


if __name__ == "__main__":
    main()
