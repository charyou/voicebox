import {
  Check,
  CircleDot,
  Clipboard,
  Code2,
  ExternalLink,
  Network,
  PlugZap,
  RefreshCw,
  TerminalSquare,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import { Button, Disclosure, Notice, Pill, SectionTitle } from './components';
import {
  genericMcpConfig,
  type McpPresetId,
  voiceboxMcpEndpoint,
  voiceboxMcpPresets,
} from './mcpConfig';

const MCP_TOOLS = [
  ['voicebox.speak', 'Generate speech with a cloned or preset voice.'],
  ['voicebox.transcribe', 'Transcribe an audio blob or local audio file.'],
  ['voicebox.list_profiles', 'Discover the voices available to the agent.'],
  ['voicebox.list_captures', 'Read recent dictation, recording, and file captures.'],
] as const;

type TestState = 'idle' | 'testing' | 'success' | 'error';

async function testMcpConnection(): Promise<void> {
  const response = await fetch('/api/mcp/', {
    method: 'POST',
    headers: {
      Accept: 'application/json, text/event-stream',
      'Content-Type': 'application/json',
      'X-Voicebox-Client-Id': 'studio-test',
    },
    body: JSON.stringify({
      jsonrpc: '2.0',
      id: 1,
      method: 'initialize',
      params: {
        protocolVersion: '2025-03-26',
        capabilities: {},
        clientInfo: { name: 'voicebox-studio', version: '1' },
      },
    }),
  });
  if (!response.ok) {
    const detail = (await response.text()).slice(0, 180);
    throw new Error(detail || `MCP endpoint returned HTTP ${response.status}.`);
  }
}

export function McpPage({ connected, notify }: { connected: boolean; notify: (message: string) => void }) {
  const endpoint = useMemo(() => voiceboxMcpEndpoint(__VOICEBOX_API_URL__), []);
  const presets = useMemo(() => voiceboxMcpPresets(endpoint), [endpoint]);
  const [selected, setSelected] = useState<McpPresetId>('claude-code');
  const [testState, setTestState] = useState<TestState>('idle');
  const [testError, setTestError] = useState('');
  const preset = presets.find((item) => item.id === selected) || presets[0];
  const parsedEndpoint = new URL(endpoint);

  const copy = async (value: string, label: string) => {
    try {
      await navigator.clipboard.writeText(value);
      notify(`${label} copied to the clipboard.`);
    } catch {
      notify('Clipboard access was blocked. Select and copy the configuration manually.');
    }
  };

  const runTest = async () => {
    setTestState('testing');
    setTestError('');
    try {
      await testMcpConnection();
      setTestState('success');
      notify('Voicebox MCP responded successfully.');
    } catch (error) {
      setTestState('error');
      setTestError(error instanceof Error ? error.message : 'The MCP endpoint did not respond.');
    }
  };

  return (
    <div>
      <SectionTitle
        eyebrow="Agent integrations"
        title="Connect your coding agent"
        description="Give Claude Code, Codex, OpenCode, or another MCP client access to Voicebox speech, transcription, profiles, and captures. The server stays local and uses the same backend as Studio."
      />

      <div className="mcp-endpoint-card studio-card">
        <div className="mcp-endpoint-icon"><Network size={23} /></div>
        <div className="mcp-endpoint-copy">
          <span className="eyebrow">Streamable HTTP endpoint</span>
          <code>{endpoint}</code>
          <small>Host <strong>{parsedEndpoint.hostname}</strong> · Port <strong>{parsedEndpoint.port || (parsedEndpoint.protocol === 'https:' ? '443' : '80')}</strong> · Path <strong>{parsedEndpoint.pathname}</strong></small>
        </div>
        <div className="mcp-endpoint-actions">
          <Pill tone={connected ? 'success' : 'danger'}>{connected ? 'Backend online' : 'Backend offline'}</Pill>
          <Button variant="ghost" onClick={() => void copy(endpoint, 'MCP endpoint')}><Clipboard size={15} /> Copy URL</Button>
          <Button onClick={() => void runTest()} disabled={!connected || testState === 'testing'}>
            {testState === 'testing' ? <RefreshCw className="spin" size={15} /> : testState === 'success' ? <Check size={15} /> : <PlugZap size={15} />}
            Test connection
          </Button>
        </div>
      </div>

      {testState === 'success' && <Notice tone="success">The MCP initialize handshake succeeded. Your clients can connect to this endpoint while the Voicebox backend is running.</Notice>}
      {testState === 'error' && <Notice tone="warning"><strong>Connection test failed.</strong> {testError}</Notice>}

      <div className="mcp-layout">
        <section className="mcp-config-panel studio-card">
          <div className="mcp-preset-tabs" role="tablist" aria-label="MCP client presets">
            {presets.map((item) => (
              <button
                type="button"
                key={item.id}
                className={selected === item.id ? 'active' : ''}
                onClick={() => setSelected(item.id)}
                role="tab"
                aria-label={item.label}
                aria-selected={selected === item.id}
              >
                {item.id === 'claude-code' ? <TerminalSquare size={17} /> : item.id === 'codex' ? <Code2 size={17} /> : <CircleDot size={17} />}
                <span>{item.label}</span>
              </button>
            ))}
          </div>

          <div className="mcp-config-heading">
            <div>
              <span className="eyebrow">{preset.format} preset</span>
              <h2>{preset.label}</h2>
              <p>{preset.description}</p>
            </div>
            <Button variant="primary" onClick={() => void copy(preset.config, `${preset.label} preset`)}><Clipboard size={15} /> Copy {preset.format}</Button>
          </div>
          <pre className="mcp-code"><code>{preset.config}</code></pre>
          <p className="mcp-location">{preset.location}</p>
        </section>

        <aside className="mcp-guide-panel">
          <div className="studio-card">
            <span className="eyebrow">Available tools</span>
            <div className="mcp-tool-list">
              {MCP_TOOLS.map(([name, description]) => (
                <div key={name}><code>{name}</code><p>{description}</p></div>
              ))}
            </div>
          </div>
          <Notice>
            Each preset sends a distinct <code>X-Voicebox-Client-Id</code>. Voicebox uses it for per-client voice bindings, so Claude Code and Codex can have different default voices.
          </Notice>
        </aside>
      </div>

      <Disclosure title="Other MCP clients" summary="Copy a generic JSON configuration and customize its client ID.">
        <div className="mcp-generic-heading">
          <p>Use the endpoint as a remote or Streamable HTTP MCP server. Keep the client ID stable so Voicebox remembers that client’s voice binding.</p>
          <Button variant="ghost" onClick={() => void copy(genericMcpConfig(endpoint), 'Generic MCP config')}><Clipboard size={15} /> Copy JSON</Button>
        </div>
        <pre className="mcp-code compact"><code>{genericMcpConfig(endpoint)}</code></pre>
      </Disclosure>

      <div className="mcp-doc-links">
        <a href="https://code.claude.com/docs/en/mcp" target="_blank" rel="noreferrer">Claude Code MCP docs <ExternalLink size={13} /></a>
        <a href="https://developers.openai.com/codex/extend/mcp" target="_blank" rel="noreferrer">Codex MCP docs <ExternalLink size={13} /></a>
        <a href="https://opencode.ai/docs/mcp-servers/" target="_blank" rel="noreferrer">OpenCode MCP docs <ExternalLink size={13} /></a>
      </div>
    </div>
  );
}
