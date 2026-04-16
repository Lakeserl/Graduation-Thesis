'use client';

import { useBreakpoint } from '@/hooks/useBreakpoint';
import type { SubtitleEntry } from '@/lib/utilities/transcriptHandler';

// ─── Types ────────────────────────────────────────────────────────────────────

export interface SubtitleOverlayProps {
	/** Ordered subtitle entries to display. */
	entries: SubtitleEntry[];
	/**
	 * Maximum number of lines visible at once.
	 * Older lines are truncated from the top.
	 * @default 4
	 */
	maxLines?: number;
	/**
	 * When `true`, entries with `origin === 'local'` are prefixed with "You:"
	 * and styled differently so they don't visually merge with remote lines.
	 * Mirrors `previewSubtitleEnabled` from the calling config.
	 * @default false
	 */
	showLocalPrefix?: boolean;
}

// ─── Component ────────────────────────────────────────────────────────────────

/**
 * Transparent subtitle overlay positioned at the bottom of the calling screen.
 * Renders recent transcript lines with a semi-opaque backdrop, auto-scrolls,
 * and adapts text size to the viewport.
 */
export function SubtitleOverlay({
	entries,
	maxLines = 4,
	showLocalPrefix = false,
}: SubtitleOverlayProps) {
	const { isMobile, isTablet } = useBreakpoint();

	const visible = entries.slice(-(isMobile ? 3 : maxLines));

	if (visible.length === 0) return null;

	// ── Responsive text class ──────────────────────────────────────────────
	const textSize = isMobile ? 'text-sm' : isTablet ? 'text-base' : 'text-lg';

	return (
		<div
			className="absolute bottom-8 left-0 right-0 z-20 flex flex-col items-center pointer-events-none px-4 sm:px-8 gap-1"
			aria-live="polite"
			aria-atomic="false"
		>
			{visible.map((entry) => {
				const isLocal = entry.origin === 'local';
				const showPrefix = isLocal && showLocalPrefix;

				return (
					<div
						key={entry.id}
						className={`max-w-[90%] sm:max-w-[75%] lg:max-w-[60%] rounded-md px-3 py-1 animate-[subtitle-in_0.2s_ease-out] ${
							showPrefix
								? 'bg-indigo-600/70 backdrop-blur-sm'
								: 'bg-black/60 backdrop-blur-sm'
						}`}
					>
						<p
							className={`${textSize} leading-snug text-white wrap-break-word`}
						>
							{showPrefix && (
								<span className="font-semibold text-indigo-200 mr-1">Bạn:</span>
							)}
							{entry.text}
						</p>
					</div>
				);
			})}
		</div>
	);
}
