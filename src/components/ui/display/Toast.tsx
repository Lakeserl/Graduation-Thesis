'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

// ─── Types ───────────────────────────────────────────────────────────────────

type ToastVariant = 'success' | 'error' | 'info' | 'warning';

interface ToastItem {
	id: string;
	message: string;
	variant: ToastVariant;
	duration: number;
	/** Track swipe dismissal */
	dismissed: boolean;
}

// ─── Singleton store so any module can fire a toast ─────────────────────────

type Listener = () => void;

let toasts: ToastItem[] = [];
let listeners: Listener[] = [];

function notify() {
	listeners.forEach((l) => l());
}

function subscribe(listener: Listener) {
	listeners.push(listener);
	return () => {
		listeners = listeners.filter((l) => l !== listener);
	};
}

function getSnapshot() {
	return toasts;
}

function addToast(
	message: string,
	variant: ToastVariant = 'info',
	duration = 3000
) {
	const id = crypto.randomUUID();
	toasts = [...toasts, { id, message, variant, duration, dismissed: false }];
	notify();
}

function removeToast(id: string) {
	toasts = toasts.filter((t) => t.id !== id);
	notify();
}

/** Public API — call from anywhere (hooks, event handlers, etc.) */
export const toast = {
	success: (msg: string, duration?: number) =>
		addToast(msg, 'success', duration),
	error: (msg: string, duration?: number) => addToast(msg, 'error', duration),
	info: (msg: string, duration?: number) => addToast(msg, 'info', duration),
	warning: (msg: string, duration?: number) =>
		addToast(msg, 'warning', duration),
};

// ─── Variant styling ────────────────────────────────────────────────────────

const variantStyles: Record<ToastVariant, string> = {
	success: 'bg-green-600/85 text-white',
	error: 'bg-red-600/85 text-white',
	info: 'bg-indigo-600/85 text-white',
	warning: 'bg-yellow-500/85 text-gray-900',
};

// ─── Individual toast with auto-dismiss + swipe ─────────────────────────────

function ToastCard({
	item,
	onRemove,
}: {
	item: ToastItem;
	onRemove: () => void;
}) {
	const [visible, setVisible] = useState(false);
	const [exiting, setExiting] = useState(false);
	const startX = useRef(0);
	const currentX = useRef(0);
	const cardRef = useRef<HTMLDivElement>(null);

	// Enter animation
	useEffect(() => {
		const raf = requestAnimationFrame(() => setVisible(true));
		return () => cancelAnimationFrame(raf);
	}, []);

	// Auto-dismiss timer
	useEffect(() => {
		const timer = setTimeout(() => {
			setExiting(true);
			setTimeout(onRemove, 300);
		}, item.duration);
		return () => clearTimeout(timer);
	}, [item.duration, onRemove]);

	// ── Touch / pointer swipe ────────────────────────────────────────────
	const handlePointerDown = (e: React.PointerEvent) => {
		startX.current = e.clientX;
		currentX.current = e.clientX;
		cardRef.current?.setPointerCapture(e.pointerId);
	};

	const handlePointerMove = (e: React.PointerEvent) => {
		if (!startX.current) return;
		currentX.current = e.clientX;
		const dx = currentX.current - startX.current;
		if (cardRef.current) {
			cardRef.current.style.transform = `translateX(${dx}px)`;
			cardRef.current.style.opacity = `${Math.max(0, 1 - Math.abs(dx) / 200)}`;
		}
	};

	const handlePointerUp = () => {
		const dx = currentX.current - startX.current;
		if (Math.abs(dx) > 80) {
			setExiting(true);
			setTimeout(onRemove, 200);
		} else if (cardRef.current) {
			cardRef.current.style.transform = '';
			cardRef.current.style.opacity = '';
		}
		startX.current = 0;
	};

	return (
		<div
			ref={cardRef}
			role="status"
			aria-live="polite"
			onPointerDown={handlePointerDown}
			onPointerMove={handlePointerMove}
			onPointerUp={handlePointerUp}
			className={`
				pointer-events-auto select-none touch-pan-y
				rounded-xl px-4 py-2.5 shadow-lg text-sm font-medium
				transition-all duration-300 ease-out cursor-grab
				${variantStyles[item.variant]}
				${visible && !exiting ? 'translate-y-0 opacity-100' : 'translate-y-4 opacity-0'}
			`}
		>
			{item.message}
		</div>
	);
}

// ─── Container — render once at app root ────────────────────────────────────

export function ToastContainer() {
	const [items, setItems] = useState<ToastItem[]>([]);

	useEffect(() => {
		return subscribe(() => setItems(getSnapshot()));
	}, []);

	const handleRemove = useCallback((id: string) => removeToast(id), []);

	if (items.length === 0) return null;

	return (
		<div className="fixed top-4 right-4 z-9999 flex flex-col gap-2 pointer-events-none max-w-xs w-full">
			{items.map((item) => (
				<ToastCard
					key={item.id}
					item={item}
					onRemove={() => handleRemove(item.id)}
				/>
			))}
		</div>
	);
}
