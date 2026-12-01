import { Search, RefreshCw } from 'lucide-react';

interface TopBarProps {
  onSearch?: (value: string) => void;
  searchValue?: string;
  isHealthy?: boolean;
  onRefresh?: () => void;
}

export function TopBar({
  onSearch,
  searchValue = '',
  isHealthy = true,
  onRefresh,
}: TopBarProps) {
  return (
    <header className="sticky top-0 z-40 border-b border-slate-800/50 bg-slate-950/80 backdrop-blur-md">
      <div className="flex items-center justify-between px-6 py-3">
        <div className="flex items-center gap-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600/20">
            <span className="text-[10px] font-bold text-blue-400">V</span>
          </div>
          <h1 className="text-sm font-semibold text-slate-200 tracking-tight">Vexora Lab</h1>
          <span className="text-xs font-mono text-slate-500">α Research Dashboard</span>
        </div>

        <div className="flex items-center gap-3">
          {/* Search */}
          <div className="relative hidden md:block">
            <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
              <Search className="h-4 w-4 text-slate-500" />
            </div>
            <input
              className="relative block w-64 rounded-lg border border-slate-700 bg-slate-900/50 py-2 pl-9 pr-3 text-sm text-slate-300 focus:border-blue-500 focus:ring-1 focus:ring-blue-500 outline-none"
              placeholder="Search runs..."
              value={searchValue ?? ''}
              onChange={(e) => onSearch?.(e.target.value)}
            />
          </div>

          {/* Health indicator */}
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-900/50 border border-slate-800/50">
            <span className={`w-2 h-2 rounded-full ${isHealthy ? 'bg-emerald-500' : 'bg-rose-500'}`}></span>
            <span className="text-[10px] font-medium text-slate-300">
              {isHealthy ? 'API Connected' : 'API Disconnected'}
            </span>
          </div>

          <button
            onClick={onRefresh}
            className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-700 bg-slate-900/50 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
            title="Refresh"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>
    </header>
  );
}
