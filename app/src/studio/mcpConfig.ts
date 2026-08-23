export type McpPresetId = 'claude-code' | 'codex' | 'opencode';

export type McpPreset = {
  id: McpPresetId;
  label: string;
  description: string;
  format: string;
  config: string;
  location: string;
};

export function voiceboxMcpEndpoint(apiUrl: string): string {
  const url = new URL(apiUrl);
  url.pathname = `${url.pathname.replace(/\/$/, '')}/mcp`;
  url.search = '';
  url.hash = '';
  return url.toString().replace(/\/$/, '');
}

export function voiceboxMcpPresets(endpoint: string): McpPreset[] {
  return [
    {
      id: 'claude-code',
      label: 'Claude Code',
      description: 'Add Voicebox to your user scope from a terminal.',
      format: 'CLI command',
      location: 'Run once in PowerShell, Terminal, or your preferred shell.',
      config: `claude mcp add --transport http --scope user --header "X-Voicebox-Client-Id: claude-code" voicebox "${endpoint}"`,
    },
    {
      id: 'codex',
      label: 'Codex',
      description: 'Use the shared Codex desktop, CLI, and IDE MCP configuration.',
      format: 'TOML',
      location: 'Paste into ~/.codex/config.toml or a trusted project .codex/config.toml.',
      config: `[mcp_servers.voicebox]\nurl = "${endpoint}"\nhttp_headers = { "X-Voicebox-Client-Id" = "codex" }\ndefault_tools_approval_mode = "writes"`,
    },
    {
      id: 'opencode',
      label: 'OpenCode',
      description: 'Register Voicebox as a remote MCP server.',
      format: 'JSON',
      location: 'Merge into your opencode.json configuration.',
      config: JSON.stringify({
        $schema: 'https://opencode.ai/config.json',
        mcp: {
          voicebox: {
            type: 'remote',
            url: endpoint,
            enabled: true,
            headers: { 'X-Voicebox-Client-Id': 'opencode' },
          },
        },
      }, null, 2),
    },
  ];
}

export function genericMcpConfig(endpoint: string): string {
  return JSON.stringify({
    mcpServers: {
      voicebox: {
        url: endpoint,
        headers: { 'X-Voicebox-Client-Id': 'my-client' },
      },
    },
  }, null, 2);
}
