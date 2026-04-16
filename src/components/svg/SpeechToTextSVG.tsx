/**
 * Speech-to-text icon — microphone on the left, three text lines on the right,
 * representing live dictation / transcription.
 */
export function SpeechToTextSVG(props: React.SVGProps<SVGSVGElement>) {
	return (
		<svg
			xmlns="http://www.w3.org/2000/svg"
			viewBox="0 0 24 24"
			fill="none"
			stroke="currentColor"
			strokeWidth={2}
			strokeLinecap="round"
			strokeLinejoin="round"
			{...props}
		>
			{/* Microphone capsule */}
			<rect x="4" y="2" width="6" height="9" rx="3" />
			{/* Stand arc */}
			<path d="M2 9a5 5 0 0 0 10 0" />
			{/* Pole */}
			<line x1="7" y1="14" x2="7" y2="16" />
			{/* Base */}
			<line x1="4" y1="16" x2="10" y2="16" />
			{/* Text lines (transcription output) */}
			<line x1="14" y1="8" x2="22" y2="8" />
			<line x1="14" y1="12" x2="22" y2="12" />
			<line x1="14" y1="16" x2="18" y2="16" />
		</svg>
	);
}
