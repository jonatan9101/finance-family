from datetime import date
from decimal import Decimal
import re
from typing import Optional, Tuple
from backend.app.infrastructure.ai.extraction.schemas import RawExtractionSchema


class RuleBasedExtractor:
    """Deterministic extractor applying regular expressions and Spanish linguistic cues."""

    CURRENCY_AMOUNT_REGEX = re.compile(
        r"(?:(?:\$|COP|total\s+pagado\s*:?|total\s*:|valor(?:\s+del\s+pago)?\s*:?)\s*\$?\s*)"
        r"([0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{2})?|[0-9]{3,10}(?:,[0-9]{2})?)",
        re.IGNORECASE,
    )

    AMOUNT_REGEX = re.compile(
        r"(?:(?:COP|\$|valor|total|por|pagué|pague|consignaron|transferí|transferi)\s*)?"
        r"([0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{2})?|[0-9]{4,10}(?:,[0-9]{2})?|[0-9]{2,3}(?:,[0-9]{2})?)"
        r"(?:\s*(?:pesos|cop))?",
        re.IGNORECASE,
    )

    RECEIPT_INDICATORS = [
        "pago exitoso",
        "el pago fue exitoso",
        "pagos pse",
        "cus:",
        "transferencia exitosa",
        "comprobante no",
        "comprobante de transferencia",
        "valor del pago",
        "valor de la transferencia",
        "factura de venta",
        "total pagado",
    ]
    PENDING_BILL_INDICATORS = (
        "total a pagar",
        "cuenta de cobro",
        "fecha límite de pago",
        "fecha limite de pago",
        "pague antes de",
    )
    REALIZED_ACTION_INDICATORS = (
        "pagué",
        "pague",
        "compré",
        "compre",
        "gasté",
        "gaste",
        "transferí",
        "transferi",
        "consignaron",
        "recibí",
        "recibi",
        "me pagaron",
    )
    QUESTION_INDICATORS = ["?", "¿", "cuánto", "cuanto", "cuál", "cual", "cuándo", "cuando", "costó", "costo"]
    _QUESTION_WORD_RE = re.compile(
        r"\b(cu[aá]nto|cu[aá]l|cu[aá]ndo|cost[oó])\b", re.IGNORECASE
    )
    FUTURE_INDICATORS = [
        "mañana", "manana", "próximo", "proximo", "pagaré", "pagare",
        "voy a pagar", "pendiente por pagar", "acordamos pagar", "falta pagar",
    ]
    HYPOTHETICAL_INDICATORS = ["si compramos", "cotización", "cotizacion", "tal vez", "podríamos", "podriamos", "averigüé", "averigue"]

    INCOME_INDICATORS = ["consignaron", "salario", "sueldo", "nómina", "nomina", "recibí", "recibi", "me pagaron", "ingreso", "abono a favor", "cobré", "cobre"]
    EXPENSE_INDICATORS = [
        "pagué", "pague", "compré", "compre", "gasté", "gaste", "transferí", "transferi",
        "factura", "total pagado", "total:", "pago exitoso",
        "el pago fue exitoso", "pagos pse", "valor del pago", "comprobante",
    ]

    def extract(self, text: str, default_date: Optional[str] = None) -> RawExtractionSchema:
        clean_text = text.strip()
        lower_text = clean_text.lower()
        is_formal_receipt = any(r in lower_text for r in self.RECEIPT_INDICATORS)

        if not is_formal_receipt:
            # 1. Check Questions (punctuation '?'/'¿' or whole-word question cues with \b)
            if "?" in lower_text or "¿" in lower_text or self._QUESTION_WORD_RE.search(clean_text):
                return RawExtractionSchema(
                    has_movement=False,
                    event_status="question",
                    evidence_text=clean_text,
                    confidence=0.95,
                )

            # 2. Check Future Intentions
            if any(f in lower_text for f in self.FUTURE_INDICATORS):
                return RawExtractionSchema(
                    has_movement=False,
                    event_status="future_intention",
                    evidence_text=clean_text,
                    confidence=0.90,
                )

            # 3. Check Hypotheticals
            if any(h in lower_text for h in self.HYPOTHETICAL_INDICATORS):
                return RawExtractionSchema(
                    has_movement=False,
                    event_status="hypothetical",
                    evidence_text=clean_text,
                    confidence=0.88,
                )

            # 3b. Ambiguous unpaid bills / collection notices without realized payment verb -> defer to LLM
            if any(pb in lower_text for pb in self.PENDING_BILL_INDICATORS) and not any(
                act in lower_text for act in self.REALIZED_ACTION_INDICATORS
            ):
                return RawExtractionSchema(
                    has_movement=False,
                    event_status="insufficient_evidence",
                    evidence_text=clean_text,
                    confidence=0.65,
                )

        # 4. Extract Amount
        amount = self._parse_amount(clean_text)
        if amount is None or amount <= 0:
            return RawExtractionSchema(
                has_movement=False,
                event_status="insufficient_evidence",
                evidence_text=clean_text,
                confidence=0.70,
            )

        # 5. Determine Income vs Expense
        is_income = any(inc in lower_text for inc in self.INCOME_INDICATORS)
        is_expense = any(exp in lower_text for exp in self.EXPENSE_INDICATORS)

        if not is_income and not is_expense:
            # Check if text looks like a formal invoice/receipt
            if "total" in lower_text or "nit" in lower_text:
                is_expense = True
            else:
                return RawExtractionSchema(
                    has_movement=False,
                    event_status="insufficient_evidence",
                    evidence_text=clean_text,
                    confidence=0.60,
                )

        movement_type = "income" if is_income else "expense"
        category = self._resolve_category(lower_text, movement_type)

        description = self._extract_description(clean_text, is_formal_receipt)
        extracted_date = self._extract_date(clean_text) or default_date or date.today().isoformat()

        return RawExtractionSchema(
            has_movement=True,
            movement_type=movement_type,
            amount=amount,
            currency="COP",
            transaction_date=extracted_date,
            description=description,
            category_suggestion=category,
            evidence_text=clean_text,
            event_status="completed",
            confidence=0.92,
            needs_review=True,
        )

    SPANISH_MONTHS = {
        "ene": 1, "enero": 1,
        "feb": 2, "febrero": 2,
        "mar": 3, "marzo": 3,
        "abr": 4, "abril": 4,
        "may": 5, "mayo": 5,
        "jun": 6, "junio": 6,
        "jul": 7, "julio": 7,
        "ago": 8, "agosto": 8,
        "sep": 9, "sept": 9, "septiembre": 9,
        "oct": 10, "octubre": 10,
        "nov": 11, "noviembre": 11,
        "dic": 12, "diciembre": 12,
    }

    def _extract_date(self, text: str) -> Optional[str]:
        """Extract normalized YYYY-MM-DD date from receipt or message text."""
        # 1. Spanish month format: e.g. "21 nov 2026", "21 de noviembre de 2026"
        m_es = re.search(
            r"\b([0-3]?[0-9])\s+(?:de\s+)?(ene(?:ro)?|feb(?:rero)?|mar(?:zo)?|abr(?:il)?|may(?:o)?|jun(?:io)?|jul(?:io)?|ago(?:sto)?|sept?(?:iembre)?|oct(?:ubre)?|nov(?:iembre)?|dic(?:iembre)?)\.?\s+(?:de\s+)?(20[0-9]{2})\b",
            text,
            re.IGNORECASE,
        )
        if m_es:
            day_i = int(m_es.group(1))
            month_i = self.SPANISH_MONTHS.get(m_es.group(2).lower())
            year_i = int(m_es.group(3))
            if month_i:
                try:
                    return date(year_i, month_i, day_i).isoformat()
                except ValueError:
                    pass

        # 2. ISO format: YYYY-MM-DD
        m_iso = re.search(r"\b(20[0-9]{2})[-/](0[1-9]|1[0-2])[-/](0[1-9]|[12][0-9]|3[01])\b", text)
        if m_iso:
            try:
                return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))).isoformat()
            except ValueError:
                pass

        # 3. DD/MM/YYYY or DD-MM-YYYY
        m_dmy = re.search(r"\b(0?[1-9]|[12][0-9]|3[01])[-/](0?[1-9]|1[0-2])[-/](20[0-9]{2})\b", text)
        if m_dmy:
            try:
                return date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1))).isoformat()
            except ValueError:
                pass

        return None

    def _extract_description(self, clean_text: str, is_formal_receipt: bool) -> str:
        lines = [line.strip() for line in clean_text.splitlines() if line.strip()]
        if not lines:
            return "Movimiento financiero"
        if is_formal_receipt:
            lower_all = clean_text.lower()
            is_pse = "pagos pse" in lower_all or ("cus:" in lower_all and "comercio" in lower_all)
            is_breb = "breb" in lower_all
            is_bancolombia_transfer = "datos de la transferencia" in lower_all or (
                "transferencia exitosa" in lower_all and "producto destino" in lower_all
            )

            stop_words = (
                "ahorros", "corriente", "cuenta", "código", "codigo",
                "producto origen", "¿de dónde", "de donde", "valor", "fecha",
            )

            # 0. Pagos PSE Bancolombia
            if is_pse:
                comercio = self._extract_labeled_field(
                    lines,
                    labels=("comercio:", "comercio"),
                    stop_labels=("no.", "comprobante", "cus", "fecha", "factura", "descripción", "descripcion", "referencia"),
                )
                desc_pago = self._extract_labeled_field(
                    lines,
                    labels=("descripción pago:", "descripcion pago:", "descripción", "descripcion"),
                    stop_labels=("referencia", "producto", "total", "costo"),
                )
                if comercio and desc_pago:
                    return f"Pago PSE Bancolombia - {comercio} ({desc_pago})"[:100]
                if comercio:
                    return f"Pago PSE Bancolombia - {comercio}"[:100]
                if desc_pago:
                    return f"Pago PSE Bancolombia - {desc_pago}"[:100]
                return "Pago PSE Bancolombia"

            # 1. Bre-B Bancolombia transfers
            if is_breb:
                recipient_parts = []
                for idx, line in enumerate(lines):
                    low = line.lower()
                    if "¿a quién le llegó" in low or "a quien le llego" in low:
                        for next_line in lines[idx + 1 : idx + 5]:
                            nl_low = next_line.lower()
                            if any(nl_low.startswith(sw) or sw in nl_low for sw in stop_words):
                                break
                            if re.fullmatch(r"[\d\s\-\*\.]+", next_line):
                                break
                            if nl_low.startswith("enviado a") and recipient_parts:
                                break
                            recipient_parts.append(next_line)
                        break
                if recipient_parts:
                    # Prefer explicit merchant ("Punto de venta") or clean alias ("Alfanumérica") over masked "Enviado a"
                    preferred = [p for p in recipient_parts if not p.lower().startswith("enviado a")]
                    target = " ".join(preferred) if preferred else " ".join(recipient_parts)
                    return f"Transferencia Bre-B Bancolombia - {target}"[:100]
                return "Transferencia Bre-B Bancolombia"

            # 2. Bancolombia transfers
            if is_bancolombia_transfer:
                for idx, line in enumerate(lines):
                    if "producto destino" in line.lower():
                        recipient_parts = []
                        for next_line in lines[idx + 1 : idx + 4]:
                            nl_low = next_line.lower()
                            if any(nl_low.startswith(sw) or sw in nl_low for sw in stop_words):
                                break
                            if re.fullmatch(r"[\d\s\-\*\.]+", next_line):
                                break
                            recipient_parts.append(next_line)
                        if recipient_parts:
                            return f"Transferencia Bancolombia a {' '.join(recipient_parts)}"[:100]
                return "Transferencia Bancolombia"

            # 3. Generic section headers whose recipient appears on the following line(s)
            section_headers = (
                "producto destino",
                "¿a quién le llegó",
                "a quien le llego",
                "beneficiario",
                "destinatario",
                "pagado a",
            )
            for idx, line in enumerate(lines):
                low = line.lower()
                if any(h in low for h in section_headers):
                    recipient_parts = []
                    for next_line in lines[idx + 1 : idx + 4]:
                        nl_low = next_line.lower()
                        if any(nl_low.startswith(sw) or sw in nl_low for sw in stop_words) or nl_low.startswith("enviado a"):
                            break
                        if re.fullmatch(r"[\d\s\-\*\.]+", next_line):
                            break
                        recipient_parts.append(next_line)
                    if recipient_parts:
                        prefix = "Transferencia a" if "transferencia" in lower_all else "Pago a"
                        return f"{prefix} {' '.join(recipient_parts)}"[:100]

            # 4. Inline labels (e.g. "DESTINO: ADMINISTRACION EDIFICIO", "Punto de venta Oro rosa")
            for line in lines:
                low = line.lower()
                if any(k in low for k in ["punto de venta", "destino:", "enviado a"]):
                    return f"{lines[0].rstrip('|').strip()} - {line}"[:100]

            if len(lines[0]) < 12 and len(lines) > 1:
                return f"{lines[0].rstrip('|').strip()} - {lines[1]}"[:100]
        return lines[0][:100]

    def _parse_amount(self, text: str) -> Optional[Decimal]:
        # 1. Prioritize explicitly labeled or currency-prefixed amounts (e.g., $10.000, TOTAL: $ 45.000)
        currency_matches = self.CURRENCY_AMOUNT_REGEX.findall(text)
        for match in currency_matches:
            clean_str = match.strip().replace(".", "").replace(",", ".")
            try:
                val = Decimal(clean_str)
                if val >= Decimal("100.00"):
                    return val
            except Exception:
                continue

        # 2. Fallback to general numeric patterns (skipping 4-digit calendar years 2000-2099)
        matches = self.AMOUNT_REGEX.findall(text)
        for match in matches:
            raw = match.strip()
            if re.fullmatch(r"20[0-9]{2}", raw):
                continue
            clean_str = raw.replace(".", "").replace(",", ".")
            try:
                val = Decimal(clean_str)
                if val >= Decimal("100.00"):  # Realistic minimum currency threshold
                    return val
            except Exception:
                continue
        return None

    def _resolve_category(self, text: str, movement_type: str) -> str:
        if movement_type == "income":
            return "Salario e Ingresos"
        if re.search(
            r"\b(mercado|supermercado|almuerzo|comida|éxito|exito|carulla|d1|ara|restaurante|aguacates?|frutas?|verduras?|panader[ií]a)\b",
            text,
        ):
            return "Alimentación"
        if re.search(r"\b(gasolina|taxi|uber|transporte|peaje|parqueadero)\b", text):
            return "Transporte"
        if re.search(
            r"\b(luz|agua|gas|energ[ií]a|internet|claro|tigo|epm|servicios)\b",
            text,
        ):
            return "Servicios Públicos"
        if re.search(
            r"\b(colegio|matr[ií]cula|pensi[oó]n|[uú]tiles|libros)\b",
            text,
        ):
            return "Educación"
        if re.search(
            r"\b(farmacia|farmatodo|medicamentos?|droguer[ií]a|m[eé]dico|salud)\b",
            text,
        ):
            return "Salud"
        if re.search(
            r"\b(arriendo|administraci[oó]n|cuota\s+edificio|vivienda)\b",
            text,
        ):
            return "Vivienda"
        if any(
            w in text
            for w in [
                "breb",
                "pagos pse",
                "el pago fue exitoso",
                "transferencia exitosa",
                "datos de la transferencia",
                "comprobante de transferencia",
            ]
        ):
            return "Transferencia"
        return "Otros Gastos"

    def _extract_labeled_field(
        self,
        lines: list,
        labels: Tuple[str, ...],
        stop_labels: Tuple[str, ...],
    ) -> Optional[str]:
        """Extracts value from a two-column or multi-line receipt field (e.g. 'Comercio: NU ...')."""
        for idx, line in enumerate(lines):
            low = line.lower()
            matched_label = next((lbl for lbl in labels if low.startswith(lbl)), None)
            if not matched_label:
                continue
            inline_val = line[len(matched_label):].lstrip(": ").strip()
            # Handle wrapped two-word label like "Descripción\npago: Pago tarjeta Nu"
            if inline_val.lower().startswith("pago:"):
                inline_val = inline_val[5:].strip()
            parts = [inline_val] if inline_val else []
            for next_line in lines[idx + 1 : idx + 3]:
                nl_low = next_line.lower()
                if nl_low == "pago:":
                    continue
                if nl_low.startswith("pago:"):
                    parts.append(next_line[5:].strip())
                    continue
                if any(nl_low.startswith(sl) for sl in stop_labels):
                    break
                if re.fullmatch(r"[\d\s\-\*\.]+", next_line):
                    break
                parts.append(next_line)
                if len(parts) >= 2:
                    break
            cleaned = " ".join(p for p in parts if p).strip()
            if cleaned:
                return cleaned
        return None
