import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { parseEnv } from 'node:util';

const credentialsPath = `${homedir()}/.config/truenas-mcp/credentials.env`;
let credentials;
try {
  credentials = parseEnv(readFileSync(credentialsPath, 'utf8'));
} catch {
  console.error(`Could not read TrueNAS credentials from ${credentialsPath}`);
  process.exit(1);
}

const endpoint = URL.parse(credentials.TRUENAS_URL ?? '');
if (endpoint?.protocol !== 'wss:' || endpoint.username || endpoint.password) {
  console.error('TRUENAS_URL must be a wss:// URL without embedded credentials');
  process.exit(1);
}
if (!credentials.TRUENAS_API_KEY?.trim()) {
  console.error('Set TRUENAS_API_KEY in the TrueNAS credentials file');
  process.exit(1);
}

const child = spawn('/usr/local/bin/truenas-mcp', {
  env: {
    ...process.env,
    TRUENAS_URL: endpoint.href,
    TRUENAS_API_KEY: credentials.TRUENAS_API_KEY,
    TRUENAS_TLS_CA: credentials.TRUENAS_TLS_CA ?? '',
    TRUENAS_INSECURE: credentials.TRUENAS_INSECURE === 'true' ? 'true' : 'false',
  },
  stdio: 'inherit',
});
for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => child.kill(signal));
}
child.on('error', () => {
  console.error('Could not start /usr/local/bin/truenas-mcp');
  process.exit(1);
});
child.on('exit', (code) => process.exit(code ?? 1));
