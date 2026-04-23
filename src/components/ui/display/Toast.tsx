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

/** Maximum number of toasts visible at once. Oldest is evicted when exceeded. */
const MAX_STACK = 3;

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
	duration = 5000
) {
	const id = crypto.randomUUID();
	let updated = [
		...toasts,
		{ id, message, variant, duration, dismissed: false },
	];
	if (updated.length > MAX_STACK) {
		// Evict oldest toast(s) to stay within the stack limit
		updated = updated.slice(updated.length - MAX_STACK);
	}
	toasts = updated;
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
	const isSwiping = useRef(false);
	const cardRef = useRef<HTMLDivElement>(null);
	const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

	// Keep a ref to onRemove so timer callbacks never form stale closures
	// even when the parent re-renders and passes a new function reference.
	const onRemoveRef = useRef(onRemove);
	useEffect(() => {
		onRemoveRef.current = onRemove;
	});

	// Enter animation
	useEffect(() => {
		const raf = requestAnimationFrame(() => setVisible(true));
		return () => cancelAnimationFrame(raf);
	}, []);

	// ── Imperative timer helpers ─────────────────────────────────────────

	/** Fire exit animation then call onRemove. */
	const triggerExit = useCallback(() => {
		setExiting(true);
		setTimeout(() => onRemoveRef.current(), 300);
	}, []);

	/** Start (or restart) the auto-dismiss countdown from the full duration. */
	const startTimer = useCallback(
		(duration: number) => {
			if (timerRef.current) clearTimeout(timerRef.current);
			timerRef.current = setTimeout(triggerExit, duration);
		},
		[triggerExit]
	);

	/** Pause the countdown without removing the toast. */
	const stopTimer = useCallback(() => {
		if (timerRef.current) {
			clearTimeout(timerRef.current);
			timerRef.current = null;
		}
	}, []);

	// Start timer on mount; clean up on unmount.
	// item.duration is fixed for the card's lifetime; startTimer/stopTimer are
	// stable, so the empty dep array is intentional.
	useEffect(() => {
		startTimer(item.duration);
		return stopTimer;
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, []);

	// ── Touch / pointer swipe ────────────────────────────────────────────
	// Swipe is only committed once the pointer moves beyond SWIPE_THRESHOLD px
	// horizontally so that a tap-to-select doesn't accidentally trigger it.
	const SWIPE_THRESHOLD = 8;

	const handlePointerDown = (e: React.PointerEvent) => {
		startX.current = e.clientX;
		currentX.current = e.clientX;
		isSwiping.current = false;
		// Pause countdown while the user is interacting.
		stopTimer();
	};

	const handlePointerMove = (e: React.PointerEvent) => {
		if (!startX.current) return;
		currentX.current = e.clientX;
		const dx = currentX.current - startX.current;

		// Commit to swipe mode once we cross the threshold —
		// but only if the user isn't currently selecting text.
		if (!isSwiping.current && Math.abs(dx) > SWIPE_THRESHOLD) {
			const sel = window.getSelection();
			const isSelectingText = sel !== null && !sel.isCollapsed;
			if (isSelectingText) {
				// User is dragging to select — abort swipe for this gesture.
				startX.current = 0;
				return;
			}
			isSwiping.current = true;
			// Capture now so the rest of the drag is smooth even if the pointer
			// leaves the element, and suppress text selection during the swipe.
			cardRef.current?.setPointerCapture(e.pointerId);
			if (cardRef.current) cardRef.current.style.cursor = 'grabbing';
		}

		if (isSwiping.current && cardRef.current) {
			cardRef.current.style.transform = `translateX(${dx}px)`;
			cardRef.current.style.opacity = `${Math.max(0, 1 - Math.abs(dx) / 200)}`;
		}
	};

	const handlePointerUp = () => {
		const dx = currentX.current - startX.current;
		if (isSwiping.current && Math.abs(dx) > 80) {
			// Swiped far enough — dismiss immediately.
			triggerExit();
		} else {
			// Released — snap back, restore cursor, and reset the full timer.
			if (cardRef.current) {
				cardRef.current.style.transform = '';
				cardRef.current.style.opacity = '';
				cardRef.current.style.cursor = '';
			}
			startTimer(item.duration);
		}
		startX.current = 0;
		isSwiping.current = false;
	};

	// ── Scroll inside the toast ──────────────────────────────────────────

	/** User is reading — reset to the full countdown. */
	const handleScroll = () => {
		startTimer(item.duration);
	};

	return (
		<div
			ref={cardRef}
			role="status"
			aria-live="polite"
			onPointerDown={handlePointerDown}
			onPointerMove={handlePointerMove}
			onPointerUp={handlePointerUp}
			onScroll={handleScroll}
			className={`
				pointer-events-auto select-text touch-pan-y
				rounded-xl px-4 py-2.5 shadow-lg text-sm font-medium
				transition-all duration-300 ease-out cursor-text
				overflow-y-auto sm:max-h-28 max-h-20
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
		<div className="fixed top-4 right-4 z-9999 flex flex-col gap-2 pointer-events-none sm:max-w-xs w-2/3">
			{items.map((item, i) => {
				// depth 0 = newest (bottom of list), depth n-1 = oldest (top of list)
				const depth = items.length - 1 - i;
				return (
					<div
						key={item.id}
						style={{
							transform: `scale(${1 - depth * 0.025})`,
							opacity: Math.max(0.45, 1 - depth * 0.12),
							transformOrigin: 'top center',
							transition: 'transform 300ms ease, opacity 300ms ease',
						}}
					>
						<ToastCard item={item} onRemove={() => handleRemove(item.id)} />
					</div>
				);
			})}
		</div>
	);
}
