const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export type HouseholdRole = "admin" | "member";

export type MovementSourceType =
  | "whatsapp_text"
  | "image"
  | "document"
  | "telegram_text"
  | "telegram_image"
  | "telegram_document";

export type TelegramChannelStatus =
  | "disconnected"
  | "pending_pairing"
  | "active"
  | "paused";

export interface FamilyAccount {
  id: string;
  household_id: string;
  name: string;
  account_type: "savings" | "checking" | "cash" | "credit_card" | "digital_wallet";
  currency: string;
  institution?: string | null;
  last4?: string | null;
  status: "active" | "inactive";
  created_at: string;
}

export interface Household {
  id: string;
  name: string;
  status: string;
  default_currency: string;
  members: string[];
  current_user_role?: HouseholdRole;
  accounts?: FamilyAccount[];
  created_at: string;
}

export interface FinancialEntry {
  id: string;
  household_id: string;
  account_id?: string | null;
  account_name?: string | null;
  movement_type: "income" | "expense";
  amount: string;
  currency: string;
  transaction_date: string;
  category: string;
  description: string;
  review_status: "pending" | "approved" | "discarded";
  source_type: MovementSourceType | string;
  sender?: string | null;
  has_evidence_file?: boolean;
  file_name?: string | null;
  evidence_snippet?: string | null;
  approved_by?: string | null;
  reviewed_at?: string | null;
  discard_reason?: string | null;
}

export interface EvidenceUrlResponse {
  url: string;
  expires_in_seconds: number;
  mime_type: string;
  file_name: string;
}

export interface TelegramChannelStatusResponse {
  provider: "telegram";
  status: TelegramChannelStatus;
  status_label: string;
  chat_title?: string | null;
  linked_at?: string | null;
  pairing_expires_at?: string | null;
  bot_username?: string | null;
  can_manage: boolean;
}

export interface TelegramPairingCodeResponse {
  code: string;
  command: string;
  expires_at: string;
  expires_in_seconds: number;
  bot_username?: string | null;
  status: "pending_pairing";
}

export interface FinancialSummary {
  household_id: string;
  total_income: string;
  total_expense: string;
  net_balance: string;
  approved_count: number;
  pending_count: number;
  discarded_count: number;
}

export interface Citation {
  chunk_id: string;
  source_item_id: string;
  title_or_sender: string;
  date_or_time: string;
  snippet: string;
  formatted_citation: string;
}

export interface AskQuestionResponse {
  household_id: string;
  question: string;
  query_type: "sql" | "rag" | "hybrid";
  answer: string;
  has_sufficient_evidence: boolean;
  citations: Citation[];
  sql_data?: Record<string, unknown> | null;
}

export interface ImportBatch {
  id: string;
  household_id: string;
  source_type: MovementSourceType | string;
  original_filename: string;
  status: string;
  total_items: number;
  processed_items: number;
  error_summary?: string | null;
  created_at: string;
}

export function formatSourceTypeLabel(sourceType: string): string {
  switch (sourceType) {
    case "telegram_text":
      return "Grupo de Telegram";
    case "telegram_image":
    case "telegram_document":
      return "Comprobante de Telegram";
    case "image":
    case "document":
      return "Comprobante cargado";
    case "whatsapp_text":
      return "Chat de WhatsApp";
    default:
      return "Registro del hogar";
  }
}

export class ApiClient {
  private userId: string;

  constructor(userId: string = "user-family-admin") {
    this.userId = userId;
  }

  setUserId(id: string) {
    this.userId = id;
  }

  private headers(extra: Record<string, string> = {}): Record<string, string> {
    return {
      "X-User-Id": this.userId,
      ...extra,
    };
  }

  private async extractErrorMessage(res: Response, fallback: string): Promise<string> {
    try {
      const data = await res.json();
      if (data && typeof data.detail === "string" && data.detail.trim()) {
        return data.detail;
      }
    } catch {
      // Ignore non-JSON error bodies
    }
    return fallback;
  }

