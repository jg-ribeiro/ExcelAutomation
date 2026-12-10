import React from 'react';
import { NotificationDispatch } from '../../types';

/** O backend envia datas ISO-8601 com fuso; o navegador converte para o horário local. */
export const formatUtc = (value?: string | null): string => (value ? new Date(value).toLocaleString('pt-BR') : '-');

const STATUS_STYLES: Record<NotificationDispatch['status'], { label: string; cls: string }> = {
  sent: { label: 'Enviado', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  partial: { label: 'Parcial', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  failed: { label: 'Falhou', cls: 'bg-rose-50 text-rose-700 border-rose-200' },
  skipped: { label: 'Ignorado', cls: 'bg-slate-100 text-slate-600 border-slate-200' },
};

export const DispatchStatusBadge: React.FC<{ status: NotificationDispatch['status'] }> = ({ status }) => {
  const s = STATUS_STYLES[status] ?? STATUS_STYLES.skipped;
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${s.cls}`}>{s.label}</span>;
};
