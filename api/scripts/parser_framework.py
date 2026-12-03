"""
Transaction Parser Framework

This module provides a generalized, configuration-driven framework for parsing
transaction CSV files from multiple credit card issuers.
"""

import os
import re
import yaml
import pandas as pd
import uuid
import string
import math
from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Tuple, Optional, Dict, Any
from dataclasses import dataclass
from models import transactions


def read_header_signature(source) -> Tuple[str, List[str]]:
    """Read a file's structural signature: (separator, [header columns]).

    `source` may be a file path (str) or raw bytes. Tries the Citi double-tab
    style first (also tolerating 2+ whitespace), then comma. Returns (",", [])
    when no header can be read.
    """
    try:
        if isinstance(source, (bytes, bytearray)):
            try:
                text = bytes(source).decode("utf-8")
            except UnicodeDecodeError:
                text = bytes(source).decode("latin-1", errors="replace")
        else:
            with open(source, "r", errors="replace") as f:
                text = f.read()
    except Exception as e:
        print(f"Could not read header from source: {str(e)}")
        return ",", []

    header_line = ""
    for line in text.splitlines():
        if line.strip():
            header_line = line
            break
    if not header_line:
        return ",", []

    # Citi-style: double tab, or 2+ whitespace as a fallback — only when the
    # line clearly isn't a normal single-comma header.
    if ("\t" in header_line or re.search(r"\s{2,}", header_line)) and header_line.count(",") < 2:
        for splitter in (lambda s: s.split("\t\t"), lambda s: re.split(r"\s{2,}", s)):
            cols = [c.strip() for c in splitter(header_line) if c.strip()]
            if len(cols) >= 2:
                return "\t\t", cols

    cols = [c.strip() for c in header_line.split(",") if c.strip()]
    return ",", cols


@dataclass
class ParserConfig:
    """Configuration for a specific card parser"""
    identifier: str  # Regex pattern to match filename
    card_name: str
    separator: str
    date_column: str
    vendor_column: str
    date_format: str
    amount_type: str  # 'debit', 'credit', 'split', or 'auto'
    amount_column: Optional[str] = None
    debit_column: Optional[str] = None
    credit_column: Optional[str] = None
    strip_whitespace: bool = False
    use_fallback: bool = False

    # Column alternatives for fallback parsing
    date_column_alternatives: Optional[List[str]] = None
    amount_column_alternatives: Optional[List[str]] = None
    debit_column_alternatives: Optional[List[str]] = None
    credit_column_alternatives: Optional[List[str]] = None
    vendor_column_alternatives: Optional[List[str]] = None
    date_format_alternatives: Optional[List[str]] = None

    @classmethod
    def from_dict(cls, config_dict: Dict[str, Any]) -> 'ParserConfig':
        """Create a ParserConfig from a dictionary"""
        return cls(
            identifier=config_dict['identifier'],
            card_name=config_dict['card_name'],
            separator=config_dict['separator'],
            date_column=config_dict.get('date_column', ''),
            vendor_column=config_dict.get('vendor_column', ''),
            date_format=config_dict.get('date_format', ''),
            amount_type=config_dict['amount_type'],
            amount_column=config_dict.get('amount_column'),
            debit_column=config_dict.get('debit_column'),
            credit_column=config_dict.get('credit_column'),
            strip_whitespace=config_dict.get('strip_whitespace', False),
            use_fallback=config_dict.get('use_fallback', False),
            date_column_alternatives=config_dict.get('date_column_alternatives'),
            amount_column_alternatives=config_dict.get('amount_column_alternatives'),
            debit_column_alternatives=config_dict.get('debit_column_alternatives'),
            credit_column_alternatives=config_dict.get('credit_column_alternatives'),
            vendor_column_alternatives=config_dict.get('vendor_column_alternatives'),
            date_format_alternatives=config_dict.get('date_format_alternatives')
        )


