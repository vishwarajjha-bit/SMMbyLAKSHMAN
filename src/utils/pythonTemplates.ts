import type { BotConfig, GeneratedFile } from '../types/bot';
import { buildCorePythonFiles } from './pythonTemplatesCore';
import { buildHandlerPythonFiles } from './pythonTemplatesHandlers';

export function buildPythonBotFiles(config: BotConfig): GeneratedFile[] {
  const core = buildCorePythonFiles(config);
  const handlers = buildHandlerPythonFiles(config);

  const byPath = new Map<string, GeneratedFile>([...core, ...handlers].map((f) => [f.path, f]));
  const orderedPaths = [
    'bot.py',
    'admin_handlers.py',
    'catalog_tree.py',
    'payment.py',
    'receipt_gen.py',
    'memory_backup.py',
    'smm_sync.py',
    'telegram_api.py',
    'ui_theme.py',
    'database.py',
    'config.py',
    'requirements.txt',
    '.env.example',
    'install_service.sh',
    'README.md',
  ];

  return orderedPaths.map((p) => byPath.get(p)!).filter(Boolean);
}
