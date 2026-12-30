"use client";

import React, { useEffect, useState } from "react";
import { FamilyAccount, FinancialEntry, FinancialSummary, api } from "@/lib/api";

interface DashboardViewProps {
  householdId: string;
  canManageAccounts?: boolean;
}

const ACCOUNT_TYPE_LABELS: Record<string, string> = {
  savings: "Ahorros",
  checking: "Corriente",
  cash: "Efectivo",
  credit_card: "Tarjeta de crédito",
  digital_wallet: "Billetera digital",
};

export default function DashboardView({
  householdId,
  canManageAccounts = true,
}: DashboardViewProps) {
  const [summary, setSummary] = useState<FinancialSummary | null>(null);
  const [movements, setMovements] = useState<FinancialEntry[]>([]);
  const [accounts, setAccounts] = useState<FamilyAccount[]>([]);
  const [filterStatus, setFilterStatus] = useState<string>("approved");
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [showAccountModal, setShowAccountModal] = useState<boolean>(false);
  const [newAccName, setNewAccName] = useState<string>("");
  const [newAccType, setNewAccType] = useState<string>("savings");
  const [newAccInst, setNewAccInst] = useState<string>("");
  const [newAccLast4, setNewAccLast4] = useState<string>("");

  const loadData = async () => {
    try {
      setLoading(true);
      setError(null);
      const [sumData, movesData, accData] = await Promise.all([
        api.getFinancialSummary(householdId),
        api.listMovements(householdId, filterStatus || undefined),
        api.listAccounts(householdId),
      ]);
      setSummary(sumData);
      setMovements(movesData);
      setAccounts(accData);
    } catch (err: any) {
      setError(err.message || "Error cargando resumen");
    } finally {
      setLoading(false);
    }
  };

  const handleCreateAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newAccName.trim()) return;
    try {
      await api.createAccount(householdId, {
        name: newAccName.trim(),
        account_type: newAccType,
        institution: newAccInst.trim() || undefined,
        last4: newAccLast4.trim() || undefined,
      });
      setShowAccountModal(false);
      setNewAccName("");
      setNewAccInst("");
      setNewAccLast4("");
      await loadData();
    } catch (err: any) {
      alert(err.message || "No pudimos crear la cuenta");
    }
  };

  const handleExportCsv = async () => {
    try {
      const blob = await api.downloadMovementsCsv(householdId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `movimientos_${householdId}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err: any) {
      setError(err.message || "No pudimos exportar los movimientos.");
    }
  };

  useEffect(() => {
    if (householdId) {
      loadData();
    }
  }, [householdId, filterStatus]);

  const formatCurrency = (val?: string) => {
    if (!val) return "$ 0.00 COP";
    const num = parseFloat(val);
    return `$ ${num.toLocaleString("es-CO", { minimumFractionDigits: 2 })} COP`;
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-800">Resumen Financiero</h2>
          <p className="text-sm text-slate-500">
            Totales calculados únicamente con los movimientos que ya confirmaste.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={handleExportCsv}
            className="inline-flex items-center px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-medium rounded-lg shadow-sm transition"
          >
            Exportar a CSV
          </button>
          <button
            onClick={loadData}
            className="px-3 py-2 bg-white border border-slate-300 text-slate-700 hover:bg-slate-50 text-sm font-medium rounded-lg shadow-sm transition"
          >
            Actualizar
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">
          {error}
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Ingresos Confirmados</p>
          <p className="text-2xl font-extrabold text-emerald-600 mt-2">
            {formatCurrency(summary?.total_income)}
          </p>
          <p className="text-xs text-slate-400 mt-1">
            Basado en {summary?.approved_count || 0} movimientos aprobados
          </p>
        </div>

        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Gastos Confirmados</p>
          <p className="text-2xl font-extrabold text-rose-600 mt-2">
            {formatCurrency(summary?.total_expense)}
          </p>
          <p className="text-xs text-slate-400 mt-1">No incluye pendientes ni descartados</p>
        </div>

        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Saldo Disponible</p>
          <p
            className={`text-2xl font-extrabold mt-2 ${
              parseFloat(summary?.net_balance || "0") >= 0 ? "text-blue-600" : "text-amber-600"
            }`}
          >
            {formatCurrency(summary?.net_balance)}
          </p>
          <p className="text-xs text-slate-400 mt-1">
            {summary?.pending_count || 0} movimientos pendientes de revisión
          </p>
        </div>
      </div>

      {/* Family Accounts Section */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-5">
        <div className="flex items-center justify-between mb-3">
          <div>
            <h3 className="font-semibold text-slate-800">Cuentas del Hogar</h3>
            <p className="text-xs text-slate-500">
              Cada ingreso o gasto aprobado se asienta en una de estas cuentas para controlar de dónde sale o entra el dinero.
            </p>
          </div>
          {canManageAccounts && (
            <button
              onClick={() => setShowAccountModal(true)}
              className="px-3 py-1.5 bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold rounded-lg transition"
            >
              + Nueva Cuenta
            </button>
          )}
        </div>
        <div className="flex flex-wrap gap-2.5">
          {accounts
            .filter((a) => a.status === "active")
            .map((acc) => (
              <div
                key={acc.id}
                className="px-3.5 py-2 bg-slate-50 border border-slate-200 rounded-lg text-xs flex items-center gap-2"
              >
                <span className="font-bold text-slate-800">{acc.name}</span>
                <span className="text-slate-500">
                  ({ACCOUNT_TYPE_LABELS[acc.account_type] || acc.account_type}
                  {acc.last4 ? ` •••• ${acc.last4}` : ""})
                </span>
              </div>
            ))}
        </div>
      </div>

      {/* Movements Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 border-b border-slate-200 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
          <h3 className="font-semibold text-slate-800">Historial de Movimientos</h3>
          <div className="flex gap-2">
            {["approved", "pending", "discarded", ""].map((st) => (
              <button
                key={st}
                onClick={() => setFilterStatus(st)}
                className={`px-3 py-1.5 text-xs font-medium rounded-md transition ${
                  filterStatus === st
                    ? "bg-slate-800 text-white"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {st === "approved"
                  ? "Aprobados"
                  : st === "pending"
                  ? "Pendientes"
                  : st === "discarded"
                  ? "Descartados"
                  : "Todos"}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="p-8 text-center text-slate-400">Cargando movimientos...</div>
        ) : movements.length === 0 ? (
          <div className="p-8 text-center text-slate-400">
            No se encontraron movimientos con el filtro seleccionado.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm text-slate-600">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 font-semibold border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Fecha</th>
                  <th className="px-4 py-3">Descripción</th>
                  <th className="px-4 py-3">Categoría</th>
                  <th className="px-4 py-3">Cuenta</th>
                  <th className="px-4 py-3">Tipo</th>
                  <th className="px-4 py-3">Monto</th>
                  <th className="px-4 py-3">Estado</th>
                  <th className="px-4 py-3">Fuente</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {movements.map((m) => (
                  <tr key={m.id} className="hover:bg-slate-50 transition">
                    <td className="px-4 py-3 font-medium text-slate-800">{m.transaction_date}</td>
                    <td className="px-4 py-3">
                      <p className="text-slate-900 font-medium">{m.description}</p>
                      {m.evidence_snippet && (
                        <p className="text-xs text-slate-400 truncate max-w-xs">
                          "{m.evidence_snippet}"
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span className="inline-block bg-slate-100 text-slate-700 text-xs px-2.5 py-0.5 rounded-full font-medium">
                        {m.category}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-xs font-medium text-slate-700">
                      {m.account_name || "Sin asignar"}
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`font-semibold ${
                          m.movement_type === "income" ? "text-emerald-600" : "text-rose-600"
                        }`}
                      >
                        {m.movement_type === "income" ? "Ingreso" : "Gasto"}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-bold text-slate-800">
                      {formatCurrency(m.amount)}
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`inline-block px-2 py-0.5 text-xs font-semibold rounded ${
                          m.review_status === "approved"
                            ? "bg-emerald-100 text-emerald-800"
                            : m.review_status === "pending"
                            ? "bg-amber-100 text-amber-800"
                            : "bg-rose-100 text-rose-800"
                        }`}
                      >
                        {m.review_status === "approved"
                          ? "Aprobado"
                          : m.review_status === "pending"
                          ? "Pendiente"
                          : "Descartado"}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500">
                      {m.source_type === "image" ? "Comprobante" : "Chat de WhatsApp"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Create Account Modal */}
      {showAccountModal && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-2xl max-w-sm w-full p-6 shadow-xl border border-slate-200">
            <h3 className="text-lg font-bold text-slate-900">Nueva Cuenta del Hogar</h3>
            <p className="text-xs text-slate-500 mt-1">
              Registra una cuenta bancaria, tarjeta, billetera o efectivo de tu familia.
            </p>
            <form onSubmit={handleCreateAccount} className="mt-4 space-y-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Nombre</label>
                <input
                  type="text"
                  required
                  placeholder="Ej: Bancolombia Ahorros"
                  value={newAccName}
                  onChange={(e) => setNewAccName(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Tipo</label>
                <select
                  value={newAccType}
                  onChange={(e) => setNewAccType(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-slate-900"
                >
                  <option value="savings">Cuenta de Ahorros</option>
                  <option value="checking">Cuenta Corriente</option>
                  <option value="cash">Efectivo</option>
                  <option value="credit_card">Tarjeta de Crédito</option>
                  <option value="digital_wallet">Billetera Digital (Nequi / Daviplata)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Entidad (opcional)</label>
                <input
                  type="text"
                  placeholder="Ej: Bancolombia, Nu, Nequi"
                  value={newAccInst}
                  onChange={(e) => setNewAccInst(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Últimos 4 dígitos (opcional)</label>
                <input
                  type="text"
                  maxLength={4}
                  placeholder="Ej: 7880"
                  value={newAccLast4}
                  onChange={(e) => setNewAccLast4(e.target.value.replace(/\D/g, ""))}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-slate-900"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowAccountModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-lg transition"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-xs font-bold bg-slate-900 hover:bg-slate-800 text-white rounded-lg shadow transition"
                >
                  Guardar Cuenta
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