class TransactionParser(ABC):
    """Abstract base class for transaction parsers"""

    def __init__(self, config: ParserConfig):
        self.config = config

    @abstractmethod
    def can_parse(self, filename: str) -> bool:
        """Check if this parser can handle the given file"""
        pass

    @abstractmethod
    def read_file(self, file_path: str) -> Tuple[pd.DataFrame, List[Any]]:
        """Read and parse the CSV file"""
        pass

    @abstractmethod
    def parse_transactions(self, df: pd.DataFrame) -> List[transactions.TransactionData]:
        """Parse DataFrame into TransactionData objects"""
        pass

    def process_file(self, file_path: str) -> Tuple[List[transactions.TransactionData], List[Any]]:
        """Complete processing pipeline for a file"""
        df, misformatted = self.read_file(file_path)
        trans = self.parse_transactions(df) if not df.empty else []
        return trans, misformatted

    @staticmethod
    def _next_line_id(counts: Dict[Any, int], date, amount: float, vendor: str) -> int:
        """Stable intra-file discriminator for the dedup unique index.

        line_id is the 0-based occurrence index of a transaction within its
        (date, amount, vendor) group in this file: the Kth transaction sharing
        that tuple gets K. Unlike a positional `num_rows - index`, this does NOT
        depend on file length or row position, so the same real transaction gets
        the same line_id across overlapping/reordered re-uploads — which is what
        makes `INSERT ... ON CONFLICT DO NOTHING` actually skip already-imported
        rows. Two genuinely-identical same-day charges still get distinct indices
        (0 and 1) and are both kept.

        The key must be built from the SAME normalized values that are stored on
        the transaction (parsed date, signed float amount, capwords vendor) so it
        matches what the unique index compares.
        """
        key = (date, amount, vendor)
        line_id = counts.get(key, 0)
        counts[key] = line_id + 1
        return line_id


