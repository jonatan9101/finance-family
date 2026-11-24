"use client";

import React, { useState } from "react";
import { AskQuestionResponse, api } from "@/lib/api";

interface AssistantViewProps {
  householdId: string;
}

export default function AssistantView({ householdId }: AssistantViewProps) {
  const [question, setQuestion] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [response, setResponse] = useState<AskQuestionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const exampleQuestions = [
    "¿Cuánto gastamos en total en la casa?",
    "¿Quién mencionó comprar en el Éxito?",
    "¿Qué se acordó sobre la matrícula del colegio en la conversación?",
    "¿Cuánto pagamos de servicios públicos?",
  ];

  const handleAsk = async (qText?: string) => {
    const q = (qText || question).trim();
    if (!q) return;

    try {
      setLoading(true);
      setError(null);
      const res = await api.askAi(householdId, q);
      setResponse(res);
      if (qText) setQuestion(qText);
    } catch (err: any) {
      setError(err.message || "Error al realizar la consulta");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl mx-auto">
      <div>
        <h2 className="text-2xl font-bold text-slate-800">Asistente Financiero</h2>
        <p className="text-sm text-slate-500">
          Pregúntame sobre tus gastos por categoría, tu balance o detalles de tus recibos y conversaciones.
        </p>
      </div>

      {/* Input box */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm space-y-4">
        <div className="flex gap-2">
          <input
            type="text"
            placeholder="Pregunta sobre presupuestos, compras, conversaciones o comprobantes..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleAsk()}
            className="flex-1 px-4 py-3 border border-slate-200 rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
          />
          <button
            onClick={() => handleAsk()}
            disabled={!question.trim() || loading}
            className="px-6 py-3 bg-slate-900 hover:bg-slate-800 disabled:bg-slate-300 text-white font-bold text-sm rounded-xl shadow transition"
          >
            {loading ? "Consultando..." : "Preguntar"}
          </button>
        </div>

        {/* Suggestion chips */}
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <span className="text-xs font-semibold text-slate-400">Ejemplos:</span>
          {exampleQuestions.map((ex, i) => (
            <button
              key={i}
              onClick={() => handleAsk(ex)}
              className="text-xs bg-slate-100 hover:bg-slate-200 text-slate-700 px-3 py-1 rounded-full transition"
            >
              {ex}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">
          {error}
        </div>
      )}

      {/* Response Card */}
      {response && (
        <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm space-y-5">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
                Basado en:
              </span>
              <span
                className={`inline-block px-2.5 py-0.5 text-xs font-bold rounded-full ${
                  response.query_type === "sql"
                    ? "bg-purple-100 text-purple-800"
                    : response.query_type === "rag"
                    ? "bg-blue-100 text-blue-800"
                    : "bg-emerald-100 text-emerald-800"
                }`}
              >
                {response.query_type === "sql"
                  ? "Resumen de movimientos"
                  : response.query_type === "rag"
                  ? "Comprobantes y chats"
                  : "Balance y comprobantes"}
              </span>
            </div>
            {!response.has_sufficient_evidence && (
              <span className="text-xs font-bold text-amber-700 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">
                Sin información suficiente
              </span>
            )}
          </div>

          <div>
            <p className="text-xs font-semibold text-slate-400">Pregunta:</p>
            <p className="text-sm font-semibold text-slate-800 mt-0.5">{response.question}</p>
          </div>

          <div className="p-4 bg-slate-50 rounded-xl border border-slate-100 text-slate-800 text-sm leading-relaxed whitespace-pre-wrap">
            {response.answer}
          </div>

          {/* Citations section */}
          {response.citations && response.citations.length > 0 && (
            <div className="space-y-3 pt-2">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Respaldo en tus documentos ({response.citations.length})
              </h4>
              <div className="grid grid-cols-1 gap-2.5">
                {response.citations.map((c, idx) => (
                  <div
                    key={idx}
                    className="p-3 bg-slate-50/80 rounded-lg border border-slate-200/80 text-xs text-slate-600 flex flex-col gap-1"
                  >
                    <div className="flex justify-between items-center text-slate-500 font-semibold">
                      <span>{c.formatted_citation}</span>
                      <span>{c.date_or_time}</span>
                    </div>
                    <p className="italic text-slate-700 mt-1">"{c.snippet}"</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
