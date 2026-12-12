import React, { useMemo, useState } from 'react';
import { Check, Copy, FileCode2 } from 'lucide-react';
import type { BotConfig, EmojiPackConfig } from '../types/bot';
import { EMOJI_FALLBACKS } from '../data/smmvaultServices';
import { buildPythonBotFiles } from '../utils/pythonTemplates';

interface PythonCodeViewProps {
  config: BotConfig;
  onChangeConfig: (patch: Partial<BotConfig>) => void;
}

export function PythonCodeView({
  config,
  onChangeConfig,
}: PythonCodeViewProps) {
  const files = useMemo(() => buildPythonBotFiles(config), [config]);
  const [selectedPath, setSelectedPath] = useState<string>('bot.py');
  const [copied, setCopied] = useState(false);
  const [activeSubTab, setActiveSubTab] = useState<'code' | 'emojis'>('code');

  const activeFile = files.find((f) => f.path === selectedPath) || files[0];

  const handleCopyFile = () => {
    navigator.clipboard?.writeText(activeFile.content).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const handleEmojiIdChange = (key: keyof EmojiPackConfig, value: string) => {
    const cleaned = value.replace(/[^0-9]/g, '');
    onChangeConfig({
      emojis: {
        ...config.emojis,
        [key]: cleaned,
      },
    });
  };

  return (
    <div className="space-y-6">
      {/* Header & Mode Switch */}
      <section className="bg-white border border-slate-200 rounded-xl p-5 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">
            Production Python Telegram Bot ({files.length} Files)
          </h2>
          <p className="text-sm text-slate-500 mt-0.5">
            Ready to run on your PC, VPS, Render, Railway, or PythonAnywhere. Synced automatically with your current Margin (+{config.marginPercent}%), Waiting Period ({config.waitingPeriodText}), and 3D Emoji IDs.
          </p>
        </div>

        <div className="flex items-center gap-1 p-1 bg-slate-100 rounded-lg self-start md:self-auto shrink-0">
          <button
            type="button"
            onClick={() => setActiveSubTab('code')}
            className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors cursor-pointer whitespace-nowrap ${
              activeSubTab === 'code'
                ? 'bg-white text-slate-900 shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            Python Files
          </button>
          <button
            type="button"
            onClick={() => setActiveSubTab('emojis')}
            className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors cursor-pointer whitespace-nowrap ${
              activeSubTab === 'emojis'
                ? 'bg-white text-slate-900 shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            3D Emoji IDs
          </button>
        </div>
      </section>

      {activeSubTab === 'emojis' ? (
        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-5">
          <div>
            <h3 className="text-base font-semibold text-slate-900">
              3D Animated Telegram Premium Emoji IDs
            </h3>
            <p className="text-xs text-slate-500 mt-1">
              Used inside both <span className="font-mono text-slate-700">&lt;tg-emoji emoji-id=&quot;...&quot;&gt;</span> quoted replies and Telegram Bot API 9.4 colored button <span className="font-mono text-slate-700">icon_custom_emoji_id</span> slots. Inside the live Python bot, you can also send <span className="font-mono text-slate-700">/getemoji</span> + any 3D emoji to update these on the fly.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {(Object.keys(EMOJI_FALLBACKS) as Array<keyof EmojiPackConfig>).map((slot) => (
              <div
                key={slot}
                className="p-3.5 rounded-lg border border-slate-200 bg-slate-50/60 space-y-2"
              >
                <div className="flex items-center justify-between">
                  <label
                    htmlFor={`emoji-input-${slot}`}
                    className="text-xs font-semibold text-slate-800 flex items-center gap-2"
                  >
                    <span className="tg-emoji-3d text-lg" aria-hidden="true">
                      {EMOJI_FALLBACKS[slot].fallback}
                    </span>
                    <span>{EMOJI_FALLBACKS[slot].label}</span>
                  </label>
                  <span className="font-mono text-[11px] text-slate-400">{slot}</span>
                </div>
                <input
                  id={`emoji-input-${slot}`}
                  type="text"
                  value={config.emojis[slot]}
                  onChange={(e) => handleEmojiIdChange(slot, e.target.value)}
                  placeholder="Numeric Telegram custom_emoji_id"
                  className="w-full px-3 py-1.5 rounded-md bg-white border border-slate-300 text-xs font-mono text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            ))}
          </div>
        </section>
      ) : (
        <section className="bg-white border border-slate-200 rounded-xl overflow-hidden grid grid-cols-1 lg:grid-cols-12">
          {/* File Tree Sidebar */}
          <div className="lg:col-span-4 xl:col-span-3 border-b lg:border-b-0 lg:border-r border-slate-200 bg-slate-50/60 p-3 space-y-1">
            {files.map((file) => {
              const isSelected = file.path === activeFile.path;
              return (
                <button
                  key={file.path}
                  type="button"
                  onClick={() => {
                    setSelectedPath(file.path);
                    setCopied(false);
                  }}
                  className={`w-full text-left px-3 py-2.5 rounded-lg transition-colors cursor-pointer ${
                    isSelected
                      ? 'bg-white border border-slate-200 shadow-xs text-slate-900'
                      : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900 border border-transparent'
                  }`}
                >
                  <div className="flex items-center gap-2 font-mono text-xs font-semibold">
                    <FileCode2
                      className={`w-3.5 h-3.5 shrink-0 ${isSelected ? 'text-blue-600' : 'text-slate-400'}`}
                      aria-hidden="true"
                    />
                    <span className="truncate">{file.path}</span>
                  </div>
                  <p className="text-[11px] text-slate-500 mt-0.5 line-clamp-2">
                    {file.description}
                  </p>
                </button>
              );
            })}
          </div>

          {/* Code Viewer */}
          <div className="lg:col-span-8 xl:col-span-9 flex flex-col bg-[#0F172A] text-slate-100">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="font-mono text-xs font-semibold text-white truncate">
                  python_bot/{activeFile.path}
                </div>
                <div className="text-[11px] text-slate-400 truncate">
                  {activeFile.description}
                </div>
              </div>
              <button
                type="button"
                onClick={handleCopyFile}
                className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer shrink-0 whitespace-nowrap"
              >
                {copied ? (
                  <>
                    <Check className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                    <span>Copied</span>
                  </>
                ) : (
                  <>
                    <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Copy File</span>
                  </>
                )}
              </button>
            </div>
            <pre className="p-4 text-xs font-mono leading-relaxed overflow-x-auto max-h-[600px] overflow-y-auto text-slate-200">
              <code>{activeFile.content}</code>
            </pre>
          </div>
        </section>
      )}
    </div>
  );
}