class ConfigurableParser(TransactionParser):
    """Configuration-driven parser implementation"""

    def can_parse(self, filename: str) -> bool:
        """Check if filename matches the identifier pattern"""
        pattern = self.config.identifier
        return bool(re.search(pattern, filename.lower()))

    def required_columns(self) -> List[str]:
        """The columns that must be present for this card's config to parse a file."""
        cols = []
        if self.config.date_column:
            cols.append(self.config.date_column)
        if self.config.vendor_column:
            cols.append(self.config.vendor_column)
        if self.config.amount_type == 'split':
            if self.config.debit_column:
                cols.append(self.config.debit_column)
            if self.config.credit_column:
                cols.append(self.config.credit_column)
        elif self.config.amount_column:
            cols.append(self.config.amount_column)
        return cols

    def can_parse_content(self, header_columns: List[str], separator: str) -> bool:
        """Check if a file's structure (separator + header columns) matches this
        card's config. Used to select a parser by content rather than filename."""
        if separator != self.config.separator:
            return False
        available = {c.strip().lower() for c in header_columns}
        required = self.required_columns()
        if not required:
            return False
        return all(col.strip().lower() in available for col in required)

    def read_file(self, file_path: str) -> Tuple[pd.DataFrame, List[Any]]:
        """Read CSV file with automatic format detection"""
        print(f"Reading file: {file_path} with separator: '{self.config.separator}'")

        try:
            # Try pandas auto-detection first (unless it's Citi which needs special handling)
            if "citi" not in os.path.basename(file_path).lower():
                try:
                    df = pd.read_csv(file_path, sep=None, engine='python')
                    print(f"Auto-detected CSV format. DataFrame shape: {df.shape}")
                    return df, []
                except Exception as e:
                    print(f"Auto-detection failed: {str(e)}. Trying with specified separator.")

            # Read file manually for more control
            with open(file_path, 'r') as f:
                lines = f.readlines()

            print(f"File read successfully. Total lines: {len(lines)}")

            if len(lines) == 0:
                print("Warning: Empty file")
                return pd.DataFrame(), []

            # Handle tab-separated files
            if self.config.separator == "\t\t":
                try:
                    df = pd.read_csv(file_path, sep='\t\t', engine='python')
                    print(f"DataFrame created with shape: {df.shape}")

                    # Strip whitespace if configured
                    if self.config.strip_whitespace:
                        df.columns = [col.strip() for col in df.columns]
                        for col in df.columns:
                            if df[col].dtype == 'object':
                                df[col] = df[col].str.strip()

                    return df, []
                except Exception as e:
                    print(f"Error reading tab-separated CSV: {str(e)}")
                    return pd.DataFrame(), []

            # Standard CSV processing
            sep = self.config.separator

            # Auto-detect separator if needed
            if sep == ',':
                potential_seps = [',', ';', '\t', '|']
                counts = {s: lines[0].count(s) for s in potential_seps}
                most_common = max(counts, key=counts.get)

                if counts[most_common] > counts[sep] and counts[most_common] > 0:
                    print(f"Detected possible alternate separator: '{most_common}' (count: {counts[most_common]})")
                    try:
                        df = pd.read_csv(file_path, sep=most_common)
                        if len(df.columns) > 1:
                            print(f"Successfully parsed with detected separator. Shape: {df.shape}")
                            return df, []
                    except:
                        print("Failed with detected separator, continuing with original.")

            # Manual parsing with misformatted row detection
            header = lines[0].strip().split(sep)
            print(f"Header found: {header}")

            all_rows = [line.strip().split(sep) for line in lines[1:]]
            print(f"Total rows (excluding header): {len(all_rows)}")
            all_rows.reverse()  # Newest transactions first

            regular_rows = []
            irregular_rows = []

            for row in all_rows:
                if len(row) == len(header):
                    regular_rows.append(row)
                else:
                    print(f"Found irregular row: {row} (expected {len(header)} columns, got {len(row)})")
                    irregular_rows.append(row)

            print(f"Regular rows: {len(regular_rows)}, Irregular rows: {len(irregular_rows)}")

            if not regular_rows:
                print("Warning: No regular rows found")
                return pd.DataFrame(), irregular_rows

            regular_df = pd.DataFrame(regular_rows, columns=header)
            print(f"Created DataFrame with shape: {regular_df.shape}")

            return regular_df, irregular_rows

        except Exception as e:
            print(f"Error reading file: {str(e)}")
            import traceback
            print(traceback.format_exc())
            return pd.DataFrame(), []

    def parse_transactions(self, df: pd.DataFrame) -> List[transactions.TransactionData]:
        """Parse DataFrame into transaction objects based on configuration"""
        print(f"Parsing DataFrame for {self.config.card_name}")

        if df.empty:
            print("Warning: Empty DataFrame, nothing to parse")
            return []

        # Validate required columns exist
        required_columns = [self.config.date_column, self.config.vendor_column]

        if self.config.amount_type == 'split':
            required_columns.extend([self.config.debit_column, self.config.credit_column])
        else:
            required_columns.append(self.config.amount_column)

        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            print(f"Error: Missing required columns: {missing_columns}")
            print(f"Available columns are: {df.columns.tolist()}")
            return []

        trans = []
        occurrence_counts = {}

        for index, row in df.iterrows():
            try:
                # Parse date
                date = self._parse_date(row[self.config.date_column])
                if date is None:
                    continue

                # Parse amount(s) based on type
                amount = self._parse_amount(row)
                if amount is None:
                    continue

                # Build the stored values, then derive a stable line_id from them
                # (occurrence index within this file's (date, amount, vendor)
                # group). Only rows that become transactions advance the counter.
                amount = float(amount)
                vendor = string.capwords(str(row[self.config.vendor_column]).replace("\t", " "))
                line_id = self._next_line_id(occurrence_counts, date, amount, vendor)

                # Create transaction
                new_trans = transactions.TransactionData(
                    id=str(uuid.uuid4()),
                    card_issuer=self.config.card_name,
                    date=date,
                    year=date.year,
                    month=date.month,
                    day=date.day,
                    amount=amount,
                    vendor=vendor,
                    category="",
                    line_id=line_id
                )

                print(f"Created transaction: {new_trans.vendor}, ${new_trans.amount:.2f}")
                trans.append(new_trans)

            except Exception as e:
                print(f"Error processing row {index}: {str(e)}")
                continue

        print(f"Finished parsing. Created {len(trans)} transactions.")
        return trans

    def _parse_date(self, date_value: Any) -> Optional[datetime]:
        """Parse date value using configured format"""
        try:
            return datetime.strptime(str(date_value), self.config.date_format)
        except Exception as e:
            print(f"Error parsing date '{date_value}' with format '{self.config.date_format}': {str(e)}")
            # Try fallback: pandas datetime conversion
            try:
                if hasattr(date_value, 'to_pydatetime'):
                    return date_value.to_pydatetime()
            except Exception as e2:
                print(f"Fallback date parsing failed: {str(e2)}")
            return None

    def _parse_amount(self, row: pd.Series) -> Optional[float]:
        """Parse amount based on configured amount_type"""
        try:
            if self.config.amount_type == 'debit':
                return self._clean_amount(row[self.config.amount_column])

            elif self.config.amount_type == 'credit':
                amount = self._clean_amount(row[self.config.amount_column])
                return -amount if amount is not None else None

            elif self.config.amount_type == 'split':
                # Check debit first
                debit_val = row[self.config.debit_column]
                if pd.notna(debit_val) and str(debit_val).strip() != '':
                    return self._clean_amount(debit_val)

                # Then check credit
                credit_val = row[self.config.credit_column]
                if pd.notna(credit_val) and str(credit_val).strip() != '':
                    amount = self._clean_amount(credit_val)
                    return -amount if amount is not None else None

                return None

        except Exception as e:
            print(f"Error parsing amount: {str(e)}")
            return None

    def _clean_amount(self, value: Any) -> Optional[float]:
        """Clean and convert amount string to float"""
        try:
            cleaned = str(value).replace('$', '').replace(' ', '').replace(',', '')
            amount = float(cleaned)
            return None if math.isnan(amount) else amount
        except (ValueError, TypeError):
            return None