  async listHouseholds(): Promise<Household[]> {
    const res = await fetch(`${API_BASE_URL}/api/households`, {
      headers: this.headers(),
    });
    if (!res.ok) throw new Error(await this.extractErrorMessage(res, "Error cargando hogares"));
    return res.json();
  }

  async createHousehold(name: string, defaultCurrency: string = "COP"): Promise<Household> {
    const res = await fetch(`${API_BASE_URL}/api/households`, {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify({ name, default_currency: defaultCurrency }),
    });
    if (!res.ok) throw new Error(await this.extractErrorMessage(res, "Error creando hogar"));
    return res.json();
  }

  async getFinancialSummary(householdId: string): Promise<FinancialSummary> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/reports/summary`, {
      headers: this.headers(),
    });
    if (!res.ok) throw new Error(await this.extractErrorMessage(res, "Error cargando balance"));
    return res.json();
  }

  async listMovements(householdId: string, status?: string): Promise<FinancialEntry[]> {
    const query = status ? `?status=${status}` : "";
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/movements${query}`, {
      headers: this.headers(),
    });
    if (!res.ok) throw new Error(await this.extractErrorMessage(res, "Error cargando movimientos"));
    return res.json();
  }

  async getMovementEvidenceUrl(householdId: string, entryId: string): Promise<EvidenceUrlResponse> {
    const res = await fetch(
      `${API_BASE_URL}/api/households/${householdId}/movements/${entryId}/evidence-url`,
      { headers: this.headers() }
    );
    if (!res.ok) {
      throw new Error(
        await this.extractErrorMessage(res, "No pudimos abrir el comprobante en este momento.")
      );
    }
    return res.json();
  }

  async fetchAuthenticatedEvidenceBlob(pathOrUrl: string): Promise<Blob> {
    const isAbsolute = pathOrUrl.startsWith("http://") || pathOrUrl.startsWith("https://");
    const target = isAbsolute
      ? pathOrUrl
      : `${API_BASE_URL}${pathOrUrl.startsWith("/") ? pathOrUrl : `/${pathOrUrl}`}`;

    // Never leak auth headers to external origins outside API_BASE_URL
    let sendAuthHeaders = !isAbsolute;
    if (isAbsolute) {
      try {
        const targetOrigin = new URL(target).origin;
        const apiOrigin = new URL(API_BASE_URL).origin;
        sendAuthHeaders = targetOrigin === apiOrigin;
      } catch {
        sendAuthHeaders = false;
      }
    }

    const res = await fetch(target, sendAuthHeaders ? { headers: this.headers() } : undefined);
    if (!res.ok) {
      throw new Error("No pudimos descargar la vista previa del comprobante.");
    }
    return res.blob();
  }

  async getTelegramChannelStatus(householdId: string): Promise<TelegramChannelStatusResponse> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/channels/telegram`, {
      headers: this.headers(),
    });
    if (!res.ok) {
      throw new Error(
        await this.extractErrorMessage(res, "No pudimos consultar el estado del grupo de Telegram.")
      );
    }
    return res.json();
  }

  async generateTelegramPairingCode(householdId: string): Promise<TelegramPairingCodeResponse> {
    const res = await fetch(
      `${API_BASE_URL}/api/households/${householdId}/channels/telegram/pairing-code`,
      {
        method: "POST",
        headers: this.headers(),
      }
    );
    if (!res.ok) {
      throw new Error(
        await this.extractErrorMessage(res, "No pudimos generar el código de conexión.")
      );
    }
    return res.json();
  }

  async pauseTelegramChannel(householdId: string): Promise<TelegramChannelStatusResponse> {
    const res = await fetch(
      `${API_BASE_URL}/api/households/${householdId}/channels/telegram/pause`,
      {
        method: "POST",
        headers: this.headers(),
      }
    );
    if (!res.ok) {
      throw new Error(await this.extractErrorMessage(res, "No pudimos pausar la escucha del grupo."));
    }
    return res.json();
  }

  async resumeTelegramChannel(householdId: string): Promise<TelegramChannelStatusResponse> {
    const res = await fetch(
      `${API_BASE_URL}/api/households/${householdId}/channels/telegram/resume`,
      {
        method: "POST",
        headers: this.headers(),
      }
    );
    if (!res.ok) {
      throw new Error(
        await this.extractErrorMessage(res, "No pudimos reanudar la escucha del grupo.")
      );
    }
    return res.json();
  }

  async unlinkTelegramChannel(householdId: string): Promise<TelegramChannelStatusResponse> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/channels/telegram`, {
      method: "DELETE",
      headers: this.headers(),
    });
    if (!res.ok) {
      throw new Error(await this.extractErrorMessage(res, "No pudimos desvincular el grupo."));
    }
    return res.json();
  }

  async listAccounts(householdId: string): Promise<FamilyAccount[]> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/accounts`, {
      headers: this.headers(),
    });
    if (!res.ok) throw new Error(await this.extractErrorMessage(res, "Error cargando cuentas del hogar"));
    return res.json();
  }

  async createAccount(
    householdId: string,
    data: { name: string; account_type: string; institution?: string; last4?: string }
  ): Promise<FamilyAccount> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/accounts`, {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      throw new Error(await this.extractErrorMessage(res, "Error creando cuenta"));
    }
    return res.json();
  }

  async approveMovement(householdId: string, entryId: string, accountId?: string): Promise<FinancialEntry> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/movements/${entryId}/approve`, {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(accountId ? { account_id: accountId } : {}),
    });
    if (!res.ok) {
      throw new Error(await this.extractErrorMessage(res, "Error aprobando movimiento"));
    }
    return res.json();
  }

  async correctMovement(
    householdId: string,
    entryId: string,
    data: { amount: number; category: string; description: string; transaction_date: string; currency?: string; account_id?: string }
  ): Promise<FinancialEntry> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/movements/${entryId}/correct`, {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(await this.extractErrorMessage(res, "Error corrigiendo movimiento"));
    return res.json();
  }

  async discardMovement(householdId: string, entryId: string, reason: string): Promise<FinancialEntry> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/movements/${entryId}/discard`, {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify({ reason }),
    });
    if (!res.ok) throw new Error(await this.extractErrorMessage(res, "Error descartando movimiento"));
    return res.json();
  }

  async importWhatsApp(householdId: string, file: File): Promise<{ message?: string }> {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/imports/whatsapp`, {
      method: "POST",
      headers: this.headers(),
      body: formData,
    });
    if (!res.ok) {
      throw new Error(await this.extractErrorMessage(res, "Error importando archivo de WhatsApp"));
    }
    return res.json();
  }

  async importReceipt(
    householdId: string,
    file: File
  ): Promise<{ extracted_text_preview?: string; candidate_created?: boolean; message?: string }> {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/imports/receipt`, {
      method: "POST",
      headers: this.headers(),
      body: formData,
    });
    if (!res.ok) {
      throw new Error(await this.extractErrorMessage(res, "No pudimos procesar el comprobante"));
    }
    return res.json();
  }

  async listBatches(householdId: string): Promise<ImportBatch[]> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/imports`, {
      headers: this.headers(),
    });
    if (!res.ok) {
      throw new Error(await this.extractErrorMessage(res, "Error cargando historial de archivos"));
    }
    return res.json();
  }

  async askAi(householdId: string, question: string, topK: number = 5): Promise<AskQuestionResponse> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/ai/ask`, {
      method: "POST",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify({ question, top_k: topK }),
    });
    if (!res.ok) {
      throw new Error(
        await this.extractErrorMessage(res, "No pudimos responder tu pregunta en este momento.")
      );
    }
    return res.json();
  }

  async downloadMovementsCsv(householdId: string): Promise<Blob> {
    const res = await fetch(`${API_BASE_URL}/api/households/${householdId}/exports/csv`, {
      headers: this.headers(),
    });
    if (!res.ok) {
      throw new Error(await this.extractErrorMessage(res, "No pudimos exportar los movimientos."));
    }
    return res.blob();
  }

  getExportCsvUrl(householdId: string): string {
    return `${API_BASE_URL}/api/households/${householdId}/exports/csv`;
  }
}

export const api = new ApiClient();
