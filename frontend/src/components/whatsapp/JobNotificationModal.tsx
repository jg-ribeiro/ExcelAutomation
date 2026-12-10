import React, { useEffect, useState } from 'react';
import {
  X,
  MessageCircle,
  Type,
  Image as ImageIcon,
  FileText,
  ArrowUp,
  ArrowDown,
  Trash2,
  FolderSearch,
  CheckCircle2,
  XCircle,
  Send,
  Users,
  User as UserIcon,
  AlertCircle,
  Plus,
  Copy,
  ChevronDown,
  ChevronRight,
} from 'lucide-react';
import { api } from '../../services/api';
import {
  Job,
  JobNotification,
  NotificationDispatch,
  NotificationItemType,
  PathCheck,
  WhatsAppContact,
} from '../../types';
import { DispatchStatusBadge, formatUtc } from './shared';

interface JobNotificationModalProps {
  job: Job | null;
  onClose: () => void;
  onToast: (message: string, type?: 'success' | 'error') => void;
}

interface DraftItem {
  key: string;
  item_type: NotificationItemType;
  content: string;
  caption: string;
}

interface DraftMessage {
  key: string;
  id?: number; // id salvo no servidor (necessário para o teste individual)
  name: string;
  contactIds: number[];
  items: DraftItem[];
  collapsed: boolean;
}

const PLACEHOLDERS: { token: string; label: string }[] = [
  { token: '{job}', label: 'nome do job' },
  { token: '{data}', label: 'data' },
  { token: '{hora}', label: 'hora' },
  { token: '{duracao}', label: 'duração' },
];

const ITEM_META: Record<NotificationItemType, { label: string; icon: React.ReactNode; placeholder: string; color: string }> = {
  text: {
    label: 'Texto',
    icon: <Type className="w-4 h-4" />,
    placeholder: '*Placar da Moagem* atualizado em {data} às {hora} ✅',
    color: 'text-slate-600 bg-slate-100',
  },
  image: {
    label: 'Imagem',
    icon: <ImageIcon className="w-4 h-4" />,
    placeholder: 'P:\\02 - Agrícola\\Placar\\Imagens\\placar.png',
    color: 'text-sky-700 bg-sky-50',
  },
  document: {
    label: 'Documento',
    icon: <FileText className="w-4 h-4" />,
    placeholder: 'P:\\02 - Agrícola\\Placar\\Relatorios\\placar.pdf  ou  ...\\placar.xlsx',
    color: 'text-rose-700 bg-rose-50',
  },
};

let keySeq = 0;
const newKey = () => `k-${Date.now()}-${keySeq++}`;

const formatBytes = (n?: number | null) => {
  if (n == null) return '';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
};

const toDrafts = (cfg: JobNotification): DraftMessage[] =>
  cfg.messages.map(m => ({
    key: newKey(),
    id: m.id,
    name: m.name ?? '',
    contactIds: [...m.contact_ids],
    items: m.items.map(i => ({ key: newKey(), item_type: i.item_type, content: i.content, caption: i.caption ?? '' })),
    collapsed: cfg.messages.length > 2,
  }));

const messageLabel = (m: DraftMessage, idx: number) => m.name.trim() || `Mensagem ${idx + 1}`;

// ---------------------------------------------------------------------------
// Card de uma mensagem (nome + destinatários + blocos)
// ---------------------------------------------------------------------------
interface MessageCardProps {
  message: DraftMessage;
  index: number;
  total: number;
  contacts: WhatsAppContact[];
  pathChecks: Record<string, PathCheck>;
  onChange: (patch: Partial<DraftMessage>) => void;
  onMove: (dir: -1 | 1) => void;
  onDuplicate: () => void;
  onRemove: () => void;
  onTest: () => void;
  disabled: boolean;
}