class FallbackParser(ConfigurableParser):
    """
    Fallback parser that tries multiple column name variations.

    This parser attempts to match columns using alternatives specified
    in the configuration, making it more flexible for handling CSV files
    with varying formats.
    """

    def __init__(self, config: ParserConfig):
        super().__init__(config)
        self.detected_columns = {}
        self.detected_date_format = None

    def parse_transactions(self, df: pd.DataFrame) -> List[transactions.TransactionData]:
        """Parse DataFrame with column detection and fallback matching"""
        print(f"Parsing DataFrame with fallback parser for {self.config.card_name}")

        if df.empty:
            print("Warning: Empty DataFrame, nothing to parse")
            return []

        # Detect columns using alternatives
        self._detect_columns(df)

        if not self._validate_detected_columns():
            print("Error: Could not detect required columns")
            print(f"Available columns: {df.columns.tolist()}")
            print(f"Detected columns: {self.detected_columns}")
            return []

        # Detect date format if not already detected
        if not self.detected_date_format and self.detected_columns.get('date'):
            self._detect_date_format(df, self.detected_columns['date'])

        if not self.detected_date_format:
            print("Error: Could not detect date format")
            return []

        print(f"Successfully detected columns: {self.detected_columns}")
        print(f"Using date format: {self.detected_date_format}")

        # Now parse using detected columns
        return self._parse_with_detected_columns(df)

    def _detect_columns(self, df: pd.DataFrame):
        """Detect columns using alternative names"""
        available_columns = df.columns.tolist()
        print(f"Detecting columns from: {available_columns}")

        # Detect date column
        if self.config.date_column_alternatives:
            self.detected_columns['date'] = self._find_column(
                available_columns,
                self.config.date_column_alternatives
            )

        # Detect vendor column
        if self.config.vendor_column_alternatives:
            self.detected_columns['vendor'] = self._find_column(
                available_columns,
                self.config.vendor_column_alternatives
            )

        # Detect amount columns based on amount_type
        if self.config.amount_type == 'auto':
            # Try to detect if it's split or single column
            debit = self._find_column(
                available_columns,
                self.config.debit_column_alternatives or []
            )
            credit = self._find_column(
                available_columns,
                self.config.credit_column_alternatives or []
            )

            if debit and credit:
                self.detected_columns['debit'] = debit
                self.detected_columns['credit'] = credit
                self.config.amount_type = 'split'
                print("Auto-detected amount type: split")
            else:
                amount = self._find_column(
                    available_columns,
                    self.config.amount_column_alternatives or []
                )
                if amount:
                    self.detected_columns['amount'] = amount
                    self.config.amount_type = 'debit'
                    print("Auto-detected amount type: debit")

        elif self.config.amount_type == 'split':
            self.detected_columns['debit'] = self._find_column(
                available_columns,
                self.config.debit_column_alternatives or []
            )
            self.detected_columns['credit'] = self._find_column(
                available_columns,
                self.config.credit_column_alternatives or []
            )

        else:  # debit or credit
            self.detected_columns['amount'] = self._find_column(
                available_columns,
                self.config.amount_column_alternatives or []
            )

    def _find_column(self, available_columns: List[str], alternatives: List[str]) -> Optional[str]:
        """Find the first matching column from alternatives"""
        for alternative in alternatives:
            for col in available_columns:
                if col.strip() == alternative or col.strip().lower() == alternative.lower():
                    print(f"  Matched '{alternative}' -> '{col}'")
                    return col
        return None

    def _validate_detected_columns(self) -> bool:
        """Check if all required columns were detected"""
        required = ['date', 'vendor']

        if self.config.amount_type == 'split':
            required.extend(['debit', 'credit'])
        else:
            required.append('amount')

        for req in required:
            if not self.detected_columns.get(req):
                print(f"Missing required column: {req}")
                return False

        return True

    def _detect_date_format(self, df: pd.DataFrame, date_column: str):
        """Try different date formats to find the correct one"""
        if not self.config.date_format_alternatives:
            print("No date format alternatives configured")
            return

        # Get a sample date value (first non-null value)
        sample_value = None
        for val in df[date_column]:
            if pd.notna(val) and str(val).strip():
                sample_value = str(val).strip()
                break

        if not sample_value:
            print("No valid date sample found")
            return

        print(f"Trying to detect date format for sample: '{sample_value}'")

        # Try each format
        for date_format in self.config.date_format_alternatives:
            try:
                datetime.strptime(sample_value, date_format)
                self.detected_date_format = date_format
                print(f"  Successfully matched format: {date_format}")
                return
            except ValueError:
                continue

        print(f"Could not detect date format for: {sample_value}")

    def _parse_with_detected_columns(self, df: pd.DataFrame) -> List[transactions.TransactionData]:
        """Parse DataFrame using detected columns and formats"""
        trans = []
        occurrence_counts = {}

        for index, row in df.iterrows():
            try:
                # Parse date using detected column and format
                date = self._parse_date_detected(row)
                if date is None:
                    continue

                # Parse amount using detected column(s)
                amount = self._parse_amount_detected(row)
                if amount is None:
                    continue

                # Build the stored values, then derive a stable line_id from them
                # (occurrence index within this file's (date, amount, vendor)
                # group). Only rows that become transactions advance the counter.
                vendor_value = str(row[self.detected_columns['vendor']])
                amount = float(amount)
                vendor = string.capwords(vendor_value.replace("\t", " "))
                line_id = self._next_line_id(occurrence_counts, date, amount, vendor)

                # Create transaction
                new_trans = transactions.TransactionData(
                    id=str(uuid.uuid4()),
                    card_issuer=self.config.card_name,
                    date=date,
                    year=date.year,
                    month=date.month,
                    day=date.day,
                    amount=amount,
                    vendor=vendor,
                    category="",
                    line_id=line_id
                )

                print(f"Created transaction: {new_trans.vendor}, ${new_trans.amount:.2f}")
                trans.append(new_trans)

            except Exception as e:
                print(f"Error processing row {index}: {str(e)}")
                continue

        print(f"Finished parsing. Created {len(trans)} transactions.")
        return trans

    def _parse_date_detected(self, row: pd.Series) -> Optional[datetime]:
        """Parse date using detected column and format"""
        date_value = row[self.detected_columns['date']]
        try:
            return datetime.strptime(str(date_value), self.detected_date_format)
        except Exception as e:
            print(f"Error parsing date '{date_value}': {str(e)}")
            return None

    def _parse_amount_detected(self, row: pd.Series) -> Optional[float]:
        """Parse amount using detected column(s)"""
        try:
            if self.config.amount_type == 'split':
                # Check debit first
                debit_val = row[self.detected_columns['debit']]
                if pd.notna(debit_val) and str(debit_val).strip() != '':
                    return self._clean_amount(debit_val)

                # Then check credit
                credit_val = row[self.detected_columns['credit']]
                if pd.notna(credit_val) and str(credit_val).strip() != '':
                    amount = self._clean_amount(credit_val)
                    return -amount if amount is not None else None

                return None
            else:
                return self._clean_amount(row[self.detected_columns['amount']])

        except Exception as e:
            print(f"Error parsing amount: {str(e)}")
            return None


