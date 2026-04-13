'use client';

// ─── Types ────────────────────────────────────────────────────────────────────

export interface SubtitleOverlayProps {
	/**
	 * Subtitle text produced by the sign-language AI for the *local* user.
	 * Shown so the signer can confirm what the model recognised.
	 * Pass `null` or `""` to hide the lane.
	 */
	localSignText?: string | null;
	/**
	 * Interim (live, not yet finalised) text from the local sign-language
	 * model — displayed in a lighter style while the model is still running.
	 */
	localSignInterim?: string | null;
	/**
	 * Subtitle text received from the *remote* peer.
	 * Can be either their speech-to-text transcript or their sign-language
	 * prediction forwarded over the data channel.
	 */
	remoteText?: string | null;
	/** Live interim text from the remote peer (speech). */
	remoteInterim?: string | null;
	/**
	 * Display name of the remote participant — prepended to their subtitle
	 * for clarity when both lanes are visible simultaneously.
	 */
	remoteName?: string;
	/**
	 * Live interim text from the *local* speech-to-text engine.
	 * Shown beneath the local video so the speaker can see their transcript
	 * before it is finalised and sent.
	 */
	localSpeechInterim?: string | null;
}

// ─── Component ────────────────────────────────────────────────────────────────

/**
 * Renders up to three translucent subtitle lanes over the video calling UI:
 *
 * 1. **Remote lane** (top, centred) — what the remote peer sent (their speech
 *    transcript or sign prediction).
 * 2. **Local sign lane** (bottom-centre, above controls) — what the AI model
 *    recognised from the local user's gestures.
 * 3. **Local speech lane** (bottom-centre, above sign lane) — live speech-to-
 *    text transcript before it is sent.
 *
 * All lanes are purely presentational — state lives in the parent.
 */
export function SubtitleOverlay({
	localSignText,
	localSignInterim,
	remoteText,
	remoteInterim,
	remoteName,
	localSpeechInterim,
}: SubtitleOverlayProps) {
	const hasRemote = !!(remoteText || remoteInterim);
	const hasLocalSign = !!(localSignText || localSignInterim);
	const hasLocalSpeech = !!localSpeechInterim;

	if (!hasRemote && !hasLocalSign && !hasLocalSpeech) return null;

	return (
		// Overlay container — pointer-events-none so it never blocks UI interaction
		<div className="absolute inset-0 z-20 pointer-events-none flex flex-col justify-between">
			{/* ── Remote subtitle (top) ── */}
			{hasRemote && (
				<div className="flex justify-center pt-20 px-4">
					<div className="max-w-[75%] rounded-lg bg-black/60 backdrop-blur-sm px-4 py-2 text-center">
						{remoteName && (
							<span className="block text-[10px] font-semibold text-indigo-300 mb-0.5 uppercase tracking-wide">
								{remoteName}
							</span>
						)}
						{remoteText && (
							<p className="text-white text-sm leading-snug">{remoteText}</p>
						)}
						{remoteInterim && (
							<p className="text-white/60 text-sm leading-snug italic">
								{remoteInterim}
							</p>
						)}
					</div>
				</div>
			)}

			{/* ── Local subtitles (bottom, stacked above controls) ── */}
			<div className="flex flex-col items-center gap-2 pb-28 px-4">
				{/* Local speech-to-text interim (live preview before sending) */}
				{hasLocalSpeech && (
					<div className="max-w-[75%] rounded-lg bg-indigo-900/70 backdrop-blur-sm px-4 py-2 text-center border border-indigo-400/30">
						<span className="block text-[10px] font-semibold text-indigo-300 mb-0.5 uppercase tracking-wide">
							Giọng nói của bạn
						</span>
						<p className="text-white/70 text-sm leading-snug italic">
							{localSpeechInterim}
						</p>
					</div>
				)}

				{/* Local sign-language prediction */}
				{hasLocalSign && (
					<div className="max-w-[75%] rounded-lg bg-emerald-900/70 backdrop-blur-sm px-4 py-2 text-center border border-emerald-400/30">
						<span className="block text-[10px] font-semibold text-emerald-300 mb-0.5 uppercase tracking-wide">
							Ngôn ngữ ký hiệu của bạn
						</span>
						{localSignText && (
							<p className="text-white text-sm leading-snug">{localSignText}</p>
						)}
						{localSignInterim && (
							<p className="text-white/60 text-sm leading-snug italic">
								{localSignInterim}
							</p>
						)}
					</div>
				)}
			</div>
		</div>
	);
}
