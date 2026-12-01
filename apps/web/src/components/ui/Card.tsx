import * as React from 'react';
import { cn } from '@/lib/utils';

interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  title?: string;
}

export function Card({ className, title, children, ...props }: CardProps) {
  return (
    <div
      className={cn(
        'glass-panel rounded-lg p-6 border border-slate-800/50',
        className
      )}
      {...props}
    >
      {title && (
        <h3 className="text-sm font-semibold text-slate-300 mb-4 flex items-center gap-2">
          {title}
        </h3>
      )}
      {children}
    </div>
  );
}

export interface CardHeaderProps extends React.HTMLAttributes<HTMLDivElement> {}

export function CardHeader({ className, ...props }: CardHeaderProps) {
  return (
    <div
      className={cn(
        'flex flex-col space-y-1.5 pb-6',
        className
      )}
      {...props}
    />
  );
}

export interface CardTitleProps extends React.HTMLAttributes<HTMLHeadingElement> {
  description?: string;
}

export function CardTitle({
  className,
  description,
  ...props
}: CardTitleProps) {
  return (
    <div className={cn('flex flex-row items-center justify-between', className)}>
      <h2 className="text-md font-semibold leading-none tracking-tight">
        {props.children}
      </h2>
      {description && (
        <p className="ml-auto text-xs text-slate-500">{description}</p>
      )}
    </div>
  );
}

export interface CardDescriptionProps
  extends React.HTMLAttributes<HTMLParagraphElement> {}

export function CardDescription({
  className,
  ...props
}: CardDescriptionProps) {
  return (
    <p className={cn('text-xs text-slate-500', className)} {...props} />
  );
}

export interface CardContentProps extends React.HTMLAttributes<HTMLDivElement> {}

export function CardContent({ className, ...props }: CardContentProps) {
  return (
    <div className={cn('pt-6', className)} {...props} />
  );
}

export interface CardFooterProps extends React.HTMLAttributes<HTMLDivElement> {}

export function CardFooter({ className, ...props }: CardFooterProps) {
  return (
    <div
      className={cn(
        'flex items-center pt-6',
        className
      )}
      {...props}
    />
  );
}