class ParserRegistry:
    """Registry for managing multiple parsers"""

    def __init__(self, config_path: str):
        self.parsers: List[TransactionParser] = []
        self.fallback_parser: Optional[FallbackParser] = None
        self._load_config(config_path)

    def _load_config(self, config_path: str):
        """Load parser configurations from YAML file"""
        print(f"Loading parser configuration from: {config_path}")

        with open(config_path, 'r') as f:
            config_data = yaml.safe_load(f)

        for parser_name, parser_dict in config_data.get('parsers', {}).items():
            try:
                config = ParserConfig.from_dict(parser_dict)

                # Check if this is a fallback parser
                if config.use_fallback:
                    parser = FallbackParser(config)
                    self.fallback_parser = parser
                    print(f"Loaded fallback parser: {parser_name} ({config.card_name})")
                else:
                    parser = ConfigurableParser(config)
                    self.parsers.append(parser)
                    print(f"Loaded parser: {parser_name} ({config.card_name})")
            except Exception as e:
                print(f"Error loading parser {parser_name}: {str(e)}")
                import traceback
                print(traceback.format_exc())

        print(f"Loaded {len(self.parsers)} specific parsers")
        if self.fallback_parser:
            print(f"Fallback parser available: {self.fallback_parser.config.card_name}")

    def find_parser(self, filename: str) -> Optional[TransactionParser]:
        """
        Find the appropriate parser for a given filename.

        Tries specific parsers first, then falls back to the fallback parser
        if no specific parser matches.
        """
        # Try specific parsers first (excluding fallback)
        for parser in self.parsers:
            if parser.can_parse(filename):
                print(f"Found specific parser for '{filename}'")
                return parser

        # If no specific parser found, try fallback
        if self.fallback_parser:
            print(f"No specific parser found for '{filename}', using fallback parser")
            return self.fallback_parser

        return None

    def find_parser_for_file(self, file_path: str) -> Optional[TransactionParser]:
        """
        Select a parser by the file's CONTENT (its header columns + separator)
        rather than its filename. Several cards share an identical structure, so
        the match resolves to a family default (see _resolve_family). Falls back
        to filename matching, then the generic fallback parser.
        """
        separator, header_cols = read_header_signature(file_path)

        if header_cols:
            matches = [p for p in self.parsers if p.can_parse_content(header_cols, separator)]
            if matches:
                chosen = self._resolve_family(matches, separator)
                print(f"Content match for '{os.path.basename(file_path)}': "
                      f"{[m.config.card_name for m in matches]} -> {chosen.config.card_name}")
                return chosen

        # No structural match — fall back to filename, then the generic parser.
        print(f"No content match for '{os.path.basename(file_path)}', trying filename")
        return self.find_parser(os.path.basename(file_path))

    @staticmethod
    def _resolve_family(matches: List[TransactionParser], separator: str) -> TransactionParser:
        """Pick a single parser when a file's structure matches several cards.

        Cards with identical column signatures (amex_blue/amex_delta/wells/bilt,
        citi_custom/citi_double, capone_venture/capone_venture_x) can't be told
        apart by structure, so we pick a deterministic family default. The exact
        card is set later from the UI dropdown when the user provides it.
        """
        by_name = {m.config.card_name.lower(): m for m in matches}

        # Discover is uniquely identified by its "Trans. Date" column.
        if "discover" in by_name:
            return by_name["discover"]
        # Capital One — the only family with split Debit/Credit columns.
        if "capone_venture" in by_name:
            return by_name["capone_venture"]
        if "capone_venture_x" in by_name:
            return by_name["capone_venture_x"]
        # Citi — the only family using the double-tab separator.
        if separator == "\t\t":
            return by_name.get("citi_double") or matches[0]
        # Comma {Date, Description, Amount} group: amex/wells/bilt.
        return by_name.get("amex_blue") or matches[0]

    def parser_for_card(self, card_type: str) -> Optional[TransactionParser]:
        """Return the parser configured for an exact card_type (case-insensitive)."""
        if not card_type:
            return None
        for parser in self.parsers:
            if parser.config.card_name.lower() == card_type.lower():
                return parser
        return None

    def find_specific_parser_by_filename(self, filename: str) -> Optional[TransactionParser]:
        """A *specific* (non-fallback) parser whose identifier matches the filename.

        The filename carries information content cannot: card variants that share
        an identical column structure (capone_venture vs capone_venture_x,
        citi_custom vs citi_double, amex_blue vs amex_delta) are indistinguishable
        by content, so content detection collapses them to a family default. A
        canonical filename like 'capone_venture_x.csv' names the exact card, so it
        must win over content's family-default guess. Returns None if no specific
        parser matches (e.g. a generic_*.csv upload), leaving content detection to
        decide. When several match, prefer the most specific (longest card_name).
        """
        matches = [p for p in self.parsers if p.can_parse(filename)]
        if not matches:
            return None
        return max(matches, key=lambda p: len(p.config.card_name))

    def parse_file(self, file_path: str, card_override: Optional[str] = None
                   ) -> Tuple[Optional[List[transactions.TransactionData]], List[Any]]:
        """Parse a file. Card selection precedence:
        1. card_override (authoritative UI dropdown choice)
        2. a SPECIFIC parser matching the filename (the canonical name encodes the
           exact card, incl. variants content cannot distinguish)
        3. content-based detection (family default for ambiguous structures)
        4. generic fallback parser
        """
        filename = os.path.basename(file_path)

        parser = None
        if card_override:
            parser = self.parser_for_card(card_override)
            if parser:
                print(f"Using card override '{card_override}' for file: {filename}")
        if parser is None:
            parser = self.find_specific_parser_by_filename(filename)
            if parser:
                print(f"Filename matches specific card '{parser.config.card_name}' for: {filename}")
        if parser is None:
            parser = self.find_parser_for_file(file_path)

        if parser is None:
            print(f"No parser found for file: {filename}")
            return None, []

        print(f"Using parser: {parser.config.card_name} for file: {filename}")
        return parser.process_file(file_path)
