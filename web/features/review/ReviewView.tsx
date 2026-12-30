"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { FamilyAccount, FinancialEntry, api, formatSourceTypeLabel } from "@/lib/api";

interface ReviewViewProps {
  householdId: string;
  onReviewCompleted?: () => void;
}

export default function ReviewView({ householdId, onReviewCompleted }: ReviewViewProps) {
  const [candidates, setCandidates] = useState<FinancialEntry[]>([]);
  const [accounts, setAccounts] = useState<FamilyAccount[]>([]);
  const [selectedAccounts, setSelectedAccounts] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Correction Modal State
  const [selectedEntry, setSelectedEntry] = useState<FinancialEntry | null>(null);
  const [correctAmount, setCorrectAmount] = useState<string>("");
  const [correctCat, setCorrectCat] = useState<string>("");
  const [correctDesc, setCorrectDesc] = useState<string>("");
  const [correctDate, setCorrectDate] = useState<string>("");
  const [correctAccountId, setCorrectAccountId] = useState<string>("");

  // Discard Modal State
  const [discardEntry, setDiscardEntry] = useState<FinancialEntry | null>(null);
  const [discardReason, setDiscardReason] = useState<string>("");

  // Private Evidence Preview Modal State
  const [evidenceEntry, setEvidenceEntry] = useState<FinancialEntry | null>(null);
  const [evidencePreviewUrl, setEvidencePreviewUrl] = useState<string | null>(null);
  const [evidenceMimeType, setEvidenceMimeType] = useState<string>("");
  const [evidenceFileName, setEvidenceFileName] = useState<string>("");
  const [loadingEvidence, setLoadingEvidence] = useState<boolean>(false);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);
  const evidenceRequestIdRef = useRef<number>(0);
  const activeBlobUrlRef = useRef<string | null>(null);

  const revokeActiveBlobUrl = useCallback(() => {
    if (activeBlobUrlRef.current) {
      URL.revokeObjectURL(activeBlobUrlRef.current);
      activeBlobUrlRef.current = null;
    }
  }, []);

  const closeEvidenceModal = useCallback(() => {
    evidenceRequestIdRef.current += 1;
    revokeActiveBlobUrl();
    setEvidenceEntry(null);
    setEvidencePreviewUrl(null);
    setEvidenceMimeType("");
    setEvidenceFileName("");
    setEvidenceError(null);
    setLoadingEvidence(false);
  }, [revokeActiveBlobUrl]);

  useEffect(() => {
    return () => {
      evidenceRequestIdRef.current += 1;
      revokeActiveBlobUrl();
    };
  }, [revokeActiveBlobUrl]);

  useEffect(() => {
    if (!evidenceEntry) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        closeEvidenceModal();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [evidenceEntry, closeEvidenceModal]);

  const openEvidenceModal = async (entry: FinancialEntry) => {
    const requestId = ++evidenceRequestIdRef.current;
    revokeActiveBlobUrl();
    setEvidenceEntry(entry);
    setEvidencePreviewUrl(null);
    setEvidenceMimeType("");
    setEvidenceFileName("");
    setEvidenceError(null);
    setLoadingEvidence(true);

    try {
      const info = await api.getMovementEvidenceUrl(householdId, entry.id);
      if (evidenceRequestIdRef.current !== requestId) {
        return;
      }
      setEvidenceMimeType(info.mime_type);
      setEvidenceFileName(info.file_name);

      if (info.url.startsWith("http://") || info.url.startsWith("https://")) {
        setEvidencePreviewUrl(info.url);
      } else {
        const blob = await api.fetchAuthenticatedEvidenceBlob(info.url);
        if (evidenceRequestIdRef.current !== requestId) {
          return;
        }
        const objectUrl = URL.createObjectURL(blob);
        activeBlobUrlRef.current = objectUrl;
        setEvidencePreviewUrl(objectUrl);
      }
    } catch (err) {
      if (evidenceRequestIdRef.current !== requestId) {
        return;
      }
      setEvidenceError(
        err instanceof Error
          ? err.message
          : "No pudimos cargar el comprobante en este momento."
      );
    } finally {
      if (evidenceRequestIdRef.current === requestId) {
        setLoadingEvidence(false);
      }
    }
  };

  const loadPending = async () => {
    try {
      setLoading(true);
      setError(null);
      const [data, accData] = await Promise.all([
        api.listMovements(householdId, "pending"),
        api.listAccounts(householdId),
      ]);
      const activeAccounts = accData.filter((a) => a.status === "active");
      setCandidates(data);
      setAccounts(activeAccounts);
      const defaultAccId = activeAccounts[0]?.id || "";
      const initialSelection: Record<string, string> = {};
      data.forEach((m) => {
        initialSelection[m.id] = m.account_id || defaultAccId;
      });
      setSelectedAccounts(initialSelection);
    } catch (err: any) {
      setError(err.message || "Error cargando movimientos pendientes");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (householdId) {
      loadPending();
    }
  }, [householdId]);

  const handleApprove = async (id: string) => {
    try {
      const accountId = selectedAccounts[id] || accounts[0]?.id;
      await api.approveMovement(householdId, id, accountId);
      await loadPending();
      if (onReviewCompleted) onReviewCompleted();
    } catch (err: any) {
      alert("Error aprobando movimiento: " + err.message);
    }
  };

  const openCorrectModal = (entry: FinancialEntry) => {
    setSelectedEntry(entry);
    setCorrectAmount(entry.amount);
    setCorrectCat(entry.category);
    setCorrectDesc(entry.description);
    setCorrectDate(entry.transaction_date);
    setCorrectAccountId(selectedAccounts[entry.id] || entry.account_id || accounts[0]?.id || "");
  };

  const handleSaveCorrection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedEntry) return;

    try {
      await api.correctMovement(householdId, selectedEntry.id, {
        amount: parseFloat(correctAmount),
        category: correctCat,
        description: correctDesc,
        transaction_date: correctDate,
        currency: selectedEntry.currency,
        account_id: correctAccountId || undefined,
      });
      setSelectedEntry(null);
      await loadPending();
      if (onReviewCompleted) onReviewCompleted();
    } catch (err: any) {
      alert("Error al corregir: " + err.message);
    }
  };

  const handleSaveDiscard = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!discardEntry || !discardReason.trim()) return;

    try {
      await api.discardMovement(householdId, discardEntry.id, discardReason);
      setDiscardEntry(null);
      setDiscardReason("");
      await loadPending();
      if (onReviewCompleted) onReviewCompleted();
    } catch (err: any) {
      alert("Error al descartar: " + err.message);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-800">Movimientos por Aprobar</h2>
        <p className="text-sm text-slate-500">
          Revisa cada movimiento detectado antes de sumarlo a tu balance. Solo tú decides qué se aprueba, corrige o descarta.
        </p>
      </div>

      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">
          {error}
        </div>
      )}

      {loading ? (
        <div className="p-8 text-center text-slate-400">Cargando candidatos pendientes...</div>
      ) : candidates.length === 0 ? (
        <div className="bg-white p-12 text-center rounded-xl border border-slate-200 shadow-sm space-y-3">
          <p className="text-4xl">🎉</p>
          <h3 className="text-lg font-bold text-slate-800">Todo al día</h3>
          <p className="text-sm text-slate-500 max-w-md mx-auto">
            No hay movimientos pendientes de revisión. Cuando importes nuevas conversaciones o recibos,
            los candidatos extraídos aparecerán aquí para tu confirmación.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {candidates.map((c) => (
            <div
              key={c.id}
              className="bg-white p-5 rounded-xl border border-amber-200 shadow-sm flex flex-col justify-between"
            >
              <div>
                <div className="flex justify-between items-start gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`inline-block px-2 py-0.5 text-xs font-bold rounded ${
                          c.movement_type === "income"
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-rose-100 text-rose-800"
                        }`}
                      >
                        {c.movement_type === "income" ? "Ingreso Detectado" : "Gasto Detectado"}
                      </span>
                      <span className="inline-block px-2 py-0.5 text-xs font-medium rounded bg-sky-50 text-sky-800 border border-sky-200">
                        {formatSourceTypeLabel(c.source_type)}
                      </span>
                    </div>
                    <h3 className="font-bold text-slate-900 mt-2 text-lg">{c.description}</h3>
                  </div>
                  <p className="text-xl font-extrabold text-slate-900">
                    $ {parseFloat(c.amount).toLocaleString("es-CO", { minimumFractionDigits: 2 })} COP
                  </p>
                </div>

                <div className="mt-3 space-y-1.5 text-xs text-slate-500">
                  <p>
                    <span className="font-semibold text-slate-700">Fecha:</span> {c.transaction_date}
                  </p>
                  {c.sender && (
                    <p>
                      <span className="font-semibold text-slate-700">Enviado por:</span> {c.sender}
                    </p>
                  )}
                  <p>
                    <span className="font-semibold text-slate-700">Categoría sugerida:</span>{" "}
                    <span className="bg-slate-100 text-slate-700 px-2 py-0.5 rounded font-medium">
                      {c.category}
                    </span>
                  </p>
                  <div className="pt-1">
                    <label className="block font-semibold text-slate-700 mb-1">
                      Asentar en cuenta:
                    </label>
                    <select
                      value={selectedAccounts[c.id] || ""}
                      onChange={(e) =>
                        setSelectedAccounts((prev) => ({ ...prev, [c.id]: e.target.value }))
                      }
                      className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg text-xs text-slate-800 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900"
                    >
                      {accounts.map((acc) => (
                        <option key={acc.id} value={acc.id}>
                          {acc.name}
                          {acc.last4 ? ` (•••• ${acc.last4})` : ""}
                        </option>
                      ))}
                    </select>
                  </div>
                  {c.evidence_snippet && (
                    <div className="mt-2 p-2.5 bg-slate-50 rounded border border-slate-100 italic text-slate-600">
                      &ldquo;{c.evidence_snippet}&rdquo;
                    </div>
                  )}
                  {c.has_evidence_file && (
                    <div className="pt-2">
                      <button
                        type="button"
                        onClick={() => openEvidenceModal(c)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-sky-700 bg-sky-50 hover:bg-sky-100 border border-sky-200 rounded-lg transition"
                      >
                        Ver comprobante
                      </button>
                    </div>
                  )}
                </div>
              </div>

              <div className="mt-5 pt-4 border-t border-slate-100 flex items-center justify-end gap-2">
                <button
                  onClick={() => setDiscardEntry(c)}
                  className="px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50 rounded-lg transition"
                >
                  Descartar
                </button>
                <button
                  onClick={() => openCorrectModal(c)}
                  className="px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 rounded-lg transition"
                >
                  Corregir
                </button>
                <button
                  onClick={() => handleApprove(c.id)}
                  className="px-4 py-1.5 text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg shadow-sm transition"
                >
                  Aprobar
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Correct Modal */}
      {selectedEntry && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl border border-slate-200">
            <h3 className="text-lg font-bold text-slate-900">Corregir Movimiento</h3>
            <p className="text-xs text-slate-500 mt-1">
              Ajusta los datos que necesites antes de aprobar este movimiento.
            </p>

            <form onSubmit={handleSaveCorrection} className="mt-4 space-y-3.5">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Monto (COP)</label>
                <input
                  type="number"
                  step="0.01"
                  required
                  value={correctAmount}
                  onChange={(e) => setCorrectAmount(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Descripción</label>
                <input
                  type="text"
                  required
                  value={correctDesc}
                  onChange={(e) => setCorrectDesc(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Categoría</label>
                <input
                  type="text"
                  required
                  value={correctCat}
                  onChange={(e) => setCorrectCat(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Fecha</label>
                <input
                  type="date"
                  required
                  value={correctDate}
                  onChange={(e) => setCorrectDate(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Cuenta del hogar</label>
                <select
                  required
                  value={correctAccountId}
                  onChange={(e) => setCorrectAccountId(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-slate-900"
                >
                  {accounts.map((acc) => (
                    <option key={acc.id} value={acc.id}>
                      {acc.name}
                      {acc.last4 ? ` (•••• ${acc.last4})` : ""}
                    </option>
                  ))}
                </select>
              </div>

              <div className="mt-6 flex justify-end gap-2 pt-3 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setSelectedEntry(null)}
                  className="px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-lg transition"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-xs font-bold bg-slate-900 hover:bg-slate-800 text-white rounded-lg shadow transition"
                >
                  Guardar Cambios
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Evidence Preview Modal */}
      {evidenceEntry && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="evidence-modal-title"
          className="fixed inset-0 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4 z-50"
        >
          <div className="bg-white rounded-2xl max-w-2xl w-full p-6 shadow-xl border border-slate-200 space-y-4 max-h-[90vh] flex flex-col">
            <div className="flex items-start justify-between gap-3 border-b border-slate-100 pb-3">
              <div>
                <h3 id="evidence-modal-title" className="text-lg font-bold text-slate-900">
                  Comprobante original
                </h3>
                <p className="text-xs text-slate-500">
                  {evidenceEntry.description} · {formatSourceTypeLabel(evidenceEntry.source_type)}
                  {evidenceFileName ? ` · ${evidenceFileName}` : ""}
                </p>
              </div>
              <button
                type="button"
                onClick={closeEvidenceModal}
                className="px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-lg transition"
              >
                Cerrar
              </button>
            </div>

            <div className="flex-1 overflow-auto min-h-[260px] flex items-center justify-center bg-slate-50 rounded-xl border border-slate-200 p-3">
              {loadingEvidence ? (
                <p className="text-sm text-slate-400">Cargando vista previa privada...</p>
              ) : evidenceError ? (
                <p className="text-sm text-rose-700 font-medium text-center">{evidenceError}</p>
              ) : evidencePreviewUrl ? (
                evidenceMimeType === "application/pdf" ? (
                  <iframe
                    src={evidencePreviewUrl}
                    title={evidenceFileName || "Comprobante PDF"}
                    sandbox="allow-same-origin"
                    referrerPolicy="no-referrer"
                    className="w-full h-[65vh] rounded-lg border border-slate-200 bg-white"
                  />
                ) : (
                  <img
                    src={evidencePreviewUrl}
                    alt={evidenceFileName || "Comprobante"}
                    className="max-h-[65vh] max-w-full object-contain rounded-lg"
                  />
                )
              ) : (
                <p className="text-sm text-slate-400">No hay vista previa disponible.</p>
              )}
            </div>

            <p className="text-[11px] text-slate-400 text-right">
              Acceso privado temporal únicamente para integrantes de este hogar.
            </p>
          </div>
        </div>
      )}

      {/* Discard Modal */}
      {discardEntry && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl border border-slate-200">
            <h3 className="text-lg font-bold text-slate-900">Descartar Movimiento</h3>
            <p className="text-xs text-slate-500 mt-1">
              Indica brevemente por qué descartas este movimiento para llevar un mejor control.
            </p>

            <form onSubmit={handleSaveDiscard} className="mt-4 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Motivo</label>
                <textarea
                  required
                  rows={3}
                  placeholder="Ej: Mensaje hipotético, no fue un gasto real, o duplicado"
                  value={discardReason}
                  onChange={(e) => setDiscardReason(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-rose-600"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setDiscardEntry(null)}
                  className="px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-lg transition"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-xs font-bold bg-rose-600 hover:bg-rose-700 text-white rounded-lg shadow transition"
                >
                  Confirmar Descarte
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
