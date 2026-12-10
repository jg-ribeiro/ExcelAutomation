import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Pause, Play, Trash2, Copy, Download, Search, ArrowDownToLine, CheckCircle2 } from 'lucide-react';
import { API_BASE, api } from '../../services/api';
import { LogEntry } from '../../types';

type LevelFilter = 'ALL' | LogEntry['level'];

const MAX_ENTRIES = 2000;
const LEVELS: LevelFilter[] = ['ALL', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'];

const LEVEL_STYLES: Record<string, string> = {
  INFO: 'text-sky-400',
  WARNING: 'text-amber-400',
  ERROR: 'text-rose-400',
  CRITICAL: 'text-fuchsia-400 font-bold',
};

const LEVEL_BUTTON: Record<LevelFilter, string> = {
  ALL: 'bg-slate-600 text-white',
  INFO: 'bg-sky-600 text-white',
  WARNING: 'bg-amber-500 text-slate-950',
  ERROR: 'bg-rose-600 text-white',
  CRITICAL: 'bg-fuchsia-600 text-white',
};

const formatLine = (e: LogEntry) => `${e.timestamp} [${e.level}] ${e.message}`;

/**
 * Terminal escuro de logs em tempo real (Server-Sent Events em /api/logs/stream).
 */
export const LogTerminal: React.FC = () => {
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const [level, setLevel] = useState<LevelFilter>('ALL');
  const [search, setSearch] = useState('');
  const [isPaused, setIsPaused] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);
  const [isConnected, setIsConnected] = useState(false);
  const [copied, setCopied] = useState(false);

  const pausedRef = useRef(isPaused);
  const bufferRef = useRef<LogEntry[]>([]);
  const scrollRef = useRef<HTMLDivElement>(null);

  pausedRef.current = isPaused;

  // Conexão SSE + carga inicial do buffer do servidor
  useEffect(() => {
    let source: EventSource | null = null;
    let cancelled = false;

    const append = (incoming: LogEntry[]) => {
      if (incoming.length === 0) return;
      setEntries(prev => {
        const known = new Set(prev.map(p => p.id));
        const fresh = incoming.filter(i => !known.has(i.id));
        if (fresh.length === 0) return prev;
        const merged = [...prev, ...fresh];
        return merged.length > MAX_ENTRIES ? merged.slice(merged.length - MAX_ENTRIES) : merged;
      });
    };

    api
      .getLogs({ limit: 500 })
      .then(res => !cancelled && append(res.logs))
      .catch(() => undefined);

    source = new EventSource(`${API_BASE}/logs/stream`);
    source.onopen = () => setIsConnected(true);
    source.onerror = () => setIsConnected(false); // o EventSource reconecta sozinho
    source.onmessage = ev => {
      try {
        const entry: LogEntry = JSON.parse(ev.data);
        if (pausedRef.current) {
          bufferRef.current.push(entry);
        } else {
          append([entry]);
        }
      } catch {
        /* ignora mensagens malformadas */
      }
    };

    // Ao retomar, despeja o que chegou durante a pausa
    const flush = window.setInterval(() => {
      if (!pausedRef.current && bufferRef.current.length) {
        const pending = bufferRef.current;
        bufferRef.current = [];
        append(pending);
      }
    }, 500);

    return () => {
      cancelled = true;
      source?.close();
      window.clearInterval(flush);
    };
  }, []);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return entries.filter(
      e => (level === 'ALL' || e.level === level) && (!q || e.message.toLowerCase().includes(q))
    );
  }, [entries, level, search]);

  useEffect(() => {
    if (autoScroll && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [filtered, autoScroll]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
    if (atBottom !== autoScroll) setAutoScroll(atBottom);
  };

  const handleCopy = async () => {
    await navigator.clipboard.writeText(filtered.map(formatLine).join('\n'));
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  const handleDownload = () => {
    const blob = new Blob([filtered.map(formatLine).join('\n')], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `excel-automation-logs-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.log`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950 shadow-lg overflow-hidden">
      {/* Barra de ferramentas */}
      <div className="px-4 py-2.5 bg-slate-900 border-b border-slate-800 flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">
        <div className="flex items-center gap-3 flex-wrap">
          <span className="flex items-center space-x-1.5 text-xs font-medium">
            <span className={`w-2 h-2 rounded-full ${isConnected ? 'bg-emerald-400 animate-pulse' : 'bg-rose-500'}`} />
            <span className={isConnected ? 'text-emerald-300' : 'text-rose-300'}>
              {isConnected ? 'Ao vivo' : 'Reconectando...'}
            </span>
          </span>
          <div className="flex items-center gap-1">
            {LEVELS.map(l => (
              <button
                key={l}
                onClick={() => setLevel(l)}
                className={`px-2 py-0.5 rounded text-[11px] font-semibold transition-colors ${
                  level === l ? LEVEL_BUTTON[l] : 'text-slate-400 hover:text-white hover:bg-slate-800'
                }`}
              >
                {l === 'ALL' ? 'Todos' : l}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-2" />
            <input
              value={search}
              onChange={e => setSearch(e.target.value)}
              placeholder="Buscar..."
              className="pl-8 pr-2 py-1 w-48 rounded-md bg-slate-800 border border-slate-700 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
          </div>
          <button
            onClick={() => setIsPaused(!isPaused)}
            title={isPaused ? 'Retomar' : 'Pausar'}
            className={`p-1.5 rounded-md ${isPaused ? 'bg-amber-500 text-slate-950' : 'text-slate-400 hover:text-white hover:bg-slate-800'}`}
          >
            {isPaused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
          </button>
          <button
            onClick={() => setAutoScroll(true)}
            title="Auto-rolagem"
            className={`p-1.5 rounded-md ${autoScroll ? 'text-blue-400' : 'text-slate-400 hover:text-white hover:bg-slate-800'}`}
          >
            <ArrowDownToLine className="w-3.5 h-3.5" />
          </button>
          <button onClick={handleCopy} title="Copiar" className="p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-slate-800">
            {copied ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
          </button>
          <button onClick={handleDownload} title="Baixar .log" className="p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-slate-800">
            <Download className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={() => setEntries([])}
            title="Limpar tela"
            className="p-1.5 rounded-md text-slate-400 hover:text-rose-400 hover:bg-slate-800"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Linhas */}
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="h-[60vh] overflow-y-auto px-4 py-3 font-mono text-[12px] leading-relaxed"
      >
        {filtered.length === 0 ? (
          <p className="text-slate-600">Aguardando eventos...</p>
        ) : (
          filtered.map(e => (
            <div key={e.id} className="whitespace-pre-wrap break-words hover:bg-slate-900/60">
              <span className="text-slate-500">{e.timestamp}</span>{' '}
              <span className={LEVEL_STYLES[e.level] ?? 'text-slate-300'}>[{e.level}]</span>{' '}
              <span className="text-slate-200">{e.message}</span>
            </div>
          ))
        )}
      </div>

      <div className="px-4 py-1.5 bg-slate-900 border-t border-slate-800 text-[11px] text-slate-500 flex justify-between">
        <span>
          {filtered.length} de {entries.length} linha(s)
          {isPaused && bufferRef.current.length > 0 ? ` · ${bufferRef.current.length} aguardando` : ''}
        </span>
        <span>Buffer máximo: {MAX_ENTRIES}</span>
      </div>
    </div>
  );
};

export default LogTerminal;
