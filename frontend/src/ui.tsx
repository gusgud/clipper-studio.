import React, { useEffect, useRef } from "react";
import { Loader2 } from "lucide-react";

export function Card({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <div className={`rounded-2xl bg-surface p-4 ${className}`}>{children}</div>;
}

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" };
export function Btn({ variant = "primary", className = "", children, ...p }: BtnProps) {
  const v = {
    primary: "bg-accent text-white active:bg-violet-700",
    ghost: "bg-surface2 text-ink active:bg-slate-700",
    danger: "bg-red-600/90 text-white active:bg-red-700",
  }[variant];
  return (
    <button {...p}
      className={`min-h-12 rounded-xl px-4 font-medium flex items-center justify-center gap-2 disabled:opacity-50 ${v} ${className}`}>
      {children}
    </button>
  );
}

export function Progress({ value }: { value: number }) {
  return (
    <div className="h-3 w-full rounded-full bg-surface2 overflow-hidden">
      <div className="h-full bg-accent transition-all" style={{ width: `${Math.round(Math.min(Math.max(value, 0), 1) * 100)}%` }} />
    </div>
  );
}

export function Field({ label, children, hint, group = false }: { label: string; children: React.ReactNode; hint?: string; group?: boolean }) {
  // A <label> forwards taps to its first control, so groups of buttons must use a plain <div>.
  const Wrap: any = group ? "div" : "label";
  return (
    <Wrap className="block" {...(group ? { role: "group", "aria-label": label } : {})}>
      <span className="block text-sm text-muted mb-1.5">{label}</span>
      {children}
      {hint && <span className="block text-xs text-muted mt-1">{hint}</span>}
    </Wrap>
  );
}

export const inputCls = "w-full min-h-12 rounded-xl bg-surface2 px-4 text-ink outline-none focus:ring-2 focus:ring-accent";

export function ErrorBox({ msg }: { msg: string }) {
  if (!msg) return null;
  return <div role="alert" className="rounded-xl bg-red-500/15 text-red-300 px-4 py-3 text-sm">{msg}</div>;
}

export function Spinner() {
  return <div className="flex justify-center py-10"><Loader2 className="animate-spin text-accent" /></div>;
}

export function Chips<T extends string | number>({ value, options, onChange, label }:
  { value: T; options: { v: T; t: string }[]; onChange: (v: T) => void; label?: (o: T) => string }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map((o) => (
        <button type="button" key={String(o.v)} onClick={() => onChange(o.v)}
          className={`min-h-11 px-4 rounded-xl text-sm font-medium ${value === o.v ? "bg-accent text-white" : "bg-surface2 text-muted"}`}>
          {o.t}
        </button>
      ))}
    </div>
  );
}

/** Range input that only commits on release, so we do not spam the API while dragging. */
export function Slider({ value, min, max, step, onCommit, onLive }:
  { value: number; min: number; max: number; step: number; onCommit: (v: number) => void; onLive?: (v: number) => void }) {
  const [v, setV] = React.useState(value);
  const latest = useRef(value);
  useEffect(() => { setV(value); latest.current = value; }, [value]);
  const set = (x: number) => { setV(x); latest.current = x; onLive?.(x); };
  return (
    <input type="range" min={min} max={max} step={step} value={v}
      onChange={(e) => set(parseFloat(e.target.value))}
      onPointerUp={() => onCommit(latest.current)}
      onTouchEnd={() => onCommit(latest.current)}
      onKeyUp={() => onCommit(latest.current)} />
  );
}

export function Stepper({ value, onChange, step = 0.5, min = 0, max = 99999 }:
  { value: number; onChange: (v: number) => void; step?: number; min?: number; max?: number }) {
  const clamp = (x: number) => Math.min(max, Math.max(min, Math.round(x * 100) / 100));
  return (
    <div className="flex items-center gap-2">
      <Btn type="button" variant="ghost" className="w-12 px-0" onClick={() => onChange(clamp(value - step))}>−</Btn>
      <input inputMode="decimal" className={inputCls + " text-center"} value={value}
        onChange={(e) => { const n = parseFloat(e.target.value); if (!isNaN(n)) onChange(clamp(n)); }} />
      <Btn type="button" variant="ghost" className="w-12 px-0" onClick={() => onChange(clamp(value + step))}>+</Btn>
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const map: Record<string, [string, string]> = {
    queued: ["Antre", "bg-slate-600/40 text-slate-200"],
    processing: ["Diproses", "bg-amber-500/20 text-amber-300"],
    ready: ["Siap", "bg-emerald-500/20 text-emerald-300"],
    failed: ["Gagal", "bg-red-500/20 text-red-300"],
  };
  const [t, c] = map[status] || [status, "bg-slate-600/40 text-slate-200"];
  return <span className={`text-xs px-2.5 py-1 rounded-full ${c}`}>{t}</span>;
}

export function usePoll(fn: () => Promise<any>, ms: number, active: boolean, deps: any[] = []) {
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => { fn().catch(() => {}); }, ms);
    return () => clearInterval(t);
    // eslint-disable-next-line
  }, [active, ms, ...deps]);
}

export const go = (path: string) => { location.hash = path; };
