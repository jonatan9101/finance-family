"use client";

import React, { useEffect, useState } from "react";
import { ImportBatch, api, formatSourceTypeLabel } from "@/lib/api";
import TelegramChannelCard from "@/features/imports/TelegramChannelCard";

interface ImportViewProps {
  householdId: string;
  onImportSuccess?: () => void;
}

export default function ImportView({ householdId, onImportSuccess }: ImportViewProps) {
  const [batches, setBatches] = useState<ImportBatch[]>([]);
  const [txtFile, setTxtFile] = useState<File | null>(null);
  const [imgFile, setImgFile] = useState<File | null>(null);
  const [uploadingTxt, setUploadingTxt] = useState<boolean>(false);
  const [uploadingImg, setUploadingImg] = useState<boolean>(false);
  const [message, setMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadBatches = async () => {
    try {
      const data = await api.listBatches(householdId);
      setBatches(data);
    } catch (err: any) {
      console.error(err);
    }
  };

  useEffect(() => {
    if (householdId) {
      loadBatches();
    }
  }, [householdId]);

  const handleUploadWhatsApp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!txtFile) return;

    try {
      setUploadingTxt(true);
      setMessage(null);
      const res = await api.importWhatsApp(householdId, txtFile);
      setMessage({ type: "success", text: res.message || "Conversación importada exitosamente." });
      setTxtFile(null);
      await loadBatches();
      if (onImportSuccess) onImportSuccess();
    } catch (err: any) {
      setMessage({ type: "error", text: err.message || "Error subiendo archivo de WhatsApp" });
    } finally {
      setUploadingTxt(false);
    }
  };

  const handleUploadReceipt = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!imgFile) return;

    try {
      setUploadingImg(true);
      setMessage(null);
      const res = await api.importReceipt(householdId, imgFile);
      const preview = res.extracted_text_preview
        ? ` | Vista previa: "${res.extracted_text_preview.replace(/\s+/g, " ").slice(0, 140)}"`
        : "";
      setMessage({
        type: "success",
        text: `Comprobante leído correctamente. ${res.candidate_created ? "¡Detectamos un movimiento listo para tu revisión!" : "No encontramos movimientos en este comprobante."}${preview}`,
      });
      setImgFile(null);
      await loadBatches();
      if (onImportSuccess) onImportSuccess();
    } catch (err: any) {
      setMessage({ type: "error", text: err.message || "No pudimos leer este comprobante" });
    } finally {
      setUploadingImg(false);
    }
  };

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-2xl font-bold text-slate-800">Subir Conversaciones y Comprobantes</h2>
        <p className="text-sm text-slate-500">
          Importa chats de WhatsApp o fotos de recibos y facturas para registrar tus movimientos automáticamente.
        </p>
      </div>

      {message && (
        <div
          className={`p-4 rounded-lg text-sm font-medium ${
            message.type === "success"
              ? "bg-emerald-50 border border-emerald-200 text-emerald-800"
              : "bg-rose-50 border border-rose-200 text-rose-800"
          }`}
        >
          {message.text}
        </div>
      )}

      {/* Passive Telegram Group Connection */}
      <TelegramChannelCard householdId={householdId} onChannelUpdated={loadBatches} />

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* WhatsApp TXT Uploader */}
        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-3">
              <span className="p-2.5 bg-emerald-100 text-emerald-700 rounded-lg font-bold text-sm">Chat</span>
              <div>
                <h3 className="font-bold text-slate-800">Chat de WhatsApp (.txt)</h3>
                <p className="text-xs text-slate-400">Exportación sin archivos de chat individual o grupal</p>
              </div>
            </div>

            <form onSubmit={handleUploadWhatsApp} className="mt-5 space-y-4">
              <input
                type="file"
                accept=".txt"
                onChange={(e) => setTxtFile(e.target.files?.[0] || null)}
                className="block w-full text-sm text-slate-500 file:mr-4 file:py-2 file:px-4 file:rounded-md file:border-0 file:text-sm file:font-semibold file:bg-emerald-50 file:text-emerald-700 hover:file:bg-emerald-100"
              />
              <button
                type="submit"
                disabled={!txtFile || uploadingTxt}
                className="w-full py-2.5 px-4 bg-emerald-600 hover:bg-emerald-700 disabled:bg-slate-300 text-white font-medium text-sm rounded-lg shadow-sm transition"
              >
                {uploadingTxt ? "Procesando conversación..." : "Importar Conversación"}
              </button>
            </form>
          </div>
          <p className="text-xs text-slate-400 mt-4">
            Detectamos posibles gastos e ingresos de la conversación para que los revises antes de confirmarlos.
          </p>
        </div>

        {/* Receipt Image Uploader */}
        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-3">
              <span className="p-2.5 bg-blue-100 text-blue-700 rounded-lg font-bold text-sm">Recibo</span>
              <div>
                <h3 className="font-bold text-slate-800">Comprobante o Factura</h3>
                <p className="text-xs text-slate-400">Imágenes JPG, PNG, WEBP o documentos PDF</p>
              </div>
            </div>

            <form onSubmit={handleUploadReceipt} className="mt-5 space-y-4">
              <input
                type="file"
                accept="image/jpeg,image/png,image/jpg,image/webp,application/pdf"
                onChange={(e) => setImgFile(e.target.files?.[0] || null)}
                className="block w-full text-sm text-slate-500 file:mr-4 file:py-2 file:px-4 file:rounded-md file:border-0 file:text-sm file:font-semibold file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100"
              />
              <button
                type="submit"
                disabled={!imgFile || uploadingImg}
                className="w-full py-2.5 px-4 bg-blue-600 hover:bg-blue-700 disabled:bg-slate-300 text-white font-medium text-sm rounded-lg shadow-sm transition"
              >
                {uploadingImg ? "Leyendo comprobante..." : "Subir y Leer Recibo"}
              </button>
            </form>
          </div>
          <p className="text-xs text-slate-400 mt-4">
            Tus archivos se guardan de forma privada y leemos automáticamente el monto, la fecha y el destinatario.
          </p>
        </div>
      </div>

      {/* Batches Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 border-b border-slate-200">
          <h3 className="font-semibold text-slate-800">Archivos Cargados</h3>
        </div>
        {batches.length === 0 ? (
          <div className="p-8 text-center text-slate-400">Aún no se han importado archivos en este hogar.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm text-slate-600">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 font-semibold border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Fecha</th>
                  <th className="px-4 py-3">Archivo</th>
                  <th className="px-4 py-3">Origen</th>
                  <th className="px-4 py-3">Elementos</th>
                  <th className="px-4 py-3">Estado</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {batches.map((b) => (
                  <tr key={b.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3">{b.created_at.split("T")[0]}</td>
                    <td className="px-4 py-3 font-medium text-slate-800">{b.original_filename}</td>
                    <td className="px-4 py-3">
                      {formatSourceTypeLabel(b.source_type)}
                    </td>
                    <td className="px-4 py-3">
                      {b.processed_items} / {b.total_items}
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`inline-block px-2 py-0.5 text-xs font-semibold rounded ${
                          b.status === "completed"
                            ? "bg-emerald-100 text-emerald-800"
                            : b.status === "processing"
                            ? "bg-blue-100 text-blue-800"
                            : "bg-rose-100 text-rose-800"
                        }`}
                      >
                        {b.status === "completed"
                          ? "Completado"
                          : b.status === "processing"
                          ? "Procesando"
                          : b.status === "completed_with_warnings"
                          ? "Con avisos"
                          : "Error"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
