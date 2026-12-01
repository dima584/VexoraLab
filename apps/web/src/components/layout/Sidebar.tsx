import { NavLink } from 'react-router-dom';
import { LayoutDashboard, List, Play, Share2, BarChart3 } from 'lucide-react';
import { cn } from '@/lib/utils';

export function Sidebar() {
  const navItems = [
    { name: 'Overview', path: '/', icon: LayoutDashboard },
    { name: 'Research Runs', path: '/runs', icon: List },
    { name: 'Run Backtest', path: '/backtest', icon: Play },
    { name: 'Compare Experiments', path: '/compare', icon: Share2 },
    { name: 'Market Data', path: '/market-data', icon: BarChart3 },
  ];

  return (
    <aside className="fixed inset-y-0 left-0 z-50 w-64 border-r border-slate-800/50 bg-slate-950">
      <div className="flex flex-col h-full">
        <div className="p-6 flex items-center gap-2">
          <div className="bg-blue-600/20 rounded-lg p-2">
            <LayoutDashboard className="w-5 h-5 text-blue-400" />
          </div>
          <span className="text-sm font-semibold text-slate-100">Vexora Lab</span>
        </div>
        <nav className="flex-1 px-3 py-4 space-y-1">
          {navItems.map((item) => {
            return (
              <NavLink
                key={item.path}
                to={item.path}
                end={item.path === '/'}
                className={({ isActive }) =>
                  cn(
                    'sidebar-link rounded-lg px-3 py-2',
                    isActive
                      ? 'bg-blue-500/10 text-blue-400 border-r-2 border-blue-500'
                      : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200',
                  )
                }
              >
                <item.icon className="w-5 h-5" />
                {item.name}
              </NavLink>
            );
          })}
        </nav>
        <div className="mt-auto p-6 border-t border-slate-800/50">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-slate-800/50 flex items-center justify-center">
              <span className="text-[10px] font-semibold text-slate-300">VR</span>
            </div>
            <div className="flex-1">
              <p className="text-sm font-semibold text-slate-200">Vexora Lab</p>
              <p className="text-xs text-slate-500">Research Dashboard v1.0.0</p>
            </div>
          </div>
        </div>
      </div>
    </aside>
  );
}
