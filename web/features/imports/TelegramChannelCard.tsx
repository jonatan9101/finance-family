"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  TelegramChannelStatusResponse,
  TelegramPairingCodeResponse,
  api,
} from "@/lib/api";

interface TelegramChannelCardProps {
  householdId: string;
  onChannelUpdated?: () => void;
}

function formatCountdown(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

export default function TelegramChannelCard({
  householdId,
  onChannelUpdated,
}: TelegramChannelCardProps) {
  const [channel, setChannel] = useState<TelegramChannelStatusResponse | null>(null);
  const [pairing, setPairing] = useState<TelegramPairingCodeResponse | null>(null);
  const [remainingSeconds, setRemainingSeconds] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(true);
  const [busy, setBusy] = useState<boolean>(false);
  const [copied, setCopied] = useState<boolean>(false);
  const [showUnlinkConfirm, setShowUnlinkConfirm] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadStatus = useCallback(async (silent: boolean = false) => {
    try {
      if (!silent) {
        setLoading(true);
      }
      setError(null);
      const data = await api.getTelegramChannelStatus(householdId);
      setChannel(data);
      if (
        data.status === "active" ||
        data.status === "paused" ||
        data.status === "disconnected"
      ) {
        setPairing(null);
        setRemainingSeconds(0);
      } else if (data.status === "pending_pairing" && data.pairing_expires_at) {
        setPairing((prev) => {
          if (!prev) return null;
          const serverExpMs = new Date(data.pairing_expires_at as string).getTime();
          const localExpMs = new Date(prev.expires_at).getTime();
          if (Math.abs(serverExpMs - localExpMs) > 2000 || serverExpMs <= Date.now()) {
            setRemainingSeconds(0);
            return null;
          }
          return prev;
        });
      }
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "No pudimos consultar el estado del grupo de Telegram.";
      setError(msg);
    } finally {
      if (!silent) {
        setLoading(false);
      }
    }
  }, [householdId]);

  useEffect(() => {
    if (householdId) {
      setPairing(null);
      setShowUnlinkConfirm(false);
      setFeedback(null);
      loadStatus();
    }
  }, [householdId, loadStatus]);

  useEffect(() => {
    if (!pairing) return;
    const expiresAtMs = new Date(pairing.expires_at).getTime();

    const updateTimer = () => {
      const diff = Math.max(0, Math.ceil((expiresAtMs - Date.now()) / 1000));
      setRemainingSeconds(diff);
      if (diff === 0) {
        setPairing(null);
        loadStatus(true);
      }
    };

    updateTimer();
    const timerId = window.setInterval(updateTimer, 1000);
    return () => window.clearInterval(timerId);
  }, [pairing, loadStatus]);

  useEffect(() => {
    if (!showUnlinkConfirm) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) {
        setShowUnlinkConfirm(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [showUnlinkConfirm, busy]);

  const handleGenerateCode = async () => {
    try {
      setBusy(true);
      setError(null);
      setFeedback(null);
      const res = await api.generateTelegramPairingCode(householdId);
      setPairing(res);
      setRemainingSeconds(res.expires_in_seconds);
      await loadStatus(true);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "No pudimos generar el código de conexión."
      );
    } finally {
      setBusy(false);
    }
  };

  const handleCopyCommand = async () => {
    if (!pairing) return;
    try {
      await navigator.clipboard.writeText(pairing.command);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("No pudimos copiar automáticamente. Puedes seleccionar y copiar el comando manualmente.");
    }
  };

  const handlePause = async () => {
    try {
      setBusy(true);
      setError(null);
      const updated = await api.pauseTelegramChannel(householdId);
      setChannel(updated);
      setFeedback("La escucha quedó en pausa. Los mensajes enviados mientras esté pausada no se registrarán.");
      if (onChannelUpdated) onChannelUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No pudimos pausar la escucha.");
    } finally {
      setBusy(false);
    }
  };

  const handleResume = async () => {
    try {
      setBusy(true);
      setError(null);
      const updated = await api.resumeTelegramChannel(householdId);
      setChannel(updated);
      setFeedback("La escucha está activa nuevamente para nuevos mensajes e imágenes.");
      if (onChannelUpdated) onChannelUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No pudimos reanudar la escucha.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmUnlink = async () => {
    try {
      setBusy(true);
      setError(null);
      const updated = await api.unlinkTelegramChannel(householdId);
      setChannel(updated);
      setPairing(null);
      setShowUnlinkConfirm(false);
      setFeedback(
        "Grupo desvinculado. Tus movimientos, comprobantes y conversaciones anteriores permanecen intactos."
      );
      if (onChannelUpdated) onChannelUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No pudimos desvincular el grupo.");
    } finally {
      setBusy(false);
    }
  };

  const statusBadgeClass =
    channel?.status === "active"
      ? "bg-emerald-100 text-emerald-800 border border-emerald-200"
      : channel?.status === "paused"
      ? "bg-amber-100 text-amber-800 border border-amber-200"
      : channel?.status === "pending_pairing"
      ? "bg-sky-100 text-sky-800 border border-sky-200"
      : "bg-slate-100 text-slate-600 border border-slate-200";

  return (
    <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="p-2.5 bg-sky-100 text-sky-700 rounded-lg font-bold text-sm">
            Telegram
          </span>
          <div>
            <h3 className="font-bold text-slate-800">Grupo familiar de Telegram</h3>
            <p className="text-xs text-slate-500">
              Captura automática en modo solo lectura de mensajes e imágenes de comprobantes del grupo familiar.
            </p>
          </div>
        </div>

        {!loading && channel && (
          <span className={`self-start sm:self-center px-3 py-1 rounded-full text-xs font-semibold ${statusBadgeClass}`}>
            {channel.status_label}
          </span>
        )}
      </div>

      {error && (
        <div className="p-3 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg text-xs font-medium">
          {error}
        </div>
      )}

      {feedback && (
        <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 rounded-lg text-xs font-medium">
          {feedback}
        </div>
      )}

      {loading ? (
        <div className="py-4 text-sm text-slate-400">Consultando estado de conexión...</div>
      ) : !channel ? (
        <div className="py-4 text-sm text-slate-400">
          No pudimos obtener información de la conexión en este momento.
        </div>
      ) : (
        <div className="space-y-4">
          {(channel.status === "active" || channel.status === "paused") && (
            <div className="p-4 bg-slate-50 rounded-lg border border-slate-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
              <div className="space-y-1 text-xs text-slate-600">
                <p>
                  <span className="font-semibold text-slate-800">Grupo conectado:</span>{" "}
                  {channel.chat_title || "Grupo familiar de Telegram"}
                </p>
                {channel.linked_at && (
                  <p>
                    <span className="font-semibold text-slate-800">Conectado desde:</span>{" "}
                    {channel.linked_at.split("T")[0]}
                  </p>
                )}
                <p className="text-slate-500">
                  El asistente permanece en silencio en el chat y envía todos los gastos o ingresos detectados a la bandeja &ldquo;Por Aprobar&rdquo;.
                </p>
              </div>

              {channel.can_manage ? (
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  {channel.status === "active" ? (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handlePause}
                      className="px-3.5 py-2 text-xs font-semibold bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200 rounded-lg transition disabled:opacity-50"
                    >
                      Pausar escucha
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handleResume}
                      className="px-3.5 py-2 text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg transition disabled:opacity-50"
                    >
                      Reanudar escucha
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setShowUnlinkConfirm(true)}
                    className="px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 border border-rose-200 rounded-lg transition disabled:opacity-50"
                  >
                    Desvincular grupo
                  </button>
                </div>
              ) : (
                <p className="text-xs text-slate-400 italic">
                  Solo el administrador del hogar puede pausar o desvincular el grupo.
                </p>
              )}
            </div>
          )}

          {(channel.status === "disconnected" || channel.status === "pending_pairing") && (
            <div className="space-y-4">
              {!pairing ? (
                <div className="p-4 bg-slate-50 rounded-lg border border-slate-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
                  <div className="space-y-1 text-xs text-slate-600">
                    <p className="font-semibold text-slate-800">
                      {channel.status === "pending_pairing"
                        ? "Hay una conexión pendiente por confirmar en Telegram."
                        : "Aún no has conectado un grupo de Telegram a este hogar."}
                    </p>
                    <p>
                      Conecta un grupo familiar en 3 pasos para capturar automáticamente gastos, ingresos y fotos de comprobantes sin exportarlos manualmente.
                    </p>
                  </div>

                  {channel.can_manage ? (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handleGenerateCode}
                      className="shrink-0 px-4 py-2.5 bg-sky-600 hover:bg-sky-700 disabled:bg-slate-300 text-white font-semibold text-xs rounded-lg shadow-sm transition"
                    >
                      {busy
                        ? "Generando código..."
                        : channel.status === "pending_pairing"
                        ? "Generar nuevo código"
                        : "Conectar Grupo de Telegram"}
                    </button>
                  ) : (
                    <p className="text-xs text-slate-400 italic shrink-0">
                      Solo el administrador del hogar puede conectar un grupo.
                    </p>
                  )}
                </div>
              ) : (
                <div className="p-5 bg-sky-50/70 rounded-xl border border-sky-200 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="font-bold text-sm text-slate-900">
                      Conecta tu grupo en 3 pasos simples
                    </h4>
                    <span className="px-2.5 py-1 bg-white border border-sky-200 text-sky-800 text-xs font-bold rounded-full">
                      Válido por {formatCountdown(remainingSeconds)}
                    </span>
                  </div>

                  <ol className="space-y-2.5 text-xs text-slate-700 list-decimal list-inside">
                    <li>
                      Agrega{" "}
                      <span className="font-semibold text-slate-900">
                        {pairing.bot_username ? `@${pairing.bot_username}` : "el asistente familiar"}
                      </span>{" "}
                      a tu grupo de Telegram.
                    </li>
                    <li>
                      Envía <span className="font-semibold">una sola vez</span> el siguiente mensaje en el grupo:
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <code className="px-3 py-2 bg-white border border-sky-300 rounded-lg font-mono text-sm font-bold text-slate-900 select-all">
                          {pairing.command}
                        </code>
                        <button
                          type="button"
                          onClick={handleCopyCommand}
                          className="px-3 py-2 bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold rounded-lg transition"
                        >
                          {copied ? "¡Copiado!" : "Copiar comando"}
                        </button>
                      </div>
                    </li>
                    <li>
                      Cuando el asistente confirme la conexión en el grupo, pulsa{" "}
                      <span className="font-semibold">&ldquo;Verificar conexión&rdquo;</span> para ver el estado{" "}
                      <span className="font-semibold text-emerald-700">
                        &ldquo;Escuchando mensajes e imágenes&rdquo;
                      </span>
                      .
                    </li>
                  </ol>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-sky-200/70">
                    <p className="text-[11px] text-slate-500">
                      El código es de un solo uso y caduca en 10 minutos.
                    </p>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={handleGenerateCode}
                        className="px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-white rounded-lg border border-slate-300 transition"
                      >
                        Generar otro código
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => loadStatus(false)}
                        className="px-3.5 py-1.5 text-xs font-bold bg-sky-600 hover:bg-sky-700 text-white rounded-lg transition"
                      >
                        Verificar conexión
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Unlink Confirmation Modal */}
      {showUnlinkConfirm && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="unlink-telegram-modal-title"
          className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50"
        >
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl border border-slate-200 space-y-4">
            <h4 id="unlink-telegram-modal-title" className="text-lg font-bold text-slate-900">
              ¿Desvincular grupo de Telegram?
            </h4>
            <p className="text-xs text-slate-600 leading-relaxed">
              Dejaremos de recibir nuevos mensajes y comprobantes de este grupo. Ninguno de tus movimientos aprobados, candidatos pendientes ni comprobantes guardados se eliminará.
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => setShowUnlinkConfirm(false)}
                className="px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-lg transition"
              >
                Cancelar
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={handleConfirmUnlink}
                className="px-4 py-2 text-xs font-bold bg-rose-600 hover:bg-rose-700 text-white rounded-lg shadow transition"
              >
                {busy ? "Desvinculando..." : "Sí, desvincular grupo"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
