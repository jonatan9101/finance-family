from datetime import datetime
import re
from typing import List, Optional, Tuple
from backend.app.application.ports.conversation_parser import ConversationParser
from backend.app.domain.shared.enums import ProcessingStatus, SourceType
from backend.app.domain.source_item.source_item import SourceItem


class WhatsAppTxtParser(ConversationParser):
    """WhatsApp TXT export parser.
    
    Handles:
    - Android 12h/24h formats: 'DD/MM/YYYY, HH:MM [a. m./p. m.] - Sender: Message'
    - iOS brackets format: '[DD/MM/YY, HH:MM:SS [a. m./p. m.]] Sender: Message'
    - Multiline messages: seamlessly appended to current active message.
    - System messages detection (e.g. encryption notice, group changes).
    - Attachment detection (<adjunto: ...>, <Media omitted>, etc.).
    - Unicode & emoji support.
    """

    # Android style: 15/11/2026, 8:30 a. m. - Juan: ... OR 15/11/2026, 14:30 - Juan: ...
    ANDROID_PATTERN = re.compile(
        r"^(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?(?:\s+[ap]\.?\s*m\.?)?)\s*-\s*(.+?)$",
        re.IGNORECASE,
    )

    # iOS style: [15/11/26, 8:30:15 a. m.] Juan: ...
    IOS_PATTERN = re.compile(
        r"^\[(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?(?:\s+[ap]\.?\s*m\.?)?)\]\s*(.+?)$",
        re.IGNORECASE,
    )

    ATTACHMENT_PATTERN = re.compile(
        r"<adjunto:\s*(.+?)>|<(?:media|image|video|audio|sticker|document)\s+omitted>|<multimedia omitido>|(?:imagen|audio|video|sticker)\s+omitid[ao]|(\S+\.(?:jpg|jpeg|png|pdf|mp4|opus))\s*\(archivo adjunto\)",
        re.IGNORECASE,
    )

    SYSTEM_PATTERNS = [
        "cifrados de extremo a extremo",
        "cambió el ícono",
        "cambió la descripción",
        "añadió a",
        "eliminó a",
        "salió del grupo",
        "cambió su número de teléfono",
        "creó este grupo",
        "los mensajes temporales",
    ]

    def parse(self, text: str, household_id: str, import_batch_id: str) -> List[SourceItem]:
        if not text:
            return []

        lines = text.splitlines()
        raw_messages: List[dict] = []
        current_msg: Optional[dict] = None

        for line_idx, line in enumerate(lines, start=1):
            stripped_line = line.strip("\ufeff")  # Strip UTF-8 BOM if present

            match = self.ANDROID_PATTERN.match(stripped_line) or self.IOS_PATTERN.match(stripped_line)

            if match:
                if current_msg:
                    raw_messages.append(current_msg)

                date_part, time_part, remainder = match.groups()
                occurred_at = self._parse_datetime(date_part, time_part)

                # Check if remainder has 'Sender: Message' or is a system message
                if ": " in remainder:
                    sender, content = remainder.split(": ", 1)
                else:
                    sender = None
                    content = remainder

                current_msg = {
                    "line_number": line_idx,
                    "sender": sender.strip() if sender else None,
                    "content": content,
                    "occurred_at": occurred_at,
                }
            else:
                if current_msg:
                    # Multiline continuation
                    current_msg["content"] += "\n" + stripped_line
                elif stripped_line.strip():
                    # Orphan text at start of file
                    current_msg = {
                        "line_number": line_idx,
                        "sender": None,
                        "content": stripped_line,
                        "occurred_at": None,
                    }

        if current_msg:
            raw_messages.append(current_msg)

        items: List[SourceItem] = []
        for msg in raw_messages:
            content = msg["content"].strip()
            is_system = self._is_system_message(content, msg["sender"])
            attachment_name = self._extract_attachment_name(content)

            item = SourceItem(
                id="",  # Auto-generated in __post_init__
                household_id=household_id,
                import_batch_id=import_batch_id,
                source_type=SourceType.WHATSAPP_TEXT,
                original_text=content,
                sender=msg["sender"],
                occurred_at=msg["occurred_at"],
                line_number=msg["line_number"],
                is_system_message=is_system,
                attachment_name=attachment_name,
                processing_status=ProcessingStatus.PENDING,
            )
            items.append(item)

        return items

    def _parse_datetime(self, date_str: str, time_str: str) -> Optional[datetime]:
        clean_date = date_str.strip()
        clean_time = time_str.strip().lower().replace(".", "").replace(" ", "")

        formats = [
            ("%d/%m/%Y %H:%M", False),
            ("%d/%m/%y %H:%M", False),
            ("%d/%m/%Y %H:%M:%S", False),
            ("%d/%m/%y %H:%M:%S", False),
            ("%d/%m/%Y %I:%M%p", True),
            ("%d/%m/%y %I:%M%p", True),
            ("%d/%m/%Y %I:%M:%S%p", True),
            ("%d/%m/%y %I:%M:%S%p", True),
        ]

        normalized_time = clean_time.replace("am", "AM").replace("pm", "PM")
        dt_str = f"{clean_date} {normalized_time}"

        for fmt, _ in formats:
            try:
                return datetime.strptime(dt_str, fmt)
            except ValueError:
                continue

        # Fallback to simple date parsing
        try:
            parts = clean_date.split("/")
            if len(parts) == 3:
                day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
                if year < 100:
                    year += 2000
                return datetime(year, month, day)
        except Exception:
            pass

        return None

    def _is_system_message(self, content: str, sender: Optional[str]) -> bool:
        if sender is None:
            return True
        content_lower = content.lower()
        return any(pat in content_lower for pat in self.SYSTEM_PATTERNS)

    def _extract_attachment_name(self, content: str) -> Optional[str]:
        match = self.ATTACHMENT_PATTERN.search(content)
        if match:
            for group in match.groups():
                if group:
                    return group.strip()
        return None
