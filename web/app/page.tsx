"use client";

import React, { useEffect, useState } from "react";
import DashboardView from "@/features/dashboard/DashboardView";
import ImportView from "@/features/imports/ImportView";
import ReviewView from "@/features/review/ReviewView";
import AssistantView from "@/features/assistant/AssistantView";
import { Household, api } from "@/lib/api";

type Tab = "dashboard" | "imports" | "review" | "assistant";

export default function HomePage() {
  const [households, setHouseholds] = useState<Household[]>([]);
  const [selectedHouseholdId, setSelectedHouseholdId] = useState<string>("");
  const [activeTab, setActiveTab] = useState<Tab>("dashboard");
  const [loading, setLoading] = useState<boolean>(true);
  const [showCreateModal, setShowCreateModal] = useState<boolean>(false);
  const [newHouseholdName, setNewHouseholdName] = useState<string>("");

  const loadHouseholds = async () => {
    try {
      setLoading(true);
      const list = await api.listHouseholds();
      setHouseholds(list);
      if (list.length > 0 && !selectedHouseholdId) {
        setSelectedHouseholdId(list[0].id);
      }
    } catch (err: any) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadHouseholds();
  }, []);

  const handleCreateHousehold = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newHouseholdName.trim()) return;

    try {
      const created = await api.createHousehold(newHouseholdName.trim());
      setShowCreateModal(false);
      setNewHouseholdName("");
      await loadHouseholds();
      setSelectedHouseholdId(created.id);
    } catch (err: any) {
      alert("Error creando hogar: " + err.message);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-slate-50">
      {/* Top Navigation Bar */}
      <header className="bg-white border-b border-slate-200 sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="p-2 bg-slate-900 text-white rounded-lg font-black text-sm">FF</span>
            <div>
              <h1 className="text-base font-bold text-slate-900 leading-tight">Finanzas Familiares</h1>
              <p className="text-[11px] text-slate-400">Control claro de tus ingresos y gastos</p>
            </div>
          </div>

          {/* Household Selector */}
          <div className="flex items-center gap-2">
            <select
              value={selectedHouseholdId}
              onChange={(e) => setSelectedHouseholdId(e.target.value)}
              className="px-3 py-1.5 bg-slate-100 hover:bg-slate-200 border border-slate-200 text-slate-800 text-xs font-semibold rounded-lg focus:outline-none"
            >
              {households.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name} ({h.default_currency})
                </option>
              ))}
            </select>
            <button
              onClick={() => setShowCreateModal(true)}
              className="px-2.5 py-1.5 bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold rounded-lg shadow-sm transition"
            >
              + Nuevo Hogar
            </button>
          </div>
        </div>

        {/* Tab Navigation */}
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex gap-6 border-t border-slate-100">
          {[
            { id: "dashboard", label: "Resumen" },
            { id: "imports", label: "Subir Recibos y Chats" },
            { id: "review", label: "Por Aprobar" },
            { id: "assistant", label: "Asistente" },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as Tab)}
              className={`py-3 text-sm font-semibold border-b-2 transition ${
                activeTab === tab.id
                  ? "border-slate-900 text-slate-900"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </header>

      {/* Main Content Area */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 flex-1 w-full">
        {loading ? (
          <div className="p-12 text-center text-slate-400">Cargando aplicación...</div>
        ) : !selectedHouseholdId ? (
          <div className="bg-white p-12 text-center rounded-2xl border border-slate-200 shadow-sm space-y-4 max-w-md mx-auto mt-12">
            <h2 className="text-xl font-bold text-slate-800">Bienvenido a Finanzas Familiares</h2>
            <p className="text-sm text-slate-500">
              Para empezar a organizar los ingresos, gastos y comprobantes de tu familia, crea tu primer hogar.
            </p>
            <button
              onClick={() => setShowCreateModal(true)}
              className="px-6 py-2.5 bg-slate-900 hover:bg-slate-800 text-white font-bold text-sm rounded-xl shadow transition"
            >
              Crear Primer Hogar
            </button>
          </div>
        ) : (
          <>
            {activeTab === "dashboard" && (
              <DashboardView
                householdId={selectedHouseholdId}
                canManageAccounts={
                  households.find((h) => h.id === selectedHouseholdId)?.current_user_role === "admin"
                }
              />
            )}
            {activeTab === "imports" && (
              <ImportView
                householdId={selectedHouseholdId}
                onImportSuccess={() => setActiveTab("review")}
              />
            )}
            {activeTab === "review" && (
              <ReviewView
                householdId={selectedHouseholdId}
                onReviewCompleted={() => {}}
              />
            )}
            {activeTab === "assistant" && <AssistantView householdId={selectedHouseholdId} />}
          </>
        )}
      </main>

      {/* Create Household Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-2xl max-w-sm w-full p-6 shadow-xl border border-slate-200">
            <h3 className="text-lg font-bold text-slate-900">Crear Nuevo Hogar</h3>
            <p className="text-xs text-slate-500 mt-1">
              Los movimientos, comprobantes y conversaciones de cada hogar se mantienen completamente privados.
            </p>

            <form onSubmit={handleCreateHousehold} className="mt-4 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Nombre del Hogar</label>
                <input
                  type="text"
                  required
                  placeholder="Ej: Familia Gómez"
                  value={newHouseholdName}
                  onChange={(e) => setNewHouseholdName(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-lg transition"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-xs font-bold bg-slate-900 hover:bg-slate-800 text-white rounded-lg shadow transition"
                >
                  Crear Hogar
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
