'use client';

import { useEffect, useId, useRef } from 'react';
import { createPortal } from 'react-dom';

// Module-level stack so only the topmost open modal reacts to Escape
const openModalStack: string[] = [];

export interface ModalProps {
	isOpen: boolean;
	onClose: () => void;
	children: React.ReactNode;

	/** Close when clicking the dim backdrop. Default: true */
	closeOnOutsideClick?: boolean;
	/** Close when pressing Escape. Default: true */
	closeOnEsc?: boolean;
	/** Extra classes for the modal panel */
	className?: string;
	/** Extra classes for the backdrop */
	backdropClassName?: string;
	/** Prevent body scroll while open. Default: true */
	lockBodyScroll?: boolean;
	/** Show the default close (×) button in the top-right corner. Default: false */
	showCloseButton?: boolean;
	/** Override the z-index of the backdrop (useful when rendering above other portals). Defaults to 50. */
	zIndex?: number;
}

export function Modal({
	isOpen,
	onClose,
	children,
	closeOnOutsideClick = true,
	closeOnEsc = true,
	className = '',
	backdropClassName = '',
	lockBodyScroll = true,
	showCloseButton = false,
	zIndex,
}: ModalProps) {
	const panelRef = useRef<HTMLDivElement>(null);
	const modalId = useId();

	// Manage the open stack so only the topmost modal handles Escape
	useEffect(() => {
		if (!isOpen) return;
		openModalStack.push(modalId);
		return () => {
			const idx = openModalStack.lastIndexOf(modalId);
			if (idx !== -1) openModalStack.splice(idx, 1);
		};
	}, [isOpen, modalId]);

	// Escape key — only fire for the topmost modal
	useEffect(() => {
		if (!isOpen || !closeOnEsc) return;
		const handler = (e: KeyboardEvent) => {
			if (e.key !== 'Escape') return;
			if (openModalStack[openModalStack.length - 1] !== modalId) return;
			onClose();
		};
		document.addEventListener('keydown', handler);
		return () => document.removeEventListener('keydown', handler);
	}, [isOpen, closeOnEsc, onClose, modalId]);

	// Body scroll lock
	useEffect(() => {
		if (!lockBodyScroll) return;
		if (isOpen) {
			document.body.style.overflow = 'hidden';
		} else {
			document.body.style.overflow = '';
		}
		return () => {
			document.body.style.overflow = '';
		};
	}, [isOpen, lockBodyScroll]);

	if (!isOpen) return null;

	const handleBackdropClick = (e: React.MouseEvent<HTMLDivElement>) => {
		// stopPropagation prevents this event from bubbling up through React's
		// virtual tree to a parent modal's backdrop handler (portal events bubble
		// to their React parent, not their DOM parent).
		e.stopPropagation();
		if (!closeOnOutsideClick) return;
		if (panelRef.current && !panelRef.current.contains(e.target as Node)) {
			onClose();
		}
	};

	return createPortal(
		<div
			className={`fixed inset-0 z-50 flex items-center justify-center bg-black/50 ${backdropClassName}`}
			style={zIndex !== undefined ? { zIndex } : undefined}
			onMouseDown={handleBackdropClick}
			aria-modal="true"
			role="dialog"
		>
			<div
				ref={panelRef}
				className={`relative bg-white rounded-2xl shadow-xl ${className}`}
			>
				{showCloseButton && (
					<button
						onClick={onClose}
						aria-label="Close modal"
						className="absolute top-3 right-3 p-1 rounded-full text-gray-400 hover:text-gray-600 hover:bg-gray-100 transition"
					>
						<svg
							xmlns="http://www.w3.org/2000/svg"
							className="w-5 h-5"
							viewBox="0 0 24 24"
							fill="none"
							stroke="currentColor"
							strokeWidth={2}
							strokeLinecap="round"
							strokeLinejoin="round"
						>
							<line x1="18" y1="6" x2="6" y2="18" />
							<line x1="6" y1="6" x2="18" y2="18" />
						</svg>
					</button>
				)}
				{children}
			</div>
		</div>,
		document.body
	);
}
