import * as React from 'react';
import { cn } from '@/lib/utils';

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'default' | 'destructive' | 'outline' | 'ghost' | 'link';
  size?: 'default' | 'sm' | 'lg';
  isLoading?: boolean;
}

export function Button({
  className,
  variant = 'default',
  size = 'default',
  isLoading = false,
  children,
  ...props
}: ButtonProps) {
  const variants = {
    default: 'bg-blue-600 text-white hover:bg-blue-500',
    destructive: 'bg-rose-600 text-white hover:bg-rose-500',
    outline: 'border border-slate-700 text-slate-300 hover:bg-slate-800',
    ghost: 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50',
    link: 'text-blue-400 hover:text-blue-300 underline',
  };

  const sizes = {
    default: 'h-9 px-4 py-2',
    sm: 'h-8 px-3 text-xs',
    lg: 'h-10 px-8 text-sm',
  };

  return (
    <button
      className={cn(
        'inline-flex items-center justify-center rounded-md font-medium transition-colors disabled:pointer-events-none disabled:opacity-50',
        variants[variant],
        sizes[size],
        className
      )}
      disabled={isLoading}
      {...props}
    >
      {isLoading && (
        <svg
          className="w-4 h-4 mr-2 animate-spin"
          xmlns="http://www.w3.org/2000/svg"
          fill="none"
          viewBox="0 0 24 24"
        >
          <circle
            className="opacity-25"
            cx="12"
            cy="12"
            r="10"
            stroke="currentColor"
            strokeWidth="4"
          ></circle>
          <path
            className="opacity-75"
            fill="currentColor"
            d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.25a8 8 0 01-1.584-7.752l2.828-2.828A8 8 0 0022 12c0 4.411-3.584 8-8 8a8 8 0 01-1.584-.246l2.829-2.828z"
          ></path>
        </svg>
      )}
      {children}
    </button>
  );
}