const MessageCard: React.FC<MessageCardProps> = ({
  message,
  index,
  total,
  contacts,
  pathChecks,
  onChange,
  onMove,
  onDuplicate,
  onRemove,
  onTest,
  disabled,
}) => {
  const { items, contactIds } = message;
  const missingRecipients = contactIds.length === 0;
  const missingItems = items.length === 0;

  const setItems = (next: DraftItem[]) => onChange({ items: next });
  const updateItem = (key: string, patch: Partial<DraftItem>) =>
    setItems(items.map(i => (i.key === key ? { ...i, ...patch } : i)));
  const moveItem = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= items.length) return;
    const next = [...items];
    [next[idx], next[target]] = [next[target], next[idx]];
    setItems(next);
  };
  const toggleContact = (id: number) =>
    onChange({ contactIds: contactIds.includes(id) ? contactIds.filter(c => c !== id) : [...contactIds, id] });

  const recipientsSummary = contacts
    .filter(c => contactIds.includes(c.id))
    .map(c => c.name)
    .join(', ');

  return (
    <div
      className={`rounded-xl border bg-white shadow-sm ${
        missingRecipients || missingItems ? 'border-amber-300' : 'border-slate-200'
      }`}
    >
      {/* Cabeçalho da mensagem */}
      <div className="px-4 py-2.5 bg-slate-50 rounded-t-xl border-b border-slate-200 flex items-center gap-2">
        <button
          type="button"
          onClick={() => onChange({ collapsed: !message.collapsed })}
          className="text-slate-500 hover:text-slate-800 shrink-0"
          title={message.collapsed ? 'Expandir' : 'Recolher'}
        >
          {message.collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>
        <span className="w-6 h-6 rounded-full bg-emerald-600 text-white text-xs font-bold flex items-center justify-center shrink-0">
          {index + 1}
        </span>
        <input
          value={message.name}
          onChange={e => onChange({ name: e.target.value })}
          placeholder={`Mensagem ${index + 1} (ex: Gerência Fazenda A)`}
          className="flex-1 min-w-0 px-2 py-1 rounded-md border border-transparent bg-transparent text-sm font-semibold text-slate-900 hover:border-slate-300 focus:border-slate-300 focus:bg-white focus:outline-none"
        />
        <div className="flex items-center space-x-0.5 shrink-0">
          <button
            type="button"
            onClick={onTest}
            disabled={disabled}
            className="px-2 py-1 rounded-md text-[11px] font-semibold text-emerald-700 hover:bg-emerald-50 disabled:opacity-40 flex items-center space-x-1"
            title="Salva e envia somente esta mensagem agora"
          >
            <Send className="w-3.5 h-3.5" />
            <span>Testar</span>
          </button>
          <button type="button" onClick={() => onMove(-1)} disabled={index === 0} className="p-1 rounded text-slate-400 hover:text-slate-700 disabled:opacity-30" title="Mover para cima">
            <ArrowUp className="w-4 h-4" />
          </button>
          <button type="button" onClick={() => onMove(1)} disabled={index === total - 1} className="p-1 rounded text-slate-400 hover:text-slate-700 disabled:opacity-30" title="Mover para baixo">
            <ArrowDown className="w-4 h-4" />
          </button>
          <button type="button" onClick={onDuplicate} className="p-1 rounded text-slate-400 hover:text-slate-700" title="Duplicar mensagem">
            <Copy className="w-4 h-4" />
          </button>
          <button type="button" onClick={onRemove} className="p-1 rounded text-slate-400 hover:text-rose-600" title="Excluir mensagem">
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
      </div>

      {message.collapsed ? (
        <div className="px-4 py-2.5 text-xs text-slate-500 flex flex-wrap gap-x-4 gap-y-1">
          <span>
            <b className="text-slate-700">{items.length}</b> bloco(s)
          </span>
          <span className={missingRecipients ? 'text-amber-700 font-semibold' : ''}>
            Para: {recipientsSummary || 'nenhum destinatário'}
          </span>
        </div>
      ) : (
        <div className="p-4 space-y-4">
          {/* Destinatários desta mensagem */}
          <div className="space-y-1.5">
            <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Destinatários desta mensagem ({contactIds.length})
            </p>
            {contacts.length === 0 ? (
              <p className="text-xs text-slate-500 p-2.5 rounded-lg border border-dashed border-slate-300">
                Nenhum contato cadastrado. Cadastre pessoas ou grupos na aba <b>WhatsApp</b>.
              </p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {contacts.map(c => {
                  const on = contactIds.includes(c.id);
                  return (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => toggleContact(c.id)}
                      title={c.number}
                      className={`px-2.5 py-1 rounded-full text-xs font-medium border flex items-center space-x-1.5 transition-colors ${
                        on ? 'bg-emerald-600 border-emerald-600 text-white' : 'bg-white border-slate-300 text-slate-700 hover:bg-slate-50'
                      } ${!c.is_active ? 'opacity-60 line-through' : ''}`}
                    >
                      {c.kind === 'group' ? <Users className="w-3.5 h-3.5" /> : <UserIcon className="w-3.5 h-3.5" />}
                      <span>{c.name}</span>
                    </button>
                  );
                })}
              </div>
            )}
            {missingRecipients && contacts.length > 0 && (
              <p className="text-[11px] text-amber-700">Selecione ao menos um destinatário.</p>
            )}
          </div>

          {/* Blocos */}
          <div className="space-y-2">
            <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">Blocos ({items.length})</p>
            {items.map((item, idx) => {
              const meta = ITEM_META[item.item_type];
              const check = item.item_type !== 'text' ? pathChecks[item.content.trim()] : undefined;
              return (
                <div key={item.key} className="rounded-lg border border-slate-200">
                  <div className="px-3 py-1.5 border-b border-slate-100 flex items-center justify-between">
                    <span className={`inline-flex items-center space-x-1.5 px-2 py-0.5 rounded text-xs font-semibold ${meta.color}`}>
                      {meta.icon}
                      <span>
                        {idx + 1}. {meta.label}
                      </span>
                    </span>
                    <div className="flex items-center space-x-1">
                      <button type="button" onClick={() => moveItem(idx, -1)} disabled={idx === 0} className="p-1 rounded text-slate-400 hover:text-slate-700 disabled:opacity-30" title="Mover para cima">
                        <ArrowUp className="w-3.5 h-3.5" />
                      </button>
                      <button type="button" onClick={() => moveItem(idx, 1)} disabled={idx === items.length - 1} className="p-1 rounded text-slate-400 hover:text-slate-700 disabled:opacity-30" title="Mover para baixo">
                        <ArrowDown className="w-3.5 h-3.5" />
                      </button>
                      <button type="button" onClick={() => setItems(items.filter(i => i.key !== item.key))} className="p-1 rounded text-slate-400 hover:text-rose-600" title="Remover bloco">
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                  <div className="p-3 space-y-2">
                    {item.item_type === 'text' ? (
                      <>
                        <textarea
                          value={item.content}
                          onChange={e => updateItem(item.key, { content: e.target.value })}
                          rows={3}
                          placeholder={meta.placeholder}
                          className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                        <div className="flex flex-wrap gap-1">
                          {PLACEHOLDERS.map(p => (
                            <button
                              key={p.token}
                              type="button"
                              onClick={() => updateItem(item.key, { content: `${item.content}${p.token}` })}
                              className="px-1.5 py-0.5 rounded text-[11px] font-mono bg-slate-100 text-slate-600 hover:bg-slate-200"
                              title={`Inserir ${p.label}`}
                            >
                              + {p.token}
                            </button>
                          ))}
                        </div>
                      </>
                    ) : (
                      <>
                        <input
                          value={item.content}
                          onChange={e => updateItem(item.key, { content: e.target.value })}
                          placeholder={meta.placeholder}
                          className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                        {check && (
                          <p className={`text-[11px] flex items-center space-x-1 ${check.exists ? 'text-emerald-700' : 'text-rose-600'}`}>
                            {check.exists ? <CheckCircle2 className="w-3.5 h-3.5" /> : <XCircle className="w-3.5 h-3.5" />}
                            <span>
                              {check.exists
                                ? `Encontrado · ${formatBytes(check.size_bytes)} · modificado em ${
                                    check.modified_at ? new Date(check.modified_at).toLocaleString('pt-BR') : '-'
                                  }`
                                : check.error || 'Arquivo não encontrado'}
                            </span>
                          </p>
                        )}
                        <textarea
                          value={item.caption}
                          onChange={e => updateItem(item.key, { caption: e.target.value })}
                          rows={2}
                          placeholder={'Legenda (opcional) — ex: *Placar de {data}*\nAtualizado às {hora}'}
                          className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm resize-y focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                        <div className="flex flex-wrap gap-1">
                          {PLACEHOLDERS.map(p => (
                            <button
                              key={p.token}
                              type="button"
                              onClick={() => updateItem(item.key, { caption: `${item.caption}${p.token}` })}
                              className="px-1.5 py-0.5 rounded text-[11px] font-mono bg-slate-100 text-slate-600 hover:bg-slate-200"
                              title={`Inserir ${p.label} na legenda`}
                            >
                              + {p.token}
                            </button>
                          ))}
                        </div>
                      </>
                    )}
                  </div>
                </div>
              );
            })}
            {missingItems && <p className="text-[11px] text-amber-700">Adicione ao menos um bloco.</p>}
            <div className="flex flex-wrap gap-2">
              {(['text', 'image', 'document'] as NotificationItemType[]).map(t => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setItems([...items, { key: newKey(), item_type: t, content: '', caption: '' }])}
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-dashed border-slate-400 text-slate-700 hover:bg-slate-50 flex items-center space-x-1.5"
                >
                  {ITEM_META[t].icon}
                  <span>+ {ITEM_META[t].label}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

// ---------------------------------------------------------------------------
// Modal
// ---------------------------------------------------------------------------
export const JobNotificationModal: React.FC<JobNotificationModalProps> = ({ job, onClose, onToast }) => {
  const [contacts, setContacts] = useState<WhatsAppContact[]>([]);
  const [isEnabled, setIsEnabled] = useState(false);
  const [messages, setMessages] = useState<DraftMessage[]>([]);
  const [dispatches, setDispatches] = useState<NotificationDispatch[]>([]);
  const [pathChecks, setPathChecks] = useState<Record<string, PathCheck>>({});
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [isDirty, setIsDirty] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!job) return;
    let cancelled = false;
    setIsLoading(true);
    setError(null);
    setPathChecks({});
    setIsDirty(false);
    Promise.all([
      api.getWhatsAppContacts(),
      api.getJobNotification(job.id),
      api.getNotificationDispatches({ job_id: job.id, limit: 15 }),
    ])
      .then(([cts, cfg, dsp]) => {
        if (cancelled) return;
        setContacts(cts);
        setIsEnabled(cfg.is_enabled);
        setMessages(toDrafts(cfg));
        setDispatches(dsp);
      })
      .catch(err => !cancelled && setError(err.message))
      .finally(() => !cancelled && setIsLoading(false));
    return () => {
      cancelled = true;
    };
  }, [job]);

  if (!job) return null;

  const updateMessages = (next: DraftMessage[]) => {
    setMessages(next);
    setIsDirty(true);
  };

  const patchMessage = (key: string, patch: Partial<DraftMessage>) => {
    const onlyUi = Object.keys(patch).every(k => k === 'collapsed');
    setMessages(prev => prev.map(m => (m.key === key ? { ...m, ...patch } : m)));
    if (!onlyUi) setIsDirty(true);
  };

  const addMessage = () =>
    updateMessages([
      ...messages.map(m => ({ ...m, collapsed: true })),
      { key: newKey(), name: '', contactIds: [], items: [{ key: newKey(), item_type: 'text', content: '', caption: '' }], collapsed: false },
    ]);

  const duplicateMessage = (idx: number) => {
    const src = messages[idx];
    const copy: DraftMessage = {
      key: newKey(),
      name: src.name ? `${src.name} (cópia)` : '',
      contactIds: [], // destinatários diferentes: o objetivo é reaproveitar a estrutura dos blocos
      items: src.items.map(i => ({ ...i, key: newKey() })),
      collapsed: false,
    };
    const next = messages.map(m => ({ ...m, collapsed: true }));
    next.splice(idx + 1, 0, copy);
    updateMessages(next);
  };

  const moveMessage = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= messages.length) return;
    const next = [...messages];
    [next[idx], next[target]] = [next[target], next[idx]];
    updateMessages(next);
  };

  const removeMessage = (idx: number) => {
    const m = messages[idx];
    if (!window.confirm(`Excluir "${messageLabel(m, idx)}" com ${m.items.length} bloco(s)?`)) return;
    updateMessages(messages.filter((_, i) => i !== idx));
  };

  const checkPaths = async () => {
    const paths = Array.from(
      new Set(messages.flatMap(m => m.items.filter(i => i.item_type !== 'text' && i.content.trim()).map(i => i.content.trim())))
    );
    if (paths.length === 0) {
      onToast('Nenhum caminho de arquivo para verificar.', 'error');
      return;
    }
    try {
      const res = await api.validatePaths(paths);
      setPathChecks(Object.fromEntries(res.map(r => [r.path, r])));
      const missing = res.filter(r => !r.exists).length;
      onToast(missing ? `${missing} arquivo(s) não encontrado(s).` : 'Todos os arquivos foram encontrados.', missing ? 'error' : 'success');
    } catch (err: any) {
      onToast(err.message, 'error');
    }
  };

  /** Salva e devolve os ids atribuídos pelo servidor, na mesma ordem das mensagens. */
  const save = async (): Promise<number[] | null> => {
    try {
      setIsSaving(true);
      setError(null);
      const saved = await api.saveJobNotification(job.id, {
        is_enabled: isEnabled,
        messages: messages.map(m => ({
          name: m.name.trim() || null,
          contact_ids: m.contactIds,
          items: m.items.map(i => ({
            item_type: i.item_type,
            content: i.content,
            caption: i.item_type === 'text' ? null : i.caption.trim() || null,
          })),
        })),
      });
      const ids = saved.messages.map(m => m.id as number);
      setMessages(prev => prev.map((m, i) => ({ ...m, id: ids[i] })));
      setIsDirty(false);
      return ids;
    } catch (err: any) {
      setError(err.message);
      return null;
    } finally {
      setIsSaving(false);
    }
  };

  const handleSave = async () => {
    if (await save()) {
      onToast(`Notificações do job '${job.name}' salvas.`);
      onClose();
    }
  };

  const handleTest = async (messageIndex?: number) => {
    let ids = messages.map(m => m.id as number);
    if (isDirty || ids.some(id => id == null)) {
      const saved = await save();
      if (!saved) return;
      ids = saved;
    }
    try {
      const res = await api.testJobNotification(job.id, messageIndex != null ? ids[messageIndex] : undefined);
      onToast(res.message);
    } catch (err: any) {
      setError(err.message);
    }
  };

  const busy = isLoading || isSaving;

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-xl w-full max-w-3xl max-h-[92vh] flex flex-col">
        {/* Cabeçalho */}
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-base font-bold text-slate-900 flex items-center space-x-2">
              <MessageCircle className="w-4 h-4 text-emerald-600 shrink-0" />
              <span className="truncate">Notificações WhatsApp · {job.name}</span>
            </h3>
            <p className="text-xs text-slate-500">
              Cada mensagem tem seus próprios destinatários e blocos. Todas são enviadas quando a atualização termina com sucesso.
            </p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-700 shrink-0">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          {error && (
            <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-start space-x-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {isLoading ? (
            <p className="text-center text-xs text-slate-500 py-10">Carregando configuração...</p>
          ) : (
            <>
              {/* Liga/Desliga */}
              <label className="flex items-center justify-between p-3.5 rounded-lg border border-slate-200 bg-slate-50 cursor-pointer">
                <div>
                  <p className="text-sm font-semibold text-slate-900">Enviar notificações ao concluir</p>
                  <p className="text-xs text-slate-500">Desligado: nada é enviado (os envios de teste continuam disponíveis).</p>
                </div>
                <input
                  type="checkbox"
                  checked={isEnabled}
                  onChange={e => {
                    setIsEnabled(e.target.checked);
                    setIsDirty(true);
                  }}
                  className="w-5 h-5 accent-emerald-600"
                />
              </label>

              {/* Barra das mensagens */}
              <div className="flex items-center justify-between flex-wrap gap-2">
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                  Mensagens ({messages.length})
                </h4>
                <button
                  type="button"
                  onClick={checkPaths}
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-300 text-slate-700 hover:bg-slate-100 flex items-center space-x-1.5"
                >
                  <FolderSearch className="w-3.5 h-3.5" />
                  <span>Verificar caminhos</span>
                </button>
              </div>

              <p className="text-[11px] text-slate-500 leading-relaxed -mt-2">
                Os blocos de cada mensagem são enviados na ordem, como mensagens separadas. Informe o caminho exato onde a macro
                salva cada arquivo (unidade <span className="font-mono">P:</span> ou caminho UNC). Use <b>Duplicar</b> para
                criar a mesma estrutura para outro público, trocando apenas os arquivos e os destinatários. Variáveis:{' '}
                {PLACEHOLDERS.map(p => (
                  <span key={p.token} className="font-mono bg-slate-100 px-1 rounded mr-1" title={p.label}>
                    {p.token}
                  </span>
                ))}
              </p>

              {messages.length === 0 && (
                <p className="text-xs text-slate-500 p-5 text-center rounded-lg border border-dashed border-slate-300">
                  Nenhuma mensagem configurada. Crie uma mensagem para cada público que deve receber arquivos.
                </p>
              )}

              <div className="space-y-3">
                {messages.map((m, idx) => (
                  <MessageCard
                    key={m.key}
                    message={m}
                    index={idx}
                    total={messages.length}
                    contacts={contacts.filter(c => c.is_active || m.contactIds.includes(c.id))}
                    pathChecks={pathChecks}
                    onChange={patch => patchMessage(m.key, patch)}
                    onMove={dir => moveMessage(idx, dir)}
                    onDuplicate={() => duplicateMessage(idx)}
                    onRemove={() => removeMessage(idx)}
                    onTest={() => handleTest(idx)}
                    disabled={busy}
                  />
                ))}
              </div>

              <button
                type="button"
                onClick={addMessage}
                className="w-full py-2.5 rounded-xl border-2 border-dashed border-emerald-300 text-emerald-700 text-sm font-semibold hover:bg-emerald-50 flex items-center justify-center space-x-1.5"
              >
                <Plus className="w-4 h-4" />
                <span>Nova mensagem</span>
              </button>

              {/* Últimos envios do job */}
              {dispatches.length > 0 && (
                <section className="space-y-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">Últimos envios</h4>
                  <div className="rounded-lg border border-slate-200 divide-y divide-slate-100">
                    {dispatches.map(d => (
                      <div key={d.id} className="px-3 py-2 text-xs">
                        <div className="flex items-center gap-2 flex-wrap">
                          <DispatchStatusBadge status={d.status} />
                          <span className="text-slate-500">{formatUtc(d.created_at)}</span>
                          {d.message_name && <span className="text-slate-600">{d.message_name}</span>}
                          <span className="text-slate-700 font-medium">→ {d.contact_name}</span>
                          {d.execution_id == null && <span className="text-violet-700 font-semibold">(teste)</span>}
                        </div>
                        {d.detail && <p className="text-slate-500 mt-1 whitespace-pre-wrap break-words">{d.detail}</p>}
                      </div>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}
        </div>

        {/* Rodapé */}
        <div className="px-6 py-3 border-t border-slate-100 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => handleTest()}
            disabled={busy || messages.length === 0}
            className="px-4 py-2 rounded-lg text-sm font-semibold border border-emerald-300 text-emerald-700 bg-emerald-50 hover:bg-emerald-100 disabled:opacity-50 flex items-center space-x-1.5"
            title="Salva e envia todas as mensagens agora, sem executar o Excel"
          >
            <Send className="w-4 h-4" />
            <span>Testar todas</span>
          </button>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-lg text-sm font-medium border border-slate-300 text-slate-700 hover:bg-slate-100"
            >
              Cancelar
            </button>
            <button
              type="button"
              onClick={handleSave}
              disabled={busy}
              className="px-4 py-2 rounded-lg text-sm font-semibold text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50"
            >
              {isSaving ? 'Salvando...' : 'Salvar'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
