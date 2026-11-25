import { AnimatePresence, motion } from 'framer-motion';
import {
  Activity,
  AudioLines,
  BarChart3,
  Beaker,
  Boxes,
  ChevronRight,
  CircleUserRound,
  Clapperboard,
  Dna,
  History,
  LoaderCircle,
  Menu,
  Mic2,
  PlugZap,
  PanelLeftClose,
  Podcast,
  Radio,
  RotateCcw,
  ServerCog,
  Sparkles,
  WandSparkles,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { studioApi, studioFeatureAvailability, voiceboxConnectionLabel } from './api';
import type { VoiceboxServerCapabilities } from './api';
import { Button, Modal, Pill, Toast } from './components';
import {
  BatchPage,
  CreatePage,
  HistoryPage,
  PodcastPage,
  ResearchPage,
  VoicesPage,
} from './pages';
import { CreatorPage } from './CreatorPage';
import { DesignPage } from './DesignPage';
import { ResearchWorkspace } from './ListeningLab';
import { VoiceLabPage } from './VoiceLabPage';
import { McpPage } from './McpPage';
import type {
  ActiveTasks,
  BackendControlState,
  BatchSummary,
  Generation,
  ModelStatus,
  Profile,
  RuntimeMetrics,
  Stats,
} from './types';
import { isClonedVoice } from './voices';

type PageId = 'creator' | 'create' | 'design' | 'lab' | 'podcast' | 'batch' | 'research' | 'voices' | 'history' | 'mcp';

const NAVIGATION = [
  { id: 'creator' as const, label: 'Creator', icon: Clapperboard, badge: 'new' },
  { id: 'create' as const, label: 'Create', icon: Sparkles },
  { id: 'design' as const, label: 'Design', icon: WandSparkles },
  { id: 'lab' as const, label: 'Voice Lab', icon: Dna, badge: 'beta' },
  { id: 'podcast' as const, label: 'Podcast', icon: Podcast, badge: 'legacy' },
  { id: 'batch' as const, label: 'Batch', icon: Boxes },
  { id: 'research' as const, label: 'Research', icon: Beaker },
  { id: 'voices' as const, label: 'Voices', icon: CircleUserRound },
  { id: 'history' as const, label: 'History', icon: History },
  { id: 'mcp' as const, label: 'MCP', icon: PlugZap },
];

function pageFromHash(): PageId {
  // Hash routes may carry parameters (#/research?experiment=…).
  const value = window.location.hash.replace('#/', '').split('?')[0] as PageId;
  return NAVIGATION.some((item) => item.id === value) ? value : 'creator';
}

function formatDuration(seconds: number): string {
  if (!seconds) return '0 min';
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}

function formatBytes(bytes?: number | null): string {
  if (!bytes) return '—';
  return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
}

function StatsPanel({ stats, profiles }: { stats: Stats | null; profiles: Profile[] }) {
  const topProfiles = useMemo(() => {
    if (!stats) return [];
    return Object.entries(stats.generations_by_profile)
      .map(([id, count]) => ({ id, count, name: profiles.find((profile) => profile.id === id)?.name || 'Unknown voice' }))
      .sort((left, right) => right.count - left.count)
      .slice(0, 6);
  }, [profiles, stats]);
  return (
    <div className="stats-panel">
      <div className="metric-grid three">
        <div className="metric-card"><span>All generations</span><strong>{stats?.total_generations ?? '—'}</strong></div>
        <div className="metric-card"><span>Generated audio</span><strong>{formatDuration(stats?.total_duration_seconds || 0)}</strong></div>
        <div className="metric-card"><span>Active voices</span><strong>{topProfiles.length}</strong></div>
      </div>
      <div className="stats-ranking">
        <span className="eyebrow">Most used voices</span>
        {topProfiles.length ? topProfiles.map((profile, index) => (
          <div className="ranking-row" key={profile.id}>
            <span>{String(index + 1).padStart(2, '0')}</span>
            <strong>{profile.name}</strong>
            <em>{profile.count} generations</em>
          </div>
        )) : <p className="empty-copy">Your all-time voice usage appears here after the first generation.</p>}
      </div>
    </div>
  );
}

function ActivityDock({ tasks, history, onOpenHistory }: {
  tasks: ActiveTasks | null;
  history: Generation[];
  onOpenHistory: () => void;
}) {
  const taskActive = tasks?.generations || [];
  const persistedActive = history
    .filter((item) => item.status === 'loading_model' || item.status === 'generating')
    .filter((item) => !taskActive.some((task) => task.task_id === item.id))
    .map((item) => ({
      task_id: item.id,
      profile_id: item.profile_id,
      text_preview: item.text,
      started_at: item.created_at,
    }));
  const active = [...taskActive, ...persistedActive];
  const latest = history[0];
  return (
    <div className={`activity-dock ${active.length ? 'busy' : ''}`}>
      <div className="activity-icon">{active.length ? <Radio size={17} /> : <Activity size={17} />}</div>
      <div className="activity-copy">
        <strong>{active.length ? `${active.length} backend job${active.length > 1 ? 's' : ''} active` : 'Backend queue is clear'}</strong>
        <span>
          {active[0]?.text_preview || (latest ? `Last: ${latest.text.slice(0, 82)}` : 'Ready for a new generation')}
        </span>
      </div>
      {active.length > 0 && <div className="activity-pulse"><i /><i /><i /></div>}
      <button onClick={onOpenHistory}>Open activity <ChevronRight size={15} /></button>
    </div>
  );
}

export function StudioApp() {
  const [page, setPage] = useState<PageId>(pageFromHash);
  const [railCollapsed, setRailCollapsed] = useState(false);
  const [statsOpen, setStatsOpen] = useState(false);
  const [backendOpen, setBackendOpen] = useState(false);
  const [backendAction, setBackendAction] = useState<'start' | 'restart' | null>(null);
  const [backendState, setBackendState] = useState<BackendControlState | null>(null);
  const [connected, setConnected] = useState(false);
  const [capabilities, setCapabilities] = useState<VoiceboxServerCapabilities | null>(null);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [models, setModels] = useState<ModelStatus[] | null>(null);
  const [history, setHistory] = useState<Generation[]>([]);
  const [historyTotal, setHistoryTotal] = useState(0);
  const [stats, setStats] = useState<Stats | null>(null);
  const [runtime, setRuntime] = useState<RuntimeMetrics | null>(null);
  const [tasks, setTasks] = useState<ActiveTasks | null>(null);
  const [recentBatches, setRecentBatches] = useState<BatchSummary[]>([]);
  const [toast, setToast] = useState<string | null>(null);
  const lastRecoveryAttempt = useRef(0);
  const backendActionActive = useRef(false);
  const mainRef = useRef<HTMLElement | null>(null);

  const notify = useCallback((message: string) => {
    setToast(message);
    window.setTimeout(() => setToast(null), 3600);
  }, []);

  const recoverBackend = useCallback(async () => {
    if (backendActionActive.current) return;
    const now = Date.now();
    if (now - lastRecoveryAttempt.current < 12_000) return;
    lastRecoveryAttempt.current = now;
    try {
      const state = await studioApi.startBackend();
      setBackendState(state);
      if (state.healthy) setConnected(true);
    } catch {
      // Studio can also run under plain Vite without its Python supervisor.
    }
  }, []);

  const refreshSlow = useCallback(async () => {
    try {
      const nextCapabilities = await studioApi.connect();
      const [nextProfiles, nextHistory, nextStats, batches] = await Promise.all([
        studioApi.profiles(), studioApi.history(100), studioApi.stats(), studioApi.recentBatches(),
      ]);
      setCapabilities(nextCapabilities);
      setProfiles(nextProfiles);
      setHistory(nextHistory.items);
      setHistoryTotal(nextHistory.total);
      setStats(nextStats);
      setRecentBatches(batches.items);
      setConnected(true);
    } catch {
      setConnected(false);
      setCapabilities(null);
      void recoverBackend();
    }
  }, [recoverBackend]);

  const refreshModels = useCallback(async () => {
    try {
      setModels((await studioApi.modelStatus()).models);
    } catch {
      setModels(null);
    }
  }, []);

  const refreshFast = useCallback(async () => {
    if (!studioApi.capabilities()) return;
    try {
      const [nextRuntime, nextTasks] = await Promise.all([studioApi.runtime(), studioApi.active()]);
      setRuntime(nextRuntime);
      setTasks(nextTasks);
      setConnected(true);
    } catch {
      setConnected(false);
      void recoverBackend();
    }
  }, [recoverBackend]);

  useEffect(() => {
    void refreshSlow();
    void refreshFast();
    void refreshModels();
    const fastTimer = window.setInterval(() => void refreshFast(), 1800);
    const slowTimer = window.setInterval(() => void refreshSlow(), 5000);
    const modelTimer = window.setInterval(() => void refreshModels(), 30000);
    return () => {
      window.clearInterval(fastTimer);
      window.clearInterval(slowTimer);
      window.clearInterval(modelTimer);
    };
  }, [refreshFast, refreshModels, refreshSlow]);

  useEffect(() => {
    const onHashChange = () => setPage(pageFromHash());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  useEffect(() => {
    if (mainRef.current) mainRef.current.scrollTop = 0;
  }, [page]);

  const navigate = (nextPage: PageId) => {
    window.location.hash = `/${nextPage}`;
    setPage(nextPage);
  };

  const openBackendControl = async () => {
    setBackendOpen(true);
    try {
      setBackendState(await studioApi.backendStatus());
    } catch {
      setBackendState({
        healthy: connected,
        managed: false,
        process_running: false,
        message: 'Studio supervisor is unavailable. Start Studio with python tools/studio/app.py.',
      });
    }
  };

  const runBackendAction = async (action: 'start' | 'restart') => {
    backendActionActive.current = true;
    setBackendAction(action);
    setBackendState((current) => ({
      healthy: false,
      managed: current?.managed ?? false,
      process_running: current?.process_running ?? false,
      description: current?.description,
      log_path: current?.log_path,
      message: action === 'restart'
        ? 'Gracefully stopping the backend, then starting the preferred ROCm runtime…'
        : 'Starting the preferred ROCm runtime…',
    }));
    try {
      const state = action === 'restart' ? await studioApi.restartBackend() : await studioApi.startBackend();
      setBackendState(state);
      setConnected(state.healthy);
      notify(state.message);
      await Promise.all([refreshFast(), refreshSlow()]);
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Backend control failed.';
      setBackendState((current) => current ? { ...current, message } : {
        healthy: false,
        managed: false,
        process_running: false,
        message,
      });
      notify(message);
    } finally {
      backendActionActive.current = false;
      setBackendAction(null);
    }
  };

  const clonedProfiles = useMemo(() => profiles.filter(isClonedVoice), [profiles]);
  const shared = { profiles, models, history, runtime, recentBatches, capabilities, notify, refresh: refreshSlow };
  const available = studioFeatureAvailability(capabilities);

  return (
    <div className={`studio-shell ${railCollapsed ? 'rail-collapsed' : ''}`}>
      <aside className="studio-rail">
        <div className="studio-brand">
          <div className="brand-mark"><AudioLines size={21} /></div>
          <div><strong>Voicebox</strong><span>Studio</span></div>
        </div>
        <nav>
          {NAVIGATION.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                className={page === item.id ? 'active' : ''}
                onClick={() => navigate(item.id)}
                title={item.label}
              >
                <Icon size={19} strokeWidth={1.8} /><span>{item.label}</span>
                {'badge' in item && item.badge && <em className="rail-badge">{item.badge}</em>}
              </button>
            );
          })}
        </nav>
        <button className="rail-collapse" onClick={() => setRailCollapsed((value) => !value)}>
          {railCollapsed ? <Menu size={18} /> : <PanelLeftClose size={18} />}<span>Collapse</span>
        </button>
      </aside>

      <section className="studio-workspace">
        <header className="studio-topbar">
          <div className="topbar-context">
            <span className="eyebrow">Local production workspace</span>
            <strong>{NAVIGATION.find((item) => item.id === page)?.label}</strong>
          </div>
          <div className="topbar-actions">
            <button
              className={`connection-chip ${connected ? 'connected' : 'offline'}`}
              onClick={() => void openBackendControl()}
              title="Open backend controls"
            >
              {connected ? <Wifi size={14} /> : <WifiOff size={14} />}
              <span>{voiceboxConnectionLabel(connected ? capabilities : null)}</span>
              {connected && <i>{available.runtime ? runtime?.device_name || runtime?.device || 'Runtime available' : 'Core HTTP API'}</i>}
              <ServerCog size={14} />
            </button>
            <Button variant="ghost" onClick={() => setStatsOpen(true)}>
              <BarChart3 size={17} /> All-time stats
            </Button>
          </div>
        </header>

        <main className="studio-main" ref={mainRef}>
          <AnimatePresence mode="wait">
            <motion.div
              key={page}
              className="page-motion"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.18, ease: 'easeOut' }}
            >
              {page === 'creator' && <CreatorPage notify={notify} />}
              {page === 'create' && <CreatePage {...shared} />}
              {page === 'design' && <DesignPage profiles={profiles} models={models} capabilities={capabilities} notify={notify} refresh={refreshSlow} refreshModels={refreshModels} />}
              {page === 'podcast' && <PodcastPage {...shared} profiles={clonedProfiles} />}
              {page === 'batch' && <BatchPage {...shared} profiles={clonedProfiles} />}
              {page === 'lab' && <VoiceLabPage profiles={profiles} models={models} capabilities={capabilities} notify={notify} refresh={refreshSlow} />}
              {page === 'research' && <ResearchWorkspace notify={notify} harness={<ResearchPage {...shared} profiles={clonedProfiles} />} />}
              {page === 'voices' && <VoicesPage {...shared} />}
              {page === 'history' && <HistoryPage {...shared} total={historyTotal} />}
              {page === 'mcp' && <McpPage connected={connected} notify={notify} />}
            </motion.div>
          </AnimatePresence>
        </main>

        <ActivityDock tasks={tasks} history={history} onOpenHistory={() => navigate('history')} />
      </section>

      <Modal
        open={statsOpen}
        onOpenChange={setStatsOpen}
        title="Your Voicebox activity"
        description="All-time totals from persisted backend history, available from every workflow."
      >
        <StatsPanel stats={stats} profiles={profiles} />
        <div className="runtime-summary">
          <span><Mic2 size={15} /> {profiles.length} voices · {clonedProfiles.length} reference clones</span>
          {available.runtime ? <>
            <span>VRAM {formatBytes(runtime?.allocated_vram_bytes)} allocated</span>
            <Pill tone={models?.some((model) => model.loaded) ? 'success' : 'neutral'}>{models === null ? 'Model status unavailable' : models.some((model) => model.loaded) ? 'Model resident' : 'No model resident'}</Pill>
          </> : <Pill tone="neutral">Runtime details unavailable in baseline mode</Pill>}
        </div>
      </Modal>
      <Modal
        open={backendOpen}
        onOpenChange={setBackendOpen}
        title="Backend control"
        description="Studio supervises the local ROCm API. Start it when offline or perform a graceful restart without leaving the app."
      >
        <div className="backend-control-panel">
          <div className={`backend-state-card ${backendState?.healthy ? 'online' : 'offline'}`}>
            <div>{backendState?.healthy ? <Wifi size={20} /> : <WifiOff size={20} />}</div>
            <span>
              <strong>{backendState?.healthy ? 'Backend online' : 'Backend offline'}</strong>
              <small>{backendState?.description || runtime?.device_name || 'Preferred ROCm launcher'}</small>
            </span>
            <Pill tone={backendState?.healthy ? 'success' : 'danger'}>
              {backendState?.healthy ? 'ready' : backendAction || 'offline'}
            </Pill>
          </div>
          <div className="backend-message">
            <strong>Supervisor status</strong>
            <p>{backendState?.message || 'Checking the local backend…'}</p>
            {backendState?.log_path && <code>{backendState.log_path}</code>}
          </div>
          {connected && (
            <div className="backend-warning">
              A restart unloads the model and interrupts active generations. Persisted history and Podcast batch state remain available after reconnect.
            </div>
          )}
          <div className="form-actions">
            <Button onClick={() => void openBackendControl()} disabled={backendAction !== null}>Refresh status</Button>
            {connected ? (
              <Button variant="danger" onClick={() => void runBackendAction('restart')} disabled={backendAction !== null}>
                {backendAction === 'restart' ? <LoaderCircle className="spin" size={16} /> : <RotateCcw size={16} />}
                Restart backend
              </Button>
            ) : (
              <Button variant="primary" onClick={() => void runBackendAction('start')} disabled={backendAction !== null}>
                {backendAction === 'start' ? <LoaderCircle className="spin" size={16} /> : <ServerCog size={16} />}
                Start ROCm backend
              </Button>
            )}
          </div>
        </div>
      </Modal>
      <Toast message={toast} />
    </div>
  );
}
