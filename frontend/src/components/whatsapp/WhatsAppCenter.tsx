import React, { useEffect, useMemo, useState } from 'react';
import {
  MessageCircle,
  UserPlus,
  Users,
  User as UserIcon,
  Trash2,
  Edit3,
  RotateCw,
  X,
  AlertCircle,
  CheckCircle2,
  Download,
  Search,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { api } from '../../services/api';
import {
  NotificationDispatch,
  WhatsAppContact,
  WhatsAppContactInput,
  WhatsAppGroup,
  WhatsAppStatus,
} from '../../types';
import { DispatchStatusBadge, formatUtc } from './shared';

const emptyForm: WhatsAppContactInput = { name: '', kind: 'person', number: '', is_active: true };

export const WhatsAppCenter: React.FC = () => {
  const [status, setStatus] = useState<WhatsAppStatus | null>(null);
  const [contacts, setContacts] = useState<WhatsAppContact[]>([]);
  const [dispatches, setDispatches] = useState<NotificationDispatch[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Modal de contato
  const [isContactModalOpen, setIsContactModalOpen] = useState(false);
  const [editing, setEditing] = useState<WhatsAppContact | null>(null);
  const [form, setForm] = useState<WhatsAppContactInput>(emptyForm);
  const [formError, setFormError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Modal de importação de grupos
  const [isGroupModalOpen, setIsGroupModalOpen] = useState(false);
  const [groups, setGroups] = useState<WhatsAppGroup[]>([]);
  const [groupSearch, setGroupSearch] = useState('');
  const [groupsLoading, setGroupsLoading] = useState(false);
  const [groupsError, setGroupsError] = useState<string | null>(null);

  const showSuccess = (msg: string) => {
    setSuccessMsg(msg);
    setTimeout(() => setSuccessMsg(null), 3000);
  };

  const loadAll = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [st, cts, dsp] = await Promise.all([
        api.getWhatsAppStatus(),
        api.getWhatsAppContacts(),
        api.getNotificationDispatches({ limit: 50 }),
      ]);
      setStatus(st);
      setContacts(cts);
      setDispatches(dsp);
    } catch (err: any) {
      setError(err.message || 'Falha ao carregar dados do WhatsApp');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const openNewContact = () => {
    setEditing(null);
    setForm(emptyForm);
    setFormError(null);
    setIsContactModalOpen(true);
  };

  const openEditContact = (c: WhatsAppContact) => {
    setEditing(c);
    setForm({ name: c.name, kind: c.kind, number: c.number, is_active: c.is_active });
    setFormError(null);
    setIsContactModalOpen(true);
  };

  const handleSubmitContact = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsSubmitting(true);
      setFormError(null);
      if (editing) {
        await api.updateWhatsAppContact(editing.id, form);
        showSuccess(`Contato '${form.name}' atualizado.`);
      } else {
        await api.createWhatsAppContact(form);
        showSuccess(`Contato '${form.name}' cadastrado.`);
      }
      setIsContactModalOpen(false);
      await loadAll();
    } catch (err: any) {
      setFormError(err.message);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleToggleContact = async (c: WhatsAppContact) => {
    try {
      await api.updateWhatsAppContact(c.id, { is_active: !c.is_active });
      await loadAll();
    } catch (err: any) {
      alert(err.message);
    }
  };

  const handleDeleteContact = async (c: WhatsAppContact) => {
    if (!window.confirm(`Excluir o contato '${c.name}'? Ele será removido de todas as notificações de jobs.`)) return;
    try {
      await api.deleteWhatsAppContact(c.id);
      showSuccess(`Contato '${c.name}' excluído.`);
      await loadAll();
    } catch (err: any) {
      alert(err.message);
    }
  };

  const openGroupImport = async () => {
    setIsGroupModalOpen(true);
    setGroupSearch('');
    setGroupsError(null);
    setGroupsLoading(true);
    try {
      setGroups(await api.getWhatsAppGroups());
    } catch (err: any) {
      setGroupsError(err.message);
    } finally {
      setGroupsLoading(false);
    }
  };

  const importGroup = async (g: WhatsAppGroup) => {
    try {
      await api.createWhatsAppContact({ name: g.subject, kind: 'group', number: g.id, is_active: true });
      showSuccess(`Grupo '${g.subject}' adicionado aos contatos.`);
      await loadAll();
    } catch (err: any) {
      setGroupsError(err.message);
    }
  };

  const registeredNumbers = useMemo(() => new Set(contacts.map(c => c.number)), [contacts]);
  const filteredGroups = useMemo(() => {
    const q = groupSearch.trim().toLowerCase();
    return groups
      .filter(g => !q || g.subject.toLowerCase().includes(q) || g.id.includes(q))
      .sort((a, b) => a.subject.localeCompare(b.subject));
  }, [groups, groupSearch]);

  const isConnected = status?.connection_state === 'open';

  return (
    <div className="space-y-6">
      {/* Cabeçalho */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">Notificações WhatsApp</h2>
          <p className="text-xs text-slate-500">
            Agenda de contatos e grupos que recebem relatórios ao final das atualizações bem-sucedidas (Evolution API)
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={loadAll}
            disabled={isLoading}
            className="p-2 rounded-lg border border-slate-300 text-slate-600 hover:bg-slate-100 disabled:opacity-50"
            title="Atualizar"
          >
            <RotateCw className={`w-4 h-4 ${isLoading ? 'animate-spin' : ''}`} />
          </button>
          <button
            onClick={openGroupImport}
            disabled={!status?.enabled}
            className="flex items-center space-x-1.5 px-3.5 py-2 rounded-lg text-sm font-semibold border border-slate-300 text-slate-700 hover:bg-slate-100 disabled:opacity-50"
          >
            <Download className="w-4 h-4" />
            <span>Importar Grupo</span>
          </button>
          <button
            onClick={openNewContact}
            className="flex items-center space-x-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-white bg-blue-600 hover:bg-blue-700 shadow-sm"
          >
            <UserPlus className="w-4 h-4" />
            <span>Novo Contato</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center space-x-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {successMsg && (
        <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs flex items-center space-x-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      {/* Status da Instância */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm flex flex-col sm:flex-row sm:items-center gap-4">
        <div
          className={`w-11 h-11 rounded-xl flex items-center justify-center shrink-0 ${
            isConnected ? 'bg-emerald-50 text-emerald-600' : 'bg-rose-50 text-rose-600'
          }`}
        >
          {isConnected ? <Wifi className="w-5 h-5" /> : <WifiOff className="w-5 h-5" />}
        </div>
        <div className="flex-1 min-w-0 space-y-0.5">
          <p className="text-sm font-bold text-slate-900">
            {!status
              ? 'Consultando Evolution API...'
              : !status.enabled
              ? 'Integração desabilitada'
              : isConnected
              ? `Instância '${status.instance}' conectada`
              : `Instância '${status.instance}' ${status.connection_state ? `em estado '${status.connection_state}'` : 'indisponível'}`}
          </p>
          <p className="text-xs text-slate-500 truncate">
            {status?.enabled
              ? `${status.api_url} · Evolution API ${status.api_version ?? '?'}`
              : 'Defina EVO_API_URL, EVO_API_INSTANCE e EVO_API_TOKEN no .env e reinicie o serviço.'}
          </p>
          {status?.error && <p className="text-xs text-rose-600">{status.error}</p>}
        </div>
      </div>

      {/* Agenda de Contatos */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-100 flex items-center justify-between">
          <h3 className="text-sm font-bold text-slate-900">Agenda de Contatos ({contacts.length})</h3>
        </div>
        {contacts.length === 0 ? (
          <div className="p-10 text-center text-xs text-slate-500">
            Nenhum contato cadastrado. Adicione pessoas ou importe grupos da instância.
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-xs text-slate-500 uppercase tracking-wider">
              <tr>
                <th className="text-left px-5 py-2 font-semibold">Nome</th>
                <th className="text-left px-5 py-2 font-semibold">Tipo</th>
                <th className="text-left px-5 py-2 font-semibold">Número / ID</th>
                <th className="text-left px-5 py-2 font-semibold">Status</th>
                <th className="px-5 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {contacts.map(c => (
                <tr key={c.id} className="hover:bg-slate-50/70">
                  <td className="px-5 py-2.5 font-medium text-slate-900">{c.name}</td>
                  <td className="px-5 py-2.5">
                    <span className="inline-flex items-center space-x-1 text-xs text-slate-600">
                      {c.kind === 'group' ? <Users className="w-3.5 h-3.5" /> : <UserIcon className="w-3.5 h-3.5" />}
                      <span>{c.kind === 'group' ? 'Grupo' : 'Pessoa'}</span>
                    </span>
                  </td>
                  <td className="px-5 py-2.5 font-mono text-xs text-slate-600">{c.number}</td>
                  <td className="px-5 py-2.5">
                    <button
                      onClick={() => handleToggleContact(c)}
                      className={`px-2.5 py-0.5 rounded-full text-xs font-medium border ${
                        c.is_active
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : 'bg-slate-100 text-slate-500 border-slate-200'
                      }`}
                      title="Clique para ativar/desativar"
                    >
                      {c.is_active ? 'Ativo' : 'Inativo'}
                    </button>
                  </td>
                  <td className="px-5 py-2.5 text-right whitespace-nowrap">
                    <button
                      onClick={() => openEditContact(c)}
                      className="p-1.5 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-100 mr-1.5"
                      title="Editar"
                    >
                      <Edit3 className="w-3.5 h-3.5" />
                    </button>
                    <button
                      onClick={() => handleDeleteContact(c)}
                      className="p-1.5 rounded-lg border border-slate-200 text-slate-400 hover:text-rose-600 hover:border-rose-300 hover:bg-rose-50"
                      title="Excluir"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Histórico de Envios */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-100">
          <h3 className="text-sm font-bold text-slate-900">Últimos Envios</h3>
        </div>
        {dispatches.length === 0 ? (
          <div className="p-10 text-center text-xs text-slate-500">Nenhum envio registrado ainda.</div>
        ) : (
          <div className="divide-y divide-slate-100">
            {dispatches.map(d => (
              <div key={d.id} className="px-5 py-3 flex flex-col sm:flex-row sm:items-start gap-2 sm:gap-4">
                <div className="sm:w-40 shrink-0 text-xs text-slate-500">{formatUtc(d.created_at)}</div>
                <div className="flex-1 min-w-0 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <DispatchStatusBadge status={d.status} />
                    <span className="text-sm font-semibold text-slate-900">{d.job_name}</span>
                    {d.message_name && <span className="text-xs text-slate-600">· {d.message_name}</span>}
                    <span className="text-xs text-slate-500">→ {d.contact_name}</span>
                    {d.execution_id == null && (
                      <span className="px-1.5 py-0.5 rounded text-[10px] font-bold uppercase bg-violet-50 text-violet-700 border border-violet-200">
                        Teste
                      </span>
                    )}
                  </div>
                  {d.detail && (
                    <pre className="text-[11px] text-slate-600 whitespace-pre-wrap break-words font-mono bg-slate-50 rounded p-2 border border-slate-200/70">
                      {d.detail}
                    </pre>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Modal Contato */}
      {isContactModalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <form onSubmit={handleSubmitContact} className="bg-white rounded-xl shadow-xl w-full max-w-md">
            <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900 flex items-center space-x-2">
                <MessageCircle className="w-4 h-4 text-emerald-600" />
                <span>{editing ? 'Editar Contato' : 'Novo Contato'}</span>
              </h3>
              <button type="button" onClick={() => setIsContactModalOpen(false)} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-5 space-y-4">
              {formError && (
                <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-xs">{formError}</div>
              )}
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Nome</label>
                <input
                  value={form.name}
                  onChange={e => setForm({ ...form, name: e.target.value })}
                  required
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="Ex: Gerência Agrícola"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Tipo</label>
                <div className="grid grid-cols-2 gap-2">
                  {(['person', 'group'] as const).map(k => (
                    <button
                      type="button"
                      key={k}
                      onClick={() => setForm({ ...form, kind: k })}
                      className={`px-3 py-2 rounded-lg border text-sm font-medium flex items-center justify-center space-x-1.5 ${
                        form.kind === k ? 'border-blue-500 bg-blue-50 text-blue-700' : 'border-slate-300 text-slate-600 hover:bg-slate-50'
                      }`}
                    >
                      {k === 'group' ? <Users className="w-4 h-4" /> : <UserIcon className="w-4 h-4" />}
                      <span>{k === 'group' ? 'Grupo' : 'Pessoa'}</span>
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  {form.kind === 'group' ? 'ID do Grupo (JID)' : 'Número com DDI + DDD'}
                </label>
                <input
                  value={form.number}
                  onChange={e => setForm({ ...form, number: e.target.value })}
                  required
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder={form.kind === 'group' ? '120363012345678901@g.us' : '5516999999999'}
                />
                {form.kind === 'group' && (
                  <p className="text-[11px] text-slate-500 mt-1">Dica: use "Importar Grupo" para buscar o ID automaticamente.</p>
                )}
              </div>
            </div>
            <div className="px-5 py-3 border-t border-slate-100 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setIsContactModalOpen(false)}
                className="px-4 py-2 rounded-lg text-sm font-medium border border-slate-300 text-slate-700 hover:bg-slate-100"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={isSubmitting}
                className="px-4 py-2 rounded-lg text-sm font-semibold text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50"
              >
                {isSubmitting ? 'Salvando...' : 'Salvar'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Modal Importar Grupos */}
      {isGroupModalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-xl w-full max-w-lg max-h-[85vh] flex flex-col">
            <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">Importar Grupo da Instância</h3>
              <button onClick={() => setIsGroupModalOpen(false)} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-4 border-b border-slate-100">
              <div className="relative">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                <input
                  value={groupSearch}
                  onChange={e => setGroupSearch(e.target.value)}
                  placeholder="Buscar grupo..."
                  className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              {groupsError && <p className="text-xs text-rose-600 mt-2">{groupsError}</p>}
            </div>
            <div className="overflow-y-auto divide-y divide-slate-100">
              {groupsLoading ? (
                <p className="p-6 text-center text-xs text-slate-500">Carregando grupos...</p>
              ) : filteredGroups.length === 0 ? (
                <p className="p-6 text-center text-xs text-slate-500">Nenhum grupo encontrado.</p>
              ) : (
                filteredGroups.map(g => {
                  const already = registeredNumbers.has(g.id);
                  return (
                    <div key={g.id} className="px-5 py-2.5 flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-slate-900 truncate">{g.subject}</p>
                        <p className="text-[11px] font-mono text-slate-500 truncate">
                          {g.id}
                          {g.size ? ` · ${g.size} participantes` : ''}
                        </p>
                      </div>
                      <button
                        onClick={() => importGroup(g)}
                        disabled={already}
                        className="px-3 py-1.5 rounded-lg text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 disabled:bg-slate-200 disabled:text-slate-500 shrink-0"
                      >
                        {already ? 'Já cadastrado' : 'Adicionar'}
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
